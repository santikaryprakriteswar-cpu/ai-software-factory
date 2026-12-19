---
name: release-notes
description: Generate customer-facing and internal release notes from merged PRs and Jira tickets. Use before a release.
argument-hint: "<from-tag>..<to-ref>"
---
# Release notes

Range: $ARGUMENTS (default: last tag..HEAD).

1. `git log --merges --pretty='%s' <range>` and `gh pr list --state merged` for the range.
2. Pull Jira summaries for each key found (Atlassian MCP).
3. Write two sections:
   - **Customer-facing**: features / fixes in plain language, no internal jargon.
   - **Internal**: migrations, config/env changes, ops notes, DORA (deploys, incidents).
4. Save to `docs/releases/<version>.md`; offer to post to the Jira release.
