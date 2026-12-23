"""The main-health issue protocol: what counts as red, the marker, the decision, and the issue text.

This module has one reason to change: the issue protocol. What counts as a
failing job, the hidden marker and how it is read back, the create / comment /
close / noop decision, and the wording of the issue and its comments all change
here and nowhere else. It is pure: no subprocess, no `gh`, no environment, no
printing. It returns values and raises `InputError` on bad input.
`ci_main_health.py` is the entry point. It does the `gh` I/O and calls into this
module; this module never imports it.

Only `failure` counts as failing: `cancelled` and `skipped` do not (see
`parse_needs`). One refinement: a job that was cancelled in a run where
something else failed keeps whatever the open issue last reported for it
(`carry_cancelled`). Without that, a cancelled job drops out of the failing set,
the set "changes", the issue gets a comment, and the next run (job back, failing
again) comments once more: a flap. A run with no failure at all and some job
cancelled is inconclusive and never reaches `decide`.

What it does, given the set of failing jobs F and the oldest open labelled issue:

  F non-empty, no open issue               -> create the issue
  F non-empty, open issue, F differs from
    the failing set last reported          -> comment (and assign a new human actor)
  F non-empty, open issue, same set        -> noop; a still-red main is not news
  F empty, open issue                      -> comment "green again" and close it
  F empty, no open issue                   -> noop

**"The failing set last reported" lives in the issue itself.** Every body and every
bot comment carries a hidden marker, `<!-- ci-main-health: failing=a,b -->`. The
most recent marker on a bot comment (else the one in the body) is the previous set.
No file, cache, or artifact carries state between runs, so the check cannot drift
from what a human reading the issue sees. Only comments authored by the Actions
bot are read: this repo is public, and a marker pasted into a human comment must
not be able to silence the reporter.

**No bare `#N`, ever.** release-please turns a `#N` in generated text into a
closing reference, and an automated issue must not close anything. Every body is
checked for the pattern before it is sent; link by URL instead.
"""

from __future__ import annotations

import json
import re


LABEL = "ci: main red"
LABEL_COLOR = "B60205"
LABEL_DESCRIPTION = "Opened and closed automatically by the main-health CI job"
TITLE = "CI is red on main"

# The branch the `codex-mirror` job pushes its regeneration PR from. When a PR
# from it is open, the issue links it: the fix for the commonest red is already
# written and only needs merging.
MIRROR_BRANCH = "bot/codex-mirror-refresh"

# Who counts as "the bot" when reading comments. `gh` reports the Actions bot's
# login without the `[bot]` suffix in some views and with it in others.
BOT_LOGINS = frozenset({"github-actions", "github-actions[bot]", "app/github-actions"})


# Actions: the four decide() can return.
CREATE = "create"
COMMENT = "comment"
CLOSE = "close"
NOOP = "noop"


# `<!-- ci-main-health: failing=a,b -->`. The list may be empty (a "green again"
# comment records `failing=`), which is how a reopened issue is told apart from
# one that has no marker at all.
_MARKER_RE = re.compile(r"<!--\s*ci-main-health:\s*failing=([\w.,-]*)\s*-->")

# Job ids are `[A-Za-z0-9_-]`; this filter exists so a hostile `needs` blob
# cannot smuggle markdown or a `#N` into a body.
_JOB_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")

# A GitHub login ends up in a body or an argv, so it is validated rather than trusted.
_LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")


# A full commit sha, as `gh api .../commits/main --jq .sha` prints it.
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


# A `#` followed by digits, not preceded by a word character or `/` (so a URL
# fragment or an anchor does not trip it).
_BARE_REF_RE = re.compile(r"(?<![\w/])#\d+")


class InputError(Exception):
    """The env this script was given is unusable. The message is safe to print."""


# ── pure functions ─────────────────────────────────────────────────────────


def parse_needs(needs_json: str) -> tuple[list[str], list[str]]:
    """Split `toJSON(needs)` into `(failing, cancelled)` job names, each sorted.

    `needs_json` is an object keyed by job id, each value carrying a `result` of
    `success`, `failure`, `cancelled` or `skipped`. Only `failure` is failing.
    A malformed blob, a non-object, or a job entry without a string `result`
    raises `InputError`: guessing "all green" from garbage would close a real
    issue.
    """
    try:
        needs = json.loads(needs_json)
    except (TypeError, json.JSONDecodeError) as exc:
        raise InputError(f"NEEDS_JSON is not valid JSON: {exc}") from None
    if not isinstance(needs, dict):
        raise InputError("NEEDS_JSON must be a JSON object keyed by job id")

    failing: list[str] = []
    cancelled: list[str] = []
    for name, entry in needs.items():
        result = entry.get("result") if isinstance(entry, dict) else None
        if not isinstance(result, str):
            raise InputError(f"NEEDS_JSON entry {name!r} has no string `result`")
        if not _JOB_NAME_RE.match(name):
            raise InputError(f"NEEDS_JSON has an unexpected job id: {name!r}")
        if result == "failure":
            failing.append(name)
        elif result == "cancelled":
            cancelled.append(name)
    return sorted(failing), sorted(cancelled)


