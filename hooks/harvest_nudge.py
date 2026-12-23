#!/usr/bin/env python3
"""SessionStart hook: nudge to harvest, surface a harvest left unstamped, flag a
fired ADR 0002 memory-revisit trigger, and say when a dream is due.

Five reminders. The first two are priority-ordered against each other; the
third to fifth are independent subjects, each printed *in addition* to
whichever of the first two fires, never instead:

1. **An unfinished harvest.** `scripts/mark_harvested.py` drops a
   ``.harvest-pending-<repo_key>`` marker when it refuses to stamp a watermark (a
   missing or invalid read manifest) or when a stamp fails part-way. That refusal
   happens at the very end of a harvest, after notes and ledger are already
   written, and it returns 0 so as not to strand the flow — which means nothing
   else would ever mention it again. This takes priority over the ordinary count
   nudge: records piling up is routine, a harvest that half-landed is not. The
   marker is keyed **per repo**, so another repo's unfinished harvest can neither
   suppress this repo's count nudge nor be erased by this repo's next stamp.
2. **Un-harvested records.** Reads the current repo's learning-trail and its
   harvest watermark; if the count of records newer than the watermark meets a
   threshold, prints a one-line reminder.
3. **A fired (or near-fired) ADR 0002 memory trigger.** Implemented in
   `memory_trigger_nudge.py`, which shells out to `scripts/check_memory_
   triggers.py`; this hook only calls it from `main()`.
4. **A dream due for this repo.** Implemented in `dream_nudge.py`.
5. **QA overrides logged since the last session.** Implemented in
   `qa_override_nudge.py`: surfaces PRs opened with a logged `QA-Override:`
   line since the previous session.

The irony is deliberate: the machine-global stamping bug was invisible precisely
because it silenced this hook (a spurious watermark zeroes every count), so this
hook is now also what catches a stamp that did not happen.

Output goes to stdout, which Claude Code injects as session context. Fires only
on ``startup``/``resume``; silent on ``clear``/``compact``. Exits 0 always, and
every failure — unreadable or malformed marker, missing trigger script, a
trigger-check timeout, malformed trigger JSON — degrades to silence on that one
reminder rather than raising or suppressing the others.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import record_stop as rs  # noqa: E402
from dream_nudge import dream_nudge  # noqa: E402
from memory_trigger_nudge import trigger_nudge  # noqa: E402
from qa_override_nudge import override_nudge  # noqa: E402

try:
    NUDGE_THRESHOLD = int(os.environ.get("CLAUDE_HARVEST_NUDGE_THRESHOLD", "20"))
except ValueError:
    # A bad/empty env value must never crash the SessionStart hook at import.
    NUDGE_THRESHOLD = 20
NUDGE_SOURCES = {"startup", "resume"}

# Written by scripts/mark_harvested.py when it refuses to stamp. Kept in sync
# with its PENDING_PREFIX/pending_name by duplication, not by import: this hook
# must not depend on scripts/ being importable. tests/test_harvest_nudge.py pins
# the prefix *and* the derivation against mark_harvested's so a rename on either
# side cannot silently orphan the marker.
PENDING_PREFIX = ".harvest-pending-"


def pending_name(repo_root_path: str) -> str:
    """Marker filename for one repository — see mark_harvested.pending_name.

    Takes the **repository** root, not the worktree root, matching the writer.
    """
    return PENDING_PREFIX + rs.repo_key(repo_root_path)


def pending_message(repo_root_path: str) -> str:
    """Reminder about *this repo's* unstamped harvest, or '' when there is none.

    Scoped to ``repo_root_path``: a marker left by some other repo on this machine
    is none of this session's business, and must not displace the count nudge the
    current repo would otherwise have got.

    Best-effort by design: a missing marker, an unreadable one, or one whose JSON
    is malformed all return '' so the caller falls through to the ordinary count
    nudge. A broken marker must never cost the operator the reminder they would
    otherwise have got.
    """
    try:
        path = rs.trail_dir() / pending_name(repo_root_path)
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return ""
        reason = str(data.get("reason") or "no reason recorded")
        read = data.get("read")
        where = f" Read manifest: {read}" if read else " No read manifest was given."
        return (
            f"A previous /harvest-memory finished WITHOUT stamping its harvest "
            f"watermark: {reason}.{where} Those records are still un-harvested and "
            f"protected from pruning. Re-run scripts/mark_harvested.py with a valid "
            f"--read manifest, or re-run /harvest-memory."
        )
    except Exception:
        return ""


def count_unharvested(trail_path: Path, watermark, *, limit=None) -> int:
    """Number of parseable trail records newer than the watermark (0 if unreadable).

    When ``limit`` is set, counting short-circuits: as soon as the running count
    reaches ``limit`` the scan stops and returns ``limit``, so a huge trail is
    never fully parsed just to confirm the nudge threshold is met.
    """
    try:
        lines = trail_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return 0
    n = 0
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if rs._is_unharvested(str(rec.get("ts", "")), watermark):
            n += 1
            if limit is not None and n >= limit:
                return limit
    return n


def nudge(event: dict) -> str:
    """Return the reminder string to emit, or '' to stay silent."""
    if event.get("source") not in NUDGE_SOURCES:
        return ""
    cwd = str(event.get("cwd") or os.getcwd())
    # One git_roots call serves both the marker name and the trail name — they are
    # the same repo identity, and the hook must stay cheap. Element [1] is the
    # *repository* root, not [0] (the worktree): this is the identity
    # `_trail_scope.current_repo_root` and `begin_harvest.py` use, so the nudge
    # and the harvest agree about which repo is being discussed. Keying on the
    # worktree made both halves wrong — a marker written in a worktree was
    # orphaned when that worktree was deleted, and a session started in a fresh
    # worktree counted only that worktree's near-empty trail, so the threshold
    # was unreachable in exactly the worktree-driven workflow this framework
    # mandates.
    root = rs.git_roots(cwd)[1]
    # This repo's unfinished harvest outranks "you have records": the first is a
    # job left half-done, the second is the normal accumulation it was meant to
    # clear. Another repo's marker is not consulted at all.
    pending = pending_message(root)
    if pending:
        return pending
    # KNOWN UNDERCOUNT: this reads only the repo's *canonical* trail, not the
    # aggregate across its worktree trails, so the count is a lower bound and a
    # repo whose recent work all happened in worktrees can stay below the
    # threshold. Closing that gap means sweeping the machine-global trail dir
    # (potentially hundreds of files on a well-used machine, with a possible `git`
    # subprocess per unattributable trail) inside a *synchronous* SessionStart
    # hook — a latency tax on every session start, paid for a reminder. Not worth
    # it: the nudge is a tripwire, `begin_harvest.py` does the accurate aggregate,
    # and the message already says "(N+)".
    trail = rs.trail_dir() / f"{rs.repo_key(root)}.jsonl"
    if not trail.exists():
        return ""
    watermark = rs.read_watermark(rs.watermark_path(trail))
    # Cap the scan at the threshold: an exact count isn't needed above it.
    count = count_unharvested(trail, watermark, limit=NUDGE_THRESHOLD)
    if count >= NUDGE_THRESHOLD:
        return (
            f"You have un-harvested learning-trail records ({count}+) for this "
            f"repo. Consider running /harvest-memory to distil them into memory/."
        )
    return ""


def main() -> int:
    try:
        # Issue #55, applied to a hook. This output interpolates
        # operator-controlled path strings (the manifest path recorded in the
        # marker) and hook stdout is a pipe, which on Windows takes the ANSI
        # codepage — so a manifest path outside cp1252 raises UnicodeEncodeError.
        # The blanket handler below would turn that into silence: rc 0, nothing
        # printed, and because the marker persists it would fail identically
        # every session. The reminder for the exact failure this hook exists to
        # catch would be lost permanently and invisibly.
        try:
            sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass
        raw = sys.stdin.read()
        event = json.loads(raw)
        if not isinstance(event, dict):
            return 0
        msg = nudge(event)
        if msg:
            print(msg)
        # A different subject from the two reminders above (see trigger_nudge's
        # docstring): printed in addition, never in place of them.
        trig = trigger_nudge(event)
        if trig:
            print(trig)
        # Also independent, and last: the least urgent of the four.
        dream = dream_nudge(event)
        if dream:
            print(dream)
        # Another independent subject: QA overrides logged by the PR gate.
        override = override_nudge(event)
        if override:
            print(override)
    except Exception:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
