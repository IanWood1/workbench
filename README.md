# Workbench

My development workspace for IREE, LLVM, and ROCm. I use Git worktrees to
isolate builds, Beads to track tasks across sessions, and Peanut Review for
local code reviews with multiple agents.

## Layout

| Path                                         | Contents                                                             |
| -------------------------------------------- | -------------------------------------------------------------------- |
| `projects/`                                  | Public clones and their task checkouts under `worktrees/`            |
| `projects-emu/`                              | Private clones grouped by organization, with separate task checkouts |
| `scripts/`                                   | Worktree, setup, build, and test commands                            |
| [skills/](skills/)                           | Shared Codex and Claude Code skills                                  |
| [tools/peanut-review/](tools/peanut-review/) | Review CLI, queue, and dashboard                                     |
| `beads/`, `plans/`, `research/`, `reviews/`  | Local task state and notes                                           |

The project repositories have their own Git histories. Workbench tracks the
[review configuration](.cache/peanut-review/.peanut-review.json). Sessions,
account mappings, and private project details stay local.

## Machine setup

From the Workbench root, I install the Git hooks once per clone and load
`.envrc` in Bash or with direnv.

```bash
scripts/install-hooks.sh
source .envrc
peanut-review-setup.sh
```

The hook installer uses Python 3.11+, `uv` or `venv` with pip, `curl`, and `tar`.
It installs pre-commit and Gitleaks under the shared Git directory. The
[publication checks](scripts/check-publication.py) scan staged files, commit
messages and identities, and outgoing history. I still review the changes for
private information that a pattern can't identify.

I keep one [Beads store](docs/agent-workflow.md#beads) in the main checkout.
The [workspace-admin skill](skills/workspace-admin/SKILL.md) coordinates
Codex tasks in tmux and opens worktrees in Neovim.

## Project work

My IREE build uses Linux, Ninja, Clang, LLD, ccache, and ROCm with a
`gfx942` test target. I initialize submodules in the canonical clone before
creating the first task worktree.

```bash
git clone https://github.com/iree-org/iree.git projects/iree
git -C projects/iree submodule update --init
project-worktree.sh create iree feature-x
cd "$SUPER_WORKSPACE/projects/worktrees/iree/feature-x"
iree-setup.sh
```

`sync-projects.sh` fetches. `update-projects.sh` also fast-forwards clean
default checkouts. Both leave task branches alone. My project-specific notes
cover [rocjitsu development](docs/rocjitsu-development.md) and
[CPU coordination](docs/cpu-coordination.md).

## Local reviews

I start [Peanut Review](tools/peanut-review/README.md) with
`peanut_review_serve.sh` and open <http://localhost:1370/>.
The dashboard combines public and private sessions, so I keep it private.
[Review instructions](skills/peanut-review/SKILL.md) cover reviewer selection,
curation, and the boundary between local review and posting to GitHub.

## Checks

```bash
python3 scripts/check-publication.py --history
"$(git rev-parse --git-common-dir)/workbench-hooks/bin/pre-commit" run --all-files
workspace-cpu heavy -- "$PR_PYTHON" -m pytest -q -ra tests tools/peanut-review/tests skills/gh-address-comments/tests skills/gh-fix-ci/tests -n auto
git diff --check
```

## License

[Apache-2.0](LICENSE). The [imported skills](skills/UPSTREAM.md) and
[Peanut Review](tools/peanut-review/UPSTREAM.md) retain their upstream licenses
and attribution.
