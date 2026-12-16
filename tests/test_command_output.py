"""Verify bounded console output without losing diagnostics or exit status."""

import os
from pathlib import Path
import shlex
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "scripts/utils/command-output.sh"


@pytest.fixture
def repository(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    return tmp_path


def run_helper(repository, code, *, runner="workspace_run", arguments=(), environment=None):
    return subprocess.run(
        ["bash", "-euo", "pipefail", "-c",
         'source "$1"; shift; ' + runner + ' "fixture command" "$@"; echo reached >&2',
         "bash", str(HELPER), sys.executable, "-c", code, *arguments],
        cwd=repository, text=True, capture_output=True,
        env={**os.environ, "WORKSPACE_VERBOSE": "0", "WORKSPACE_TRACE": "0", **(environment or {})},
    )


def saved_log(repository):
    logs = list((repository / ".git/workspace-logs").glob("*.log"))
    assert len(logs) == 1
    return logs[0]


def test_success_is_concise_and_full_output_is_saved(repository):
    result = run_helper(repository, "import sys; print('stdout\\n' * 500); print('stderr', file=sys.stderr)")
    assert result.returncode == 0
    assert result.stdout == ""
    assert len(result.stderr.splitlines()) == 3
    assert "OK: fixture command" in result.stderr
    log = saved_log(repository)
    assert log.read_text().count("stdout\n") == 500
    assert "stderr\n" in log.read_text()
    assert log.stat().st_mode & 0o077 == 0
    assert str(log) in result.stderr
    assert subprocess.run(["git", "status", "--porcelain"], cwd=repository, capture_output=True).stdout == b""


@pytest.mark.parametrize("code", [
    "import sys; print('noise\\n' * 10000); print('last diagnostic'); sys.exit(23)",
    "import sys; print('x' * 100000); print('last diagnostic'); sys.exit(23)",
])
def test_failure_excerpt_is_bounded_and_status_is_preserved(repository, code):
    result = run_helper(repository, code)
    assert result.returncode == 23
    assert result.stdout == ""
    assert "FAILED: fixture command (exit 23; log:" in result.stderr
    assert "last diagnostic" in result.stderr
    assert "reached" not in result.stderr
    assert len(result.stderr.encode()) < 9000
    assert len(result.stderr.splitlines()) <= 63
    log = saved_log(repository)
    assert len(log.read_bytes()) > 50000
    assert log.read_text().endswith("last diagnostic\n")


@pytest.mark.parametrize("argument", ["-N", "--show-only=json-v1", "--collect-only", "--list", "--help", "-v"])
def test_explicit_test_output_is_passed_through(repository, argument):
    result = run_helper(repository, 'print(\'{"tests": []}\')', runner="workspace_run_test", arguments=(argument,))
    assert result.returncode == 0
    assert result.stdout == '{"tests": []}\n'
    assert result.stderr == "reached\n"
    assert not (repository / ".git/workspace-logs").exists()


def test_ordinary_test_selection_stays_bounded(repository):
    result = run_helper(repository, "print('test output\\n' * 1000)", runner="workspace_run_test", arguments=("-R", "pattern"))
    assert result.returncode == 0
    assert result.stdout == ""
    assert len(result.stderr.splitlines()) == 3
    assert "test output" in saved_log(repository).read_text()


def test_verbose_opt_in_streams_output_and_preserves_status(repository):
    result = run_helper(repository, "import sys; print('live output'); sys.exit(17)", environment={"WORKSPACE_VERBOSE": "1"})
    assert result.returncode == 17
    assert result.stdout == "live output\n"
    assert "reached" not in result.stderr
    assert not (repository / ".git/workspace-logs").exists()


def test_trace_requires_opt_in(repository):
    result = run_helper(repository, "print('quiet')", environment={"WORKSPACE_TRACE": "1"})
    assert result.returncode == 0
    assert "+ workspace_run" in result.stderr


def test_nonrepository_commands_get_a_private_temporary_log(tmp_path):
    result = run_helper(tmp_path, "print('outside git')", environment={"TMPDIR": str(tmp_path)})
    assert result.returncode == 0
    logs = list(tmp_path.glob("workspace-logs.*/*.log"))
    assert len(logs) == 1
    assert logs[0].read_text() == "outside git\n"
    assert logs[0].parent.stat().st_mode & 0o077 == 0


def test_nested_failure_stops_setup_before_the_next_stage(repository):
    script = f'''
source {shlex.quote(str(HELPER))}
workspace_run "first stage" bash -c 'echo stage-error >&2; exit 29'
workspace_run "second stage" touch should-not-exist
'''
    result = subprocess.run(["bash", "-euo", "pipefail", "-c", script], cwd=repository, capture_output=True, text=True)
    assert result.returncode == 29
    assert "stage-error" in result.stderr
    assert not (repository / "should-not-exist").exists()
