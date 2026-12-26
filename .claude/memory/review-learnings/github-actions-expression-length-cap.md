---
kind: architecture
origin: PR 306
date: 2026-12-25
---
**What it is:** GitHub Actions treats any `with:`/`run:` string value that contains an interpolation (`${{ ... }}`) as a single expression, and an expression is capped at 21,000 characters ("Exceeded max expression length"). A long literal string (a multi-paragraph prompt, a big inline script) has no such limit on its own, but it becomes invalid the moment even one `${{ ... }}` is interpolated into it, because GitHub then evaluates the *entire* string as one expression rather than as a literal with an interpolated hole.
**Signal to watch:** A diff that adds or grows a `${{ }}` interpolation inside an already-long multi-line string input (a `prompt:`, a long `run: |` block, etc.), especially one already in the thousands of characters. The fix pattern used here: move the interpolated values out through `env:` (short expressions) into a side file or variable the long literal string reads at runtime, keeping `${{` out of the long string entirely.
**Where:** `.github/workflows/claude-review-core.yml` / `github-action/claude-review-core.template.yml` (the Claude review prompt), and any other workflow step whose `with:`/`run:` value is both lengthy and needs GitHub Actions expression interpolation.
