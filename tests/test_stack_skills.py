# tests/test_stack_skills.py
"""Pin the stack-skill wiring.

A *stack skill* is framework knowledge shipped as a skill rather than as an
agent. Nothing invokes it through the `Skill` tool — no subagent allowlist
grants that tool — so the whole delivery route is prose:

1. the orchestrator detects the stack and names matching skills in the
   Discovery Brief's `## Stack` section (or, for Trivial work that skips
   DISCOVER, in a one-line `Stack skills:` in the dispatch);
2. the builders and test-writer read each named skill *by path* from
   `~/.claude/skills/<name>/SKILL.md`, and say which ones they read in a
   `<stack-skills-read>` field of their report;
3. the skill itself gates on detection, defers to existing code and the
   lockfile, and disclaims authority over pins newer than its verified table.

Every link is a sentence in a markdown file. If one rots, nothing errors: the
builder simply stops reading the skill, or the orchestrator stops naming it,
and the eval can no longer tell "the skill did not help" from "the skill was
never read". These tests key on stable anchors — the path template, the tag,
the headings — so rewording passes and removal fails. The builder tiers are
the exception: their pointer and output field must be *identical*, because the
tiers are one charter at three prices (see `TestBuilderTierParity` in
`test_agent_definitions.py`).
"""

import datetime
import re
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import apply_theme  # noqa: E402
from _crew_common import TIERED_AGENTS, themed_name  # noqa: E402

AGENTS_DIR = ROOT / "agents"
SKILLS_DIR = ROOT / "skills"

BUILDER_TIERS = ("builder",) + TIERED_AGENTS
TEST_WRITER = "test-writer"
STACK_READERS = BUILDER_TIERS + (TEST_WRITER,)
ORCHESTRATOR = "orchestrator"

#: The route by which every reader reaches a stack skill. Written as a
#: template, `<name>` literal, because the charters name no particular skill.
STACK_SKILL_PATH_TEMPLATE = "~/.claude/skills/<name>/SKILL.md"

#: The report field that lets an eval separate "read and unhelpful" from
#: "never read".
STACK_SKILLS_READ_OPEN = "<stack-skills-read>"
STACK_SKILLS_READ_CLOSE = "</stack-skills-read>"

#: The brief section and the one-line dispatch form that carry skill names.
STACK_SECTION_HEADING = "## Stack"
STACK_SKILLS_LINE = "Stack skills:"

#: The method step a reader orients in. The pointer must sit here — the
#: output field says "the stack skills you read in step 1".
STEP_ONE_RE = re.compile(r"^### 1\. ", re.MULTILINE)
STEP_TWO_RE = re.compile(r"^### 2\. ", re.MULTILINE)

#: Precedence, in order, as one phrase: only punctuation and whitespace may sit
#: between the three ranks, so a wrap or a changed comma passes but inserting,
#: dropping or reordering a rank fails. Applied to whitespace-collapsed text.
PRECEDENCE_RE = re.compile(
    r"existing code first\W+lockfile second\W+skill third", re.IGNORECASE
)

#: The source the three builder tiers are rendered from. A pin on the rendered
#: charters alone would let the template drift until the next render.
TIERS_TEMPLATE_FILE = AGENTS_DIR / "_src" / "tiers.md.tmpl"

FASTAPI_SKILL = "python-fastapi"
FASTAPI_SKILL_FILE = SKILLS_DIR / FASTAPI_SKILL / "SKILL.md"
FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n", re.S)


def _themed(functional_name):
    """On-disk name under the theme currently applied (instances may theme)."""
    theme = (
        "philosophers"
        if apply_theme.detect_theme(AGENTS_DIR) == "philosophers"
        else "functional"
    )
    return themed_name(functional_name, theme)


def _agent_text(functional_name):
    return (AGENTS_DIR / f"{_themed(functional_name)}.md").read_text(encoding="utf-8")


