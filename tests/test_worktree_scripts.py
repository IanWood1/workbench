"""Exercise central project worktrees with isolated local Git repositories."""

import json
import os
import shlex
import sys
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


WORKSPACE = Path(__file__).resolve().parents[1]


class WorktreeScriptsTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.environment = {
            **os.environ,
            "WORKSPACE_CPU_STATE_DIR": str(self.root / "cpu-state"),
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Workspace Test",
            "GIT_AUTHOR_EMAIL": "workspace-test@example.com",
            "GIT_COMMITTER_NAME": "Workspace Test",
            "GIT_COMMITTER_EMAIL": "workspace-test@example.com",
            "GIT_ALLOW_PROTOCOL": "file",
            "GIT_TERMINAL_PROMPT": "0",
        }
        self.workspace = self.repository(self.root / "meta workspace")
        for name in ("project-worktree.sh", "sync-projects.sh", "update-projects.sh", "workspace-cpu"):
            target = self.workspace / "scripts" / name
            target.parent.mkdir(exist_ok=True)
            shutil.copy(WORKSPACE / "scripts" / name, target)
        for name in ("worktree-lib.sh", "project-env.sh", "command-output.sh"):
            target = self.workspace / "scripts/utils" / name
            target.parent.mkdir(exist_ok=True)
            shutil.copy(WORKSPACE / "scripts/utils" / name, target)
        shutil.copy(WORKSPACE / ".envrc", self.workspace / ".envrc")
        (self.workspace / "scripts/utils").mkdir(parents=True, exist_ok=True)
        shutil.copy(WORKSPACE / "scripts/utils/tooling-env.sh", self.workspace / "scripts/utils/tooling-env.sh")
        (self.workspace / "skills").mkdir()
        permission = self.workspace / "tools/peanut-review/peanut_review/templates/cli.sample.json"
        permission.parent.mkdir(parents=True)
        permission.write_text('{"permissions": {}}\n')

    def run_command(self, *arguments, cwd=None, environment=None, check=True):
        return subprocess.run(
            [str(argument) for argument in arguments], cwd=cwd,
            env={**self.environment, **(environment or {})}, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=check,
        )

    def git(self, repository, *arguments):
        return self.run_command("git", "-C", repository, *arguments).stdout.strip()

    def commit(self, repository, message="Fixture"):
        self.git(repository, "add", ".")
        self.git(repository, "-c", "commit.gpgsign=false", "commit", "-s", "-qm", message)

    def repository(self, path):
        path.mkdir(parents=True)
        self.git(path, "init", "-q", "-b", "main")
        (path / "README").write_text("fixture\n")
        self.commit(path)
        return path

    def canonical(self, selector="normal"):
        relative = selector if selector.startswith("projects-emu/") else f"projects/{selector}"
        path = self.workspace / relative
        remote = self.repository(self.root / "remotes" / relative)
        self.git(remote, "config", "receive.denyCurrentBranch", "updateInstead")
        path.parent.mkdir(parents=True, exist_ok=True)
        self.run_command("git", "clone", "-q", "--origin", "upstream", remote, path)
        return path, remote

    def task_path(self, selector="normal", task="topic"):
        if selector.startswith("projects-emu/"):
            return self.workspace / "projects-emu/worktrees" / selector.removeprefix("projects-emu/") / task
        return self.workspace / "projects/worktrees" / selector / task

    def cli(self, *arguments, check=True):
        return self.run_command("bash", self.workspace / "scripts/project-worktree.sh", *arguments, check=check)

    def update_cli(self, *selectors, check=True, environment=None):
        return self.run_command(
            "bash", self.workspace / "scripts/update-projects.sh", *selectors, check=check, environment=environment,
        )

    def advance_remote(self, remote):
        (remote / "README").write_text("remote advancement\n")
        self.commit(remote)
        return self.git(remote, "rev-parse", "HEAD")

    def test_update_all_canonical_checkouts_preserves_tasks(self):
        for selector in ("normal", "projects-emu/example-org/normal"):
            canonical, remote = self.canonical(selector)
            self.cli("create", selector, "topic")
            task = self.task_path(selector)
            before = self.git(task, "rev-parse", "HEAD")
            (task / "README").write_text("unfinished task\n")
            expected = self.advance_remote(remote)
            self.update_cli()
            self.assertEqual(self.git(canonical, "rev-parse", "HEAD"), expected)
            self.assertEqual(self.git(task, "rev-parse", "HEAD"), before)
            self.assertEqual(self.git(task, "branch", "--show-current"), "topic")
            self.assertEqual((task / "README").read_text(), "unfinished task\n")

    def test_update_prefers_upstream_and_supports_origin_only(self):
        canonical, remote = self.canonical()
        self.git(canonical, "remote", "add", "origin", str(remote))
        self.git(canonical, "fetch", "origin")
        old_origin = self.git(canonical, "rev-parse", "origin/main")
        expected = self.advance_remote(remote)
        self.update_cli("normal")
        self.assertEqual(self.git(canonical, "rev-parse", "HEAD"), expected)
        self.assertEqual(self.git(canonical, "rev-parse", "origin/main"), old_origin)
        other, other_remote = self.canonical("origin-only")
        self.git(other, "remote", "rename", "upstream", "origin")
        expected = self.advance_remote(other_remote)
        self.update_cli("origin-only")
        self.assertEqual(self.git(other, "rev-parse", "HEAD"), expected)

    def test_update_refuses_unsafe_checkout_states(self):
        cases = ("dirty", "staged", "untracked", "topic", "detached", "ahead", "diverged", "operation")
        for case in cases:
            with self.subTest(case=case):
                canonical, remote = self.canonical(case)
                if case in ("dirty", "staged"):
                    (canonical / "README").write_text("local changes\n")
                    if case == "staged":
                        self.git(canonical, "add", "README")
                elif case == "untracked":
                    (canonical / "local-file").write_text("preserve\n")
                elif case == "topic":
                    self.git(canonical, "switch", "-c", "topic")
                elif case == "detached":
                    self.git(canonical, "checkout", "--detach")
                elif case in ("ahead", "diverged"):
                    (canonical / "local-file").write_text("local commit\n")
                    self.commit(canonical)
                elif case == "operation":
                    (canonical / ".git/rebase-merge").mkdir()
                if case != "ahead":
                    self.advance_remote(remote)
                before = self.git(canonical, "rev-parse", "HEAD")
                status = self.git(canonical, "status", "--porcelain")
                self.git(canonical, "config", "merge.autoStash", "true")
                result = self.update_cli(case, check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("SKIPPED:", result.stdout)
                self.assertEqual(self.git(canonical, "rev-parse", "HEAD"), before)
                self.assertEqual(self.git(canonical, "status", "--porcelain"), status)
                self.assertEqual(self.git(canonical, "stash", "list"), "")

    def test_update_preserves_ignored_file_collision(self):
        canonical, remote = self.canonical()
        (canonical / ".git/info/exclude").write_text("collision\n")
        (canonical / "collision").write_text("ignored local content\n")
        (remote / "collision").write_text("upstream tracked content\n")
        self.commit(remote)
        before = self.git(canonical, "rev-parse", "HEAD")
        result = self.update_cli(check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.git(canonical, "rev-parse", "HEAD"), before)
        self.assertEqual((canonical / "collision").read_text(), "ignored local content\n")

    def test_update_failure_does_not_use_stale_ref_or_stop_other_repos(self):
        broken, broken_remote = self.canonical("broken")
        before = self.git(broken, "rev-parse", "HEAD")
        self.advance_remote(broken_remote)
        self.git(broken, "fetch", "upstream")
        self.git(broken, "remote", "set-url", "upstream", str(self.root / "missing"))
        good, remote = self.canonical("good")
        expected = self.advance_remote(remote)
        result = self.update_cli(check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.git(broken, "rev-parse", "HEAD"), before)
        self.assertEqual(self.git(good, "rev-parse", "HEAD"), expected)

    def test_update_fetch_failure_does_not_apply_cached_commit(self):
        canonical, remote = self.canonical()
        before = self.git(canonical, "rev-parse", "HEAD")
        self.advance_remote(remote)
        self.git(canonical, "fetch", "upstream")
        shim = self.root / "git-shim"
        shim.mkdir()
        wrapper = shim / "git"
        wrapper.write_text(
            '#!/bin/sh\nif [ "$3" = fetch ]; then exit 1; fi\n'
            f'exec {shlex.quote(shutil.which("git"))} "$@"\n'
        )
        wrapper.chmod(0o755)
        result = self.update_cli(
            check=False, environment={"PATH": f"{shim}:{os.environ['PATH']}"},
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.git(canonical, "rev-parse", "HEAD"), before)

    def test_update_discovers_changed_default_without_switching_branches(self):
        canonical, remote = self.canonical()
        before = self.git(canonical, "rev-parse", "HEAD")
        self.git(remote, "branch", "-m", "develop")
        expected = self.advance_remote(remote)
        result = self.update_cli(check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.git(canonical, "branch", "--show-current"), "main")
        self.assertEqual(self.git(canonical, "rev-parse", "HEAD"), before)
        self.assertEqual(self.git(canonical, "rev-parse", "upstream/develop"), expected)
        self.git(canonical, "switch", "-c", "develop", "--no-track", "HEAD")
        self.git(canonical, "symbolic-ref", "--delete", "refs/remotes/upstream/HEAD")
        self.update_cli()
        self.assertEqual(self.git(canonical, "rev-parse", "HEAD"), expected)

    def test_update_selector_validation_happens_before_updates(self):
        canonical, remote = self.canonical()
        before = self.git(canonical, "rev-parse", "HEAD")
        self.advance_remote(remote)
        result = self.update_cli("normal", "../outside", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.git(canonical, "rev-parse", "HEAD"), before)

    def test_create_public_and_emu_with_same_basename(self):
        for selector in ("normal", "projects-emu/example-org/normal"):
            canonical, _ = self.canonical(selector)
            self.cli("create", selector, "topic")
            target = self.task_path(selector)
            self.assertEqual(self.git(target, "branch", "--show-current"), "topic")
            self.assertEqual(self.git(target, "rev-parse", "HEAD"), self.git(canonical, "rev-parse", "HEAD"))
            self.assertTrue((target / ".agents/skills").is_symlink())
        listing = self.cli("list").stdout
        self.assertIn("projects/worktrees/normal/topic", listing)
        self.assertIn("projects-emu/worktrees/example-org/normal/topic", listing)

    def test_default_base_prefers_upstream_to_canonical_topic_and_stale_origin(self):
        canonical, remote = self.canonical()
        baseline = self.git(canonical, "rev-parse", "HEAD")
        self.git(canonical, "remote", "add", "origin", str(remote))
        self.git(canonical, "fetch", "origin")
        self.git(canonical, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        (remote / "README").write_text("upstream advancement\n")
        self.commit(remote)
        self.git(canonical, "fetch", "upstream")
        self.git(canonical, "switch", "-c", "unrelated-topic")
        (canonical / "README").write_text("canonical topic\n")
        self.commit(canonical)
        self.cli("create", "normal", "topic")
        self.assertNotEqual(baseline, self.git(remote, "rev-parse", "HEAD"))
        self.assertEqual(self.git(self.task_path(), "rev-parse", "HEAD"), self.git(remote, "rev-parse", "HEAD"))
        self.assertEqual(self.git(canonical, "branch", "--show-current"), "unrelated-topic")

    def test_default_base_can_discover_missing_remote_head_without_moving_checkout(self):
        canonical, remote = self.canonical()
        self.git(canonical, "symbolic-ref", "--delete", "refs/remotes/upstream/HEAD")
        self.cli("create", "normal", "topic")
        self.assertEqual(self.git(self.task_path(), "rev-parse", "HEAD"), self.git(remote, "rev-parse", "HEAD"))

    def test_companions_created_and_primary_branch_override_is_local(self):
        for selector in ("iree", "fusilli", "rocm-libraries"):
            self.canonical(selector)
        self.cli("create", "rocm-libraries", "topic", "--branch", "users/example/change", "--base", "upstream/main")
        for selector, branch in (("iree", "topic"), ("fusilli", "topic"), ("rocm-libraries", "users/example/change")):
            self.assertEqual(self.git(self.task_path(selector), "branch", "--show-current"), branch)

    def test_primary_base_override_does_not_override_companion_default_branch(self):
        iree, remote = self.canonical("iree")
        self.git(remote, "branch", "-m", "develop")
        (remote / "README").write_text("companion default advancement\n")
        self.commit(remote)
        self.git(iree, "fetch", "upstream", "--prune")
        self.git(iree, "remote", "set-head", "upstream", "--auto")
        fusilli, _ = self.canonical("fusilli")
        self.git(fusilli, "switch", "-c", "primary-only-base")
        (fusilli / "README").write_text("primary-only revision\n")
        self.commit(fusilli)
        expected = self.git(fusilli, "rev-parse", "HEAD")
        self.cli("create", "fusilli", "topic", "--base", "primary-only-base")
        self.assertEqual(self.git(self.task_path("fusilli"), "rev-parse", "HEAD"), expected)
        self.assertEqual(self.git(self.task_path("iree"), "rev-parse", "HEAD"), self.git(remote, "rev-parse", "HEAD"))

    def test_rocjitsu_source_and_corpus_worktrees_are_independent(self):
        self.canonical("rocm-systems")
        self.cli("create", "rocm-systems", "topic")
        self.assertTrue(self.task_path("rocm-systems").exists())
        self.assertFalse(self.task_path("rocjitsu-test-corpus").exists())
        self.canonical("rocjitsu-test-corpus")
        self.cli("create", "rocjitsu-test-corpus", "corpus-only")
        self.assertTrue(self.task_path("rocjitsu-test-corpus", "corpus-only").exists())
        self.assertFalse(self.task_path("rocm-systems", "corpus-only").exists())

    def test_companion_preflight_has_no_partial_creation(self):
        fusilli, _ = self.canonical("fusilli")
        result = self.cli("create", "fusilli", "topic", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.task_path("fusilli").exists())
        self.assertEqual(self.git(fusilli, "branch", "--list", "topic"), "")
        self.canonical("iree")
        occupied = self.task_path("iree")
        occupied.mkdir(parents=True)
        (occupied / "preserve").write_text("local material\n")
        result = self.cli("create", "fusilli", "topic", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.task_path("fusilli").exists())
        self.assertEqual((occupied / "preserve").read_text(), "local material\n")

    def test_checked_out_branch_and_traversal_are_refused(self):
        canonical, _ = self.canonical()
        for arguments in (("normal", "topic", "--branch", "main"), ("normal", "../escape"), ("projects-emu/../normal", "topic"), ("/tmp/escape", "topic")):
            result = self.cli("create", *arguments, check=False)
            self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.task_path().exists())
        self.assertEqual(self.git(canonical, "branch", "--show-current"), "main")

    def test_branch_reuse_and_existing_task_preserve_dirty_work(self):
        canonical, _ = self.canonical()
        self.git(canonical, "branch", "existing")
        self.cli("create", "normal", "topic", "--branch", "existing")
        target = self.task_path()
        (target / "README").write_text("unfinished work\n")
        self.cli("create", "normal", "topic")
        self.assertEqual(self.git(target, "branch", "--show-current"), "existing")
        self.assertEqual((target / "README").read_text(), "unfinished work\n")
        result = self.cli("create", "normal", "topic", "--branch", "another", check=False)
        self.assertNotEqual(result.returncode, 0)

    def test_public_instructions_link_template_and_private_link_stays_private(self):
        for selector in ("normal", "projects-emu/example-org/normal"):
            canonical, _ = self.canonical(selector)
            (canonical / "AGENTS.md").write_text("canonical local instructions\n")
        template = self.workspace / "docs/projects/normal/AGENTS.md"
        template.parent.mkdir(parents=True)
        template.write_text("public template\n")
        self.cli("create", "normal", "topic")
        self.cli("create", "projects-emu/example-org/normal", "topic")
        public = self.task_path() / "AGENTS.md"
        private = self.task_path("projects-emu/example-org/normal") / "AGENTS.md"
        self.assertEqual(public.resolve(), template)
        self.assertEqual(private.read_text(), "canonical local instructions\n")
        self.assertTrue(private.resolve().is_relative_to(self.workspace / "projects-emu"))
        template.write_text("updated public instructions\n")
        self.assertEqual(public.read_text(), "updated public instructions\n")
        self.assertEqual(self.git(self.task_path(), "status", "--porcelain"), "")

    def test_native_and_untracked_instructions_and_scaffolds_are_preserved(self):
        canonical, _ = self.canonical()
        (canonical / "AGENTS.md").write_text("native instructions\n")
        self.commit(canonical)
        self.git(canonical, "push", "upstream", "main")
        template = self.workspace / "docs/projects/normal/AGENTS.md"
        template.parent.mkdir(parents=True)
        template.write_text("workspace instructions\n")
        self.cli("create", "normal", "topic")
        target = self.task_path()
        self.assertEqual((target / "AGENTS.md").read_text(), "native instructions\n")
        self.git(target, "rm", "AGENTS.md")
        self.commit(target, "remove native fixture")
        (target / "AGENTS.md").write_text("user local instructions\n")
        (target / ".cursor/cli.json").unlink()
        (target / ".cursor/cli.json").write_text("user cursor config\n")
        self.cli("sync")
        self.assertEqual((target / "AGENTS.md").read_text(), "user local instructions\n")
        self.assertEqual((target / ".cursor/cli.json").read_text(), "user cursor config\n")

    def test_sync_dry_run_does_not_create_links_or_excludes(self):
        self.canonical()
        self.cli("create", "normal", "topic")
        target = self.task_path()
        link = target / ".agents/skills"
        link.unlink()
        exclude = Path(self.git(target, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude"))
        before = exclude.read_text()
        self.assertIn("Link", self.cli("sync", "--dry-run").stdout)
        self.assertFalse(link.exists())
        self.assertEqual(exclude.read_text(), before)
        self.cli("sync")
        self.assertTrue(link.is_symlink())

    def test_clean_and_remove_preserve_dirty_or_unpublished_work(self):
        canonical, _ = self.canonical()
        self.cli("create", "normal", "topic")
        target = self.task_path()
        (target / "README").write_text("unfinished\n")
        self.assertIn("KEEP", self.cli("clean").stdout)
        self.assertNotEqual(self.cli("remove", "normal", "topic", check=False).returncode, 0)
        self.commit(target, "unpublished work")
        self.assertNotEqual(self.cli("remove", "normal", "topic", check=False).returncode, 0)
        self.assertTrue(target.exists())
        self.git(target, "push", "upstream", "HEAD:topic")
        self.assertIn("CLEAN", self.cli("clean").stdout)
        self.cli("remove", "normal", "topic")
        self.assertFalse(target.exists())
        self.assertNotEqual(self.git(canonical, "branch", "--list", "topic"), "")
        self.assertNotIn(str(target), self.git(canonical, "worktree", "list"))

    def test_failed_git_removal_preserves_worktree_and_branch(self):
        canonical, _ = self.canonical()
        self.cli("create", "normal", "topic")
        target = self.task_path()
        self.git(canonical, "worktree", "lock", str(target))
        result = self.cli("remove", "normal", "topic", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(target.exists())
        self.assertIn("topic", self.git(canonical, "branch", "--list", "topic"))

    def test_remove_never_deletes_unregistered_directory(self):
        self.canonical()
        target = self.task_path()
        target.mkdir(parents=True)
        (target / "preserve").write_text("keep\n")
        self.assertNotEqual(self.cli("remove", "normal", "topic", check=False).returncode, 0)
        self.assertEqual((target / "preserve").read_text(), "keep\n")

    def test_fetch_is_parallel_inventory_only_and_preserves_all_checkout_state(self):
        repositories = []
        for selector in ("normal", "projects-emu/example-org/normal"):
            canonical, remote = self.canonical(selector)
            self.cli("create", selector, "topic")
            (canonical / "README").write_text("unfinished canonical work\n")
            target = self.task_path(selector)
            (target / "README").write_text("unfinished task work\n")
            before = [(self.git(path, "rev-parse", "HEAD"), self.git(path, "status", "--porcelain")) for path in (canonical, target)]
            (remote / "README").write_text("new remote commit\n")
            self.commit(remote)
            repositories.append((canonical, remote, target, before))
        # Ordinary dirs must not resolve the enclosing meta repository as a project.
        (self.workspace / "projects/unrelated").mkdir()
        result = self.run_command("bash", self.workspace / "scripts/sync-projects.sh")
        self.assertIn("Fetched 2 repo(s), 0 failed.", result.stdout)
        for canonical, remote, target, before in repositories:
            self.assertEqual(self.git(canonical, "rev-parse", "upstream/main"), self.git(remote, "rev-parse", "HEAD"))
            self.assertEqual(before, [(self.git(path, "rev-parse", "HEAD"), self.git(path, "status", "--porcelain")) for path in (canonical, target)])

    def test_fetch_failure_is_reported(self):
        canonical, _ = self.canonical()
        self.git(canonical, "remote", "set-url", "upstream", str(self.root / "missing"))
        result = self.run_command("bash", self.workspace / "scripts/sync-projects.sh", check=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAILED: projects/normal", result.stderr)
        self.assertIn("1 failed", result.stdout)

    def test_linked_canonical_worktree_is_supported(self):
        original, _ = self.canonical()
        linked = self.workspace / "projects/linked"
        self.git(original, "worktree", "add", "-b", "linked-canonical", linked)
        self.cli("create", "linked", "topic")
        self.assertTrue(self.task_path("linked").is_dir())
        self.assertEqual(self.git(original, "branch", "--show-current"), "main")

    def test_submodule_creation_uses_only_initialized_source_checkouts(self):
        canonical, _ = self.canonical()
        module = self.repository(self.root / "module")
        initialized = "deps/initialized module"
        self.git(canonical, "submodule", "add", "-q", str(module), initialized)
        module_head = self.git(module, "rev-parse", "HEAD")
        for name in ("uninitialized", "unrelated"):
            path = f"deps/{name}"
            self.git(canonical, "config", "-f", ".gitmodules", f"submodule.{name}.path", path)
            self.git(canonical, "config", "-f", ".gitmodules", f"submodule.{name}.url", str(module))
            self.git(canonical, "update-index", "--add", "--cacheinfo", f"160000,{module_head},{path}")
            (canonical / path).mkdir()
        (canonical / "deps/unrelated/note").write_text("ordinary directory\n")
        self.commit(canonical, "Submodule fixtures")
        result = self.cli("create", "normal", "topic", "--base", "HEAD")
        target = self.task_path()
        self.assertTrue((target / initialized / ".git").is_file())
        self.assertEqual(self.git(target / initialized, "rev-parse", "HEAD"), module_head)
        for name in ("uninitialized", "unrelated"):
            self.assertFalse((target / "deps" / name / ".git").exists())
            self.assertIn(f"deps/{name} (skipped", result.stdout)

    def wrapper_fixture(self):
        log = self.root / "wrapper.jsonl"
        tools = self.root / "wrapper-tools"
        tools.mkdir()
        stub = f"#!{sys.executable}\n" + r"""import json,os,sys
with open(os.environ['WRAPPER_LOG'], 'a') as output:
    output.write(json.dumps({'tool': os.path.basename(sys.argv[0]),
        'args': sys.argv[1:], 'cwd': os.getcwd(),
        'parallelism': os.environ.get('CMAKE_BUILD_PARALLEL_LEVEL'),
        'venv': os.environ.get('VIRTUAL_ENV')}) + '\n')
if os.path.basename(sys.argv[0]) == 'nproc':
    print(64)
else:
    if '--show-only=json-v1' in sys.argv:
        print('{"tests": []}')
    elif os.environ.get('WRAPPER_CHATTER'):
        print('wrapper noise\n' * 1000)
    sys.exit(int(os.environ.get('WRAPPER_STATUS', '0')))
"""
        for name in ("cmake", "ctest", "python", "pip", "nproc"):
            target = tools / name
            target.write_text(stub)
            target.chmod(0o755)
        for path in (WORKSPACE / "scripts").glob("*.sh"):
            if path.name.endswith(("-setup.sh", "-configure.sh", "-build.sh", "-test.sh")):
                shutil.copy(path, self.workspace / "scripts" / path.name)
        return log, {"PATH": f"{tools}:/usr/bin:/bin", "WRAPPER_LOG": str(log), "SUPER_WORKSPACE": "/stale/workspace"}

    def test_general_wrappers_use_task_sources_and_matching_companions(self):
        projects = ("iree", "fusilli", "rocm-libraries", "torch-mlir", "llvm-project", "onnxruntime-ep-iree")
        for project in projects:
            self.canonical(project)
        for project in projects:
            self.cli("create", project, "topic")
            task = self.task_path(project)
            venv = task / ".venv/bin"
            venv.mkdir(parents=True)
            (venv / "activate").write_text(
                "export VIRTUAL_ENV=" + shlex.quote(str(venv.parent)) + "\n"
                'export PATH="$VIRTUAL_ENV/bin:$PATH"\n'
            )
        (self.task_path("iree") / "build/lib").mkdir(parents=True)
        (self.task_path("fusilli") / "build").mkdir()
        (self.task_path("rocm-libraries") / "projects/hipdnn/build").mkdir(parents=True)
        log, environment = self.wrapper_fixture()
        for project in projects:
            task = self.task_path(project)
            for mode in ("setup", "configure", "build", "test"):
                result = self.run_command("bash", self.workspace / f"scripts/{project}-{mode}.sh", cwd=task, environment=environment, check=False)
                self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((self.workspace / "projects" / project / ".venv").exists())
            self.assertFalse((self.workspace / "projects" / project / "build").exists())
        records = [json.loads(line) for line in log.read_text().splitlines()]
        mutable = [record for record in records if record["tool"] != "nproc"]
        self.assertTrue(mutable)
        for record in mutable:
            self.assertTrue(record["cwd"].startswith(str(self.workspace / "projects/worktrees")))
            self.assertEqual(record["parallelism"], "64")
        fusilli = [record for record in records if any(arg.startswith("-DIREE_COMPILER_LIB=") for arg in record["args"])]
        self.assertTrue(fusilli)
        self.assertIn(f"-DIREE_COMPILER_LIB={self.task_path('iree')}/build/lib/libIREECompiler.so", fusilli[0]["args"])
        libraries = [record for record in records if any(arg.startswith("-DFusilli_DIR=") for arg in record["args"])]
        self.assertIn(f"-DFusilli_DIR={self.task_path('fusilli')}/build/lib/cmake/fusilli", libraries[0]["args"])
        before = log.read_text()
        for project in projects:
            result = self.run_command("bash", self.workspace / f"scripts/{project}-build.sh", cwd=self.workspace / "projects" / project, environment=environment, check=False)
            self.assertNotEqual(result.returncode, 0)
        self.assertEqual(log.read_text(), before)

    def test_chatty_wrapper_output_and_failure_are_bounded(self):
        self.canonical("iree")
        self.canonical("fusilli")
        self.cli("create", "fusilli", "topic")
        log, environment = self.wrapper_fixture()
        environment["WRAPPER_CHATTER"] = "1"
        task = self.task_path("fusilli")
        result = self.run_command("bash", self.workspace / "scripts/fusilli-build.sh", cwd=task, environment=environment)
        self.assertEqual(result.stdout, "")
        self.assertLess(len(result.stderr.splitlines()), 5)
        self.assertNotIn("wrapper noise", result.stderr)
        result = self.run_command(
            "bash", self.workspace / "scripts/fusilli-test.sh", cwd=task,
            environment={**environment, "WRAPPER_STATUS": "17"}, check=False,
        )
        self.assertEqual(result.returncode, 17)
        self.assertLess(len(result.stderr.splitlines()), 65)
        self.assertIn("wrapper noise", result.stderr)
        self.assertNotIn("+ source", result.stderr)
        log_dir = Path(self.git(task, "rev-parse", "--path-format=absolute", "--git-path", "workspace-logs"))
        self.assertEqual(len(list(log_dir.glob("*.log"))), 2)
        self.assertTrue(all(path.read_text().count("wrapper noise") == 1000 for path in log_dir.glob("*.log")))
        self.assertTrue(log.exists())

    def test_iree_listing_skips_build_but_verbose_execution_builds_dependencies(self):
        self.canonical("iree")
        self.cli("create", "iree", "topic")
        log, environment = self.wrapper_fixture()
        task = self.task_path("iree")
        result = self.run_command(
            "bash", self.workspace / "scripts/iree-test.sh", "--show-only=json-v1",
            cwd=task, environment=environment,
        )
        self.assertEqual(result.stdout, '{"tests": []}\n')
        self.assertEqual(result.stderr, "")
        records = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertNotIn("cmake", [record["tool"] for record in records])
        self.run_command("bash", self.workspace / "scripts/iree-test.sh", "-v", cwd=task, environment=environment)
        records = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertIn("cmake", [record["tool"] for record in records])

    def test_update_success_does_not_print_changed_file_inventory(self):
        canonical, remote = self.canonical()
        for index in range(120):
            (remote / f"file-{index:03}.txt").write_text("remote file\n")
        self.commit(remote)
        result = self.update_cli()
        self.assertLessEqual(len((result.stdout + result.stderr).splitlines()), 4)
        self.assertNotIn("file-", result.stdout + result.stderr)
        self.assertEqual(self.git(canonical, "rev-parse", "HEAD"), self.git(remote, "rev-parse", "HEAD"))

    def test_wrapper_refuses_missing_companion_and_emu_uses_its_own_family(self):
        canonical, _ = self.canonical("fusilli")
        target = self.task_path("fusilli")
        self.git(canonical, "worktree", "add", "-b", "topic", str(target))
        log, environment = self.wrapper_fixture()
        result = self.run_command("bash", self.workspace / "scripts/fusilli-configure.sh", cwd=target, environment=environment, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Missing branch-backed task companion", result.stderr)
        self.assertFalse(log.exists() and any(json.loads(line)["tool"] == "cmake" for line in log.read_text().splitlines()))
        selector = "projects-emu/example-org/iree"
        self.canonical(selector)
        self.cli("create", selector, "topic")
        private = self.task_path(selector)
        self.run_command("bash", self.workspace / "scripts/iree-build.sh", cwd=private, environment=environment)
        record = json.loads(log.read_text().splitlines()[-1])
        self.assertEqual(record["args"], ["--build", str(private / "build")])
        self.assertEqual(record["cwd"], str(private))


if __name__ == "__main__":
    unittest.main()
