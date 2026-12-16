"""Check wrapper isolation without building or installing project dependencies."""

import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest


WORKSPACE = Path(__file__).resolve().parents[1]
WRAPPERS = (
    "rocjitsu-setup.sh", "rocjitsu-configure.sh", "rocjitsu-build.sh",
    "rocjitsu-test.sh", "rocjitsu-corpus-setup.sh", "rocjitsu-corpus-test.sh",
    "rocjitsu-env-setup.sh", "rocjitsu-sdk-setup.sh",
)
ENVIRONMENT_KEYS = (
    "SUPER_WORKSPACE", "VIRTUAL_ENV", "ROCJITSU_SOURCE_DIR", "CORPUS_SOURCE_DIR",
    "ROCM_PATH", "ROCJITSU_RUNTIME_DIR", "PATH", "PYTHONPATH", "LD_LIBRARY_PATH",
    "CCACHE_BASEDIR", "CCACHE_HASHDIR", "ROCJITSU_DEBUG_FLAGS",
)
STUB = """\
import json
import os
from pathlib import Path
import shlex
import sys

tool = Path(sys.argv[0]).name
runtime = os.environ.get("ROCJITSU_RUNTIME_DIR")
record = {
    "tool": tool, "arguments": sys.argv[1:], "cwd": os.getcwd(),
    "environment": {key: os.environ.get(key) for key in ENVIRONMENT_KEYS},
    "runtime_exists": bool(runtime and Path(runtime).is_dir()),
}
with open(os.environ["STUB_LOG"], "a") as log:
    log.write(json.dumps(record) + "\\n")
if tool == "uv" and sys.argv[1] == "venv":
    venv = Path(sys.argv[-1])
    bin_dir = venv / "bin"
    bin_dir.mkdir(parents=True)
    for name in ("python", "rocm-sdk"):
        target = bin_dir / name
        target.write_text(Path(sys.argv[0]).read_text())
        target.chmod(0o755)
    (bin_dir / "activate").write_text(
        "export VIRTUAL_ENV=" + shlex.quote(str(venv)) + "\\n"
        'export PATH="$VIRTUAL_ENV/bin:$PATH"\\n'
    )
elif tool == "rocm-sdk":
    print(Path(sys.argv[0]).resolve().parent.parent / "sdk")
elif tool == "python" and sys.argv[1:2] == ["-"]:
    # Run the setup's real YAML validation with the test interpreter's PyYAML.
    os.execv(sys.executable, [sys.executable, *sys.argv[1:]])
elif tool == "uv" and sys.argv[1:3] == ["pip", "install"]:
    if any(argument.startswith("clang-format==") for argument in sys.argv):
        python = Path(sys.argv[sys.argv.index("--python") + 1])
        target = python.parent / "clang-format"
        target.write_text("#!/bin/sh\\nexit 0\\n")
        target.chmod(0o755)
elif tool == "nproc":
    print(64)
sys.exit(int(os.environ.get("STUB_STATUS_" + tool.upper().replace("-", "_"), "0")))
"""


class RocjitsuScriptsTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.cpu_state = self.root / "cpu-state"
        self.log = self.root / "commands.jsonl"
        self.bin = self.root / "tools"
        self.bin.mkdir()
        self.stub = (
            f"#!{sys.executable}\nENVIRONMENT_KEYS = {ENVIRONMENT_KEYS!r}\n" + STUB
        )
        for tool in ("uv", "cmake", "ctest", "nproc", "corpus-helper"):
            self.executable(self.bin / tool, self.stub)
        self.stale = self.root / "stale-workspace"
        (self.stale / ".venv/bin").mkdir(parents=True)
        for tool in ("python", "rocm-sdk"):
            self.executable(self.stale / ".venv/bin" / tool, "#!/bin/sh\nexit 99\n")
        self.inherited_runtime = self.root / "inherited-runtime"
        self.inherited_runtime.mkdir()
        (self.inherited_runtime / "marker").write_text("preserve\n")
        self.first = self.fixture_workspace("super first")
        self.second = self.fixture_workspace("super second")

    def executable(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        path.chmod(0o755)

    def fixture_workspace(self, name):
        root = self.root / name
        (root / "scripts/utils").mkdir(parents=True)
        # The workspace environment finds the shared Beads store through Git.
        subprocess.run(
            ["git", "init", "-q", str(root)], check=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        shutil.copy(WORKSPACE / ".envrc", root / ".envrc")
        (root / "scripts/utils").mkdir(parents=True, exist_ok=True)
        shutil.copy(WORKSPACE / "scripts/utils/tooling-env.sh", root / "scripts/utils/tooling-env.sh")
        for wrapper in (*WRAPPERS, "workspace-cpu"):
            shutil.copy(WORKSPACE / "scripts" / wrapper, root / "scripts" / wrapper)
        for helper in ("rocjitsu-env.sh", "worktree-lib.sh", "project-env.sh", "command-output.sh"):
            shutil.copy(WORKSPACE / "scripts/utils" / helper, root / "scripts/utils" / helper)
        requirements = root / "scripts/requirements"
        requirements.mkdir()
        shutil.copy(WORKSPACE / "scripts/requirements/rocjitsu-sdk.txt", requirements)
        for project in ("rocm-systems", "rocjitsu-test-corpus"):
            canonical = root / "projects" / project
            canonical.mkdir(parents=True)
            def git(*args):
                return subprocess.run(
                    ["git", "-C", str(canonical), *args], check=True,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                )
            git("init", "-q", "-b", "main")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.com",
                "-c", "commit.gpgsign=false", "commit", "-s", "--allow-empty", "-qm", "Fixture")
            git("worktree", "add", "-b", "task", str(root / "projects/worktrees" / project / "task"))
        source = root / "projects/worktrees/rocm-systems/task/emulation/rocjitsu"
        (source / "lib/python").mkdir(parents=True)
        (source / "CMakeLists.txt").write_text("# fixture\n")
        self.executable(
            source / "tests/corpus/run-corpus-tests.sh",
            '#!/bin/bash\nexec "$STUB_BIN/corpus-helper" "$@"\n',
        )
        corpus = root / "projects/worktrees/rocjitsu-test-corpus/task"
        (corpus / "benchmarks").mkdir(parents=True)
        (corpus / "requirements.txt").write_text("# fixture\n")
        (corpus / "benchmarks/requirements.txt").write_text((WORKSPACE / "scripts/requirements/rocjitsu-sdk.txt").read_text())
        for project in ("rocm-systems", "rocjitsu-test-corpus"):
            subprocess.run(
                ["git", "init", "-q", str(root / "projects" / project)], check=True,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            template = root / "docs/projects" / project / "AGENTS.md"
            template.parent.mkdir(parents=True)
            template.write_text(f"{name}: {project}\n")
        self.hook_config(root).write_text(
            "repos:\n"
            "  - repo: https://github.com/pre-commit/mirrors-clang-format\n"
            "    rev: v18.1.4\n"
            "    hooks:\n"
            "      - id: clang-format\n"
        )
        return root

    def hook_config(self, root):
        return root / "projects/worktrees/rocm-systems/task/.pre-commit-config.yaml"

    def sdk_venv(self, root):
        digest = hashlib.sha256((root / "scripts/requirements/rocjitsu-sdk.txt").read_bytes()).hexdigest()
        return root / "sdk-cache" / ("py312-" + digest)

    def prepare_environment(self, root):
        sdk = self.sdk_venv(root)
        self.executable(sdk / "bin/rocm-sdk", self.stub)
        (sdk / ".ready").write_text("fixture")
        venv = root / "projects/worktrees/rocm-systems/task/.venv"
        for tool in ("python", "rocm-sdk"):
            self.executable(venv / "bin" / tool, self.stub)
        (venv / "bin/activate").write_text(
            "export VIRTUAL_ENV=" + shlex.quote(str(venv)) + "\n"
            'export PATH="$VIRTUAL_ENV/bin:$PATH"\n'
        )
        return venv

    def invoke(self, root, wrapper, *arguments, environment=None, cwd=None):
        inherited = {
            **os.environ,
            "PATH": f"{self.stale}/.venv/bin:{self.bin}:/usr/bin:/bin",
            "SUPER_WORKSPACE": str(self.stale),
            "VIRTUAL_ENV": str(self.stale / ".venv"),
            "ROCM_PATH": str(self.stale / "sdk"),
            "ROCJITSU_SOURCE_DIR": str(self.stale / "source"),
            "CORPUS_SOURCE_DIR": str(self.stale / "corpus"),
            "ROCJITSU_RUNTIME_DIR": str(self.inherited_runtime),
            "WORKSPACE_CPU_STATE_DIR": str(self.cpu_state),
            "ROCJITSU_SDK_CACHE": str(root / "sdk-cache"),
            "STUB_LOG": str(self.log),
            "STUB_BIN": str(self.bin),
            **(environment or {}),
        }
        return subprocess.run(
            ["bash", str(root / "scripts" / wrapper), *arguments],
            cwd=cwd or root / "projects/worktrees/rocm-systems/task", env=inherited, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )

    def records(self, tool=None):
        records = [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []
        return [record for record in records if record["tool"] == tool] if tool else records

    def test_no_argument_wrappers_reject_flags_before_running_tools(self):
        for wrapper in (
            "rocjitsu-setup.sh", "rocjitsu-corpus-setup.sh",
            "rocjitsu-env-setup.sh", "rocjitsu-sdk-setup.sh",
            "rocjitsu-configure.sh", "rocjitsu-build.sh",
        ):
            with self.subTest(wrapper=wrapper):
                result = self.invoke(self.first, wrapper, "--target", "unexpected")
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("(no arguments)", result.stderr)
        self.assertEqual(self.records(), [])

    def test_missing_pair_and_environment_have_actionable_errors(self):
        requirements = self.first / "projects/worktrees/rocjitsu-test-corpus/task/benchmarks/requirements.txt"
        requirements.unlink()
        result = self.invoke(self.first, "rocjitsu-corpus-setup.sh")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Missing corpus requirements", result.stderr)
        result = self.invoke(self.second, "rocjitsu-build.sh")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Run rocjitsu-env-setup.sh", result.stderr)
        self.assertEqual(self.records(), [])

    def test_configure_and_build_select_the_invoked_worktree(self):
        for root in (self.first, self.second):
            venv = self.prepare_environment(root)
            for wrapper in ("rocjitsu-configure.sh", "rocjitsu-build.sh"):
                result = self.invoke(root, wrapper)
                self.assertEqual(result.returncode, 0, result.stderr)
            configure, build = self.records("cmake")[-2:]
            source = root / "projects/worktrees/rocm-systems/task/emulation/rocjitsu"
            sdk = self.sdk_venv(root) / "sdk"
            self.assertEqual(configure["arguments"][:4], ["-S", str(source), "-B", str(source / "build")])
            self.assertIn(f"-DCMAKE_C_COMPILER={sdk}/lib/llvm/bin/amdclang", configure["arguments"])
            self.assertIn(f"-DPython3_EXECUTABLE={venv}/bin/python", configure["arguments"])
            self.assertEqual(build["arguments"], ["--build", str(source / "build"), "--parallel", "64"])
            for record in (configure, build):
                environment = record["environment"]
                self.assertEqual(environment["SUPER_WORKSPACE"], str(root))
                self.assertEqual(environment["VIRTUAL_ENV"], str(venv))
                self.assertEqual(environment["ROCM_PATH"], str(sdk))
                self.assertEqual(environment["CCACHE_BASEDIR"], str(root / "projects/worktrees/rocm-systems/task"))
                self.assertTrue(environment["PATH"].startswith(f"{source}/build/tools/rocjitsu:{sdk}/lib/llvm/bin:{sdk}/bin:{venv}/bin:"))

    def test_setup_creates_its_own_environment_and_copies_templates(self):
        result = self.invoke(self.second, "rocjitsu-setup.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        corpus = self.second / "projects/worktrees/rocjitsu-test-corpus/task"
        venv = self.second / "projects/worktrees/rocm-systems/task/.venv"
        source = self.second / "projects/worktrees/rocm-systems/task/emulation/rocjitsu"
        commands = self.records("uv")
        self.assertEqual(commands[0]["arguments"], ["venv", "--python", "python3.12", str(self.sdk_venv(self.second))])
        installs = [r["arguments"] for r in commands if r["arguments"][:2] == ["pip", "install"]]
        self.assertTrue(any(str(source / "lib/python") in args for args in installs))
        self.assertTrue(any("clang-format==18.1.4" in args for args in installs))
        self.assertFalse(any(str(corpus / "benchmarks/requirements.txt") in args for args in installs))
        self.assertTrue((self.sdk_venv(self.second) / ".ready").exists())
        self.assertEqual(len(self.records("cmake")), 2)
        self.assertEqual(
            (source.parent.parent / "AGENTS.md").read_text(),
            (self.second / "docs/projects/rocm-systems/AGENTS.md").read_text(),
        )
        self.assertFalse((corpus / ".venv").exists())
        self.assertFalse((self.first / "projects/worktrees/rocjitsu-test-corpus/task/.venv").exists())

    def test_setup_exposes_formatter_and_reuses_only_its_managed_link(self):
        for root in (self.first, self.second):
            project = root / "projects/worktrees/rocm-systems/task"
            formatter = project / ".tools/bin/clang-format"
            for _ in range(2):
                result = self.invoke(root, "rocjitsu-env-setup.sh")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue(formatter.is_symlink())
                self.assertFalse(Path(os.readlink(formatter)).is_absolute())
                self.assertEqual(
                    formatter.resolve(),
                    root / "projects/worktrees/rocm-systems/task/.venv/bin/clang-format",
                )
                self.assertTrue(os.access(formatter, os.X_OK))
            exclude_path = subprocess.run(
                ["git", "-C", str(project), "rev-parse", "--path-format=absolute",
                 "--git-path", "info/exclude"],
                check=True, capture_output=True, text=True,
            ).stdout.strip()
            excludes = Path(exclude_path).read_text().splitlines()
            self.assertEqual(excludes.count("/.tools/"), 1)
            self.assertEqual(excludes.count("/AGENTS.md"), 1)
            self.assertEqual(subprocess.run(
                ["git", "-C", str(project), "check-ignore", str(formatter)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            ).returncode, 0)
        self.assertEqual(len([r for r in self.records("uv") if r["arguments"][0] == "venv"]), 4)
        self.assertEqual(self.records("cmake"), [])

    def test_setup_rejects_unrelated_files_and_links(self):
        for kind in ("file", "link", "directory"):
            with self.subTest(kind=kind):
                formatter = self.first / "projects/worktrees/rocm-systems/task/.tools/bin/clang-format"
                formatter.parent.mkdir(parents=True, exist_ok=True)
                if kind == "file":
                    formatter.write_text("preserve me\n")
                elif kind == "link":
                    formatter.symlink_to("/missing/unrelated-formatter")
                else:
                    formatter.mkdir()
                result = self.invoke(self.first, "rocjitsu-env-setup.sh")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("Refusing to replace unrelated formatter", result.stderr)
                if kind == "file":
                    self.assertEqual(formatter.read_text(), "preserve me\n")
                elif kind == "link":
                    self.assertEqual(os.readlink(formatter), "/missing/unrelated-formatter")
                else:
                    self.assertTrue(formatter.is_dir())
                formatter.rmdir() if kind == "directory" else formatter.unlink()
        self.assertEqual(self.records(), [])

    def test_setup_checks_hook_revision_before_installing_formatter(self):
        valid_config = self.hook_config(self.first).read_text()
        for config in (
            valid_config.replace("v18.1.4", "v19.1.0"),
            valid_config.replace("clang-format", "different-hook"),
            valid_config + valid_config.split("repos:\n", 1)[1],
            "repos: [invalid yaml",
        ):
            with self.subTest(config=config):
                self.hook_config(self.first).write_text(config)
                result = self.invoke(self.first, "rocjitsu-env-setup.sh")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("Cannot match clang-format", result.stderr)
                self.assertIn("CLANG_FORMAT_VERSION", result.stderr)
                self.assertFalse((self.first / "projects/worktrees/rocm-systems/task/.tools").exists())
        for record in self.records("uv"):
            self.assertNotIn("clang-format==18.1.4", record["arguments"])

    def test_test_wrappers_forward_options_and_clean_distinct_runtimes(self):
        runtime_paths = []
        for root in (self.first, self.second):
            self.prepare_environment(root)
            result = self.invoke(root, "rocjitsu-corpus-setup.sh")
            self.assertEqual(result.returncode, 0, result.stderr)
            for wrapper, tool, arguments in (
                ("rocjitsu-test.sh", "ctest", ("-R", "smoke case")),
                ("rocjitsu-corpus-test.sh", "corpus-helper", ("--workers", "3", "--rerun-failed")),
            ):
                result = self.invoke(root, wrapper, *arguments)
                self.assertEqual(result.returncode, 0, result.stderr)
                record = self.records(tool)[-1]
                self.assertEqual(record["arguments"][-len(arguments):], list(arguments))
                self.assertTrue(record["runtime_exists"])
                runtime = Path(record["environment"]["ROCJITSU_RUNTIME_DIR"])
                self.assertFalse(runtime.exists())
                self.assertNotEqual(runtime, self.inherited_runtime)
                runtime_paths.append(runtime)
                if tool == "corpus-helper":
                    self.assertEqual(record["cwd"], str(root / "projects/worktrees/rocjitsu-test-corpus/task"))
                    self.assertEqual(record["arguments"][:2], ["--workers", "64"])
                else:
                    source = root / "projects/worktrees/rocm-systems/task/emulation/rocjitsu"
                    self.assertEqual(record["arguments"][:2], ["--test-dir", str(source / "build")])
                    self.assertIn("--parallel", record["arguments"])
                    self.assertIn("64", record["arguments"])
        self.assertEqual(len(set(runtime_paths)), len(runtime_paths))
        self.assertEqual((self.inherited_runtime / "marker").read_text(), "preserve\n")

    def test_source_setup_and_build_work_without_corpus_checkout(self):
        corpus = self.first / "projects/worktrees/rocjitsu-test-corpus/task"
        subprocess.run(["git", "-C", str(self.first / "projects/rocjitsu-test-corpus"),
                        "worktree", "remove", "--force", str(corpus)], check=True)
        for wrapper in ("rocjitsu-env-setup.sh", "rocjitsu-configure.sh", "rocjitsu-build.sh"):
            result = self.invoke(self.first, wrapper)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(corpus.exists())

    def test_shared_sdk_reuses_completed_install_and_changes_with_pins(self):
        for _ in range(2):
            result = self.invoke(self.first, "rocjitsu-sdk-setup.sh")
            self.assertEqual(result.returncode, 0, result.stderr)
        installs = [r for r in self.records("uv") if r["arguments"][:2] == ["pip", "install"]]
        self.assertEqual(len(installs), 1)
        old = self.sdk_venv(self.first)
        requirements = self.first / "scripts/requirements/rocjitsu-sdk.txt"
        requirements.write_text(requirements.read_text() + "# new SDK specification\n")
        result = self.invoke(self.first, "rocjitsu-sdk-setup.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual(self.sdk_venv(self.first), old)
        self.assertTrue((old / ".ready").exists())

    def test_corpus_setup_needs_no_source_checkout(self):
        canonical = self.first / "projects/rocm-systems"
        subprocess.run(["git", "-C", str(canonical), "worktree", "remove", "--force",
                        str(self.first / "projects/worktrees/rocm-systems/task")], check=True)
        corpus = self.first / "projects/worktrees/rocjitsu-test-corpus/task"
        result = self.invoke(self.first, "rocjitsu-corpus-setup.sh", cwd=corpus)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((corpus / ".venv/bin/python").exists())
        self.assertEqual(self.records("cmake"), [])

    def test_corpus_tests_can_select_a_differently_named_source(self):
        self.prepare_environment(self.first)
        corpus = self.first / "projects/worktrees/rocjitsu-test-corpus/task"
        result = self.invoke(self.first, "rocjitsu-corpus-setup.sh", cwd=corpus)
        self.assertEqual(result.returncode, 0, result.stderr)
        source_task = self.first / "projects/worktrees/rocm-systems/task"
        selected = source_task.with_name("selected")
        subprocess.run(["git", "-C", str(source_task), "worktree", "move",
                        str(source_task), str(selected)], check=True)
        source = selected / "emulation/rocjitsu"
        result = self.invoke(self.first, "rocjitsu-corpus-test.sh", cwd=corpus,
                             environment={"ROCJITSU_SOURCE_DIR": str(source)})
        self.assertEqual(result.returncode, 0, result.stderr)
        record = self.records("corpus-helper")[-1]
        self.assertEqual(record["environment"]["ROCJITSU_SOURCE_DIR"], str(source))
        self.assertEqual(record["environment"]["VIRTUAL_ENV"], str(corpus / ".venv"))
        self.assertTrue(record["environment"]["PATH"].startswith(str(source / "build/tools/rocjitsu")))

    def test_corpus_setup_rejects_sdk_pin_mismatch(self):
        requirements = self.first / "projects/worktrees/rocjitsu-test-corpus/task/benchmarks/requirements.txt"
        requirements.write_text("rocm==different\n")
        result = self.invoke(self.first, "rocjitsu-corpus-setup.sh")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Corpus SDK pins differ", result.stderr)
        self.assertEqual(self.records(), [])

    def test_source_setup_migrates_only_the_legacy_managed_formatter(self):
        project = self.first / "projects/worktrees/rocm-systems/task"
        formatter = project / ".tools/bin/clang-format"
        formatter.parent.mkdir(parents=True)
        legacy = self.first / "projects/worktrees/rocjitsu-test-corpus/task/.venv/bin/clang-format"
        formatter.symlink_to(os.path.relpath(legacy, formatter.parent))
        result = self.invoke(self.first, "rocjitsu-env-setup.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(formatter.resolve(), project / ".venv/bin/clang-format")

    def test_failing_test_command_preserves_status_and_removes_runtime(self):
        self.prepare_environment(self.first)
        result = self.invoke(self.first, "rocjitsu-test.sh", environment={"STUB_STATUS_CTEST": "7"})
        self.assertEqual(result.returncode, 7, result.stderr)
        runtime = Path(self.records("ctest")[-1]["environment"]["ROCJITSU_RUNTIME_DIR"])
        self.assertFalse(runtime.exists())
        self.assertTrue(self.inherited_runtime.exists())


if __name__ == "__main__":
    unittest.main()