def _tiers_template_text():
    return TIERS_TEMPLATE_FILE.read_text(encoding="utf-8")


def _skill_text():
    return FASTAPI_SKILL_FILE.read_text(encoding="utf-8")


def _plain(text):
    """Whitespace collapsed, markdown emphasis and code ticks dropped.

    So a concept pin survives a hard wrap, a bold added or removed, or a
    backticked identifier — and still fails when the concept itself goes.
    """
    return " ".join(text.replace("*", "").replace("`", "").split())


def _numbered_rules(section):
    """`{number: collapsed text}` for a markdown ordered list."""
    parts = re.split(r"^\s*(\d+)\.\s", section, flags=re.MULTILINE)
    return {int(num): _plain(body) for num, body in zip(parts[1::2], parts[2::2])}


def _table_rows(section):
    """Markdown table rows (header and separator included), collapsed."""
    return [_plain(line) for line in section.splitlines() if line.startswith("|")]


def _paragraphs(text):
    """Blank-line separated blocks, each with whitespace collapsed.

    Collapsed so an assertion never depends on where a hard wrap falls.
    """
    return [" ".join(block.split()) for block in re.split(r"\n\s*\n", text) if block.strip()]


def _clauses(text):
    """Sentences and `;`-separated clauses of already-collapsed text.

    Splits only where `.` or `;` is followed by whitespace, so a dotted name
    such as `manager.app` stays whole.
    """
    return [c for c in re.split(r"(?<=[.;])\s+", text) if c.strip()]


def _section(text, heading_re, level="## "):
    """From the first match of `heading_re` up to the next heading of `level`."""
    match = heading_re.search(text)
    if match is None:
        return None
    end = text.find(f"\n{level}", match.end())
    return text[match.start() : end if end != -1 else len(text)]


