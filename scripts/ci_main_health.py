#!/usr/bin/env python3
"""Open, update, or close a "CI is red on main" issue from a workflow run's results.

`main` sat red for three days and nobody noticed: the jobs that fail there
(`docs-tests`, `roadmap`, the Codex mirror drift check) are deliberately not
merge gates, so a red run on `main` blocks nobody and notifies nobody who is not
already watching Actions. This script is the notification. The `main-health` job
in `.github/workflows/tests.yml` runs it with `if: always()` after every other
job on `main`, and it keeps exactly one open issue labelled `ci: main red`.

**It reports; it never blocks.** ADR 0008's "reported, not stopped" still holds.
The only thing this script writes is that one issue (and, once, the label).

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

**Only `failure` is a failure.** `cancelled` and `skipped` are not. A run in which
nothing failed but something was cancelled is *inconclusive*: it neither opens an
issue nor closes one, because a cancelled job proves nothing about whether main
is healthy.

**Assignee.** On a `push` by a human (`ACTOR` does not end in `[bot]`), that human
is assigned when the issue is created, and added when a later red run with a new
failing set comes from a different human. Schedule, dispatch and bot pushes
assign nobody. Assignment is best-effort: if GitHub refuses it, the create is
retried once without `--assignee` (a failed `--add-assignee` is skipped), with a
warning on stderr. Only a failed create, comment or close exits 1.

**Exit codes.**

  0  reported (including "nothing to do")
  1  a `gh` call failed, or `gh` could not be run — the reporter itself goes red
  2  the inputs were unusable (missing env var, malformed `NEEDS_JSON`)

**Privacy.** This repo is public and so are its CI logs. Nothing here echoes an
issue body or comment: `gh` output is captured, parsed, and discarded, and the
only things printed are the action taken and the issue number. `gh issue list`
asks for `number,createdAt` and nothing else. Do not widen that "just to debug".

**No bare `#N`, ever.** release-please turns a `#N` in generated text into a
closing reference, and an automated issue must not close anything. Every body is
checked for the pattern before it is sent; link by URL instead.

This file ships downstream through `FRAMEWORK_PATHS` in `sync_from_upstream.py`,
as `check_roadmap_drift.py` does, but `.github/` does not — so a downstream
instance gets this script and none of the workflow that runs it. That is
harmless: it only does anything when something calls it with the env below.

Env: NEEDS_JSON (`${{ toJSON(needs) }}`), RUN_URL, SHA, EVENT_NAME, GITHUB_REPOSITORY,
and optionally ACTOR. `gh` itself reads GH_TOKEN.

Usage (CI):
    PYTHONPATH=scripts python scripts/ci_main_health.py
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass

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

EXIT_OK = 0
EXIT_GH_ERROR = 1
EXIT_BAD_INPUT = 2

# Every `gh` call is bounded so this can never hang a CI job.
GH_TIMEOUT = 60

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

# A GitHub login, and an event name: both end up in a body or an argv, so both
# are validated rather than trusted.
_LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_EVENT_RE = re.compile(r"^[a-z_]+$")

# A `#` followed by digits, not preceded by a word character or `/` (so a URL
# fragment or an anchor does not trip it).
_BARE_REF_RE = re.compile(r"(?<![\w/])#\d+")

# The runner contract: `run(args) -> CompletedProcess[str]`, where `args` excludes
# the leading `gh`. Tests inject a fake; production uses `run_gh`.
GhRunner = Callable[[list[str]], "subprocess.CompletedProcess[str]"]


class GhError(Exception):
    """A `gh` call failed or could not be made. The message is safe to print."""


class InputError(Exception):
    """The env this script was given is unusable. The message is safe to print."""


def run_gh(args: list[str]) -> subprocess.CompletedProcess[str]:
    """Run `gh <args>`, capturing text. Does not raise on a non-zero exit.

    The single subprocess seam: tests pass a fake `GhRunner` instead. A missing
    binary raises `OSError` and a hang raises `subprocess.TimeoutExpired`; both
    are translated by `_gh`, the only caller.
    """
    return subprocess.run(
        ["gh", *args], capture_output=True, text=True, timeout=GH_TIMEOUT
    )


def _gh(run: GhRunner, args: list[str]) -> str:
    """One `gh` call; return stdout, or raise `GhError` naming the failed verb."""
    verb = " ".join(args[:2])
    try:
        proc = run(args)
    except OSError:
        raise GhError(
            f"`gh {verb}` could not run: the GitHub CLI is not installed or not on PATH"
        ) from None
    except subprocess.TimeoutExpired:
        raise GhError(f"`gh {verb}` timed out after {GH_TIMEOUT}s") from None
    if proc.returncode != 0:
        detail = (proc.stderr.strip() or proc.stdout.strip() or "no detail").splitlines()[0]
        raise GhError(f"`gh {verb}` failed (exit {proc.returncode}): {detail}")
    return proc.stdout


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


# ── gh-backed steps ────────────────────────────────────────────────────────


def find_open_issue(run: GhRunner, repo: str) -> dict | None:
    """The oldest open issue carrying the label, or None. Projects `number,createdAt` only."""
    out = _gh(
        run,
        [
            "issue", "list", "--repo", repo, "--label", LABEL, "--state", "open",
            "--json", "number,createdAt", "--limit", "100",
        ],
    )
    try:
        rows = json.loads(out or "[]")
    except json.JSONDecodeError as exc:
        raise GhError(f"`gh issue list` returned malformed JSON: {exc}") from None
    if not isinstance(rows, list):
        raise GhError("`gh issue list` returned an unexpected shape")
    return pick_oldest(rows)


def fetch_issue(run: GhRunner, repo: str, number: int) -> tuple[str, list[dict], list[str]]:
    """`(body, comments, assignee_logins)` for one issue.

    The jq projection flattens each comment to `{author, body}` so nothing else
    about it (reactions, URLs, edit history) is parsed. The result stays in this
    process; none of it is printed.
    """
    out = _gh(
        run,
        [
            "issue", "view", str(number), "--repo", repo,
            "--json", "body,comments,assignees",
            "--jq",
            "{body: .body, "
            "comments: [.comments[] | {author: .author.login, body: .body}], "
            "assignees: [.assignees[].login]}",
        ],
    )
    try:
        data = json.loads(out)
    except json.JSONDecodeError as exc:
        raise GhError(f"`gh issue view` returned malformed JSON: {exc}") from None
    if not isinstance(data, dict):
        raise GhError("`gh issue view` returned an unexpected shape")
    return (
        data.get("body") or "",
        list(data.get("comments") or []),
        list(data.get("assignees") or []),
    )


def find_mirror_pr(run: GhRunner, repo: str) -> str | None:
    """The URL of the open Codex mirror refresh PR, or None."""
    out = _gh(
        run,
        [
            "pr", "list", "--repo", repo, "--head", MIRROR_BRANCH,
            "--state", "open", "--json", "url",
        ],
    )
    try:
        rows = json.loads(out or "[]")
    except json.JSONDecodeError as exc:
        raise GhError(f"`gh pr list` returned malformed JSON: {exc}") from None
    if isinstance(rows, list) and rows and isinstance(rows[0], dict):
        url = rows[0].get("url")
        return url if isinstance(url, str) and url.startswith("https://") else None
    return None


def ensure_label(run: GhRunner, repo: str) -> None:
    """Create the label if absent; `--force` makes the call idempotent."""
    _gh(
        run,
        [
            "label", "create", LABEL, "--repo", repo, "--color", LABEL_COLOR,
            "--description", LABEL_DESCRIPTION, "--force",
        ],
    )


@dataclass(frozen=True)
class Run:
    """What this workflow run is, as the report needs to describe it."""

    repo: str
    run_url: str
    sha: str
    event: str
    actor: str


def report(
    failing: list[str], cancelled: list[str], ctx: Run, run: GhRunner
) -> str:
    """Carry out whatever `decide` calls for; return a one-line description.

    A run with no failures but some cancelled jobs is inconclusive and does
    nothing at all (see the module docstring).
    """
    if not failing and cancelled:
        return (
            "inconclusive: no job failed but "
            f"{', '.join(cancelled)} was cancelled; leaving the issue as it is"
        )

    issue = find_open_issue(run, ctx.repo)
    number = issue.get("number") if issue else None
    previous: frozenset[str] | None = None
    assignees: list[str] = []
    if number is not None:
        body, comments, assignees = fetch_issue(run, ctx.repo, number)
        previous = latest_marker(body, comments)

    action = decide(failing, number, previous)
    who = assignee_for(ctx.event, ctx.actor)

    if action == NOOP:
        return "noop: " + (
            f"issue {number} already reports this failing set"
            if failing
            else "main is green and no issue is open"
        )

    if action == CLOSE:
        _gh(run, ["issue", "comment", str(number), "--repo", ctx.repo,
                  "--body", render_green_comment(ctx.run_url)])
        _gh(run, ["issue", "close", str(number), "--repo", ctx.repo])
        return f"closed issue {number}: main is green again"

    mirror_pr = find_mirror_pr(run, ctx.repo)

    if action == CREATE:
        ensure_label(run, ctx.repo)
        args = [
            "issue", "create", "--repo", ctx.repo, "--title", TITLE,
            "--label", LABEL,
            "--body", render_create_body(failing, ctx.sha, ctx.event, ctx.run_url, mirror_pr),
        ]
        if who:
            try:
                url = _gh(run, args + ["--assignee", who]).strip()
            except GhError as exc:
                # Assignment is a courtesy. GitHub refuses it when the actor is
                # not assignable here (an outside contributor, for one), and a
                # refused assignee must not cost the issue itself. Retry once
                # without it; a second failure is a real one and propagates.
                print(f"ci-main-health: warning: could not assign {who}: {exc}",
                      file=sys.stderr)
                url = _gh(run, args).strip()
        else:
            url = _gh(run, args).strip()
        return f"created issue: {url}"

    # COMMENT
    _gh(run, ["issue", "comment", str(number), "--repo", ctx.repo,
              "--body", render_change_comment(failing, ctx.sha, ctx.event, ctx.run_url, mirror_pr)])
    if who and who not in assignees:
        try:
            _gh(run, ["issue", "edit", str(number), "--repo", ctx.repo, "--add-assignee", who])
        except GhError as exc:
            # Best-effort, as on create: the comment above is the report.
            print(f"ci-main-health: warning: could not assign {who}: {exc}", file=sys.stderr)
    return f"commented on issue {number}: failing set changed"


def _context(environ: Mapping[str, str]) -> tuple[str, Run]:
    """Read and validate the env. Returns `(needs_json, Run)` or raises `InputError`."""
    missing = [
        k for k in ("NEEDS_JSON", "RUN_URL", "SHA", "EVENT_NAME", "GITHUB_REPOSITORY")
        if not environ.get(k)
    ]
    if missing:
        raise InputError(f"missing required environment: {', '.join(missing)}")
    run_url = environ["RUN_URL"]
    if not run_url.startswith("https://"):
        raise InputError("RUN_URL must be an https URL")
    event = environ["EVENT_NAME"]
    if not _EVENT_RE.match(event):
        raise InputError(f"unexpected EVENT_NAME: {event!r}")
    repo = environ["GITHUB_REPOSITORY"]
    if not re.match(r"^[\w.-]+/[\w.-]+$", repo):
        raise InputError(f"unexpected GITHUB_REPOSITORY: {repo!r}")
    return environ["NEEDS_JSON"], Run(
        repo=repo,
        run_url=run_url,
        sha=environ["SHA"],
        event=event,
        actor=environ.get("ACTOR", ""),
    )


def main(
    argv: list[str] | None = None,
    environ: Mapping[str, str] | None = None,
    run: GhRunner = run_gh,
) -> int:
    """Entry point. `environ` and `run` are injectable so tests need no real env or `gh`."""
    del argv  # no flags; everything arrives by env, as the workflow sets it.
    # stderr may carry gh's own text, which is not guaranteed to be ASCII, and a
    # UnicodeEncodeError while reporting a failure would hide the failure.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass

    try:
        needs_json, ctx = _context(os.environ if environ is None else environ)
        failing, cancelled = parse_needs(needs_json)
        print(f"ci-main-health: failing={failing or '-'} cancelled={cancelled or '-'}")
        print(f"ci-main-health: {report(failing, cancelled, ctx, run)}")
    except InputError as exc:
        print(f"ci-main-health: bad input: {exc}", file=sys.stderr)
        return EXIT_BAD_INPUT
    except GhError as exc:
        print(f"ci-main-health: could not report: {exc}", file=sys.stderr)
        return EXIT_GH_ERROR
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
