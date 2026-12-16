#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/worktree-lib.sh
source "$SCRIPT_DIR/utils/worktree-lib.sh"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd -P)"

usage() {
  cat <<'USAGE'
Usage:
  project-worktree.sh create <project> <task> [--branch BRANCH] [--base REF]
  project-worktree.sh list
  project-worktree.sh clean
  project-worktree.sh remove <project> <task>
  project-worktree.sh sync [--dry-run]

Projects are a public repository name or projects-emu/<organization>/<repository>.
Create also prepares required same-task companion repositories. New branches start
at upstream's default branch (origin if no upstream; HEAD for local-only repos).
--branch and --base apply to the requested repository, not its companions.
Existing task worktrees are reused without moving their branch or revision.
Clean only reports dirty files and unpublished commits. Remove refuses either
condition, uses Git's normal worktree checks, and preserves the branch.
Sync refreshes workspace instructions and missing skill/Cursor links; it doesn't
fetch. Run sync-projects.sh to update canonical repositories' remote references.
USAGE
}

project_create() {
  (($# >= 2)) || {
    usage >&2
    return 2
  }
  local primary task branch='' base='' selector canonical target start expected branch_path full_ref
  primary="$(project_selector "$1")" || return 2
  task="$2"
  project_task_name "$task" || return 2
  shift 2
  while (($#)); do
    case "$1" in
      --branch | --base)
        (($# >= 2)) || {
          usage >&2
          return 2
        }
        if [[ $1 == --branch ]]; then branch="$2"; else base="$2"; fi
        shift 2
        ;;
      *)
        echo "Unknown create option: $1" >&2
        return 2
        ;;
    esac
  done
  local selectors=() targets=() branches=() starts=() existing=()
  mapfile -t selectors < <(project_companions "$primary")
  # Preflight the complete dependency group before creating a directory or ref.
  for selector in "${selectors[@]}"; do
    canonical="$ROOT/$selector"
    is_git_checkout "$canonical" || {
      echo "Missing canonical repository: $canonical" >&2
      return 1
    }
    target="$(project_worktree_root "$ROOT" "$selector")/$task"
    [[ $(realpath -m "$target") == "$target" ]] || {
      echo "Refusing a symlinked worktree path: $target" >&2
      return 1
    }
    expected="$task"
    [[ $selector == "$primary" && -n $branch ]] && expected="$branch"
    git check-ref-format --branch "$expected" >/dev/null || return 1
    targets+=("$target")
    branches+=("$expected")
    if [[ -e $target || -L $target ]]; then
      if ! is_git_checkout "$target" || ! same_project_repository "$canonical" "$target" \
        || ! registered_project_worktree "$canonical" "$target" || ! git -C "$target" symbolic-ref -q HEAD >/dev/null; then
        echo "Worktree destination is occupied: $target" >&2
        return 1
      fi
      if [[ $selector == "$primary" && -n $branch && $(git -C "$target" branch --show-current) != "$branch" ]]; then
        echo "Existing task uses a different branch: $target" >&2
        return 1
      fi
      existing+=(true)
      starts+=('')
      continue
    fi
    existing+=(false)
    if git -C "$canonical" show-ref --verify --quiet "refs/heads/$expected"; then
      branch_path="$(git -C "$canonical" for-each-ref --format='%(worktreepath)' "refs/heads/$expected")"
      [[ -z $branch_path ]] || {
        echo "Branch $expected is already checked out: $branch_path" >&2
        return 1
      }
      start=''
    elif [[ $selector == "$primary" && -n $base ]]; then
      git -C "$canonical" rev-parse --verify "$base^{commit}" >/dev/null || return 1
      start="$base"
    else
      start="$(project_default_base "$canonical")" || return 1
    fi
    starts+=("$start")
  done
  local i
  for i in "${!selectors[@]}"; do
    selector="${selectors[$i]}"
    canonical="$ROOT/$selector"
    target="${targets[$i]}"
    expected="${branches[$i]}"
    start="${starts[$i]}"
    if "${existing[$i]}"; then
      echo "Reusing $target"
    else
      mkdir -p "$(dirname "$target")"
      if [[ -z $start ]]; then
        git -C "$canonical" worktree add "$target" "$expected"
      else
        full_ref="$(git -C "$canonical" rev-parse --symbolic-full-name "$start")"
        if [[ $full_ref == refs/remotes/* ]]; then
          git -C "$canonical" worktree add --track -b "$expected" "$target" "$start"
        else
          git -C "$canonical" worktree add -b "$expected" "$target" "$start"
        fi
      fi
      init_submodules "$target" "$canonical"
    fi
    project_scaffold "$ROOT" "$target" "$selector"
  done
}

project_unpublished() {
  git -C "$1" rev-list --count HEAD --not --remotes
}

project_report() {
  local target branch dirty unpublished
  while IFS= read -r -d '' target; do
    branch="$(git -C "$target" branch --show-current)"
    if [[ ${1:-list} == clean ]]; then
      dirty="$(git -C "$target" status --porcelain)"
      unpublished="$(project_unpublished "$target")"
      if [[ -n $dirty || $unpublished != 0 ]]; then
        printf 'KEEP %s (dirty=%s, unpublished=%s)\n' "${target#"$ROOT/"}" "$([[ -n $dirty ]] && echo yes || echo no)" "$unpublished"
      else
        printf 'CLEAN %s (branch retained on removal)\n' "${target#"$ROOT/"}"
      fi
    else
      printf '%s\t%s\n' "${target#"$ROOT/"}" "${branch:-DETACHED}"
    fi
  done < <(project_task_dirs "$ROOT")
}

project_remove() {
  (($# == 2)) || {
    usage >&2
    return 2
  }
  local selector task canonical target dirty unpublished
  selector="$(project_selector "$1")" || return 2
  task="$2"
  project_task_name "$task" || return 2
  canonical="$ROOT/$selector"
  target="$(project_worktree_root "$ROOT" "$selector")/$task"
  is_git_checkout "$canonical" && is_git_checkout "$target" \
    && same_project_repository "$canonical" "$target" && registered_project_worktree "$canonical" "$target" || {
    echo "Not a registered task worktree: $target" >&2
    return 1
  }
  [[ $(realpath "$target") == "$target" ]] || {
    echo "Refusing symlinked path: $target" >&2
    return 1
  }
  dirty="$(git -C "$target" status --porcelain)"
  unpublished="$(project_unpublished "$target")"
  if [[ -n $dirty || $unpublished != 0 ]]; then
    echo "Preserving $target: dirty files or unpublished commits (count=$unpublished)." >&2
    return 1
  fi
  git -C "$canonical" worktree remove "$target"
}

project_sync() {
  local dry_run=false target relative selector
  if (($#)); then
    [[ $# == 1 && $1 == --dry-run ]] || {
      usage >&2
      return 2
    }
    dry_run=true
  fi
  while IFS= read -r -d '' target; do
    relative="${target#"$ROOT/"}"
    if [[ $relative == projects/worktrees/* ]]; then
      selector="projects/${relative#projects/worktrees/}"
    else
      selector="projects-emu/${relative#projects-emu/worktrees/}"
    fi
    selector="${selector%/*}"
    project_scaffold "$ROOT" "$target" "$selector" "$dry_run"
  done < <(project_task_dirs "$ROOT")
}

command="${1:---help}"
(($#)) && shift
case "$command" in
  create) project_create "$@" ;;
  list | clean)
    (($# == 0)) || {
      usage >&2
      exit 2
    }
    project_report "$command"
    ;;
  remove) project_remove "$@" ;;
  sync) project_sync "$@" ;;
  --help | -h) usage ;;
  *)
    usage >&2
    exit 2
    ;;
esac
