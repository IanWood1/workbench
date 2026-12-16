# CPU coordination

Agents can use all available CPUs for normal work. Before running a benchmark,
reserve a quiet window with `workspace-cpu`. Builds and tests can overlap freely
until a benchmark requests the window. New heavy commands then wait, existing
heavy commands finish, and the benchmark runs alone among participating jobs.

After sourcing the workspace `.envrc`, run:

```bash
workspace-cpu benchmark -- python -m benchmarks.runner --help
workspace-cpu heavy -- python -m pytest -n "$(nproc)"
workspace-cpu status
```

The first command illustrates where to place the reservation; replace the help
invocation with the actual benchmark command and its arguments. Keep existing
project requirements for build configuration and benchmark environments.

The project setup, configure, build, and test wrappers reserve heavy work
automatically. Wrap other CPU-heavy commands explicitly, including long test
suites, profiling, data generation, and compilation outside the wrappers. Light
editing, reading, Git inspection, and agent reasoning can continue during a
benchmark. Normal heavy commands retain their full parallelism.

## Approval for long reservations

Get explicit approval from the user before a benchmark expected to block other
heavy work for **more than five minutes**, or whose blocking time is unknown.
Estimate the whole window, including draining existing jobs after admission
closes, warmups, repetitions, and all cases in a batch. Build and prepare inputs
outside the reservation.

Ask early in planning, as soon as a long or uncertain reservation is foreseeable;
don't wait until builds, inputs, or the exact command are ready. Describe the
workload, why the measurement is needed, and the best available blocking-time
estimate. Refine the plan while waiting. A general request to investigate
performance isn't approval for a long reservation. Don't acquire a new long
reservation until the user approves it.

Five minutes is an approval threshold, not a deadline. If a run takes longer than
expected, it may continue with its reservation held; don't stop it or release the
reservation just to request an extension. Report a significant overrun and the
updated estimate promptly. If a run expected to be short turns out to need a long
window, ask as soon as that becomes apparent; the running measurement may
continue while awaiting a reply. Follow any user direction to stop or shorten it.
An approved workload doesn't need renewed approval solely because its duration
estimate was exceeded. Get approval before expanding it into additional long
measurements.

Don't split a planned long benchmark into back-to-back short reservations to
bypass approval. Independent short measurements are fine when other agents get a
real opportunity to resume heavy work between them.

This is an agent approval policy. The coordinator manages locks and cancellation;
it doesn't verify conversation approval or impose a five-minute timeout.

## Benchmark procedure

1. Estimate blocking time and ask for any required approval early in planning.
   Build and prepare inputs outside the reservation while awaiting approval.
   Obtain approval before acquiring a planned long reservation.
2. Run the measured command under `workspace-cpu benchmark --`. For a sequence
   of measurements, wrap a foreground shell script that runs the sequence.
3. Wait for `benchmark window acquired` before interpreting output as a reserved
   run. Time spent waiting for the window isn't benchmark time; measure inside
   the wrapped command.
4. Record the command, environment, results, and any remaining machine activity
   with the benchmark artifacts.

A pending benchmark closes admission to new heavy commands. It waits for existing
jobs to finish; it doesn't pause or kill them. A long build can therefore delay a
benchmark. Finish nested build or test commands under the existing heavy scope;
request a benchmark only after that outer command exits. Nested benchmark
reservations fail instead of attempting a lock upgrade.

## Scope and cleanup

Reservations are advisory and apply to participating commands for the same user
on the same host, across workspace and project worktrees. Existing sessions
using older wrappers and commands launched without `workspace-cpu` don't
participate. Before trusting measurements, check machine activity and coordinate
with owners of any unwrapped jobs. Don't stop another agent's processes.

The default state directory is `~/.cache/workspace-cpu/<hostname>`. Keep the lock
files in place: deleting them while commands run would split coordination into
independent locks. The foreground coordinator holds kernel locks until the command
exits and forwards cancellation signals to its process group. Descendants also
inherit the locks. There is no daemon or stale reservation file to clear.
`workspace-cpu status` gives a momentary view of activity; it doesn't reserve the
machine or list unwrapped jobs.

Keep commands and their children in the foreground. Don't background or detach
work from a reservation or save `WORKSPACE_CPU_SCOPE` into another session.
Nested foreground wrappers reuse their ancestor's scope so setup commands can
finish while a benchmark waits.

`WORKSPACE_CPU_STATE_DIR` overrides the state directory for isolated tests.
Agents doing real work must use the default shared directory. Remote commands
need a reservation on the host that actually runs the workload.
