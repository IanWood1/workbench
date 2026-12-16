#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/project-env.sh
source "$SCRIPT_DIR/utils/project-env.sh"
project_no_args "$@"
project_task_context
project_parallelism
PROJ_DIR="$(project_task_dir rocm-libraries)"
cd "$PROJ_DIR"
IREE_DIR="$(project_task_dir iree)"
FUSILLI_DIR="$(project_task_dir fusilli)"
SRC_DIR="$PROJ_DIR/dnn-providers/fusilli-provider"
BUILD_DIR="$SRC_DIR/build"

export CCACHE_DIR="${CCACHE_DIR:-$HOME/.cache/ccache}"
export CCACHE_BASEDIR="$SRC_DIR"
unset CCACHE_NOHASHDIR
export CCACHE_HASHDIR=1
export CCACHE_SLOPPINESS="time_macros"

workspace_run "rocm-libraries configure" cmake -G Ninja -B "$BUILD_DIR" \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo \
  -DCMAKE_EXPORT_COMPILE_COMMANDS=ON \
  -DCMAKE_C_COMPILER=clang \
  -DCMAKE_CXX_COMPILER=clang++ \
  "-DCMAKE_C_FLAGS=${CFLAGS:+$CFLAGS }-gsplit-dwarf" \
  "-DCMAKE_CXX_FLAGS=${CXXFLAGS:+$CXXFLAGS }-gsplit-dwarf" \
  -DCMAKE_C_COMPILER_LAUNCHER=ccache \
  -DCMAKE_CXX_COMPILER_LAUNCHER=ccache \
  -DIREE_SOURCE_DIR="$IREE_DIR" \
  -DIREE_HOST_BIN_DIR="$IREE_DIR/build/tools" \
  -DFusilli_DIR="$FUSILLI_DIR/build/lib/cmake/fusilli" \
  -Dhipdnn_data_sdk_DIR="$PROJ_DIR/projects/hipdnn/build/lib/cmake/hipdnn_data_sdk" \
  -Dhipdnn_plugin_sdk_DIR="$PROJ_DIR/projects/hipdnn/build/lib/cmake/hipdnn_plugin_sdk" \
  -Dhipdnn_backend_DIR="$PROJ_DIR/projects/hipdnn/build/lib/cmake/hipdnn_backend" \
  -Dhipdnn_frontend_DIR="$PROJ_DIR/projects/hipdnn/build/lib/cmake/hipdnn_frontend" \
  -Dhipdnn_test_sdk_DIR="$PROJ_DIR/projects/hipdnn/build/lib/cmake/hipdnn_test_sdk" \
  -DHIPDNN_FRONTEND_SKIP_JSON_LIB=ON \
  -DCMAKE_PREFIX_PATH=/opt/rocm \
  -S "$SRC_DIR" \
  "$@"
