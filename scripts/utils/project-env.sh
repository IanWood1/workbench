#!/usr/bin/env bash
# Build wrappers always use the current branch-backed task, never a canonical clone.

PROJECT_META_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# shellcheck source=command-output.sh
source "$PROJECT_META_ROOT/scripts/utils/command-output.sh"
# shellcheck source=worktree-lib.sh
source "$PROJECT_META_ROOT/scripts/utils/worktree-lib.sh"
# shellcheck source=/dev/null
source "$PROJECT_META_ROOT/.envrc"

PROJECT_WRAPPER_ARGS=("$@")

project_no_args() {
  if (($#)); then
    echo "Usage: $(basename "$0") (no arguments)" >&2
    return 2
  fi
}

project_task_context() {
  # Coordinate the entire wrapper, including nested setup/configure/build calls.
  # Arguments here belong to the wrapper, so preserve its original argv below.
  if [[ ${WORKSPACE_CPU_SCOPE:-} != "heavy:${WORKSPACE_CPU_STATE_DIR:-}" &&
        ${WORKSPACE_CPU_SCOPE:-} != "benchmark:${WORKSPACE_CPU_STATE_DIR:-}" ]]; then
    exec "$PROJECT_META_ROOT/scripts/workspace-cpu" heavy -- bash "$0" "${PROJECT_WRAPPER_ARGS[@]}"
  fi
  local top relative canonical
  top="$(git rev-parse --show-toplevel 2>/dev/null)" || {
    echo 'Run this wrapper from a project task worktree.' >&2
    return 1
  }
  relative="${top#"$SUPER_WORKSPACE/"}"
  if [[ $relative =~ ^projects/worktrees/([^/]+)/([^/]+)$ ]]; then
    PROJECT_FAMILY=projects
    PROJECT_SELECTOR="projects/${BASH_REMATCH[1]}"
    PROJECT_TASK="${BASH_REMATCH[2]}"
  elif [[ $relative =~ ^projects-emu/worktrees/([^/]+)/([^/]+)/([^/]+)$ ]]; then
    PROJECT_FAMILY="projects-emu/${BASH_REMATCH[1]}"
    PROJECT_SELECTOR="$PROJECT_FAMILY/${BASH_REMATCH[2]}"
    PROJECT_TASK="${BASH_REMATCH[3]}"
  else
    echo 'Run this wrapper from projects/worktrees/<repo>/<task> or projects-emu/worktrees/<org>/<repo>/<task>.' >&2
    return 1
  fi
  project_task_name "$PROJECT_TASK" || return 1
  canonical="$SUPER_WORKSPACE/$PROJECT_SELECTOR"
  if ! is_git_checkout "$canonical" || ! same_project_repository "$canonical" "$top" \
    || ! registered_project_worktree "$canonical" "$top" || ! git -C "$top" symbolic-ref -q HEAD >/dev/null; then
    echo "Not a registered branch-backed project worktree: $top" >&2
    return 1
  fi
}

project_task_dir() {
  local selector="$PROJECT_FAMILY/$1" root target canonical
  root="$(project_worktree_root "$SUPER_WORKSPACE" "$selector")" || return 1
  target="$root/$PROJECT_TASK"
  canonical="$SUPER_WORKSPACE/$selector"
  if ! is_git_checkout "$target" || ! is_git_checkout "$canonical" \
    || ! same_project_repository "$canonical" "$target" \
    || ! registered_project_worktree "$canonical" "$target" || ! git -C "$target" symbolic-ref -q HEAD >/dev/null; then
    echo "Missing branch-backed task companion: $target" >&2
    echo "Run project-worktree.sh create $selector $PROJECT_TASK first." >&2
    return 1
  fi
  printf '%s\n' "$target"
}

project_parallelism() {
  export CMAKE_BUILD_PARALLEL_LEVEL
  CMAKE_BUILD_PARALLEL_LEVEL="$(nproc)"
}
