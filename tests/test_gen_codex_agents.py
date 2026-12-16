# tests/test_gen_codex_agents.py
"""`scripts/gen_codex_agents.py` translates a curated subset of the crew for Codex CLI.

Claude Code is the reference harness, so `agents/*.md` is the source and is
never written to. These tests pin what the translation promises: the declared
subset and nothing else, a Codex model per tier, no `.claude/` path in any
output, the read-only and no-orchestrator notes where the source calls for
them, a provenance stamp in every file, and loud failures — unknown model,
unmapped path, stale builder render, missing declared charter, missing config.

Theme-tolerant: this file ships to derived instances, which may be on the
philosopher theme, so expected names go through `themed_name`. Those instances
do not have `harnesses/` (it is not synced), so every test that needs the real
`mapping.toml` is skipped there; the derived-instance error path is tested
everywhere. Each test works on a temp copy of `agents/` and the mapping.
"""

import ast
import contextlib
import hashlib
import io
import re
import shutil
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import _codex_toml  # noqa: E402
import gen_codex_agents as gen  # noqa: E402
from _crew_common import themed_name  # noqa: E402

AGENTS_DIR = ROOT / "agents"
MAPPING = ROOT / "harnesses" / "codex" / "mapping.toml"
HAS_MAPPING = MAPPING.is_file()
NO_MAPPING = "harnesses/ is not synced to derived instances"

# The owner-approved subset, by functional name and Claude tier.
SUBSET = {
    "explore": "simple", "librarian": "standard", "critic": "complex", "reviewer": "complex",
    "builder": "complex", "builder-standard": "standard", "builder-simple": "simple",
}
EXCLUDED = {"orchestrator", "planner", "qa-guard", "advisor", "doc-researcher", "doc-writer",
            "scout", "test-writer", "validator", "vision"}
CODEX_MODELS = {"complex": "gpt-6.3-astra", "standard": "gpt-6.2-sol", "simple": "gpt-6-luna"}
NOT_SYNCED_STEM = "is not synced to derived instances"


def _run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = gen.main(argv)
    return rc, out.getvalue(), err.getvalue()


def _theme():
    return gen._theme_of(AGENTS_DIR)


def _name(functional):
    return themed_name(functional, _theme())


def _tree_digest(directory):
    return {p.relative_to(directory).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(directory.rglob("*")) if p.is_file()}


