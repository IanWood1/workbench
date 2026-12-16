"""Local explanations and supporting code, separate from review comments."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path, PurePosixPath
from urllib.parse import quote

from . import session as sess, store
from .models import _now_iso

log = logging.getLogger(__name__)


def _record_path(session_dir: str | Path, comment_id: str) -> Path:
    if not isinstance(comment_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", comment_id):
        raise ValueError("invalid comment ID")
    return Path(session_dir) / "learning" / f"{comment_id}.json"


def _body_hash(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _code_reference(session, reference: dict) -> dict:
    if not isinstance(reference, dict):
        raise ValueError("each related code reference must be an object")
    path = reference.get("path")
    if (not isinstance(path, str) or not path or "\\" in path or "\x00" in path
            or PurePosixPath(path).is_absolute()
            or any(part in {"", ".", ".."} for part in path.split("/"))):
        raise ValueError("related code path must be a repository-relative path without traversal")
    side = reference.get("side", "right")
    if not isinstance(side, str) or side not in {"left", "right"}:
        raise ValueError("related code side must be left or right")
    line = reference.get("line")
    end_line = reference.get("end_line", line)
    if (type(line) is not int or line < 1 or type(end_line) is not int
            or end_line < line):
        raise ValueError("related code lines must be positive integers with end_line >= line")
    label = reference.get("label")
    if not isinstance(label, str) or not label.strip():
        raise ValueError("related code label must explain why the code is relevant")
    repository = sess.review_repo_path(session)
    ref = session.current_head if side == "right" else session.base_ref
    try:
        revision = sess.resolve_git_ref(repository, ref)
        lines = sess._read_file_at_ref(repository, revision, path).splitlines()
    except RuntimeError as error:
        raise ValueError(f"related code is unavailable in the pinned snapshot: {path}") from error
    if end_line > len(lines):
        raise ValueError(f"{path} has {len(lines)} lines but line {end_line} is out of range")

    url = None
    if session.github is not None:
        github = session.github
        if not re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]+)?", github.hostname):
            raise ValueError("invalid GitHub hostname")
        parts = github.repo.split("/")
        if len(parts) != 2 or any(part in {"", ".", ".."} for part in parts):
            raise ValueError("invalid GitHub repository")
        repo = "/".join(quote(part, safe="") for part in parts)
        url = f"https://{github.hostname}/{repo}/blob/{quote(revision, safe='')}/{quote(path, safe='/')}#L{line}"
        if end_line != line:
            url += f"-L{end_line}"
    result = {"path": path, "line": line, "side": side, "label": label,
              "revision": revision, "url": url}
    if "end_line" in reference:
        result["end_line"] = end_line
    return result


def set_learning(session_dir: str | Path, comment_id: str, body: str,
                 related_code: list, author: str) -> dict:
    """Replace a comment's local learning note using the pinned source snapshot."""
    path = _record_path(session_dir, comment_id)
    if not isinstance(body, str) or not body.strip():
        raise ValueError("learning body must be nonempty text")
    if not isinstance(related_code, list):
        raise ValueError("related_code must be a list")
    if not isinstance(author, str) or not author.strip():
        raise ValueError("learning author must be nonempty text")
    with sess._session_lock(session_dir):
        session = sess.load_session(session_dir)
        comments = store.read_all_comments(session_dir)
        comment = next((c for c in comments if c.id == comment_id), None)
        if comment is None:
            raise ValueError(f"comment {comment_id} not found")
        record = {"comment_id": comment_id, "body": body,
                  "related_code": [_code_reference(session, r) for r in related_code],
                  "author": author, "timestamp": _now_iso(),
                  "source_body_hash": _body_hash(comment.body),
                  "source_revision": session.current_head}
        with store._store_lock(path, exclusive=True):
            temporary = path.with_suffix(".json.tmp")
            try:
                temporary.write_text(json.dumps(record, indent=2) + "\n")
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
    return {**record, "outdated": False}


def read_learning(session_dir: str | Path, comment_id: str | None = None) -> dict | list | None:
    """Read local notes and compute staleness from comment text and review head.

    A missing note returns None when selecting one ID, or an empty list when
    selecting all. Stored code revisions and links remain pinned after sync.
    """
    path = _record_path(session_dir, comment_id) if comment_id is not None else None
    with sess._session_lock(session_dir):
        session = sess.load_session(session_dir)
        comments = {c.id: c for c in store.read_all_comments(session_dir)}
        records = []
        paths = [path] if path else sorted((Path(session_dir) / "learning").glob("*.json"))
        for record_path in paths:
            if not record_path.exists():
                continue
            try:
                with store._store_lock(record_path, exclusive=False):
                    record = json.loads(record_path.read_text())
                if (not isinstance(record, dict)
                        or record.get("comment_id") != record_path.stem
                        or not all(isinstance(record.get(key), str) for key in (
                            "body", "author", "timestamp", "source_body_hash", "source_revision"))
                        or not isinstance(record.get("related_code"), list)
                        or not all(isinstance(r, dict) and all(k in r for k in (
                            "path", "line", "side", "label", "revision", "url"))
                                   for r in record["related_code"])):
                    raise ValueError("invalid learning record")
            except (OSError, ValueError) as error:
                log.warning("Skipping unreadable learning note %s: %s", record_path.name, error)
                continue
            comment = comments.get(record["comment_id"])
            record["outdated"] = (comment is None
                                  or record["source_body_hash"] != _body_hash(comment.body)
                                  or record["source_revision"] != session.current_head)
            records.append(record)
    return (records[0] if records else None) if comment_id is not None else records
