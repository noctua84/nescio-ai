#!/usr/bin/env bash
# Computes the commit the review diffs against: the merge base of the PR's base
# and head, so the diff shows only what the PR changed even when the PR is
# behind its base branch. Publishes it as the `diff_base` step output.
#
# Reads (env): BASE_SHA, HEAD_SHA (40-hex commit SHAs from "Resolve PR context")
#   GITHUB_OUTPUT (runner-provided)
# Run from the checkout root while the checkout still holds full history. It
# has to run BEFORE the Claude step: claude-code-action later fetches the base
# branch with `--depth=1`, which makes the repository shallow and leaves the
# base tip without parents, so `git diff base...head` and `git merge-base` can no
# longer find the fork point. No network and no token.
#
# Inlined into claude-review-core.yml by scripts/build_review_core.py. Edit this
# file and re-run the generator; do not edit the generated workflow.
# Inputs arrive via env; nothing is interpolated into run:.
set -euo pipefail

BASE_SHA="${BASE_SHA-}"
HEAD_SHA="${HEAD_SHA-}"

for sha in "$BASE_SHA" "$HEAD_SHA"; do
  if ! [[ "$sha" =~ ^[0-9a-f]{40}$ ]]; then
    echo "::error::Diff base failed: the base and head SHAs must each be a 40-character hex commit SHA."
    exit 1
  fi
done

if DIFF_BASE=$(git merge-base "$BASE_SHA" "$HEAD_SHA" 2>/dev/null) \
    && [[ "$DIFF_BASE" =~ ^[0-9a-f]{40}$ ]]; then
  echo "diff_base=$DIFF_BASE" >> "$GITHUB_OUTPUT"
else
  # Unrelated histories (or a base commit missing from the checkout): there is
  # no fork point to diff from. The base tip is the best available substitute.
  echo "::warning::No merge base between the PR base and head; diffing against the base tip instead."
  echo "diff_base=$BASE_SHA" >> "$GITHUB_OUTPUT"
fi
