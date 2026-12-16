"""Exercise real process ordering and lock cleanup without CPU-heavy workloads."""

import fcntl
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest


COMMAND = Path(__file__).resolve().parents[1] / "scripts/workspace-cpu"
HOLD = """
from pathlib import Path
import sys, time
Path(sys.argv[1]).touch()
while not Path(sys.argv[2]).exists():
    time.sleep(0.01)
"""


class CpuCoordinationTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.state = self.root / "state"
        self.env = {**os.environ, "WORKSPACE_CPU_STATE_DIR": str(self.state)}
        self.env.pop("WORKSPACE_CPU_SCOPE", None)
        self.processes = []
        self.addCleanup(self.cleanup_processes)

    def cleanup_processes(self):
        for process in self.processes:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)
            process.stdout.close()
            process.stderr.close()

    def start(self, mode, *command):
        process = subprocess.Popen(
            [str(COMMAND), mode, "--", *map(str, command)], env=self.env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            start_new_session=True,
        )
        self.processes.append(process)
        return process

    def hold(self, mode, name):
        return self.start(mode, sys.executable, "-c", HOLD,
                          self.root / name, self.root / f"{name}.release")

    def wait_for(self, predicate):
        deadline = time.monotonic() + 5
        while not predicate():
            if time.monotonic() > deadline:
                self.fail("timed out waiting for process state")
            time.sleep(0.01)

    def entered(self, name):
        self.wait_for(lambda: (self.root / name).exists())

    def release(self, name, process):
        (self.root / f"{name}.release").touch()
        self.assertEqual(process.wait(timeout=5), 0)

    def benchmark_pending(self):
        with (self.state / "admission.lock").open("a+") as lock:
            def busy():
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return True
                fcntl.flock(lock, fcntl.LOCK_UN)
                return False
            self.wait_for(busy)

    def test_heavy_concurrency_and_benchmark_priority(self):
        first = self.hold("heavy", "first")
        second = self.hold("heavy", "second")
        self.entered("first")
        self.entered("second")  # Ordinary heavy commands overlap freely.
        benchmark = self.hold("benchmark", "benchmark")
        self.benchmark_pending()
        late = self.hold("heavy", "late")
        self.release("first", first)
        self.assertFalse((self.root / "benchmark").exists())
        self.release("second", second)
        self.entered("benchmark")
        self.assertFalse((self.root / "late").exists())
        other_benchmark = self.hold("benchmark", "other")
        self.assertIn("waiting", other_benchmark.stderr.readline())
        self.assertFalse((self.root / "other").exists())
        self.release("benchmark", benchmark)
        # flock does not promise ordering between contenders at this boundary.
        self.wait_for(lambda: (self.root / "other").exists() or (self.root / "late").exists())
        if (self.root / "late").exists():
            self.assertFalse((self.root / "other").exists())
            self.release("late", late)
            self.entered("other")
            self.release("other", other_benchmark)
        else:
            self.assertFalse((self.root / "late").exists())
            self.release("other", other_benchmark)
            self.entered("late")
            self.release("late", late)

    def test_nested_heavy_does_not_deadlock_behind_benchmark(self):
        # The outer foreground shell retains its lock even if its subprocess
        # closes descriptors. The nested heavy reservation must reuse its scope.
        trigger = self.root / "trigger"
        code = """
from pathlib import Path
import subprocess, sys, time
Path(sys.argv[1]).touch()
while not Path(sys.argv[2]).exists():
    time.sleep(.01)
subprocess.run([sys.argv[3], 'heavy', '--', 'true'], check=True)
"""
        outer = self.start("heavy", sys.executable, "-c", code,
                           self.root / "outer", trigger, COMMAND)
        self.entered("outer")
        benchmark = self.hold("benchmark", "benchmark")
        self.benchmark_pending()
        trigger.touch()
        self.assertEqual(outer.wait(timeout=5), 0)
        self.entered("benchmark")
        self.release("benchmark", benchmark)

    def test_exit_arguments_and_rejected_upgrade(self):
        result = self.start("heavy", sys.executable, "-c",
                            "import sys; print(sys.argv[1]); sys.exit(23)", "a b;$x")
        self.assertEqual(result.wait(timeout=5), 23)
        self.assertEqual(result.stdout.read().strip(), "a b;$x")
        nested = self.start("benchmark", COMMAND, "heavy", "--", "true")
        self.assertEqual(nested.wait(timeout=5), 0)
        upgrade = self.start("heavy", COMMAND, "benchmark", "--", "true")
        self.assertEqual(upgrade.wait(timeout=5), 2)
        failed = self.start("benchmark", "/does/not/exist")
        self.assertEqual(failed.wait(timeout=5), 127)
        after = self.start("heavy", "true")
        self.assertEqual(after.wait(timeout=5), 0)

    def test_command_closing_descriptors_keeps_reservation(self):
        code = "import os; os.closerange(3, 1024); " + HOLD.lstrip()
        benchmark = self.start("benchmark", sys.executable, "-c", code,
                               self.root / "closed", self.root / "closed.release")
        self.entered("closed")
        late = self.hold("heavy", "late")
        # Admission remains closed even after the application closes its FDs.
        self.benchmark_pending()
        self.assertFalse((self.root / "late").exists())
        self.release("closed", benchmark)
        self.entered("late")
        self.release("late", late)

    def test_cancel_pending_and_active_benchmark(self):
        heavy = self.hold("heavy", "heavy")
        self.entered("heavy")
        pending = self.hold("benchmark", "pending")
        self.benchmark_pending()
        pending.terminate()
        pending.wait(timeout=5)
        late = self.hold("heavy", "late")
        self.entered("late")
        self.release("heavy", heavy)
        self.release("late", late)
        active = self.hold("benchmark", "active")
        self.entered("active")
        active.terminate()
        active.wait(timeout=5)
        after = self.start("heavy", "true")
        self.assertEqual(after.wait(timeout=5), 0)
        status = subprocess.run([str(COMMAND), "status"], env=self.env,
                                text=True, capture_output=True, check=True)
        self.assertIn("idle", status.stdout)


if __name__ == "__main__":
    unittest.main()
