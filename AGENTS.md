# Achievist agent guide

## Context

Achievist is its own project. It still tracks the upstream remote
mayberts/achievist (last upstream commit 2026-09-19) so upstream changes can be
synced in via the rebase-stable procedure when they are relevant.

## Repo topology (invariant)

- `main` = fast-forward-only mirror of upstream main. NEVER commit here.
- `dev` = integration branch (repo default branch) = upstream main + all patch
  PRs. Every topic PR targets dev (base dev) — except stacked PRs, which
  target their parent PR's head branch (see Workflow rules).
- `stable` = validated releases only: it advances exclusively via the promotion
  PR from dev (head=dev only, enforced by the stable-pr-guard check) after a
  beta round passes.
- Tags (SemVer: v1.0.0, v1.0.1, v1.1.0 …): prereleases `vX.Y.Z-beta.N` are cut
  on dev; release tags `vX.Y.Z` only on stable (placement enforced in
  release.yml).
- Remotes: origin (this repo), upstream (mayberts/achievist), fernando (FernandoOMelo).
  The `fernando` remote can be removed once its patch is carried on dev.

## Workflow rules

- Work happens in a per-session git worktree; never commit on the
  main/dev/stable checkouts directly. AGENTS.md is deliberately agnostic about
  WHERE worktrees live: the user creates the worktree (manual `git worktree
  add`, Zed's create-worktree, or `vibe --worktree`) and the `workflow` skill
  (kept in both `.vibe/skills/` and `.omp/skills/`; the two trees are maintained
  independently) governs the work inside it.
- Workstation layout: the group folder `~/Projects/Achievist/` houses the main
  clone at `achievist/` (checked out on `dev`); omp sessions create sibling
  worktrees next to it, Vibe sessions may use sibling/Zed worktrees there or
  Vibe-managed worktrees under `$VIBE_HOME/worktrees` (see the `workflow`
  skill). This AGENTS.md plus
  `.omp/` and `.vibe/` are tracked at the repo root. Run Vibe/omp from the repo
  root `~/Projects/Achievist/achievist` (or from a worktree) so the in-repo
  `.vibe/` deny layer loads; `~/Projects/achievist` is only a symlink to the
  main clone.
- Patch discipline: one fix = one small commit, conventional-commit style
  (`fix(psn): ...`). Never squash divergent changes into one commit.
- Git add/commit only in worktrees. The lead may push branches to origin and create and
  update PRs (ask-gated: one prompt each, lead-executed), and may create release tags
  plus `gh release edit` — tag creation and `gh release edit` are allowlisted
  for the lead only in `.vibe/config.toml` (`[tools.bash] allowlist_extra`; `gh release
  create` is ask-gated: it can create the remote tag and start the release
  pipeline without a push; every worker
  profile in `.vibe/agents/` keeps `git tag`, `git push` and `gh release` in its own
  denylist, and subagent rules can only narrow the session's). Tag PUSHES are ask-gated:
  the user approves the push. Merges and closes are the human gate: the Vibe deny layer
  (`.vibe/config.toml` at the repo root) makes `gh pr merge`, `gh pr close`, tag
  deletion/force (`git tag -d/-f`), destructive release mutations
  (`gh release delete/upload`), pushes to `upstream`/`fernando`, `--tags` and
  refspec-deletion pushes NEVER for anyone — prepare the merge note and say so; the
  user runs those. Worker subagents are additionally denied pushes and PR
  creation/updates.
  (Vibe burn-in 2026-12, amended: branch pushes/PRs lead-executed but ask-gated; tags
  lead-created, tag push user-approved; merges and closes user-gated.)
- dev is PR-ONLY: every change lands via a pull request (base dev) with green
  required checks (backend, frontend, e2e, lockfiles) — never merge into dev
  locally. Enforced by branch protection on origin/dev.
- PR stacks: a PR whose work depends on another open PR must NOT target dev
  directly — it targets the parent PR's head branch (a GitHub stack), so its
  diff shows only its own commit and the review stays scoped. Merge
  bottom-up; when the parent merges and its branch is deleted, GitHub
  auto-retargets the child PR to dev — then force a fresh CI run
  (close+reopen or rerun), because a base retarget does not reliably
  retrigger the pull_request event. Independent PRs (outside a same-issue
  set, next bullet) still target dev.
  (Verified on #220 stacked on #217.)
- PR sets for one issue form a SINGLE stack: when several open PRs implement
  slices of the same issue (e.g. per-page splits of #106), chain them into one
  stack — each PR's base is the previous PR's head branch, bottom PR base dev —
  even when the slices are technically independent. Retarget latecomers onto
  the chain with `gh pr edit <n> --base <parent-branch>`. The stack fixes the
  merge order (bottom-up, no intermediate rebases), keeps every diff scoped
  to its own slice, and makes issue close-out one pass: merge the bottom PR,
  then each child in turn (rerunning CI after each auto-retarget), and close
  the issue when the top PR merges and every accepted slice has shipped — a
  page consciously deferred elsewhere does not block the close (the fifth
  #106 page, HomePage, is not in this chain; its disposition — split vs the
  rewrite in PR #41 — is still open). (Verified on the #106 stack:
  #272 → #273 → #280, bottom → top, retargeted after the fact.)
- stable is PR-ONLY and accepts ONLY the promotion PR from dev: green checks
  enforced on origin/stable (backend, frontend, e2e, lockfiles,
  stable-pr-guard), and the stable-pr-guard check rejects any other head
  branch. required_approving_review_count is 0 on purpose: with a single
  maintainer GitHub forbids author self-approval, so the merge click is the
  human gate. stable forbids force-pushes; the sole force-push exception is
  the rebase-stable procedure, which rewrites dev — stable then advances only
  via the promotion PR.
- After a topic PR merges into dev, delete the branch locally and on
  origin. Merged branches must not linger.
- Rebase procedure when upstream moves: fetch upstream, fast-forward main,
  rebase dev onto main, drop patches upstream superseded, run pytest, then
  promote dev -> stable via PR; report the patch diff summary before any push.

## Environment & secrets

- Dev/test uses stub credentials only (throwaway Postgres, fake API keys).
  Tests read `TEST_DATABASE_URL`; set `REQUIRE_DB_TESTS=1` so a missing DB
  fails the run instead of skipping the DB-backed suite.
- Real platform credentials (NPSSO, Steam API key, XBOX_CLIENT_ID) exist only
  in the deployed homelab instance. Never copy them into worktrees, tests,
  CI, or committed files. CI must remain secretless (GITHUB_TOKEN only).
- Toolchain: Python 3.12 venv (upstream pins, e.g. psycopg 3.2.3, have no
  wheels on newer Python); Postgres 16 test container on an isolated port.

## Dev loop

- Backend: FastAPI + Postgres. Tests: `pytest -q` (must pass before any
  release prep or rebase completion). Humans and omp sessions run it locally via
  the `test-loop` skill; Vibe agent sessions do not run tests locally — GitHub
  CI is the test gate (test.yml on every PR, release.yml before publishing).
- Backend deps are hash-locked lockfiles generated by pip-tools: edit
  `requirements.in` / `requirements-dev.in`, then recompile with
  `pip-compile --generate-hashes --output-file=requirements.txt requirements.in`
  (same for `-dev`); never edit the generated `.txt` directly. CI and the
  Dockerfile install with `--require-hashes`, so a missing/wrong hash fails.
- Frontend: React + Vite under `frontend/`. e2e suite under `e2e/`.
- Releases: a `v*` tag push (prerelease on dev, release on stable) triggers GitHub Actions (pytest gate with
  DB -> GHCR image -> GitHub Release). Agents prepare the tag; the user
  approves the push. On each prerelease (vX.Y.Z-beta.N), run the
  `beta-test-plan` skill: diff the beta against the previous release and
  produce a tester-facing test plan.
- Session cost (omp): interactive sessions run on the @lead tier and
  re-send the whole transcript every turn, so cost grows ~quadratically
  with session length — one topic per session; hand off via a note
  (local:// or a worktree TODO file), not a continued transcript; wrap up
  and open a fresh session past ~400 records. Read/report-only sessions:
  `omp --preset triage` (preset mechanics and the mid-session
  `/modelpreset switch` persistence caveat live in the modelPresets
  comment in `.omp/config.yml`).

## Release & versioning

- SemVer, starting at v1.0.0. Patch-level for carried fixes, minor for
  custom features, major for breaking changes.
- Tags are immutable once their release artifacts exist (image published or
  a compose fragment references the tag). A tag whose CI failed before
  publishing anything may be deleted and re-created; after that, upgrades
  are always a new tag.
- Homelab consumes the image by TAG (`ghcr.io/neliel999/achievist:v1.0.0`),
  so tag immutability is a hard requirement, not a nicety.

- Beta channel: prerelease tags `vX.Y.Z-beta.N` on dev run the same gated
  release pipeline but push `:beta` (never `:stable`) and create a GitHub
  prerelease. Testers deploy side-by-side with `docker-compose.ghcr-beta.yml`
  (`IMAGE_TAG=v1.1.0-beta.N` pins a beta; default `:beta` tracks the latest).
  After the beta round passes, merge the promotion PR dev -> stable and cut
  the release tag `vX.Y.Z` on stable.
- Beta-cycle discipline: while a beta round for X.Y.Z is active, only that
  line's hotfixes merge into dev — next-minor (X.Y+1.0) work waits until
  vX.Y.Z is tagged on stable. Always tag the next beta (vX.Y.Z-beta.N+1) from
  the dev tip AFTER the hotfixes merge. Exception: if
  `git diff --name-only vX.Y.Z-beta.N..dev` touches no runtime paths (app/,
  frontend/, e2e/, Dockerfile, requirements*), the moved tip may be promoted
  and released directly. If a big next-minor PR ever cannot wait out a round,
  that is the trigger to introduce release/X.Y.Z branches (not in use yet).

## Current patch set

- `0677d31` cherry-picked as ac51b66 (from fernando/fix-psn-profile-lookup,
  FernandoOMelo): PSN sync fix — _BASE .net->.com, profile lookup on legacy
  us-prof host with universalSearch fallback, trophy names/descriptions/icons
  from the title-level endpoint, play-time sync, db repair helper, plus
  tests/test_psn.py. Supersedes PR #298 (ec346c5), whose profile route is
  refused with 403 by PSN's edge.

## Agent team (omp and Vibe)

Project-level omp config is tracked at the repo root `.omp/`:
agents in `.omp/agents/` (`batch-triage`, `dev`, `tester`, `reviewer`,
`security-reviewer`, `reviewer-strong`, `explore`), skills in
`.omp/skills/` (`gh-issues`, `workflow`, `test-loop`, `platform-sync`,
`rebase-stable`, `release-prep`, `beta-test-plan`, `deep-code-review`), model
roles and the bash/eval deny layer in `.omp/config.yml`.
Workstation facts the skills encode: `gh` is a static binary on the host
(`~/.local/bin/gh`, works plain in bash); `python3.12` and node/npm live in
the `achievist-dev` toolbox on the Kinoite workstation (`toolbox run -c
achievist-dev ...`; human setup docs in the README Development section);
podman runs on the host — in-toolbox podman is force-wrapped to remote mode;
intake is issues + PRs on this repo (Neliel999/achievist) plus issues/PRs on
upstream mayberts/achievist.

Vibe CLI config is tracked at the repo root `.vibe/`
(`config.toml`, `agents/`, `skills/`); it is
in burn-in alongside `.omp/` until `.omp/` is retired.

The two trees are maintained INDEPENDENTLY — no mechanical parity is required
while the harnesses have different maturity. Today that means: Vibe has no
`tester` agent and no `test-loop` skill (Vibe agent sessions do not run tests
locally — GitHub CI is the test gate; omp keeps the local loop), and explore
differs structurally (the Vibe side, `.vibe/agents/explore.toml`, uses the
built-in explore prompt via `system_prompt_id`). Model routing:
`.omp/config.yml` commits the team-default role names
(`@lead`/`@dev`/`@test`/`@review`/`@escalation`), their default routing
strings and the policy; personal provider/model overrides belong in the omp
global layer (`~/.omp/agent/config.yml`) and are never committed. When
`.omp/` is retired, the `.vibe/` copies are the ones that remain.
