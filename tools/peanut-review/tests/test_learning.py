"""Local learning notes stay separate and cite the pinned source snapshot."""
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor

import pytest

from peanut_review import learning, models, session as sess, store
from peanut_review.cli import main


@pytest.fixture
def snapshot(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args):
        return subprocess.run(["git", "-C", str(repo), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    git("init", "--quiet")
    git("config", "user.name", "Test Author")
    git("config", "user.email", "author@example.invalid")
    source = repo / "source #1.py"
    source.write_text("base one\nbase two\n")
    git("add", ".")
    git("commit", "--quiet", "-s", "-m", "Base")
    base = git("rev-parse", "HEAD")
    source.write_text("head one\nhead two\nhead three\n")
    git("add", ".")
    git("commit", "--quiet", "-s", "-m", "Topic")
    head = git("rev-parse", "HEAD")
    directory = tmp_path / "session"
    directory.mkdir()
    session = models.Session(workspace=str(repo), base_ref=base, current_head=head,
                             github=models.GitHubPR(repo="owner/repo", hostname="github.example"))
    sess.save_session(directory, session)
    comment = models.Comment(author="reviewer", body="A source finding", file=source.name, line=1)
    store.append_comment(directory, comment)
    return directory, session, comment, source


def reference(**changes):
    return {"path": "source #1.py", "line": 2, "label": "Handles the edge case", **changes}


def test_learning_is_separate_and_links_are_commit_pinned(snapshot):
    directory, session, comment, source = snapshot
    comments_file = directory / "comments" / "reviewer.jsonl"
    original = comments_file.read_bytes()
    source.write_text("uncommitted\n")
    result = learning.set_learning(directory, comment.id, "Why this matters", [
        reference(line=2, end_line=3), reference(side="left"),
    ], "explainer")
    assert comments_file.read_bytes() == original
    assert result["source_revision"] == session.current_head
    assert result["author"] == "explainer"
    assert result["timestamp"]
    assert len(result["source_body_hash"]) == 64
    right, left = result["related_code"]
    assert right["revision"] == session.current_head
    assert right["url"] == (f"https://github.example/owner/repo/blob/{session.current_head}"
                            "/source%20%231.py#L2-L3")
    assert left["revision"] == session.base_ref
    assert left["url"].endswith("/source%20%231.py#L2")
    assert not result["outdated"]
    stored = json.loads((directory / "learning" / f"{comment.id}.json").read_text())
    assert "outdated" not in stored
    assert learning.read_learning(directory, comment.id) == result
    assert learning.read_learning(directory) == [result]


def test_local_session_uses_plain_code_reference(snapshot):
    directory, session, comment, _ = snapshot
    session.github = None
    sess.save_session(directory, session)
    result = learning.set_learning(directory, comment.id, "Details", [reference()], "author")
    assert result["related_code"][0]["url"] is None
    assert result["related_code"][0]["revision"] == session.current_head


def test_staleness_tracks_body_and_review_head_but_preserves_links(snapshot):
    directory, session, comment, _ = snapshot
    initial = learning.set_learning(directory, comment.id, "Details", [reference()], "author")
    store.resolve_comment(directory, comment.id, "reviewer")
    assert not learning.read_learning(directory, comment.id)["outdated"]
    store.edit_comment(directory, comment.id, body="Changed finding", edited_by="reviewer")
    assert learning.read_learning(directory, comment.id)["outdated"]
    refreshed = learning.set_learning(directory, comment.id, "Updated details", [reference()], "author")
    assert not refreshed["outdated"]
    session.current_head = session.base_ref
    sess.save_session(directory, session)
    stale = learning.read_learning(directory, comment.id)
    assert stale["outdated"]
    assert stale["related_code"] == initial["related_code"]


@pytest.mark.parametrize("changes", [
    {"path": "../outside"}, {"path": "/source.py"}, {"path": "dir/../source.py"},
    {"path": "source\\file"}, {"path": "source//file"}, {"path": ""},
    {"path": "missing.py"}, {"line": 0}, {"line": True}, {"line": "2"},
    {"line": 4}, {"end_line": 4}, {"end_line": 1}, {"end_line": None},
    {"side": "left", "line": 3}, {"side": "other"}, {"label": " "},
])
def test_invalid_reference_does_not_replace_existing_note(snapshot, changes):
    directory, _, comment, _ = snapshot
    initial = learning.set_learning(directory, comment.id, "Details", [], "author")
    with pytest.raises(ValueError):
        learning.set_learning(directory, comment.id, "Invalid", [reference(**changes)], "author")
    assert learning.read_learning(directory, comment.id) == initial


def test_missing_and_invalid_comment_ids(snapshot):
    directory, _, _, _ = snapshot
    assert learning.read_learning(directory) == []
    assert learning.read_learning(directory, "c_missing") is None
    with pytest.raises(ValueError, match="not found"):
        learning.set_learning(directory, "c_missing", "Details", [], "author")
    for comment_id in ("../escape", "c/a", "", "c.json"):
        with pytest.raises(ValueError, match="ID"):
            learning.read_learning(directory, comment_id)
        with pytest.raises(ValueError, match="ID"):
            learning.set_learning(directory, comment_id, "Details", [], "author")


@pytest.mark.parametrize("field,value", [("body", " "), ("body", None),
                                        ("related_code", {}), ("author", "")])
def test_invalid_note_fields(snapshot, field, value):
    directory, _, comment, _ = snapshot
    kwargs = {"body": "Details", "related_code": [], "author": "author", field: value}
    with pytest.raises(ValueError):
        learning.set_learning(directory, comment.id, **kwargs)


def test_unsafe_github_metadata_is_rejected(snapshot):
    directory, session, comment, _ = snapshot
    session.github.hostname = "github.example/evil"
    sess.save_session(directory, session)
    with pytest.raises(ValueError, match="hostname"):
        learning.set_learning(directory, comment.id, "Details", [reference()], "author")


def test_concurrent_updates_leave_complete_record(snapshot):
    directory, _, comment, _ = snapshot
    def write(index):
        return learning.set_learning(directory, comment.id, f"Details {index}", [], f"author {index}")
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(write, range(16)))
    result = learning.read_learning(directory, comment.id)
    assert result["body"].split()[-1] == result["author"].split()[-1]
    assert not result["outdated"]
    assert not list((directory / "learning").glob("*.tmp"))


@pytest.mark.parametrize("payload", ["{", "[]", "{}", '{"comment_id": "wrong"}'])
def test_corrupt_learning_record_is_skipped(snapshot, caplog, payload):
    directory, _, comment, _ = snapshot
    learning.set_learning(directory, comment.id, "Details", [], "author")
    path = directory / "learning" / f"{comment.id}.json"
    path.write_text(payload)
    assert learning.read_learning(directory) == []
    assert learning.read_learning(directory, comment.id) is None
    assert "Skipping unreadable learning note" in caplog.text


def test_cli_learning_file_json_and_text(snapshot, tmp_path, capsys):
    directory, _, comment, _ = snapshot
    payload = tmp_path / "note.json"
    payload.write_text(json.dumps({"body": "Explain $value and `code`", "related_code": [reference()]}))
    prefix = ["--session", str(directory)]
    assert main([*prefix, "set-learning", comment.id, "--file", str(payload), "--author", "teacher"]) == 0
    capsys.readouterr()
    assert main([*prefix, "learning", comment.id, "--format", "json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["body"] == "Explain $value and `code`"
    assert result["author"] == "teacher"
    assert main([*prefix, "learning"]) == 0
    output = capsys.readouterr().out
    assert comment.id in output and "Handles the edge case" in output
    assert main([*prefix, "learning", "c_missing", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out) is None
    payload.write_text("[]")
    assert main([*prefix, "set-learning", comment.id, "--file", str(payload)]) == 1
    assert "JSON object" in capsys.readouterr().err
    payload.write_text("{")
    assert main([*prefix, "set-learning", comment.id, "--file", str(payload)]) == 1
    assert "Error:" in capsys.readouterr().err
