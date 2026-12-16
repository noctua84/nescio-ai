"""Reading a charter for `gen_codex_agents.py`: the frontmatter fields it uses, and the body.

`agents/*.md` is Claude Code's format and the single source; nothing here writes to it.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from _codex_toml import GenerationError

# Keys that may be a YAML list; each is flattened to one comma-separated string.
LIST_KEYS = ("disallowedTools",)
DEFAULT_KEYS = ("name", "description", "model", "tools") + LIST_KEYS


@dataclass(frozen=True)
class Charter:
    path: Path
    fields: dict[str, str]
    body: str
    body_line: int  # source line number of the body's first line


def _scalar(raw: str, where: str) -> str:
    """A one-line YAML scalar: double-quoted, single-quoted or plain."""
    if raw.startswith('"'):
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise GenerationError(f"{where}: cannot read double-quoted value ({exc})") from exc
        if not isinstance(value, str):
            raise GenerationError(f"{where}: not a string")
        return value
    if raw.startswith("'"):
        if len(raw) < 2 or not raw.endswith("'"):
            raise GenerationError(f"{where}: unterminated single-quoted value")
        return raw[1:-1].replace("''", "'")
    if raw[:1] in ("|", ">", "[", "{"):
        raise GenerationError(f"{where}: only one-line scalar values are supported here")
    return raw.split(" #", 1)[0].rstrip()


def _split_top(text: str) -> list[str]:
    """`text` split at commas outside parentheses and quotes, each part stripped."""
    parts, depth, quote, current = [], 0, "", []
    for ch in text:
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch in "()":
            depth = max(0, depth + (1 if ch == "(" else -1))
        elif ch == "," and depth == 0:
            parts.append("".join(current).strip())
            current = []
            continue
        current.append(ch)
    parts.append("".join(current).strip())
    return [part for part in parts if part]


def parse_charter(path: Path, used: tuple[str, ...] = DEFAULT_KEYS) -> Charter:
    """Frontmatter fields named in `used`, plus the body.

    Comment lines, blank lines and keys the generator does not use (`effort`,
    `autoCompactWindow`, ...) are tolerated, including indented continuation
    lines under an unused key. A used key must be a one-line scalar, except the
    `LIST_KEYS`, which may also be `[a, b]` or a `- item` block.
    """
    text = path.read_text(encoding="utf-8").removeprefix("﻿").replace("\r\n", "\n")
    lines = text.split("\n")
    if lines[0] != "---" or "---" not in lines[1:]:
        raise GenerationError(f"agents/{path.name}: no `---` frontmatter block")
    close = lines.index("---", 1)
    fields: dict[str, str] = {}
    items: dict[str, list[str]] = {}
    current = None
    for number, line in enumerate(lines[1:close], start=2):
        where = f"agents/{path.name} line {number}"
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0] in " \t":
            if current in used and current in LIST_KEYS and line.strip().startswith("-"):
                items.setdefault(current, []).append(_scalar(line.strip()[1:].strip(), where))
            elif current in used:
                raise GenerationError(f"{where}: `{current}` must be a one-line value")
            continue
        key, sep, value = line.partition(":")
        if not sep or not key.strip() or key != key.strip():
            raise GenerationError(f"{where}: cannot read frontmatter line {line!r}")
        current = key
        if key not in used:
            continue
        value = value.strip()
        if key in LIST_KEYS and value.startswith("[") and value.endswith("]"):
            items.setdefault(key, []).extend(_scalar(i, where) for i in _split_top(value[1:-1]))
        elif value or key not in LIST_KEYS:
            fields[key] = _scalar(value, where)
    for key, values in items.items():
        fields.setdefault(key, ", ".join(values))
    first = close + 1  # index of the body's first non-blank line
    while first < len(lines) and not lines[first].strip():
        first += 1
    return Charter(path, fields, "\n".join(lines[first:]).rstrip("\n") + "\n", first + 1)
