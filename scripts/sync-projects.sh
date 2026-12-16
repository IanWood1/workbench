#!/usr/bin/env bash
# Fetch canonical public and EMU clones without changing any checkout.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SUPER_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=utils/worktree-lib.sh
source "$SCRIPT_DIR/utils/worktree-lib.sh"

pids=() repos=()
while IFS= read -r -d '' directory; do
  selector="${directory#"$SUPER_ROOT/"}"
  echo "Fetching $selector..."
  git -C "$directory" fetch --quiet --all --prune &
  pids+=("$!")
  repos+=("$selector")
done < <(project_canonical_dirs "$SUPER_ROOT")

failed=0
for i in "${!pids[@]}"; do
  if ! wait "${pids[$i]}"; then
    echo "FAILED: ${repos[$i]}" >&2
    failed=$((failed + 1))
  fi
done
echo "Fetched ${#repos[@]} repo(s), $failed failed."
exit $((failed > 0))
