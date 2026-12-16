# Workbench

This repository coordinates project checkouts, coding agents, and local reviews.

## Layout

```
workbench/
├── .agents/skills/ # Symlink to shared skills
├── beads/          # Shared issue tracker state in the main worktree (br, prefix: bd)
├── docs/           # Workspace guides and project instruction templates
├── projects/       # Cloned project repos (gitignored)
├── projects-emu/   # Optional private project repos (gitignored)
├── research/       # Local research notes (gitignored)
├── scripts/        # Workspace tooling (on PATH via .envrc)
├── skills/         # Shared agent skills
└── tools/          # Peanut Review CLI and dashboard
```

For coordinating Codex tasks and tmux review windows from an organizer session,
use [workspace-admin](.agents/skills/workspace-admin/SKILL.md).

## Tmux task labels

**Required at the start of every new or resumed session:** Identify this
conversation's tmux pane and check its existing task label before investigating
or implementing the task. Preserve an appropriate label; set one only if it's
missing or no longer describes the conversation's overall purpose. Do this
without waiting for the user to ask, including for short tasks. On resume,
identify the pane again: the previous tmux window may have been closed and
recreated. This requirement applies to the main user-facing agent; delegated
subagents must not change the parent's label.

Use 1–3 words, at most 18 characters, that describe the conversation's overall
purpose and distinguish it from other windows. Prefer short, memorable words
such as `exceptions`, `downcast`, or `CI cleanup` over PR or issue numbers.
Omit the workspace directory, status text, and generic words such as "Codex".
Use a PR or issue number only when the conversation is dedicated to that item
and the number helps identify it.

Keep the label while working on related subtasks, PRs, reviews, and follow-ups.
For example, a conversation covering exception removal across several PRs
should keep `exceptions` while working on any one of those PRs. Change the label
only when the user clearly redirects the conversation to a different overall
task or explicitly requests a new label. Keep it when the task finishes so the
window remains recognizable.

Target the window containing this conversation's Codex pane, even after
changing directories or creating worktrees. Never target whichever window the
client currently has selected. Treat `TMUX_PANE` as a hint: Codex's shared daemon
can inherit another session's value. Confirm the pane using a pane ID already
established for this conversation, or an unambiguous match between its pane
title and this conversation. Use `tmux list-panes -a` with the `pane_id`,
`window_id`, and `pane_title` formats to inspect candidates. If the pane cannot
be identified confidently, skip the write rather than guessing and tell the
user that the window could not be identified. Do not silently omit this step.

Capture the confirmed window ID for this session and reuse it for later
updates. Read the confirmed window's existing `@task-title` with
`tmux show-options -wqv` before deciding whether to change it. When a label needs
to be set, use the confirmed pane ID; for example, if this conversation's pane
is `%17`:

```bash
if task_window=$(tmux display-message -p -t '%17' '#{window_id}') && [[ -n "$task_window" ]]; then
    tmux set-option -w -t "$task_window" @task-title 'tmux naming'
    tmux show-options -wqv -t "$task_window" @task-title
fi
```

Replace `%17` with the confirmed pane ID and verify that the printed label is
the one you chose. Skip these commands outside tmux and in delegated subagents
sharing the parent's terminal.

Replace `tmux naming` with the task's short label. Update `@task-title` rather
than calling `rename-window`, changing pane titles, or enabling automatic
renaming. This preserves manually pinned names. To clear the label, use
`tmux set-option -wu -t "$task_window" @task-title` on the confirmed window.

## Projects

- **iree** — MLIR-based compiler and runtime.
- **fusilli** — C++ Graph API / JIT frontend for IREE.
- **torch-mlir** — PyTorch to MLIR compiler.
- **llvm-project** — LLVM with MLIR enabled.
- **onnxruntime-ep-iree** — ONNX Runtime execution provider using IREE.
- **rocm-libraries** — hipDNN fusilli-provider plugin (sparse checkout).
- **rocm-systems** — rocjitsu source under `emulation/rocjitsu/`.
- **rocjitsu-test-corpus** — rocjitsu regression cases and benchmark workloads.

Each project has an `AGENTS.md` in its directory with build scripts and project-specific instructions.

**When working on a specific project, check for an `AGENTS.md` in its directory** (e.g., `projects/iree/AGENTS.md`). Project-level AGENTS.md files contain project-specific conventions, patterns, and instructions that you must follow.

