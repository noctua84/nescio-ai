#!/usr/bin/env python3
"""Record a reviewer's QA verdict for the current git tree.

The reviewer agent writes a report under ``docs/reports/`` and then runs::

    python "$HOME/.claude/scripts/record_qa_verdict.py" --report <path> [--base <ref>]

from the audited checkout. The report's Commit, Tree and Verdict are checked
against ``HEAD``, ``HEAD^{tree}`` and the verdict derived from its findings; on
agreement an untracked record is written to ``<git-common-dir>/nescio-qa/<tree>.json``,
which ``hooks/pr_qa_gate.py`` reads before it lets a PR open.

Exit codes: 0 recorded; 1 fixable mismatch (the one-line reason says what to fix);
2 usage error (including a --base that resolves to nothing) or not a git repository.
Re-running on the same report is idempotent.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hooks"))

import qa_verdict_store as store  # noqa: E402

_GIT_TIMEOUT = 15
_SUMMARY_RE = re.compile(r"^\s*\**\s*Severity Summary\s*\**\s*:\s*\**\s*(.*?)\s*$",
                         re.IGNORECASE | re.MULTILINE)


class _GitError(Exception):
    pass


def _git(*args: str) -> str:
    """Run git in the current directory; raw stdout. Raises _GitError on failure."""
    try:
        proc = subprocess.run(
            ["git", *args], capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=_GIT_TIMEOUT, stdin=subprocess.DEVNULL, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise _GitError(f"git {' '.join(args)}: {exc}") from exc
    if proc.returncode != 0:
        raise _GitError(f"git {' '.join(args)}: {proc.stderr.strip() or proc.returncode}")
    return proc.stdout


def _fail(reason: str) -> int:
    print(f"FAIL: {reason}")
    return 1


def _dirty_paths() -> set[str]:
    """Paths with working-tree or index changes, including untracked files."""
    entries = _git("status", "--porcelain", "-z", "--untracked-files=all").split("\0")
    paths: set[str] = set()
    i = 0
    while i < len(entries):
        entry = entries[i]
        i += 1
        if len(entry) < 4:
            continue
        paths.add(entry[3:])
        if entry[0] in "RC" or entry[1] in "RC":  # the next entry is the origin path
            if i < len(entries) and entries[i]:
                paths.add(entries[i])
            i += 1
    return paths


def _changed_paths(base_sha: str) -> set[str]:
    merge_base = _git("merge-base", base_sha, "HEAD").strip()
    return {p for p in _git("diff", "--name-only", "-z", merge_base, "HEAD").split("\0") if p}


def _dirty_overlap(base: str | None) -> tuple[list[str], str]:
    """(non-exempt dirty paths that matter, a note on how base was resolved)."""
    dirty = sorted(p for p in _dirty_paths() if not store.is_exempt(p))
    if not dirty:
        return [], ""
    why = "no base branch resolved"
    if base:
        try:
            changed = _changed_paths(base)
            return [p for p in dirty if p in changed], ""
        except _GitError:
            why = "no merge-base with the base branch"
    return dirty, f" ({why}, so every non-exempt dirty path counts; pass --base <name>)"


def _print_table(findings: list[store.Finding]) -> None:
    print(f"Parsed {len(findings)} finding(s):")
    if findings:
        print(f"  {'severity':<9} {'confidence':<11} {'status':<10} title")
    for f in findings:
        print(f"  {f.severity:<9} {f.confidence:<11} {f.status:<10} {f.title}")


def _summary_warning(text: str, counts: dict[str, dict[str, int]]) -> str | None:
    m = _SUMMARY_RE.search("\n".join(store._visible_lines(text)))
    if not m:
        return None
    declared = {s.lower(): int(n) for n, s in re.findall(
        r"(\d+)\s*(critical|major|minor|info)\b", m.group(1), re.IGNORECASE)}
    actual = {s: sum(c.values()) for s, c in counts.items()}
    if all(declared.get(s, 0) == actual[s] for s in store.SEVERITIES):
        return None
    return (f"WARNING: Severity Summary {m.group(1)!r} does not match the findings "
            f"({', '.join(f'{actual[s]} {s}' for s in store.SEVERITIES)}, Fixed excluded); "
            "recording anyway.")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Record a QA verdict for the current git tree.")
    ap.add_argument("--report", required=True, help="path to the reviewer report (markdown)")
    ap.add_argument("--base", help="base: branch, origin/<branch>, full ref or sha "
                    "(default: the remote default branch)")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # titles may hold characters the console lacks
        stream.reconfigure(errors="replace")

    try:
        head = _git("rev-parse", "HEAD").strip()
        tree = _git("rev-parse", "HEAD^{tree}").strip()
    except _GitError as exc:
        print(f"error: not a usable git repository here: {exc}", file=sys.stderr)
        return 2
    store_path = store.store_dir(".")
    if store_path is None:
        print("error: cannot locate the git common dir", file=sys.stderr)
        return 2

    base_sha = None
    if args.base:
        base_sha = store.resolve_ref(".", args.base)
        if not base_sha:
            print(f"error: --base {args.base!r} does not resolve to a commit; pass a branch "
                  "(main), a remote branch (origin/main), a full ref or a sha, or omit "
                  "--base to use the remote default branch", file=sys.stderr)
            return 2

    report = Path(args.report).expanduser().resolve()
    try:
        text = report.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return _fail(f"cannot read report {report}: {exc}")

    try:
        findings = store.parse_findings(text)
    except store.ReportError as exc:
        return _fail(f"report is not parseable: {exc}")
    _print_table(findings)

    header = store.parse_report_header(text)
    derived = store.derive_verdict(findings)
    if header["commit"] != head:
        return _fail(f"report Commit {header['commit']!r} is not HEAD {head}; "
                     "set **Commit:** to the full HEAD sha")
    if header["tree"] != tree:
        return _fail(f"report Tree {header['tree']!r} is not HEAD^{{tree}} {tree}; "
                     "set **Tree:** to `git rev-parse HEAD^{tree}`")
    verdict = header["verdict"]
    if verdict not in store.VERDICTS:
        return _fail(f"report Verdict {verdict!r} is not one of {', '.join(store.VERDICTS)}; "
                     "a NONE verdict is not recorded")
    if verdict != derived:
        return _fail(f"report Verdict {verdict} differs from the verdict derived from its "
                     f"findings ({derived}); fix the verdict, not the findings")

    base = base_sha or store.default_base(".")
    try:
        overlap, note = _dirty_overlap(base)
    except _GitError as exc:
        print(f"error: cannot read git status: {exc}", file=sys.stderr)
        return 2
    if overlap:
        shown = ", ".join(overlap[:5]) + (f" (+{len(overlap) - 5} more)" if len(overlap) > 5 else "")
        return _fail(f"dirty: {shown} changed in the working tree after review; "
                     f"commit it and re-review the new tree{note}")

    counts = store.count(findings)
    warning = _summary_warning(text, counts)
    if warning:
        print(warning)
    blockers = store.unverified_blockers(findings)
    if blockers:
        print(f"WARNING: {blockers} Critical/Major finding(s) are UNVERIFIED — verdict is "
              "PASS_WITH_FINDINGS; resolve or confirm with the user.")

    record = {"schema": store.SCHEMA, "sha": head, "tree": tree, "verdict": verdict,
              "report_path": str(report), "counts": counts,
              "unverified_blockers": blockers,
              "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if store.write_record(store_path, record) is None:
        print(f"error: cannot write the record under {store_path}", file=sys.stderr)
        return 2
    print(f"recorded {verdict} for tree {tree} (commit {head})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
