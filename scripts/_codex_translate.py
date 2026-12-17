"""The Claude-to-Codex text translation behind `gen_codex_agents.py`.

* `substitute` / `translate` — the `[[substitutions]]` pass over a charter, line by
  line, then the guard: any `.claude` spelling left over is an error naming the line.
* `apply_rewrites` — the `[[rewrites]]` pass: exact sentences that are false on Codex,
  swapped for a true one. A rewrite whose source is gone is reported, not fatal.
* `read_only_instruction` — the injected read-only note, from `tools:` and
  `disallowedTools:`.
* The injected notes: read-only, no orchestrator, and what `$NESCIO_HOME` is.
"""
from __future__ import annotations

from _codex_toml import LEFTOVER_CLAUDE, GenerationError, Rewrite, Substitution

READ_ONLY = "Read-only: you must not modify, create or delete any file."
READ_ONLY_REPORT = ("Read-only against existing files: you must not modify existing files; "
                    "the only file you may create is the report your charter describes.")
ORCHESTRATOR_NOTE = ("No orchestrator on Codex: where this charter refers to the orchestrator, "
                     "that is the user, who drives the crew directly and plays any crew member "
                     "this charter names that is not one of the Codex agents ({agents}).")
NESCIO_HOME = "$NESCIO_HOME"
NESCIO_HOME_NOTE = ("`$NESCIO_HOME` is an environment variable naming the Nescio checkout. "
                    "If it is unset, say so rather than concluding that a file is absent.")

EDIT_TOOLS = frozenset({"Edit", "MultiEdit"})


# --- substitution ------------------------------------------------------------

def substitute(text: str, substitutions: list[Substitution]) -> str:
    for sub in substitutions:
        def replacement(match, sub=sub):
            bare = sub.project is not None and not match.groupdict().get("home")
            return sub.project if bare else sub.replace
        text = sub.pattern.sub(replacement, text)
    return text


def translate(text: str, first_line: int, where: str, subs: list[Substitution]) -> str:
    """`text` with every substitution applied; a `.claude` left behind is an error."""
    out = []
    for offset, line in enumerate(text.split("\n")):
        new = substitute(line, subs)
        if LEFTOVER_CLAUDE.search(new):
            raise GenerationError(
                f"{where} line {first_line + offset}: unmapped `.claude` path — add a "
                f"[[substitutions]] entry to harnesses/codex/mapping.toml: {line.strip()}")
        out.append(new)
    return "\n".join(out)


def apply_rewrites(text: str, rewrites: list[Rewrite]) -> tuple[str, list[Rewrite]]:
    """`text` with each rewrite applied in order, and the rewrites whose source was absent."""
    missing = []
    for rewrite in rewrites:
        if rewrite.source in text:
            text = text.replace(rewrite.source, rewrite.replace)
        else:
            missing.append(rewrite)
    return text, missing


def rewrite_warning(rewrite: Rewrite, scope: str) -> str:
    return (f"[[rewrites]] source no longer appears in {scope} — the charter changed; update or "
            f"drop it in mapping.toml: {rewrite.source[:70]!r}")


# --- read-only ---------------------------------------------------------------

def tool_names(raw: str | None) -> set[str]:
    """Tool names in a `tools:` value. Commas inside parentheses belong to the tool
    (`Agent(explore, librarian)`), and a `(pattern)` suffix is not part of the name."""
    names, depth, current = set(), 0, []

    def flush():
        name = "".join(current).split("(")[0].strip()
        if name:
            names.add(name)
        current.clear()

    for ch in raw or "":
        depth += (ch == "(") - (ch == ")" and depth > 0)
        if ch == "," and depth == 0:
            flush()
        else:
            current.append(ch)
    flush()
    return names


def read_only_instruction(tools: str | None, disallowed: str | None = None) -> str | None:
    """The injected instruction for a charter that cannot edit files, or None.

    Editing is `Edit` or `MultiEdit`: granted by `tools:` (absent means every tool)
    and withdrawn by either in `disallowedTools:`. A charter that can still `Write`
    may create one file, its report.
    """
    allowed, denied = (tool_names(tools) if tools is not None else None), tool_names(disallowed)
    if (allowed is None or allowed & EDIT_TOOLS) and not denied & EDIT_TOOLS:
        return None
    can_write = (allowed is None or "Write" in allowed) and "Write" not in denied
    return READ_ONLY_REPORT if can_write else READ_ONLY
