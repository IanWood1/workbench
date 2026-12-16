#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/project-env.sh
source "$SCRIPT_DIR/utils/project-env.sh"
project_task_context
project_parallelism
PROJ_DIR="$(project_task_dir rocm-libraries)"
cd "$PROJ_DIR"
BUILD_DIR="$PROJ_DIR/dnn-providers/fusilli-provider/build"

workspace_run_test "rocm-libraries tests" ctest --test-dir "$BUILD_DIR" --output-on-failure -j "$(nproc)" "$@"