class TestStackSkillPointer(unittest.TestCase):
    """Builders and test-writer read named stack skills by path."""

    def _pointer_paragraphs(self, functional_name):
        return [
            p
            for p in _paragraphs(_agent_text(functional_name))
            if STACK_SKILL_PATH_TEMPLATE in p
        ]

    def test_every_reader_names_the_stack_skill_path(self):
        for name in STACK_READERS:
            with self.subTest(agent=name):
                self.assertTrue(
                    self._pointer_paragraphs(name),
                    f"{name}: does not name {STACK_SKILL_PATH_TEMPLATE}. No "
                    f"subagent allowlist grants `Skill`, so the path is the only "
                    f"route by which this agent can reach a stack skill.",
                )

    def test_the_pointer_names_both_carriers_of_skill_names(self):
        """The brief's Stack section, and the one-line Trivial-path form.

        Trivial work skips DISCOVER and so has no brief; if the pointer named
        only the brief, a `Stack skills:` line in a Trivial dispatch would be
        read by nobody.
        """
        for name in STACK_READERS:
            with self.subTest(agent=name):
                pointer = " ".join(self._pointer_paragraphs(name))
                self.assertIn(
                    "**Stack**",
                    pointer,
                    f"{name}: the stack-skill pointer does not name the Discovery "
                    f"Brief's Stack section",
                )
                self.assertIn(
                    f"`{STACK_SKILLS_LINE}",
                    pointer,
                    f"{name}: the stack-skill pointer does not name the one-line "
                    f"`{STACK_SKILLS_LINE}` form the Trivial path dispatches",
                )

    def test_the_pointer_states_the_precedence(self):
        """Existing code, then lockfile, then skill — never the skill first."""
        for name in STACK_READERS:
            with self.subTest(agent=name):
                pointer = " ".join(self._pointer_paragraphs(name))
                self.assertRegex(
                    pointer,
                    PRECEDENCE_RE,
                    f"{name}: the stack-skill pointer does not state the "
                    f"precedence 'existing code first, lockfile second, skill "
                    f"third' — without it a skill reads as licence to rewrite",
                )

    def test_the_tiers_template_states_the_precedence(self):
        """The rendered builders inherit the phrase from this template."""
        pointer = " ".join(
            p
            for p in _paragraphs(_tiers_template_text())
            if STACK_SKILL_PATH_TEMPLATE in p
        )
        self.assertTrue(
            pointer,
            f"{TIERS_TEMPLATE_FILE.name}: no stack-skill pointer naming "
            f"{STACK_SKILL_PATH_TEMPLATE}",
        )
        self.assertRegex(
            pointer,
            PRECEDENCE_RE,
            f"{TIERS_TEMPLATE_FILE.name}: the stack-skill pointer does not state "
            f"'existing code first, lockfile second, skill third' — the next "
            f"render would drop it from every builder tier",
        )

    def test_the_pointer_sits_in_the_orientation_step(self):
        """Step 1 is where reading happens; the report field cites step 1."""
        for name in STACK_READERS:
            with self.subTest(agent=name):
                text = _agent_text(name)
                start = STEP_ONE_RE.search(text)
                end = STEP_TWO_RE.search(text)
                self.assertIsNotNone(start, f"{name}: no `### 1.` method step")
                self.assertIsNotNone(end, f"{name}: no `### 2.` method step")
                step_one = text[start.start() : end.start()]
                self.assertIn(
                    STACK_SKILL_PATH_TEMPLATE,
                    step_one,
                    f"{name}: the stack-skill pointer is not inside method step "
                    f"1, but `{STACK_SKILLS_READ_OPEN}` reports skills 'read in "
                    f"step 1'",
                )

    def test_the_builder_tiers_carry_identical_pointer_wording(self):
        """Wherever in the file it sits, the pointer must not drift by tier."""
        base = BUILDER_TIERS[0]
        expected = self._pointer_paragraphs(base)
        self.assertTrue(
            expected,
            f"{base}: no stack-skill pointer — the parity comparison below "
            f"would assert nothing",
        )
        for name in BUILDER_TIERS[1:]:
            with self.subTest(agent=name):
                self.assertEqual(
                    self._pointer_paragraphs(name),
                    expected,
                    f"{name}: its stack-skill pointer has drifted from `{base}`",
                )


class TestStackSkillsReadField(unittest.TestCase):
    """Each reader reports which stack skills it read, or `none`."""

    def _result_block(self, functional_name):
        text = _agent_text(functional_name)
        start = text.find("<result>")
        end = text.find("</result>", start)
        self.assertNotEqual(start, -1, f"{functional_name}: no `<result>` block")
        self.assertNotEqual(end, -1, f"{functional_name}: `<result>` never closed")
        return text[start:end]

    def _field(self, functional_name):
        block = self._result_block(functional_name)
        start = block.find(STACK_SKILLS_READ_OPEN)
        end = block.find(STACK_SKILLS_READ_CLOSE, start)
        if start == -1 or end == -1:
            return None
        return block[start : end + len(STACK_SKILLS_READ_CLOSE)]

    def test_every_reader_reports_its_stack_skills(self):
        for name in STACK_READERS:
            with self.subTest(agent=name):
                field = self._field(name)
                self.assertIsNotNone(
                    field,
                    f"{name}: its `<result>` block has no "
                    f"{STACK_SKILLS_READ_OPEN}...{STACK_SKILLS_READ_CLOSE} field — "
                    f"an eval cannot tell 'did not help' from 'never read'",
                )
                self.assertIn(
                    '"none"',
                    field,
                    f"{name}: {STACK_SKILLS_READ_OPEN} does not say to write "
                    f'"none" when no skill was named — an empty field is '
                    f"ambiguous",
                )

    def test_the_builder_tiers_carry_an_identical_field(self):
        base = BUILDER_TIERS[0]
        expected = self._field(base)
        self.assertIsNotNone(
            expected,
            f"{base}: no {STACK_SKILLS_READ_OPEN} field — the parity comparison "
            f"below would assert nothing",
        )
        for name in BUILDER_TIERS[1:]:
            with self.subTest(agent=name):
                self.assertEqual(
                    self._field(name),
                    expected,
                    f"{name}: its {STACK_SKILLS_READ_OPEN} field has drifted from "
                    f"`{base}`",
                )


