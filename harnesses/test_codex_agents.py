# harnesses/test_codex_agents.py
"""Parity checks for the committed Codex output in `harnesses/codex/`.

Claude Code is the reference harness; `harnesses/codex/agents/*.toml` is
generated from `agents/*.md` by `scripts/gen_codex_agents.py` and has not been
tested in a real Codex install. These tests keep that mirror honest: it must be
byte-identical to a fresh render, carry exactly the declared subset, give every
tier its mapped Codex model, hold no `.claude/` path, carry the injected notes
the source calls for, and be described accurately by `harnesses/codex/README.md`.

Lives in `harnesses/`, NOT `tests/`. `tests/` is on FRAMEWORK_PATHS and syncs into
derived instances, which never receive `harnesses/`. CI runs this root in the
non-required `docs-tests` job: a stale mirror is worth knowing about but must not
block a charter edit from merging.

Run from the repo root:

    python -m unittest discover -s harnesses -v

If a test here fails with "stale", the fix is `python scripts/gen_codex_agents.py`.
"""

from __future__ import annotations

import ast
import contextlib
import io
import re
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import _codex_translate as tr  # noqa: E402
import gen_codex_agents as gen  # noqa: E402
from _crew_common import themed_name  # noqa: E402
from _theme_common import detect_theme  # noqa: E402

AGENTS_DIR = ROOT / "agents"
CODEX_DIR = ROOT / "harnesses" / "codex"
OUT_DIR = CODEX_DIR / "agents"
MAPPING = CODEX_DIR / "mapping.toml"
README = CODEX_DIR / "README.md"
AGENT_DEFINITION_TESTS = ROOT / "tests" / "test_agent_definitions.py"
FIX = gen.FIX_COMMAND

NON_AFFILIATION = ("not affiliated with or endorsed by openai or anthropic; "
                   "product names are used for identification only")
EMITTED_KEYS = {"name", "description", "developer_instructions", "model"}


def _mapping() -> dict:
    return tomllib.loads(MAPPING.read_text(encoding="utf-8"))


def _on_disk(functional: str) -> str:
    """The charter's on-disk name: themed instances rename it."""
    theme = "philosophers" if detect_theme(AGENTS_DIR) == "philosophers" else "functional"
    return themed_name(functional, theme)


def _allowed_claude_models() -> set[str]:
    """ALLOWED_MODELS, read as a literal with `ast` — that module is never imported."""
    tree = ast.parse(AGENT_DEFINITION_TESTS.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "ALLOWED_MODELS" for t in node.targets):
            return set(ast.literal_eval(node.value))
    raise AssertionError(f"no ALLOWED_MODELS assignment in {AGENT_DEFINITION_TESTS}")


def _readme() -> str:
    return README.read_text(encoding="utf-8").replace("\r\n", "\n")


def _flat(text: str) -> str:
    """Lower-cased with whitespace collapsed, so a re-wrapped sentence still matches."""
    return " ".join(text.lower().split())


def _readme_section(heading: str) -> str:
    text = _readme()
    match = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    if not match:
        raise AssertionError(f"harnesses/codex/README.md has no `## {heading}` section")
    return match.group(1)


class _Committed(unittest.TestCase):
    """The committed TOMLs, parsed, keyed by file name."""

    @classmethod
    def setUpClass(cls):
        cls.mapping = _mapping()
        cls.files = {p.name: p for p in sorted(OUT_DIR.glob("*.toml"))}
        cls.parsed = {name: tomllib.loads(p.read_text(encoding="utf-8"))
                      for name, p in cls.files.items()}

    def source(self, filename: str) -> "gen.Charter":
        return gen.parse_charter(AGENTS_DIR / filename.replace(".toml", ".md"))


