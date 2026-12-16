"""Exercise conversation reuse through real local wrappers and supervisors."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

import pytest

import peanut_review
from peanut_review import launch, runtime, session as sess


_FAKE_PROVIDER = r'''
import json
import os
from pathlib import Path
import subprocess
import sys
import time

session = Path(os.environ["PEANUT_SESSION"])
name = os.environ["GIT_AUTHOR_NAME"]
args = sys.argv[1:]
runner = "codex" if Path(sys.argv[0]).name == "codex" else "cursor"
flag = "resume" if runner == "codex" else "--resume"
requested = args[args.index(flag) + 1] if flag in args else None
calls = session / "fake-calls.jsonl"
number = len(calls.read_text().splitlines()) + 1 if calls.exists() else 1
meta = json.loads((session / "log" / name / "meta.json").read_text())
with calls.open("a") as stream:
    stream.write(json.dumps({"args": args, "requested": requested, "wrapper_meta": meta}) + "\n")
mode_path = session / "fake-mode"
mode = mode_path.read_text() if mode_path.exists() else "success"
print("fake provider diagnostics", file=sys.stderr, flush=True)
if requested and mode == "fail":
    sys.exit(23)
identity = requested or f"fake-{runner}-{number}"
if requested and mode == "mismatch":
    identity = "different-conversation"
def emit(event):
    print(json.dumps(event), flush=True)
if runner == "codex":
    emit({"type": "thread.started", "thread_id": identity})
else:
    emit({"type": "system", "subtype": "init", "session_id": identity})
if mode == "hold":
    while not (session / "fake-release").exists():
        time.sleep(0.02)
text = f"Completed fake {runner} pass {number}"
usage = {"input_tokens": 100, "cached_input_tokens": 80, "output_tokens": 20}
if runner == "codex":
    Path(args[args.index("--output-last-message") + 1]).write_text(text + "\n")
    emit({"type": "item.completed", "item": {"type": "agent_message", "text": text}})
    emit({"type": "turn.completed", "usage": usage})
else:
    emit({"type": "result", "session_id": identity, "result": text, "usage": usage})
subprocess.run([sys.executable, "-m", "peanut_review", "--session", str(session),
                "signal", "round-done", "--author", name], check=True,
               stdout=sys.stderr, stderr=sys.stderr)
'''


def _git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def _wait_until(predicate, diagnostics, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(0.02)
    pytest.fail(f"timed out waiting for fake provider: {diagnostics()}")


def _calls(directory):
    path = directory / "fake-calls.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


@pytest.fixture(params=["codex", "cursor"])
def local_provider(tmp_path, monkeypatch, request):
    if not shutil.which("jq"):
        pytest.skip("real local runner wrappers require jq")
    runner = request.param
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CODEX_HOME", str(home / ".codex"))
    monkeypatch.setenv("PYTHONPATH", str(Path(peanut_review.__file__).resolve().parent.parent))
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    executable = fake_bin / ("codex" if runner == "codex" else "cursor-agent")
    executable.write_text(f"#!{sys.executable}\n" + _FAKE_PROVIDER)
    executable.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake_bin}:{os.environ['PATH']}")
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "config", "user.email", "test@example.com")
    (repo / ".cursor").mkdir()
    (repo / ".cursor/cli.json").write_text(json.dumps({
        "permissions": {"allow": ["Shell(peanut-review **)"], "deny": ["Delete(**)"]},
    }))
    (repo / "source.txt").write_text("base\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-s", "-m", "Base")
    (repo / "source.txt").write_text("topic\n")
    _git(repo, "commit", "-q", "-s", "-a", "-m", "Topic")
    directory = tmp_path / "session"
    processes = []
    yield runner, repo, directory, processes
    # A failed assertion must not leave a fake supervisor or provider running.
    for pid in processes:
        metadata = runtime.read_agent_meta(directory, "Agent")
        for pgid in (metadata.get("pgid"), pid):
            if pgid:
                try:
                    os.killpg(pgid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        try:
            os.waitpid(pid, 0)
        except ChildProcessError:
            pass


def _create(provider, role="reviewer"):
    runner, repo, directory, _ = provider
    sess.create_session(
        workspace=str(repo), base_ref="HEAD~1", topic_ref="HEAD",
        agents=[{"name": "Agent", "model": "fake-model", "runner": runner,
                 "role": role, "persona": "vera.md"}],
        session_dir=str(directory), timeout=20,
    )
    return directory


def _start(provider, *, role="reviewer", fresh_context=False):
    _, _, directory, processes = provider
    if role == "curator":
        result = launch.launch_curator(directory, fresh_context=fresh_context)[0]
    else:
        result = launch.launch_agents(directory, agent_names=["Agent"], fresh_context=fresh_context)[0]
    processes.append(result["supervisor_pid"])
    return result


def _finish(provider, result):
    _, _, directory, processes = provider
    pid = result["supervisor_pid"]

    def exited():
        try:
            return os.waitpid(pid, os.WNOHANG)[0] == pid
        except ChildProcessError:
            return bool(runtime.read_agent_meta(directory, "Agent").get("end"))

    _wait_until(exited, lambda: (directory / "log/Agent.log").read_text())
    processes.remove(pid)
    return runtime.read_agent_meta(directory, "Agent")


@pytest.mark.parametrize("role", ["reviewer", "curator"])
def test_local_resume_survives_wrapper_metadata_and_preserves_history(local_provider, role):
    runner = local_provider[0]
    directory = _create(local_provider, role)
    first = _start(local_provider, role=role)
    first_meta = _finish(local_provider, first)
    identity = f"fake-{runner}-1"
    assert "--resume-session" not in first["cmd"]
    assert first_meta["conversation_mode"] == "fresh"
    assert first_meta["conversation_id"] == identity
    assert first_meta["conversation_verified"] is True
    assert first_meta["conversation_run_id"]
    assert first_meta["resume_session"] is None  # Written by the real shell wrapper.
    assert first_meta["usage"] == {"input_tokens": 100, "cached_input_tokens": 80, "output_tokens": 20}
    assert first_meta["process_state"] == runtime.PROCESS_EXITED
    first_log = directory / "log/Agent"
    original_stream = (first_log / "stream.jsonl").read_text()
    original_output = (first_log / "output.md").read_text()
    original_prompt = (directory / "prompts/Agent.md").read_text()
    assert f"Completed fake {runner} pass 1" in original_output
    assert "fake provider diagnostics" in (first_log / "stderr.log").read_text()
    assert json.loads((directory / "conversations/Agent.json").read_text())["outcome"] == "done"

    second = _start(local_provider, role=role)
    second_meta = _finish(local_provider, second)
    resume_index = second["cmd"].index("--resume-session")
    assert second["cmd"][resume_index + 1] == identity
    assert _calls(directory)[1]["requested"] == identity
    assert second_meta["conversation_mode"] == "resume"
    assert second_meta["conversation_reason"] == "compatible conversation"
    assert second_meta["conversation_id"] == identity
    assert second_meta["requested_conversation_id"] == identity
    assert second_meta["resume_session"] == identity
    assert second_meta["conversation_run_id"] != first_meta["conversation_run_id"]
    assert second_meta["process_state"] == runtime.PROCESS_EXITED
    # This field comes from the real wrapper metadata initialization; the
    # final metadata above must also retain the supervisor conversation state.
    assert _calls(directory)[1]["wrapper_meta"]["resume_session"] == identity
    history = list((directory / "history/Agent").iterdir())
    assert len(history) == 1
    assert (history[0] / "log/stream.jsonl").read_text() == original_stream
    assert (history[0] / "log/output.md").read_text() == original_output
    assert (history[0] / "prompt.md").read_text() == original_prompt
    assert json.loads((history[0] / "conversation.json").read_text())["conversation_id"] == identity
    assert f"Completed fake {runner} pass 2" in (first_log / "output.md").read_text()
    assert "Continue your existing assigned role" in (directory / "prompts/Agent.md").read_text()

    fresh = _start(local_provider, role=role, fresh_context=True)
    fresh_meta = _finish(local_provider, fresh)
    assert "--resume-session" not in fresh["cmd"]
    assert _calls(directory)[2]["requested"] is None
    assert fresh_meta["conversation_mode"] == "fresh"
    assert fresh_meta["conversation_reason"] == "fresh context requested"
    assert fresh_meta["conversation_id"] == f"fake-{runner}-3"
    assert len(list((directory / "history/Agent").iterdir())) == 2


@pytest.mark.parametrize("failure", ["fail", "mismatch"])
def test_local_resume_failure_never_retries_fresh(local_provider, failure):
    directory = _create(local_provider)
    _finish(local_provider, _start(local_provider))
    (directory / "fake-mode").write_text(failure)
    result = _start(local_provider)
    metadata = _finish(local_provider, result)
    assert len(_calls(directory)) == 2
    assert _calls(directory)[1]["requested"] == f"fake-{local_provider[0]}-1"
    assert metadata["conversation_mode"] == "resume"
    assert metadata["process_state"] == runtime.PROCESS_FAILED
    assert "no fresh retry was attempted" in metadata["conversation_error"]
    assert json.loads((directory / "conversations/Agent.json").read_text())["outcome"] == "failed"
    agent = sess.load_session(directory).agents[0]
    assert runtime.derive_agent_status(directory, agent) == "failed"


def test_local_duplicate_live_launch_is_rejected(local_provider):
    directory = _create(local_provider)
    (directory / "fake-mode").write_text("hold")
    result = _start(local_provider)
    _wait_until(lambda: _calls(directory), lambda: runtime.read_agent_meta(directory, "Agent"))
    record_before = (directory / "conversations/Agent.json").read_text()
    with pytest.raises(ValueError, match="cannot rerun live agent"):
        launch.launch_agents(directory, agent_names=["Agent"])
    assert len(_calls(directory)) == 1
    assert (directory / "conversations/Agent.json").read_text() == record_before
    (directory / "fake-release").touch()
    metadata = _finish(local_provider, result)
    assert metadata["process_state"] == runtime.PROCESS_EXITED