class TestOrchestratorStackSection(unittest.TestCase):
    """The orchestrator detects the stack and names skills in the brief."""

    BRIEF_TEMPLATE_RE = re.compile(
        r"```markdown\n# Discovery Brief:.*?\n```", re.DOTALL
    )

    def setUp(self):
        self.text = _agent_text(ORCHESTRATOR)
        self.paragraphs = _paragraphs(self.text)

    def _template(self):
        match = self.BRIEF_TEMPLATE_RE.search(self.text)
        self.assertIsNotNone(
            match,
            "orchestrator: no ```markdown fenced `# Discovery Brief:` template",
        )
        return match.group(0)

    def test_the_brief_template_has_a_stack_section_with_a_skills_line(self):
        template = self._template()
        lines = template.splitlines()
        self.assertIn(
            STACK_SECTION_HEADING,
            [line.rstrip() for line in lines],
            f"orchestrator: the Discovery Brief template has no "
            f"`{STACK_SECTION_HEADING}` section",
        )
        start = [line.rstrip() for line in lines].index(STACK_SECTION_HEADING)
        section = []
        for line in lines[start + 1 :]:
            if line.startswith("## ") or line.startswith("```"):
                break
            section.append(line)
        self.assertTrue(
            any(line.startswith(STACK_SKILLS_LINE) for line in section),
            f"orchestrator: the template's `{STACK_SECTION_HEADING}` section has "
            f"no `{STACK_SKILLS_LINE}` line — builders are told to read the skills "
            f"it names",
        )

    #: The sentence that defines the digest: from the bold anchor to its full
    #: stop. Its enumerated contents are what the orchestrator inlines.
    DIGEST_RULE_RE = re.compile(r"\*\*digest\*\*([^.]*)\.")

    def test_the_digest_carries_the_stack_section(self):
        """The digest, not the file, is what reaches every dispatch.

        Pinned on the defining sentence's own list of contents, not on the
        paragraph: "Stack" elsewhere in that paragraph must not satisfy it.
        """
        contents = [
            match.group(1)
            for p in self.paragraphs
            for match in self.DIGEST_RULE_RE.finditer(p)
        ]
        self.assertTrue(
            contents,
            "orchestrator: no sentence defines the **digest** — anchor gone",
        )
        self.assertTrue(
            any(re.search(r"\bStack\b", c) for c in contents),
            f"orchestrator: the digest's enumerated contents {contents!r} omit "
            f"the Stack section, so builders never see the skill names the "
            f"brief records",
        )

    def test_stack_skills_come_from_the_user_skills_dir_never_the_project(self):
        """In a user's project, `skills/` is *their* folder, not the crew's."""
        rules = [p for p in self.paragraphs if STACK_SKILL_PATH_TEMPLATE in p]
        self.assertTrue(
            rules,
            f"orchestrator: does not say stack skills are listed from "
            f"{STACK_SKILL_PATH_TEMPLATE}",
        )
        self.assertTrue(
            any("never" in p and "`skills/`" in p for p in rules),
            "orchestrator: the stack-skill source rule does not exclude the "
            "project's own `skills/` directory",
        )

    def test_the_trivial_path_dispatches_a_stack_skills_line(self):
        """Trivial skips DISCOVER, so it must carry the line in the dispatch."""
        self.assertTrue(
            any(
                "Trivial" in p and f"`{STACK_SKILLS_LINE}" in p
                for p in self.paragraphs
            ),
            f"orchestrator: no rule passes a one-line `{STACK_SKILLS_LINE}` on "
            f"the Trivial path, which has no Discovery Brief to carry it",
        )


