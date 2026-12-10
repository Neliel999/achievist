"""The one redaction choke point for anything that can leave the process.

Two callers share it:

* app/sync.py — a failed sync's error string, which reaches the live progress
  feed (served to every signed-in user), ``linked_accounts.last_error``,
  ``sync_runs.detail`` (which travels in database dumps) and the log.
* app/logbuf.py — the recent-log ring served by ``GET /api/diagnostics/logs``,
  which is meant to be copied into a bug report.

Three layers, applied in this order:

1. **Known values** — the caller's own secrets (an account's credentials) plus
   every configured secret in app/config.py, replaced literally. This is the
   layer that matters most, because parameter *names* are not reliable:
   RetroAchievements sends its key as ``?y=``, Guild Wars 2 as ``?access_token=``,
   Steam as ``?key=``.
2. **Bearer headers** — before the field-shaped rule, which would otherwise
   consume the scheme word and leave the token itself in place
   (``Authorization: <redacted> eyJhbGci...``).
3. **Field-shaped text** — ``name=value`` / ``name: value`` for a union of the
   credential-looking names both callers knew about, including a bare ``key``.
   The leading ``\\b`` is load-bearing: it keeps ordinary words that merely
   contain a keyword (``monkey=banana``) out of the scrubber. ``code`` is
   deliberately absent — it is usually not a credential.
4. **URL userinfo** — ``scheme://user:password@host``, which carries no field
   name at all.

Everything is replaced with the same PLACEHOLDER so a reader (and the tests)
can tell scrubbed text apart from whatever the upstream happened to say.
"""

import re
import urllib.parse

PLACEHOLDER = "<redacted>"

# Every app.config attribute that holds a credential. A credential missing from
# this list is only caught by the field-shaped rules, i.e. not at all when its
# parameter name is meaningless — keep it in sync with app/config.py.
CONFIG_SECRET_ATTRS = (
    "STEAM_API_KEY",
    "RA_API_KEY",
    "XBOX_REFRESH_TOKEN",
    "SGDB_API_KEY",
    "IGDB_CLIENT_ID",
    "IGDB_CLIENT_SECRET",
    "GOG_CLIENT_SECRET",
    "WARGAMING_APP_ID",
    "GW2_API_KEY",
    "EXOPHASE_PLAYER_ID",
    "EXOPHASE_REMEMBERME",
    "EXOPHASE_XF_USER",
    "EXOPHASE_ACCESS_TOKEN",
    "GOOGLE_SEARCH_API_KEY",
    "ADMIN_PASSWORD",
)

# Shortest value worth replacing by exact match. A two-character "secret"
# would match inside ordinary words and shred every line; no real API key,
# token or password is that short.
MIN_SECRET_LEN = 6

# Credential-looking parameter names: the union of what app/sync.py used to
# scrub from error URLs and what app/logbuf.py scrubbed from log lines, plus
# the camelCase spellings. Longer/more specific names come first so the match
# consumes the whole name ("api_key", not the bare "key" inside it). The
# optional `prefix_` keeps sync's coverage of names like "not_a_key="; because
# it must end in a separator, plain words that merely contain a keyword
# ("monkey=") still do not match. "code" is deliberately absent — it is usually
# not a credential.
_FIELD_NAMES = (
    r"(?:[a-z0-9]+[_-])?"
    r"(?:client[_-]?secret"
    r"|id[_-]?token"
    r"|access[_-]?token"
    r"|refresh[_-]?token"
    r"|api[_-]?key|apikey"
    r"|remember[_-]?me|rememberme"
    r"|password|passwd|pwd"
    r"|secret|token|key"
    r"|npsso|ticket|cookie|session|authorization)"
)
_FIELD_RE = re.compile(
    # name, separator (optionally quoted, JSON-style), opening quote if any
    rf"(?i)\b((?:{_FIELD_NAMES})\"?\s*[:=]\s*\"?)[^\s,;&\"'}}\]]+"
)
# "Authorization: Bearer eyJ..." — the scheme carries no field name.
_BEARER_RE = re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]{6,}")
# Credentials embedded in a URL: scheme://user:password@host.
_URL_CRED_RE = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)([^/\s:@]+):[^/\s@]+@")


def config_secret_values() -> list[str]:
    """Every non-empty configured secret, including the DATABASE_URL password.

    Read at call time — the tests (and a future config reload) change these
    without rebuilding state — and longest-first, so a secret that contains
    another one is replaced whole.
    """
    from app import config

    values = [getattr(config, name, "") or "" for name in CONFIG_SECRET_ATTRS]
    try:
        values.append(urllib.parse.urlsplit(config.DATABASE_URL or "").password or "")
    except ValueError:
        # A malformed DSN must not break redaction; the URL rule below still
        # covers the common shape.
        pass
    return sorted(
        {v for v in values if len(v) >= MIN_SECRET_LEN}, key=len, reverse=True
    )


def _values(*extra_values: str) -> list[str]:
    values = [v for v in extra_values if isinstance(v, str)]
    values.extend(config_secret_values())
    return sorted(
        {v for v in values if len(v) >= MIN_SECRET_LEN}, key=len, reverse=True
    )


def scrub(text: str, *extra_values: str) -> str:
    """Replace credentials in `text` with PLACEHOLDER.

    `extra_values` are the caller's own secrets (an account's credentials);
    configured secrets come for free. Every value shorter than
    MIN_SECRET_LEN is ignored, for the reason given there. Never raises: both
    callers run this on an error path.
    """
    if not text:
        return text
    for value in _values(*extra_values):
        if value in text:
            text = text.replace(value, PLACEHOLDER)
    # Bearer first: the field rule would otherwise eat the scheme word and
    # leave the token itself in place ("Authorization: <redacted> eyJhbGci...").
    text = _BEARER_RE.sub(rf"\1{PLACEHOLDER}", text)
    text = _FIELD_RE.sub(rf"\g<1>{PLACEHOLDER}", text)
    return _URL_CRED_RE.sub(rf"\1\2:{PLACEHOLDER}@", text)
