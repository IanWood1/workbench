"""Provider conversations survive process resets, but never cross session/agent identities."""
from __future__ import annotations

import hashlib
from dataclasses import asdict
import json
import os
import shutil
import uuid
from pathlib import Path

from . import runtime, session as sess
from .models import _now_iso


def _path(directory: Path, name: str) -> Path:
    return directory / "conversations" / f"{name}.json"


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) and data.get("version") == 1 else {}
    except (OSError, ValueError):
        return {}


def _save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n")
    temporary.replace(path)


def _contents(path: Path) -> str:
    try:
        return path.read_text()
    except FileNotFoundError:
        return ""


def fingerprint(directory: Path, session, agent, template: Path, *, instructions: str = "", cli_json: str | None = None) -> str:
    """Hash execution identity and stable instructions, excluding changing PR state."""
    home = str((directory / "runtime/cursor" / agent.name).resolve()) if agent.runner == "cursor" else str(Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))).resolve())
    pr = session.github
    data = {
        "session": str(directory.resolve()), "agent": agent.name,
        "host": os.uname().nodename,
        "pr": (pr.hostname, pr.repo.casefold(), pr.number, asdict(pr.account) if pr.account else None) if pr else None,
        "runner": agent.runner, "model": agent.model,
        "reasoning": agent.reasoning_effort, "fast": agent.fast_mode is True,
        "role": agent.role, "workspace": str(Path(session.workspace).resolve()),
        "repo": str(Path(sess.repo_path(session)).resolve()), "home": home,
        "template": template.read_text(),
        "persona": _contents(directory / "personas" / agent.persona) if agent.persona else "",
        "instructions": instructions,
        "permissions": _contents(Path(cli_json)) if cli_json else "",
        "rules": {str(p): _contents(p) for base in {Path(session.workspace), Path(sess.repo_path(session)), Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))} for p in (base / "AGENTS.md", base / "CLAUDE.md")},
    }
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def archive(directory: Path, name: str) -> None:
    """Keep the previous invocation before latest-path consumers are overwritten."""
    log_dir = runtime.agent_log_dir(directory, name)
    paths = [log_dir, directory / "log" / f"{name}.log", directory / "prompts" / f"{name}.md", _path(directory, name)]
    if not any(p.exists() for p in paths):
        return
    history = directory / "history" / name / uuid.uuid4().hex
    history.mkdir(parents=True)
    for source, target in zip(paths, [history / "log", history / "launcher.log", history / "prompt.md", history / "conversation.json"]):
        if source.is_dir():
            shutil.copytree(source, target)
        elif source.exists():
            shutil.copy2(source, target)
    # Prevent stale output/streams from masquerading as this run's initialization.
    if log_dir.exists():
        shutil.rmtree(log_dir)


def prepare(directory: Path, session, agent, stable_fingerprint: str, *, fresh: bool = False, dry_run: bool = False) -> dict:
    previous = _read(_path(directory, agent.name))
    supported = not agent.ssh_target and agent.runner in {"codex", "cursor"}
    if not supported:
        reason = "conversation reuse is unsupported for this transport/runner"
    elif fresh:
        reason = "fresh context requested"
    elif not previous.get("conversation_id"):
        reason = "no recorded conversation"
    elif previous.get("fingerprint") != stable_fingerprint:
        reason = "conversation settings or instructions changed"
    else:
        reason = "compatible conversation"
    resume = supported and not fresh and reason == "compatible conversation"
    decision = {
        "version": 1, "run_id": uuid.uuid4().hex, "fingerprint": stable_fingerprint,
        "runner": agent.runner, "conversation_id": previous.get("conversation_id") if resume else None,
        "conversation_mode": "resume" if resume else "fresh", "conversation_reason": reason,
        "previous_snapshot": previous.get("snapshot"), "previous_outcome": previous.get("outcome"),
        "snapshot": {"head": session.current_head, "base": session.base_ref},
        "outcome": "running", "started_at": _now_iso(),
    }
    if not dry_run and supported:
        with sess._session_lock(directory):
            _save(_path(directory, agent.name), decision)
    return decision


