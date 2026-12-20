# tests/test_gen_codex_agents.py
"""`scripts/gen_codex_agents.py` translates a curated subset of the crew for Codex CLI.

Claude Code is the reference harness, so `agents/*.md` is the source and is
never written to. These tests pin how the translation behaves: the declared
subset and nothing else, a Codex model per tier, no `.claude` path in any
output, the injected notes, the sentence rewrites, a provenance stamp in every
file, and loud failures — unknown model, unmapped path, stale builder render,
missing declared charter, missing config.

HERMETIC BY RULE. This file is in the required suite and ships to derived
instances, so it never reads the real `agents/` or the real
`harnesses/codex/mapping.toml`: every test runs on a small fixture crew and a
fixture mapping built in a temp dir. A new charter, a reworded sentence or a
widened subset in the real tree therefore cannot red it. What the real tree
renders to is checked in `harnesses/test_gen_codex_real.py` and
`harnesses/test_codex_agents.py`, which run in the non-required job (ADR 0008,
decision 7: Codex concerns never block a merge).
"""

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
import render_tiers  # noqa: E402

NOT_SYNCED_STEM = "is not synced to derived instances"
PHRASE = "[a Claude Code-only location — not available on Codex; skip this step]"

SUBSET = {
    "explore": "simple", "librarian": "standard", "critic": "complex", "reviewer": "complex",
    "builder": "complex", "builder-standard": "standard", "builder-simple": "simple",
}
EXCLUDED = ("orchestrator", "planner")
CODEX_MODELS = {"complex": "codex-complex", "standard": "codex-standard", "simple": "codex-simple"}

READ_ONLY_SENTENCE = "`Edit` and `NotebookEdit` are disabled outright so this can't happen by accident."
SLUG_ASIDE = " (the slug is a sanitized form of the repo's absolute path — derive it, don't guess it)"

MAPPING_TEXT = f'''
[models]
complex = "codex-complex"
standard = "codex-standard"
simple = "codex-simple"

[emit]
agents = ["explore", "librarian", "critic", "reviewer", "builder", "builder-standard",
          "builder-simple"]

[exclude]
orchestrator = "Its value is Agent() dispatch, which Codex has no equivalent of."
planner = "Its planning depends on Agent(explore, librarian) fan-out."

[[substitutions]]
path = "skills/"
replace = "~/.agents/skills/"
project_replace = ".agents/skills/"

[[substitutions]]
path = "scripts/"
replace = "$NESCIO_HOME/scripts/"

[[substitutions]]
path = "memory/"
replace = "$NESCIO_HOME/memory/"

[[substitutions]]
path = "projects/"
phrase = "{PHRASE}"

[[rewrites]]
charter = "reviewer"
source = "{READ_ONLY_SENTENCE}"
replace = "On Claude Code `Edit` is disabled; on Codex that is advisory."

[[rewrites]]
charter = "reviewer"
source = "{SLUG_ASIDE}"
replace = ""

[[rewrites]]
charter = "explore"
source = "You cannot create files"
replace = "You must not create files (advisory on Codex)"

[verified_against]
codex_cli_version = "fixture-0.0.1"
doc_url = "https://example.invalid/codex"
date_verified = "2001-01-01"
note = "fixture stamp, not a real verification"
'''

TEMPLATE = '''<!-- note: fixture template -->
---
<!-- tier: builder -->
name: builder
description: "Fixture builder."
model: claude-opus-5-5
<!-- tier: builder-standard -->
name: builder-standard
description: "Fixture builder, standard."
model: claude-sonnet-5-5
<!-- tier: builder-simple -->
name: builder-simple
description: "Fixture builder, simple."
model: claude-haiku-5-5
<!-- end tier -->
tools: Read, Edit, Write, Bash, Grep, Glob
---

Build what the plan says and report to the orchestrator.
Read `~/.claude/skills/modular-design/SKILL.md`, then run
`python "$HOME/.claude/scripts/module_scan.py" --json`.
'''

