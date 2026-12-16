# Bash completion for the interactive review launcher.
_tm_review() {
  local cur="${COMP_WORDS[COMP_CWORD]}"
  if [[ $cur == -* ]]; then
    mapfile -t COMPREPLY < <(compgen -W '--no-codex --help' -- "$cur")
  fi
}
complete -F _tm_review tm-review.sh
