#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/project-env.sh
source "$SCRIPT_DIR/utils/project-env.sh"
project_no_args "$@"
project_task_context
project_parallelism
PROJ_DIR="$(project_task_dir iree)"
cd "$PROJ_DIR"
BUILD_DIR="$PROJ_DIR/build"

source "$PROJ_DIR/.venv/bin/activate"

export CCACHE_DIR="${CCACHE_DIR:-$HOME/.cache/ccache}"
export CCACHE_BASEDIR="$PROJ_DIR"
export CCACHE_NOHASHDIR=1
export CCACHE_SLOPPINESS="time_macros"

workspace_run "iree configure" cmake -G Ninja -B "$BUILD_DIR" \
  -DIREE_HIP_TEST_TARGET_CHIP=gfx942 \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo \
  -DIREE_ENABLE_ASSERTIONS=ON \
  -DIREE_HAL_DRIVER_HIP=ON \
  -DIREE_TARGET_BACKEND_ROCM=ON \
  -DIREE_ENABLE_SPLIT_DWARF=ON \
  -DIREE_ENABLE_THIN_ARCHIVES=ON \
  -DCMAKE_C_COMPILER=clang \
  -DCMAKE_CXX_COMPILER=clang++ \
  -DIREE_BUILD_PYTHON_BINDINGS=ON \
  -DIREE_ENABLE_LLD=ON \
  -DCMAKE_CXX_FLAGS="-fno-omit-frame-pointer" \
  -DCMAKE_C_FLAGS="-fno-omit-frame-pointer" \
  -DCMAKE_C_COMPILER_LAUNCHER=ccache \
  -DCMAKE_CXX_COMPILER_LAUNCHER=ccache \
  -DCMAKE_DISABLE_PRECOMPILE_HEADERS=ON \
  -DPython3_EXECUTABLE="$(which python)" \
  -S "$PROJ_DIR"
