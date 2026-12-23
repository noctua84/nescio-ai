"""The TOML side of `gen_codex_agents.py`: `mapping.toml` in, agent files out.

The standard library reads TOML (`tomllib`) but cannot write it, and ADR 0001
rules out a dependency.

* `load_mapping` — reads and validates `harnesses/codex/mapping.toml`, compiles
  its `[[substitutions]]` into ordered regexes and reads its `[[rewrites]]`.
* `basic_string` — a one-line `"…"` string, every special character escaped.
* `multiline_string` — a charter body. A multi-line *literal* string (triple
  single quotes) when the text allows one, so backslashes and backticks read
  verbatim; otherwise a fully escaped multi-line basic string.
* `document` — header comments plus `key = value` lines, **read back with
  `tomllib` before it is returned**. A value that does not round-trip raises
  instead of being emitted.
"""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

TIERS = ("complex", "standard", "simple")
STAMP_KEYS = ("codex_cli_version", "doc_url", "date_verified", "note")
# Any spelling of the Claude config directory left in output: `.claude/`, a bare
# `~/.claude`, a Windows `.claude\`. `\b` stops at `.claudeignore`.
LEFTOVER_CLAUDE = re.compile(r"\.claude\b")
# A `.claude/` that follows a path character is somebody else's directory
# (`/home/u/.claude/`, `C:\u\.claude/`), not the one this crew maps.
_NOT_AFTER_PATH = r"(?<![\w.\-/\\])"
_HOME_PREFIXES = r"(?:~/|\$HOME/|\$\{HOME\}/)"
# Punctuation that closes a sentence or a parenthesis, not a path.
_TRAILING_PUNCTUATION = r"""(?<![.,;:!?)\]}'"])"""
_BARE_KEY_RE = re.compile(r"\A[A-Za-z0-9_-]+\Z")
_ESCAPES = {"\\": "\\\\", '"': '\\"', "\b": "\\b", "\t": "\\t", "\n": "\\n",
            "\f": "\\f", "\r": "\\r"}


@dataclass(frozen=True)
class Substitution:
    """One `[[substitutions]]` entry, compiled. `project` is the replacement for a
    bare `.claude/` (the project-level directory) when it differs from `replace`."""
    pattern: re.Pattern
    replace: str
    project: str | None = None


@dataclass(frozen=True)
class Rewrite:
    """One `[[rewrites]]` entry: an exact sentence swapped for its Codex-true form.
    `charter` is a functional name; None applies to every emitted charter."""
    source: str
    replace: str
    charter: str | None = None


class GenerationError(ValueError):
    """Input or config the generator refuses. The message names what to fix."""


class MissingMapping(GenerationError):
    """mapping.toml is absent: a derived instance, where harnesses/ is not synced."""


class TomlEmitError(ValueError):
    """A value cannot be emitted as TOML that reads back unchanged."""


def _is_control(ch: str) -> bool:
    return ord(ch) < 0x20 or ord(ch) == 0x7F


def _escape(text: str, *, keep_newlines: bool = False) -> str:
    out = []
    for ch in text:
        if keep_newlines and ch == "\n":
            out.append(ch)
        elif ch in _ESCAPES:
            out.append(_ESCAPES[ch])
        elif _is_control(ch):
            out.append(f"\\u{ord(ch):04X}")
        else:
            out.append(ch)
    return "".join(out)


def basic_string(text: str) -> str:
    """`text` as a one-line TOML basic string."""
    return '"' + _escape(text) + '"'


def _literal_safe(text: str) -> bool:
    # A literal string has no escapes at all: it cannot hold its own delimiter
    # or a control character other than tab and newline. A trailing quote would
    # sit against the closing delimiter, which TOML allows but is not worth
    # trusting to every reader.
    return ("'''" not in text and not text.endswith("'")
            and not any(_is_control(ch) and ch not in "\t\n" for ch in text))


def multiline_string(text: str) -> str:
    """`text` as a TOML multi-line string. The newline after the opening
    delimiter is trimmed by TOML, so the value is exactly `text`."""
    if _literal_safe(text):
        return "'''\n" + text + "'''"
    return '"""\n' + _escape(text, keep_newlines=True) + '"""'


def comment(text: str) -> str:
    """One `#` comment line. Refuses text that would break out of the comment."""
    if any(_is_control(ch) and ch != "\t" for ch in text):
        raise TomlEmitError(f"comment text holds a control character: {text!r}")
    return f"# {text}" if text else "#"


def document(header: list[str], values: list[tuple[str, str]]) -> str:
    """Header comments, a blank line, then one `key = "value"` line per pair.

    Values containing a newline are emitted as multi-line strings. The result is
    parsed back with `tomllib` and must equal `values` exactly.
    """
    lines = [comment(text) for text in header]
    if lines:
        lines.append("")
    for key, value in values:
        if not _BARE_KEY_RE.match(key):
            raise TomlEmitError(f"not a bare TOML key: {key!r}")
        if not isinstance(value, str):
            raise TomlEmitError(f"{key}: only string values are emitted, got {type(value).__name__}")
        rendered = multiline_string(value) if "\n" in value else basic_string(value)
        lines.append(f"{key} = {rendered}")
    text = "\n".join(lines) + "\n"
    try:
        parsed = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise TomlEmitError(f"emitted TOML does not parse: {exc}") from exc
    if parsed != dict(values) or len(parsed) != len(values):
        raise TomlEmitError("emitted TOML does not read back as the values given")
    return text


