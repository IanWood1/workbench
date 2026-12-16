"""Check workspace defaults without running model agents or contacting GitHub."""

import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from peanut_review.validation import validate_project_config


WORKSPACE = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("internal", [False, True])
def test_workspace_environment_keeps_sessions_at_main_root(tmp_path, internal):
    result = subprocess.run(
        [
            "/bin/bash", "-c",
            'source "$1/.envrc"; printf "%s\\n" "$SUPER_WORKSPACE" '
            '"$PEANUT_REVIEW_ROOT" "$PEANUT_PUBLIC_REVIEW_ROOT" '
            '"$PEANUT_INTERNAL_REVIEW_ROOT" "$PR_ROOT"',
            "bash", str(WORKSPACE),
        ],
        cwd=WORKSPACE / "projects-emu" if internal else tmp_path,
        check=True, text=True, capture_output=True,
    )
    workspace, selected, public, private, dashboard = result.stdout.splitlines()
    main = subprocess.check_output(
        ["git", "-C", str(WORKSPACE), "worktree", "list", "--porcelain"], text=True,
    ).splitlines()[0].removeprefix("worktree ")
    assert workspace == str(WORKSPACE)
    assert Path(public) == Path(main) / ".cache/peanut-review/public-sessions"
    assert Path(private) == Path(main) / ".cache/peanut-review/sessions"
    assert selected == (private if internal else public)
    assert dashboard == private


@pytest.mark.parametrize("root_name", ["public-sessions", "sessions"])
def test_shared_config_uses_selected_lineup(monkeypatch, tmp_path, root_name):
    monkeypatch.setenv("PEANUT_REVIEW_ROOT", str(tmp_path / root_name))
    monkeypatch.setenv("PWD", str(tmp_path))
    path = WORKSPACE / "config/peanut-review.json"
    config = validate_project_config(
        json.loads(path.read_text()), config_path=path,
        default_personas_dir=WORKSPACE / "tools/peanut-review/peanut_review/personas",
    )
    assert config["reviewRoot"] == str(tmp_path / root_name)
    assert config["workspaceRoot"] == str(tmp_path)
    assert config["reviewAgentTimeoutSeconds"] == 2700
    agents = config["agents"]
    assert [agent["name"] for agent in agents] == [
        "Felix", "Lisa", "Petra", "Simone", "Soren", "Vera", "Conrad", "Percy", "Curator",
    ]
    assert sum(agent["runner"] == "cursor" for agent in agents) == 4
    assert sum(agent["runner"] == "codex" for agent in agents) == 5
    assert agents[-1]["role"] == "curator"


def test_cursor_permissions_use_project_wrappers():
    template = WORKSPACE / "tools/peanut-review/peanut_review/templates/cli.sample.json"
    sample = WORKSPACE / "skills/peanut-review/cli.sample.json"
    assert sample.resolve() == template
    permissions = json.loads(template.read_text())["permissions"]
    assert "Shell(peanut-review **)" in permissions["allow"]
    assert "Shell(rocjitsu-build.sh **)" in permissions["allow"]
    assert "Shell(rocjitsu-corpus-test.sh **)" in permissions["allow"]
    assert not any(
        command in rule
        for rule in permissions["allow"]
        for command in ("Shell(cmake ", "Shell(ninja ", "Shell(make ", "&& make ")
    )
    assert "Write(**)" in permissions["deny"]


def test_setup_check_finds_runners_without_executing_them(tmp_path):
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    for command in ("cursor-agent", "codex", "gh", "jq"):
        path = fake_bin / command
        path.write_text("#!/bin/sh\nexit 99\n")
        path.chmod(0o755)
    environment = {**os.environ, "PATH": f"{fake_bin}:{os.environ['PATH']}"}
    result = subprocess.run(
        ["/bin/bash", str(WORKSPACE / "scripts/peanut-review-setup.sh"), "--check"],
        cwd=tmp_path, env=environment, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "9 agents" in result.stdout
    assert "Review prerequisites found" in result.stdout


def test_workspace_files_survive_global_excludes(tmp_path):
    repository = tmp_path / "workspace"
    repository.mkdir()
    subprocess.run(["git", "init", "-q", str(repository)], check=True)
    excludes = tmp_path / "global-ignore"
    excludes.write_text(".claude/\nCLAUDE.md\nAGENTS.md\n")
    subprocess.run(
        ["git", "-C", str(repository), "config", "core.excludesFile", str(excludes)],
        check=True,
    )
    shutil.copyfile(WORKSPACE / ".gitignore", repository / ".gitignore")
    paths = [
        "config/peanut-review.json",
        ".cache/peanut-review/.peanut-review.json",
        ".cache/peanut-review/sessions/example/session.json",
        ".claude/settings.local.json", "CLAUDE.md", "AGENTS.md",
    ]
    for name in paths:
        path = repository / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}\n")
    for name in (".claude/skills", ".agents/skills"):
        path = repository / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to("../skills")
    output = subprocess.check_output(
        ["git", "-C", str(repository), "ls-files", "--others", "--exclude-standard"],
        text=True,
    ).splitlines()
    assert "config/peanut-review.json" in output
    assert ".claude/skills" in output
    assert ".agents/skills" in output
    assert "CLAUDE.md" in output
    assert "AGENTS.md" in output
    assert ".claude/settings.local.json" not in output
    assert ".cache/peanut-review/.peanut-review.json" not in output
    assert ".cache/peanut-review/sessions/example/session.json" not in output


