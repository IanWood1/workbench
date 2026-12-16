#!/usr/bin/env bash
# Fetch current defaults and safely advance canonical checkouts only.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/worktree-lib.sh
source "$SCRIPT_DIR/utils/worktree-lib.sh"
SUPER_ROOT="$(find_main_worktree "$SCRIPT_DIR/..")"

if [[ ${1:-} == --help ]]; then
  echo 'Usage: update-projects.sh [project | projects-emu/organization/repository ...]'
  echo 'With no arguments, update all canonical public and EMU repositories.'
  exit 0
fi

update_checkout() {
  local directory="$1" remote branch target current state
  if git -C "$directory" remote get-url upstream >/dev/null 2>&1; then
    remote=upstream
  elif git -C "$directory" remote get-url origin >/dev/null 2>&1; then
    remote=origin
  else
    echo 'FAILED: no upstream or origin remote.' >&2
    return 1
  fi
  # Discover the live default rather than trusting a cached remote HEAD.
  branch="$(git -C "$directory" ls-remote --symref "$remote" HEAD | sed -n 's|^ref: refs/heads/\([^[:space:]]*\)[[:space:]]*HEAD$|\1|p')" || return 1
  [[ -n $branch ]] || {
    echo 'FAILED: remote default branch is unknown.' >&2
    return 1
  }
  git -C "$directory" fetch --quiet --no-tags "$remote" "+refs/heads/$branch:refs/remotes/$remote/$branch" || return 1
  target="$(git -C "$directory" rev-parse --verify "refs/remotes/$remote/$branch^{commit}")" || return 1
  current="$(git -C "$directory" symbolic-ref --quiet --short HEAD || true)"
  if [[ $current != "$branch" ]]; then
    echo 'SKIPPED: checkout is detached or not on the current default branch.'
    return 2
  fi
  for state in MERGE_HEAD CHERRY_PICK_HEAD REVERT_HEAD rebase-merge rebase-apply sequencer BISECT_LOG; do
    if [[ -e $(git -C "$directory" rev-parse --path-format=absolute --git-path "$state") ]]; then
      echo 'SKIPPED: a Git operation is in progress.'
      return 2
    fi
  done
  state="$(git -C "$directory" status --porcelain --untracked-files=normal --ignore-submodules=none)" || return 1
  if [[ -n $state ]]; then
    echo 'SKIPPED: checkout has local changes or untracked files.'
    return 2
  fi
  if ! git -C "$directory" merge-base --is-ancestor HEAD "$target"; then
    echo 'SKIPPED: local branch is ahead of or diverged from the remote default.'
    return 2
  fi
  # Prevent configured autostash, submodule updates, and ignored-file overwrites.
  git -C "$directory" -c submodule.recurse=false merge --quiet --no-stat --ff-only --no-autostash \
    --no-overwrite-ignore --no-edit "$target" || return 1
  echo "READY: $target"
}

# Resolve every selector before modifying any repository.
directories=()
if [[ $# -gt 0 ]]; then
  for argument in "$@"; do
    selector="$(project_selector "$argument")" || exit 1
    directory="$SUPER_ROOT/$selector"
    is_git_checkout "$directory" || {
      echo "Not a canonical checkout: $selector" >&2
      exit 1
    }
    directories+=("$directory")
  done
else
  while IFS= read -r -d '' directory; do
    directories+=("$directory")
  done < <(project_canonical_dirs "$SUPER_ROOT")
fi

ready=0 skipped=0 failed=0
for directory in "${directories[@]}"; do
  echo "Updating ${directory#"$SUPER_ROOT/"}..."
  if update_checkout "$directory"; then
    ready=$((ready + 1))
  else
    result=$?
    if [[ $result == 2 ]]; then
      skipped=$((skipped + 1))
    else
      failed=$((failed + 1))
      echo 'FAILED: checkout was not updated.' >&2
    fi
  fi
done
echo "Canonical checkouts: $ready ready, $skipped skipped, $failed failed."
# Skipped checkouts also need attention; callers must not assume freshness.
[[ $skipped -eq 0 && $failed -eq 0 ]]
