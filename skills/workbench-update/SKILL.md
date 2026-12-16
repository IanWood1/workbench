---
name: workbench-update
description: Use when editing, staging, committing, amending, or preparing to push changes to the Workbench workspace repository itself. Check for private information and warn the user before it enters Git. Excludes changes confined to separate project repositories.
---

# Update Workbench

Treat every Workbench commit as publicly readable, even while the remote is
private. Apply this rule to the workspace repository in any checkout or linked
worktree. Follow each nested project's own rules for changes confined to it.

**Stop and warn the user immediately if anything about to be committed or
pushed looks private, or if you can't establish that it's safe to share.**
Leave the user's files and index intact. Don't commit a subset, push, or
silently redact the material and proceed.

## What to look for

- Credentials such as access tokens, private keys, cookies, signed URLs, and
  secrets in example commands or environment files.
- Private infrastructure such as hostnames, addresses, SSH targets, CI runner
  details, deployment instructions, and links to internal services.
- Nonpublic project information such as repository names, branch names,
  ticket IDs, customer data, unreleased features, source snippets, designs,
  security reports, and benchmark results.
- Personal information such as private email addresses, account mappings,
  machine names, home directories, and names from private correspondence.
- Local work records such as agent prompts and transcripts, Peanut sessions,
  queue configuration, Beads data, notes, screenshots, logs, and build artifacts.

Check the source of the information as well as the wording. A summary of a
private discussion can disclose a decision even after names are removed.
Use independently public sources or invented examples for shared guidance.
Keep actual private details in ignored local storage or their original project.

## Before committing

1. Confirm the target Git root. Review `git status --short`, the existing
   index, and the proposed changes, including new files, names, symlink
   targets, and generated content. Check for private information before
   staging. For a requested commit, use the
   [stage-and-commit](../stage-and-commit/SKILL.md) workflow and stage only
   the intended changes. An edit request alone doesn't authorize staging.
2. Review the entire proposed commit with `git diff --cached --no-ext-diff --no-textconv`.
   Inspect the staged versions of files, including anything staged before
   this task. For an amend, also inspect the original commit with `git show HEAD`.
   Check the subject, body, author, committer, and sign-off for private details.
   Use a public identity such as a GitHub no-reply address.
3. From the Workbench root, run `python3 scripts/check-publication.py --index`
   against the final index. A clean scan can't establish that prose is public.
   If the check is unavailable or fails, stop and explain the blocker. Never
   bypass the hooks. Repeat the review if the index or message changes.
4. Once the review and scan pass, commit the reviewed index with `git commit -s`.
   A commit request doesn't authorize a push.

Before an authorized push, review every outgoing commit and ref, including
material removed by later commits. Keep the pre-push hook enabled. Stop and
warn if the history contains private information.

## How to warn

Name the category and give a safe location if possible. Omit sensitive names,
values, excerpts, and raw scanner output. Say what you stopped and suggest a
safe next step. For example, you could say

> I stopped before committing. The staged setup guide includes private CI
> connection details. I can move those instructions to ignored local notes
> and use a fictional example in the guide.

Wait for the user to resolve the concern or choose a safe change. Review the
revised commit again. Permission to proceed doesn't make private data public.
