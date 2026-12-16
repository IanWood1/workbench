#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/rocjitsu-env.sh
source "$SCRIPT_DIR/utils/rocjitsu-env.sh"
rocjitsu_activate
rocjitsu_private_runtime

workspace_run_test "Test rocjitsu" ctest --test-dir "$ROCJITSU_BUILD_DIR" --output-on-failure --parallel "$(nproc)" "$@"
