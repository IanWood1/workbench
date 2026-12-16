#!/usr/bin/env bash
# Run the upstream target matrix with this worktree's simulator and SDK.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/rocjitsu-env.sh
source "$SCRIPT_DIR/utils/rocjitsu-env.sh"
rocjitsu_corpus_activate
rocjitsu_private_runtime

cd "$CORPUS_SOURCE_DIR"
workspace_run_test "Test rocjitsu corpus" bash "$ROCJITSU_SOURCE_DIR/tests/corpus/run-corpus-tests.sh" --workers "$(nproc)" "$@"