class TestDriftGuard(unittest.TestCase):
    def test_committed_output_is_up_to_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                rc = gen.main(["--out", tmp])
            self.assertEqual(rc, 0, err.getvalue())
            fresh = {p.name: p.read_bytes() for p in Path(tmp).glob("*.toml")}
        committed = {p.name: p.read_bytes().replace(b"\r\n", b"\n")
                     for p in OUT_DIR.glob("*.toml")}
        stale = sorted(n for n in fresh.keys() & committed.keys() if fresh[n] != committed[n])
        missing = sorted(fresh.keys() - committed.keys())
        stray = sorted(committed.keys() - fresh.keys())
        self.assertFalse(
            stale or missing or stray,
            f"harnesses/codex/agents/ is out of date (stale: {stale}, missing: {missing}, "
            f"not generated from any charter: {stray}). Fix: run `{FIX}` and commit the result.")


class TestSubset(_Committed):
    def test_emitted_set_is_exactly_the_declared_subset(self):
        declared = {f"{_on_disk(n)}.toml" for n in self.mapping["emit"]["agents"]}
        self.assertEqual(set(self.files), declared,
                         f"emitted files differ from [emit] in mapping.toml; run `{FIX}`")
        self.assertEqual(len(self.files), 7)

    def test_every_emitted_file_has_a_source_charter(self):
        for filename in self.files:
            with self.subTest(file=filename):
                self.assertTrue((AGENTS_DIR / filename.replace(".toml", ".md")).is_file(),
                                f"{filename} has no agents/*.md source")

    def test_emit_and_exclude_cover_every_charter_on_disk(self):
        emit = {_on_disk(n) for n in self.mapping["emit"]["agents"]}
        exclude = {_on_disk(n): reason for n, reason in self.mapping["exclude"].items()}
        on_disk = {p.stem for p in AGENTS_DIR.glob("*.md")}
        self.assertEqual(emit & set(exclude), set(), "a charter is both emitted and excluded")
        self.assertEqual(on_disk - emit - set(exclude), set(),
                         "charters in neither [emit] nor [exclude] in mapping.toml")
        self.assertEqual((emit | set(exclude)) - on_disk, set(),
                         "mapping.toml names a charter that is not on disk")

    def test_each_exclusion_has_a_reason_and_no_emitted_file(self):
        for name, reason in self.mapping["exclude"].items():
            with self.subTest(agent=name):
                self.assertTrue(reason.strip(), f"{name} is excluded without a reason")
                self.assertNotIn(f"{_on_disk(name)}.toml", self.files)


class TestModels(_Committed):
    def test_tier_table_covers_every_allowed_claude_model(self):
        allowed = _allowed_claude_models()
        self.assertTrue(allowed, "ALLOWED_MODELS read as empty")
        missing = sorted(allowed - set(gen.CLAUDE_MODEL_TIERS))
        self.assertFalse(
            missing, f"{missing} are in ALLOWED_MODELS (tests/test_agent_definitions.py) but "
                     f"not in CLAUDE_MODEL_TIERS (scripts/gen_codex_agents.py)")

    def test_every_file_carries_the_model_mapped_for_its_tier(self):
        models = self.mapping["models"]
        for filename, table in self.parsed.items():
            with self.subTest(file=filename):
                tier = gen.claude_tier(self.source(filename).fields.get("model"), filename)
                self.assertIn(tier, models, f"mapping.toml [models] has no `{tier}` entry")
                self.assertEqual(table.get("model"), models[tier],
                                 f"{filename} should carry {models[tier]!r} ({tier} tier); "
                                 f"run `{FIX}`")

    def test_no_emitted_model_is_a_claude_model(self):
        claude = _allowed_claude_models()
        for filename, table in self.parsed.items():
            with self.subTest(file=filename):
                model = table.get("model", "")
                self.assertNotIn(model.removesuffix(gen.CONTEXT_WINDOW_SUFFIX), claude)
                self.assertFalse(model.startswith("claude-"), model)