class TestPythonFastapiSkill(unittest.TestCase):
    """The pilot stack skill: gated, deferential, dated."""

    def setUp(self):
        self.assertTrue(
            FASTAPI_SKILL_FILE.is_file(), f"{FASTAPI_SKILL_FILE} does not exist"
        )
        self.text = _skill_text()

    def _heading(self, pattern):
        return re.compile(rf"^## {pattern}", re.MULTILINE)

    def test_frontmatter_name_matches_the_folder(self):
        """The orchestrator lists skills by folder name; the two must agree."""
        match = FRONTMATTER_RE.match(self.text)
        self.assertIsNotNone(match, f"{FASTAPI_SKILL}: no frontmatter block")
        frontmatter = yaml.safe_load(match.group(1))
        self.assertEqual(frontmatter.get("name"), FASTAPI_SKILL)

    def test_the_skill_has_its_required_sections(self):
        for heading in ("The gate", "Precedence and scope", "Traps", "Defaults"):
            with self.subTest(heading=heading):
                self.assertRegex(
                    self.text,
                    self._heading(re.escape(heading)),
                    f"{FASTAPI_SKILL}: no `## {heading}` section",
                )

    def test_the_verified_heading_carries_an_iso_date(self):
        """Presence and format only — never age, so no calendar-driven failure."""
        match = re.search(
            r"^## Verified as of (\d{4}-\d{2}-\d{2})\s*$", self.text, re.MULTILINE
        )
        self.assertIsNotNone(
            match,
            f"{FASTAPI_SKILL}: no `## Verified as of YYYY-MM-DD` heading — a "
            f"reader cannot tell how stale the version table is",
        )
        datetime.date.fromisoformat(match.group(1))

    def _required_section(self, heading):
        section = _section(self.text, self._heading(re.escape(heading)))
        self.assertIsNotNone(section, f"{FASTAPI_SKILL}: no `## {heading}` section")
        return section

    def _precedence_rules(self):
        rules = _numbered_rules(self._required_section("Precedence and scope"))
        self.assertTrue(
            rules, f"{FASTAPI_SKILL}: the precedence section is not a numbered list"
        )
        return rules

    def _newer_pin_rule(self):
        rules = [r for r in self._precedence_rules().values() if "newer" in r.lower()]
        self.assertEqual(
            len(rules),
            1,
            f"{FASTAPI_SKILL}: expected exactly one precedence rule about a pin "
            f"newer than the verified table, found {len(rules)}",
        )
        return rules[0].lower()

    def test_precedence_ranks_existing_code_then_lockfile_then_skill(self):
        """Rule 1: existing code wins. Rule 2: the lockfile wins over the skill.

        The same order the readers' pointer states as 'existing code first,
        lockfile second, skill third' — here as the first two numbered rules,
        so swapping them, or letting the skill outrank the lockfile, fails.
        """
        rules = self._precedence_rules()
        self.assertRegex(
            rules.get(1, ""),
            re.compile(r"\bexisting code wins\b", re.IGNORECASE),
            f"{FASTAPI_SKILL}: precedence rule 1 does not say existing code wins",
        )
        self.assertRegex(
            rules.get(2, ""),
            re.compile(r"\blockfile wins over (this|the) skill\b", re.IGNORECASE),
            f"{FASTAPI_SKILL}: precedence rule 2 does not rank the lockfile above "
            f"the skill",
        )

    def test_a_newer_pin_keeps_shipped_trap_rows(self):
        """A newer pin must not discard traps for releases that already shipped."""
        rule = self._newer_pin_rule()
        self.assertRegex(
            rule,
            r"at or below the verified version[^.]*\bstill apply\b",
            f"{FASTAPI_SKILL}: the newer-pin rule does not keep trap rows at or "
            f"below the verified version — a newer pin would silence every trap",
        )

    def test_a_newer_pin_gives_no_authority_beyond_the_verified_version(self):
        rule = self._newer_pin_rule()
        self.assertRegex(
            rule,
            r"\bafter the verified version\b[^.]*\bno authority\b",
            f"{FASTAPI_SKILL}: the newer-pin rule does not deny the skill "
            f"authority over releases after the verified version",
        )

    def test_the_gate_requires_fastapi(self):
        gate = _plain(self._required_section("The gate"))
        self.assertRegex(
            gate,
            re.compile(r"\bapplies only when the project uses FastAPI\b", re.I),
            f"{FASTAPI_SKILL}: the gate does not restrict the skill to projects "
            f"that use FastAPI",
        )

    def test_the_gate_has_no_carve_out_for_pydantic_or_sqlalchemy_only(self):
        """A Pydantic-only or SQLAlchemy-only project is out of scope, whole.

        An earlier draft let 'the rows that name those packages' through for
        such projects; this pins that no exception survives — neither inside
        the out-of-scope sentence nor as a separate sentence anywhere in the
        gate ("Such a project may still apply the Pydantic rows.").
        """
        clauses = _clauses(_plain(self._required_section("The gate")))
        sentences = [
            s for s in clauses if "Pydantic-only" in s or "SQLAlchemy-only" in s
        ]
        self.assertTrue(
            sentences,
            f"{FASTAPI_SKILL}: the gate does not address Pydantic-only or "
            f"SQLAlchemy-only projects",
        )
        for sentence in sentences:
            with self.subTest(sentence=sentence):
                self.assertIn("Pydantic-only", sentence)
                self.assertIn("SQLAlchemy-only", sentence)
                self.assertRegex(sentence, r"\bout of scope\b")
                self.assertNotRegex(
                    sentence,
                    re.compile(r"\b(except|unless|but)\b", re.I),
                    f"{FASTAPI_SKILL}: the gate carves an exception out of "
                    f"'out of scope' for non-FastAPI projects",
                )
        carve_outs = [s for s in clauses if self._is_gate_carve_out(s)]
        self.assertEqual(
            carve_outs,
            [],
            f"{FASTAPI_SKILL}: the gate lets a non-FastAPI project back into "
            f"scope — a Pydantic-only or SQLAlchemy-only project must stop at "
            f"the gate",
        )

    #: A clause that points back at the non-FastAPI projects the gate excludes.
    _NON_FASTAPI_REF = re.compile(
        r"Pydantic-only|SQLAlchemy-only|\bnon-FastAPI\b|\bwithout FastAPI\b"
        r"|\b(such|those|these|that) (an? )?projects?\b|\b(any|all) projects?\b",
        re.I,
    )
    #: Words that grant such a project something back.
    _GRANT = re.compile(
        r"\b(may|can|could|still|except|unless|but|however|nonetheless"
        r"|although|though|also)\b",
        re.I,
    )
    #: Phrases that are a carve-out on their own, whatever they refer to.
    _UNCONDITIONAL = re.compile(
        r"\b(regardless of|even without|even if|even when|whether or not)\b", re.I
    )

    def _is_gate_carve_out(self, clause):
        """True if a gate clause lets a project without FastAPI use the skill."""
        if self._UNCONDITIONAL.search(clause):
            return True
        return bool(self._NON_FASTAPI_REF.search(clause) and self._GRANT.search(clause))

    def test_the_description_scopes_the_skill_to_fastapi(self):
        """The description is what a reader sees before the gate."""
        match = FRONTMATTER_RE.match(self.text)
        self.assertIsNotNone(match, f"{FASTAPI_SKILL}: no frontmatter block")
        description = yaml.safe_load(match.group(1)).get("description", "")
        self.assertRegex(
            description,
            r"\bonly\b[^.]*\buses FastAPI\b",
            f"{FASTAPI_SKILL}: the description does not scope the skill to "
            f"projects that use FastAPI",
        )

    def _silent_traps(self):
        """The bullet list before the first `###` subsection of `## Traps`."""
        traps = self._required_section("Traps")
        intro = traps.split("\n### ", 1)[0]
        bullets = [_plain(line[2:]) for line in intro.splitlines() if line.startswith("- ")]
        self.assertTrue(
            bullets, f"{FASTAPI_SKILL}: the Traps section lists no silent traps"
        )
        return bullets

    def test_orm_mode_is_flagged_as_silently_ignored(self):
        self.assertTrue(
            any(
                "orm_mode" in b and re.search(r"\bignored\b", b, re.I)
                for b in self._silent_traps()
            ),
            f"{FASTAPI_SKILL}: the silent-traps list does not say `orm_mode` is "
            f"ignored on Pydantic v2",
        )
        rows = [
            r
            for r in _table_rows(self._required_section("Traps"))
            if r.startswith("| orm_mode |")
        ]
        self.assertEqual(len(rows), 1, f"{FASTAPI_SKILL}: no `orm_mode` table row")
        self.assertRegex(
            rows[0],
            re.compile(r"\bignored\b", re.I),
            f"{FASTAPI_SKILL}: the `orm_mode` row does not flag it as ignored — "
            f"read as 'works, warns', the setting silently never applies",
        )

    #: "Not unused" / "do not prune", in either order: a negation and the
    #: unused-or-prune idea in one clause.
    _NOT_UNUSED = re.compile(
        r"\b(not|never|n't)\b[^.;]*\b(unused|prun\w*|remov\w*|drop\w*|delet\w*)"
        r"|\b(unused|prun\w*)\b[^.;]*\b(is|are) not\b",
        re.I,
    )
    #: TestClient importing httpx2 — the reason it only looks unused.
    _TESTCLIENT_IMPORTS = re.compile(
        r"\bTestClient\b[^.;]*\bimports?\b|\bimported by\b[^.;]*\bTestClient\b", re.I
    )
    #: An instruction to keep httpx2: "never prune httpx2", "keep httpx2", ...
    _KEEP_HTTPX2 = re.compile(
        r"\b(never|do not|don't|must not)\s+(prune|remove|drop|delete|uninstall)"
        r"\s+httpx2\b|\bkeep\s+httpx2\b|\bhttpx2\b[^.;]*\bmust (stay|remain)\b",
        re.I,
    )

    def test_httpx2_is_flagged_as_not_unused(self):
        """httpx2 looks unused, is not, and the reason is Starlette's TestClient.

        Pinned on the concept — httpx2, its being needed, and TestClient
        importing it, together in one silent-trap bullet — not on a phrase, so
        "`httpx2` is not an unused duplicate" passes as well as "looks unused
        but is not".
        """
        self.assertTrue(
            any(
                re.search(r"\bhttpx2\b", b)
                and self._NOT_UNUSED.search(b)
                and self._TESTCLIENT_IMPORTS.search(b)
                for b in self._silent_traps()
            ),
            f"{FASTAPI_SKILL}: no silent-trap bullet says `httpx2` is not unused "
            f"because Starlette's TestClient imports it",
        )
        rows = [
            r
            for r in _table_rows(self._required_section("Traps"))
            if re.search(r"\bhttpx2\b", r)
        ]
        self.assertTrue(
            any(self._KEEP_HTTPX2.search(r) for r in rows),
            f"{FASTAPI_SKILL}: no trap row says not to prune `httpx2` — "
            f"Starlette's TestClient imports it first",
        )
        self.assertTrue(
            any(
                self._KEEP_HTTPX2.search(r) and self._TESTCLIENT_IMPORTS.search(r)
                for r in rows
            ),
            f"{FASTAPI_SKILL}: the trap row that keeps `httpx2` does not give "
            f"the reason — Starlette's TestClient imports it first",
        )

    def _testing_row(self, need):
        rows = [
            r
            for r in _table_rows(self._required_section("Testing"))
            if r.lower().startswith(f"| {need.lower()} |")
        ]
        self.assertEqual(
            len(rows), 1, f"{FASTAPI_SKILL}: no `{need}` row in the Testing table"
        )
        return rows[0]

    def test_lifespan_tests_are_sync_tests(self):
        """`with TestClient(app)` is a sync route to lifespan."""
        self.assertRegex(
            self._testing_row("Lifespan in tests"),
            re.compile(r"\bsync\b[^|]*\bwith TestClient\(app\)", re.I),
            f"{FASTAPI_SKILL}: the lifespan-in-tests row does not tie "
            f"`with TestClient(app)` to sync tests",
        )

    #: What the async row must not recommend: TestClient or its with-block.
    _TESTCLIENT_MENTION = re.compile(r"\bTestClient\b|\bwith[- ]block\b", re.I)
    #: Imperative verbs that would send a reader to it.
    _ADVISING_VERB = re.compile(
        r"\b(use|enter|open|wrap|call|switch to|fall back to|reach for|try)\b", re.I
    )
    #: A negation that governs the verb right after it ("do not enter").
    _NEGATED_VERB_PREFIX = re.compile(
        r"\b(do not|don't|never|must not|should not|cannot|can't|avoid)\s+$", re.I
    )
    #: Any negation cue in a clause ("TestClient must not be entered here").
    _NEGATION = re.compile(
        r"\b(not|never|no longer|cannot|avoid|instead of|rather than)\b|n't\b", re.I
    )
    #: Words that present a mention as the way to get lifespan.
    _ROUTE = re.compile(
        r"\b(lifespan|startup|shutdown|recipe|route|way|approach|instead)\b", re.I
    )

    def _advises_testclient(self, clause):
        """True if a clause recommends TestClient or its with-block.

        Advice is either an un-negated imperative verb ahead of the mention
        ("use the TestClient with-block") or an un-negated clause presenting
        it as the lifespan route ("for lifespan the recipe is the TestClient
        with-block"). A warning ("Do not enter TestClient inside an async
        test") is neither, and nor is a plain description of why.
        """
        if not self._TESTCLIENT_MENTION.search(clause):
            return False
        if not self._NEGATION.search(clause) and self._ROUTE.search(clause):
            return True
        return any(
            not self._NEGATED_VERB_PREFIX.search(clause[: verb.start()])
            for verb in self._ADVISING_VERB.finditer(clause)
            if self._TESTCLIENT_MENTION.search(clause, verb.end())
        )

    def test_async_tests_are_not_told_to_enter_testclient(self):
        """An earlier draft sent async tests needing lifespan to TestClient.

        The contract is the advice, not the word: a warning against entering
        TestClient inside an async test is welcome; a recommendation to use it
        there is the regression.
        """
        advice = [
            c
            for c in _clauses(self._testing_row("Async tests"))
            if self._advises_testclient(c)
        ]
        self.assertEqual(
            advice,
            [],
            f"{FASTAPI_SKILL}: the async-tests row advises `TestClient` — "
            f"entering it inside an async test is not a lifespan route",
        )

    def test_asgitransport_is_stated_not_to_run_lifespan(self):
        self.assertRegex(
            self._testing_row("Async tests"),
            re.compile(
                r"ASGITransport(\(app=app\))? does not run "
                r"(lifespan|startup/shutdown|startup)",
                re.I,
            ),
            f"{FASTAPI_SKILL}: the async-tests row does not say ASGITransport "
            f"skips lifespan",
        )

    def test_defaults_are_scoped_to_new_code(self):
        section = self._required_section("Defaults")
        self.assertIn(
            "new code",
            " ".join(section.split()).lower(),
            f"{FASTAPI_SKILL}: the Defaults section is not scoped to new code — "
            f"read unscoped, it is a licence to rewrite existing code",
        )


if __name__ == "__main__":
    unittest.main()
