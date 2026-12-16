#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/project-env.sh
source "$SCRIPT_DIR/utils/project-env.sh"
project_task_context
project_parallelism
PROJ_DIR="$(project_task_dir fusilli)"
cd "$PROJ_DIR"

workspace_run_test "fusilli tests" ctest --test-dir "$PROJ_DIR/build" -j "$(nproc)" "$@"