def test_performance_flag_keeps_default_lineup_without_duplicates(monkeypatch, tmp_path):
    monkeypatch.setenv("PEANUT_REVIEW_ROOT", str(tmp_path / "sessions"))
    monkeypatch.setenv("PWD", str(tmp_path))
    config_path = WORKSPACE / "config/peanut-review.json"
    original = config_path.read_bytes()
    for arguments in ([], ["--performance"]):
        output = subprocess.check_output(
            [os.sys.executable, str(WORKSPACE / "scripts/peanut-review-config.py"), *arguments],
            text=True,
        )
        raw_config = json.loads(output)
        config = validate_project_config(
            raw_config, config_path=tmp_path / "review.json",
            default_personas_dir=WORKSPACE / "tools/peanut-review/peanut_review/personas",
        )
        baseline = json.loads(original)
        percy = [agent for agent in config["agents"] if agent["name"] == "Percy"]
        assert len(percy) == 1
        assert raw_config["agents"] == baseline["agents"]
        if percy:
            assert percy[0]["persona"] == "percy.md"
            for key in ("runner", "model", "reasoningEffort"):
                assert percy[0][key] == baseline["agents"][-1][key]
    assert config_path.read_bytes() == original


def test_browser_port_defaults_and_overrides():
    from peanut_review.cli import build_parser

    parser = build_parser()
    assert parser.parse_args(["serve"]).port == 1370
    assert parser.parse_args(["serve", "--port", "0"]).port == 0
    assert parser.parse_args(["serve", "--port", "9000"]).port == 9000
    launcher = (WORKSPACE / "tools/peanut-review/bin/peanut_review_serve.sh").read_text()
    assert 'PORT="${PR_PORT:-1370}"' in launcher


@pytest.mark.parametrize("selection", ["workspace", "explicit", "standalone"])
def test_web_launcher_selects_shared_roots_and_respects_explicit_root(tmp_path, selection):
    # Capture the Python launch arguments without starting a server or agents.
    fake_python = tmp_path / "python"
    fake_python.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
    fake_python.chmod(0o755)
    internal = tmp_path / "internal"
    public = tmp_path / "public"
    custom = tmp_path / "custom"
    environment = {
        **os.environ, "PR_PYTHON": str(fake_python), "PR_ROOT": str(internal),
        "PEANUT_INTERNAL_REVIEW_ROOT": str(internal),
        "PEANUT_PUBLIC_REVIEW_ROOT": str(public),
    }
    environment.pop("PR_HOST", None)
    arguments = []
    if selection == "explicit":
        environment["PR_HOST"] = "0.0.0.0"
        arguments = ["--root", str(custom)]
    elif selection == "standalone":
        environment.pop("PEANUT_INTERNAL_REVIEW_ROOT")
        environment.pop("PEANUT_PUBLIC_REVIEW_ROOT")
    output = subprocess.check_output(
        ["bash", str(WORKSPACE / "tools/peanut-review/bin/peanut_review_serve.sh"), *arguments],
        env=environment, text=True,
    ).splitlines()
    expected_host = "0.0.0.0" if selection == "explicit" else "127.0.0.1"
    assert output[output.index("--host") + 1] == expected_host
    roots = [output[i + 1] for i, value in enumerate(output) if value == "--root"]
    expected = [str(custom)] if selection == "explicit" else (
        [str(internal), str(public)] if selection == "workspace" else [str(internal)]
    )
    assert roots == expected
