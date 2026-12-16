# Upstream source

Imported from [sjain-stanford/claude-workspace](https://github.com/sjain-stanford/claude-workspace)
at commit `95fbef858c1fc6f226857fca1243845aff9fc3fd`.

The import includes `tools/peanut-review/`, `skills/peanut-review/`, and the
reference reviewer lineup, now stored in [the Workbench config](../../config/peanut-review.json).
The upstream Apache 2.0 license is preserved in [LICENSE](LICENSE).

Local changes adapt paths, setup instructions, review permissions, and worktree
commands to this workspace. The example configuration uses model IDs from the
[public reviewer lineup](https://github.com/sjain-stanford/claude-workspace/blob/95fbef858c1fc6f226857fca1243845aff9fc3fd/.cache/peanut-review/.peanut-review.json).
Test fixtures use synthetic author names and review identifiers. The skill
links to the tool's Cursor configuration template. Its
[change notice](peanut_review/templates/cli.sample.json.license) is stored
beside the template to preserve the external JSON format.

The active workspace lineup omits Irene and Merlin, the MLIR/IREE specialists.
Their bundled persona files remain available as upstream reference material.

Local personas add Conrad for concurrency/resource lifetime and Percy for
performance review, both enabled by default. `scripts/peanut-review-config.py --performance` derives the
performance lineup from the current default rather than duplicating its config.