# --- reading mapping.toml ----------------------------------------------------

def _str_table(data: dict, key: str, path: Path) -> dict[str, str]:
    table = data.get(key)
    if not isinstance(table, dict):
        raise GenerationError(f"{path.name}: missing [{key}] table")
    for name, value in table.items():
        if not isinstance(value, str) or not value.strip():
            raise GenerationError(f"{path.name}: [{key}] {name} must be a non-empty string")
    return table


def load_mapping(path: Path) -> dict:
    """mapping.toml, validated. Raises MissingMapping when it is absent."""
    if not path.is_file():
        raise MissingMapping(str(path))
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise GenerationError(f"{path.name}: {exc}") from exc
    models = _str_table(data, "models", path)
    unknown = set(models) - set(TIERS)
    if unknown:
        raise GenerationError(f"{path.name}: [models] has unknown tier(s) {sorted(unknown)} "
                              f"(expected {TIERS})")
    emit_table = data.get("emit")
    emit = emit_table.get("agents") if isinstance(emit_table, dict) else None
    if (not isinstance(emit, list) or not emit
            or not all(isinstance(name, str) and name for name in emit)):
        raise GenerationError(f"{path.name}: [emit] agents must be a non-empty list of names")
    if len(set(emit)) != len(emit):
        raise GenerationError(f"{path.name}: [emit] agents lists a name twice")
    exclude = _str_table(data, "exclude", path)
    both = set(emit) & set(exclude)
    if both:
        raise GenerationError(f"{path.name}: {sorted(both)} in both [emit] and [exclude]")
    stamp = data.get("verified_against")
    if not isinstance(stamp, dict) or not all(str(stamp.get(k, "")).strip() for k in STAMP_KEYS):
        raise GenerationError(f"{path.name}: [verified_against] must set every one of "
                              f"{', '.join(STAMP_KEYS)} — the provenance stamp is required")
    return {"models": models, "emit": emit, "exclude": exclude,
            "substitutions": _compile_substitutions(data.get("substitutions", []), path),
            "rewrites": _read_rewrites(data.get("rewrites", []), path),
            "stamp": {k: str(stamp[k]) for k in STAMP_KEYS}}


def _compile_substitutions(entries: object, path: Path) -> list[Substitution]:
    if not isinstance(entries, list):
        raise GenerationError(f"{path.name}: substitutions must be [[substitutions]] entries")
    compiled = []
    for number, entry in enumerate(entries, start=1):
        where = f"{path.name}: [[substitutions]] entry {number}"
        if not isinstance(entry, dict):
            raise GenerationError(f"{where}: not a table")
        claude_path = entry.get("path")
        if not isinstance(claude_path, str) or not claude_path.endswith("/"):
            raise GenerationError(f"{where}: `path` must be a string ending in `/`")
        given = [k for k in ("replace", "phrase") if isinstance(entry.get(k), str)]
        project = entry.get("project_replace")
        texts = [entry[k] for k in given] + ([project] if isinstance(project, str) else [])
        if (len(given) != 1 or any(LEFTOVER_CLAUDE.search(text) for text in texts)
                or (project is not None and (not isinstance(project, str) or given != ["replace"]))):
            raise GenerationError(f"{where}: set exactly one of `replace` / `phrase`, without "
                                  f"`.claude` in it; `project_replace` is a string and goes "
                                  f"with `replace`")
        target = r"\.claude/" + re.escape(claude_path)
        if given == ["replace"]:  # `home` tells `~/.claude/` from a project-level `.claude/`
            pattern = _NOT_AFTER_PATH + "(?P<home>" + _HOME_PREFIXES + ")?" + target
        else:  # the whole path, and its backticks when code-quoted, minus trailing punctuation
            bare = _NOT_AFTER_PATH + _HOME_PREFIXES + "?" + target + r"[^\s`]*"
            pattern = f"`{bare}`|{bare}{_TRAILING_PUNCTUATION}"
        compiled.append(Substitution(re.compile(pattern), entry[given[0]], project))
    return compiled


def _read_rewrites(entries: object, path: Path) -> list[Rewrite]:
    if not isinstance(entries, list):
        raise GenerationError(f"{path.name}: rewrites must be [[rewrites]] entries")
    rewrites = []
    for number, entry in enumerate(entries, start=1):
        where = f"{path.name}: [[rewrites]] entry {number}"
        entry = entry if isinstance(entry, dict) else {}
        source, replace, charter = entry.get("source"), entry.get("replace"), entry.get("charter")
        if not isinstance(source, str) or not source:
            raise GenerationError(f"{where}: `source` must be the exact sentence to replace")
        if not isinstance(replace, str) or LEFTOVER_CLAUDE.search(replace):
            raise GenerationError(f"{where}: `replace` must be a string (empty drops the "
                                  f"sentence), without `.claude` in it")
        if charter is not None and (not isinstance(charter, str) or not charter):
            raise GenerationError(f"{where}: `charter` must be a charter name when given")
        rewrites.append(Rewrite(source, replace, charter))
    return rewrites
