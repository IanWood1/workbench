# Develop rocjitsu in task worktrees

`projects/rocm-systems` holds rocjitsu. `projects/rocjitsu-test-corpus` holds regression cases and benchmark workloads. These are independent clones.

## Set up rocjitsu

Rocjitsu uses Python 3.12, uv, CMake, Ninja, ccache, and the ROCm SDK pinned in `scripts/requirements/rocjitsu-sdk.txt`. I start with a canonical source clone on `develop`.

```bash
mkdir -p projects
git clone --branch develop git@github.com:ROCm/rocm-systems.git projects/rocm-systems
```

This creates a canonical `develop` checkout without initializing unrelated submodules or importing local topic branches. An existing clone can be reused.

I create a worktree and run the initial build there.

```bash
source .envrc
project-worktree.sh create rocm-systems feature-x
cd "$SUPER_WORKSPACE/projects/worktrees/rocm-systems/feature-x"
rocjitsu-setup.sh
```

Setup creates `.venv/` at the source task root for editable amdisa, pytest, pre-commit, and clang-format. `rocjitsu-env-setup.sh` refreshes those tools without building. The root workspace `.venv/` remains workspace tooling.

`rocjitsu-sdk-setup.sh` installs the SDK under `~/.cache/rocjitsu/sdk/py312-<requirements-hash>/`. `ROCJITSU_SDK_CACHE` selects an alternative cache root and requires an absolute path. Installation is serialized with a lock and completed versions are reused without modification. Changing the requirements creates a new installation, preserving other tasks' SDKs. SDK version updates need to keep the pins aligned with corpus benchmark requirements.
Rocjitsu is configured as `RelWithDebInfo` with testing enabled, ROCm's `amdclang` compilers, and ccache. LTO and sanitizers are disabled. Build output, the launcher, and `compile_commands.json` are under `projects/worktrees/rocm-systems/feature-x/emulation/rocjitsu/build/`.

The workspace setup doesn't install `requirements-rocm.txt`, whose SDK pins differ from the benchmark environment. Each source task uses its own Python environment and CMake build. Existing environments and build caches stay in place. Existing corpus environments remain available, but source setup no longer uses them.

## Match editor formatting to pre-commit

`rocjitsu-env-setup.sh` installs clang-format 18.1.4 into the source task's Python environment with `uv pip`. It checks the `CLANG_FORMAT_VERSION` pin against the clang-format hook revision in `rocm-systems/.pre-commit-config.yaml` and stops if they disagree. Changes to the project hook revision require a matching setup pin update.

After successful setup, `projects/worktrees/rocm-systems/feature-x/.tools/bin/clang-format` is a relative symlink to the source environment's formatter. Setup excludes `.tools/` through the project's local Git excludes. It doesn't change the project's tracked configuration. Repeated setup refreshes the managed link. If an unrelated file or symlink occupies that path, setup requests that it be moved aside.

The Neovim configuration uses `prefer_local = ".tools/bin"` for the none-ls clang-format source and disables clangd's document and range formatting capabilities. This selects the project formatter for both save and manual formatting. Other projects can expose their formatter at the same relative path. Projects without one use the default clang-format on `PATH`. The project's `.clang-format` controls style, while the executable controls the version.

I can refresh dependencies and the formatter without rebuilding rocjitsu.

```bash
source .envrc
cd "$SUPER_WORKSPACE/projects/worktrees/rocm-systems/feature-x"
rocjitsu-env-setup.sh
.tools/bin/clang-format --version
```

Each task worktree needs its own formatter setup. Neovim needs a restart after formatting configuration changes.

## Build and test changes

I use the workspace wrappers for incremental builds and CTest.

```bash
rocjitsu-build.sh
rocjitsu-test.sh
rocjitsu-test.sh -R 'Decode|Execute'
```

Setup, configure, and build wrappers take no arguments. `rocjitsu-configure.sh` refreshes the configuration. `rocjitsu-env-setup.sh` refreshes source Python dependencies without building. Direct CMake and Ninja invocations bypass the wrappers.