def followup(session, agent, decision: dict, pr_bin: str, directory: Path) -> str:
    import shlex
    command = f"{shlex.quote(pr_bin)} --session {shlex.quote(str(directory))}"
    previous = decision.get("previous_snapshot") or {}
    repo = shlex.quote(sess.repo_path(session))
    lines = [
        "A new Peanut review pass is authorized. Continue your existing assigned role; the previous instruction to finish applied only to the previous pass.",
        f"Previous pass: {decision.get('previous_outcome') or 'unknown'}; snapshot {json.dumps(previous)}.",
        f"Current snapshot: {json.dumps(decision['snapshot'])}.",
        f"Workspace: {session.workspace}. Repository: {sess.repo_path(session)}.",
        f"Peanut identity: {agent.name}. Use --author {agent.name} explicitly for reports, comments, edits, and signals; use --by for resolve/delete.",
        f"Refresh authoritative current comments and resolutions: {command} comments --format json",
    ]
    if agent.role == "curator":
        lines += [
            f"Also refresh deleted records: {command} comments --include-deleted --format json",
            f"Current curation baseline comment: {session.curation_since_comment_id or 'none'}. Inspect all records when deduplicating.",
            "Curate the current comment set using your existing curation instructions; do not act as a reviewer.",
        ]
    else:
        lines += [f"Read current reports: {command} notes --format json", "Reassess existing findings against current code and fixes. Earlier unfinished work is not completed review coverage."]
    lines += [
        f"Full current PR diff: git -C {repo} diff {shlex.quote(session.base_ref)}...{shlex.quote(session.current_head)}",
        "For a normal descendant update on the same base, inspect the change range below. After a rebase, base change, or missing old commit, reassess the full current PR diff instead.",
    ]
    if previous.get("head"):
        old = shlex.quote(previous['head'])
        lines += [f"Check ancestry: git -C {repo} merge-base --is-ancestor {old} {shlex.quote(session.current_head)}", f"Change range (only if ancestry holds and the base is unchanged): git -C {repo} diff {old} {shlex.quote(session.current_head)}"]
    lines += ["Record this pass's tests or explicit persona scope skip. Current session records and current code override remembered conclusions. Old completion signals and approvals do not complete this pass.", f"When finished, execute: {command} signal round-done --author {agent.name}"]
    return "\n\n".join(lines) + "\n"


def _events(directory: Path, name: str):
    path = runtime.agent_log_dir(directory, name) / "stream.jsonl"
    try:
        with path.open(errors="replace") as stream:
            for line in stream:
                try:
                    event = json.loads(line)
                    if isinstance(event, dict) and isinstance(event.get("type"), str):
                        yield event
                except ValueError:
                    continue
    except FileNotFoundError:
        return


def _identity(event: dict, runner: str) -> str | None:
    if runner == "codex" and event.get("type") == "thread.started":
        value = event.get("thread_id")
    elif runner == "cursor" and ((event.get("type"), event.get("subtype")) == ("system", "init") or event.get("type") == "result"):
        value = event.get("session_id")
    else:
        return None
    return value if isinstance(value, str) and value.strip() else None


def observe(directory: Path, name: str, *, final: bool = False) -> str | None:
    """Capture public initialization and detect a resume into a different conversation."""
    meta = runtime.read_agent_meta(directory, name)
    if not meta.get("conversation_run_id") or (meta.get("conversation_verified") and not final):
        return meta.get("conversation_error")
    runner = meta.get("runner")
    if runner not in {"codex", "cursor"} or meta.get("transport") == "ssh":
        return None
    identifiers = []
    for event in _events(directory, name):
        identity = _identity(event, runner)
        if identity:
            identifiers.append(identity)
            if not final:
                break
    requested = meta.get("requested_conversation_id")
    error = None
    if identifiers and (len(set(identifiers)) != 1 or (requested and identifiers[0] != requested)):
        error = "provider returned a different conversation ID; no fresh retry was attempted"
    elif final and requested and not identifiers:
        error = "provider did not confirm the resumed conversation ID; no fresh retry was attempted"
    if error:
        runtime.update_agent_meta(directory, name, {"conversation_error": error})
        return error
    if identifiers:
        identity = identifiers[0]
        runtime.update_agent_meta(directory, name, {"conversation_id": identity, "conversation_verified": True})
        with sess._session_lock(directory):
            record = _read(_path(directory, name))
            if record.get("run_id") == meta['conversation_run_id']:
                record['conversation_id'] = identity
                _save(_path(directory, name), record)
    elif final:
        runtime.update_agent_meta(directory, name, {"conversation_warning": "no provider conversation ID recorded; next pass starts fresh"})
    return None


def finalize(directory: Path, name: str, *, successful: bool) -> str | None:
    error = observe(directory, name, final=True)
    meta = runtime.read_agent_meta(directory, name)
    if not meta.get("conversation_run_id") or meta.get("transport") == "ssh":
        return error
    usage = {key: None for key in ("input_tokens", "cached_input_tokens", "output_tokens")}
    messages, result = [], None
    for event in _events(directory, name):
        values = event.get("usage") if event.get("type") in {"turn.completed", "result"} else None
        if isinstance(values, dict):
            for key in usage:
                value = values.get(key)
                if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                    usage[key] = (usage[key] or 0) + value
        if meta.get("runner") == "cursor":
            if event.get("type") == "result" and isinstance(event.get("result"), str):
                result = event['result']
            elif event.get("type") == "assistant":
                message = event.get("message")
                content = message.get("content", []) if isinstance(message, dict) else []
                if not isinstance(content, list):
                    continue
                messages.extend(item['text'] for item in content if isinstance(item, dict) and item.get("type") == "text" and isinstance(item.get("text"), str))
    if meta.get("runner") == "cursor" and (result or messages):
        (runtime.agent_log_dir(directory, name) / "output.md").write_text((result if result is not None else "\n".join(messages)) + "\n")
    runtime.update_agent_meta(directory, name, {"usage": usage})
    with sess._session_lock(directory):
        record = _read(_path(directory, name))
        if record.get("run_id") == meta['conversation_run_id']:
            record['outcome'] = "done" if successful and not error else "failed"
            record['usage'] = usage
            _save(_path(directory, name), record)
    return error
