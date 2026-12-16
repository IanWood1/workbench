---
name: pr-review
description: Perform a focused single-agent pull request review and save a Markdown report. Use when explicitly asked for the pr-review workflow; use peanut-review instead when the user asks for multi-agent reviewers, personas, curation, a persistent session, or the web UI.
---

<!-- Modified for Workbench from sjain-stanford/claude-workspace (Apache-2.0). -->

# PR Review Skill

Provides comprehensive pull request reviews following project coding standards.

This is the lightweight, report-oriented review path. Do not launch
peanut-review implicitly. If a peanut-review session already exists, inspect it
only when the user asks to incorporate or summarize that session.

Prefer GitHub MCP read tools for PR metadata, files, comments, reviews, and
linked issues when available; the CLI/helper commands below are fallbacks for
unavailable capabilities. Resolve explicit bases first, otherwise prefer
`upstream/<default>` over `origin/<default>` and compare against the merge base.
Keep internal results local. Follow root external-write authorization rules.

## Usage

```
/pr-review <PR-URL-or-number> [--repo <repo-name>]
```

For ordinary reviews, use `code-review` if installed or review the patch directly.
Use this workflow only when explicitly selected.

## Review Process

### 1. Fetch PR Branch and Get Diff

Resolve the PR's URL, author, head branch/commit, and actual base branch first:

```shell
gh pr view <PR-number-or-URL> --json url,author,headRefName,headRefOid,baseRefName
git status --short
git worktree list
```

Reuse the branch-backed task worktree that owns the PR branch. If none exists,
create one under `<workspace-root>/projects/worktrees/<repo>/`; preserve the
PR branch name. Do not switch the canonical checkout or discard local changes.
Identify the remote for the PR's base repository, including for fork PRs.
Fetch its base branch before collecting the diff, including when reusing an
existing worktree.

For a PR branch that is not already local, fetch its head from the canonical
clone, then use `project-worktree.sh create <project> <task> --branch <headRefName>
--base <fetched-head-commit>` from the workspace root. Here `<project>` is the
public repository name or `projects-emu/<organization>/<repo>`. The CLI installs
local configuration and creates required companion worktrees. If the branch
already exists, reuse its registered task worktree or create one using that branch.
Check that `HEAD` matches `headRefOid`; preserve divergent commits and local edits.

From the selected worktree, use the resolved base (`develop` for rocjitsu),
never a hardcoded `main`:

```shell
git diff <base-remote>/<baseRefName>...HEAD

# List all changed files
git diff --name-only <base-remote>/<baseRefName>...HEAD

# View commit history on this branch
git log <base-remote>/<baseRefName>..HEAD --oneline
```

Read the changed files directly using the Read tool and use file-relative line numbers when referencing code.

Leave the PR worktree available for follow-up discussion. Identify any local
changes separately; a GitHub PR review covers the committed PR snapshot.

### 2. Review the Changes against Review Criteria

**CRITICAL**: Review the code referencing `skills/review-criteria.md` for the complete review checklist, code standards, and output format. Do not miss this step as otherwise the review is pointless.

### 3. Save Review

Use the standard output format from `skills/review-criteria.md` with:

- **Review-Type**: "PR Review"
- **Source**: PR URL
- **Author**: PR author from metadata
- **Branch**: `<headRefName> -> <baseRefName>`

Save the review to `<workspace_root>/reviews/` with filename `pr-review-<repo>-<number>.md` (example: `pr-review-rocm-systems-123.md`). If the file already exists, check if the PR / diff was updated since last review and re-review if so, saving to a file of the same name with a suffix `-take-N.md` for the Nth attempt.

**IMPORTANT**: Always save reviews to the workspace `reviews/` directory, not within sub-project directories.
