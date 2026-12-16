---
name: rocjitsu-build-test
description: Build and verify rocjitsu through workspace wrappers, selecting tests by changed subsystem and risk.
---

<!-- Modified for Workbench from sjain-stanford/claude-workspace (Apache-2.0). -->

# Build and verify rocjitsu

Read the workspace `AGENTS.md`, active project instructions, `CONTRIBUTING.md`,
and `docs/style.md`. Run from the registered branch-backed task checkout after
sourcing the workspace `.envrc`. Keep source build/environment paths in the task checkout; never build canonical
clones. Corpus worktrees are optional and own separate environments.

## Setup, configure, and build

For a new source task, `rocjitsu-setup.sh` prepares its Python environment and SDK,
then configures and builds the project.

```bash
rocjitsu-setup.sh
```

For an existing task, choose only the step needed: use `rocjitsu-env-setup.sh` to
refresh Python tools/SDK without building, `rocjitsu-configure.sh` when build
configuration needs refreshing, or `rocjitsu-build.sh` for an incremental build.
These wrappers take no arguments:

```bash
rocjitsu-configure.sh
rocjitsu-build.sh
```

Setup prepares the source task `.venv/` with editable amdisa and development tools,
and a shared requirements-keyed ROCm SDK. Configure and build use `RelWithDebInfo`, ROCm amdclang/amdclang++,
ccache, testing enabled, and high parallelism. LTO and sanitizers remain disabled.
Run these wrappers without arguments. Never invoke CMake or Ninja directly.
Don't install the older `requirements-rocm.txt` alongside the pinned corpus SDK.

## Select tests

Use [the verification matrix](references/verification-matrix.md) to select focused
checks, then widen coverage when the change warrants it:

```bash
rocjitsu-test.sh -R '<affected-regex>'
rocjitsu-test.sh
# Optional: create/setup a corpus task first; use ROCJITSU_SOURCE_DIR for a different source task.
rocjitsu-corpus-test.sh --rerun-failed --warn-perf
```

From the task source tree, activate its source environment for amdisa:

```bash
source "$SUPER_WORKSPACE/projects/worktrees/rocm-systems/$task/.venv/bin/activate"
cd "$SUPER_WORKSPACE/projects/worktrees/rocm-systems/$task/emulation/rocjitsu"
python -m pytest lib/python/amdisa/tests -x -n "$(nproc)"
./scripts/generate-amdisa.sh
```

Set `task` to the matching task directory name. Keep generator changes with all
regenerated output. Run pre-commit on changed files from the rocm-systems root.
Read actual test names from the checkout rather than guessing. Never mask
failures by broadening exclusions, increasing timeouts, or disabling tests.
A successful rerun doesn't erase a first-pass corpus failure.

## Additional qualification

Sanitizer, clang-tidy, install-tree, or alternate build modes require a separate
wrapper-supported build decision; the matrix describes relevant coverage, not
permission to invoke CMake directly. Benchmark listing and harness tests are
available, but measurement requires Release and is deferred under the workspace's
RelWithDebInfo policy. Don't claim a performance improvement from one timing.

Report the revision, checkout, configuration, actual commands and results, ROCm/HIP
test availability, artifact locations, and skipped checks. Local tests do not
establish that remote CI passed.

## CPU coordination

Workspace wrappers reserve heavy work automatically without limiting parallelism.
Wrap direct heavy tests or profiling with `workspace-cpu heavy -- <command>`.
Prepare binaries and inputs before running measurements under
`workspace-cpu benchmark -- <command>`. That reservation waits for participating
heavy jobs to finish and blocks new ones. Keep light work going during another
agent's reservation. Don't nest a benchmark inside a heavy reservation or detach
children. Check host activity for unwrapped jobs before trusting results. See
`$SUPER_WORKSPACE/docs/cpu-coordination.md` for details.

Before acquiring a reservation expected to block heavy work for more than five
minutes, or whose duration is unknown, get explicit user approval for the workload
and expected blocking time. Count draining, warmups, repetitions, and the full
batch. Ask early in planning, with the workload and best available estimate;
don't wait for preparations or the exact command. Five minutes is an approval
threshold, not a deadline. Unexpected overruns may continue with the reservation
held. Report significant overruns promptly; if a short run becomes long, ask as
soon as that is apparent without stopping or releasing just to ask. An approved
workload doesn't need renewed approval solely for exceeding its estimate. Don't
chain short reservations to bypass approval.
