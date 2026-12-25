---
kind: architecture
origin: PR 296
date: 2026-12-24
---
**What it is:** A workflow step that pushes a branch or opens a PR using the default `GITHUB_TOKEN` cannot assume that PR then gets normal CI treatment. GitHub's recursive-trigger guard means events caused by the GITHUB_TOKEN create no workflow run at all — not a run that sits `action_required` waiting on a maintainer's approval. That approval gate is a separate, documented mechanism scoped to pull requests from outside forks (first-time-contributor approval); it doesn't rescue a same-repo bot PR. Any bot in this repo that pushes or opens a PR with the default token needs its own deliberate way to get a required check to post (e.g. `workflow_dispatch` tied to an explicit commit status on the PR's head SHA, or a PAT not subject to the GITHUB_TOKEN guard).
**Signal to watch:** A diff that removes a `workflow_dispatch`/PAT workaround for a bot-opened PR and replaces it with text asking a maintainer to "approve" pending workflow runs, or any new script that pushes/opens a PR with `github.token` while assuming its `pull_request` checks will run unassisted.
**Where:** `scripts/codex_mirror_pr.py`, `.github/workflows/tests.yml` (`codex-mirror` job), and any future script that pushes or opens a PR using the default `GITHUB_TOKEN`.
