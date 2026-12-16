#!/usr/bin/env bash
# Full setup for llvm-project: configure and build.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/project-env.sh
source "$SCRIPT_DIR/utils/project-env.sh"
project_no_args "$@"
project_task_context
project_parallelism
PROJ_DIR="$(project_task_dir llvm-project)"
cd "$PROJ_DIR"

if [[ ! -d $PROJ_DIR ]]; then
  echo "Error: llvm-project source not found at $PROJ_DIR" >&2
  echo "Clone llvm-project into projects/ first." >&2
  exit 1
fi

# Configure
llvm-project-configure.sh

# Build
llvm-project-build.sh
