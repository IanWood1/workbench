"""Exercise organizer helpers with local Git fixtures and a private tmux server."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from uuid import uuid4


WORKSPACE = Path(__file__).resolve().parents[1]
SCRIPT = WORKSPACE / ".agents/skills/workspace-admin/scripts/task_session.py"


class TaskSessionTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="organizer-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.repo = self.root / "super"
        self.repo.mkdir()
        self.socket = self.root / "tmux.sock"
        self.thread = str(uuid4())
        self.environment = {
            **os.environ,
            "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com",
            "XDG_CONFIG_HOME": str(self.root / "config"),
            "XDG_DATA_HOME": str(self.root / "data"),
            "XDG_STATE_HOME": str(self.root / "state"),
            "XDG_CACHE_HOME": str(self.root / "cache"),
            "NVIM_APPNAME": "organizer-test", "TMUX": "", "TMUX_PANE": "",
        }
        self.command("git", "init", "-q", "-b", "main", self.repo)
        self.command("git", "-C", self.repo, "-c", "commit.gpgsign=false",
                     "commit", "-s", "--allow-empty", "-qm", "Fixture")
        self.worktree = self.root / "super-topic with spaces $(false)"
        self.command("git", "-C", self.repo, "worktree", "add", "--detach", self.worktree)
        self.review = self.worktree / "projects" / "example"
        self.review.mkdir(parents=True)

    def command(self, *args, check=True):
        result = subprocess.run([str(a) for a in args], env=self.environment, text=True,
                                capture_output=True)
        if check and result.returncode:
            self.fail(f"Command failed: {result.args!r}\n{result.stdout}\n{result.stderr}")
        return result

    def helper(self, *args, check=True):
        result = self.command(sys.executable, SCRIPT, "--workspace", self.repo,
                              "--socket", self.socket, *args, check=check)
        return json.loads(result.stdout if result.returncode == 0 else result.stderr)

    def tmux(self, *args):
        return self.command("tmux", "-S", self.socket, *args).stdout.strip()

    def start_tmux(self):
        if not shutil.which("tmux"):
            self.skipTest("tmux is not installed")
        self.tmux("-f", "/dev/null", "new-session", "-d", "-s", "tasks", "-x", "160",
                  "-y", "50", "-c", self.repo, "sleep", "300")
        self.addCleanup(lambda: self.command("tmux", "-S", self.socket, "kill-server", check=False))
        return self.tmux("list-panes", "-t", "tasks", "-F", "#{pane_id}")

    def details(self, thread=None, review=None):
        return ["--thread", thread or self.thread, "--worktree", str(self.worktree),
                "--review-dir", str(review or self.review), "--name", "example", "--issue", "bd-test"]

    def fake_codex(self):
        directory = self.root / "bin"
        directory.mkdir()
        path = directory / "codex"
        log = self.root / "codex-args.json"
        path.write_text(f"#!{sys.executable}\nimport json, sys, time\n"
                        f"with open({str(log)!r}, 'w') as f: json.dump(sys.argv[1:], f)\n"
                        "time.sleep(300)\n")
        path.chmod(0o755)
        self.environment["PATH"] = str(directory) + os.pathsep + os.environ["PATH"]
        return log

    def wait_for(self, predicate):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.02)
        self.fail("Timed out waiting for isolated tmux process")

    def test_inventory_returns_worktrees_without_tmux_server(self):
        result = self.helper("inventory")
        self.assertEqual({r["worktree"] for r in result["worktrees"]},
                         {str(self.repo), str(self.worktree)})
        self.assertEqual(result["panes"], [])
        self.assertIn("tmux_error", result)

    def test_bind_pins_name_and_repeated_binding_preserves_manual_name(self):
        pane = self.start_tmux()
        result = self.helper("bind", "--pane", pane, *self.details())
        self.assertEqual(result["thread"], self.thread)
        self.assertEqual(result["socket"], str(self.socket))
        self.assertEqual(result["issue"], "bd-test")
        self.assertEqual(result["role"], "codex")
        self.assertEqual(result["window"], "example")
        self.assertEqual(self.tmux("show-options", "-w", "-v", "-t", result["window_id"],
                                   "automatic-rename"), "off")
        self.tmux("rename-window", "-t", result["window_id"], "my-name")
        repeated = self.helper("bind", "--pane", pane, *self.details())
        self.assertEqual(repeated["window"], "my-name")

    def test_bind_rejects_other_thread_and_ambiguous_pane_targets(self):
        pane = self.start_tmux()
        self.helper("bind", "--pane", pane, *self.details())
        result = self.helper("bind", "--pane", pane, *self.details(thread=str(uuid4())), check=False)
        self.assertIn("another thread", result["error"])
        result = self.helper("bind", "--pane", "tasks:0", *self.details(), check=False)
        self.assertIn("explicit pane ID", result["error"])

    def test_invalid_paths_and_names_do_not_create_windows(self):
        self.start_tmux()
        for review in (self.root, self.review / "missing"):
            result = self.helper("open", "--session", "tasks", *self.details(review=review), check=False)
            self.assertIn("--review-dir", result["error"])
        result = self.helper("open", "--session", "tasks", *self.details(),
                             "--name", "a-name-that-is-too-long", check=False)
        self.assertIn("1–18", result["error"])
        self.assertEqual(len(self.helper("inventory")["panes"]), 1)

    def test_open_reuses_window_and_passes_resume_arguments_literally(self):
        pane = self.start_tmux()
        log = self.fake_codex()
        first = self.helper("open", "--session", "tasks", *self.details())
        self.wait_for(log.exists)
        self.assertEqual(json.loads(log.read_text()),
                         ["resume", self.thread, "--cd", str(self.worktree)])
        self.assertTrue(first["created"])
        second = self.helper("open", "--session", "tasks", *self.details())
        self.assertFalse(second["created"])
        self.assertEqual(first["pane_id"], second["pane_id"])
        self.assertEqual(self.tmux("display-message", "-p", "-t", "tasks", "#{pane_id}"), pane)
        self.assertEqual(len(self.helper("inventory")["panes"]), 2)

    def test_open_recreates_closed_window_from_explicit_thread(self):
        self.start_tmux()
        self.fake_codex()
        first = self.helper("open", "--session", "tasks", *self.details())
        self.tmux("kill-window", "-t", first["window_id"])
        second = self.helper("open", "--session", "tasks", *self.details())
        self.assertTrue(second["created"])
        self.assertNotEqual(first["window_id"], second["window_id"])

    def test_duplicate_labels_still_target_distinct_threads(self):
        self.start_tmux()
        self.fake_codex()
        first = self.helper("open", "--session", "tasks", *self.details())
        second_thread = str(uuid4())
        second = self.helper("open", "--session", "tasks", *self.details(thread=second_thread))
        self.assertEqual(first["window"], second["window"])
        self.assertNotEqual(first["window_id"], second["window_id"])
        repeated = self.helper("open", "--session", "tasks", *self.details())
        self.assertEqual(repeated["pane_id"], first["pane_id"])

    def test_open_does_not_guess_session_or_change_registered_paths(self):
        self.start_tmux()
        self.fake_codex()
        result = self.helper("open", "--session", "task", *self.details(), check=False)
        self.assertIn("exact session", result["error"])
        self.helper("open", "--session", "tasks", *self.details())
        result = self.helper("open", "--session", "tasks", *self.details(review=self.worktree), check=False)
        self.assertIn("paths differ", result["error"])

    def test_open_rejects_adopted_pane_after_its_command_exits(self):
        self.start_tmux()
        # The Python child stands in for an interactive Codex command. When it
        # exits, the same shell and pane remain, just as with an adopted session.
        child = self.root / "child.py"
        release = self.root / "release"
        child.write_text("import pathlib, time\n"
                         f"while not pathlib.Path({str(release)!r}).exists(): time.sleep(.02)\n")
        script = self.root / "shell.sh"
        script.write_text(f"{sys.executable} {child}\nread -r line\n")
        pane = self.tmux("new-window", "-d", "-t", "tasks:", "-P", "-F", "#{pane_id}",
                         "bash", "--noprofile", "--norc", "-i", str(script))
        self.wait_for(lambda: self.tmux("display-message", "-p", "-t", pane,
                                        "#{pane_current_command}") == Path(sys.executable).name)
        self.helper("bind", "--pane", pane, *self.details())
        release.touch()
        self.wait_for(lambda: self.tmux("display-message", "-p", "-t", pane,
                                        "#{pane_current_command}") == "bash")
        result = self.helper("open", "--session", "tasks", *self.details(), check=False)
        self.assertIn("no longer has its bound Codex process", result["error"])
        self.assertEqual(len(self.helper("inventory")["panes"]), 2)
        self.assertEqual(self.tmux("display-message", "-p", "-t", pane,
                                   "#{pane_current_command}"), "bash")

    def test_open_rejects_respawned_direct_pane(self):
        self.start_tmux()
        self.fake_codex()
        task = self.helper("open", "--session", "tasks", *self.details())
        self.tmux("respawn-pane", "-k", "-t", task["pane_id"], "sleep", "300")
        result = self.helper("open", "--session", "tasks", *self.details(), check=False)
        self.assertIn("no longer has its bound Codex process", result["error"])

    def test_editor_opens_right_and_reuses_without_overwriting_other_panes(self):
        if not shutil.which("nvim"):
            self.skipTest("nvim is not installed")
        pane = self.start_tmux()
        self.helper("bind", "--pane", pane, *self.details())
        occupied = self.tmux("split-window", "-d", "-h", "-t", pane, "-P", "-F", "#{pane_id}",
                             "sleep", "300")
        editor = self.helper("edit", "--pane", pane)
        self.wait_for(lambda: self.tmux("display-message", "-p", "-t", editor["pane_id"],
                                        "#{pane_current_command}") == "nvim")
        self.assertEqual(editor["cwd"], str(self.review))
        left = int(self.tmux("display-message", "-p", "-t", pane, "#{pane_left}"))
        right = int(self.tmux("display-message", "-p", "-t", editor["pane_id"], "#{pane_left}"))
        self.assertGreater(right, left)
        repeated = self.helper("edit", "--pane", pane, "--focus")
        self.assertFalse(repeated["created"])
        self.assertEqual(repeated["pane_id"], editor["pane_id"])
        self.assertEqual(len(self.helper("inventory")["panes"]), 3)
        self.assertEqual(self.tmux("display-message", "-p", "-t", occupied,
                                   "#{pane_current_command}"), "sleep")
        self.assertEqual(self.tmux("display-message", "-p", "-t", "tasks", "#{pane_id}"), editor["pane_id"])

    def test_edit_requires_binding_and_existing_directory(self):
        pane = self.start_tmux()
        self.assertIn("Bind", self.helper("edit", "--pane", pane, check=False)["error"])
        self.helper("bind", "--pane", pane, *self.details())
        self.review.rmdir()
        self.assertIn("missing", self.helper("edit", "--pane", pane, check=False)["error"])

    def test_editor_changed_directory_is_preserved(self):
        if not shutil.which("nvim"):
            self.skipTest("nvim is not installed")
        pane = self.start_tmux()
        self.helper("bind", "--pane", pane, *self.details())
        editor = self.helper("edit", "--pane", pane)
        self.wait_for(lambda: self.tmux("display-message", "-p", "-t", editor["pane_id"],
                                        "#{pane_current_command}") == "nvim")
        # Only the disposable test editor receives keys, never the user's server.
        self.tmux("send-keys", "-t", editor["pane_id"], ":cd " + str(self.root), "Enter")
        self.wait_for(lambda: self.tmux("display-message", "-p", "-t", editor["pane_id"],
                                        "#{pane_current_path}") == str(self.root))
        replacement = self.helper("edit", "--pane", pane)
        self.assertTrue(replacement["created"])
        self.assertNotEqual(replacement["pane_id"], editor["pane_id"])
        self.assertEqual(self.tmux("display-message", "-p", "-t", editor["pane_id"],
                                   "#{pane_current_path}"), str(self.root))


if __name__ == "__main__":
    unittest.main()