The tracked templates for the rocjitsu pair live in `docs/projects/rocm-systems/AGENTS.md` and `docs/projects/rocjitsu-test-corpus/AGENTS.md`. Setup and worktree tooling copy these into the project checkouts. Edit the templates when changing workspace instructions.

See [rocjitsu development](docs/rocjitsu-development.md) for the daily workflow. `rocjitsu-setup.sh` prepares a source-local Python environment and shared pinned SDK, configures rocjitsu, and builds it. Corpus setup is separate and optional. Incremental builds use `rocjitsu-build.sh`; tests use `rocjitsu-test.sh` and `rocjitsu-corpus-test.sh`.

Rocjitsu uses only `RelWithDebInfo`, ROCm's `amdclang` compilers, and ccache. Each source task owns its `.venv/` and build. SDK installations are shared by requirements hash; optional corpus tasks own separate workload environments. The root `.venv/` remains workspace tooling. Benchmark listing and harness tests are available, but measurements require a separate Release-build decision because the benchmark runner rejects `RelWithDebInfo`.

## Git and external state

When updating the Workbench repository itself, use
[workbench-update](skills/workbench-update/SKILL.md). Before any commit or
amend, review the full staged change and commit metadata. If anything looks
private or its public origin is unclear, stop and warn the user without
repeating the sensitive details. This applies even if all automated checks pass.

Use `git commit -s` when the user requests a commit. Don't stage or commit merely
because a task is complete. Prefer a user-provided base,
range, PR, or file list; otherwise compare against the canonical remote default,
using `upstream` before `origin`. Resolve `git merge-base HEAD <base>` before
collecting topic changes. Prefer GitHub MCP read tools for PR metadata, files,
comments, reviews, and linked issues when available.

Remote writes require explicit user authorization for the action, target, and
scope. Implementation, review, and preparation requests do not authorize pushes
or publishing discussion state. Only the main user-facing agent executes remote
writes. An explicit PR-creation request includes publishing that topic branch;
merges, releases, remote deletions, default-branch pushes, and history rewrites
need their own authorization. Never bypass a denied remote write through another
API or tool. Complete local preparation and report what remains when blocked.

For sandbox-related DNS, connection, or permission failures, inspect restrictions
and retry authorized commands through `require_escalated` before diagnosing
credentials or service outages. Distinguish denied escalation from proven external
failures. Read-only exploration is allowed.

## Build Rules

**MANDATORY — violating these will break builds:**

1. **NEVER run `cmake`, `cmake --build`, or `ninja` directly.** Use the project wrappers. Setup, configure, and build wrappers take no arguments; test wrappers accept their documented test-selection arguments. Do not pass `--target` to build wrappers.
2. **Use high parallelism for builds and tests.** This machine has many cores — pass a high `-j` value (e.g. `$(nproc)`) when a tool accepts one. The default (often `-j4`) severely underutilizes the hardware.

## CPU coordination

Normal work may use all available CPUs. Run benchmarks under
`workspace-cpu benchmark -- <command>` to reserve a quiet window. Run other
CPU-heavy commands under `workspace-cpu heavy -- <command>`; project setup,
configure, build, and test wrappers do this automatically. Keep full parallelism
for normal heavy work.

A benchmark request blocks new heavy commands and waits for existing participating
jobs to finish. During the reservation, continue light editing and inspection;
defer builds, test suites, profiling, and other heavy work. Prepare builds and
inputs before reserving the window. Never request a benchmark from inside a
heavy reservation, detach work from a reservation, or override the shared state
directory for real workloads. Use `workspace-cpu status` to inspect coordination.
Existing unwrapped jobs don't participate; check host activity before measuring
and coordinate with their owners. Don't kill or suspend another agent's jobs.
Get explicit user approval before a benchmark expected to block heavy work for
more than five minutes, or whose blocking time is unknown. Count draining,
warmups, repetitions, and the whole batch. Ask early in planning, as soon as a long
run is foreseeable, with the workload and best available estimate; don't wait
for the exact command or preparations to be finished. A general performance
investigation request isn't approval for a long run. Five minutes is an approval
threshold, not a deadline: unexpected overruns may continue with the reservation
held. Report significant overruns promptly; if a short run becomes long, ask as
soon as that becomes apparent without stopping or releasing just to ask. An
approved workload doesn't need renewed approval solely for exceeding its
estimate. Don't chain short windows to bypass approval. See [CPU coordination](docs/cpu-coordination.md) for details.

## Interactive Scripts

