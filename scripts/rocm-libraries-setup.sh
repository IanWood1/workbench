#!/usr/bin/env bash
# Full setup for rocm-libraries fusilli-provider: configure and build.
# Requires fusilli and iree to be set up first, and hipDNN to be built.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/project-env.sh
source "$SCRIPT_DIR/utils/project-env.sh"
project_no_args "$@"
project_task_context
project_parallelism
PROJ_DIR="$(project_task_dir rocm-libraries)"
cd "$PROJ_DIR"
FUSILLI_DIR="$(project_task_dir fusilli)"
IREE_DIR="$(project_task_dir iree)"

# Validate project exists
if [[ ! -d "$PROJ_DIR" ]]; then
  echo "Error: rocm-libraries not found at $PROJ_DIR" >&2
  echo "Clone it into projects/ first." >&2
  exit 1
fi

# Validate dependencies
if [[ ! -d "$FUSILLI_DIR/build" ]]; then
  echo "Error: Fusilli build not found at $FUSILLI_DIR/build" >&2
  echo "Run fusilli-setup.sh first." >&2
  exit 1
fi

if [[ ! -d "$IREE_DIR" ]]; then
  echo "Error: IREE source not found at $IREE_DIR" >&2
  echo "Check out IREE first." >&2
  exit 1
fi

if [[ ! -d "$PROJ_DIR/projects/hipdnn/build" ]]; then
  echo "Error: hipDNN build not found at $PROJ_DIR/projects/hipdnn/build" >&2
  echo "Build hipDNN first (see projects/hipdnn/build-scripts/)." >&2
  exit 1
fi

# Configure
rocm-libraries-configure.sh

# Build
rocm-libraries-build.sh