For corpus tests, I also create a corpus worktree from the workspace root.

```bash
git clone --branch develop git@github.com:ROCm/rocjitsu-test-corpus.git projects/rocjitsu-test-corpus
project-worktree.sh create rocjitsu-test-corpus feature-x
cd "$SUPER_WORKSPACE/projects/worktrees/rocjitsu-test-corpus/feature-x"
rocjitsu-corpus-setup.sh
rocjitsu-corpus-test.sh --rerun-failed --warn-perf
```

An existing canonical corpus checkout can be reused. Corpus setup installs workload dependencies in its own `.venv/` and does not install editable amdisa. Tests use the same-task source by default. `ROCJITSU_SOURCE_DIR` selects a different source task by its `emulation/rocjitsu/` directory. The wrapper uses that task's `build/` directory.

The wrapper delegates to rocjitsu's existing corpus runner, which owns target configs, exclusions, per-test deadlines, cleanup, and rerun policy. It forwards that runner's options, including `--workers` and timeout settings. Logs and JUnit reports are in `projects/worktrees/rocjitsu-test-corpus/feature-x/.pytest-artifacts/`. Target caches are in `.pytest-cache/` in the same checkout. A successful rerun doesn't clear a failure from the first pass.

I run smaller selections in the corpus environment with pytest. Artifacts stay in the corpus checkout.

```bash
source "$SUPER_WORKSPACE/projects/worktrees/rocjitsu-test-corpus/feature-x/.venv/bin/activate"
cd "$SUPER_WORKSPACE/projects/worktrees/rocjitsu-test-corpus/feature-x"
python -m pytest tests/test_corpus.py --collect-only --target gfx950 --suite kernels
```

## Test and regenerate ISA code

I use the source environment for amdisa tests and regeneration.

```bash
source "$SUPER_WORKSPACE/projects/worktrees/rocm-systems/feature-x/.venv/bin/activate"
cd "$SUPER_WORKSPACE/projects/worktrees/rocm-systems/feature-x/emulation/rocjitsu"
python -m pytest lib/python/amdisa/tests/ -x -n "$(nproc)"
./scripts/generate-amdisa.sh
```

I make ISA changes in the generator. The helper reads the repository's shared ISA inputs and formats changed generated files through pre-commit. The project's [contribution guide](https://github.com/ROCm/rocm-systems/blob/develop/emulation/rocjitsu/CONTRIBUTING.md) covers regeneration. I commit generated output with the generator change.

## Inspect benchmarks

I list cases and run harness tests in the corpus checkout with its environment active.

```bash
python -m benchmarks.runner --list
python -m pytest -q tests/test_benchmark_*.py -n "$(nproc)"
```

These commands don't measure simulator performance. The benchmark runner requires Release and rejects the agreed `RelWithDebInfo` build. Actual measurements need a separate build decision.

## Manage task worktrees

Source and corpus worktrees are created independently and are branch-backed.
Each owns its environment. Source tasks also own their builds. SDK installations,
uv downloads, and ccache entries are shared. `feature-x` is the example task name.

`project-worktree.sh list` lists worktrees. `clean` produces a read-only
cleanup report. `remove <project> <task>` removes a clean checkout while
retaining its branch. `sync-projects.sh` only fetches canonical clones. It never
changes task HEADs or working files.

## Cross-worktree compiler cache

Build wrappers use a shared `CCACHE_DIR` (default `~/.cache/ccache`) and set `CCACHE_BASEDIR` to the source task root. A shared SDK path avoids task-specific SDK include paths. A compiler debug prefix map normalizes source paths. The build directory remains absolute and ccache directory hashing stays enabled so debuggers can locate the split DWARF files for the current build. `ccache -s` reports cache statistics.

Cache reuse still depends on matching compiler, flags, source, and dependency contents. Each task keeps its own build directory and generated files. Debugging a binary built by the workspace wrappers requires its build directory and `.dwo` files.
