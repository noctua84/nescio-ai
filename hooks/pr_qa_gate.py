#!/usr/bin/env python3
"""PreToolUse hook: no pull request leaves a session without a QA verdict.

Wired machine-wide on every Bash / PowerShell call and on the GitHub MCP
``create_pull_request`` tool. It denies a PR creation (``gh pr create``,
``gh api .../pulls`` as a POST, the MCP tool) unless the exact git tree it
proposes has a recorded reviewer verdict (``hooks/qa_verdict_store.py``), or the
delta is exempt prose, or the PR body carries a ``QA-Override:`` line.

Failure mode
------------

* **Not a PR creation** (the overwhelming case): ``pr_command_parse.is_candidate``
  is one regex search. Nothing else runs: no parse, no git, no subprocess.
* **Once a command is a candidate** (the prefilter matched a PR creation, decision D5):
  any parser failure, ``ParseError`` or not, fails closed. It becomes an ``unparsed``
  request, checked against the HEAD verdict of the session cwd: it allows only with a
  recorded PASS there or a valid override, and otherwise denies. It denies outright
  when the command also changes directory. A non-``ParseError`` exception adds a
  stderr note. Any later internal error also fails closed, because ``main`` exits 2,
  which blocks the call. A command word with an expansion that may run ``gh`` before
  PR words (``${x}gh pr create``, ``"$x"gh pr create``) is also an ``unparsed`` request.

Decisions (see ``.sisyphus/plans/post-build-qa.md``): D3 override first, D4
unresolvable head / missing git denies and a cwd outside a git repo allows (only
when git says so: a git error, timeout or missing cwd denies, and a command that
changes directory is never exempted this way),
D9 renames are never exempt, D12 exempt paths live in the store.

Contract: stdin is the hook-input JSON. To deny, print one ``hookSpecificOutput``
JSON object to stdout and exit 0. To allow, print nothing and exit 0. Stdlib only.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path

from pr_command_parse import (
    KIND_UNPARSED, ParseError, PrRequest, changes_directory, find_override, is_candidate,
    parse,
)
from qa_verdict_store import (
    _git, _rev, append_override, default_base, is_exempt, read_record, resolve_ref,
    locate_store, verify_integrity,
)
from shell_text import UNKNOWN_CWD

MIN_REASON = 15
_LOG_DEPTH = "20"
# A reason that opens with `<...>` documents the syntax (``<reason>``, ``<…>``, or the
# template's own ``<reason> is how you bypass...``); it is not a reason someone wrote.
_PLACEHOLDER = re.compile(r"<[^<>]*>")
_MARKUP = "`*_ \t"

_REMEDY = (
    "Run the reviewer (pyrrho) on this exact commit — that is the remedy (or fix "
    "the findings and re-review). Do not route around this gate via other tools "
    "(gh api, web UI, MCP). Only add a `QA-Override: <reason>` line to the PR body "
    "if the user explicitly asked for it in this conversation — quote their words "
    "in the reason."
)


# --- deny messages -----------------------------------------------------------
def _deny(why: str, *, tree: str | None = None, commit: str | None = None) -> str:
    where = f" (tree {tree}, commit {commit})" if tree and commit else ""
    return f"PR blocked by the QA gate{where}: {why}. {_REMEDY}"


def _short_reason(reason: str) -> str:
    return (f"PR blocked by the QA gate: the QA-Override reason is too short "
            f"({len(reason)} chars, need {MIN_REASON}+). Quote the user's own words "
            "in the reason.")


# --- override ----------------------------------------------------------------
def _is_placeholder(reason: str) -> bool:
    return _PLACEHOLDER.match(reason.strip(_MARKUP)) is not None


def _override(req: PrRequest) -> tuple[str | None, str | None]:
    """``(valid_reason, short_reason)``. Placeholders count as no override.

    Read only from what feeds the PR: the parsed ``--body`` value, the body file (and
    the MCP body), and the heredocs attached to the PR command. Never the raw command
    line, so a commit message or a ``bash -c`` string is not an override.
    """
    found = [r for r in (find_override(req.body_text), find_override(req.body_file_text),
                         find_override(req.heredoc_text))
             if r is not None and not _is_placeholder(r)]
    for reason in found:
        if len(reason) >= MIN_REASON:
            return reason, None
    return None, (found[0] if found else None)


# --- git facts ---------------------------------------------------------------
def _resolve_head(cwd: str, head: str | None) -> str | None:
    """Commit the PR head names. A bare branch keeps local-before-origin order;
    anything else (``origin/x``, ``refs/...``, a sha) goes through ``resolve_ref``."""
    if not head:
        return _rev(cwd, "HEAD")
    return (_rev(cwd, f"refs/heads/{head}") or _rev(cwd, f"refs/remotes/origin/{head}")
            or resolve_ref(cwd, head))


def _tree_of(cwd: str, sha: str) -> str | None:
    return _git(cwd, "rev-parse", "--verify", "--quiet", f"{sha}^{{tree}}") or None


def _changed(cwd: str, old: str, new: str) -> list[str] | None:
    """Paths changed between two commits (no rename detection, D9); None on failure."""
    out = _git(cwd, "diff", "--no-renames", "--name-only", "-z", old, new)
    return None if out is None else [p for p in out.split("\0") if p]


def _delta_exempt(cwd: str, old: str, new: str) -> bool:
    paths = _changed(cwd, old, new)
    return paths is not None and all(is_exempt(p) for p in paths)


def _pr_exempt(cwd: str, req: PrRequest, head_sha: str) -> bool:
    """True when the whole PR delta (merge-base to head) is exempt prose."""
    base = resolve_ref(cwd, req.base) if req.base else default_base(cwd)
    if not base:
        return False
    merge_base = _git(cwd, "merge-base", base, head_sha)
    return bool(merge_base) and _delta_exempt(cwd, merge_base, head_sha)


# --- verdicts ----------------------------------------------------------------
def _usable_record(store: Path, tree: str) -> tuple[dict | None, str | None]:
    """``(record, integrity_problem)``; the record is None when there is none."""
    rec = read_record(store, tree)
    return (rec, verify_integrity(rec)) if rec else (None, None)


def _apply(rec: dict, tree: str, commit: str, note: str = "") -> str | None:
    if rec["verdict"] == "FAIL":
        return _deny(f"the reviewer verdict{note} is FAIL; see the report {rec['report_path']}",
                     tree=tree, commit=commit)
    return None


def _report_only_verdict(cwd: str, store: Path, head_sha: str) -> tuple[dict, str] | None:
    """An earlier commit with a good record whose delta to head is exempt prose."""
    log = _git(cwd, "log", "-n", _LOG_DEPTH, "--format=%H %T", head_sha)
    for line in (log or "").splitlines()[1:]:  # the first line is head itself
        parts = line.split()
        if len(parts) != 2:
            continue
        rec, problem = _usable_record(store, parts[1])
        if rec and not problem and _delta_exempt(cwd, parts[0], head_sha):
            return rec, parts[0]
    return None


def _evaluate_head(req: PrRequest, store: Path) -> str | None:
    cwd = req.cwd
    head_sha = _resolve_head(cwd, req.head)
    if not head_sha:
        return _deny(f"cannot resolve the PR head {req.head or 'HEAD'!r} to a branch, "
                     "remote ref or commit, so there is nothing to look up a verdict for")
    if _pr_exempt(cwd, req, head_sha):
        return None
    tree = _tree_of(cwd, head_sha)
    if not tree:
        return _deny(f"cannot read the tree of {head_sha}", commit=head_sha)
    rec, problem = _usable_record(store, tree)
    if rec and problem:
        return _deny(f"the recorded verdict cannot be trusted: {problem}",
                     tree=tree, commit=head_sha)
    if rec:
        return _apply(rec, tree, head_sha)
    earlier = _report_only_verdict(cwd, store, head_sha)
    if earlier:
        return _apply(earlier[0], tree, head_sha, f" of {earlier[1]} (report-only delta)")
    return _deny("missing verdict: no reviewer verdict is recorded for this tree",
                 tree=tree, commit=head_sha)


def _log_override(cwd: str, store: Path, req: PrRequest, reason: str) -> None:
    append_override(store, {
        "repo": _git(cwd, "rev-parse", "--show-toplevel"),
        "head": _resolve_head(cwd, req.head),
        "kind": req.kind,
        "reason": reason,
    })


def _unknown_cwd_deny() -> str:
    return _deny("could not tell which repository this command runs in: it uses `cd`/"
                 "`pushd` forms the gate cannot follow (a variable, a glob, `cd -`, a bare "
                 "`cd`, `popd` with no `pushd`, `env -C`...) or ends in a folder that is "
                 "not a git repository (`gh -R` does not help). `cd` to a literal path "
                 "first, or run `gh` from the repo directory")


def _check(req: PrRequest) -> str | None:
    """Deny reason for one positively identified PR request, or None to allow."""
    reason, short = _override(req)
    if short is not None and not reason:
        return _short_reason(short)
    # A request the parser could not read (a runner string, a ParseError) that also
    # changes directory runs somewhere the session cwd does not name: treat it as unknown.
    unreadable_move = req.kind == KIND_UNPARSED and req.cwd_changed
    if req.cwd == UNKNOWN_CWD or unreadable_move:  # never hand the sentinel to git
        if reason:
            print("pr_qa_gate: override allowed but not logged: the working directory "
                  "could not be determined", file=sys.stderr)
            return None
        return _unknown_cwd_deny()
    have_git = shutil.which("git") is not None
    store, store_error = locate_store(req.cwd) if have_git else (None, None)
    if reason:  # D3: a valid override allows before any verdict is read
        if store is not None:
            _log_override(req.cwd, store, req, reason)
        elif store_error:
            print(f"pr_qa_gate: override allowed but not logged: {store_error}",
                  file=sys.stderr)
        return None
    if not have_git:
        return _deny("git was not found on PATH, so the verdict cannot be looked up")
    if store_error:  # D5: only a positive "not a git repository" may allow
        return _deny(f"could not determine whether {req.cwd} is a git repository: "
                     f"{store_error}; run the command from the repo or fix git")
    if store is None:
        if req.cwd_changed:  # the exemption is for commands that never change directory
            return _unknown_cwd_deny()
        print(f"pr_qa_gate: {req.cwd} is not in a git repo; not gating this PR",
              file=sys.stderr)
        return None
    return _evaluate_head(req, store)


# --- entry points ------------------------------------------------------------
def _raw_command(event: dict) -> str | None:
    tool_input = event.get("tool_input")
    cmd = tool_input.get("command") if isinstance(tool_input, dict) else None
    return cmd if isinstance(cmd, str) else None


def evaluate(event: dict) -> str | None:
    """Return a deny reason for this PreToolUse event, or None to stay silent."""
    if not is_candidate(event):
        return None  # the common path: nothing below this line may run
    try:
        reqs = parse(event)
    except Exception as exc:  # D5: a PR creation whose structure could not be read
        # ParseError is the expected case; any other parser failure is treated the same,
        # because the command already passed `is_candidate` (it mentions a PR creation).
        if not isinstance(exc, ParseError):
            print(f"pr_qa_gate: parser error on a PR candidate, failing closed: {exc!r}",
                  file=sys.stderr)
        cwd = event.get("cwd")
        reqs = [PrRequest(kind="unparsed", cwd=cwd if isinstance(cwd, str) and cwd
                          else os.getcwd(),
                          cwd_changed=changes_directory(_raw_command(event) or ""))]
    # From here a PR creation is positively identified: errors propagate (fail closed).
    for req in reqs:
        denied = _check(req)
        if denied:
            return denied
    return None


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        sys.stdin.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    except (AttributeError, ValueError):
        pass
    try:
        event = json.loads(sys.stdin.read())
        if not isinstance(event, dict):
            raise ValueError("hook input is not a JSON object")
        reason = evaluate(event)
        if reason:
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }}))
    except Exception as exc:
        print(f"pr_qa_gate: internal error, failing closed: {exc!r}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
