# Bash completions for project-worktree.sh.
_project_worktree() {
  local cur="${COMP_WORDS[COMP_CWORD]}" command="${COMP_WORDS[1]:-}" root="${SUPER_WORKSPACE:-}" directory
  [[ -n $root ]] || root="$(cd "$(dirname "$(command -v project-worktree.sh)")/.." && pwd)"
  local candidates=()
  if ((COMP_CWORD == 1)); then
    mapfile -t COMPREPLY < <(compgen -W 'create list clean remove sync --help' -- "$cur")
  elif [[ $command == create || $command == remove ]] && ((COMP_CWORD == 2)); then
    for directory in "$root"/projects/* "$root"/projects-emu/*/*; do
      [[ -e "$directory/.git" ]] || continue
      [[ $directory != "$root/projects/worktrees" && $directory != "$root/projects-emu/worktrees/"* ]] || continue
      if [[ $directory == "$root/projects/"* ]]; then
        candidates+=("${directory##*/}")
      else
        candidates+=("${directory#"$root/"}")
      fi
    done
    mapfile -t COMPREPLY < <(compgen -W "${candidates[*]}" -- "$cur")
  elif [[ $command == sync ]]; then
    mapfile -t COMPREPLY < <(compgen -W '--dry-run' -- "$cur")
  elif [[ $command == create && $cur == -* ]]; then
    mapfile -t COMPREPLY < <(compgen -W '--branch --base' -- "$cur")
  fi
}
complete -F _project_worktree project-worktree.sh
