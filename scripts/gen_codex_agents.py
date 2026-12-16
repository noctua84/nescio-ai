#!/usr/bin/env python3
"""Render a curated subset of the crew as OpenAI Codex CLI agent files.

Claude Code is the reference harness. `agents/*.md` stays the single source and
is never written to; this script translates the rendered top-level charters
(never `agents/_src/`) into one Codex agent TOML each:

    agents/*.md + harnesses/codex/mapping.toml  ->  harnesses/codex/agents/*.toml

    python scripts/gen_codex_agents.py             # write into harnesses/codex/agents
    python scripts/gen_codex_agents.py --dry-run   # list what would be emitted; write nothing
    python scripts/gen_codex_agents.py --check     # exit 1, with a diff, if the output is stale
    python scripts/gen_codex_agents.py --out DIR --model-standard MODEL

The translation, all driven by `harnesses/codex/mapping.toml`:

* **Subset** — only the charters in `[emit]`; every other charter is named in
  `[exclude]` with its reason, and one in neither is reported as unclassified.
* **Tier, not model** — a charter's Claude model gives its tier
  (`CLAUDE_MODEL_TIERS`), the tier gives the Codex model (`[models]`). A tier
  with no model emits no `model` key, so Codex's own resolution applies.
* **Substitution pass** — `[[substitutions]]` rewrites every `.claude/` path
  class; a `.claude/` left afterwards is an error naming charter and line.
* **Injected notes** — read-only charters (Claude `tools:` without `Edit`) get a
  read-only instruction, and charters that mention the orchestrator get a note
  that Codex has none. Both are instructions: Codex cannot enforce read-only
  per agent, its sandbox comes from the parent session.
* **Provenance** — `[verified_against]` is required and stamped into every file.

Emitted keys are exactly `name`, `description`, `developer_instructions` and,
when the tier has one, `model`. The output has not been tested in a real Codex
install. Installing is a documented copy step: this script never writes into a
`.codex` directory and never expands `~`.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path

# Works whether this file is run as a script, imported by the tests (which put
# scripts/ on the path themselves), or collected under PYTHONPATH=scripts in CI.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _codex_toml import TIERS, GenerationError, MissingMapping, TomlEmitError  # noqa: E402
from _codex_toml import document, load_mapping  # noqa: E402
from _crew_common import themed_name  # noqa: E402
from _theme_common import detect_theme  # noqa: E402
from render_tiers import TemplateError, stale_charters  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
AGENTS_DIR = ROOT / "agents"
MAPPING = ROOT / "harnesses" / "codex" / "mapping.toml"
OUT_DIR = ROOT / "harnesses" / "codex" / "agents"
FIX_COMMAND = "python scripts/gen_codex_agents.py"

# Every Claude model ID tests/test_agent_definitions.py ALLOWED_MODELS permits,
# spelled out: an ID missing here is an error, never a silent default.
CLAUDE_MODEL_TIERS = {
    "claude-opus-5": "complex",
    "claude-opus-4-8": "complex",
    "claude-opus-5-5": "complex",
    "claude-sonnet-5": "standard",
    "claude-sonnet-5-5": "standard",
    "claude-haiku-4-5": "simple",
    "claude-haiku-5-5": "simple",
}
CONTEXT_WINDOW_SUFFIX = "[1m]"  # as tests/test_agent_definitions.py::_base_model

DERIVED_INSTANCE = ("Codex generation runs from an upstream Nescio checkout; `harnesses/` "
                    "is not synced to derived instances")
READ_ONLY = "Read-only: you must not modify, create or delete any file."
READ_ONLY_REPORT = ("Read-only against existing files: you must not modify existing files; "
                    "the only file you may create is the report your charter describes.")
ORCHESTRATOR_NOTE = ("No orchestrator on Codex: where this charter refers to the orchestrator, "
                     "that is the user, who drives the crew directly and plays any crew member "
                     "this charter names that is not one of the Codex agents ({agents}).")

_ORCHESTRATOR_RE = re.compile("orchestrator", re.IGNORECASE)


@dataclass(frozen=True)
class Charter:
    path: Path
    fields: dict[str, str]
    body: str
    body_line: int  # source line number of the body's first line


@dataclass(frozen=True)
class Emitted:
    name: str
    tier: str
    model: str | None
    text: str


# --- reading ---------------------------------------------------------------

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


def parse_charter(path: Path, used: tuple[str, ...] = ("name", "description", "model", "tools")
                  ) -> Charter:
    """Frontmatter fields named in `used`, plus the body.

    Comment lines, blank lines and keys the generator does not use (`effort`,
    `autoCompactWindow`, ...) are tolerated, including indented continuation
    lines under an unused key. A used key must be a one-line scalar.
    """
    text = path.read_text(encoding="utf-8").removeprefix("\ufeff").replace("\r\n", "\n")
    lines = text.split("\n")
    if lines[0] != "---" or "---" not in lines[1:]:
        raise GenerationError(f"agents/{path.name}: no `---` frontmatter block")
    close = lines.index("---", 1)
    fields: dict[str, str] = {}
    current = None
    for number, line in enumerate(lines[1:close], start=2):
        where = f"agents/{path.name} line {number}"
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line[0] in " \t":
            if current in used:
                raise GenerationError(f"{where}: `{current}` must be a one-line value")
            continue
        key, sep, value = line.partition(":")
        if not sep or not key.strip() or key != key.strip():
            raise GenerationError(f"{where}: cannot read frontmatter line {line!r}")
        current = key
        if key in used:
            fields[key] = _scalar(value.strip(), where)
    first = close + 1  # index of the body's first non-blank line
    while first < len(lines) and not lines[first].strip():
        first += 1
    return Charter(path, fields, "\n".join(lines[first:]).rstrip("\n") + "\n", first + 1)


def _theme_of(agents_dir: Path) -> str:
    return "philosophers" if detect_theme(agents_dir) == "philosophers" else "functional"


# --- rendering -------------------------------------------------------------

def claude_tier(model: str | None, where: str) -> str:
    """The Nescio tier of a Claude model ID; an unrecognised ID is an error."""
    if not model:
        raise GenerationError(f"{where}: declares no `model:`")
    base = model.removesuffix(CONTEXT_WINDOW_SUFFIX)
    if base not in CLAUDE_MODEL_TIERS:
        raise GenerationError(f"{where}: unrecognised model {model!r} — add it to "
                              f"CLAUDE_MODEL_TIERS in scripts/gen_codex_agents.py")
    return CLAUDE_MODEL_TIERS[base]


def substitute(text: str, substitutions: list[tuple[re.Pattern, str]]) -> str:
    for pattern, replacement in substitutions:
        text = pattern.sub(lambda _m, r=replacement: r, text)
    return text


def _translated(text: str, first_line: int, where: str, subs: list) -> str:
    out = []
    for offset, line in enumerate(text.split("\n")):
        new = substitute(line, subs)
        if ".claude/" in new:
            raise GenerationError(
                f"{where} line {first_line + offset}: unmapped `.claude/` path — add a "
                f"[[substitutions]] entry to harnesses/codex/mapping.toml: {line.strip()}")
        out.append(new)
    return "\n".join(out)


def read_only_instruction(tools: str | None) -> str | None:
    """The injected instruction for a charter whose Claude tools lack `Edit`."""
    if tools is None:  # no `tools:` line: Claude grants every tool
        return None
    names = {name.strip() for name in tools.split(",")}
    if "Edit" in names:
        return None
    return READ_ONLY_REPORT if "Write" in names else READ_ONLY


def render(charter: Charter, mapping: dict, models: dict[str, str],
           codex_agents: list[str]) -> Emitted:
    source = f"agents/{charter.path.name}"
    fields = charter.fields
    name = fields.get("name")
    if name != charter.path.stem:
        raise GenerationError(f"{source}: `name: {name}` does not match its filename")
    if not fields.get("description"):
        raise GenerationError(f"{source}: declares no `description:`")
    tier = claude_tier(fields.get("model"), source)
    model = models.get(tier)
    subs = mapping["substitutions"]
    description = _translated(fields["description"], 1, f"{source} description", subs)
    body = _translated(charter.body, charter.body_line, source, subs)

    preamble = []
    read_only = read_only_instruction(fields.get("tools"))
    if read_only:
        preamble.append(read_only)
    if _ORCHESTRATOR_RE.search(charter.body):
        preamble.append(ORCHESTRATOR_NOTE.format(agents=", ".join(codex_agents)))
    instructions = "\n\n".join(preamble + [body])

    stamp = mapping["stamp"]
    header = [
        f"Generated by scripts/gen_codex_agents.py from {source} for the OpenAI Codex CLI.",
        "Do not edit: change the charter (the builder tiers come from agents/_src/tiers.md.tmpl",
        f"via scripts/render_tiers.py), then run `{FIX_COMMAND}`.",
        "Reference harness: Claude Code. This translation is generated and has not been",
        "tested in a real Codex install.",
        f"Tier: {tier} (Claude model {fields['model']}); Codex model: "
        + (model or "not set, inherited per Codex's resolution order"),
        "Claude tools, for provenance only (Codex agent files have no tool-permission key):",
        f"  {fields.get('tools') or '(no tools line: every tool)'}",
    ]
    if read_only:
        header += ["Read-only is advisory: Codex cannot enforce it per agent; the sandbox",
                   "comes from the parent session."]
    header += [f"verified_against: {stamp['codex_cli_version']}",
               f"  doc_url: {stamp['doc_url']}",
               f"  date_verified: {stamp['date_verified']}"]
    header += ["  " + line for line in textwrap.wrap(f"note: {stamp['note']}", width=86)]

    values = [("name", name), ("description", description)]
    if model:
        values.append(("model", model))
    values.append(("developer_instructions", instructions))
    try:
        text = document(header, values)
    except TomlEmitError as exc:
        raise GenerationError(f"{source}: {exc}") from exc
    if ".claude/" in text:
        raise GenerationError(f"{source}: `.claude/` survived into the output")
    return Emitted(name, tier, model, text)


def build(agents_dir: Path, mapping: dict, overrides: dict[str, str | None]) -> dict:
    """Render the subset: {"emitted": [Emitted], "excluded": [(name, reason)],
    "unclassified": [names]}. Raises GenerationError on anything it refuses."""
    template = agents_dir / "_src" / "tiers.md.tmpl"
    try:
        stale = stale_charters(agents_dir, template)
    except (OSError, TemplateError) as exc:
        raise GenerationError(f"cannot check the builder tiers against {template.name}: {exc}"
                              ) from exc
    if stale:
        raise GenerationError(
            f"{', '.join(p.name for p in stale)} differ from {template.name} — run "
            f"`python scripts/render_tiers.py` first; Codex output is never generated "
            f"from a stale render")

    models = dict(mapping["models"])
    for tier, value in overrides.items():
        if value is not None:
            models[tier] = value
    for tier, value in models.items():
        if not value.strip() or value.startswith("claude-"):
            raise GenerationError(f"model for tier {tier!r} must be a Codex model ID, "
                                  f"got {value!r}")

    theme = _theme_of(agents_dir)
    emit = {themed_name(name, theme): name for name in mapping["emit"]}
    for on_disk, name in emit.items():
        if not (agents_dir / f"{on_disk}.md").is_file():
            raise GenerationError(
                f"[emit] declares {name!r}, but agents/{on_disk}.md is missing "
                f"({theme} theme) — refusing to emit a partial subset")
    excluded = sorted((themed_name(name, theme), reason)
                      for name, reason in mapping["exclude"].items())
    classified = set(emit) | {name for name, _ in excluded}
    unclassified = sorted(p.stem for p in agents_dir.glob("*.md") if p.stem not in classified)

    codex_agents = sorted(emit)
    emitted = [render(parse_charter(agents_dir / f"{name}.md"), mapping, models, codex_agents)
               for name in codex_agents]
    return {"emitted": emitted, "excluded": excluded, "unclassified": unclassified}


# --- CLI -------------------------------------------------------------------

def _check(emitted: list[Emitted], out: Path) -> int:
    expected = {f"{e.name}.toml": e.text for e in emitted}
    on_disk = {p.name for p in out.glob("*.toml")} if out.is_dir() else set()
    drift = 0
    for filename in sorted(expected.keys() | on_disk):
        path = out / filename
        current = path.read_text(encoding="utf-8").replace("\r\n", "\n") if path.is_file() else None
        want = expected.get(filename)
        if current == want:
            continue
        drift += 1
        state = ("missing" if current is None else
                 "not generated from any [emit] charter" if want is None else "stale")
        print(f"  ! {filename} is {state} — run `{FIX_COMMAND}`", file=sys.stderr)
        diff = list(difflib.unified_diff((current or "").splitlines(), (want or "").splitlines(),
                                         f"committed/{filename}", f"generated/{filename}",
                                         lineterm="", n=1))
        for line in diff[:40]:
            print(f"    {line}", file=sys.stderr)
        if len(diff) > 40:
            print(f"    ... {len(diff) - 40} more diff lines", file=sys.stderr)
    return 1 if drift else 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:  # charters and reasons carry em dashes; a cp1252 console would raise
            stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Render the crew's Codex subset as Codex agent TOML.")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true",
                      help="diff a fresh render against --out and exit 1 on drift")
    mode.add_argument("--dry-run", action="store_true",
                      help="list what would be emitted and excluded; write nothing")
    ap.add_argument("--out", type=Path, default=OUT_DIR,
                    help="output directory (default: the in-repo harnesses/codex/agents)")
    for tier in TIERS:
        ap.add_argument(f"--model-{tier}", default=None, metavar="MODEL",
                        help=f"Codex model for {tier}-tier agents (overrides [models])")
    ap.add_argument("--agents-dir", type=Path, default=AGENTS_DIR, help=argparse.SUPPRESS)
    ap.add_argument("--mapping", type=Path, default=MAPPING, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

    try:
        mapping = load_mapping(args.mapping)
        if not (args.check or args.dry_run) and ".codex" in args.out.resolve().parts:
            raise GenerationError(f"refusing to write into {args.out}: installing into Codex "
                                  f"is a copy step you run yourself")
        result = build(args.agents_dir, mapping,
                       {tier: getattr(args, f"model_{tier}") for tier in TIERS})
    except MissingMapping:
        print(f"error: {args.mapping} not found. {DERIVED_INSTANCE}.", file=sys.stderr)
        return 2
    except (OSError, GenerationError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    for name in result["unclassified"]:
        print(f"warning: agents/{name}.md is in neither [emit] nor [exclude] in "
              f"{args.mapping.name} — classify it", file=sys.stderr)
    if args.check:
        return _check(result["emitted"], args.out)
    if args.dry_run:
        print(f"emit ({len(result['emitted'])}):")
        for e in result["emitted"]:
            print(f"  {e.name}.toml  [{e.tier}] model: {e.model or '(inherited)'}")
        print(f"exclude ({len(result['excluded'])}):")
        for name, reason in result["excluded"]:
            print(f"  {name} — {reason}")
        print(f"unclassified ({len(result['unclassified'])})")
        return 0

    emitted = result["emitted"]
    args.out.mkdir(parents=True, exist_ok=True)
    for e in emitted:
        path = args.out / f"{e.name}.toml"
        if path.is_file() and path.read_bytes() == e.text.encode("utf-8"):
            continue
        # newline="" so the file is written with LF on every OS.
        path.write_text(e.text, encoding="utf-8", newline="")
        print(f"  wrote {path.name}")
    stray = sorted({p.name for p in args.out.glob("*.toml")} - {f"{e.name}.toml" for e in emitted})
    for filename in stray:
        print(f"warning: {filename} in {args.out} is not generated from any [emit] charter — "
              f"delete it", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
