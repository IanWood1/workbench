#!/usr/bin/env bash
# Prepare the source environment and SDK, then configure and build rocjitsu.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/rocjitsu-env.sh
source "$SCRIPT_DIR/utils/rocjitsu-env.sh"
rocjitsu_no_args "$@"

"$SCRIPT_DIR/rocjitsu-env-setup.sh"
"$SCRIPT_DIR/rocjitsu-configure.sh"
"$SCRIPT_DIR/rocjitsu-build.sh"
