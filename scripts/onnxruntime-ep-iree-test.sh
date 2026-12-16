#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/project-env.sh
source "$SCRIPT_DIR/utils/project-env.sh"
project_task_context
project_parallelism
PROJ_DIR="$(project_task_dir onnxruntime-ep-iree)"
cd "$PROJ_DIR"

source "$PROJ_DIR/.venv/bin/activate"

workspace_run_test "onnxruntime-ep-iree tests" python -m pytest "$PROJ_DIR/test" "$@"
