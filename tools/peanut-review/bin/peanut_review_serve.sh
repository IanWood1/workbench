#!/bin/bash
# Modified for Workbench from sjain-stanford/claude-workspace (Apache-2.0).
# Launch the peanut-review web server with sensible defaults for local use,
# inheriting the calling shell's environment so `gh` picks up the user's
# real PAT / `gh auth` token (essential for "Push to GitHub").
#
# Defaults:
#   root      $HOME/reviews   (override: $PR_ROOT or --root)
#   host      127.0.0.1, including in Docker
#                              (override: $PR_HOST or --host)
#   port      1370           (override: $PR_PORT or --port)
#   base-url  empty           (override: $PR_BASE_URL or --base-url)
#
# Any extra flags are forwarded to `peanut-review serve`.
set -euo pipefail

SCRIPT_DIR="$(dirname "$(realpath "$0")")"
PACKAGE_DIR="$(dirname "$SCRIPT_DIR")"

ROOT="${PR_ROOT:-$HOME/reviews}"
HOST="${PR_HOST:-127.0.0.1}"
PORT="${PR_PORT:-1370}"
BASE_URL="${PR_BASE_URL:-}"

# Workspace defaults show both storage boundaries in the same dashboard.
# An explicit root selection keeps standalone and public-only servers isolated.
ROOT_ARGS=(--root "$ROOT")
EXPLICIT_ROOT=false
for arg in "$@"; do
  case "$arg" in --root | --root=*) EXPLICIT_ROOT=true ;; esac
done
if "$EXPLICIT_ROOT"; then ROOT_ARGS=(); fi
if ! "$EXPLICIT_ROOT" && [[ -n "${PEANUT_INTERNAL_REVIEW_ROOT:-}" \
  && -n "${PEANUT_PUBLIC_REVIEW_ROOT:-}" \
  && "$ROOT" == "$PEANUT_INTERNAL_REVIEW_ROOT" ]]; then
  ROOT_ARGS+=(--root "$PEANUT_PUBLIC_REVIEW_ROOT")
fi
if ! "$EXPLICIT_ROOT"; then mkdir -p "$ROOT"; fi

if [[ -n "${PR_PYTHON:-}" ]]; then
  PY="$PR_PYTHON"
elif [[ -x "$PACKAGE_DIR/.venv/bin/python" ]]; then
  PY="$PACKAGE_DIR/.venv/bin/python"
else
  PY="python3"
fi

export PYTHONPATH="${PACKAGE_DIR}${PYTHONPATH:+:$PYTHONPATH}"

exec "$PY" -m peanut_review serve \
  "${ROOT_ARGS[@]}" \
  --host "$HOST" \
  --port "$PORT" \
  --base-url "$BASE_URL" \
  "$@"
