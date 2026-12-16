# rocm-systems: rocjitsu development

Rocjitsu source lives in `emulation/rocjitsu/`. Keep the full repository checkout: ISA generation also reads `shared/machine-readable-isa/isa/`.

## Build and test

Use the workspace scripts on PATH after sourcing the workspace `.envrc`:

```bash
rocjitsu-setup.sh       # Prepare source tools and shared SDK, configure, and build
rocjitsu-configure.sh   # Refresh the RelWithDebInfo configuration
rocjitsu-build.sh       # Incremental build of the normal default targets
rocjitsu-test.sh        # CTest; accepts options such as -R REGEX
rocjitsu-corpus-test.sh # Optional corpus matrix; create and set up a corpus task first
```

Never invoke `cmake`, `cmake --build`, or `ninja` directly. Run setup, configure, and build wrappers with no arguments. The wrappers select ROCm `amdclang`/`amdclang++`, use ccache and high parallelism, enable testing, and disable LTO and sanitizers.

Build output and compile commands are in `emulation/rocjitsu/build/`. The Python environment is `.venv/` at this source worktree's root. The SDK lives in a shared requirements-keyed cache under `~/.cache/rocjitsu/sdk/`. Don't reuse another worktree's CMake cache or editable amdisa installation.

## Python and ISA generation

Follow `emulation/rocjitsu/CONTRIBUTING.md` and `emulation/rocjitsu/docs/style.md`. Edit the amdisa generator instead of generated ISA or DBT files. Set `task` to your task directory name, then activate the source environment for manual Python commands:

```bash
source "$SUPER_WORKSPACE/projects/worktrees/rocm-systems/$task/.venv/bin/activate"
cd "$SUPER_WORKSPACE/projects/worktrees/rocm-systems/$task/emulation/rocjitsu"
python -m pytest lib/python/amdisa/tests/ -x -n "$(nproc)"
./scripts/generate-amdisa.sh
```

The generation helper derives its source paths from this checkout and formats changed generated files through pre-commit. Keep generator changes and all regenerated output together.

## Editor formatting

Run `rocjitsu-env-setup.sh` to refresh the source environment and expose its clang-format at `.tools/bin/clang-format` in this checkout. Setup pins version 18.1.4 and checks it against the project's pre-commit hook. If the hook changes, review and update `CLANG_FORMAT_VERSION` in the workspace setup script too. The generated `.tools/` directory stays in local Git excludes.

For Neovim, use none-ls with `prefer_local = ".tools/bin"` and disable clangd's document and range formatting capabilities so only the selected clang-format formats C++ buffers. Other projects can use the same executable convention with their own version. See the workspace daily guide for the refresh command and setup behavior.

## Benchmarks and repository ownership

This workspace uses `RelWithDebInfo` only. The corpus benchmark runner requires Release, so use its listing and harness tests during setup; don't change the build type to run measurements implicitly.

The clone is independent of the original repository under `~/work/`. Importing local branches doesn't move the original branch or working files. Project task worktrees are branch-backed; run wrappers from the task checkout. Remote writes require explicit authorization from the user for the specific action and target.

The workspace-owned template for this file is `docs/projects/rocm-systems/AGENTS.md` in the super repository. The daily guide is `docs/rocjitsu-development.md`.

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
