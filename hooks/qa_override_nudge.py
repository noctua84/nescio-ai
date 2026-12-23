#!/usr/bin/env python3
"""The "QA overrides were logged" reminder, run from the SessionStart hook.

`hooks/pr_qa_gate.py` lets a PR through without a reviewer verdict when its body
carries a ``QA-Override: <reason>`` line, and appends one JSON line to
``<store>/overrides.log`` (see `qa_verdict_store.append_override`). Nothing else
ever reads that log, so an override could become a silent habit. This module
prints the entries logged since the previous session, once.

**The watermark** is ``<store>/overrides.seen``: the byte offset into the log
that has already been surfaced. It only ever advances to the end of the last
*complete* line, so a line being appended while we read is picked up next time
rather than lost or half-parsed, and it is replaced atomically (tmp +
``os.replace``). An offset beyond the file's size means the log was truncated or
rotated, so it resets to 0 and the whole new log counts as unseen. Malformed
lines are skipped but still consumed.

`harvest_nudge.main()` calls `override_nudge()` and prints its result in
addition to the other reminders. The function never raises. A corrupt or
unreadable watermark is read as offset 0, so the logged overrides are repeated
once; every other failure degrades to ''. Stdlib only, plus the sibling
`qa_verdict_store`.
"""
from __future__ import annotations

import contextlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import qa_verdict_store as qvs  # noqa: E402

# Duplicated from harvest_nudge.NUDGE_SOURCES, not imported: harvest_nudge
# imports this module for main(), so importing back would be a cycle.
NUDGE_SOURCES = {"startup", "resume"}
MAX_LINES = 5
MAX_REASON = 200


def _read_offset(seen: Path) -> int:
    """The surfaced byte offset, or 0 when absent or unparseable.

    An unparseable value means "repeat from the start": the logged overrides
    are shown again once and the watermark is then rewritten.
    """
    try:
        return max(int(seen.read_text(encoding="utf-8").strip()), 0)
    except (OSError, ValueError):
        return 0


def _write_offset(seen: Path, offset: int) -> bool:
    """Atomically store ``offset``; False on failure."""
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=str(seen.parent), prefix=".tmp-", suffix=".seen")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(str(offset))
        os.replace(tmp, seen)
        return True
    except OSError:
        if tmp:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
        return False


def _when(ts: object) -> str:
    try:
        if isinstance(ts, bool) or not isinstance(ts, (int, float)):
            return str(ts)
        return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%MZ")
    except (OverflowError, OSError, ValueError):
        return str(ts)


def _line(entry: dict) -> str:
    reason = " ".join(str(entry.get("reason") or "no reason recorded").split())
    if len(reason) > MAX_REASON:
        reason = reason[: MAX_REASON - 1] + "…"
    return f"{_when(entry.get('ts'))} {entry.get('kind') or 'override'} — {reason}"


def _new_entries(log: Path, offset: int) -> tuple[list[dict], int]:
    """Entries after ``offset`` and the offset to store (end of last full line)."""
    size = log.stat().st_size
    if offset > size:
        offset = 0  # truncated or rotated
    with open(log, "rb") as fh:
        fh.seek(offset)
        data = fh.read()
    end = data.rfind(b"\n") + 1  # 0 when no complete line yet
    entries = []
    for raw in data[:end].splitlines():
        try:
            entry = json.loads(raw.decode("utf-8"))
        except ValueError:
            continue
        if isinstance(entry, dict):
            entries.append(entry)
    return entries, offset + end


def override_nudge(event: dict) -> str:
    """Return the new-overrides block for this session, or '' to stay silent."""
    try:
        if event.get("source") not in NUDGE_SOURCES:
            return ""
        cwd = str(event.get("cwd") or os.getcwd())
        store = qvs.store_dir(cwd)
        if store is None:
            return ""
        log, seen = store / "overrides.log", store / "overrides.seen"
        if not log.is_file():
            return ""
        old_offset = _read_offset(seen)
        entries, new_offset = _new_entries(log, old_offset)
        if new_offset != old_offset:
            _write_offset(seen, new_offset)  # still show the block if this fails
        if not entries:
            return ""
        repo = next((str(e["repo"]) for e in reversed(entries) if e.get("repo")), cwd)
        shown = entries[-MAX_LINES:]
        lines = [f"{len(entries)} QA override(s) logged since last session in {repo}"]
        lines += [_line(e) for e in shown]
        if len(entries) > len(shown):
            lines.append(f"(+{len(entries) - len(shown)} older)")
        lines.append("The PRs went out without a reviewer verdict — consider "
                     "running the reviewer on them now.")
        return "\n".join(lines)
    except Exception:
        return ""
