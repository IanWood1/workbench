#!/usr/bin/env bash
# Full setup for torch-mlir: venv, pip requirements, configure, and build.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/project-env.sh
source "$SCRIPT_DIR/utils/project-env.sh"
project_no_args "$@"
project_task_context
project_parallelism
PROJ_DIR="$(project_task_dir torch-mlir)"
cd "$PROJ_DIR"

if [[ ! -d $PROJ_DIR ]]; then
  echo "Error: torch-mlir source not found at $PROJ_DIR" >&2
  echo "Clone torch-mlir into projects/ first." >&2
  exit 1
fi

# Create venv if it doesn't exist
if [[ ! -d "$PROJ_DIR/.venv" ]]; then
  workspace_run "torch-mlir venv" python3 -m venv "$PROJ_DIR/.venv"
  echo "Created .venv"
fi

source "$PROJ_DIR/.venv/bin/activate"

# Install Python build requirements
workspace_run "torch-mlir requirements" pip install --quiet -r "$PROJ_DIR/requirements.txt"

# Configure
torch-mlir-configure.sh

# Build
torch-mlir-build.sh
