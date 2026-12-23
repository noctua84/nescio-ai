#!/usr/bin/env python3
"""Open, update, or close a "CI is red on main" issue from a workflow run's results.

`main` sat red for three days and nobody noticed: the jobs that fail there
(`docs-tests`, `roadmap`, the Codex mirror drift check) are deliberately not
merge gates, so a red run on `main` blocks nobody and notifies nobody who is not
already watching Actions. This script is the notification. The `main-health` job
in `.github/workflows/tests.yml` runs it with `if: always()` after every other
job on `main`, and it keeps exactly one open issue labelled `ci: main red`.

**It reports; it never blocks.** ADR 0008's "reported, not stopped" still holds.
It writes only that one issue (and, once, the label).

What counts as red, the hidden marker, the create / comment / close / noop
decision, and the issue text live in `ci_main_health_protocol.py`. This file does
the `gh` I/O and is the entry point; the tests reach the protocol names through it.

**Only `failure` is a failure.** `cancelled` and `skipped` are not. A run in which
nothing failed but something was cancelled is *inconclusive*: it neither opens an
issue nor closes one. If something else failed, a cancelled job keeps the state
the open issue last reported for it (`carry_cancelled`), so it cannot flap.

**Stale runs write nothing.** On a `push`, if `SHA` is no longer the tip of main
(`gh api repos/<repo>/commits/main`), a newer run reports instead: this one logs a
notice and exits 0, so a slow red run cannot re-open an issue a newer green run
closed. If the tip cannot be read it reports anyway. Schedule and dispatch skip
the check. The job's `concurrency` group serialises runs.

**Assignee.** On a `push` by a human (`ACTOR` does not end in `[bot]`), that human
is assigned when the issue is created, and added on any later red run (failing set
changed or not) if not yet an assignee. Schedule, dispatch and bot pushes assign
nobody. Assignment is best-effort: if GitHub refuses it, the create is retried
once without `--assignee` (a failed `--add-assignee` is skipped), with a warning
on stderr. Only a failed create, comment or close exits 1.

**Exit codes.**

  0  reported (including "nothing to do")
  1  a `gh` call failed, or `gh` could not be run — the reporter itself goes red
  2  the inputs were unusable (missing env var, malformed `NEEDS_JSON`)

**Privacy.** This repo is public and so are its CI logs. Nothing here echoes an
issue body or comment: `gh` output is captured, parsed, and discarded, and the
only things printed are the action taken and the issue number. `gh issue list`
asks for `number,createdAt` only. Do not widen that "just to debug".

This file ships downstream via `FRAMEWORK_PATHS`; `.github/` does not (harmless).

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

from ci_main_health_protocol import (  # noqa: F401
    BOT_LOGINS,
    CLOSE,
    COMMENT,
    CREATE,
    LABEL,
    LABEL_COLOR,
    LABEL_DESCRIPTION,
    MIRROR_BRANCH,
    NOOP,
    TITLE,
    InputError,
    assignee_for,
    carry_cancelled,
    decide,
    format_marker,
    is_stale_push,
    latest_marker,
    parse_marker,
    parse_needs,
    pick_oldest,
    render_change_comment,
    render_create_body,
    render_green_comment,
    _BARE_REF_RE,
    _JOB_NAME_RE,
    _LOGIN_RE,
    _MARKER_RE,
    _checked,
    _facts,
)


EXIT_OK = 0
EXIT_GH_ERROR = 1
EXIT_BAD_INPUT = 2

# Every `gh` call is bounded so this can never hang a CI job.
GH_TIMEOUT = 60

# An event name ends up in an argv, so it is validated rather than trusted.
_EVENT_RE = re.compile(r"^[a-z_]+$")


# The runner contract: `run(args) -> CompletedProcess[str]`, `args` excluding the
# leading `gh`. Tests inject a fake; production uses `run_gh`.
GhRunner = Callable[[list[str]], "subprocess.CompletedProcess[str]"]


class GhError(Exception):
    """A `gh` call failed or could not be made. The message is safe to print."""


def run_gh(args: list[str]) -> subprocess.CompletedProcess[str]:
    """Run `gh <args>`, capturing text. Does not raise on a non-zero exit.

    The single subprocess seam. A missing binary raises `OSError` and a hang
    `subprocess.TimeoutExpired`; `_gh`, the only caller, translates both.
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

    The jq projection flattens each comment to `{author, body}`; the result stays
    in this process and none of it is printed.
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
    first = rows[0] if isinstance(rows, list) and rows else None
    url = first.get("url") if isinstance(first, dict) else None
    return url if isinstance(url, str) and url.startswith("https://") else None


def main_tip(run: GhRunner, repo: str) -> str:
    """The sha at the tip of main right now."""
    return _gh(run, ["api", f"repos/{repo}/commits/main", "--jq", ".sha"]).strip()


def _warn(message: str) -> None:
    print(f"ci-main-health: warning: {message}", file=sys.stderr)


def _add_assignee(
    run: GhRunner, repo: str, number: int, who: str | None, assignees: list[str]
) -> None:
    """Best-effort `--add-assignee`; a refusal only warns. The report is what matters."""
    if not who or who in assignees:
        return
    try:
        _gh(run, ["issue", "edit", str(number), "--repo", repo, "--add-assignee", who])
    except GhError as exc:
        _warn(f"could not assign {who}: {exc}")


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


def report(failing: list[str], cancelled: list[str], ctx: Run, run: GhRunner) -> str:
    """Carry out whatever `decide` calls for; return a one-line description.

    No failures but some cancelled jobs is inconclusive: nothing is done at all.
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
        failing = carry_cancelled(failing, cancelled, previous)

    action = decide(failing, number, previous)
    who = assignee_for(ctx.event, ctx.actor)

    if action == NOOP:
        if failing:  # an open issue already reports this set; still note a new human
            _add_assignee(run, ctx.repo, number, who, assignees)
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

    try:
        mirror_pr = find_mirror_pr(run, ctx.repo)
    except GhError as exc:
        _warn(f"could not look up the Codex mirror PR; reporting without it: {exc}")
        mirror_pr = None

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
                _warn(f"could not assign {who}: {exc}")
                url = _gh(run, args).strip()
        else:
            url = _gh(run, args).strip()
        return f"created issue: {url}"

    # COMMENT
    _gh(run, ["issue", "comment", str(number), "--repo", ctx.repo,
              "--body", render_change_comment(failing, ctx.sha, ctx.event, ctx.run_url, mirror_pr)])
    _add_assignee(run, ctx.repo, number, who, assignees)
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
    if not re.fullmatch(r"[0-9a-f]{40}", environ["SHA"], re.IGNORECASE):
        raise InputError("SHA must be a hex commit sha")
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
    del argv  # no flags; everything arrives by env.
    # gh's own stderr text may not be ASCII; an encode error would hide the failure.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass

    try:
        needs_json, ctx = _context(os.environ if environ is None else environ)
        failing, cancelled = parse_needs(needs_json)
        tip = None  # stale-run guard; best-effort, see the module docstring
        if ctx.event == "push":
            try:
                tip = main_tip(run, ctx.repo)
            except GhError as exc:
                _warn(f"could not read the tip of main; reporting anyway: {exc}")
        if is_stale_push(ctx.event, ctx.sha, tip):
            print(f"ci-main-health: notice: {ctx.sha[:7]} is no longer the tip of "
                  f"main ({str(tip)[:7]}); a newer run reports, so this one writes nothing")
            return EXIT_OK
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
