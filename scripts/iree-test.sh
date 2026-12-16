#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/project-env.sh
source "$SCRIPT_DIR/utils/project-env.sh"
project_task_context
project_parallelism
PROJ_DIR="$(project_task_dir iree)"
cd "$PROJ_DIR"

export CCACHE_DIR="${CCACHE_DIR:-$HOME/.cache/ccache}"
export CCACHE_BASEDIR="$PROJ_DIR"
export CCACHE_NOHASHDIR=1
export CCACHE_SLOPPINESS="time_macros"

# Skip prerequisite work for test listings and help.
if ! workspace_test_listing_requested "$@"; then
  workspace_run "iree test dependencies" cmake --build "$PROJ_DIR/build" --target iree-test-deps
fi

workspace_run_test "iree tests" ctest --test-dir "$PROJ_DIR/build" -j "$(nproc)" "$@"
