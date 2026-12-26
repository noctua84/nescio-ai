#!/usr/bin/env bash
# Writes the values the review prompt needs (PR number, title, author, refs,
# SHAs, diff base, today's date, ...) to /tmp/review-state/context.txt as
# `key: value` lines, for Claude to READ as its first step.
#
# Why a file and not the prompt: GitHub evaluates any input string that
# contains an expression as ONE expression, and an expression is capped at
# 21,000 characters. The review prompt is longer than that, so it carries no
# expression at all (a plain literal has no such limit) and these values reach
# Claude through this file instead.
#
# Reads (env): PR_NUMBER, TITLE, AUTHOR, BASE_REF, HEAD_REF, BASE_SHA,
#   HEAD_SHA, DIFF_BASE, TODAY, REPOSITORY, EVENT_NAME, MAX_TURNS
#   REVIEW_STATE_DIR (optional, default /tmp/review-state; tests only)
# Must run AFTER "Snapshot review state": that step clears the state directory.
#
# Every value is validated or flattened BEFORE anything is written, so a failure
# leaves no file behind. A line break in a free-text value (title, author, refs)
# would add a line of its own to the file, so CR and LF become spaces.
#
# Inlined into claude-review-core.yml by scripts/build_review_core.py. Edit this
# file and re-run the generator; do not edit the generated workflow.
# Inputs arrive via env; nothing is interpolated into run:.
set -euo pipefail

PR_NUMBER="${PR_NUMBER-}"
MAX_TURNS="${MAX_TURNS-}"
BASE_SHA="${BASE_SHA-}"
HEAD_SHA="${HEAD_SHA-}"
DIFF_BASE="${DIFF_BASE-}"

for pair in "PR number:$PR_NUMBER" "max_turns:$MAX_TURNS"; do
  if ! [[ "${pair#*:}" =~ ^[1-9][0-9]*$ ]]; then
    echo "::error::Review context failed: ${pair%%:*} must be a positive integer."
    exit 1
  fi
done

for sha in "$BASE_SHA" "$HEAD_SHA" "$DIFF_BASE"; do
  if ! [[ "$sha" =~ ^[0-9a-f]{40}$ ]]; then
    echo "::error::Review context failed: the base, head and diff-base SHAs must each be a 40-character hex commit SHA."
    exit 1
  fi
done

flat() {
  local v="${1-}"
  v="${v//$'\r'/ }"
  printf '%s' "${v//$'\n'/ }"
}

CONTEXT="pr_number: $PR_NUMBER
repository: $(flat "${REPOSITORY-}")
trigger: $(flat "${EVENT_NAME-}")
title: $(flat "${TITLE-}")
author: $(flat "${AUTHOR-}")
base_ref: $(flat "${BASE_REF-}")
head_ref: $(flat "${HEAD_REF-}")
base_sha: $BASE_SHA
head_sha: $HEAD_SHA
diff_base: $DIFF_BASE
today: $(flat "${TODAY-}")
max_turns: $MAX_TURNS"

STATE="${REVIEW_STATE_DIR:-/tmp/review-state}"
mkdir -p "$STATE"
printf '%s\n' "$CONTEXT" > "$STATE/context.txt"
