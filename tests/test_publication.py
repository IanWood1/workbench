"""Exercise the publication policy on real Git objects without a network dependency."""

import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/check-publication.py"
PRIVATE_IP = ".".join(("192", "168", "1", "2"))
SCANNER = Path(subprocess.check_output(
    ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
    cwd=SCRIPT.parent.parent, text=True,
).strip()) / "workbench-hooks/bin/gitleaks"
ZERO = "0" * 40


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


@pytest.fixture(autouse=True)
def repository(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    git("init", "-q", "-b", "main")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.com")
    # The separate lint job uses the real pinned scanner.
    scanner = Path(".git/workbench-hooks/bin/gitleaks")
    scanner.parent.mkdir(parents=True)
    scanner.write_text("#!/bin/sh\nexit 0\n")
    scanner.chmod(0o755)
    return scanner


def check(mode, *, refs="", error=None):
    result = subprocess.run(
        [sys.executable, SCRIPT, mode], input=refs, text=True, capture_output=True
    )
    assert (result.returncode == 0) == (error is None), result.stderr
    if error:
        assert error in result.stderr
    assert PRIVATE_IP not in result.stderr


def commit(message):
    git("commit", "-q", "-s", "--allow-empty", "-m", message)
    return git("rev-parse", "HEAD")


def test_index_uses_staged_bytes_and_ignores_untracked_files():
    path = Path("notes.md")
    path.write_text(PRIVATE_IP)
    git("add", str(path))
    path.write_text("public")
    check("--index", error="private IPv4 address")
    git("add", str(path))
    path.write_text(PRIVATE_IP)
    Path(".env").write_text(PRIVATE_IP)
    check("--index")


@pytest.mark.parametrize("cached", [
    ".cache/peanut-review/.peanut-review.json",
    ".cache/peanut-review/sessions/review.json",
])
def test_only_the_shared_config_outside_cache_is_allowed(cached):
    config = Path("config/peanut-review.json")
    config.parent.mkdir()
    config.write_text("{}")
    Path(".gitignore").write_text(".cache/\n")
    git("add", str(config))
    check("--index")
    path = Path(cached)
    path.parent.mkdir(parents=True)
    path.write_bytes(config.read_bytes())
    git("add", "-f", cached)
    check("--index", error="Local-only path")
    commit("Simulate a force-added cache file")
    check("--history", error="Local-only path")


def test_second_ref_includes_deleted_intermediate_data():
    base = commit("public")
    Path("notes").write_text(PRIVATE_IP)
    git("add", "notes")
    commit("temporary notes")
    git("rm", "-q", "notes")
    tip = commit("remove notes")
    check("--index")
    check("--history", error="private IPv4 address")
    clean = f"HEAD {base} refs/heads/clean {ZERO}\n"
    check("--pre-push", refs=clean + f"(delete) {ZERO} refs/heads/old {tip}\n")
    for previous in (base, ZERO):
        check("--pre-push", refs=clean + f"HEAD {tip} refs/heads/topic {previous}\n",
              error="private IPv4 address")


def test_commit_and_tag_messages_are_checked():
    base = commit("public")
    git("tag", "-a", "release", "-m", PRIVATE_IP)
    tag = git("rev-parse", "release")
    check("--pre-push", refs=f"refs/tags/release {tag} refs/tags/release {ZERO}\n",
          error="private IPv4 address")
    commit("contact developer@" + "company.org")
    check("--history", error="email address")


def test_public_commit_metadata_and_private_branch_name():
    git("config", "user.email", "noreply@github.com")
    base = commit("Review by user@users.noreply.github.com. See user@example.org.")
    check("--history")
    check("--pre-push", refs=f"HEAD {base} refs/heads/{PRIVATE_IP} {ZERO}\n",
          error="remote ref")


def test_missing_or_failed_scanner_blocks_publication(repository):
    commit("public")
    repository.write_text("#!/bin/sh\nexit 2\n")
    check("--history", error="could not complete")
    repository.unlink()
    check("--history", error="install-hooks.sh")


@pytest.mark.parametrize(("content", "reason"), [
    (b"\0", "binary content"),
    (b"x" * (5 * 1024 * 1024 + 1), "5 MiB"),
    (b"https://service." + b"internal/path", "internal hostname"),
    (b"/home/" + b"developer/files", "personal home directory"),
])
def test_local_or_unscannable_data(content, reason):
    Path("notes").write_bytes(content)
    git("add", "notes")
    check("--index", error=reason)


def install_hooks(monkeypatch):
    """Exercise the installer offline, without invoking package managers."""
    Path("scripts").mkdir(exist_ok=True)
    shutil.copy2(SCRIPT, "scripts/check-publication.py")
    tools = Path(".git/workbench-hooks/bin")
    for name in ("python", "pre-commit", "uv"):
        path = tools / name
        path.write_text("#!/bin/sh\nexit 0\n")
        path.chmod(0o755)
    (tools / "gitleaks").write_text("#!/bin/sh\n[ \"$1\" != version ] || echo 8.30.1\nexit 0\n")
    monkeypatch.setenv("PATH", str(tools.resolve()) + ":" + os.environ["PATH"])
    return subprocess.run(["bash", SCRIPT.with_name("install-hooks.sh")], capture_output=True)


def proposed_commit(message="Public change", *args):
    return subprocess.run(
        ["git", "commit", "-q", "-s", "--allow-empty", "-m", message, *args],
        text=True, capture_output=True,
    )


def test_installed_message_hook_is_idempotent_and_allows_public_metadata(monkeypatch):
    assert install_hooks(monkeypatch).returncode == 0
    hook = Path(".git/hooks/commit-msg")
    before = hook.read_bytes()
    assert install_hooks(monkeypatch).returncode == 0
    assert hook.read_bytes() == before
    assert proposed_commit().returncode == 0


@pytest.mark.parametrize("hook", ["pre-push", "commit-msg"])
def test_installer_preserves_existing_hooks(monkeypatch, hook):
    path = Path(".git/hooks") / hook
    path.write_text("#!/bin/sh\n# Existing user hook\nexit 0\n")
    before = path.read_bytes()
    assert install_hooks(monkeypatch).returncode != 0
    assert path.read_bytes() == before


@pytest.mark.parametrize("source", ["message", "signoff", "author", "committer", "author-option"])
def test_installed_hook_rejects_private_metadata(monkeypatch, source):
    assert install_hooks(monkeypatch).returncode == 0
    message = "Public change"
    args = []
    private_email = "person@" + "company.org"
    if source == "message":
        message = PRIVATE_IP
    elif source == "signoff":
        message += "\n\nSigned-off-by: Person <" + private_email + ">"
    elif source == "author-option":
        args = ["--author", "Person <" + private_email + ">"]
    else:
        monkeypatch.setenv("GIT_" + source.upper() + "_EMAIL", private_email)
    result = proposed_commit(message, *args)
    assert result.returncode != 0
    assert "Publication check failed" in result.stderr
    assert PRIVATE_IP not in result.stderr
    assert private_email not in result.stderr


def test_message_hook_fails_closed_and_redacts_scanner_errors(monkeypatch, repository):
    assert install_hooks(monkeypatch).returncode == 0
    repository.write_text("#!/bin/sh\necho 'scanner-sensitive-value' >&2\necho invalid-json\nexit 2\n")
    result = proposed_commit()
    assert result.returncode != 0
    assert "could not complete" in result.stderr
    assert "scanner-sensitive-value" not in result.stderr
    assert "invalid-json" not in result.stderr
    repository.unlink()
    assert proposed_commit().returncode != 0
    result = subprocess.run(
        [sys.executable, SCRIPT, "--commit-msg", "missing-message"], capture_output=True
    )
    assert result.returncode != 0
    assert b"Could not read proposed commit" in result.stderr


def test_installed_hook_rejects_real_gitleaks_token(monkeypatch, repository):
    scanner = os.environ.get("WORKBENCH_TEST_GITLEAKS")
    if not scanner and SCANNER.is_file():
        scanner = str(SCANNER)
    if not scanner:
        pytest.skip("Set WORKBENCH_TEST_GITLEAKS to the installed pinned scanner (required in CI)")
    assert Path(scanner).is_file()
    assert install_hooks(monkeypatch).returncode == 0
    repository.unlink()
    repository.symlink_to(Path(scanner).resolve())
    # Invented token; assembled to keep the fixture itself free of secret literals.
    token = "ghp_" + "aB3dE5fG7hJ9kL2mN4pQ6rS8tU0vW1xY3zA5"
    result = proposed_commit("Token: " + token)
    assert result.returncode != 0
    assert "Gitleaks reported a finding" in result.stderr
    assert token not in result.stdout + result.stderr


def test_installer_refuses_symlink_and_custom_hooks_path(monkeypatch):
    hook = Path(".git/hooks/commit-msg")
    target = Path("existing-hook")
    target.write_text("#!/bin/sh\nexit 0\n")
    hook.symlink_to(target.resolve())
    assert install_hooks(monkeypatch).returncode != 0
    assert hook.is_symlink()
    hook.unlink()
    git("config", "core.hooksPath", "custom-hooks")
    assert install_hooks(monkeypatch).returncode != 0
    assert not hook.exists()


@pytest.mark.parametrize("content", [b"\0", b"x" * (5 * 1024 * 1024 + 1)])
def test_message_scan_rejects_unscannable_input(content):
    message = Path("message")
    message.write_bytes(content)
    result = subprocess.run(
        [sys.executable, SCRIPT, "--commit-msg", message], capture_output=True
    )
    assert result.returncode != 0
    assert b"scan limits or contains binary content" in result.stderr


def test_scanner_diagnostics_retain_rule_and_line_without_values(monkeypatch, repository):
    assert install_hooks(monkeypatch).returncode == 0
    repository.write_text(
        "#!/bin/sh\n"
        "echo scanner-sensitive-value >&2\n"
        "echo '[{\"File\":\"/sensitive-path/commit-metadata\","
        "\"RuleID\":\"github-pat\",\"StartLine\":3,"
        "\"Secret\":\"scanner-sensitive-value\"}]'\nexit 1\n"
    )
    result = proposed_commit()
    assert result.returncode != 0
    assert "proposed commit metadata:3: github-pat" in result.stderr
    assert "sensitive-path" not in result.stderr
    assert "scanner-sensitive-value" not in result.stderr
