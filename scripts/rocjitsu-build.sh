#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/rocjitsu-env.sh
source "$SCRIPT_DIR/utils/rocjitsu-env.sh"
rocjitsu_no_args "$@"
rocjitsu_activate

workspace_run "Build rocjitsu" cmake --build "$ROCJITSU_BUILD_DIR" --parallel "$(nproc)"
