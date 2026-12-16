#!/usr/bin/env bash
# Interactive only: remove the current central project task and its tmux window.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/project-env.sh
source "$SCRIPT_DIR/utils/project-env.sh"
if (($#)); then
  echo 'Usage: tm-teardown.sh (run from the task worktree to remove)' >&2
  exit 2
fi
project_task_context
window="$(tmux display-message -p '#{window_name}' 2>/dev/null || true)"
"$SCRIPT_DIR/project-worktree.sh" remove "$PROJECT_SELECTOR" "$PROJECT_TASK"
# Close the active window last; failed removal leaves it and its files intact.
if [[ -n ${TMUX:-} && -n $window ]]; then
  tmux kill-window -t "$window"
fi
