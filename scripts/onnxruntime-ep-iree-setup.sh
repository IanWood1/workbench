#!/usr/bin/env bash
# Full setup for onnxruntime-ep-iree: venv, dev deps, and dev_me.py-driven
# configure + editable install.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/project-env.sh
source "$SCRIPT_DIR/utils/project-env.sh"
project_no_args "$@"
project_task_context
project_parallelism
PROJ_DIR="$(project_task_dir onnxruntime-ep-iree)"
cd "$PROJ_DIR"

if [[ ! -d $PROJ_DIR ]]; then
  echo "Error: onnxruntime-ep-iree source not found at $PROJ_DIR" >&2
  echo "Clone onnxruntime-ep-iree into projects/ first." >&2
  exit 1
fi

if [[ ! -d "$PROJ_DIR/.venv" ]]; then
  workspace_run "onnxruntime-ep-iree venv" python3 -m venv "$PROJ_DIR/.venv"
  echo "Created .venv"
fi

# shellcheck disable=SC1091
source "$PROJ_DIR/.venv/bin/activate"

# dev_me.py runs the editable install with --no-build-isolation, so
# setuptools>=77 and wheel must be available in the active environment.
workspace_run "onnxruntime-ep-iree requirements" pip install --quiet -r "$PROJ_DIR/requirements-dev.txt" "setuptools>=77" wheel

onnxruntime-ep-iree-build.sh "$@"
