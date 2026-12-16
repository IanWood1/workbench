#!/usr/bin/env bash
# Interactive only: prepare a branch-backed PR task and a tmux review window.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=utils/worktree-lib.sh
source "$SCRIPT_DIR/utils/worktree-lib.sh"

usage() {
  echo 'Usage: tm-review.sh https://github.com/<owner>/<repo>/pull/<number> [--no-codex]'
}

PR_URL=''
NO_CODEX=false
for argument in "$@"; do
  case "$argument" in
    --no-codex | --no-claude) NO_CODEX=true ;;
    --help | -h)
      usage
      exit 0
      ;;
    *)
      [[ -z $PR_URL ]] || {
        usage >&2
        exit 2
      }
      PR_URL="$argument"
      ;;
  esac
done
if [[ ! $PR_URL =~ ^https://github\.com/([^/]+/[^/]+)/pull/([0-9]+)/?$ ]]; then
  usage >&2
  exit 2
fi
slug="${BASH_REMATCH[1]}"
number="${BASH_REMATCH[2]}"
for command in gh jq tmux; do command -v "$command" >/dev/null || {
  echo "Missing $command" >&2
  exit 1
}; done
$NO_CODEX || command -v codex >/dev/null || {
  echo 'Missing codex' >&2
  exit 1
}

matches=() remotes=()
while IFS= read -r -d '' canonical; do
  while IFS= read -r remote; do
    url="$(git -C "$canonical" remote get-url "$remote")"
    url="${url%.git}"
    case "${url,,}" in
      "git@github.com:${slug,,}" | "https://github.com/${slug,,}" | "ssh://git@github.com/${slug,,}")
        matches+=("$canonical")
        remotes+=("$remote")
        break
        ;;
    esac
  done < <(git -C "$canonical" remote)
done < <(project_canonical_dirs "$ROOT")
[[ ${#matches[@]} == 1 ]] || {
  echo "Expected one canonical repository for $slug; found ${#matches[@]}." >&2
  exit 1
}
canonical="${matches[0]}"
remote="${remotes[0]}"
selector="${canonical#"$ROOT/"}"
account="$(git -C "$canonical" config --get peanut-review.githubAccount || true)"
if [[ -n $account ]]; then
  GH_TOKEN="$(gh auth token --hostname github.com --user "$account")"
  export GH_TOKEN
fi
metadata="$(gh pr view "$number" --repo "$slug" --json title,baseRefName,headRefOid,url)"
base="$(jq -r .baseRefName <<<"$metadata")"
head="$(jq -r .headRefOid <<<"$metadata")"
task="review-${selector##*/}-$number"
git -C "$canonical" fetch "$remote" "+refs/pull/$number/head:refs/remotes/$remote/pr-$number" "+refs/heads/$base:refs/remotes/$remote/$base"
"$SCRIPT_DIR/project-worktree.sh" create "$selector" "$task" --base "refs/remotes/$remote/pr-$number"
target="$(project_worktree_root "$ROOT" "$selector")/$task"
[[ $(git -C "$target" rev-parse HEAD) == "$head" ]] || {
  echo "Existing task has a different revision. Preserve and synchronize it before review: $target" >&2
  exit 1
}

# A local, ignored handoff file; all content stays beside its public/EMU checkout.
context="$target/.review-context.md"
cat >"$context" <<CONTEXT
Review $PR_URL using the workspace peanut-review skill. Read $ROOT/AGENTS.md
and the target project's instructions. Target checkout: $target
Use base $remote/$base and the PR's current revision $head. Reuse its session
and configured reviewers. Keep all review output local; finish with a publication
dry-run. Do not publish comments, approvals, or other remote state.
CONTEXT
exclude="$(git -C "$target" rev-parse --path-format=absolute --git-path info/exclude)"
grep -Fxq /.review-context.md "$exclude" || printf '\n/.review-context.md\n' >>"$exclude"
window="${selector//\//-}-$number"
if [[ -n ${TMUX:-} ]]; then
  tmux new-window -n "$window" -c "$target"
  pane="$(tmux split-window -h -c "$target" -P -F '#{pane_id}')"
else
  tmux new-session -d -s "$window" -c "$target"
  pane="$(tmux split-window -h -t "$window" -c "$target" -P -F '#{pane_id}')"
fi
if ! $NO_CODEX; then
  printf -v command 'cd %q && codex "$(cat %q)"' "$target" "$context"
  tmux send-keys -t "$pane" "$command" Enter
fi
printf 'PR: %s\nWorktree: %s\nWindow: %s\n' "$PR_URL" "$target" "$window"
[[ -n ${TMUX:-} ]] || exec tmux attach -t "$window"
