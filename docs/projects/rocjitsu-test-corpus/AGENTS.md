# rocjitsu-test-corpus

This checkout provides regression cases and benchmark workloads for a selected rocjitsu source build, defaulting to `$SUPER_WORKSPACE/projects/worktrees/rocm-systems/<task>/emulation/rocjitsu/`.

## Setup and tests

Use the workspace scripts after sourcing its `.envrc`:

```bash
rocjitsu-corpus-setup.sh # Prepare this checkout's Python environment
rocjitsu-corpus-test.sh --rerun-failed --warn-perf
```

The corpus test wrapper runs rocjitsu's `tests/corpus/run-corpus-tests.sh` from this checkout. It supplies the selected launcher, shared SDK, and source directory and forwards the runner's existing options, including `--workers`, timeout options, and failed-test reruns. A successful rerun doesn't erase a failure from the first pass.

Run from this corpus task checkout. To use a source task with a different name, set `ROCJITSU_SOURCE_DIR` to its `emulation/rocjitsu/` directory. The wrapper uses that source's `build/` directory. Corpus setup does not require a source checkout; testing requires a configured and built source task.

Artifacts live in `.pytest-artifacts/`; per-target pytest caches live in `.pytest-cache/`. Keep pytest artifacts under this repository: the harness rejects artifact paths outside it.

## Python environment

This checkout owns `.venv/`. Setup uses Python 3.12 and uv with a shared download cache and hardlinks where the filesystem supports them. Source builds own separate environments; the SDK is shared by requirements hash. The workspace root `.venv/` remains separate.

Setup installs the GPU versions pinned by `benchmarks/requirements.txt` and regular corpus Python requirements. Editable amdisa and development tools belong to the source environment. Don't also install the older SDK pins from `requirements-rocm.txt`.

For collection or harness tests, activate the environment explicitly:

```bash
source .venv/bin/activate
python -m pytest tests/test_corpus.py --collect-only
python -m benchmarks.runner --list
python -m pytest -q tests/test_benchmark_*.py -n "$(nproc)"
```

The selected rocjitsu build uses `RelWithDebInfo`. Benchmark measurement requires Release and is deferred; listing and harness tests don't measure simulator performance.

## Build and repository rules

Never invoke `cmake`, `cmake --build`, or `ninja` directly. Let the test harness prepare corpus builds through its existing adapters. Don't rebuild external Tensile toolchains or extract packaged HSACO corpora as routine workspace setup.

This clone is independent of the original repository under `~/work/`. Preserve investigations and previous artifacts where they are. Project task worktrees are branch-backed; run wrappers from the task checkout. Remote writes require explicit authorization from the user for the specific action and target.

The workspace-owned template for this file is `docs/projects/rocjitsu-test-corpus/AGENTS.md` in the super repository. The daily guide is `docs/rocjitsu-development.md`.

## CPU coordination

Normal work may use all CPUs. Workspace setup/build/test wrappers automatically
coordinate heavy work. Wrap other heavy commands with
`workspace-cpu heavy -- <command>` and measurements with
`workspace-cpu benchmark -- <command>`. A benchmark blocks new heavy jobs and
waits for running participating jobs to finish. Build and prepare inputs first;
reserve only the measurement window. Continue light work while another agent
benchmarks. Keep commands in the foreground, and don't nest a benchmark inside a
heavy reservation. Unwrapped jobs don't participate: check machine activity
before trusting results. Get explicit user approval before a reservation expected
to block heavy work for more than five minutes or whose duration is unknown;
count draining, warmups, repetitions, and the full batch. Ask early in planning,
with the workload and best available estimate, without waiting for preparations
or the exact command. Five minutes is an approval threshold, not a deadline.
Unexpected overruns may continue with the reservation held. Report significant
overruns promptly; if a short run becomes long, ask as soon as that is apparent
without stopping or releasing just to ask. An approved workload doesn't need
renewed approval solely for exceeding its estimate. Don't chain short
reservations to bypass approval. See `$SUPER_WORKSPACE/docs/cpu-coordination.md`.
