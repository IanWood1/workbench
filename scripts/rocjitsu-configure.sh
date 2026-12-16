#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/rocjitsu-env.sh
source "$SCRIPT_DIR/utils/rocjitsu-env.sh"
rocjitsu_no_args "$@"
rocjitsu_activate

workspace_run "Configure rocjitsu" cmake -S "$ROCJITSU_SOURCE_DIR" -B "$ROCJITSU_BUILD_DIR" -G Ninja \
  -DFETCHCONTENT_BASE_DIR="$ROCJITSU_BUILD_DIR/_deps" \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo \
  "-DCMAKE_C_FLAGS=$ROCJITSU_DEBUG_FLAGS -gsplit-dwarf" \
  "-DCMAKE_CXX_FLAGS=$ROCJITSU_DEBUG_FLAGS -gsplit-dwarf" \
  -DBUILD_TESTING=ON \
  -DLTO=OFF \
  -DRJ_ENABLE_ASAN=OFF -DRJ_ENABLE_MSAN=OFF \
  -DRJ_ENABLE_TSAN=OFF -DRJ_ENABLE_UBSAN=OFF \
  -DCMAKE_C_COMPILER="$ROCM_PATH/lib/llvm/bin/amdclang" \
  -DCMAKE_CXX_COMPILER="$ROCM_PATH/lib/llvm/bin/amdclang++" \
  -DCMAKE_C_COMPILER_LAUNCHER=ccache \
  -DCMAKE_CXX_COMPILER_LAUNCHER=ccache \
  -DROCM_PATH="$ROCM_PATH" \
  -DPython3_EXECUTABLE="$ROCJITSU_VENV/bin/python"
