#!/usr/bin/env bash
# Full setup for Fusilli: configure and build.
# Requires the same-task IREE checkout and build.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/project-env.sh
source "$SCRIPT_DIR/utils/project-env.sh"
project_no_args "$@"
project_task_context
project_parallelism
PROJ_DIR="$(project_task_dir fusilli)"
cd "$PROJ_DIR"
IREE_DIR="$(project_task_dir iree)"

if [[ ! -d $IREE_DIR ]]; then
  echo "Error: IREE source not found at $IREE_DIR" >&2
  echo "Fusilli depends on IREE source. Check out IREE first." >&2
  exit 1
fi

# Create venv if it doesn't exist
if [[ ! -d "$PROJ_DIR/.venv" ]]; then
  workspace_run "fusilli venv" python3 -m venv "$PROJ_DIR/.venv"
  echo "Created .venv"
fi

source "$PROJ_DIR/.venv/bin/activate"
workspace_run "fusilli requirements" pip install --quiet lit

# Configure
fusilli-configure.sh

# Build
fusilli-build.sh
