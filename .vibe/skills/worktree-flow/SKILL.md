---
name: worktree-flow
description: Git worktree/branch discipline for the achievist fork: sibling worktrees off dev, one conventional commit per fix, PRs base dev, branch pushes/PRs ungated (user judges PRs), tag pushes lead-executed (allowlisted for the lead only).
---

From AGENTS.md (canonical):

- Main clone: `~/Projects/Achievist/achievist`, checked out on `dev`
  (`~/Projects/achievist` is a symlink to it).
- Work happens in a SIBLING worktree under the group root:
  `cd ~/Projects/Achievist/achievist && git worktree add ../<topic> -b <topic> dev`
- NEVER commit on the `main`/`dev`/`stable` checkouts directly. `main` is a
  fast-forward-only mirror of upstream — never commit there at all.
- One fix = one small conventional-commit (`fix(psn): ...`, `feat(...):`,
  `ci(...):`, `docs(...):`). Never squash divergent changes into one commit.
- Branch pushes and PR creation are NOT ask-gated: push the branch and open
  the PR when the work is finished; the user validates or refuses the PR.
  TAG pushes are lead-executed (allowlisted for the lead only in
  `.vibe/config.toml`; they trigger releases). Workers never tag or push.
- Topic branches are opened as PRs against dev (base dev — dev is the repo
  default branch); the user reviews and merges on GitHub. dev is PR-only —
  branch protection on origin/dev blocks direct pushes. After the PR merges,
  delete the branch locally and on origin.
- stable accepts ONLY the promotion PR from dev (head=dev), enforced by the
  `stable-pr-guard` check in test.yml plus branch protection (green checks;
  review count is 0 because a single maintainer cannot self-approve — the
  merge click is the human gate). Never open any other PR against stable.
- When upstream moves, use the `rebase-stable` skill instead of merging.
- Cross-worktree handoff: Vibe sessions are cwd-scoped and file scope anchors at
  the session root, so editing/testing files inside ANOTHER worktree always
  triggers permission prompts. Git mechanics across worktrees (add/remove,
  branch ops, rebase plumbing) may be done from any session; anything that
  touches files inside a different worktree ends the turn with a handoff
  instead — tell the user to run `cd ~/Projects/Achievist/<topic> && vibe`
  (interactive: the trust prompt happens once and then persists, the
  checkout's in-repo `.vibe/` deny layer loads, and `--continue` is scoped to
  that folder). Bounded one-shot automation may run `vibe --trust -p "..."`
  from the worktree cwd, only inside the trusted `~/Projects/Achievist`
  ancestor, and never for deny-layer-covered actions. Never spawn a plain
  `vibe -p` in another worktree (programmatic mode runs untrusted — the deny
  layer does not load), and don't use `vibe --worktree NAME` for this: that
  creates Vibe-managed worktrees under `$VIBE_HOME/worktrees`, unrelated to
  these sibling worktrees.