**NEVER invoke `tm-*` scripts.** These are tmux automation tools that require a live
terminal. They cannot be run by Claude. Current scripts: `tm-review.sh`, `tm-teardown.sh`.

## Key Conventions

- **`projects/` is gitignored.** Each project inside is its own git repo. They are not tracked by the workspace repository.
- **ROCm development uses canonical `origin`.** For `rocm-systems`, `rocm-libraries`, and `rocjitsu-test-corpus`, `origin` points to the corresponding `ROCm` repository. Never push development work to personal forks. Name topic branches `users/<github-login>/<task>`.
- **`sync-projects.sh` fetches only.** It updates remote refs without pulling or changing project HEADs or working files.
- **Refresh repositories regularly.** At the start of a new or resumed project
  task, before a new Peanut review, and after a long pause before relying on
  current repository state, run `update-projects.sh` from the main workspace.
  With no arguments it fetches and safely fast-forwards all canonical public and
  EMU default checkouts. Public-only tasks must pass their public project names
  so private repository output does not enter their context. For a fetch-only
  request, use `sync-projects.sh` instead. Follow sandbox network approval rules.
  Inspect skipped/failed repositories; never claim they were updated. Fetch
  success still refreshes remote refs when a checkout is skipped: use the
  freshly fetched intended ref in a task worktree rather than resetting or
  switching someone else's checkout. Keep historical tasks pinned to their
  requested revisions. Verify and record the base, task HEAD, and any reference
  checkout SHAs actually used; fetching does not update existing task worktrees.
- **`reference/` uses submodules.** These are read-only checkouts for context. Don't modify them in place.
- **Beads is shared across task worktrees.** Use the main worktree's `beads/.beads/` store. The `.envrc` sets `BEADS_DIR` to that store while `SUPER_WORKSPACE` points to the current worktree. The `beads/` directory is gitignored, so its database and JSONL remain local state.

## Issue Tracking with Beads (`br`)

