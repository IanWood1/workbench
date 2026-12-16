import os
from pathlib import Path
import shlex
import subprocess

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "scripts/utils/tooling-env.sh"


def select_env(tmp_path, compatible):
    workspace = tmp_path / "task"
    main = tmp_path / "main"
    (workspace / "tools/peanut-review").mkdir(parents=True)
    (main / ".venv/bin").mkdir(parents=True)
    main_python = main / ".venv/bin/python"
    main_python.write_text("#!/bin/sh\nexit 0\n")
    main_python.chmod(0o755)
    script = f"""
source {shlex.quote(str(HELPER))}
tooling_env_python_compatible() {{ return {0 if compatible else 1}; }}
export PATH={shlex.quote(str(main / '.venv/bin'))}:$PATH
export VIRTUAL_ENV={shlex.quote(str(main / '.venv'))}
export PR_PYTHON={shlex.quote(str(main_python))}
tooling_env_select {shlex.quote(str(workspace))} {shlex.quote(str(main))}
printf '%s\\n' "$TOOLING_ENV_DIR" "$PR_PYTHON" "$VIRTUAL_ENV" "$PYTHONPATH" "$PATH"
"""
    result = subprocess.run(
        ["bash", "-c", script], check=True, text=True, capture_output=True,
        env={**os.environ, "PATH": os.environ.get("PATH", "")},
    )
    return workspace, main, result.stdout.splitlines()


def test_reuses_compatible_main_tool_environment_without_retargeting(tmp_path):
    workspace, main, output = select_env(tmp_path, compatible=True)
    assert output[0] == str(main / ".venv")
    assert output[1] == str(main / ".venv/bin/python")
    assert output[2] == str(main / ".venv")
    assert output[3].split(":")[0] == str(workspace / "tools/peanut-review")
    assert output[4].split(":")[0] == str(main / ".venv/bin")


def test_incompatible_main_environment_selects_task_env_and_clears_stale_state(tmp_path):
    workspace, main, output = select_env(tmp_path, compatible=False)
    assert output[0] == str(workspace / ".venv")
    assert output[1] == str(workspace / ".venv/bin/python")
    assert output[2] == ""
    assert output[3].split(":")[0] == str(workspace / "tools/peanut-review")
    assert str(main / ".venv/bin") not in output[4].split(":")


def test_existing_task_environment_is_preferred(tmp_path):
    workspace, main, _ = select_env(tmp_path, compatible=True)
    task_python = workspace / ".venv/bin/python"
    task_python.parent.mkdir(parents=True)
    task_python.write_text("#!/bin/sh\nexit 0\n")
    task_python.chmod(0o755)
    output = select_env_with_existing_task(workspace, main)
    assert output[0] == str(workspace / ".venv")
    assert output[2] == str(workspace / ".venv")


def select_env_with_existing_task(workspace, main):
    script = f"""
source {shlex.quote(str(HELPER))}
tooling_env_python_compatible() {{ return 0; }}
tooling_env_select {shlex.quote(str(workspace))} {shlex.quote(str(main))}
printf '%s\\n' "$TOOLING_ENV_DIR" "$PR_PYTHON" "$VIRTUAL_ENV"
"""
    result = subprocess.run(["bash", "-c", script], check=True, text=True,
                            capture_output=True, env={**os.environ, "PATH": os.environ.get("PATH", "")})
    return result.stdout.splitlines()


def test_compatibility_checks_installed_dependencies_and_python(tmp_path):
    import sys
    project = tmp_path / 'pyproject.toml'
    command = ['bash', '-c', 'source "$1"; tooling_env_python_compatible "$2" "$3"',
               'bash', str(HELPER), sys.executable, str(project)]
    for python, requirement, expected in [('>=3.10', 'packaging>=1', 0),
                                           ('>=99', 'packaging>=1', 1),
                                           ('>=3.10', 'packaging>=9999', 1),
                                           ('>=3.10', 'nonexistent-workspace-package', 1)]:
        project.write_text(f'[project]\nrequires-python = "{python}"\ndependencies = ["{requirement}"]\n')
        assert subprocess.run(command, capture_output=True).returncode == expected
