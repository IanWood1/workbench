# Agent workflow reference

This page holds command details for the short workflow in `AGENTS.md`.

## Beads

The main workspace's `beads/.beads/` store is shared by all task worktrees.
A fresh clone needs one-time initialization from the main workspace root.

```bash
mkdir -p beads
source .envrc
(
  cd beads
  if [ ! -d .beads ]; then
    br init --prefix bd
  fi
)
```

Existing stores are reused without resetting or creating per-task stores. In
later sessions, sourcing `.envrc` selects the shared store when direnv isn't
active. The selected store can be checked before writes.

```bash
source /path/to/workbench/.envrc
br where
```

`br where` should report the main worktree's `beads/.beads/`. Session writes use
a stable, unique actor, passed explicitly with `--actor`.

```bash
beads_actor="codex-task-name-session"
br --actor "$beads_actor" show <id>
br --actor "$beads_actor" comments list <id>
br --actor "$beads_actor" update <id> --claim
```

For a substantive task, search for an existing issue before creating one. Read its
description and comments, claim it when appropriate, and respect another owner's
claim. Create child issues only for actual delegated lanes. Add concise comments
at meaningful checkpoints or handoffs; include current revision, evidence,
validation, blockers, and exact next steps as applicable. Don't create duplicate
issues for the same friction report.

After Beads changes, the local database is flushed to JSONL.

```bash
br --actor "$beads_actor" sync --flush-only
```

This is local state; it doesn't commit, push, or publish anything. Close a completed
issue after recording the result, or leave an incomplete issue with concrete next
steps. Report IDs created or updated in the final handoff.

## Finish and external state

The final handoff records working-tree changes and validation on the current
revision. Staging and committing require a user request. Commits include `-s`.
A push or other remote write needs explicit authorization for its target and
scope. A request to prepare or implement a change alone doesn't authorize
publishing it.