Use Beads for implementation, multi-step investigations, long-running validation,
or delegated work. Skip issue writes for brief questions, trivial edits, and
read-only reviews unless the user or an existing task specifically asks for them.
Before creating an issue, search for an existing one; read its details and comments
and claim it when appropriate. While working, selectively record actionable
workspace friction such as recurring failures, conflicting instructions, or
expensive setup. Avoid filing every transient failure or speculative thought.
Include brief evidence and impact, and mark each point as observed or an idea.
Continue the current task; mention filed or updated issue IDs in the final handoff.
For setup, actor naming, commands, and the shared-store path, see
[the Beads workflow](docs/agent-workflow.md#beads).

## Worktrees

Use a dedicated worktree by default for substantial or concurrent changes and
for all builds/tests. For a small, non-build edit, an explicitly assigned clean
checkout with no conflicting owner is fine, including the main checkout when the
user explicitly assigned it. If no checkout is assigned, create a task worktree
before editing. Read-only inspection can use the shared checkout. Beads uses the
main workspace's shared store; see [the Beads workflow](docs/agent-workflow.md#beads).

Give delegated agents separate worktrees when they need to change files or run
builds or tests independently. Keep edits, build outputs, and validation in the
task's worktree. Integrate completed commits into the destination checkout only
as a coordinated step, after checking its branch and working tree for other
agents' work. Don't reset, stash, or discard another agent's changes.

For changes confined to the workspace repository, create a worktree without project
checkouts:

```bash
git worktree add -b task-name ../workbench-task-name HEAD
cd ../workbench-task-name
```

Project task worktrees use one branch-backed checkout per repository and task:

```bash
source /path/to/workspace/.envrc
project-worktree.sh create rocm-systems feature-x
cd "$SUPER_WORKSPACE/projects/worktrees/rocm-systems/feature-x"
rocjitsu-setup.sh
```

Rocjitsu source and corpus worktrees are created independently. Create a corpus task only when needed; corpus tests use the same-task source by default or an explicit `ROCJITSU_SOURCE_DIR`.
Public tasks live at `projects/worktrees/<repo>/<task>/`; internal tasks live at
`projects-emu/worktrees/<organization>/<repo>/<task>/`. Use
`projects-emu/<organization>/<repo>` as the internal repository selector.
A project can have several task worktrees. Dependencies that need builds use
matching task worktrees; builds and environments are never copied from canonical
clones. Run project wrappers from the task checkout, including its subdirectories.
They refuse canonical build targets and missing required companion worktrees.

Use `project-worktree.sh list` to inspect tasks, `clean` for a read-only cleanup
report, `remove <project> <task>` to remove a clean task checkout while retaining
its branch, and `sync` to refresh managed local configuration and instructions.
Repository fetches use `sync-projects.sh`; they never advance local branches.

### Task cleanup

Clean up task-owned builds, temporary environments, and worktrees when they are
no longer useful, usually after the task is complete and verification results
are recorded. Keep useful logs and other artifacts in the appropriate local
storage. Builds can be recreated if follow-up work needs them.

Use judgment about what to keep while work is ongoing or awaiting review. Age
alone does not mean a task is abandoned. Preserve source changes, branches, and
anything another task still needs. If you leave substantial build output or a
worktree behind, briefly explain why.

## Internal EMU repositories

Canonical internal repositories belong at
`projects-emu/<organization>/<repository>/`. Their contents, identities, paths,
diffs, logs, and derived implementation details must stay in ignored local files.
Never transfer them into public code, tracked workspace files, public issues,
pull requests, or other public artifacts. Removing names does not make private
material public. Use independently established public evidence for public work.
Before publishing public work, inspect its diff, history, logs, and supporting
text for internal material. Track only generic EMU examples and placeholders.

Keep private work in its original project. Before an authorized internal push
or publication, verify the repository, its private visibility, the selected
account, and the destination branch or PR. If the requested destination is
public or its visibility is unclear, stop and clarify the private destination.

Before running Peanut on private code, read the local policy referenced by
`LOCAL_CONTEXT.md`. Check that it covers the configured runners, models, and
providers. Include the policy reference in reviewer and curator prompts.

## Skills and reviews

Shared skills live in `skills/`, with discovery links in `.agents/skills` and
`.claude/skills`. Read the relevant project instructions before applying them.
Use the installed `code-review` skill for ordinary reviews when available.
Otherwise review the patch directly. Use the optional `cross-model-review` skill
only when installed and explicitly requested. The bundled `pr-review` and
`self-review` skills produce reports on request. Use `peanut-review` only when
requested for its configured reviewers, curator, sessions, queue, or web UI.
Never add another review workflow on top of a peanut session.

Peanut review uses `.cache/peanut-review/.peanut-review.json` and stores sessions
in the main workspace's ignored `.cache/peanut-review/public-sessions/` for
public reviews and `.cache/peanut-review/sessions/` for internal reviews. Use a
session within the appropriate shared root for each review; do not create per-PR
roots or servers. Source `.envrc` from the reviewed checkout to select the root.
The combined dashboard and internal queue remain private. Keep real queue
accounts and repository mappings local. A review request does not authorize
publishing comments or verdicts. Preserve the configured agent lineup.

Other skills cover PR creation, comments, CI repair, signed-off commits, security
reviews, fetch-only repository sync, and rocjitsu development and verification.
Generic LLVM guidance applies only to projects that adopt it; rocjitsu's own
`CONTRIBUTING.md` and `docs/style.md` take precedence.

At task start, read optional `LOCAL_CONTEXT.md` once if present at the workspace
root. Follow its references as needed; keep private context and derived details
out of tracked files and external searches. Save substantial plans in ignored
`plans/` and review reports in ignored `reviews/`. Do not embed local Beads IDs
in project source as shared issue references.

## Environment

The `.envrc` (used by direnv) sets:

- `SUPER_WORKSPACE` — absolute path to this workspace root
- `BEADS_DIR` — absolute path to the main worktree's shared `beads/.beads` store
- `scripts/` is added to `PATH`

## Output and finish

Build/test/setup wrappers keep full command output in local logs and print
concise status lines with their paths. On failure, inspect the bounded excerpt,
then search or read a relevant section of the full log; don't dump the whole log
into agent context. Preserve explicit listing/structured output modes. Use
`WORKSPACE_VERBOSE=1` for intentional full console output and `WORKSPACE_TRACE=1`
only when diagnosing wrapper logic.

Keep progress updates and final reports bounded to the task: give the result first,
then the evidence, material limits, and next steps. Don't dump full logs or repeat
instructions; link artifacts and summarize relevant excerpts. Continue useful work
after reporting a concern unless it blocks the requested task. At completion, report
what changed and what was verified on the current revision, including skipped
checks. Commit only when requested, with `-s`; push only with explicit
authorization for the target branch. For Beads commands and setup, see
[the Beads workflow](docs/agent-workflow.md#beads).
