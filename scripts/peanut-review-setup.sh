#!/usr/bin/env bash
# Install workspace review dependencies and check configured runners.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$SCRIPT_DIR/../.envrc"
# shellcheck source=utils/command-output.sh
source "$SCRIPT_DIR/utils/command-output.sh"

usage() {
  echo "Usage: $(basename "$0") [--check]"
  echo "Prepare a compatible tool environment, then check review prerequisites."
  echo "--check validates the existing environment without installing packages."
}

install=true
case "${1:-}" in
  --check) install=false ;;
  -h | --help)
    usage
    exit 0
    ;;
  "") ;;
  *)
    usage >&2
    exit 2
    ;;
esac
if (($# > 1)); then
  usage >&2
  exit 2
fi

if $install; then
  if [[ "$TOOLING_ENV_DIR" == "$SUPER_WORKSPACE/.venv" ]]; then
    if [[ ! -x "$PR_PYTHON" ]]; then
      if [[ -n "$TOOLING_UV" ]]; then
        workspace_run "Create review tool environment" "$TOOLING_UV" venv "$TOOLING_ENV_DIR"
      else
        workspace_run "Create review tool environment" python3 -m venv "$TOOLING_ENV_DIR"
      fi
    fi
    if [[ -n "$TOOLING_UV" ]]; then
      workspace_run "Install review tools" "$TOOLING_UV" pip install --python "$PR_PYTHON" \
        -e "${TOOLING_SOURCE_ROOT}[dev]"
    else
      workspace_run "Install review tools" "$PR_PYTHON" -m pip install -e "${TOOLING_SOURCE_ROOT}[dev]"
    fi
  else
    echo "Reusing compatible shared tool environment: $TOOLING_ENV_DIR"
  fi
fi

python_bin="$PR_PYTHON"
if [[ ! -x "$python_bin" ]]; then
  echo "Missing task tool environment. Run peanut-review-setup.sh first." >&2
  exit 1
fi
if ! tooling_env_python_compatible "$python_bin" "$TOOLING_SOURCE_ROOT/pyproject.toml"; then
  echo "Tool environment does not satisfy $TOOLING_SOURCE_ROOT/pyproject.toml; run peanut-review-setup.sh." >&2
  exit 1
fi
"$python_bin" - "$WORKSPACE_MAIN_ROOT" <<'PY'
import json
from pathlib import Path
import shutil
import sys

from peanut_review.validation import validate_project_config
import pygments  # noqa: F401

workspace = Path(sys.argv[1])
config_path = workspace / ".cache/peanut-review/.peanut-review.json"
config = validate_project_config(
    json.loads(config_path.read_text()),
    config_path=config_path,
    default_personas_dir=workspace / "tools/peanut-review/peanut_review/personas",
)
commands = {"git", "gh"}
runners = {agent["runner"] for agent in config["agents"]}
for runner in runners:
    commands.update({"cursor": {"cursor-agent", "jq"}, "codex": {"codex"}, "opencode": {"opencode"}}[runner])
missing = [command for command in sorted(commands) if shutil.which(command) is None]
print(f"Review configuration valid: {len(config['agents'])} agents")
print(f"Session root: {config['reviewRoot']}")
if missing:
    print("Missing review prerequisites: " + ", ".join(missing), file=sys.stderr)
    print("Install the missing commands and authenticate the configured runners before launching reviews.", file=sys.stderr)
    raise SystemExit(1)
print("Review prerequisites found. Runner authentication and model access must be checked when launching a review.")
PY