class TestContent(_Committed):
    def test_every_file_parses_with_the_codex_schema_keys(self):
        for filename, table in self.parsed.items():
            with self.subTest(file=filename):
                self.assertEqual(set(table), EMITTED_KEYS)
                self.assertEqual(table["name"], filename.removesuffix(".toml"))
                self.assertTrue(table["description"].strip())
                self.assertTrue(table["developer_instructions"].strip())

    def test_no_emitted_file_contains_a_claude_path(self):
        for filename, path in self.files.items():
            with self.subTest(file=filename):
                self.assertNotIn(".claude/", path.read_text(encoding="utf-8"))

    def test_orchestrator_note_follows_the_source(self):
        for filename, table in self.parsed.items():
            with self.subTest(file=filename):
                mentions = "orchestrator" in self.source(filename).body.lower()
                self.assertEqual("No orchestrator on Codex" in table["developer_instructions"],
                                 mentions)

    def test_read_only_instruction_follows_the_claude_tools(self):
        for filename, table in self.parsed.items():
            with self.subTest(file=filename):
                fields = self.source(filename).fields
                tools = fields.get("tools")
                text = table["developer_instructions"]
                has_note = tr.READ_ONLY in text or tr.READ_ONLY_REPORT in text
                self.assertEqual(has_note, bool(tr.read_only_instruction(
                    tools, fields.get("disallowedTools"))),
                                 f"{filename}: read-only instruction does not match the "
                                 f"charter's tools {tools!r}")

    def test_every_file_carries_the_provenance_stamp(self):
        stamp = self.mapping["verified_against"]
        for filename, path in self.files.items():
            with self.subTest(file=filename):
                text = path.read_text(encoding="utf-8")
                for key in ("codex_cli_version", "doc_url", "date_verified"):
                    self.assertIn(stamp[key], text)


class TestReadme(unittest.TestCase):
    def test_stamp_is_in_mapping_and_in_the_readme(self):
        stamp = _mapping().get("verified_against", {})
        readme = _flat(_readme())
        for key in ("codex_cli_version", "doc_url", "date_verified", "note"):
            with self.subTest(key=key):
                self.assertTrue(str(stamp.get(key, "")).strip(), f"mapping.toml lacks {key}")
                self.assertIn(_flat(stamp[key]), readme,
                              f"README does not reproduce verified_against.{key}")
        self.assertIn("if codex rejects these files the schema moved — re-verify before "
                      "filing a bug", readme)

    def test_required_statements_are_present(self):
        readme = _flat(_readme())
        self.assertIn(NON_AFFILIATION, readme)
        self.assertIn("have not been tested in a real codex install", readme)
        self.assertIn("read-only is advisory", readme)
        self.assertIn("the parent session's sandbox is the real control", readme)
        self.assertIn("generated", readme)
        self.assertIn("export nescio_home=", readme)

    def test_exclusion_list_agrees_with_mapping(self):
        listed = dict(re.findall(r"^- `([^`]+)` — (.+)$", _readme_section("Not emitted"), re.M))
        self.assertEqual(listed, _mapping()["exclude"],
                         "README `## Not emitted` disagrees with [exclude] in mapping.toml")

    def test_model_map_agrees_with_mapping(self):
        section = _readme_section("Model map")
        for tier, model in _mapping()["models"].items():
            with self.subTest(tier=tier):
                self.assertRegex(section, rf"\| {tier} \| `{re.escape(model)}` \|")

    def test_every_emitted_agent_is_described_and_every_named_agent_exists(self):
        emitted = set(_mapping()["emit"]["agents"])
        readme = _readme()
        for name in emitted:
            self.assertIn(f"`{name}`", readme)
        walkthrough = _readme_section("Using the agents without the orchestrator")
        known = emitted | set(_mapping()["exclude"])
        spawned = re.findall(r"[Ss]pawn `([a-z-]+)`", walkthrough)
        self.assertTrue(spawned, "the walkthrough names no agent to spawn")
        for name in spawned:
            with self.subTest(agent=name):
                self.assertIn(name, emitted, f"walkthrough tells you to spawn {name!r}, which "
                                             f"is {'excluded' if name in known else 'unknown'}")


if __name__ == "__main__":
    unittest.main()