def carry_cancelled(
    failing: list[str], cancelled: list[str], previous_set: frozenset[str] | None
) -> list[str]:
    """`failing` plus the cancelled jobs the open issue already reported, sorted.

    A cancelled job proves nothing either way, so its last-reported state stands:
    `failing | (previous_set & cancelled)`. With no previous set (no open issue,
    or an issue without a marker) there is nothing to carry and `failing` is
    returned unchanged.
    """
    if previous_set is None:
        return list(failing)
    return sorted(set(failing) | (previous_set & set(cancelled)))


def format_marker(failing: list[str] | frozenset[str]) -> str:
    """The hidden marker for a failing set; empty for "green"."""
    return f"<!-- ci-main-health: failing={','.join(sorted(failing))} -->"


def parse_marker(text: str) -> frozenset[str] | None:
    """The failing set named by the last marker in `text`, or None if it has none."""
    matches = _MARKER_RE.findall(text or "")
    if not matches:
        return None
    return frozenset(name for name in matches[-1].split(",") if name)


def latest_marker(body: str, comments: list[dict]) -> frozenset[str] | None:
    """The failing set last reported on an issue.

    The most recent *bot* comment that carries a marker wins; failing that, the
    issue body's. `comments` are `{"author": login, "body": text}` in
    chronological order, as `fetch_issue` produces. Comments by anyone else are
    ignored on purpose — see the module docstring.
    """
    for comment in reversed(comments):
        if comment.get("author") not in BOT_LOGINS:
            continue
        marker = parse_marker(comment.get("body") or "")
        if marker is not None:
            return marker
    return parse_marker(body)


def decide(
    failing: list[str] | frozenset[str],
    open_issue: object | None,
    previous_set: frozenset[str] | None,
) -> str:
    """Which action the current results call for: create | comment | close | noop.

    `open_issue` is anything truthy-or-None standing for "an open `ci: main red`
    issue exists" (the reporter passes the issue number); `previous_set` is the
    failing set last reported on it, or None if it carries no marker. A missing
    marker never counts as "same": it comments, so an issue edited by hand is
    re-synchronised rather than left stale.
    """
    if failing:
        if open_issue is None:
            return CREATE
        if previous_set is not None and previous_set == frozenset(failing):
            return NOOP
        return COMMENT
    return CLOSE if open_issue is not None else NOOP


def pick_oldest(issues: list[dict]) -> dict | None:
    """The oldest of the open labelled issues, by `createdAt` then `number`."""
    if not issues:
        return None
    return min(issues, key=lambda i: (i.get("createdAt") or "", i.get("number") or 0))


def assignee_for(event: str, actor: str) -> str | None:
    """The login to assign: the actor of a human `push`, else nobody."""
    if event != "push" or not actor or actor.endswith("[bot]"):
        return None
    return actor if _LOGIN_RE.match(actor) else None


def is_stale_push(event: str, sha: str, tip: str | None) -> bool:
    """True when a `push` run is for a commit that is no longer the tip of main.

    A newer push has its own run, and that run reports on the newer state; a
    stale one must not write, or a slow red run could re-open an issue a newer
    green run just closed. Anything but a `push`, and any tip that is not a full
    sha (the lookup failed or returned noise), is "not stale": reporting twice
    beats not reporting.
    """
    if event != "push" or not tip or not _SHA_RE.match(tip):
        return False
    return tip != sha.lower()


def _checked(text: str) -> str:
    """Return `text`, or raise if it contains a bare `#N` (see module docstring)."""
    match = _BARE_REF_RE.search(text)
    if match:
        raise InputError(
            f"refusing to send text containing a bare issue reference {match.group(0)!r}"
        )
    return text


def _facts(
    failing: list[str], sha: str, event: str, run_url: str, mirror_pr: str | None
) -> str:
    jobs = ", ".join(f"`{name}`" for name in failing)
    lines = [
        f"Commit `{sha[:7]}` on main, event `{event}`.",
        "",
        f"Failing jobs: {jobs}",
        "",
        f"Run: {run_url}",
    ]
    if mirror_pr:
        lines += ["", f"A Codex mirror refresh PR is open and may fix this: {mirror_pr}"]
    return "\n".join(lines)


def render_create_body(
    failing: list[str], sha: str, event: str, run_url: str, mirror_pr: str | None
) -> str:
    """The body of a new issue: facts, a how-it-closes note, and the marker."""
    text = (
        "CI on `main` has a failing job. This issue is maintained by the "
        "`main-health` job; it comments when the failing set changes and closes "
        "itself when main is green again.\n\n"
        + _facts(failing, sha, event, run_url, mirror_pr)
        + "\n\n"
        + format_marker(failing)
    )
    return _checked(text)


def render_change_comment(
    failing: list[str], sha: str, event: str, run_url: str, mirror_pr: str | None
) -> str:
    """The comment posted when the failing set differs from the last one reported."""
    text = (
        "The set of failing jobs on main changed.\n\n"
        + _facts(failing, sha, event, run_url, mirror_pr)
        + "\n\n"
        + format_marker(failing)
    )
    return _checked(text)


def render_green_comment(run_url: str) -> str:
    """The closing comment. Records an empty set so a reopened issue is re-reported."""
    return _checked(f"Green again at {run_url}\n\n{format_marker([])}")
