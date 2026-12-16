"""Exercise wrapper argv and stream handling without calling model services."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest


RUNNERS = Path(__file__).parents[1] / "peanut_review" / "runners"


@pytest.fixture
def runner_env(tmp_path):
    workspace = tmp_path / "workspace with spaces"
    (workspace / ".cursor").mkdir(parents=True)
    (workspace / ".cursor" / "cli.json").write_text(
        json.dumps({"permissions": {"deny": ["Write(**)"]}})
    )
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    # Keep the executable independent of the Python environment used by pytest.
    fake = """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
Path(os.environ['ARGV_FILE']).write_text(json.dumps(sys.argv[1:]))
if '--output-last-message' in sys.argv:
    Path(sys.argv[sys.argv.index('--output-last-message') + 1]).write_text('final reply\\n')
print(json.dumps({'type': 'result', 'result': 'final reply'}))
print('diagnostic only', file=sys.stderr)
"""
    for executable in ("codex", "cursor-agent"):
        path = bin_dir / executable
        path.write_text(fake)
        path.chmod(0o755)
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}",
               ARGV_FILE=str(tmp_path / "argv.json"), PEANUT_SUPERVISOR_PID="123")
    return workspace, tmp_path / "output", env


def run_wrapper(runner, runner_env, *extra):
    workspace, output_dir, env = runner_env
    return subprocess.run(
        ["bash", str(RUNNERS / f"{runner}-agent-task.sh"),
         "--workspace", str(workspace), "--output-dir", str(output_dir),
         "--name", "review", *extra],
        capture_output=True, text=True, env=env, cwd=workspace,
    )


@pytest.mark.parametrize("runner", ["codex", "cursor"])
@pytest.mark.parametrize("resume", [False, True])
def test_runner_fresh_and_exact_resume(runner_env, runner, resume):
    workspace, output_dir, env = runner_env
    session_id = "session $(touch forbidden); `echo unsafe` 'quoted'"
    prompt = "Review $HOME; $(touch forbidden) `echo unsafe` 'quoted'"
    extra = ["--model", "test-model"]
    if runner == "codex":
        extra += ["--reasoning-effort", "high", "--fast-mode",
                  "--sandbox", "read-only", "--add-dir", str(output_dir)]
    if resume:
        extra += ["--resume-session", session_id]
    result = run_wrapper(runner, runner_env, *extra, "--prompt", prompt)
    assert result.returncode == 0, result.stderr
    argv = json.loads(Path(env["ARGV_FILE"]).read_text())
    assert argv[-1] == prompt
    assert "--last" not in argv
    assert "--continue" not in argv
    assert argv[argv.index("--model") + 1] == "test-model"
    assert not (workspace / "forbidden").exists()
    task_dir = output_dir / "review"
    meta = json.loads((task_dir / "meta.json").read_text())
    assert meta["resume_session"] == (session_id if resume else None)
    assert meta["supervisor_pid"] == 123
    assert meta["pid"] > 0
    assert json.loads((task_dir / "stream.jsonl").read_text())["result"] == "final reply"
    assert (task_dir / "stderr.log").read_text() == "diagnostic only\n"
    if runner == "codex":
        common = ["exec", "--cd", str(workspace), "--sandbox", "read-only",
                  "--skip-git-repo-check", "--json", "--output-last-message",
                  str(task_dir / "output.md"), "--model", "test-model", "-c",
                  'model_reasoning_effort="high"', "--enable", "fast_mode",
                  "--add-dir", str(output_dir)]
        assert argv == common + (["resume", session_id] if resume else []) + [prompt]
        assert (task_dir / "output.md").read_text() == "final reply\n"
    else:
        assert argv == ["--print", "--model", "test-model", "--force", "--trust",
                        "--output-format", "stream-json", "--workspace", str(workspace),
                        *(["--resume", session_id] if resume else []), prompt]
        assert not (task_dir / "output.md").exists()


@pytest.mark.parametrize("runner", ["codex", "cursor"])
@pytest.mark.parametrize("args", [
    ["--resume-session"],
    ["--resume-session", ""],
    ["--resume-session", "--prompt", "review"],
    ["--resume-session", "--last", "--prompt", "review"],
    ["--resume-session", "--continue", "--prompt", "review"],
])
def test_runner_rejects_missing_resume_id(runner_env, runner, args):
    result = run_wrapper(runner, runner_env, *args)
    assert result.returncode != 0
    assert "--resume-session requires a non-empty conversation ID" in result.stderr
    assert not Path(runner_env[2]["ARGV_FILE"]).exists()


@pytest.mark.parametrize("runner", ["codex", "cursor"])
def test_runner_dry_run_never_calls_executable(runner_env, runner):
    result = run_wrapper(runner, runner_env, "--dry-run", "--resume-session",
                         "exact-session", "--prompt", "review")
    assert result.returncode == 0, result.stderr
    assert "exact-session" in result.stderr
    assert not Path(runner_env[2]["ARGV_FILE"]).exists()
