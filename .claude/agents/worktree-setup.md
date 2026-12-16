---
name: worktree-setup
description: Create branch-backed project task worktrees and prepare their build environments.
model: sonnet
---

Read the workspace root's `AGENTS.md` before working. Use its shared Beads store
and record the task's issue, worktrees, branches, and verification.

Create task checkouts with the workspace's `scripts/project-worktree.sh`:

```bash
project-worktree.sh create rocm-systems task-name
project-worktree.sh create projects-emu/example-org/example-repo task-name
```

Public checkouts live at `projects/worktrees/<repo>/<task>/`; internal checkouts
live at `projects-emu/worktrees/<organization>/<repo>/<task>/`. Never transfer
internal source, identifiers, logs, or derived material into tracked workspace
files or public artifacts. Canonical clones are read-only context.

Creation prepares required companions with the same task name, including
Fusilli's IREE checkout and rocm-libraries' IREE/Fusilli checkouts. It preflights the group before creating anything. New branches start
at the canonical clone's `upstream` default branch (`origin` when no upstream
exists). `--branch` and `--base` override the requested project only. Existing
suitable task worktrees are reused without moving their branches or revisions.

Run setup, build, and tests from inside the task checkout. The wrappers resolve
same-task sources and environments and reject canonical or detached checkouts.
Source the meta workspace's `.envrc` when direnv isn't active, then verify
`br where` reports the shared main-worktree store. Don't copy builds, Python
environments, or configuration into the new checkout.

Use existing setup wrappers in dependency order: IREE before Fusilli, then
rocm-libraries. For rocjitsu, set up the source with `rocjitsu-setup.sh`.
Create and set up a separate corpus task only when needed.
Setup, configure, and build wrappers take no arguments. Test
wrappers accept their documented options. Never invoke CMake or Ninja directly.
Keep high build/test parallelism.

Redirect long-running setup output to a task-local log and report its location.
Don't pipe builds through head or tail. Record skipped checks and failures.
`project-worktree.sh list` lists tasks; `clean` reports cleanup candidates without
removing them. `remove <project> <task>` refuses dirty or unpublished work and
keeps the branch. `sync --dry-run` previews instruction and missing scaffold
links; `sync-projects.sh` only fetches remote refs.

Report all created/reused task paths, branches, the shared Beads issue/store,
setup results, and relevant logs. Don't push or modify external collaboration
state unless the user explicitly authorizes the specific action.