class _Sandbox(unittest.TestCase):
    """A temp copy of agents/ and mapping.toml, and an output dir beside them."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.agents = self.tmp / "agents"
        shutil.copytree(AGENTS_DIR, self.agents)
        self.mapping = self.tmp / "mapping.toml"
        if HAS_MAPPING:
            shutil.copyfile(MAPPING, self.mapping)
        self.out = self.tmp / "out"

    def gen(self, *extra, out=None):
        return _run(["--agents-dir", str(self.agents), "--mapping", str(self.mapping),
                     "--out", str(out or self.out), *extra])

    def emitted(self, out=None):
        """{file name: (raw text, parsed table)} for everything in the output dir."""
        return {p.name: (p.read_text(encoding="utf-8"), tomllib.loads(p.read_text(encoding="utf-8")))
                for p in sorted((out or self.out).glob("*.toml"))}

    def edit_charter(self, functional, transform):
        path = self.agents / f"{_name(functional)}.md"
        path.write_text(transform(path.read_text(encoding="utf-8")), encoding="utf-8", newline="")
        return path

    def edit_mapping(self, transform):
        self.mapping.write_text(transform(self.mapping.read_text(encoding="utf-8")),
                                encoding="utf-8", newline="")


class TestDerivedInstance(unittest.TestCase):
    def test_missing_mapping_exits_2_with_a_plain_message(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "out"
            rc, _, err = _run(["--mapping", str(Path(d) / "mapping.toml"), "--out", str(out)])
            self.assertEqual(rc, 2)
            self.assertIn(NOT_SYNCED_STEM, err)
            self.assertIn("upstream", err)
            self.assertNotIn("Traceback", err)
            self.assertFalse(out.exists())


@unittest.skipUnless(HAS_MAPPING, NO_MAPPING)
class TestSubset(_Sandbox):
    def test_dry_run_lists_the_subset_the_exclusions_and_no_unclassified(self):
        rc, out, err = self.gen("--dry-run")
        self.assertEqual(rc, 0, err)
        self.assertIn(f"emit ({len(SUBSET)}):", out)
        self.assertIn(f"exclude ({len(EXCLUDED)}):", out)
        self.assertIn("unclassified (0)", out)
        self.assertNotIn("warning", err)
        listed = set(re.findall(r"^  (\S+)\.toml", out, re.MULTILINE))
        self.assertEqual(listed, {_name(n) for n in SUBSET})
        reasons = dict(re.findall(r"^  (\S+) — (.+)$", out, re.MULTILINE))
        self.assertEqual(set(reasons), {_name(n) for n in EXCLUDED})
        self.assertIn("Agent()", reasons[_name("orchestrator")])
        self.assertIn("Agent(explore, librarian)", reasons[_name("planner")])
        self.assertIn("check_file_guard", reasons[_name("qa-guard")])
        self.assertFalse(self.out.exists(), "--dry-run wrote output")

    def test_writes_exactly_the_subset_with_exactly_the_codex_keys(self):
        rc, out, err = self.gen()
        self.assertEqual(rc, 0, err)
        files = self.emitted()
        self.assertEqual(set(files), {f"{_name(n)}.toml" for n in SUBSET})
        for filename, (_, table) in files.items():
            with self.subTest(file=filename):
                self.assertEqual(set(table), {"name", "description", "developer_instructions",
                                              "model"})
                self.assertEqual(table["name"], filename.removesuffix(".toml"))
                self.assertTrue(table["description"].strip())
                self.assertTrue(table["developer_instructions"].strip())
        self.assertEqual(out.count("  wrote "), len(SUBSET))

    def test_second_run_is_byte_identical_and_writes_nothing(self):
        self.assertEqual(self.gen()[0], 0)
        first = _tree_digest(self.out)
        rc, out, _ = self.gen()
        self.assertEqual(rc, 0)
        self.assertEqual(out, "")
        self.assertEqual(_tree_digest(self.out), first)

    def test_output_is_lf_only(self):
        self.assertEqual(self.gen()[0], 0)
        for path in self.out.glob("*.toml"):
            self.assertNotIn(b"\r", path.read_bytes(), path.name)

    def test_agents_dir_is_never_written(self):
        before = _tree_digest(self.agents)
        self.assertEqual(self.gen()[0], 0)
        self.assertEqual(_tree_digest(self.agents), before)

    def test_default_run_against_the_repo_leaves_agents_untouched(self):
        before = _tree_digest(AGENTS_DIR)
        rc, _, err = _run(["--out", str(self.out)])
        self.assertEqual(rc, 0, err)
        self.assertEqual(_tree_digest(AGENTS_DIR), before)

    def test_default_out_is_in_repo(self):
        self.assertEqual(gen.OUT_DIR, ROOT / "harnesses" / "codex" / "agents")

    def test_refuses_to_write_into_a_codex_directory(self):
        target = self.tmp / ".codex" / "agents"
        rc, _, err = self.gen(out=target)
        self.assertEqual(rc, 2)
        self.assertIn("copy step", err)
        self.assertFalse(target.exists())

    def test_a_charter_in_neither_table_is_reported_unclassified(self):
        (self.agents / "newcomer.md").write_text(
            "---\nname: newcomer\ndescription: x\nmodel: claude-opus-5-5\n---\nbody\n",
            encoding="utf-8", newline="")
        rc, out, err = self.gen("--dry-run")
        self.assertEqual(rc, 0)
        self.assertIn("unclassified (1)", out)
        self.assertIn("agents/newcomer.md is in neither [emit] nor [exclude]", err)

    def test_a_missing_declared_charter_is_an_error_not_a_silent_six(self):
        victim = self.agents / f"{_name('librarian')}.md"
        victim.rename(self.agents / "renamed-elsewhere.md")
        rc, _, err = self.gen()
        self.assertEqual(rc, 2)
        self.assertIn("'librarian'", err)
        self.assertIn("partial subset", err)
        self.assertFalse(self.out.exists())


@unittest.skipUnless(HAS_MAPPING, NO_MAPPING)
class TestModels(_Sandbox):
    def _models(self, out=None):
        return {name.removesuffix(".toml"): table.get("model")
                for name, (_, table) in self.emitted(out).items()}

    def test_each_tier_gets_its_codex_model(self):
        self.assertEqual(self.gen()[0], 0)
        expected = {_name(n): CODEX_MODELS[tier] for n, tier in SUBSET.items()}
        self.assertEqual(self._models(), expected)

    def test_a_model_override_changes_exactly_that_tiers_files(self):
        self.assertEqual(self.gen()[0], 0)
        baseline = _tree_digest(self.out)
        for tier in ("complex", "standard", "simple"):
            with self.subTest(tier=tier):
                other = self.tmp / f"out-{tier}"
                self.assertEqual(self.gen(f"--model-{tier}", "codex-test-model", out=other)[0], 0)
                changed = {name for name, digest in _tree_digest(other).items()
                           if baseline[name] != digest}
                self.assertEqual(changed, {f"{_name(n)}.toml" for n, t in SUBSET.items()
                                           if t == tier})
                for name, model in self._models(other).items():
                    if f"{name}.toml" in changed:
                        self.assertEqual(model, "codex-test-model")

    def test_a_tier_without_a_model_emits_no_model_key(self):
        self.edit_mapping(lambda text: re.sub(r"(?m)^standard = .*\n", "", text))
        rc, _, err = self.gen()
        self.assertEqual(rc, 0, err)
        for name, model in self._models().items():
            functional = next(n for n in SUBSET if _name(n) == name)
            with self.subTest(agent=name):
                if SUBSET[functional] == "standard":
                    self.assertIsNone(model)
                    self.assertIn("inherited per Codex's resolution order",
                                  (self.out / f"{name}.toml").read_text(encoding="utf-8"))
                else:
                    self.assertEqual(model, CODEX_MODELS[SUBSET[functional]])

    def test_older_allowed_claude_ids_map_by_family(self):
        self.edit_charter("critic", lambda t: re.sub(r"(?m)^model: .*$", "model: claude-opus-4-8", t, count=1))
        self.edit_charter("explore", lambda t: re.sub(r"(?m)^model: .*$", "model: claude-haiku-4-5[1m]",
                                                      t, count=1))
        self.assertEqual(self.gen()[0], 0)
        models = self._models()
        self.assertEqual(models[_name("critic")], CODEX_MODELS["complex"])
        self.assertEqual(models[_name("explore")], CODEX_MODELS["simple"])

    def test_an_unknown_claude_model_is_an_error(self):
        self.edit_charter("explore", lambda t: re.sub(r"(?m)^model: .*$", "model: claude-mystery-9", t, count=1))
        rc, _, err = self.gen()
        self.assertEqual(rc, 2)
        self.assertIn("unrecognised model 'claude-mystery-9'", err)

    def test_a_claude_id_is_never_accepted_as_a_codex_model(self):
        rc, _, err = self.gen("--model-simple", "claude-haiku-5-5")
        self.assertEqual(rc, 2)
        self.assertIn("must be a Codex model ID", err)

    def test_the_tier_table_covers_every_allowed_claude_model(self):
        tree = ast.parse((ROOT / "tests" / "test_agent_definitions.py").read_text(encoding="utf-8"))
        allowed = next(ast.literal_eval(node.value) for node in tree.body
                       if isinstance(node, ast.Assign)
                       and any(getattr(t, "id", None) == "ALLOWED_MODELS" for t in node.targets))
        self.assertEqual(set(gen.CLAUDE_MODEL_TIERS), allowed)
        self.assertLessEqual(set(gen.CLAUDE_MODEL_TIERS.values()), set(gen.TIERS))


@unittest.skipUnless(HAS_MAPPING, NO_MAPPING)
class TestTranslation(_Sandbox):
    def setUp(self):
        super().setUp()
        rc, _, err = self.gen()
        self.assertEqual(rc, 0, err)
        self.files = self.emitted()

    def _instructions(self, functional):
        return self.files[f"{_name(functional)}.toml"][1]["developer_instructions"]

    def test_no_emitted_file_contains_a_claude_path(self):
        for filename, (text, _) in self.files.items():
            self.assertNotIn(".claude/", text, filename)

    def test_path_classes_are_rewritten(self):
        builder = self._instructions("builder")
        self.assertIn("~/.agents/skills/modular-design/SKILL.md", builder)
        self.assertIn("$NESCIO_HOME/scripts/module_scan.py", builder)
        self.assertIn("$NESCIO_HOME/memory/", self._instructions("reviewer"))
        self.assertIn("not available on Codex", self._instructions("explore"))

    def test_read_only_charters_get_the_instruction_and_writers_do_not(self):
        expected = {"explore": gen.READ_ONLY, "librarian": gen.READ_ONLY,
                    "critic": gen.READ_ONLY, "reviewer": gen.READ_ONLY_REPORT}
        for functional in SUBSET:
            text, table = self.files[f"{_name(functional)}.toml"]
            body = table["developer_instructions"]
            with self.subTest(agent=functional):
                if functional in expected:
                    self.assertTrue(body.startswith(expected[functional]))
                    self.assertIn("Read-only is advisory", text)
                else:
                    self.assertNotIn(gen.READ_ONLY, body)
                    self.assertNotIn(gen.READ_ONLY_REPORT, body)
                    self.assertNotIn("Read-only is advisory", text)

    def test_charters_mentioning_the_orchestrator_get_the_note(self):
        marker = gen.ORCHESTRATOR_NOTE.split(":")[0]
        for functional in SUBSET:
            source = (AGENTS_DIR / f"{_name(functional)}.md").read_text(encoding="utf-8")
            body = source.split("\n---\n", 1)[1]
            with self.subTest(agent=functional):
                self.assertEqual(marker in self._instructions(functional),
                                 "orchestrator" in body.lower())
        for functional in ("builder", "builder-standard", "builder-simple", "critic"):
            self.assertIn(marker, self._instructions(functional))

    def test_every_file_carries_the_provenance_stamp(self):
        stamp = tomllib.loads(MAPPING.read_text(encoding="utf-8"))["verified_against"]
        self.assertEqual(stamp["date_verified"], "2026-12-14")
        self.assertIn("rust-v0.177.4", stamp["codex_cli_version"])
        self.assertIn("summarising fetch", stamp["note"])
        for filename, (text, _) in self.files.items():
            with self.subTest(file=filename):
                self.assertIn("# verified_against: " + stamp["codex_cli_version"], text)
                self.assertIn(f"date_verified: {stamp['date_verified']}", text)
                self.assertIn("if Codex rejects these files the schema moved", text)
                self.assertIn("not been\n# tested in a real Codex install", text)
                self.assertIn("Reference harness: Claude Code", text)

    def test_frontmatter_comment_never_reaches_the_instructions(self):
        for filename, (_, table) in self.files.items():
            self.assertNotIn("Generated by scripts/render_tiers.py", table["developer_instructions"],
                             filename)


@unittest.skipUnless(HAS_MAPPING, NO_MAPPING)
class TestRefusals(_Sandbox):
    def test_an_unmapped_claude_path_fails_naming_charter_and_line(self):
        path = self.edit_charter("critic", lambda t: t + "\nSee `~/.claude/foo/bar.md` first.\n")
        line = path.read_text(encoding="utf-8").split("\n").index("See `~/.claude/foo/bar.md` first.") + 1
        rc, _, err = self.gen()
        self.assertEqual(rc, 2)
        self.assertIn(f"agents/{path.name} line {line}: unmapped `.claude/` path", err)
        self.assertFalse(self.out.exists())

    def test_a_stale_builder_render_exits_2_naming_render_tiers(self):
        self.edit_charter("builder", lambda t: t + "\nhand edit\n")
        rc, _, err = self.gen()
        self.assertEqual(rc, 2)
        self.assertIn("python scripts/render_tiers.py", err)
        self.assertFalse(self.out.exists())

    def test_an_incomplete_provenance_stamp_is_refused(self):
        self.edit_mapping(lambda text: re.sub(r"(?m)^date_verified = .*\n", "", text))
        rc, _, err = self.gen()
        self.assertEqual(rc, 2)
        self.assertIn("provenance stamp is required", err)


@unittest.skipUnless(HAS_MAPPING, NO_MAPPING)
class TestCheck(_Sandbox):
    def test_check_passes_on_fresh_output_and_names_the_fix_on_drift(self):
        self.assertEqual(self.gen()[0], 0)
        self.assertEqual(self.gen("--check")[0], 0)
        target = self.out / f"{_name('critic')}.toml"
        target.write_text(target.read_text(encoding="utf-8").replace("Read-only", "Read-mostly", 1),
                          encoding="utf-8", newline="")
        (self.out / "stray.toml").write_text('name = "stray"\n', encoding="utf-8", newline="")
        rc, _, err = self.gen("--check")
        self.assertEqual(rc, 1)
        self.assertIn(f"{target.name} is stale — run `python scripts/gen_codex_agents.py`", err)
        self.assertIn("stray.toml is not generated from any [emit] charter", err)
        self.assertIn("+# Read-only is advisory", err)

    def test_check_against_missing_output_fails(self):
        rc, _, err = self.gen("--check")
        self.assertEqual(rc, 1)
        self.assertIn("is missing", err)
        self.assertFalse(self.out.exists(), "--check wrote output")


class TestFrontmatter(unittest.TestCase):
    def _parse(self, text):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sample.md"
            path.write_text(text, encoding="utf-8", newline="")
            return gen.parse_charter(path)

    def test_comment_lines_and_unused_keys_are_tolerated(self):
        charter = self._parse(
            "---\nname: sample\n# Generated by scripts/render_tiers.py from somewhere.\n"
            'description: "Quoted \\"value\\" — with a dash"\nmodel: claude-opus-5-5\n'
            "effort: high\nautoCompactWindow: 400000\nomitClaudeMd: true\n"
            "disallowedTools:\n  - Agent\ntools: Read, Grep\n---\n\n# Body\n\ntext\n")
        self.assertEqual(charter.fields, {"name": "sample", "model": "claude-opus-5-5",
                                          "description": 'Quoted "value" — with a dash',
                                          "tools": "Read, Grep"})
        self.assertEqual(charter.body, "# Body\n\ntext\n")
        self.assertEqual(charter.body_line, 14)

    def test_single_quoted_and_plain_values(self):
        charter = self._parse("---\nname: 'it''s'\ndescription: plain # trailing comment\n---\nx\n")
        self.assertEqual(charter.fields["name"], "it's")
        self.assertEqual(charter.fields["description"], "plain")

    def test_a_multi_line_used_value_is_refused(self):
        with self.assertRaisesRegex(gen.GenerationError, "one-line"):
            self._parse("---\nname: x\ndescription: >\n  folded\n---\nbody\n")

    def test_missing_frontmatter_is_refused(self):
        with self.assertRaisesRegex(gen.GenerationError, "frontmatter"):
            self._parse("# just prose\n")

    def test_read_only_derives_from_edit(self):
        self.assertEqual(gen.read_only_instruction("Read, Bash, Grep"), gen.READ_ONLY)
        self.assertEqual(gen.read_only_instruction("Read, Write, Bash"), gen.READ_ONLY_REPORT)
        self.assertIsNone(gen.read_only_instruction("Read, Edit, Write"))
        self.assertIsNone(gen.read_only_instruction(None))


class TestTomlEmission(unittest.TestCase):
    AWKWARD = [
        "plain",
        'back\\slash and "quotes" and `ticks`',
        "ends with a quote'",
        "has ''' inside",
        'has """ inside',
        "control \x01 char and \ttab",
        "line\\\nending in a backslash",
        "trailing newline\n",
        "unicode — ✓",
        "",
    ]

    def test_every_awkward_value_round_trips(self):
        for value in self.AWKWARD:
            with self.subTest(value=value):
                text = _codex_toml.document(["header"], [("key", value)])
                self.assertEqual(tomllib.loads(text), {"key": value})
                self.assertTrue(text.startswith("# header\n\nkey = "))

    def test_readable_bodies_use_a_literal_string(self):
        text = _codex_toml.document([], [("body", "a \\path\\ and `code`\n")])
        self.assertIn("'''\na \\path\\ and `code`\n'''", text)

    def test_a_comment_cannot_break_out(self):
        with self.assertRaises(_codex_toml.TomlEmitError):
            _codex_toml.comment("first\nname = 'injected'")

    def test_non_bare_keys_and_duplicates_are_refused(self):
        with self.assertRaises(_codex_toml.TomlEmitError):
            _codex_toml.document([], [("not bare", "x")])
        with self.assertRaises(_codex_toml.TomlEmitError):
            _codex_toml.document([], [("k", "x"), ("k", "y")])


if __name__ == "__main__":
    unittest.main()
