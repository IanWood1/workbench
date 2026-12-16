#!/usr/bin/env bash
# Force a fresh configure by deleting build/cmake/ before invoking dev_me.py.
# Use this when changing configure-time options (build type, compiler, source
# checkouts for IREE / onnxruntime, etc.). For plain incremental rebuilds, run
# onnxruntime-ep-iree-build.sh directly.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/project-env.sh
source "$SCRIPT_DIR/utils/project-env.sh"
project_no_args "$@"
project_task_context
project_parallelism
PROJ_DIR="$(project_task_dir onnxruntime-ep-iree)"
cd "$PROJ_DIR"

rm -rf "$PROJ_DIR/build/cmake"

onnxruntime-ep-iree-build.sh "$@"
