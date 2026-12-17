"""The harvest watermark protocol for the learning trail.

A trail's watermark (`<repo_key>.watermark`) records when it was last harvested;
records newer than it are un-harvested and protected from pruning. Split out of
`record_stop`, which re-exports these names for its consumers.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path


def watermark_path(trail_path: Path) -> Path:
    """The harvest-watermark file paired with a trail (``<repo_key>.watermark``)."""
    return trail_path.with_suffix(".watermark")


def read_watermark(path: Path) -> datetime | None:
    """Last-harvest timestamp for a trail, or None if never harvested / unreadable."""
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except (ValueError, TypeError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def write_watermark(path: Path, ts: datetime) -> None:
    """Atomically stamp the harvest watermark (temp write + ``os.replace``)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # Per-process temp name so two racing writers never collide on a fixed name;
    # os.replace keeps the swap atomic.
    tmp = path.parent / (path.name + f".{os.getpid()}.tmp")
    tmp.write_text(ts.isoformat(), encoding="utf-8", newline="")
    os.replace(tmp, path)


def _is_unharvested(ts: str, watermark: datetime | None) -> bool:
    """True if a record is not yet harvested and must be protected from pruning.

    Un-harvested = ``ts`` strictly newer than the watermark. With no watermark
    (None) nothing has been harvested, so every parseable record is protected.
    An unparseable ``ts`` is never protected (returns False) so corrupt lines age out.
    """
    try:
        parsed = datetime.fromisoformat(ts)
    except (ValueError, TypeError):
        return False
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    if watermark is None:
        return True
    return parsed > watermark
