---
name: deep-code-review
description: Load when reviewing a PR, branch or diff for code quality — fragility, best practices (SOLID/DRY/KISS, a11y), token duplication, refactor opportunities, and this project's recurring security/tenancy failure classes (SSRF, secret echo, IDOR, async task hygiene, timezone). Reviews the whole change in context, not just added lines: every finding must carry file:line evidence and a severity, and must separate "introduced by this change" from "pre-existing".
---

# Deep code review

Use this for substantive review of a change (PR, branch, worktree diff), not for
line-level nitpicks. The default reviewer only looks at added code; this skill
exists because that misses the issues that actually bite: fragilities,
duplicated constants, missing contract tests, and comments that drifted from
reality.

## How to review

1. Read the full diff, then read the files it touches *in context* (imports,
   callers, tests, config) — never judge a hunk in isolation.
2. Verify every claim before reporting it: cite `path:line`. If you can't point
   at evidence, don't report it.
3. Check the checks: does the branch run tests/build/e2e? Are new behaviors
   covered by tests (unit and, for layout/motion, e2e)?
4. Separate **introduced by this change** from **pre-existing** — label each
   finding. Pre-existing issues are still worth listing, but marked as such.
5. If the change is linked to an issue, verify the issue's acceptance criteria
   one by one and give a verdict per criterion.
6. Refactor opportunities and pre-existing issues are never blocking: suggest
   filing them as follow-up issues (reference the relevant audit or refactor
   issue if one exists, e.g. the #109/#110 refactor epics) rather than
   expanding the reviewed change.

## Checklist

### 1. Fragility — would this break silently or in a specific browser/OS?
- `transform`/animation on an ancestor trapping `position: fixed` descendants
  (containing-block trap), incl. retained `fill-mode` transforms.
- z-index layering hacks and negative z-index stacking; marker classes with no
  base styles (the real styles live in an adjacent utility that can be dropped).
- Async races (missing cancel flag), effect dependency loops (unstable object
  identities from hooks/mocks retriggering effects), timer leaks on unmount.
- Swallowed errors (`catch {}`) that hide failures; duplicated constants (hex
  colors, durations, keys) in 3+ places; magic numbers.
- Freshness caches: a new cached aggregate (recap, statistics, sync progress,
  deck/series counts) that is never invalidated when its source data changes
  (e.g. on sync completion) is major/blocking when the feature's value is
  freshness — not a minor design choice.
- Cross-view consistency: any new page, aggregate or count that shows data which
  already appears elsewhere in the app (Games tab vs series/deck aggregates,
  statistics vs recap) must be compared against those existing views;
  disagreement between two views of the same data is a finding, not polish.
- Browser/OS specifics for this project (Firefox-first maintainer):
  `backdrop-filter`, relative color syntax, view-transitions (unsupported in
  Firefox — don't introduce), `prefers-reduced-motion` handling.

### 2. Best practices — SOLID / DRY / KISS / a11y
- SRP: one component owning state + polling + rendering — should it be a
  store + hook (zustand pattern used in this repo: `store/`, `hooks/`)?
- OCP: per-site class strings where a primitive variant map belongs
  (`Surface`/`BUTTON_SKINS` pattern in `frontend/src/components/ui.tsx`).
- DRY: single source for design tokens (CSS vars in `@theme`; derive alphas
  with relative color syntax, not copied rgba).
- A11y: roles/aria on interactive and status elements, keyboard focus visible,
  `role="button"` vs real `<button>` semantics, reduced-motion honored,
  `aria-live` for toasts.
- No dead code, no unused exports left behind, imports resolve after moves.

### 3. Refactor opportunities — readability / maintainability / extensibility
- Could this be expressed as a variant of an existing primitive instead of a
  new one-off?
- Is there a contract (clamping, aria, width) that should be locked by a test?
- Do comments match reality after renames/moves (e.g. "tailwind.config.js"
  after the Tailwind 4 `@theme` move)?
- New dependencies: justified, version-pinned, lockfile updated?

### 4. Security & tenancy — this project's recurring failure classes
- SSRF: any server-side fetch of a user-supplied or platform URL (art-override
  writes, imgproxy-style fetch endpoints, share-card rendering). Validate
  against the allowlist at write time, not just at fetch time.
- Secret/token echo: tokens, cookies, env hints or raw stack details returned
  to the browser in responses or error `detail`.
- Tenancy/IDOR: endpoints, caches, sync progress or error messages keyed per
  user/platform/account that can leak another user's data in a multi-user
  install.
- Async task hygiene: unsupervised asyncio tasks, missing cancellation or
  cleanup, duplicate job scheduling, fire-and-forget enrichment.
- Timezone policy: day/month/hour aggregates must follow the repo's single
  timezone policy (#114).
- Missing authorization on admin-shaped or global-resource endpoints
  (require_user where require_admin or per-user scoping belongs).

## Output format

Report as a table: `# | finding | severity (blocker/major/minor/doc) |
introduced-or-pre-existing | evidence (path:line) | suggested fix`. Then split
the findings into an explicit **BLOCKING** list (must be fixed before the PR
can be opened or merged) and a should-fix list. If the change is linked to an
issue, include the per-criterion acceptance-criteria verdict from step 5. Refactor opportunities and pre-existing
findings go in the should-fix list with a suggested follow-up (file an issue),
never in BLOCKING; mention them in the verdict so they are tracked instead of
re-surfacing in every review.
Close with a one-paragraph verdict: what the change fixes well, what remains
open. Never propose changes outside the reviewed scope; never nitpick
formatting.
