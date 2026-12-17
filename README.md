# Workbench

I keep my IREE, LLVM, and ROCm clones under `projects/`. I use a separate
Git worktree for each task so parallel builds stay isolated.

Codex and Claude Code share the same [skills](skills/) and
[build and test scripts](scripts/). I track tasks across sessions with
[Beads](docs/agent-workflow.md#beads) and use
[Peanut Review](tools/peanut-review/README.md) to run several reviewers in parallel.

I keep the [reviewer lineup](config/peanut-review.json) in Git. Review
sessions and task notes stay local.

## Setup

I run these commands once per clone from the Workbench root.

```bash
scripts/install-hooks.sh
source .envrc
peanut-review-setup.sh
```

For later sessions, I load `.envrc` with direnv or `source .envrc`.
The [Git hooks](scripts/check-publication.py) check for secrets and private
workspace data before commits and pushes.

## Notes

- [Developing rocjitsu](docs/rocjitsu-development.md)
- [Coordinating builds and benchmarks](docs/cpu-coordination.md)
- [Managing Codex tasks in tmux](skills/workspace-admin/SKILL.md)

## License

[Apache-2.0](LICENSE). The [imported skills](skills/UPSTREAM.md) and
[Peanut Review](tools/peanut-review/UPSTREAM.md) retain their upstream licenses
and attribution.
