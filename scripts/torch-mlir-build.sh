#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/project-env.sh
source "$SCRIPT_DIR/utils/project-env.sh"
project_no_args "$@"
project_task_context
project_parallelism
PROJ_DIR="$(project_task_dir torch-mlir)"
cd "$PROJ_DIR"

export CCACHE_DIR="${CCACHE_DIR:-$HOME/.cache/ccache}"
export CCACHE_BASEDIR="$PROJ_DIR"
unset CCACHE_NOHASHDIR
export CCACHE_HASHDIR=1
export CCACHE_SLOPPINESS="time_macros"

workspace_run "torch-mlir build" cmake --build "$PROJ_DIR/build" "$@"
