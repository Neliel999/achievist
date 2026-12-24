---
name: rebase-stable
description: Rebase procedure when upstream mayberts/achievist moves (upstream-sync signal): fetch upstream, fast-forward main, rebase dev onto main, verify via CI on a scratch branch (workflow_dispatch; no local tests in Vibe), then promote dev -> stable via PR; report the patch diff before any push. Executed by the lead itself, never dev.
---

From AGENTS.md. Trigger: an `upstream-sync`-labeled item (see gh-issues) or
`git fetch upstream main && git rev-list --count origin/main..upstream/main` > 0.
Executor: the LEAD runs this procedure itself — it makes no file edits, and
every push is ask-gated. Never hand it to dev: worker profiles deny rebase/push,
and dev never touches the main/dev/stable checkouts. Run on the MAIN clone
(`~/Projects/Achievist/achievist`) — the sanctioned exception to the worktree
rule.

```sh
cd ~/Projects/Achievist/achievist
git fetch upstream main
# main is a fast-forward-only mirror — never commit on it
git checkout main && git merge --ff-only upstream/main && git push origin main   # branch push: ask-gated, lead-executed
# rebase the integration branch
git checkout dev && git rebase main
# drop patches upstream superseded (git rebase does this automatically when
# the patch-id matches; verify none of our labeled patches conflict semantically)
```

If the rebase CONFLICTS, STOP — conflicts are the user's to resolve (the lead
has no edit tools and dev may not rebase). Report the conflicting files in the
lead's `report` and stop; never force.

- Vibe sessions do NOT run tests locally. Verify the rebased dev via CI BEFORE
  force-pushing it: `git push origin dev:refs/heads/rebase-check`, then
  `gh workflow run Tests --ref rebase-check -R Neliel999/achievist` and
  `gh run watch <run-id>` (workflow_dispatch — a scratch PR would conflict
  with dev and pull_request CI does not run on conflicting PRs). Proceed with
  the force-push below only when that run is green.
- Report the resulting patch set BEFORE any push:
  `git log origin/main..dev --oneline` and `git diff origin/main...dev --stat`.
- Current carried patch: ac51b66 (PSN sync fix, supersedes upstream PR #298).
- Branch protection makes dev PR-only, but this procedure is the sanctioned
  exception: after the rebase, push dev with `git push --force-with-lease
  origin dev` (branch pushes are ask-gated, but always report the patch
  set first — see above). Pin
  `--force-with-lease=refs/heads/dev:<old-sha>` because pushing via the HTTPS
  URL does not update refs/remotes/origin/dev.
- stable is NOT rebased or pushed directly anymore: after dev is rebased and
  green, promote with a PR dev -> stable (base stable, head dev) — the only PR
  stable accepts (stable-pr-guard). Merge it on GitHub; then cut the next tag
  on the branch the tag rules require (prerelease `vX.Y.Z-beta.N` on dev,
  release `vX.Y.Z` on stable).
- Tag pushes are ask-gated (the user approves — they publish releases); branch
  pushes and PR creation are ask-gated too (lead-executed).
