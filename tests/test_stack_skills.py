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

#: Precedence, in order. Three short phrases rather than one sentence, so the
#: joining words can change.
PRECEDENCE_RE = re.compile(
    r"existing code first.*?lockfile second.*?skill third", re.IGNORECASE
)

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


def _paragraphs(text):
    """Blank-line separated blocks, each with whitespace collapsed.

    Collapsed so an assertion never depends on where a hard wrap falls.
    """
    return [" ".join(block.split()) for block in re.split(r"\n\s*\n", text) if block.strip()]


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

    def test_the_digest_carries_the_stack_section(self):
        """The digest, not the file, is what reaches every dispatch."""
        digest_rules = [p for p in self.paragraphs if "**digest**" in p]
        self.assertTrue(
            digest_rules,
            "orchestrator: no paragraph defines the **digest** — anchor gone",
        )
        self.assertTrue(
            any("Stack" in p for p in digest_rules),
            "orchestrator: the digest's enumerated contents omit the Stack "
            "section, so builders never see the skill names the brief records",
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
        self.text = FASTAPI_SKILL_FILE.read_text(encoding="utf-8")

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

    def test_precedence_puts_existing_code_before_the_lockfile(self):
        section = _section(self.text, self._heading("Precedence and scope"))
        self.assertIsNotNone(section, f"{FASTAPI_SKILL}: no precedence section")
        lowered = " ".join(section.split()).lower()
        existing = lowered.find("existing code")
        lockfile = lowered.find("lockfile")
        self.assertNotEqual(existing, -1, "precedence section never names existing code")
        self.assertNotEqual(lockfile, -1, "precedence section never names the lockfile")
        self.assertLess(
            existing,
            lockfile,
            f"{FASTAPI_SKILL}: precedence ranks the lockfile above existing code",
        )

    def test_a_newer_pin_strips_the_skill_of_authority(self):
        section = _section(self.text, self._heading("Precedence and scope"))
        self.assertIsNotNone(section, f"{FASTAPI_SKILL}: no precedence section")
        self.assertTrue(
            any(
                "newer" in p and "no authority" in p
                for p in _paragraphs(section)
            ),
            f"{FASTAPI_SKILL}: the precedence section does not say a pin newer "
            f"than the verified table leaves the skill with no authority",
        )

    def test_defaults_are_scoped_to_new_code(self):
        section = _section(self.text, self._heading("Defaults"))
        self.assertIsNotNone(section, f"{FASTAPI_SKILL}: no Defaults section")
        self.assertIn(
            "new code",
            " ".join(section.split()).lower(),
            f"{FASTAPI_SKILL}: the Defaults section is not scoped to new code — "
            f"read unscoped, it is a licence to rewrite existing code",
        )


if __name__ == "__main__":
    unittest.main()
