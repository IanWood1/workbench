#!/usr/bin/env bash
# Keep routine command output out of agent context; retain complete local logs.

# Explicit debugging only: normal wrappers never trace environment setup.
if [[ ${WORKSPACE_TRACE:-0} == 1 ]]; then
  set -x
fi

workspace_run() {
  local label="$1" log_dir log status
  shift
  if [[ ${WORKSPACE_VERBOSE:-0} == 1 ]]; then
    "$@"
    return
  fi
  if ! log_dir="$(git rev-parse --path-format=absolute --git-path workspace-logs 2>/dev/null)"; then
    log_dir="$(mktemp -d "${TMPDIR:-/tmp}/workspace-logs.XXXXXX")" || return 1
  fi
  # Per-worktree Git metadata is untracked and stays with its public/private repo.
  (umask 077; mkdir -p "$log_dir") || return 1
  log="$(mktemp "$log_dir/command.XXXXXX.log")" || return 1
  printf '%s... (log: %s)\n' "$label" "$log" >&2
  if "$@" >"$log" 2>&1; then
    printf 'OK: %s\n' "$label" >&2
  else
    status=$?
    printf 'FAILED: %s (exit %s; log: %s)\n' "$label" "$status" "$log" >&2
    # Bound both lines and bytes, including tools that print huge single lines.
    tail -n 60 "$log" | tail -c 8192 >&2
    return "$status"
  fi
}

workspace_test_listing_requested() {
  local argument
  for argument in "$@"; do
    case "$argument" in
      -N | --show-only | --show-only=* | --collect-only | --collectonly \
        | --list | --list-* | --list_* | --help | --help-* | -h | --version)
        return 0
        ;;
    esac
  done
  return 1
}

workspace_test_output_requested() {
  workspace_test_listing_requested "$@" && return 0
  local argument
  for argument in "$@"; do
    case "$argument" in
      -V | -VV | --verbose | -v | -vv | -vvv) return 0 ;;
    esac
  done
  return 1
}

workspace_run_test() {
  local label="$1"
  shift
  if workspace_test_output_requested "$@"; then
    # Data/listing/help output must remain usable by callers and parsers.
    "$@"
  else
    workspace_run "$label" "$@"
  fi
}
