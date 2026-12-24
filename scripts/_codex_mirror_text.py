"""The text the Codex mirror bot writes: PR, commit and comment bodies.

Pure: strings in, strings out, no subprocess and no environment. It carries only
the facts of the run (short names, the full SHA, the run URL, the branch), never a
bare `#N` -- release-please would read one in generated text as a closing
reference -- so a name that git supplies goes through `clean_text` first.
"""

from __future__ import annotations

import re

from ci_main_health_protocol import MIRROR_BRANCH


BRANCH = MIRROR_BRANCH
AGENTS_DIR = "harnesses/codex/agents"
SUBJECT = "chore(codex): regenerate Codex agent mirror"
# Hidden in the stand-down comment so a later run can tell it was already said.
# Existing PRs carry this exact string; do not change a byte of it.
STAND_DOWN_MARKER = "<!-- codex-mirror: stand-down -->"

_BARE_REF_RE = re.compile(r"(?<![\w/])#(\d+)")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def clean_text(value: str) -> str:
    """Make a git-supplied name safe for generated text: one line, no bare `#N`."""
    return _BARE_REF_RE.sub(r"\1", _CONTROL_RE.sub(" ", value))


def in_sync_comment(src: str, run_url: str) -> str:
    return f"main is already in sync at {src}, so this refresh is no longer needed. Closing. ({run_url})"


def stand_down_comment(author: str, src: str, run_url: str) -> str:
    return (
        f"Human commits (latest by {author}) are on {BRANCH}, so the Codex mirror bot is "
        f"standing down and will not push. Drift was found on main at {src} ({run_url}). "
        f"Merge this PR, or delete the branch {BRANCH} so the bot can recreate it. Closing "
        f"the PR alone does not free the branch. {STAND_DOWN_MARKER}"
    )


def commit_body(src: str, run_url: str) -> str:
    return (
        "Regenerated harnesses/codex/agents from agents/*.md with scripts/gen_codex_agents.py. "
        f"Drift was found on main at {src} by {run_url}."
    )


def pr_body(src: str, run_url: str) -> str:
    return (
        "The Codex agent files under harnesses/codex/agents no longer match what "
        f"scripts/gen_codex_agents.py renders from agents/*.md. Drift was found on main at {src} "
        f"by {run_url}.\n\n"
        "This PR was opened automatically by the codex-mirror job and regenerates them. It is "
        "not a merge gate: nothing requires it, and the Codex mirror is a best-effort "
        "convenience copy (Claude Code is the reference harness). Merging it turns the "
        "docs-tests job green again. The same job refreshes it if the drift changes, and "
        "closes it once main is back in sync.\n\n"
        "Its checks will not start on their own. Because the workflow's GITHUB_TOKEN opened this "
        "PR, GitHub holds its workflow runs until a maintainer approves them: open the PR and "
        "click \"Approve workflows to run\". Do it again after each bot refresh push, which "
        "creates a fresh set of runs that also wait. The PR cannot merge until the tests check "
        "has run.\n\n"
        "Do not commit to this branch: if a human commit lands on it the bot stands down and "
        "stops updating it. The \"Update branch\" button is fine. To let the bot take over "
        "again after a human commit, merge this PR or delete the branch.\n"
    )
