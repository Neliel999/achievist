---
name: workflow
description: In-worktree workflow for Achievist agent sessions (Vibe and omp). Run from a user-created git worktree (manual `git worktree add`, Zed create-worktree, or `vibe --worktree`), given a GitHub issue number or a task description. One conventional commit per fix, PRs base dev (dependent PRs stack on their parent PR's branch), branch pushes/PRs ask-gated and lead-executed (user judges PRs), tag creation lead-executed (allowlisted for the lead only), tag push ask-gated (user approves).
---

From AGENTS.md (canonical). AGENTS.md is deliberately agnostic about where
worktrees live. This skill governs the work INSIDE a worktree; it does not
create one — the user creates the worktree by any means (manual
`git worktree add`, Zed's create-worktree, or `vibe --worktree <topic>`) and
starts the session from the worktree root.

- Session placement:
  - Vibe: run Vibe with the worktree root as cwd (`cd <worktree> && vibe`) so
    the session workdir IS the worktree — file ops inside it are then
    in-scope and not ask-gated. First launch in a fresh worktree prompts for
    trust once (the worktree is the closest `.git` ancestor), then the
    decision persists in `~/.vibe/trusted_folders.toml`; the in-repo `.vibe/`
    deny layer loads because the checkout is trusted. `vibe --worktree` grants
    the same trust for the spawning session, but note the session workdir
    still stays the launch directory — only trust moves, not file scope.
    Vibe-managed worktrees live under `$VIBE_HOME/worktrees/<repo-bucket>/<name>/`
    (the root is only movable via the `VIBE_HOME` env var, never from project
    config); the using session registers a holder under
    `$VIBE_HOME/worktrees/.claims/`, so retention cleanup cannot reap it
    while in use; inactive ones are snapshotted to `refs/vibe/reaped/<name>-<sha>`
    before removal. Sibling/Zed worktrees live under `~/Projects/Achievist/`.
  - omp: the user creates a SIBLING worktree in the group folder before
    starting the session:
    `cd ~/Projects/Achievist/achievist && git worktree add ../worktrees/achievist/<topic> -b <topic> dev`
    (`~/Projects/achievist` is only a symlink to the main clone). This skill
    never creates the session's own worktree. The global workflow-guard exempts
    `~/Projects/Achievist/worktrees/` as a worktree base (same Layer-A
    exemption as `~/.omp/wt`): agent sessions and dev subagents running from
    inside it may run git mutations (worktree add, add, commit, branch, checkout)
    directly in bash — no eval/commit-namespace hop, no IRC unblock
    round-trip. When the lead fans out multiple dev agents, it creates one
    worktree per agent inside that base directly in bash — prompt-free under
    the same exemption — and each agent commits in its own worktree; the lead
    then cherry-picks the per-agent commits onto the topic branch. (The
    session's own worktree is still created by the user before the session
    starts.)
    Worktrees placed elsewhere (legacy siblings directly under
    `~/Projects/Achievist/<topic>`) and the main checkout
    (`~/Projects/Achievist/achievist`) are NOT exempt; never commit on the
    latter. The repo deny gates (pr merge/close, release delete/upload,
    tag -d/-f/--force, push upstream/fernando/--tags/refspec deletes) and
    the push prompt stay in force everywhere, worktrees included.
    never creates the session's own worktree. The global workflow-guard exempts
    `~/Projects/Achievist/worktrees/` as a worktree base (same Layer-A
    exemption as `~/.omp/wt`): agent sessions and dev subagents running from
    inside it may run git mutations (worktree add, add, commit, branch, checkout)
    directly in bash — no eval/commit-namespace hop, no IRC unblock
    round-trip. When the lead fans out multiple dev agents, it creates one
    worktree per agent inside that base directly in bash — prompt-free under
    the same exemption — and each agent commits in its own worktree; the lead
    then cherry-picks the per-agent commits onto the topic branch. (The
    session's own worktree is still created by the user before the session
    starts.)
    Worktrees placed elsewhere (legacy siblings directly under
    `~/Projects/Achievist/<topic>`) and the main checkout
    (`~/Projects/Achievist/achievist`) are NOT exempt; never commit on the
    latter. The repo deny gates (pr merge/close, release delete/upload,
    tag -d/-f/--force, push upstream/fernando/--tags/refspec deletes) and
    the push prompt stay in force everywhere, worktrees included.
- Input: a GitHub issue number (`gh issue view <N> -R Neliel999/achievist`, or
  an upstream mayberts/achievist issue) or a plain task description. Work ONLY
  on that slice in this worktree.
- NEVER commit on the `main`/`dev`/`stable` checkouts. `main` is a
  fast-forward-only mirror of upstream — never commit there at all. The
  worktree branch is off `dev` (verify with `git ls-remote --symref origin HEAD`;
  this repo: dev — do not rely on a stale local `origin/HEAD`).
- One fix = one small conventional-commit (`fix(psn): ...`, `feat(...):`,
  `ci(...):`, `docs(...):`). Never squash divergent changes into one commit.
- Branch pushes and PR creation are ask-gated (one prompt each; the lead
  executes them): the PR targets dev (base dev — the repo default branch) —
  UNLESS it depends on another open PR, in which case it targets that parent
  PR's head branch instead (a GitHub stack, per AGENTS.md "PR stacks": the
  diff shows only its own commit, review stays scoped, merge bottom-up; when
  the parent merges and its branch is deleted, GitHub auto-retargets the
  child to dev — then force a fresh CI run, close+reopen or rerun, because a
  base retarget does not reliably retrigger the pull_request event; verified
  on #220 stacked on #217); the user reviews and merges on GitHub. The PR body must follow
  `.github/pull_request_template.md` — in particular a filled
  `## Reviewer verdict` section with `Reviewer pass completed: [x]` once the
  reviewer pass has no unresolved blocking findings; the `review-verdict-guard`
  CI check (test.yml) fails the PR without it. dev is PR-only — branch
  protection on origin/dev blocks direct pushes. After the PR merges, delete
  the branch locally and on origin and remove the worktree. The lead CREATES
  release tags (allowlisted for the lead only in `.vibe/config.toml`); the tag
  PUSH is ask-gated — the user approves it (it triggers the release pipeline).
  Workers never tag or push.
- stable accepts ONLY the promotion PR from dev (head=dev), enforced by the
  `stable-pr-guard` check in test.yml plus branch protection. Never open any
  other PR against stable.
- When upstream moves, use the `rebase-stable` skill instead of merging.
- Cross-session rule (Vibe only): programmatic `vibe -p` runs untrusted (the
  deny layer does not load) — never spawn it inside a worktree. Use an
  interactive session in the worktree; bounded one-shot automation may run
  `vibe --trust -p "..."` from the worktree cwd, and never for
  deny-layer-covered actions.

## Orchestrator discipline (omp; the main session is the lead)

The main interactive session boots on the @lead model and IS the
orchestrator — there is no separate lead persona to spawn. This section is
the single home of the orchestrator's dispatch policy for omp sessions.

- Intake: read the issue fully with the `gh-issues` skill before dispatching
  — a summary can drop critical context. For batch intake ("process all
  open issues", "triage everything open") spawn the batch-triage agent ONCE:
  it absorbs the bulk reading in its own bounded context and returns a
  condensed structured table plus a dispatch proposal; issue bodies never
  enter this transcript. Judge its table here, then dispatch approved
  slices per the policy below.
- Explore-first: bulk reading never happens in this session. Locating code,
  greps, multi-file reads, log scans and any "how does X work"
  reconnaissance go to a scout/explore subagent (@test tier), which absorbs
  the raw bytes in its own cheap context and returns condensed findings with
  file:line evidence; fan independent scouts in one task call, never
  serialized. Read inline only the decisive artifact — the exact small
  snippet, diff hunk or config value that must be judged here (and verify a
  scout's paraphrase before it goes into a commit, PR note or user report).
- Implementation never happens in this session either: edit/write/test-fix
  loops go to a dev task agent per slice, each in its own fresh context —
  dev runs only the narrowest check that covers its change; full
  orchestrated suite runs are dispatched to the tester agent.
- Dispatch: fan out with ONE task call — shared context (repo rules + the
  issue summary), one item per self-contained slice, each item naming its
  agent and owning disjoint files. At most ONE writer (dev) per worktree at
  a time — disjoint files do not isolate the git index, so concurrent dev
  agents can mix commits; parallel items are for read-only agents (explore,
  reviewers) only. At most one nesting level below this session (omp caps
  recursion at depth 2).
- Review gates: a change touching app/*_auth.py, ratelimit.py, backup.py,
  cookies/sessions, credential storage, any server-side URL fetch or
  image-proxy endpoint, any per-user data endpoint, or any new external API
  client MUST include a security-reviewer pass. A change touching
  identity/merge SQL (deck grouping, canonical_game_id, COALESCE merge
  keys, igdb ids), auth/crypto/session or credential-storage paths, or
  adding a server-side fetch/image-proxy route MUST include a
  reviewer-strong second pass; the PR gate requires BOTH passes clean. (The
  baseline reviewer pass before any PR is already required above, enforced
  by review-verdict-guard.)
- Collection: re-dispatch an unusable or schema-missing result once; if it
  fails again, report it to the user instead of retrying.
- Upstream-sync signals are never dispatched as feature work: this session
  runs the `rebase-stable` skill itself; if the rebase conflicts, stop and
  report — never force.
