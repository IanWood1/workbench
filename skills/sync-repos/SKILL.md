---
name: sync-repos
description: Fetch canonical public and EMU repositories, or safely fast-forward canonical default checkouts when requested.
---

<!-- Modified for Workbench from sjain-stanford/claude-workspace (Apache-2.0). -->

# Sync repositories

Resolve the workspace from this skill's physical location and load its `.envrc`.
Run `sync-projects.sh` to fetch canonical clones under `projects/` and
`projects-emu/` in parallel. It excludes task worktrees. For a fetch-only request,
do not pull, merge, reset, switch branches, or advance local defaults.
For explicit local checkout updates, use `update-projects.sh` instead; without
arguments it updates all canonical public and EMU repositories. It fetches the
live default from `upstream` (otherwise `origin`) and only fast-forwards clean
checkouts already on that branch. It preserves task worktrees and refuses
local changes, detached/topic branches, ahead/diverged history, Git operations
in progress, and ignored-file collisions. A nonzero exit means some checkouts
need attention; do not reset, stash, or switch branches to bypass the checks.
Optional project selectors limit its scope; public-only tasks must name public
projects to avoid loading private repository output.

Honor a user-specified subset by inspecting only those canonical clones and
running `git fetch --all --prune` in each selected repository. Preserve existing
remotes and account bindings. Do not infer an EMU account from the active public
GitHub login. Retry sandbox-blocked reads through the approval flow; report actual
authentication failures separately. Never print tokens.

Report successful and failed fetches. Keep internal identities, paths, and logs
in ignored local destinations. Do not publish or commit repository inventories.
Verify local branches, HEADs, and working files remain unchanged. Follow the root
Beads workflow for substantive maintenance and session handoffs.
