#!/usr/bin/env bash
# Full setup for IREE: venv, configure, and build.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/project-env.sh
source "$SCRIPT_DIR/utils/project-env.sh"
project_no_args "$@"
project_task_context
project_parallelism
PROJ_DIR="$(project_task_dir iree)"
cd "$PROJ_DIR"

# Create venv if it doesn't exist
if [[ ! -d "$PROJ_DIR/.venv" ]]; then
  workspace_run "iree venv" python3 -m venv "$PROJ_DIR/.venv"
  echo "Created .venv"
fi

source "$PROJ_DIR/.venv/bin/activate"

# Install Python build requirements
workspace_run "iree requirements" pip install --quiet -r "$PROJ_DIR/runtime/bindings/python/iree/runtime/build_requirements.txt"

# Configure
iree-configure.sh

# Build
iree-build.sh
