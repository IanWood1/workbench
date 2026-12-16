#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/project-env.sh
source "$SCRIPT_DIR/utils/project-env.sh"
project_no_args "$@"
project_task_context
project_parallelism
PROJ_DIR="$(project_task_dir fusilli)"
cd "$PROJ_DIR"
IREE_DIR="$(project_task_dir iree)"
BUILD_DIR="$PROJ_DIR/build"

IREE_COMPILER_LIB="$IREE_DIR/build/lib/libIREECompiler.so"

source "$PROJ_DIR/.venv/bin/activate"

workspace_run "fusilli configure" cmake -G Ninja -B "$BUILD_DIR" \
  -DCMAKE_C_COMPILER=clang \
  -DCMAKE_CXX_COMPILER=clang++ \
  "-DCMAKE_C_FLAGS=${CFLAGS:+$CFLAGS }-gsplit-dwarf" \
  "-DCMAKE_CXX_FLAGS=${CXXFLAGS:+$CXXFLAGS }-gsplit-dwarf" \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo \
  -DIREE_SOURCE_DIR="$IREE_DIR" \
  -DIREE_COMPILER_LIB="$IREE_COMPILER_LIB" \
  -DFUSILLI_SYSTEMS_AMDGPU=ON \
  -S "$PROJ_DIR"
