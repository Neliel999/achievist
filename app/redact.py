"""The one redaction choke point for anything that can leave the process.

Two callers share it:

* app/sync.py — a failed sync's error string, which reaches the live progress
  feed (served to every signed-in user), ``linked_accounts.last_error``,
  ``sync_runs.detail`` (which travels in database dumps) and the log.
* app/logbuf.py — the recent-log ring served by ``GET /api/diagnostics/logs``,
  which is meant to be copied into a bug report.

Four layers, applied in this order:

1. **Known values** — the caller's own secrets (an account's credentials), every
   configured secret in app/config.py, and the server-side token files
   (Xbox/PSN/Ubisoft, see `runtime_secret_values`), replaced literally. This is
   the layer that matters most, because parameter *names* are not reliable:
   RetroAchievements sends its key as ``?y=``, Guild Wars 2 as ``?access_token=``,
   Steam as ``?key=`` — and UI-entered credentials can appear in a log line
   with no field name at all.
2. **Auth-scheme headers** — ``Bearer``/``Basic``/``Digest``/``Token`` followed
   by the credential, before the field-shaped rule, which would otherwise
   consume the scheme word and leave the credential itself in place
   (``Authorization: <redacted> eyJhbGci...``).
3. **Field-shaped text** — ``name=value`` / ``name: value`` (quotes optional,
   single or double) for a union of the credential-looking names both
   callers knew about, including a bare ``key``. Multi-segment names
   (``steam_web_api_key``, ``user_session_token``, ``not_a_key``) match too:
   every prefix segment must end in a separator, which is also what keeps
   ordinary words that merely contain a keyword (``monkey=banana``) out of
   the scrubber. ``code`` is deliberately absent — it is usually not a
   credential. Values that are plain status words (``token: done``) pass
   through; see `_SAFE_VALUES`.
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
# consumes the whole name ("api_key", not the bare "key" inside it). Any
# number of `prefix_` segments is allowed — that is what catches multi-segment
# names like "steam_web_api_key=" or "not_a_key="; because every prefix segment
# must end in a separator, plain words that merely contain a keyword
# ("monkey=") still do not match. "code" is deliberately absent — it is usually
# not a credential.
_FIELD_NAMES = (
    r"(?:[a-z0-9]+[_-])*"
    r"(?:client[_-]?secret"
    r"|id[_-]?token"
    r"|access[_-]?token"
    r"|refresh[_-]?token"
    r"|api[_-]?key|apikey"
    r"|remember[_-]?me|rememberme"
    r"|password|passwd|pwd"
    r"|secret|token|key"
    r"|npsso|ticket|cookie|session|authorization"
    r"|signature|sig"
    # camelCase spellings (the (?i) flag also covers their lowercase forms)
    r"|sessionId|authToken|apiToken|apiKey|clientSecret|accessToken|refreshToken|idToken|rememberMe)"
)
# name + separator; the name may be quoted (Python-repr / JSON style) and the
# value may be quoted, in which case it can contain spaces.
_FIELD_HEAD = rf"(?i)\b((?:{_FIELD_NAMES})[\"']?\s*[:=]\s*)"
_FIELD_RE = re.compile(rf"{_FIELD_HEAD}(?:([\"'])(.*?)\2|([^\s,;&\"'}}\]]+))")

# Values that are status words, not credentials: "refreshing token: done" must
# not become "refreshing token: <redacted>". The list is only consulted for
# weak names — for credential-proper names (password, secret, api_key, npsso,
# …) even a status word is redacted, because under-redacting costs the
# credential while over-redacting costs one word in a bug report.
_SAFE_VALUES = frozenset({
    "done", "ok", "none", "null", "true", "false", "yes", "no",
    "success", "succeeded", "failed", "failure", "error", "pending",
    "started", "finished", "new", "redacted", "<redacted>",
})
_STRONG_NAMES = (
    "password", "passwd", "pwd", "secret", "api_key", "apikey", "apiKey",
    "npsso", "cookie", "authorization", "clientSecret", "client_secret",
)


def _redact_field(match: re.Match) -> str:
    head = match.group(1)
    value = match.group(3) if match.group(2) is not None else match.group(4)
    name = head.lower()
    if value and value.strip().lower() in _SAFE_VALUES and not any(
        name.rstrip("\"' \t:=").endswith(n) for n in _STRONG_NAMES
    ):
        return match.group(0)
    return head + PLACEHOLDER


# "Authorization: Bearer eyJ..." / "Basic dXNlcjpwYXNz" — the scheme carries no
# field name, and the field rule would otherwise eat the scheme word and leave
# the credential itself in place ("Authorization: <redacted> eyJhbGci...").
_SCHEME_RE = re.compile(r"(?i)\b((?:bearer|basic|digest|token)\s+)[A-Za-z0-9._~+/=-]{4,}")
# Credentials embedded in a URL: scheme://user:password@host. The password
# class allows '@' so an un-encoded "pa@ss" is consumed whole.
_URL_CRED_RE = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)([^/\s:@]+):[^/\s]+@")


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


# Extra secret loaders registered by other modules (app/main.py registers the
# generated admin password file here). Each loader returns a list of secret
# strings; the values are only ever used as scrub replacement targets.
_extra_secret_loaders: list = []


def register_secret_loader(loader) -> None:
    """Register a zero-arg callable returning secret strings to scrub by value."""
    _extra_secret_loaders.append(loader)


def runtime_secret_values() -> list[str]:
    """Secrets that live outside app.config: the server-side platform token
    files under /data (Xbox/PSN refresh tokens, Ubisoft remember-me and
    session ticket) plus whatever other modules registered. Loaded lazily and
    failure-tolerant — a missing or unreadable file must never break
    redaction. Credentials stored per-account in the multi-user UI are not
    here; the diagnostics route reads them from the DB and passes them as
    extra values, because app/redact.py must stay DB-free.
    """
    values: list[str] = []
    try:
        from app import xbox_auth

        values.append(xbox_auth.load_refresh_token() or "")
    except Exception:
        pass
    try:
        from app import psn_auth

        values.append(psn_auth.load_refresh_token() or "")
    except Exception:
        pass
    try:
        from app import ubisoft_auth

        values.append(ubisoft_auth.load_remember_me() or "")
        values.append(ubisoft_auth.load_session_ticket() or "")
    except Exception:
        pass
    for loader in _extra_secret_loaders:
        try:
            values.extend(v for v in (loader() or []) if isinstance(v, str))
        except Exception:
            pass
    return values


def _values(*extra_values: str) -> list[str]:
    values = [v for v in extra_values if isinstance(v, str)]
    values.extend(config_secret_values())
    return sorted(
        {v for v in values if len(v) >= MIN_SECRET_LEN}, key=len, reverse=True
    )


def scrub_with_values(text: str, values: list[str]) -> str:
    """scrub() with a pre-collected value list, for callers scrubbing many
    lines at once (the log buffer's read() collects config + token-file values
    once per request instead of once per line)."""
    if not text:
        return text
    for value in values:
        # MIN_SECRET_LEN applies here too, not just in _values(): an empty or
        # tiny value ("" from a missing token file) would otherwise match
        # everywhere and shred the whole line.
        if len(value) >= MIN_SECRET_LEN and value in text:
            text = text.replace(value, PLACEHOLDER)
    # Scheme first: the field rule would otherwise eat the scheme word and
    # leave the credential itself in place ("Authorization: <redacted> eyJhbGci...").
    text = _SCHEME_RE.sub(rf"\1{PLACEHOLDER}", text)
    text = _FIELD_RE.sub(_redact_field, text)
    return _URL_CRED_RE.sub(rf"\1\2:{PLACEHOLDER}@", text)


def scrub(text: str, *extra_values: str) -> str:
    """Replace credentials in `text` with PLACEHOLDER.

    `extra_values` are the caller's own secrets (an account's credentials);
    configured secrets come for free. Every value shorter than
    MIN_SECRET_LEN is ignored, for the reason given there. Never raises: both
    callers run this on an error path.
    """
    return scrub_with_values(text, _values(*extra_values))
