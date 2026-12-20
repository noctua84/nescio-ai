# harnesses/test_gen_codex_real.py
"""What `scripts/gen_codex_agents.py` makes of the REAL crew and the REAL mapping.

The hermetic half of the generator's tests lives in `tests/test_gen_codex_agents.py`
and runs on a fixture crew and a fixture mapping. This file is the other half: it
renders the real `agents/*.md` through the real `harnesses/codex/mapping.toml` and
asserts what comes out. Anything that depends on the real tree lives here, because
this root runs in the non-required `docs-tests` job (ADR 0008, decision 7: Codex
concerns never block a merge), while `tests/` is the required suite and ships to
derived instances that have no `harnesses/`.

Expected values are read from `mapping.toml` and the charters, not restated. A new
charter, a widened subset or a reworded sentence turns a test here red with a
message that names the fix, and never a required check.

Run from the repo root:

    python -m unittest discover -s harnesses -v
"""

from __future__ import annotations

import ast
import contextlib
import hashlib
import io
import re
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import _codex_toml  # noqa: E402
import _codex_translate as tr  # noqa: E402
import gen_codex_agents as gen  # noqa: E402
from _crew_common import themed_name  # noqa: E402

AGENTS_DIR = ROOT / "agents"
MAPPING = ROOT / "harnesses" / "codex" / "mapping.toml"
FIX = gen.FIX_COMMAND
EMITTED_KEYS = {"name", "description", "developer_instructions", "model"}


def _run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = gen.main(argv)
    return rc, out.getvalue(), err.getvalue()


def _name(functional: str) -> str:
    return themed_name(functional, gen._theme_of(AGENTS_DIR))


def _tree_digest(directory: Path) -> dict[str, str]:
    return {p.relative_to(directory).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(directory.rglob("*")) if p.is_file()}


def _allowed_claude_models() -> set[str]:
    path = ROOT / "tests" / "test_agent_definitions.py"
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "ALLOWED_MODELS" for t in node.targets):
            return set(ast.literal_eval(node.value))
    raise AssertionError(f"no ALLOWED_MODELS assignment in {path}")


class _RealRun(unittest.TestCase):
    """The real crew rendered through the real mapping into a temp dir, once per class."""

    @classmethod
    def setUpClass(cls):
        cls.raw = tomllib.loads(MAPPING.read_text(encoding="utf-8"))
        cls.mapping = _codex_toml.load_mapping(MAPPING)
        cls._tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls._tmp.name)
        cls.rc, cls.stdout, cls.stderr = _run(["--out", str(cls.out)])
        cls.files = {p.name: p.read_text(encoding="utf-8") for p in sorted(cls.out.glob("*.toml"))}
        cls.parsed = {n: tomllib.loads(text) for n, text in cls.files.items()}

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def source(self, filename: str):
        return gen.parse_charter(AGENTS_DIR / filename.replace(".toml", ".md"))

    def instructions(self, filename: str) -> str:
        return self.parsed[filename]["developer_instructions"]


class TestRealRun(_RealRun):
    def test_the_real_crew_renders_cleanly_with_no_warning(self):
        self.assertEqual(self.rc, 0, f"{self.stderr} (see `{FIX}`)")
        # no unclassified charter, and no [[rewrites]] source gone from its charter
        self.assertEqual(self.stderr, "", "gen_codex_agents.py warned; update mapping.toml")

    def test_dry_run_lists_the_declared_subset_and_exclusions(self):
        rc, out, err = _run(["--dry-run"])
        self.assertEqual(rc, 0, err)
        emit = self.raw["emit"]["agents"]
        exclude = self.raw["exclude"]
        self.assertIn(f"emit ({len(emit)}):", out)
        self.assertIn(f"exclude ({len(exclude)}):", out)
        self.assertIn("unclassified (0)", out)
        self.assertEqual(set(re.findall(r"^  (\S+)\.toml", out, re.MULTILINE)),
                         {_name(n) for n in emit})
        reasons = dict(re.findall(r"^  (\S+) — (.+)$", out, re.MULTILINE))
        self.assertEqual(reasons, {_name(n): why for n, why in exclude.items()})

    def test_the_output_is_exactly_the_declared_subset_with_the_codex_keys(self):
        self.assertEqual(set(self.files), {f"{_name(n)}.toml" for n in self.raw["emit"]["agents"]})
        for filename, table in self.parsed.items():
            with self.subTest(file=filename):
                self.assertEqual(set(table), EMITTED_KEYS)
                self.assertNotIn(b"\r", (self.out / filename).read_bytes())

    def test_a_default_run_leaves_agents_untouched_and_writes_in_repo(self):
        before = _tree_digest(AGENTS_DIR)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(_run(["--out", tmp])[0], 0)
        self.assertEqual(_tree_digest(AGENTS_DIR), before)
        self.assertEqual(gen.OUT_DIR, ROOT / "harnesses" / "codex" / "agents")

    def test_the_committed_output_passes_check_without_warnings(self):
        rc, _, err = _run(["--check"])
        self.assertEqual((rc, err), (0, ""), f"run `{FIX}` and commit the result")

    def test_the_tier_table_is_exactly_the_allowed_claude_models(self):
        self.assertEqual(set(gen.CLAUDE_MODEL_TIERS), _allowed_claude_models())
        self.assertLessEqual(set(gen.CLAUDE_MODEL_TIERS.values()), set(gen.TIERS))


