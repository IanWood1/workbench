#!/usr/bin/env bash
# Shared project identity, checkout, and instruction helpers.

find_main_worktree() {
  local repo_dir="$1" line
  read -r line < <(git -C "$repo_dir" worktree list --porcelain)
  [[ $line == 'worktree '* ]] || return 1
  printf '%s\n' "${line#worktree }"
}

# Return a root-relative canonical path. Never infer EMU identity from a basename.
project_selector() {
  local selector="$1" component
  case "$selector" in
    projects/* | projects-emu/*) ;;
    */*)
      echo "Invalid project selector: $selector" >&2
      return 1
      ;;
    *) selector="projects/$selector" ;;
  esac
  local components=()
  IFS=/ read -ra components <<<"$selector"
  if [[ ${components[0]} == projects ]]; then
    [[ ${#components[@]} == 2 ]] || return 1
  else
    [[ ${#components[@]} == 3 ]] || return 1
  fi
  for component in "${components[@]:1}"; do
    [[ $component =~ ^[[:alnum:]_][[:alnum:]._-]*$ && $component != worktrees ]] || {
      echo "Invalid project selector: $selector" >&2
      return 1
    }
  done
  printf '%s\n' "$selector"
}

project_task_name() {
  [[ $1 =~ ^[[:alnum:]_][[:alnum:]._-]*$ ]] || {
    echo 'Task names must be a single directory name using letters, digits, _, -, or .' >&2
    return 1
  }
}

project_worktree_root() {
  local root="$1" selector
  selector="$(project_selector "$2")" || return 1
  case "$selector" in
    projects/*) printf '%s/projects/worktrees/%s\n' "$root" "${selector#projects/}" ;;
    projects-emu/*) printf '%s/projects-emu/worktrees/%s\n' "$root" "${selector#projects-emu/}" ;;
  esac
}

is_git_checkout() {
  [[ -e "$1/.git" ]] || return 1
  local top
  top="$(git -C "$1" rev-parse --show-toplevel 2>/dev/null)" || return 1
  [[ $(realpath "$1") == "$(realpath "$top")" ]]
}

# NUL-delimited paths; never descend into task worktree trees or ordinary dirs.
project_canonical_dirs() {
  local root="$1" directory
  for directory in "$root"/projects/* "$root"/projects-emu/*/*; do
    [[ -d $directory ]] || continue
    case "$directory" in
      "$root/projects/worktrees" | "$root/projects-emu/worktrees/"*) continue ;;
    esac
    is_git_checkout "$directory" && printf '%s\0' "$directory"
  done
  return 0
}

project_companions() {
  local selector family name
  selector="$(project_selector "$1")" || return 1
  family="${selector%/*}"
  name="${selector##*/}"
  case "$name" in
    fusilli) printf '%s\n' "$family/iree" "$family/fusilli" ;;
    rocm-libraries) printf '%s\n' "$family/iree" "$family/fusilli" "$family/rocm-libraries" ;;
    *) printf '%s\n' "$selector" ;;
  esac
}

same_project_repository() {
  local first second
  first="$(git -C "$1" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" || return 1
  second="$(git -C "$2" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" || return 1
  [[ $(realpath "$first") == "$(realpath "$second")" ]]
}

registered_project_worktree() {
  local canonical="$1" target="$2" entry
  while IFS= read -r -d '' entry; do
    [[ $entry == "worktree $target" ]] && return 0
  done < <(git -C "$canonical" worktree list --porcelain -z)
  return 1
}

project_task_dirs() {
  local root="$1" canonical selector tree_root entry target task
  while IFS= read -r -d '' canonical; do
    selector="${canonical#"$root/"}"
    tree_root="$(project_worktree_root "$root" "$selector")"
    while IFS= read -r -d '' entry; do
      [[ $entry == 'worktree '* ]] || continue
      target="${entry#worktree }"
      [[ $target == "$tree_root/"* ]] || continue
      task="${target#"$tree_root/"}"
      project_task_name "$task" 2>/dev/null || continue
      [[ -d $target ]] && printf '%s\0' "$target"
    done < <(git -C "$canonical" worktree list --porcelain -z)
  done < <(project_canonical_dirs "$root")
}

project_default_base() {
  local canonical="$1" remote branch ref
  if git -C "$canonical" remote get-url upstream >/dev/null 2>&1; then
    remote=upstream
  elif git -C "$canonical" remote get-url origin >/dev/null 2>&1; then
    remote=origin
  elif [[ -z $(git -C "$canonical" remote) ]]; then
    printf 'HEAD\n'
    return
  else
    echo "No upstream or origin remote for $canonical; specify --base." >&2
    return 1
  fi
  ref="$(git -C "$canonical" symbolic-ref -q "refs/remotes/$remote/HEAD" || true)"
  if [[ -z $ref ]]; then
    branch="$(git -C "$canonical" ls-remote --symref "$remote" HEAD | sed -n 's|^ref: refs/heads/\([^[:space:]]*\)[[:space:]]*HEAD$|\1|p')" || return 1
    [[ -n $branch ]] || {
      echo "Cannot resolve $remote default branch for $canonical." >&2
      return 1
    }
    ref="refs/remotes/$remote/$branch"
  fi
  git -C "$canonical" rev-parse --verify "$ref^{commit}" >/dev/null 2>&1 || {
    echo "Fetch $remote before creating a worktree: missing $ref" >&2
    return 1
  }
  printf '%s\n' "$ref"
}

init_submodules() {
  local worktree="$1" reference="$2" sub entry
  [[ -f "$worktree/.gitmodules" ]] || return 0
  local pids=() subs=() failed=0
  while IFS= read -r -d '' entry; do
    sub="${entry#*$'\n'}"
    if ! is_git_checkout "$reference/$sub"; then
      echo "  submodule: $sub (skipped — not initialized in source)"
      continue
    fi
    git -C "$worktree" submodule update --init --reference "$reference/$sub" "$sub" &
    pids+=("$!")
    subs+=("$sub")
  done < <(git -C "$worktree" config --null --file=.gitmodules --get-regexp '\.path$')
  local i
  for i in "${!pids[@]}"; do
    if ! wait "${pids[$i]}"; then
      echo "FAILED submodule: ${subs[$i]}" >&2
      failed=1
    fi
  done
  return "$failed"
}

# Keep repository-owned AGENTS.md intact. Private instructions stay private.
copy_project_agents_md() {
  local root="$1" target="$2" selector="$3" dry_run="${4:-false}" source
  git -C "$target" ls-files --error-unmatch AGENTS.md >/dev/null 2>&1 && return 0
  source="$root/$selector/AGENTS.md"
  if [[ $selector == projects/* && -f "$root/docs/$selector/AGENTS.md" ]]; then
    source="$root/docs/$selector/AGENTS.md"
  fi
  [[ -f $source ]] || return 0
  [[ -e "$target/AGENTS.md" || -L "$target/AGENTS.md" ]] && return 0
  echo "  Link $target/AGENTS.md"
  "$dry_run" && return 0
  ln -s "$(realpath --relative-to="$target" "$source")" "$target/AGENTS.md"
  local exclude
  exclude="$(git -C "$target" rev-parse --path-format=absolute --git-path info/exclude)"
  if ! grep -Fxq /AGENTS.md "$exclude"; then
    printf '\n/AGENTS.md\n' >>"$exclude"
  fi
}

project_scaffold() {
  local root="$1" target="$2" selector="$3" dry_run="${4:-false}" relative source exclude
  copy_project_agents_md "$root" "$target" "$selector" "$dry_run"
  for relative in .agents/skills .claude/skills .cursor/cli.json; do
    case "$relative" in
      .cursor/*) source="$root/tools/peanut-review/peanut_review/templates/cli.sample.json" ;;
      *) source="$root/skills" ;;
    esac
    [[ -e "$target/$relative" || -L "$target/$relative" ]] && continue
    echo "  Link $target/$relative"
    "$dry_run" && continue
    mkdir -p "$(dirname "$target/$relative")"
    ln -s "$(realpath --relative-to="$(dirname "$target/$relative")" "$source")" "$target/$relative"
    exclude="$(git -C "$target" rev-parse --path-format=absolute --git-path info/exclude)"
    if ! grep -Fxq "/$relative" "$exclude"; then
      printf '\n/%s\n' "$relative" >>"$exclude"
    fi
  done
}
