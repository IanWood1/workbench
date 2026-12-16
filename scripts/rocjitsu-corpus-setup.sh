#!/usr/bin/env bash
# Prepare corpus workloads independently of the selected rocjitsu source build.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$SCRIPT_DIR/utils/rocjitsu-env.sh"
rocjitsu_no_args "$@"
rocjitsu_corpus_context
# Refuse to test a workload pinned to a different SDK than the selected compiler.
while IFS= read -r requirement; do
  case "$requirement" in
    rocm-sdk-core==*) continue ;; # Transitive in the corpus requirements.
    rocm==* | rocm-sdk-*)
      if ! grep -Fxq -- "$requirement" "$CORPUS_SOURCE_DIR/benchmarks/requirements.txt"; then
        echo "Corpus SDK pins differ from $ROCJITSU_SDK_REQUIREMENTS: $requirement" >&2
        exit 1
      fi
      ;;
  esac
done < "$ROCJITSU_SDK_REQUIREMENTS"
"$SCRIPT_DIR/rocjitsu-sdk-setup.sh"
if [[ ! -x "$CORPUS_VENV/bin/python" ]]; then
  workspace_run "Create rocjitsu corpus environment" uv venv --python python3.12 "$CORPUS_VENV"
fi
workspace_run "Install rocjitsu corpus tools" uv pip install --python "$CORPUS_VENV/bin/python" --link-mode hardlink --pre \
  --index-url https://pypi.org/simple -r "$CORPUS_SOURCE_DIR/requirements.txt"
workspace_run "Install rocjitsu corpus workloads" uv pip install --python "$CORPUS_VENV/bin/python" --link-mode hardlink \
  -r "$CORPUS_SOURCE_DIR/benchmarks/requirements.txt"
workspace_run "Check rocjitsu corpus environment" uv pip check --python "$CORPUS_VENV/bin/python"
copy_project_agents_md "$SUPER_WORKSPACE" "$CORPUS_SOURCE_DIR" "$PROJECT_FAMILY/rocjitsu-test-corpus"
exclude="$(git -C "$CORPUS_SOURCE_DIR" rev-parse --path-format=absolute --git-path info/exclude)"
for pattern in /AGENTS.md /.venv/ /.pytest-cache/; do
  if ! grep -Fxq "$pattern" "$exclude"; then
    printf '\n%s\n' "$pattern" >> "$exclude"
  fi
done
printf 'Corpus environment ready: %s\n' "$CORPUS_VENV"