class TestRealTranslation(_RealRun):
    def test_no_spelling_of_the_claude_directory_reaches_any_file(self):
        for filename, text in self.files.items():
            with self.subTest(file=filename):
                self.assertIsNone(_codex_toml.LEFTOVER_CLAUDE.search(text))

    def test_every_replace_substitution_is_applied_to_the_paths_the_charters_hold(self):
        for entry in self.raw["substitutions"]:
            if "replace" not in entry:
                continue
            prefix = re.compile(r"(?:~/|\$HOME/)\.claude/" + re.escape(entry["path"])
                                + r"([\w./-]*[\w/-])")
            for filename in self.files:
                for match in prefix.finditer(self.source(filename).body):
                    with self.subTest(file=filename, path=match.group(0)):
                        self.assertIn(entry["replace"] + match.group(1),
                                      self.instructions(filename))

    def test_every_phrase_substitution_leaves_its_text_and_no_path(self):
        for entry in self.raw["substitutions"]:
            if "phrase" not in entry:
                continue
            for filename in self.files:
                body = self.source(filename).body
                if re.search(r"\.claude/" + re.escape(entry["path"]), body):
                    with self.subTest(file=filename):
                        self.assertIn(entry["phrase"], self.instructions(filename))

    def test_read_only_instruction_follows_the_claude_tools(self):
        for filename in self.files:
            fields = self.source(filename).fields
            expected = tr.read_only_instruction(fields.get("tools"), fields.get("disallowedTools"))
            with self.subTest(file=filename):
                if expected:
                    self.assertTrue(self.instructions(filename).startswith(expected))
                else:
                    self.assertNotIn(tr.READ_ONLY, self.instructions(filename))
                    self.assertNotIn(tr.READ_ONLY_REPORT, self.instructions(filename))
                self.assertEqual("Read-only is advisory" in self.files[filename], bool(expected))

    def test_the_nescio_home_note_appears_once_exactly_where_a_path_now_uses_it(self):
        for filename, table in self.parsed.items():
            with self.subTest(file=filename):
                body = self.instructions(filename)
                uses = tr.NESCIO_HOME in body.replace(tr.NESCIO_HOME_NOTE, "")
                self.assertEqual(body.count(tr.NESCIO_HOME_NOTE), 1 if uses else 0)
                self.assertTrue(uses or tr.NESCIO_HOME not in table["description"])

    def test_every_rewrite_took_effect_in_its_charter(self):
        self.assertTrue(self.mapping["rewrites"], "mapping.toml declares no [[rewrites]]")
        for rewrite in self.mapping["rewrites"]:
            scope = [f for f in self.files if rewrite.charter is None
                     or f == f"{_name(rewrite.charter)}.toml"]
            self.assertTrue(scope, f"rewrite names a charter that is not emitted: {rewrite}")
            for filename in scope:
                with self.subTest(file=filename, source=rewrite.source[:40]):
                    self.assertNotIn(rewrite.source, self.instructions(filename))
                    self.assertIn(rewrite.replace, self.instructions(filename))

    def test_every_file_carries_the_provenance_header(self):
        stamp = self.raw["verified_against"]
        for filename, text in self.files.items():
            header = " ".join(line.removeprefix("#").strip() for line in text.split("\n")
                              if line.startswith("#"))
            with self.subTest(file=filename):
                self.assertIn(f"verified_against: {stamp['codex_cli_version']}", header)
                self.assertIn(f"date_verified: {stamp['date_verified']}", header)
                self.assertIn(" ".join(stamp["note"].split()), header)
                self.assertIn("has not been tested in a real Codex install", header)
                self.assertIn("Reference harness: Claude Code", header)

    def test_the_frontmatter_comment_never_reaches_the_instructions(self):
        for filename in self.files:
            self.assertNotIn("Generated by scripts/render_tiers.py", self.instructions(filename))


if __name__ == "__main__":
    unittest.main()
