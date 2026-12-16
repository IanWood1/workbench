#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/project-env.sh
source "$SCRIPT_DIR/utils/project-env.sh"
project_task_context
project_parallelism
PROJ_DIR="$(project_task_dir llvm-project)"
cd "$PROJ_DIR"

export CCACHE_DIR="${CCACHE_DIR:-$HOME/.cache/ccache}"
export CCACHE_BASEDIR="$PROJ_DIR"
export CCACHE_NOHASHDIR=1
export CCACHE_SLOPPINESS="time_macros"

workspace_run_test "llvm-project tests" cmake --build "$PROJ_DIR/build" --target check-mlir "$@"
