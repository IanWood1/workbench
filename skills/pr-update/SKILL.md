---
name: pr-update
description: Publish prepared changes when the user asks to update an existing GitHub PR, refreshing its description and occasionally its title. Does not implement changes or address review findings.
---

# PR Update

Publish already-prepared changes. Implementation, conflict resolution, and
creating commits are outside this skill.

A user request to update a PR authorizes pushing its prepared commits and
updating its title and description, subject to any narrower instructions.
Naming this skill is not required. A request only to fix code or prepare changes
does not authorize publication.

Other external writes require separate explicit approval, including comments,
review replies, resolving threads, submitting reviews, changing PR settings,
rerunning CI, and merging or closing the PR. Force-pushing also requires
separate approval; use an explicit lease if approved.

## Process

1. From the checkout that owns the branch, confirm the PR, base, head branch,
   and push remote. Prefer GitHub MCP read tools for PR context. Inspect the
   prepared commits and the whole PR diff against its declared base using a
   merge-base comparison.
2. Check validation results for the revision being published. Run relevant
   outstanding checks as appropriate; report blockers rather than making code
   changes.
3. Refresh a stale description to explain the whole resulting change. Remove
   abandoned explanations; do not append revision history. Preserve relevant
   human-written context and links. Follow the description guidance in
   [pr-create](../pr-create/SKILL.md#2-draft-pr-title-and-description).
   Keep the title unless the PR's purpose or scope has materially changed.
4. Push the prepared commits and update the description or title as needed.
   Respect concurrent edits and the workspace's confidentiality rules. If a
   remote write is denied, stop remote mutations and report it; do not bypass
   the denial with another tool.
5. Verify the published revision and metadata. Report the PR URL, what changed,
   and validation results and limitations.