CHARTERS = {
    "explore": ("claude-haiku-5-5", "Read, Bash, Grep, Glob", (
        "Find things.\n\n- **Read-only**: You cannot create files\n"
        "- Prior work: grep `~/.claude/projects/<project-slug>/*.jsonl` — they hold paths.\n"
        "- Notes live in ~/.claude/memory/repo/x/adr/.\n")),
    "librarian": ("claude-sonnet-5-5", "Read, Grep, WebFetch", (
        "Research.\nGrep ~/.claude/projects/<slug>/*.jsonl, then stop.\n")),
    "critic": ("claude-opus-5-5", "Read, Bash", "Challenge the plan; the orchestrator decides.\n"),
    "reviewer": ("claude-opus-5-5", "Read, Write, Bash", (
        f"Audit. {READ_ONLY_SENTENCE} Write is for your report.\n"
        f"- Transcripts live under `~/.claude/projects/<project-slug>/*.jsonl`{SLUG_ASIDE}. "
        "Grep them.\n- Read ~/.claude/memory/repo/x/ first.\n")),
    "orchestrator": ("claude-opus-5-5", None, "Dispatch the crew.\n"),
    "planner": ("claude-opus-5-5", "Read, Write", "Plan.\n"),
}


def _charter_text(name, model, tools, body, extra=""):
    lines = ["---", f"name: {name}", f'description: "Fixture {name}."', f"model: {model}"]
    if tools:
        lines.append(f"tools: {tools}")
    return "\n".join(lines) + f"\n{extra}---\n\n{body}"


def _run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = gen.main(argv)
    return rc, out.getvalue(), err.getvalue()


def _tree_digest(directory):
    return {p.relative_to(directory).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(directory.rglob("*")) if p.is_file()}


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="")


