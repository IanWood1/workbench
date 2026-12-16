#!/usr/bin/env bash
# Prepare source-owned Python tools and the shared pinned SDK.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=utils/rocjitsu-env.sh
source "$SCRIPT_DIR/utils/rocjitsu-env.sh"
rocjitsu_no_args "$@"
rocjitsu_source_context

CLANG_FORMAT_VERSION=18.1.4
formatter_bin="$ROCJITSU_PROJECT_DIR/.tools/bin"
formatter_link="$formatter_bin/clang-format"
formatter_target="$(realpath -m --relative-to="$formatter_bin" "$ROCJITSU_VENV/bin/clang-format")"
# Recognize the previous managed corpus link when migrating an existing task.
legacy_corpus="$(project_worktree_root "$SUPER_WORKSPACE" "$PROJECT_FAMILY/rocjitsu-test-corpus")/$PROJECT_TASK"
legacy_formatter="$(realpath -m --relative-to="$formatter_bin" "$legacy_corpus/.venv/bin/clang-format")"
if [[ -e "$formatter_link" || -L "$formatter_link" ]]; then
  if [[ ! -L "$formatter_link" || ( "$(readlink "$formatter_link")" != "$formatter_target" &&
      "$(readlink "$formatter_link")" != "$legacy_formatter" ) ]]; then
    echo "Refusing to replace unrelated formatter: $formatter_link" >&2
    echo "Move it aside before running rocjitsu-env-setup.sh again." >&2
    exit 1
  fi
fi

"$SCRIPT_DIR/rocjitsu-sdk-setup.sh"

if [[ ! -x "$ROCJITSU_VENV/bin/python" ]]; then
  workspace_run "Create rocjitsu environment" uv venv --python python3.12 "$ROCJITSU_VENV"
fi

# General development packages use PyPI; the GPU requirements declare the AMD
# index and pins themselves. Never mix in the older requirements-rocm.txt.
workspace_run "Install rocjitsu development tools" uv pip install --python "$ROCJITSU_VENV/bin/python" --link-mode hardlink \
  --pre \
  --index-url https://pypi.org/simple \
  -e "$ROCJITSU_SOURCE_DIR/lib/python" pip pre-commit pytest pytest-xdist

# pre-commit supplies PyYAML. Require the editor's package pin to match the
# project's hook before installing it; .clang-format alone does not pin a version.
"$ROCJITSU_VENV/bin/python" - "$ROCJITSU_PROJECT_DIR/.pre-commit-config.yaml" "$CLANG_FORMAT_VERSION" <<'PY'
from pathlib import Path
import sys

import yaml

config_path = Path(sys.argv[1])
expected = "v" + sys.argv[2]
try:
    config = yaml.safe_load(config_path.read_text())
    revisions = [
        repo.get("rev")
        for repo in config["repos"]
        if any(hook.get("id") == "clang-format" for hook in repo.get("hooks", []))
    ]
    if revisions != [expected]:
        raise ValueError(f"expected one clang-format hook at {expected}, found {revisions!r}")
except (OSError, ValueError, TypeError, KeyError, AttributeError, yaml.YAMLError) as error:
    sys.exit(
        f"Cannot match clang-format to {config_path}: {error}. "
        "Review the project hook and CLANG_FORMAT_VERSION in rocjitsu-env-setup.sh, "
        "update them together, then rerun setup."
    )
PY
workspace_run "Install rocjitsu formatter" uv pip install --python "$ROCJITSU_VENV/bin/python" --link-mode hardlink \
  --index-url https://pypi.org/simple "clang-format==$CLANG_FORMAT_VERSION"
workspace_run "Check rocjitsu environment" uv pip check --python "$ROCJITSU_VENV/bin/python"

# Project instructions are tracked in super, because projects/ is ignored.
# shellcheck source=utils/worktree-lib.sh
source "$SCRIPT_DIR/utils/worktree-lib.sh"
copy_project_agents_md "$SUPER_WORKSPACE" "$ROCJITSU_PROJECT_DIR" "$PROJECT_FAMILY/rocm-systems"

# Keep workspace-managed instructions, tools, and the environment out of diffs.
exclude="$(git -C "$ROCJITSU_PROJECT_DIR" rev-parse --path-format=absolute --git-path info/exclude)"
for pattern in /AGENTS.md /.venv/ /.tools/; do
  if ! grep -Fxq "$pattern" "$exclude"; then
    printf '\n%s\n' "$pattern" >> "$exclude"
  fi
done

if [[ ! -x "$ROCJITSU_VENV/bin/clang-format" ]]; then
  echo "Missing installed formatter: $ROCJITSU_VENV/bin/clang-format" >&2
  exit 1
fi
mkdir -p "$formatter_bin"
ln -sfnT "$formatter_target" "$formatter_link"

echo "Source Python environment ready: $ROCJITSU_VENV"
