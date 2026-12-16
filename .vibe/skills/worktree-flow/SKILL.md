---
name: worktree-flow
description: Git worktree/branch discipline for Achievist: Vibe-managed worktrees (`vibe --worktree`, under $VIBE_HOME/worktrees) off dev, one conventional commit per fix, PRs base dev, branch pushes/PRs ungated (user judges PRs), tag pushes lead-executed (allowlisted for the lead only).
---

From AGENTS.md (canonical). AGENTS.md is deliberately agnostic about where
worktrees live — the skills are the sole source of truth for worktree placement:
this skill for Vibe sessions (Vibe-managed worktrees), `.omp/skills/worktree-flow`
for omp sessions (sibling worktrees in the group folder).

- Main clone: `~/Projects/Achievist/achievist`, checked out on `dev`
  (`~/Projects/achievist` is a symlink to it). NEVER commit on the
  `main`/`dev`/`stable` checkouts directly. `main` is a fast-forward-only mirror
  of upstream — never commit there at all.
- Work happens in a VIBE-MANAGED worktree, not a sibling of the main clone: from
  the main clone run `vibe --worktree <topic>` (an explicit name becomes the
  branch; an omitted name is derived from the prompt, with a random slug as
  fallback). The checkout lands under `$VIBE_HOME/worktrees/<repo-bucket>/<topic>/`
  (default `~/.vibe/worktrees/`). New branches start from the remote's advertised
  default branch after a fetch — verify with `git ls-remote --symref origin HEAD`
  (this repo: dev, so the branch is off dev as required; do not rely on the
  local `origin/HEAD` symref, which may be stale).
- The managed worktree is implicitly trusted FOR THE SESSION that created it
  (`--worktree` grants workspace trust for the session): edits/tests inside it are
  not ask-gated, and the in-repo `.vibe/` deny layer loads because the checkout
  is trusted. Trust is NOT persisted: a fresh `vibe` started inside the worktree
  prompts once (the trust prompt targets the worktree, the closest `.git`
  ancestor), then the decision persists in `~/.vibe/trusted_folders.toml`.
- The session registers a holder under `$VIBE_HOME/worktrees/.claims/`, so
  background retention cleanup cannot reap the worktree while it is in use.
  Inactive worktrees are snapshotted to `refs/vibe/reaped/<name>-<sha>` before
  removal, and a dirty worktree is only removed after asking.
- One fix = one small conventional-commit (`fix(psn): ...`, `feat(...):`,
  `ci(...):`, `docs(...):`). Never squash divergent changes into one commit.
- Branch pushes and PR creation are NOT ask-gated: push the branch and open
  the PR when the work is finished; the user validates or refuses the PR.
  TAG pushes are lead-executed (allowlisted for the lead only in
  `.vibe/config.toml`; they trigger releases). Workers never tag or push.
- Topic branches are opened as PRs against dev (base dev — dev is the repo
  default branch); the user reviews and merges on GitHub. dev is PR-only —
  branch protection on origin/dev blocks direct pushes. After the PR merges,
  delete the branch locally and on origin and remove the managed worktree
  (`git worktree remove` — git mechanics across worktrees may be done from any
  session).
- stable accepts ONLY the promotion PR from dev (head=dev), enforced by the
  `stable-pr-guard` check in test.yml plus branch protection (green checks;
  review count is 0 because a single maintainer cannot self-approve — the
  merge click is the human gate). Never open any other PR against stable.
- When upstream moves, use the `rebase-stable` skill instead of merging.
- Cross-session rule: programmatic `vibe -p` runs untrusted (the deny layer does
  not load) — never spawn it inside a worktree. Use an interactive session in
  the worktree; bounded one-shot automation may run `vibe --trust -p "..."` from
  the worktree cwd, and never for deny-layer-covered actions.
