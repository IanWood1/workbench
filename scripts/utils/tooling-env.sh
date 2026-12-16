#!/usr/bin/env bash
# Select a Python environment for workspace tools without mutating a shared one.

tooling_env_python_compatible() {
  local python_bin="$1" pyproject="$2"
  "$python_bin" - "$pyproject" <<'PY'
import sys

try:
    import tomllib
    from importlib import metadata
    from packaging.requirements import Requirement
    from packaging.specifiers import SpecifierSet
    from packaging.version import Version

    project = tomllib.loads(open(sys.argv[1], encoding="utf-8").read())["project"]
    if Version(".".join(map(str, sys.version_info[:3]))) not in SpecifierSet(project["requires-python"]):
        raise SystemExit(1)
    dependencies = list(project.get("dependencies", []))
    dependencies.extend(project.get("optional-dependencies", {}).get("dev", []))
    environment = {"extra": "dev"}
    for raw in dependencies:
        requirement = Requirement(raw)
        if requirement.marker and not requirement.marker.evaluate(environment):
            continue
        try:
            installed = Version(metadata.version(requirement.name))
        except metadata.PackageNotFoundError:
            raise SystemExit(1)
        if requirement.specifier and installed not in requirement.specifier:
            raise SystemExit(1)
except (ImportError, KeyError, OSError, ValueError):
    raise SystemExit(1)
PY
}

tooling_env_select() {
  local workspace_root="$1" main_workspace_root="$2"
  local source_root="$workspace_root/tools/peanut-review"
  local task_env="$workspace_root/.venv"
  local main_env="$main_workspace_root/.venv"
  local selected_env="$task_env"
  local inherited_venv="${VIRTUAL_ENV:-}" path_entry path_tail
  local -a path_entries=() clean_path=()

  if [[ -x "$task_env/bin/python" ]]; then
    selected_env="$task_env"
  elif [[ "$main_workspace_root" != "$workspace_root" \
      && -x "$main_env/bin/python" ]] \
      && tooling_env_python_compatible "$main_env/bin/python" "$source_root/pyproject.toml"; then
    selected_env="$main_env"
  fi

  export TOOLING_SOURCE_ROOT="$source_root"
  export TOOLING_ENV_DIR="$selected_env"
  export PR_PYTHON="$selected_env/bin/python"
  export PYTHONPATH="$source_root${PYTHONPATH:+:$PYTHONPATH}"
  IFS=: read -r -a path_entries <<<"${PATH:-}"
  for path_entry in "${path_entries[@]}"; do
    [[ "$path_entry" == "$main_env/bin" ]] && continue
    if [[ -n "$inherited_venv" && "$inherited_venv" != "$selected_env" \
        && "$path_entry" == "$inherited_venv/bin" ]]; then
      continue
    fi
    clean_path+=("$path_entry")
  done
  printf -v path_tail '%s:' "${clean_path[@]}"
  path_tail="${path_tail%:}"
  export PATH="$selected_env/bin:$workspace_root/tools/peanut-review/bin:$workspace_root/scripts${path_tail:+:$path_tail}"
  if [[ -x "$PR_PYTHON" ]]; then
    export VIRTUAL_ENV="$selected_env"
  else
    unset VIRTUAL_ENV
  fi

  if command -v uv >/dev/null 2>&1; then
    TOOLING_UV="$(command -v uv)"
    export TOOLING_UV
  elif [[ -x "$main_env/bin/uv" ]]; then
    export TOOLING_UV="$main_env/bin/uv"
  else
    export TOOLING_UV=''
  fi
}