class _Fixture(unittest.TestCase):
    """A temp crew (`agents/`), a temp `mapping.toml`, and an output dir beside them."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.agents = self.tmp / "agents"
        template = self.agents / "_src" / "tiers.md.tmpl"
        _write(template, TEMPLATE)
        for path, text in render_tiers.rendered_charters(self.agents, template).items():
            _write(path, text)
        for name, (model, tools, body) in CHARTERS.items():
            _write(self.agents / f"{name}.md", _charter_text(name, model, tools, body))
        self.mapping = self.tmp / "mapping.toml"
        _write(self.mapping, MAPPING_TEXT)
        self.out = self.tmp / "out"

    def gen(self, *extra, out=None):
        return _run(["--agents-dir", str(self.agents), "--mapping", str(self.mapping),
                     "--out", str(out or self.out), *extra])

    def emitted(self, out=None):
        """{file name: (raw text, parsed table)} for everything in the output dir."""
        return {p.name: (p.read_text(encoding="utf-8"), tomllib.loads(p.read_text(encoding="utf-8")))
                for p in sorted((out or self.out).glob("*.toml"))}

    def instructions(self, name):
        return self.emitted()[f"{name}.toml"][1]["developer_instructions"]

    def edit_charter(self, name, transform):
        path = self.agents / f"{name}.md"
        _write(path, transform(path.read_text(encoding="utf-8")))
        return path

    def edit_mapping(self, transform):
        _write(self.mapping, transform(self.mapping.read_text(encoding="utf-8")))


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


class TestSubset(_Fixture):
    def test_dry_run_lists_the_subset_the_exclusions_and_no_unclassified(self):
        rc, out, err = self.gen("--dry-run")
        self.assertEqual(rc, 0, err)
        self.assertIn(f"emit ({len(SUBSET)}):", out)
        self.assertIn(f"exclude ({len(EXCLUDED)}):", out)
        self.assertIn("unclassified (0)", out)
        self.assertEqual(err, "")
        self.assertEqual(set(re.findall(r"^  (\S+)\.toml", out, re.MULTILINE)), set(SUBSET))
        reasons = dict(re.findall(r"^  (\S+) — (.+)$", out, re.MULTILINE))
        self.assertEqual(set(reasons), set(EXCLUDED))
        self.assertIn("Agent() dispatch", reasons["orchestrator"])
        self.assertFalse(self.out.exists(), "--dry-run wrote output")

    def test_writes_exactly_the_subset_with_exactly_the_codex_keys(self):
        rc, out, err = self.gen()
        self.assertEqual(rc, 0, err)
        files = self.emitted()
        self.assertEqual(set(files), {f"{n}.toml" for n in SUBSET})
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

    def test_refuses_to_write_into_a_codex_directory(self):
        target = self.tmp / ".codex" / "agents"
        rc, _, err = self.gen(out=target)
        self.assertEqual(rc, 2)
        self.assertIn("copy step", err)
        self.assertFalse(target.exists())

    def test_a_charter_in_neither_table_is_reported_unclassified(self):
        _write(self.agents / "newcomer.md", _charter_text("newcomer", "claude-opus-5-5", None, "x\n"))
        rc, out, err = self.gen("--dry-run")
        self.assertEqual(rc, 0)
        self.assertIn("unclassified (1)", out)
        self.assertIn("agents/newcomer.md is in neither [emit] nor [exclude]", err)

    def test_a_missing_declared_charter_is_an_error_not_a_silent_six(self):
        (self.agents / "librarian.md").rename(self.agents / "renamed-elsewhere.md")
        rc, _, err = self.gen()
        self.assertEqual(rc, 2)
        self.assertIn("'librarian'", err)
        self.assertIn("partial subset", err)
        self.assertFalse(self.out.exists())


class TestModels(_Fixture):
    def _models(self, out=None):
        return {name.removesuffix(".toml"): table.get("model")
                for name, (_, table) in self.emitted(out).items()}

    def test_each_tier_gets_its_codex_model(self):
        self.assertEqual(self.gen()[0], 0)
        self.assertEqual(self._models(), {n: CODEX_MODELS[tier] for n, tier in SUBSET.items()})

    def test_a_model_override_changes_exactly_that_tiers_files(self):
        self.assertEqual(self.gen()[0], 0)
        baseline = _tree_digest(self.out)
        for tier in ("complex", "standard", "simple"):
            with self.subTest(tier=tier):
                other = self.tmp / f"out-{tier}"
                self.assertEqual(self.gen(f"--model-{tier}", "codex-test-model", out=other)[0], 0)
                changed = {name for name, digest in _tree_digest(other).items()
                           if baseline[name] != digest}
                self.assertEqual(changed, {f"{n}.toml" for n, t in SUBSET.items() if t == tier})
                for name, model in self._models(other).items():
                    if f"{name}.toml" in changed:
                        self.assertEqual(model, "codex-test-model")

    def test_a_tier_without_a_model_emits_no_model_key(self):
        self.edit_mapping(lambda text: re.sub(r"(?m)^standard = .*\n", "", text))
        rc, _, err = self.gen()
        self.assertEqual(rc, 0, err)
        for name, model in self._models().items():
            with self.subTest(agent=name):
                if SUBSET[name] == "standard":
                    self.assertIsNone(model)
                    self.assertIn("inherited per Codex's resolution order",
                                  (self.out / f"{name}.toml").read_text(encoding="utf-8"))
                else:
                    self.assertEqual(model, CODEX_MODELS[SUBSET[name]])

    def test_older_allowed_claude_ids_map_by_family(self):
        self.edit_charter("critic", lambda t: re.sub(r"(?m)^model: .*$", "model: claude-opus-4-8", t, count=1))
        self.edit_charter("explore", lambda t: re.sub(r"(?m)^model: .*$", "model: claude-haiku-4-5[1m]",
                                                      t, count=1))
        self.assertEqual(self.gen()[0], 0)
        models = self._models()
        self.assertEqual(models["critic"], CODEX_MODELS["complex"])
        self.assertEqual(models["explore"], CODEX_MODELS["simple"])

    def test_an_unknown_claude_model_is_an_error(self):
        self.edit_charter("explore", lambda t: re.sub(r"(?m)^model: .*$", "model: claude-mystery-9", t, count=1))
        rc, _, err = self.gen()
        self.assertEqual(rc, 2)
        self.assertIn("unrecognised model 'claude-mystery-9'", err)

    def test_a_claude_id_is_never_accepted_as_a_codex_model(self):
        rc, _, err = self.gen("--model-simple", "claude-haiku-5-5")
        self.assertEqual(rc, 2)
        self.assertIn("must be a Codex model ID", err)


class TestTranslation(_Fixture):
    def setUp(self):
        super().setUp()
        rc, _, err = self.gen()
        self.assertEqual(rc, 0, err)
        self.files = self.emitted()

    def _instructions(self, name):
        return self.files[f"{name}.toml"][1]["developer_instructions"]

    def test_no_emitted_file_contains_a_claude_path(self):
        for filename, (text, _) in self.files.items():
            self.assertIsNone(_codex_toml.LEFTOVER_CLAUDE.search(text), filename)

    def test_path_classes_are_rewritten(self):
        builder = self._instructions("builder")
        self.assertIn("~/.agents/skills/modular-design/SKILL.md", builder)
        self.assertIn('python "$NESCIO_HOME/scripts/module_scan.py" --json', builder)
        self.assertIn("$NESCIO_HOME/memory/repo/x/", self._instructions("reviewer"))
        self.assertIn(PHRASE, self._instructions("explore"))

    def test_read_only_charters_get_the_instruction_and_writers_do_not(self):
        expected = {"explore": tr.READ_ONLY, "librarian": tr.READ_ONLY,
                    "critic": tr.READ_ONLY, "reviewer": tr.READ_ONLY_REPORT}
        for name in SUBSET:
            text, table = self.files[f"{name}.toml"]
            body = table["developer_instructions"]
            with self.subTest(agent=name):
                if name in expected:
                    self.assertTrue(body.startswith(expected[name]))
                    self.assertIn("Read-only is advisory", text)
                else:
                    self.assertNotIn(tr.READ_ONLY, body)
                    self.assertNotIn(tr.READ_ONLY_REPORT, body)
                    self.assertNotIn("Read-only is advisory", text)

    def test_charters_mentioning_the_orchestrator_get_the_note(self):
        marker = tr.ORCHESTRATOR_NOTE.split(":")[0]
        mentions = {"builder", "builder-standard", "builder-simple", "critic"}
        for name in SUBSET:
            with self.subTest(agent=name):
                self.assertEqual(marker in self._instructions(name), name in mentions)

    def test_every_file_carries_the_provenance_stamp(self):
        for filename, (text, _) in self.files.items():
            with self.subTest(file=filename):
                self.assertIn("# verified_against: fixture-0.0.1", text)
                self.assertIn("date_verified: 2001-01-01", text)
                self.assertIn("fixture stamp, not a real verification", text)
                self.assertIn("not been\n# tested in a real Codex install", text)
                self.assertIn("Reference harness: Claude Code", text)

    def test_frontmatter_comment_never_reaches_the_instructions(self):
        for filename, (_, table) in self.files.items():
            self.assertNotIn("Generated by scripts/render_tiers.py", table["developer_instructions"],
                             filename)

    def test_the_nescio_home_note_is_injected_once_and_only_where_it_applies(self):
        for name in SUBSET:
            body = self._instructions(name)
            with self.subTest(agent=name):
                fires = name in {"explore", "reviewer", "builder", "builder-standard",
                                 "builder-simple"}
                self.assertEqual(body.count(tr.NESCIO_HOME_NOTE), 1 if fires else 0)
        note = tr.NESCIO_HOME_NOTE
        self.assertIn("environment variable naming the Nescio checkout", note)
        self.assertIn("if it is unset, say so", note.lower())
        # librarian only has the transcripts phrase, which is not a $NESCIO_HOME path
        self.assertNotIn("$NESCIO_HOME", self._instructions("librarian"))


class TestRewrites(_Fixture):
    def test_scoped_rewrites_replace_the_exact_sentence_and_only_in_their_charter(self):
        self.assertEqual(self.gen()[0], 0)
        reviewer, explore = self.instructions("reviewer"), self.instructions("explore")
        self.assertNotIn(READ_ONLY_SENTENCE, reviewer)
        self.assertIn("On Claude Code `Edit` is disabled; on Codex that is advisory.", reviewer)
        self.assertNotIn("slug is a sanitized form", reviewer)
        self.assertIn(f"{PHRASE}. Grep them.", reviewer)  # dropped aside leaves no stray space
        self.assertIn("You must not create files (advisory on Codex)", explore)
        self.assertNotIn("You cannot create files", explore)

    def test_a_rewrite_for_another_charter_is_not_applied(self):
        self.edit_charter("critic", lambda t: t + "You cannot create files\n")
        self.assertEqual(self.gen()[0], 0)
        self.assertIn("You cannot create files", self.instructions("critic"))

    def test_a_global_rewrite_applies_everywhere_and_in_order(self):
        self.edit_mapping(lambda t: t.replace("[verified_against]", '''[[rewrites]]
source = "Challenge the plan"
replace = "Question the plan"

[[rewrites]]
source = "Question the plan"
replace = "Stress the plan"

[verified_against]'''))
        rc, _, err = self.gen()
        self.assertEqual(rc, 0, err)
        self.assertIn("Stress the plan;", self.instructions("critic"))

    def test_a_vanished_source_warns_and_still_succeeds(self):
        self.edit_charter("explore", lambda t: t.replace("You cannot create files", "No writing"))
        rc, _, err = self.gen()
        self.assertEqual(rc, 0, err)
        self.assertIn("warning: [[rewrites]] source no longer appears in explore", err)
        self.assertIn("You cannot create files", err)
        self.assertEqual(err.count("warning"), 1)

    def test_a_vanished_global_source_and_an_unemitted_charter_warn(self):
        self.edit_mapping(lambda t: t.replace("[verified_against]", '''[[rewrites]]
source = "text that is nowhere"
replace = "x"

[[rewrites]]
charter = "planner"
source = "Plan."
replace = "x"

[verified_against]'''))
        rc, _, err = self.gen()
        self.assertEqual(rc, 0, err)
        self.assertIn("any emitted charter", err)
        self.assertIn("names charter 'planner', which is not in [emit]", err)

    def test_warnings_also_show_under_check(self):
        self.edit_charter("explore", lambda t: t.replace("You cannot create files", "No writing"))
        self.assertEqual(self.gen()[0], 0)
        rc, _, err = self.gen("--check")
        self.assertEqual(rc, 0, err)
        self.assertIn("warning: [[rewrites]] source no longer appears", err)

    def test_invalid_rewrite_entries_are_refused(self):
        for entry in ('replace = "x"', 'source = "a"', 'source = ""\nreplace = "x"',
                      'source = "a"\nreplace = "see ~/.claude"',
                      'source = "a"\nreplace = "x"\ncharter = ""'):
            with self.subTest(entry=entry):
                self.edit_mapping(lambda t, e=entry: t.replace(
                    "[verified_against]", f"[[rewrites]]\n{e}\n\n[verified_against]"))
                rc, _, err = self.gen()
                self.assertEqual(rc, 2)
                self.assertIn("[[rewrites]] entry", err)
                _write(self.mapping, MAPPING_TEXT)


class TestSubstitution(_Fixture):
    """The probe rows: spellings the substitution pass must map, or refuse."""

    def setUp(self):
        super().setUp()
        self.subs = _codex_toml.load_mapping(self.mapping)["substitutions"]

    def sub(self, text):
        return tr.substitute(text, self.subs)

    def test_a_phrase_keeps_the_punctuation_after_the_path(self):
        self.assertEqual(self.sub("grep ~/.claude/projects/<slug>/*.jsonl, then stop."),
                         f"grep {PHRASE}, then stop.")
        self.assertEqual(self.sub("see (~/.claude/projects/foo)."), f"see ({PHRASE}).")
        self.assertEqual(self.sub("is it ~/.claude/projects/a/b?"), f"is it {PHRASE}?")
        self.assertEqual(self.sub("at ~/.claude/projects/a/b/ here"), f"at {PHRASE} here")

    def test_a_backtick_quoted_phrase_takes_its_backticks(self):
        self.assertEqual(self.sub("at `~/.claude/projects/<slug>/*.jsonl` — they hold"),
                         f"at {PHRASE} — they hold")
        self.assertEqual(self.sub("at `$HOME/.claude/projects/x.` ok"), f"at {PHRASE} ok")

    def test_home_and_project_level_skills_go_to_different_codex_directories(self):
        self.assertEqual(self.sub("see ~/.claude/skills/x"), "see ~/.agents/skills/x")
        self.assertEqual(self.sub("see $HOME/.claude/skills/x"), "see ~/.agents/skills/x")
        self.assertEqual(self.sub("see ${HOME}/.claude/skills/x"), "see ~/.agents/skills/x")
        self.assertEqual(self.sub("project-level .claude/skills/x"), "project-level .agents/skills/x")
        self.assertEqual(self.sub("`.claude/skills/x/SKILL.md`"), "`.agents/skills/x/SKILL.md`")
        self.assertEqual(self.sub("(.claude/skills/x)"), "(.agents/skills/x)")

    def test_a_substitution_without_project_replace_serves_every_spelling(self):
        self.assertEqual(self.sub("~/.claude/memory/a and .claude/memory/b and $HOME/.claude/scripts/c"),
                         "$NESCIO_HOME/memory/a and $NESCIO_HOME/memory/b and "
                         "$NESCIO_HOME/scripts/c")

    def test_a_claude_directory_inside_another_path_is_left_for_the_guard(self):
        for text in ("path /home/u/.claude/skills/x", "at C:/Users/u/.claude/skills/x",
                     "in foo.claude/skills/x", "at x/.claude/projects/y"):
            with self.subTest(text=text):
                self.assertEqual(self.sub(text), text)
                with self.assertRaisesRegex(gen.GenerationError, "unmapped `.claude` path"):
                    tr.translate(text, 1, "agents/x.md", self.subs)

    def test_bare_and_windows_spellings_are_caught_by_the_guard(self):
        for text in ("installs into `~/.claude`", r"C:\Users\u\.claude\skills\x", "see ~/.claude.",
                     "uses $HOME/.claude then", ".claude/settings.json is unmapped"):
            with self.subTest(text=text):
                with self.assertRaisesRegex(gen.GenerationError, r"unmapped `\.claude` path"):
                    tr.translate(text, 1, "agents/x.md", self.subs)

    def test_names_that_merely_start_with_claude_pass_the_guard(self):
        text = "`.claudeignore` and CLAUDE.md and claude.json"
        self.assertEqual(tr.translate(text, 1, "agents/x.md", self.subs), text)

    def test_the_guard_names_charter_and_line_for_a_windows_path(self):
        path = self.edit_charter("critic", lambda t: t + "\nOn Windows: C:\\Users\\u\\.claude\\skills\\x\n")
        rc, _, err = self.gen()
        self.assertEqual(rc, 2)
        self.assertIn(f"agents/{path.name} line", err)
        self.assertIn("unmapped `.claude` path", err)

    def test_invalid_substitution_entries_are_refused(self):
        for entry in ('path = "x/"\nphrase = "a"\nproject_replace = "b"',
                      'path = "x/"\nreplace = "see .claude/z"',
                      'path = "x/"\nreplace = "a"\nproject_replace = "~/.claude"',
                      'path = "x/"\nreplace = "a"\nproject_replace = 3',
                      'path = "x"\nreplace = "a"'):
            with self.subTest(entry=entry):
                self.edit_mapping(lambda t, e=entry: t.replace(
                    "[verified_against]", f"[[substitutions]]\n{e}\n\n[verified_against]"))
                rc, _, err = self.gen()
                self.assertEqual(rc, 2, err)
                self.assertIn("[[substitutions]] entry", err)
                _write(self.mapping, MAPPING_TEXT)


class TestRefusals(_Fixture):
    def test_an_unmapped_claude_path_fails_naming_charter_and_line(self):
        path = self.edit_charter("critic", lambda t: t + "\nSee `~/.claude/foo/bar.md` first.\n")
        line = path.read_text(encoding="utf-8").split("\n").index("See `~/.claude/foo/bar.md` first.") + 1
        rc, _, err = self.gen()
        self.assertEqual(rc, 2)
        self.assertIn(f"agents/{path.name} line {line}: unmapped `.claude` path", err)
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


class TestCheck(_Fixture):
    def test_check_passes_on_fresh_output_and_names_the_fix_on_drift(self):
        self.assertEqual(self.gen()[0], 0)
        self.assertEqual(self.gen("--check")[0], 0)
        target = self.out / "critic.toml"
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


class TestReadOnly(_Fixture):
    def test_read_only_derives_from_edit(self):
        self.assertEqual(tr.read_only_instruction("Read, Bash, Grep"), tr.READ_ONLY)
        self.assertEqual(tr.read_only_instruction("Read, Write, Bash"), tr.READ_ONLY_REPORT)
        self.assertIsNone(tr.read_only_instruction("Read, Edit, Write"))
        self.assertIsNone(tr.read_only_instruction(None))

    def test_tools_are_split_respecting_parentheses(self):
        self.assertEqual(tr.tool_names("Read, Agent(explore, librarian), Bash(git log:*), Edit"),
                         {"Read", "Agent", "Bash", "Edit"})
        self.assertEqual(tr.tool_names(None), set())
        self.assertEqual(tr.tool_names("Read, Agent(a, b"), {"Read", "Agent"})
        # the commas inside Agent(...) must not turn "librarian)" into a tool called Edit
        self.assertEqual(tr.read_only_instruction("Read, Agent(explore, Edit)"), tr.READ_ONLY)

    def test_multiedit_counts_as_edit(self):
        self.assertIsNone(tr.read_only_instruction("Read, MultiEdit"))
        self.assertEqual(tr.read_only_instruction("Read, Write", "MultiEdit"), tr.READ_ONLY_REPORT)

    def test_disallowed_tools_withdraw_edit_and_write(self):
        self.assertEqual(tr.read_only_instruction("Read, Edit, Write", "Edit"), tr.READ_ONLY_REPORT)
        self.assertEqual(tr.read_only_instruction("Read, Edit, Write", "Edit, Write"), tr.READ_ONLY)
        self.assertEqual(tr.read_only_instruction(None, "Edit"), tr.READ_ONLY_REPORT)
        self.assertEqual(tr.read_only_instruction(None, "Edit, Write"), tr.READ_ONLY)
        self.assertIsNone(tr.read_only_instruction("Read, Edit", "Agent"))
        self.assertIsNone(tr.read_only_instruction(None, "Agent(explore)"))

    def test_a_charter_with_disallowed_edit_gets_the_instruction_end_to_end(self):
        self.edit_charter("librarian", lambda t: t.replace("tools: Read, Grep, WebFetch",
                                                           "tools: Read, Edit, Write\ndisallowedTools:\n  - Edit"))
        rc, _, err = self.gen()
        self.assertEqual(rc, 0, err)
        text = self.emitted()["librarian.toml"][0]
        self.assertTrue(self.instructions("librarian").startswith(tr.READ_ONLY_REPORT))
        self.assertIn("disallowedTools: Edit", text)
        self.assertIn("Read-only is advisory", text)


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
            "hooks:\n  - one\ntools: Read, Grep\n---\n\n# Body\n\ntext\n")
        self.assertEqual(charter.fields, {"name": "sample", "model": "claude-opus-5-5",
                                          "description": 'Quoted "value" — with a dash',
                                          "tools": "Read, Grep"})
        self.assertEqual(charter.body, "# Body\n\ntext\n")
        self.assertEqual(charter.body_line, 14)

    def test_disallowed_tools_may_be_plain_flow_or_a_block_list(self):
        head, tail = "---\nname: x\ndescription: d\n", "---\nbody\n"
        for given, expected in (("disallowedTools: Edit, Write\n", "Edit, Write"),
                                ("disallowedTools: [Edit, 'Write']\n", "Edit, Write"),
                                ("disallowedTools:\n  - Edit\n  - \"Agent(a, b)\"\n", "Edit, Agent(a, b)"),
                                ("disallowedTools:\n", None)):
            with self.subTest(given=given):
                self.assertEqual(self._parse(head + given + tail).fields.get("disallowedTools"), expected)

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
