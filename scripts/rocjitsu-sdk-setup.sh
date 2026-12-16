#!/usr/bin/env bash
# Install a shared SDK once for each requirements revision, without corpus tools.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$SCRIPT_DIR/utils/rocjitsu-env.sh"
rocjitsu_no_args "$@"
mkdir -p "$ROCJITSU_SDK_CACHE"
# Serialize installs at the final path: moving a venv breaks executable shebangs.
exec {sdk_lock}>"$ROCJITSU_SDK_VENV.lock"
flock "$sdk_lock"
if [[ ! -f "$ROCJITSU_SDK_VENV/.ready" ]]; then
  if [[ ! -x "$ROCJITSU_SDK_VENV/bin/python" ]]; then
    workspace_run "Create rocjitsu SDK environment" uv venv --python python3.12 "$ROCJITSU_SDK_VENV"
  fi
  workspace_run "Install rocjitsu SDK" uv pip install --python "$ROCJITSU_SDK_VENV/bin/python" --link-mode hardlink \
    -r "$ROCJITSU_SDK_REQUIREMENTS"
  workspace_run "Check rocjitsu SDK environment" uv pip check --python "$ROCJITSU_SDK_VENV/bin/python"
  "$ROCJITSU_SDK_VENV/bin/rocm-sdk" path --root >/dev/null
  cp "$ROCJITSU_SDK_REQUIREMENTS" "$ROCJITSU_SDK_VENV/.ready"
fi
printf 'Shared SDK ready: %s\n' "$ROCJITSU_SDK_VENV"
