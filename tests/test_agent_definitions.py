# tests/test_agent_definitions.py
"""Validate the crew's agent definitions.

Agent behaviour is prose and cannot be unit-tested. What *can* be pinned
mechanically is the frontmatter contract and the orchestrator's dispatch
wiring — which is precisely what drifts silently when these files are
edited by hand.
"""

import contextlib
import io
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import apply_theme  # noqa: E402
from _crew_common import (  # noqa: E402
    BOUNDARY_PHRASE,
    BOUNDARY_SCOPE_TERMS,
    BOUNDED_WRITERS,
    CODE_WRITERS,
    FUNCTIONAL_ROSTER,
    NEGATION_MARKERS,
    SHAPE_EXCLUSION,
    SHELL_BOUNDARY_PHRASE,
    SHELL_BOUNDARY_TERMS,
    SHELL_BOUNDED,
    TIERED_AGENTS,
    WRITE_ACCESS_AFFIRMATIONS,
    WRITE_ACCESS_DECLARERS,
    WRITE_ACCESS_PHRASE,
    WRITE_BOUNDED,
    exclusion,
    expected_roster,
    inclusion,
    themed_name,
)

AGENTS_DIR = ROOT / "agents"

# Models the crew is allowed to name. Anything else is a typo or an
# unreviewed bump.
ALLOWED_MODELS = {
    "claude-opus-5",
    "claude-opus-4-8",
    "claude-opus-5-5",
    "claude-sonnet-5",
    "claude-sonnet-5-5",
    "claude-haiku-4-5",
    "claude-haiku-5-5",
}
# Superseded IDs are kept so a model revert is a one-line change.

# Reasoning-effort levels Claude Code accepts in an agent's `effort:` field.
#
# Effort is the second half of a model choice on the 5.5 generation: the same
# model ID runs a charter very differently at `low` than at `xhigh`, so a
# charter that names a model and leaves effort unset has only half-declared
# what it runs as, and inherits whatever the host happens to default to. A
# misspelt value (`very-high`, `High`) is the same failure wearing a
# deliberate face — hence an allowlist rather than a mere presence check.
ALLOWED_EFFORTS = {"low", "medium", "high", "xhigh", "max"}

# Claude Code accepts a `[1m]` suffix on a model name to request the 1M-context
# variant. In the CLI it is part of the model *identifier*, not a separate
# setting: running an agent whose frontmatter declares `model: claude-sonnet-5[1m]`
# and reading `claude -p --output-format json` reports `"contextWindow": 1000000`
# under a `claude-sonnet-5[1m]` modelUsage key whose `canonicalModel` is
# `claude-sonnet-5` (CLI 2.1.274).
#
# In the CLI an agent's frontmatter `model` also overrides `settings.json`'s
# `model` wholesale, suffix included — so a `"model": "opus[1m]"` in settings is
# dead config for any session running an agent that names its own model, and
# every agent here does. An agent that needs the long window must therefore carry
# the suffix itself.
#
# The Claude Desktop app reportedly ignores the frontmatter and takes the window
# from its own settings, so the suffix is a CLI-surface fix. That half is operator
# report, not something measured here. See CONTRIBUTING.md for both claims and
# their provenance.
#
# No agent in this repo carries it by default: the coordinator is the one that
# accumulates every subagent report in a single context and so the one that can
# exceed 200K, but whether a given deployment needs that is an instance decision,
# and the 1M variant is priced differently. Instances opt in rather than
# inheriting it.
CONTEXT_WINDOW_SUFFIX = "[1m]"

# Suffix every model ID on the generation the crew currently runs on carries.
# Checked separately from ALLOWED_MODELS on purpose — see
# `test_every_agent_model_is_on_the_current_generation`.
CURRENT_GENERATION_SUFFIX = "-5-5"


def _base_model(model: object) -> object:
    """Strip an optional context-window suffix, leaving anything else untouched.

    One occurrence only, so a doubled or miscased suffix survives the strip and
    fails the allowlist check rather than being quietly forgiven.
    """
    if isinstance(model, str) and model.endswith(CONTEXT_WINDOW_SUFFIX):
        return model[: -len(CONTEXT_WINDOW_SUFFIX)]
    return model


FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)

# A dispatch declaration in the orchestrator charter. The value may name
# several agents separated by `|` (the builder cost tiers do), so it is parsed
# rather than substring-matched. Deliberately unanchored: the charter writes
# these both inline (`Agent(subagent_type: "explore", ...)`) and on their own
# line inside a multi-line block, and both forms are real dispatches.
DISPATCH_RE = re.compile(r'subagent_type: "([^"]*)"')

# End of the sentence carrying `BOUNDARY_PHRASE`: sentence-final punctuation,
# optionally through trailing markup (`**`, backticks, brackets), followed by
# whitespace or the end of the segment.
#
# The lookahead is the load-bearing part. A plain split on "." cuts the
# planner's boundary in half at `.sisyphus/` — the one path its boundary exists
# to name — and would hide the very term this lint reads the sentence for.
BOUNDARY_SENTENCE_END_RE = re.compile(r"""[.!?][*`"')\]]*(?=\s|$)""")

# Integers spelled the way a charter spells them, for the write-access lint.
#
# Charters are prose: they say "one of four agents", never "one of 4". The lint
# therefore needs the *word*, and the word has to be derived from
# `len(CODE_WRITERS)` rather than written out beside the assertion — a literal
# is exactly the thing that went stale in `agents/` in the first place.
#
# Runs to 17, the size of the whole roster: no more agents can hold write access
# than exist. A `len(CODE_WRITERS)` past the end is a roster that grew, and the
# `KeyError` it raises is the point — a `.get()` with a fallback would turn the
# one bookkeeping slip this test exists to catch into a check that quietly stops
# asserting anything.
NUMBER_WORDS = {
    1: "one",
    2: "two",
    3: "three",
    4: "four",
    5: "five",
    6: "six",
    7: "seven",
    8: "eight",
    9: "nine",
    10: "ten",
    11: "eleven",
    12: "twelve",
    13: "thirteen",
    14: "fourteen",
    15: "fifteen",
    16: "sixteen",
    17: "seventeen",
}


# What the *remainder* of the boundary paragraph looks like when the sentence
# above was cut short: a lowercase continuation of the sentence that was being
# read (`" sections of ..."` after `[tool.*]`).
#
# Leading whitespace and markup are skipped before the first letter is judged,
# so a genuine second sentence opening in bold or a backticked path is not
# misread as a continuation. Only a lowercase *letter* means truncation —
# anything else (a digit, a dash, an em-dash) is left to pass, because this is
# a floor on obvious mid-sentence cuts, not a grammar checker.
BOUNDARY_CONTINUATION_RE = re.compile(r"""\A\s*[*`"'(\[]*[a-z]""")


def _agent_files(agents_dir=AGENTS_DIR):
    return sorted(agents_dir.glob("*.md"))


def _current_theme(agents_dir=AGENTS_DIR):
    """The theme on disk, normalised to a name `_crew_common` accepts.

    `detect_theme` returns None for a tree it cannot classify; treating that as
    'functional' preserves the behaviour these helpers had before they were
    routed through `_crew_common`, which rejects an unknown theme outright.
    """
    return "philosophers" if apply_theme.detect_theme(agents_dir) == "philosophers" else "functional"


def _themed(functional_name, agents_dir=AGENTS_DIR):
    """The on-disk name of `functional_name` under the theme currently applied.

    These tests ship to instances (``tests`` is in ``FRAMEWORK_PATHS``), and an
    instance may have run ``apply_theme.py``. Asserting the functional name
    there asserts this repo's own state rather than a property of the framework.

    Delegates to `_crew_common.themed_name` rather than indexing `PAIRS`: the
    tier variants (`builder-simple`, `builder-standard`) are not PAIRS keys, so
    a `dict(PAIRS)[name]` lookup KeyErrors on exactly the names the write-policy
    tests below map through here.
    """
    return themed_name(functional_name, _current_theme(agents_dir))


def _off_theme(functional_name, agents_dir=AGENTS_DIR):
    """The counterpart name that must *not* survive under the current theme.

    A half-applied rename leaves both names in the tree; asserting the absence
    of this one gives the wiring tests teeth in either direction.
    """
    themed = _themed(functional_name, agents_dir)
    if themed != functional_name:
        return functional_name
    return themed_name(functional_name, "philosophers")


def _tool_tokens(value):
    """Split a `tools:`/`disallowedTools:` frontmatter value into exact tokens.

    Substring matching is not safe here: ``"Edit" in "NotebookEdit"`` is True,
    so a substring check would read `disallowedTools: NotebookEdit` as a ban on
    Edit — the exact drift these tests exist to catch.

    The split is parenthesis-aware, on top-level commas only. A plain
    ``value.split(",")`` tears `Agent(explore, librarian)` into ``Agent(explore``
    and ``librarian)``, because the comma inside the parentheses separates two
    *arguments to one tool*, not two tools. Two failures follow from the naive
    split and neither is loud:

    * ``Agent(explore`` is a prefix of nothing the allowlist tests look for by
      equality, so a grant widened from `Agent(explore, librarian)` to a bare
      `Agent` — every subagent in the roster reachable, not just the two
      read-only researchers — has to be caught by comparing the *token* against
      `AGENT_TOOL`, which a fragment can never equal either way round.
    * ``librarian)`` reads as a tool whose name happens to be an agent's,
      which is exactly the shape `test_no_other_agent_may_dispatch_subagents`
      exists to reject. The fragment would make that test fire on the one
      charter that is allowed to delegate.

    Mirrors `docs_site/gen_catalog._split_tool_list`, which does the same job on
    the rendering side. The duplication is deliberate: `docs_site/` must build
    and test with nothing from `scripts/` or `tests/` on PYTHONPATH (see the
    header of `docs_site/test_gen_catalog.py`), so there is no module both sides
    could import this from.
    """
    tokens = []
    current = []
    depth = 0
    for char in value:
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        elif char == "," and depth == 0:
            tokens.append("".join(current))
            current = []
            continue
        current.append(char)
    tokens.append("".join(current))
    return {t.strip() for t in tokens if t.strip()}


# The one tool whose grant is a dispatch capability rather than a file or shell
# capability: holding it means this agent can spawn others.
AGENT_TOOL = "Agent"

# The skill-invocation tool. Named rather than inlined because three separate
# assertions reference it: no allowlist grants it, and the builder charters
# must therefore reach the modular-design doctrine by path instead.
SKILL_TOOL = "Skill"


def _grant(fields, tool, key="tools"):
    """This agent's allowlist entry for `tool`, in either form, or None.

    Returns the raw token so a caller can tell a bare grant (`Agent`, every
    target reachable) from a restricted one (`Agent(explore, librarian)`) —
    a boolean "holds it" would collapse the distinction the planner's whole
    delegation boundary rests on.
    """
    for token in _tool_tokens(fields.get(key, "")):
        if token == tool or token.startswith(f"{tool}("):
            return token
    return None


def _grant_arguments(token, tool):
    """The parenthesised arguments of a restricted grant, as a set of names.

    An unparenthesised token (a bare `Agent`) yields the empty set, which is
    *not* the same answer as "restricted to nothing" — callers distinguish the
    two by checking the token shape first, never by the emptiness of this.
    """
    if not (token.startswith(f"{tool}(") and token.endswith(")")):
        return set()
    inner = token[len(tool) + 1 : -1]
    return {part.strip() for part in inner.split(",") if part.strip()}


def _dispatch_targets(text):
    """Every `subagent_type:` value declared in a charter, split on `|`.

    Returned as a list of sets because one declaration may offer a choice of
    agents — the builder cost tiers share a single dispatch block. Comparing
    parsed sets rather than raw substrings keeps `"builder"` from matching
    inside `"builder-simple"`, the same token-vs-substring hazard `_tool_tokens`
    exists for.
    """
    return [
        {alternative.strip() for alternative in match.group(1).split("|")}
        for match in DISPATCH_RE.finditer(text)
    ]


def _boundary_paragraph(body):
    """The paragraph in `body` that declares the file boundary, or None.

    Runs from `BOUNDARY_PHRASE` to the end of the paragraph the phrase sits in.
    A blank line is the hard stop, because without one a boundary sentence
    reading "none" would borrow a scope term from whatever paragraph follows it
    and pass.

    Split out of `_boundary_sentence` so `_boundary_sentence_is_truncated` can
    ask what follows the parsed sentence *within the same paragraph* without
    re-deriving the segment. Duplicating the two `find` calls there would have
    worked, but the truncation check is only meaningful against the exact
    segment `_boundary_sentence` cut down — two copies that drift stop
    disagreeing loudly and start disagreeing silently.
    """
    start = body.find(BOUNDARY_PHRASE)
    if start == -1:
        return None
    end = body.find("\n\n", start)
    return body[start:] if end == -1 else body[start:end]


def _boundary_sentence(body):
    """The sentence in `body` that declares the file boundary, or None.

    Runs from `BOUNDARY_PHRASE` to the first sentence-final punctuation, and no
    further than the end of the paragraph the phrase sits in (see
    `_boundary_paragraph`). Charters wrap their prose, so the sentence routinely
    spans newlines.
    """
    segment = _boundary_paragraph(body)
    if segment is None:
        return None
    terminator = BOUNDARY_SENTENCE_END_RE.search(segment)
    return segment if terminator is None else segment[: terminator.end()]


def _write_access_sentence(body):
    """The sentence in `body` that declares who holds write access, or None.

    Shaped exactly like `_boundary_sentence`, for the same two reasons: charters
    wrap their prose, so the sentence routinely spans newlines and cannot be
    read a line at a time; and the paragraph break is a hard stop, so a
    declaration that names no number cannot borrow one from the paragraph below
    it and pass. `WRITE_ACCESS_PHRASE` ends in a colon, which
    `BOUNDARY_SENTENCE_END_RE` does not treat as sentence-final, so the search
    for the terminator can start at the phrase itself.
    """
    start = body.find(WRITE_ACCESS_PHRASE)
    if start == -1:
        return None
    end = body.find("\n\n", start)
    segment = body[start:] if end == -1 else body[start:end]
    terminator = BOUNDARY_SENTENCE_END_RE.search(segment)
    return segment if terminator is None else segment[: terminator.end()]


def _boundary_sentence_is_truncated(body):
    """Did `_boundary_sentence` cut this boundary off mid-sentence?

    `BOUNDARY_SENTENCE_END_RE` ends the sentence at any `.` followed by optional
    markup and whitespace. That is deliberate and load-bearing — it is what
    stops `.sisyphus/` and `.pre-commit-config.yaml` terminating a sentence — but
    it cannot tell a full stop from the dot inside a *spaced* dotted token. A
    boundary reading ``never edit the `[tool.*]` sections of `pyproject.toml`,
    CI workflows, or pre-commit config.`` parses down to ``never edit the
    `[tool.*]``` and the rest of the declared scope vanishes, while
    `test_bounded_writers_declare_their_boundary` stays **green**, because the
    required scope term happened to fall before the cut. A silently shortened
    boundary is worse than a missing one: the lint reports the agent as
    compliant on a sentence that no longer says what it is bounded to.

    The discriminator is what *follows* the cut, and two more obvious ones were
    tried first and rejected:

    * **Parsed length vs. paragraph length** — false-positives on `planner`,
      whose boundary paragraph legitimately carries a second sentence
      ("Everything else in the tree is read-only to you."). Measured 75 of 124
      characters, with nothing wrong with it.
    * **Unclosed markup in the parsed sentence** — does not bite on the case
      being closed. In ``` `[tool.*]` ``` the terminator's own trailing class
      ``[*`"')\\]]*`` consumes the `.`, the `*`, the `]` *and* the closing
      backtick, so the truncated sentence comes out with balanced backticks and
      balanced brackets. The check stays green on exactly the input it was
      reached for.

    What is left is the remainder: after a real sentence end it is empty, or it
    opens a new sentence; after a truncation it continues the old one in
    lowercase. See BOUNDARY_CONTINUATION_RE.

    Returns False for a body carrying no boundary phrase at all — absence is
    `test_bounded_writers_declare_their_boundary`'s failure to report, not this
    one's.
    """
    segment = _boundary_paragraph(body)
    if segment is None:
        return False
    remainder = segment[len(_boundary_sentence(body)):]
    return BOUNDARY_CONTINUATION_RE.match(remainder) is not None


def _may_not_edit(fields):
    """Is this agent barred from editing production code by its frontmatter?

    Either it names Edit in `disallowedTools`, or it restricts itself with a
    `tools` allowlist that does not include Edit (as `vision` does).

    `Edit` alone decides this, in both branches. An earlier form read a `tools`
    allowlist as read-only only when it named neither Edit *nor* Write, so
    `tools: Read, Write` — an agent that demonstrably cannot Edit — came back
    "may edit". That was inert while no charter had the shape, but
    `test_only_declared_writers_can_edit` now asserts this predicate is False
    for every declared writer, which turns the wrong answer into a Write-only
    agent passing as one licensed to edit production code.
    """
    disallowed = _tool_tokens(fields.get("disallowedTools", ""))
    tools = _tool_tokens(fields.get("tools", ""))
    return "Edit" in disallowed or (bool(tools) and "Edit" not in tools)


class TestFrontmatterMixin:
    def _frontmatter(self, path):
        text = path.read_text(encoding="utf-8")
        match = FRONTMATTER_RE.match(text)
        self.assertTrue(match, f"{path.name}: missing YAML frontmatter block")
        fields = {}
        for line in match.group(1).splitlines():
            if ":" in line and not line.startswith((" ", "\t", "#")):
                key, _, value = line.partition(":")
                fields[key.strip()] = value.strip()
        return fields


class TestRoster(TestFrontmatterMixin, unittest.TestCase):
    def test_roster_matches_expected(self):
        theme = apply_theme.detect_theme(AGENTS_DIR)
        self.assertIsNotNone(theme, "could not detect the crew's theme in agents/")
        found = {path.stem for path in _agent_files()}
        self.assertEqual(found, expected_roster(theme))

    def test_roster_expectation_follows_the_philosophers_theme(self):
        """Applying the shipped theme must not break the roster assertion."""
        with tempfile.TemporaryDirectory() as d:
            themed_dir = Path(d) / "agents"
            shutil.copytree(AGENTS_DIR, themed_dir)
            with contextlib.redirect_stdout(io.StringIO()):
                rc = apply_theme.apply_theme(themed_dir, "philosophers")
            self.assertEqual(rc, 0)
            self.assertEqual(apply_theme.detect_theme(themed_dir), "philosophers")
            found = {path.stem for path in _agent_files(themed_dir)}
            self.assertEqual(found, expected_roster("philosophers"))


class TestAgentFrontmatter(TestFrontmatterMixin, unittest.TestCase):
    def test_name_matches_filename(self):
        paths = _agent_files()
        self.assertTrue(paths, "no agent files found — nothing asserted")
        for path in paths:
            with self.subTest(agent=path.stem):
                self.assertEqual(self._frontmatter(path).get("name"), path.stem)

    def test_model_is_allowed(self):
        paths = _agent_files()
        self.assertTrue(paths, "no agent files found — nothing asserted")
        for path in paths:
            with self.subTest(agent=path.stem):
                model = self._frontmatter(path).get("model")
                self.assertIn(
                    _base_model(model),
                    ALLOWED_MODELS,
                    f"{path.name}: unexpected model {model!r}",
                )

    def test_every_agent_model_is_on_the_current_generation(self):
        """The whole crew moves generations together, or not at all.

        This splits a job `ALLOWED_MODELS` deliberately does not do.
        The allowlist keeps superseded IDs in it so reverting one charter to
        the previous generation stays a one-line change — which means it
        cannot notice a *half*-finished bump, where some charters moved and
        others were missed. Mixed generations are the expensive state: the
        tier ladder stops being a cost ladder, and the crew behaves
        differently depending on which agent happens to be dispatched.

        So: a deliberate revert updates both places — this suffix and, if the
        whole crew is going back, the generation named here. An accidental
        half-bump updates neither and fails here.
        """
        paths = _agent_files()
        self.assertTrue(paths, "no agent files found — nothing asserted")
        for path in paths:
            with self.subTest(agent=path.stem):
                model = _base_model(self._frontmatter(path).get("model"))
                self.assertIsInstance(
                    model, str, f"{path.name}: declares no `model:`"
                )
                self.assertTrue(
                    model.endswith(CURRENT_GENERATION_SUFFIX),
                    f"{path.name}: model {model!r} is not on the "
                    f"`*{CURRENT_GENERATION_SUFFIX}` generation the rest of the crew "
                    f"runs on — either the bump missed this charter, or the whole "
                    f"crew moved and CURRENT_GENERATION_SUFFIX did not",
                )

    def test_every_agent_declares_an_allowed_effort(self):
        """A model without an effort level is half a declaration.

        On the 5.5 generation the reasoning effort is as load-bearing as the
        model ID: the same charter at `low` and at `xhigh` are different
        agents. An omitted `effort:` silently inherits the host's default, so
        the same crew behaves differently on two machines and neither one is
        the reviewed configuration. The allowlist is there because a typo
        (`High`, `very-high`) fails the same way an omission does, only less
        visibly.
        """
        paths = _agent_files()
        self.assertTrue(paths, "no agent files found — nothing asserted")
        for path in paths:
            with self.subTest(agent=path.stem):
                effort = self._frontmatter(path).get("effort")
                self.assertIsNotNone(
                    effort,
                    f"{path.name}: declares no `effort:` — it runs at whatever the "
                    f"host defaults to, which is not a reviewed setting",
                )
                self.assertIn(
                    effort,
                    ALLOWED_EFFORTS,
                    f"{path.name}: unexpected effort {effort!r}; expected one of "
                    f"{sorted(ALLOWED_EFFORTS)}",
                )

    def test_auto_compact_window_is_a_plain_token_count_in_range(self):
        """`autoCompactWindow` takes a plain integer token count, not a suffix.

        Claude Code accepts 100000..1000000 and rejects `400k`. `_frontmatter`
        returns raw strings with no validation, so a typo in the value would
        otherwise reach the host unchecked. Only agents that declare the key
        are checked; the key is optional.
        """
        for path in _agent_files():
            with self.subTest(agent=path.stem):
                value = self._frontmatter(path).get("autoCompactWindow")
                if value is None:
                    continue
                self.assertRegex(
                    value,
                    r"\A[0-9]+\Z",
                    f"{path.name}: autoCompactWindow {value!r} is not a plain "
                    f"integer token count (write 400000, not 400k)",
                )
                self.assertTrue(
                    100000 <= int(value) <= 1000000,
                    f"{path.name}: autoCompactWindow {value!r} is outside the "
                    f"100000..1000000 range Claude Code accepts",
                )

    def test_description_is_substantive(self):
        paths = _agent_files()
        self.assertTrue(paths, "no agent files found — nothing asserted")
        for path in paths:
            with self.subTest(agent=path.stem):
                description = self._frontmatter(path).get("description", "")
                self.assertGreaterEqual(
                    len(description), 40, f"{path.name}: description too thin to route on"
                )


class TestContextWindowSuffix(unittest.TestCase):
    """The allowlist accepts an optional context-window suffix, and only a valid one.

    No agent in this repo carries the suffix, so `test_model_is_allowed` cannot
    exercise the stripping on its own — it would pass identically if `_base_model`
    were a no-op or if it stripped greedily. These pin the rule directly.

    Deliberately *not* asserted here: which agents may carry the suffix. That is
    an instance decision (see `CONTEXT_WINDOW_SUFFIX`), so a tree-state assertion
    belongs with the mechanism that records the instance's choice, not here — a
    bare "no agent may carry it" test would be correct for this repo and wrong
    for every instance that opts in, and this file is overlaid onto those
    instances by `sync_from_upstream.py`.
    """

    def test_strips_exactly_one_suffix(self):
        self.assertEqual(_base_model("claude-opus-5[1m]"), "claude-opus-5")
        self.assertEqual(_base_model("claude-sonnet-5[1m]"), "claude-sonnet-5")

    def test_an_unsuffixed_model_passes_through_unchanged(self):
        for model in ALLOWED_MODELS:
            with self.subTest(model=model):
                self.assertEqual(_base_model(model), model)

    def test_a_suffixed_allowed_model_is_accepted(self):
        for model in sorted(ALLOWED_MODELS):
            with self.subTest(model=model):
                self.assertIn(_base_model(model + CONTEXT_WINDOW_SUFFIX), ALLOWED_MODELS)

    def test_a_malformed_suffix_is_not_forgiven(self):
        # Each of these must still fail the allowlist, so a typo in a charter is
        # caught rather than silently downgrading the agent to the default window.
        for bad in (
            "claude-opus-5[1m][1m]",  # doubled — only one strip
            "claude-opus-5[1M]",  # miscased — the suffix is literal
            "claude-opus-5[2m]",  # no such variant
            "claude-opus-5x[1m]",  # unknown base model
            "claude-opus-5 [1m]",  # stray space, would not parse as one token
            "[1m]claude-opus-5",  # prefix, not suffix
        ):
            with self.subTest(model=bad):
                self.assertNotIn(_base_model(bad), ALLOWED_MODELS)

    def test_a_missing_model_is_not_treated_as_valid(self):
        # `_base_model` must not turn a missing frontmatter key into something
        # that passes an `assertIn` against a set of strings.
        self.assertIsNone(_base_model(None))
        self.assertNotIn(_base_model(None), ALLOWED_MODELS)


class TestEditPermissions(TestFrontmatterMixin, unittest.TestCase):
    def test_only_declared_writers_can_edit(self):
        """The declared writers may Edit production code; nobody else may.

        Note this is about Edit, not Write. orchestrator, planner and reviewer
        deliberately retain Write so they can produce plans and audit reports —
        but none of them may Edit. vision restricts itself with a read-only
        ``tools`` allowlist instead of ``disallowedTools``.

        Both directions are asserted with the same predicate, so an agent
        cannot satisfy this test by being ambiguous: it is either in the
        declared set and demonstrably able to Edit, or outside it and
        demonstrably barred.

        The writers are renamed on a themed instance (``builder`` becomes
        ``archimedes``, and the tiers follow it), so every declared name is
        resolved through the theme actually on disk.
        """
        writers = {_themed(name) for name in CODE_WRITERS | BOUNDED_WRITERS}
        found = {path.stem for path in _agent_files()}
        self.assertEqual(
            writers - found, set(),
            "declared writers with no charter on disk — this test asserts "
            "nothing about them, so either the file or the declaration is wrong",
        )
        for path in _agent_files():
            with self.subTest(agent=path.stem):
                fields = self._frontmatter(path)
                if path.stem in writers:
                    self.assertFalse(
                        _may_not_edit(fields),
                        f"{path.stem}: declared a writer but its frontmatter bars Edit",
                    )
                    disallowed = _tool_tokens(fields.get("disallowedTools", ""))
                    self.assertNotIn(
                        "Write", disallowed, f"{path.stem} must retain Write access"
                    )
                else:
                    self.assertTrue(
                        _may_not_edit(fields),
                        f"{path.stem}: must not be able to Edit production code",
                    )

    def test_the_writer_set_is_pinned(self):
        """Growing the set of agents that may write code costs a deliberate edit.

        A red here does **not** mean "add the new name to the count". It means
        a seventh agent has been given write access to production code, and
        that is an architectural decision someone has to justify in the commit
        message — the whole point of this assertion is to force that
        conversation, which a self-updating registration set would silently
        skip.

        Six is not a magic number; it is the number of writers the crew was
        last deliberately agreed to have.
        """
        self.assertEqual(
            len(CODE_WRITERS | BOUNDED_WRITERS), 6,
            "adding a writer is an architectural decision — say why in the commit message",
        )

    def test_the_writer_partition_is_pinned(self):
        """*Which* writers are bounded, not just how many writers there are.

        The count above pins the union and nothing else, so moving a name across
        the boundary keeps it green: drop `test-writer` from BOUNDED_WRITERS and
        add it to CODE_WRITERS and the union is still six, while an agent whose
        charter says it may touch tests only has just been granted unbounded
        write access to production code. That is the more dangerous of the two
        edits and was the one nothing was watching.

        The names are functional, not themed. BOUNDED_WRITERS is a policy
        constant keyed on the functional roster — `_themed` is applied at the
        point files are looked up (see `test_bounded_writers_declare_their_
        boundary`), never to the constant itself — so a literal is correct here
        under either theme.

        WRITE_BOUNDED is pinned here for the same reason and not counted with
        the others: those two hold `Write` but not `Edit`, so they are outside
        the writer union above entirely. What pinning buys is the doc-lint —
        `test_bounded_writers_declare_their_boundary` checks exactly the names
        in these sets, so quietly dropping one stops the check rather than
        failing it.

        WRITE_ACCESS_DECLARERS is pinned on that same argument, and it is the
        set where the argument bites hardest.
        `test_code_writers_declare_how_many_hold_write_access` iterates it, and
        its two structural assertions — a crew of more than one writer, a domain
        inside CODE_WRITERS — are both satisfied by the empty set. Emptying it
        therefore does not fail that lint; it turns it into a zero-iteration
        loop that reports green while no charter is read at all. Exact equality
        here is what makes that edit visible.

        Same contract as the count: a red is not an invitation to update the
        literal. It means someone changed what an agent is permitted to touch.
        """
        self.assertEqual(
            WRITE_BOUNDED, {"planner", "reviewer", "ui-auditor"},
            "an agent gained or lost a Write-scoped boundary — its charter sentence "
            "is the only thing pinning what it may write, and this set is what "
            "decides whether that sentence is checked at all",
        )
        self.assertEqual(
            BOUNDED_WRITERS, {"test-writer", "doc-writer", "qa-guard"},
            "a writer moved across the bounded/unbounded boundary — the union count "
            "cannot see this, so say why in the commit message",
        )
        self.assertEqual(
            CODE_WRITERS, {"builder", "builder-standard", "builder-simple"},
            "an agent gained or lost unbounded write access to production code",
        )
        self.assertEqual(
            WRITE_ACCESS_DECLARERS, {"builder", "builder-standard", "builder-simple"},
            "an implementer gained or lost its write-access declaration — emptying "
            "this set does not fail the declaration lint, it silences it",
        )
        self.assertEqual(
            CODE_WRITERS & BOUNDED_WRITERS, set(),
            "a writer cannot be both bounded and unbounded — the union count hides the overlap",
        )

    def test_bounded_writers_declare_their_boundary(self):
        """Each bounded agent's charter body states its file boundary, and says what it is.

        This is a **doc-lint, not enforcement**. Agent frontmatter accepts tool
        *names* only — `tools`/`disallowedTools` have no path-scoped form, so
        `Edit(tests/**)` cannot be expressed here at all. Nothing stops a
        bounded writer from editing a production file; the only thing standing
        between it and one is the sentence this test pins.

        The body, not `description:`. `description:` is routing metadata the
        orchestrator reads to pick an agent; asserting there proves only that
        the blurb advertises a boundary, not that the agent is ever told about
        it. The spec puts enforcement in the prompt
        (docs/specs/2026-08-24-team-workflow-patterns.md:66).

        **Both kinds of bounded agent.** BOUNDED_WRITERS may Edit within a
        boundary (tests only, docs only); WRITE_BOUNDED cannot Edit at all but
        keeps `Write` for one purpose — `planner` for `.sisyphus/` markdown,
        `reviewer` for its own report file. The two boundaries are equally
        unenforceable and equally advertised in README, so an Edit-centric lint
        covering only the first set left the other two on prose alone.

        **The phrase is necessary, not sufficient.** A body reading
        `Hard file boundary: none — edit whatever you like.` carries the phrase
        and revokes the boundary, which is what a bare prefix match certified as
        compliant. So the sentence carrying the phrase must also name this
        agent's scope (BOUNDARY_SCOPE_TERMS).

        How the terms combine is not decided here: it is a property of the
        entry's *shape*, and `BoundaryScope.satisfied_by` derives it. An
        inclusion needs any one of its terms, an exclusion every one of them —
        see the note above BOUNDARY_SCOPE_TERMS for why the two cannot share a
        mode.
        """
        bounded = BOUNDED_WRITERS | WRITE_BOUNDED
        self.assertTrue(bounded, "no bounded agents — nothing asserted")
        self.assertEqual(
            set(BOUNDARY_SCOPE_TERMS), bounded,
            "a bounded agent with no declared scope term is checked for the phrase "
            "and nothing else; a term with no bounded agent pins nothing at all",
        )
        for name in sorted(bounded):
            path = AGENTS_DIR / f"{_themed(name)}.md"
            with self.subTest(agent=path.stem):
                text = path.read_text(encoding="utf-8")
                body = FRONTMATTER_RE.sub("", text, count=1)
                sentence = _boundary_sentence(body)
                self.assertIsNotNone(
                    sentence,
                    f"{path.stem}: boundary declared only in routing metadata",
                )
                scope = BOUNDARY_SCOPE_TERMS[name]
                # Multi-word terms ("may never edit") are why this exists: the
                # charters wrap their prose, so a reword that pushes the phrase
                # across a line break would fail the raw substring match with
                # the misleading "names no scope". Collapsing whitespace cannot
                # remove a substring that contains none, so the single-word
                # terms are unaffected. Normalised here only — `_boundary_
                # sentence`'s raw return is asserted on directly below.
                sentence = " ".join(sentence.split())
                self.assertTrue(
                    scope.satisfied_by(sentence),
                    f"{path.stem}: the boundary sentence does not declare its scope "
                    f"— this {scope.shape}-shaped boundary needs {scope.requirement} "
                    f"{list(scope.terms)} in {sentence!r}",
                )

    def test_code_writers_declare_how_many_hold_write_access(self):
        """Each implementer's charter states the true size of CODE_WRITERS.

        A doc-lint of the same kind as the boundary one above, and for the same
        reason: frontmatter cannot express "and three others may do this too",
        so the prose is the only place the fact lives.

        The drift it catches is a specific one. Three charters opened with *you
        are the only agent in this crew with write access to production code*
        while CODE_WRITERS held four names — false since the commit that added
        the tiers to that set and did not open `agents/`. Nothing was reading
        both, so the claim rotted in place and each of the four implementers was
        told it was alone. Reading the number out of `len(CODE_WRITERS)` and
        looking for its spelled-out form is what couples the two again.

        **The phrase is necessary, not sufficient** — the same lesson as the
        boundary lint above, learned the same way. A body reading
        `Write access to production code: none — the four other agents hold it,
        not you.` carries the phrase *and* the spelled count, and tells an
        implementer the reverse of the fact. So the sentence must also claim the
        access for its reader (WRITE_ACCESS_AFFIRMATIONS) before its count is
        read.

        **Scope, honestly.** This aims at an author who edits CODE_WRITERS and
        forgets `agents/` — exactly how the bug arose. What it pins is one
        sentence, read for two things: that it claims write access for the agent
        reading it, and that the count it names is the true one. Three gaps are
        left open, deliberately.

        *Outside the sentence:* an author who writes it correctly and then
        contradicts it two paragraphs later passes. Prose consistency at large is
        not mechanically checkable.

        *Inside the sentence:* the affirmation is an allowlist of phrasings, so a
        reversal built out of words not on that list, or a hedge that satisfies a
        listed phrase and then qualifies it away, still passes. The list is
        narrow on purpose — the charters already agree on one wording, and a
        wider list is a wider hole.

        *Around the sentence:* `_write_access_sentence` finds the phrase by
        substring and is markdown-blind. The declaration quoted inside a fenced
        code block — an example, a snippet of another agent's charter — satisfies
        this lint while the prose above it says anything at all. No charter has
        that shape today; the fix is a markdown-aware scan, which is a larger
        change than this lint is worth until one does.

        The count word must match whole (`\\b`), or a crew of four would be
        satisfied by a charter claiming fourteen.

        The domain is WRITE_ACCESS_DECLARERS, not CODE_WRITERS — `qa-guard`
        holds write access and deliberately declares none, for the reasons
        `_crew_common` gives at that constant. What is asserted here is only that
        the domain cannot drift *outside* CODE_WRITERS, which would have a
        charter licensing an agent that may not write at all. That it cannot
        drift to empty — which would make this loop run zero times and pass — is
        pinned by exact equality in `test_the_writer_partition_is_pinned`.
        """
        self.assertGreater(
            len(CODE_WRITERS), 1,
            "a single-writer crew makes 'one of one' vacuously true — if the crew "
            "really did shrink to one, the exclusivity claim goes back in the "
            "charters and is argued again, not re-enabled by this lint going quiet",
        )
        self.assertEqual(
            WRITE_ACCESS_DECLARERS - CODE_WRITERS, set(),
            "an agent must declare its write access only if it has any — this "
            "declaration licenses production edits and cannot name a non-writer",
        )
        expected = NUMBER_WORDS[len(CODE_WRITERS)]
        for name in sorted(WRITE_ACCESS_DECLARERS):
            path = AGENTS_DIR / f"{_themed(name)}.md"
            with self.subTest(agent=path.stem):
                text = path.read_text(encoding="utf-8")
                body = FRONTMATTER_RE.sub("", text, count=1)
                sentence = _write_access_sentence(body)
                self.assertIsNotNone(
                    sentence,
                    f"{path.name}: no write-access declaration — expected a sentence "
                    f"opening {WRITE_ACCESS_PHRASE!r} in the charter body",
                )
                self.assertTrue(
                    any(
                        term in sentence.lower()
                        for term in WRITE_ACCESS_AFFIRMATIONS
                    ),
                    f"{path.name}: the declaration carries the phrase but claims no "
                    f"access for this agent — expected one of "
                    f"{list(WRITE_ACCESS_AFFIRMATIONS)} in {sentence!r}",
                )
                self.assertRegex(
                    sentence.lower(), rf"\b{expected}\b",
                    f"{path.name}: declares a count that is not {expected!r} "
                    f"({len(CODE_WRITERS)} agents may write production code) in "
                    f"{sentence!r}",
                )

    def test_a_revoked_boundary_does_not_satisfy_the_lint(self):
        """Regression: `Hard file boundary: none` carries the phrase and means the opposite.

        The check the auditor broke was a prefix match on the whole body, so
        this sentence passed it. Reading the sentence is what makes the lint
        bite: there is nowhere in it for a scope term to hide.
        """
        revoked = "**Hard file boundary: none — edit whatever you like.**\n"
        self.assertNotIn("test", _boundary_sentence(revoked).lower())
        declared = (
            "**Hard file boundary: you may write only inside the project's\n"
            "test directories.**\n"
        )
        self.assertIn("test", _boundary_sentence(declared).lower())

    def test_an_exclusion_boundary_needs_a_negation_bearing_scope_term(self):
        """Regression: a positive term cannot tell an exclusion from its inverse.

        `test-writer` and `doc-writer` name the region they are confined *to*,
        so a term naming that region ("test", "docs") is enough — the sentence
        cannot carry it and mean the opposite. `qa-guard` is bounded the other
        way round: it names the region it may not touch. There the scope word
        appears in the revocation too, so a term like "check" would certify
        `Hard file boundary: you may edit the files that define the checks
        freely.` — the same failure `test_a_revoked_boundary_does_not_satisfy_
        the_lint` covers, in a shape that test cannot see, because substring
        presence has no view of polarity. The negation has to be inside the
        pinned term.

        Pure literals, like the sibling above: reading `agents/*.md` here would
        only duplicate `test_bounded_writers_declare_their_boundary`. What is
        asserted is a property of the term, not of any charter on disk.

        **Shape, then membership — and the shape first.** This used to pin the
        tuple whole (`assertEqual(..., (term,))`), because the lint matched
        any-of: one positive term sitting *alongside* the negation-bearing one
        was enough to certify the inverted sentence, so membership alone would
        have stayed green while the hole reopened. Exclusion entries now match
        all-of, which inverts that — a second term can only tighten the check —
        so membership is safe *given the shape*. The shape is therefore asserted
        first and is the load-bearing half: flipping this entry to
        `inclusion("may never edit", "check")` restores any-of and the old hole
        with it, and no assertion about the terms would notice.

        **Generic over the constant.** The negation requirement is asserted for
        every exclusion-shaped entry, not for `qa-guard` by name. A second
        exclusion agent inherits the check instead of arriving unpinned — which
        was the other way the old per-agent pin could be walked around.
        """
        term = "may never edit"
        qa_guard = BOUNDARY_SCOPE_TERMS["qa-guard"]
        self.assertEqual(
            qa_guard.shape, SHAPE_EXCLUSION,
            "qa-guard names the region it may not touch — as an inclusion its "
            "terms would match any-of, and one positive term beside the "
            "negation would certify the inverted sentence",
        )
        self.assertIn(
            term, qa_guard.terms,
            "all-of over positive terms alone still has no view of polarity — "
            "the negation has to be inside a pinned term",
        )
        for name, scope in sorted(BOUNDARY_SCOPE_TERMS.items()):
            if scope.shape != SHAPE_EXCLUSION:
                continue
            with self.subTest(agent=name):
                self.assertTrue(
                    any(
                        marker in scope_term.lower().split()
                        for scope_term in scope.terms
                        for marker in NEGATION_MARKERS
                    ),
                    f"{name}: an exclusion boundary with no negation-bearing term "
                    f"({list(scope.terms)}) — every term matches the revocation of "
                    f"the boundary as readily as the boundary itself",
                )
        inverted = (
            "**Hard file boundary: you may edit the files that define the\n"
            "checks freely.**\n"
        )
        self.assertNotIn(term, _boundary_sentence(inverted).lower())
        declared = (
            "**Hard file boundary: you may never edit the files that define the\n"
            "checks — CI workflows, pre-commit config, linter and type-checker\n"
            "settings, or build scripts.**\n"
        )
        self.assertIn(term, _boundary_sentence(declared).lower())

    def test_widening_an_exclusion_entry_tightens_it_where_inclusion_loosened(self):
        """The invariant the shape buys: an added exclusion term can only reject more.

        What regressed before: `BOUNDARY_SCOPE_TERMS` held bare tuples matched
        with `any(...)`, so widening `qa-guard` to `("may never edit", "check")`
        — a reasonable-looking edit, "name the region too" — made `Hard file
        boundary: you may edit the files that define the checks freely.` pass on
        "check" alone. Adding a term *revoked* the check, silently, with the
        suite green.

        What is pinned here is the **shape**, not the term list. The sibling
        above asserts `qa-guard` is exclusion-shaped today; this asserts what
        being exclusion-shaped is worth — that the widening which used to open
        the hole no longer can. The same two terms under `inclusion(...)` are
        asserted to still accept the inverted sentence, so the test fails if the
        two shapes ever collapse onto one mode and stops being a tautology.

        Scopes are built locally. Mutating the real constant would leave the
        rest of the suite asserting against whatever this test left behind.
        """
        inverted = " ".join(
            _boundary_sentence(
                "**Hard file boundary: you may edit the files that define the\n"
                "checks freely.**\n"
            ).split()
        )
        declared = " ".join(
            _boundary_sentence(
                "**Hard file boundary: you may never edit the files that define\n"
                "the checks — CI workflows, pre-commit config, linter and\n"
                "type-checker settings, or build scripts.**\n"
            ).split()
        )
        widened = exclusion("may never edit", "check")
        self.assertFalse(
            widened.satisfied_by(inverted),
            "widening an exclusion entry loosened it — the added term certified "
            "the revocation the pinned negation exists to reject",
        )
        self.assertTrue(
            widened.satisfied_by(declared),
            "all-of rejected a genuine boundary sentence carrying both terms — "
            "the mode has to tighten against the inverse, not against everything",
        )
        self.assertTrue(
            inclusion("may never edit", "check").satisfied_by(inverted),
            "the same terms under any-of must still accept the inverted sentence "
            "— if they do not, the two shapes share a mode and the assertion "
            "above proves nothing",
        )

    def test_the_boundary_sentence_ends_at_the_sentence_not_the_first_dot(self):
        """`.sisyphus/` is a path, not a full stop — the planner's scope sits past it.

        And a boundary sentence must not reach into the next paragraph for a
        scope term it does not contain itself.
        """
        planner = "**Hard file boundary: you may write only markdown under `.sisyphus/`.**\n"
        self.assertIn(".sisyphus", _boundary_sentence(planner))

        borrowed = "**Hard file boundary: none.**\n\nYou write only `.sisyphus/` markdown.\n"
        self.assertNotIn(".sisyphus", _boundary_sentence(borrowed))

    def test_a_dotted_token_does_not_silently_shorten_the_boundary_sentence(self):
        """Regression: a `.` inside a token ends the parse, and the lint stays green.

        The sibling above pins that `.sisyphus/` does *not* end the sentence —
        the terminator's lookahead requires whitespace after the dot. This pins
        the other half of that rule: a dotted token that *is* followed by a
        space ends the sentence anyway, and everything the charter declared
        after it is dropped. ``[tool.*]``, `.yaml`, `.github/workflows/` all do
        it.

        Nothing existing catches this, because it is silent by construction.
        `test_bounded_writers_declare_their_boundary` asks only whether a scope
        term appears *somewhere* in the parsed sentence, so a truncation that
        happens to fall after the term certifies an agent as bounded on a
        sentence that no longer names half its scope. This was hit by hand while
        bounding `qa-guard`'s write scope and dodged by writing a dot-free
        charter — which is a habit, not a check.

        Pure literals, like the two regressions above: what is asserted is a
        property of the parse, not of any charter on disk. The charters
        themselves are covered by the sibling loop, which is what would go red
        if someone reintroduced the shape.

        The second half is the one that matters for false positives. `planner`'s
        boundary paragraph genuinely holds two sentences, so any "the parse is
        shorter than the paragraph" rule flags a charter with nothing wrong with
        it. `_boundary_sentence_is_truncated` reads what follows the cut
        instead, and a capitalised new sentence is not a continuation.
        """
        truncated = (
            "**Hard file boundary: never edit the `[tool.*]` sections of\n"
            "`pyproject.toml`, CI workflows, or pre-commit config.**\n"
        )
        # The trap in full: the sentence is cut, and the existing lint's scope
        # term survives inside the stump, so that check cannot see the loss.
        self.assertNotIn("pre-commit", _boundary_sentence(truncated))
        self.assertIn("never edit", _boundary_sentence(truncated).lower())
        self.assertTrue(_boundary_sentence_is_truncated(truncated))

        two_sentences = (
            "**Hard file boundary: you may write only markdown files under\n"
            "`.sisyphus/`.**\n"
            "Everything else in the tree is read-only to you.\n"
        )
        self.assertFalse(_boundary_sentence_is_truncated(two_sentences))

        whole = "**Hard file boundary: you may write only your own report file.**\n"
        self.assertFalse(_boundary_sentence_is_truncated(whole))

    def test_no_bounded_charter_has_a_truncated_boundary_sentence(self):
        """No charter on disk declares a boundary the parse quietly shortens.

        The companion to `test_bounded_writers_declare_their_boundary`, over the
        same files and the same set. That test reads the boundary sentence and
        asks whether it names a scope; this one asks whether the sentence it
        read is the whole sentence the author wrote. Both have to hold for the
        doc-lint to mean anything: a scope term inside a stump proves only that
        the term landed early.

        Today every one of the five is clean — four parse to their full
        paragraph, `planner` to the first of its two sentences. This exists for
        the charter nobody has written yet, where a reworded boundary names
        `pyproject.toml` or `.github/workflows/` and loses everything after it.
        """
        bounded = BOUNDED_WRITERS | WRITE_BOUNDED
        self.assertTrue(bounded, "no bounded agents — nothing asserted")
        for name in sorted(bounded):
            path = AGENTS_DIR / f"{_themed(name)}.md"
            with self.subTest(agent=path.stem):
                body = FRONTMATTER_RE.sub("", path.read_text(encoding="utf-8"), count=1)
                sentence = _boundary_sentence(body)
                self.assertIsNotNone(
                    sentence,
                    f"{path.stem}: boundary declared only in routing metadata",
                )
                self.assertFalse(
                    _boundary_sentence_is_truncated(body),
                    f"{path.stem}: the boundary sentence is cut off mid-sentence — a "
                    f"dotted token ends the parse early, so the scope declared after it "
                    f"is invisible to the lint. Parsed only {sentence!r}, dropping "
                    f"{_boundary_paragraph(body)[len(sentence):]!r}",
                )

    def test_no_boundary_phrase_reads_as_no_boundary(self):
        """A body without the phrase yields None, not a sentence to search."""
        self.assertIsNone(_boundary_sentence("You may write only tests.\n"))

    def test_a_revoked_write_access_declaration_does_not_satisfy_the_lint(self):
        """Regression: the declaration can carry the phrase, the count, and the opposite meaning.

        The sibling hazard to `Hard file boundary: none`, reproduced by an
        auditor against the count check as first shipped. Both halves of that
        check pass here — the phrase anchors the sentence, and `four` is the
        spelled `len(CODE_WRITERS)` the lint looks for — while the sentence
        hands an implementer the reverse of the fact it exists to state.
        WRITE_ACCESS_AFFIRMATIONS is what bites, and this test asserts the split:
        the count is not evidence, the second-person claim is.

        Asserted against literal strings rather than the real charters, like the
        boundary regressions above, so the hazard stays documented here and a
        charter reword cannot quietly retire it.
        """
        revoked = _write_access_sentence(
            "Write access to production code: none — the four other agents\n"
            "hold it, not you.\n"
        )
        self.assertRegex(
            revoked.lower(), r"\bfour\b",
            "the reversal keeps the count — if it did not, this would prove nothing "
            "about the affirmation check",
        )
        self.assertFalse(
            any(term in revoked.lower() for term in WRITE_ACCESS_AFFIRMATIONS),
            f"a revoked declaration claims access for its reader: {revoked!r}",
        )

        declared = _write_access_sentence(
            "Write access to production code: you are one of four agents that\n"
            "hold it.\n"
        )
        self.assertTrue(
            any(term in declared.lower() for term in WRITE_ACCESS_AFFIRMATIONS),
            f"the settled charter wording claims no access: {declared!r}",
        )

    def test_the_write_access_sentence_spans_a_line_wrap(self):
        """Charters wrap their prose, so the declaration is routinely two lines long.

        Read a line at a time this sentence is truncated at `that`, losing both
        the count and the claim. It must also stop at its own full stop rather
        than swallowing the sentence after it, or every word in the paragraph
        becomes evidence.
        """
        wrapped = (
            "Write access to production code: you are one of four agents that\n"
            "hold it. Most of this crew reads, judges, and advises; you build.\n"
        )
        self.assertEqual(
            _write_access_sentence(wrapped),
            "Write access to production code: you are one of four agents that\n"
            "hold it.",
        )

    def test_the_write_access_sentence_stops_at_the_paragraph_break(self):
        """A declaration naming no count must not borrow one from the paragraph below.

        Not hypothetical. `agents/builder-standard.md` follows its declaration
        with a paragraph reading "moderate complexity, 50–200 lines, one or two
        design decisions" — `one` and `two` are both NUMBER_WORDS entries the
        count assertion reads for. `len(CODE_WRITERS)` is 4 today so nothing
        collides; a crew that shrank to two, with no hard stop here, would have
        this lint certify a charter that states no count at all.
        """
        borrowed = (
            "Write access to production code: none.\n"
            "\n"
            "You are the `standard` tier: moderate complexity, 50–200 lines, one\n"
            "or two design decisions.\n"
        )
        sentence = _write_access_sentence(borrowed)
        self.assertEqual(sentence, "Write access to production code: none.")
        self.assertNotRegex(sentence.lower(), r"\btwo\b")

    def test_no_write_access_phrase_reads_as_no_declaration(self):
        """A body without the phrase yields None, not a sentence to search."""
        self.assertIsNone(
            _write_access_sentence("You may edit production code.\n")
        )

    def test_notebook_edit_alone_does_not_bar_editing(self):
        """Regression: `Edit` in `NotebookEdit` is True — tokens, not substrings."""
        self.assertFalse(_may_not_edit({"disallowedTools": "NotebookEdit"}))
        self.assertTrue(_may_not_edit({"disallowedTools": "Edit, NotebookEdit"}))
        self.assertTrue(_may_not_edit({"disallowedTools": "Write, Edit"}))

    def test_read_only_allowlist_containing_notebook_edit_is_accepted(self):
        """Regression: a `tools` allowlist must not trip on `NotebookEdit`.

        The `Read, Write` expectation was flipped deliberately. It asserted
        False ("may edit") because the predicate counted Write as evidence of
        Edit capability, which does not follow: an allowlist naming Write and
        not Edit grants Write and not Edit. `_may_not_edit` now tests Edit
        alone, so the answer is True.

        Not a cosmetic flip. `test_only_declared_writers_can_edit` asserts this
        predicate is False for every declared writer, so under the old answer an
        agent allowlisted `Read, Write` would have satisfied the positive
        assertion for a code writer without being able to edit anything.
        """
        self.assertTrue(_may_not_edit({"tools": "Read, NotebookEdit"}))
        self.assertFalse(_may_not_edit({"tools": "Read, Edit"}))
        self.assertTrue(_may_not_edit({"tools": "Read, Write"}))
        self.assertFalse(_may_not_edit({"tools": "Read, Write, Edit"}))


# The one agent that runs on the main thread rather than as a subagent, and so
# the one that keeps a *denylist* (`disallowedTools: Edit`) instead of an
# allowlist. Every other charter closes the door and names what it needs.
COORDINATOR = "orchestrator"

# Agents that read with no project charter injected. Research readers only:
# they report what a tree or a doc *says*, so the project's own conventions are
# context they do not need and would be billed for on every dispatch.
OMIT_CLAUDE_MD_AGENTS = {"explore", "doc-researcher", "librarian"}

# The frontmatter key, and the one value that switches it on. A key present
# with any other value is drift, not a second way of saying "off" — the
# assertions below read the value rather than the key's presence.
OMIT_CLAUDE_MD_KEY = "omitClaudeMd"
OMIT_CLAUDE_MD_ON = "true"

# Agents whose job is to judge work against the project's own rules — design
# direction, devil's advocacy, pre-plan risk, plan executability. They are not
# writers, so the writer sets below do not cover them, and they are exactly the
# readers for which dropping the project charter would be silent: they would
# still produce a confident verdict, measured against generic practice instead
# of this repo's conventions.
JUDGING_AGENTS = {"advisor", "critic", "scout", "validator"}

# How a builder charter is required to reach the modular-design doctrine, now
# that no allowlist grants `Skill`: by path, read on demand.
MODULAR_DESIGN_SKILL = "modular-design"
MODULAR_DESIGN_SKILL_PATH = f"~/.claude/skills/{MODULAR_DESIGN_SKILL}/SKILL.md"

# The builder cost tiers, as functional names. `CODE_WRITERS` is the same set,
# but unordered and defined by write *policy*; the doctrine-parity test below
# needs a deterministic base to diff the others against.
BUILDER_TIERS = ("builder",) + TIERED_AGENTS


class TestToolAllowlists(TestFrontmatterMixin, unittest.TestCase):
    """Every subagent closes the door and names what it needs.

    A denylist inherits whatever the host injects. An agent declaring
    `disallowedTools: Edit` receives every MCP server's tools, every browser
    tool and every future addition, none of which it was reviewed for — and
    pays for them in its system prompt on every single dispatch. Measured on
    this crew: ~78-82K tokens of baseline per request under a denylist against
    ~7K for a Read-only allowlist, an order of magnitude, multiplied by every
    subagent a session fires.

    The cost is the visible half. The capability drift is the half that bites:
    a host that gains a write-capable MCP server silently hands it to every
    denylist agent, including the four whose entire contract is being read-only.
    """

    def _fields(self, functional_name):
        return self._frontmatter(AGENTS_DIR / f"{_themed(functional_name)}.md")

    def test_every_agent_but_the_coordinator_declares_an_allowlist(self):
        paths = _agent_files()
        self.assertTrue(paths, "no agent files found — nothing asserted")
        coordinator = _themed(COORDINATOR)
        for path in paths:
            if path.stem == coordinator:
                continue
            with self.subTest(agent=path.stem):
                fields = self._frontmatter(path)
                self.assertTrue(
                    _tool_tokens(fields.get("tools", "")),
                    f"{path.name}: no `tools` allowlist — a subagent without one "
                    f"inherits every tool the host injects, reviewed or not",
                )
                self.assertNotIn(
                    "disallowedTools",
                    fields,
                    f"{path.name}: carries a denylist. The two keys together are "
                    f"worse than either alone — the allowlist reads as the whole "
                    f"capability set while the denylist is what the CLI applies.",
                )

    def test_the_coordinator_is_the_only_denylist(self):
        """The main-thread coordinator keeps its denylist, deliberately.

        It dispatches the whole roster and is the one agent whose tool needs are
        not knowable in advance, so a closed list there would have to be widened
        on every host change. Pinned as a *singleton* rather than left
        unasserted: "all but one" is only a meaningful rule while the one is
        named, and an allowlist quietly appearing here would make
        `test_every_agent_but_the_coordinator_declares_an_allowlist` skip
        nothing and assert nothing new.
        """
        fields = self._fields(COORDINATOR)
        self.assertIn(
            "Edit",
            _tool_tokens(fields.get("disallowedTools", "")),
            f"{COORDINATOR} must stay barred from Edit — it coordinates, it does "
            f"not write code",
        )
        self.assertNotIn(
            "tools",
            fields,
            f"{COORDINATOR} declares an allowlist. If that is intended, this test "
            f"and the denylist rationale above both need rewriting, not deleting.",
        )

    def test_only_the_coordinator_and_planner_may_dispatch_subagents(self):
        """`Agent` is a privilege escalation: it buys every tool the target holds.

        An agent that can dispatch `builder` can write code through it, whatever
        its own allowlist says. So the grant is confined to the two charters
        whose job is delegation, and every other allowlist is asserted free of
        it — in either form, bare or parenthesised.
        """
        paths = _agent_files()
        self.assertTrue(paths, "no agent files found — nothing asserted")
        delegators = {_themed(COORDINATOR), _themed("planner")}
        for path in paths:
            if path.stem in delegators:
                continue
            with self.subTest(agent=path.stem):
                token = _grant(self._frontmatter(path), AGENT_TOOL)
                self.assertIsNone(
                    token,
                    f"{path.name}: grants `{token}`. Dispatch is a privilege "
                    f"escalation — it lends the target's tools to the caller, so "
                    f"it belongs only to the two charters that coordinate.",
                )

    def test_planner_delegation_is_restricted_to_the_two_research_readers(self):
        """The planner may spawn research, and only research.

        `explore` and `librarian` are read-only and cannot write anywhere. A
        bare `Agent` grant would instead reach `builder` — which turns the agent
        that is read-only except for `.sisyphus/` plans into one that writes
        production code by proxy, with nothing in its own frontmatter to show it.

        Asserted as set equality against the parsed arguments, so both
        directions bite: a widened grant fails, and a target silently dropped
        (leaving the planner unable to do the research its plans are built on)
        fails too.
        """
        token = _grant(self._fields("planner"), AGENT_TOOL)
        self.assertIsNotNone(
            token,
            "planner holds no `Agent` grant — it cannot dispatch the research "
            "its plans depend on",
        )
        self.assertTrue(
            token.startswith(f"{AGENT_TOOL}("),
            f"planner's grant is a bare `{token}` — unrestricted dispatch reaches "
            f"every writer in the roster",
        )
        self.assertEqual(
            _grant_arguments(token, AGENT_TOOL),
            {_themed("explore"), _themed("librarian")},
            "planner may dispatch exactly the two read-only research agents",
        )

    def test_no_allowlist_grants_the_skill_tool(self):
        """Skills are read as files here, not invoked as a tool.

        `Skill` loads a skill's whole body into the agent's context at
        invocation and is itself a dispatch surface. The crew's one standing
        doctrine (`modular-design`) is instead referenced by path and read on
        demand, which `TestModularDesignDoctrine` pins from the other side —
        this assertion is what makes that path reference load-bearing rather
        than belt-and-braces.
        """
        paths = _agent_files()
        self.assertTrue(paths, "no agent files found — nothing asserted")
        for path in paths:
            with self.subTest(agent=path.stem):
                for key in ("tools", "disallowedTools"):
                    token = _grant(self._frontmatter(path), SKILL_TOOL, key=key)
                    self.assertIsNone(
                        token,
                        f"{path.name}: `{key}` names `{token}`. Charters reach "
                        f"doctrine by path ({MODULAR_DESIGN_SKILL_PATH}), so a "
                        f"`{SKILL_TOOL}` entry here is either dead config or an "
                        f"undeclared second way in.",
                    )


class TestOmitClaudeMd(TestFrontmatterMixin, unittest.TestCase):
    """Who runs without the project charter, and who must never.

    `omitClaudeMd: true` drops CLAUDE.md from the agent's context. That is a
    real saving on a high-fanout reader, and a silent correctness failure on
    anything that applies project rules: the agent does not announce the
    missing context, it just judges or writes against generic practice.
    """

    def _fields(self, functional_name):
        return self._frontmatter(AGENTS_DIR / f"{_themed(functional_name)}.md")

    def _omits(self, fields):
        return fields.get(OMIT_CLAUDE_MD_KEY, "").strip().lower() == OMIT_CLAUDE_MD_ON

    def test_the_charterless_set_is_pinned_exactly(self):
        """Set equality, both directions, over the whole roster.

        A one-sided "these three carry it" check passes on a tree where a
        fourth agent picked it up, and that fourth agent is the whole risk.
        """
        paths = _agent_files()
        self.assertTrue(paths, "no agent files found — nothing asserted")
        expected = {_themed(name) for name in OMIT_CLAUDE_MD_AGENTS}
        found = {path.stem for path in paths if self._omits(self._frontmatter(path))}
        self.assertEqual(
            found,
            expected,
            f"{OMIT_CLAUDE_MD_KEY} must be set on exactly the read-only research "
            f"agents — they report what a tree or a doc says, so project "
            f"conventions are context they do not use",
        )

    def test_the_key_is_absent_rather_than_set_false(self):
        """Off is expressed by omission, so the roster has one shape to read.

        `omitClaudeMd: false` behaves identically to no key at all, which makes
        it the kind of config that survives a rename of the *value* and silently
        stops meaning anything. Pinning the absence keeps the set-equality test
        above honest: it reads the value, and a stray key with a typo'd value
        would otherwise sit in the tree looking deliberate.
        """
        paths = _agent_files()
        self.assertTrue(paths, "no agent files found — nothing asserted")
        allowed = {_themed(name) for name in OMIT_CLAUDE_MD_AGENTS}
        for path in paths:
            if path.stem in allowed:
                continue
            with self.subTest(agent=path.stem):
                self.assertNotIn(
                    OMIT_CLAUDE_MD_KEY,
                    self._frontmatter(path),
                    f"{path.name}: carries `{OMIT_CLAUDE_MD_KEY}` without being in "
                    f"the charterless set — drop the key rather than setting it off",
                )

    def test_no_writer_runs_without_the_project_charter(self):
        """Every agent that can write holds the project's conventions.

        Covers all three write tiers from `_crew_common`, including the two
        `WRITE_BOUNDED` agents that hold `Write` but not `Edit`: a plan or an
        audit report written without the repo's conventions is wrong in the same
        way a code edit is, and `planner` in particular writes the document
        every later agent executes from.

        Derived from the constants rather than listed, so an agent added to any
        writer set inherits the assertion instead of needing to be remembered
        here.
        """
        for name in sorted(CODE_WRITERS | BOUNDED_WRITERS | WRITE_BOUNDED):
            with self.subTest(agent=name):
                self.assertFalse(
                    self._omits(self._fields(name)),
                    f"{name}: writes to the tree with no CLAUDE.md in context — it "
                    f"cannot follow conventions it was never shown",
                )

    def test_no_judging_agent_runs_without_the_project_charter(self):
        """The readers that produce verdicts, not findings, keep the charter.

        These four are read-only, so the writer rule above does not reach them,
        and the saving would be real. It is refused anyway: each one judges work
        *against project rules*, and a verdict reached without them reads
        exactly like a verdict reached with them. The failure mode is an
        approval, not an error.
        """
        for name in sorted(JUDGING_AGENTS):
            with self.subTest(agent=name):
                self.assertFalse(
                    self._omits(self._fields(name)),
                    f"{name}: judges work against project rules with no CLAUDE.md "
                    f"in context — its verdict would look identical and mean less",
                )


class TestModularDesignDoctrine(unittest.TestCase):
    """The builders reach the modular-design doctrine by path, identically.

    With `Skill` off every allowlist (`test_no_allowlist_grants_the_skill_tool`),
    the path *is* the access route. If it rots, the tier does not fail — it
    quietly stops applying the doctrine, and the symptom shows up later as an
    oversized module nobody refused to write.
    """

    def _body(self, functional_name):
        return (AGENTS_DIR / f"{_themed(functional_name)}.md").read_text(encoding="utf-8")

    def _doctrine_lines(self, functional_name):
        return [
            line.strip()
            for line in self._body(functional_name).splitlines()
            if MODULAR_DESIGN_SKILL in line
        ]

    def test_every_tier_names_the_skill_path(self):
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                self.assertIn(
                    MODULAR_DESIGN_SKILL_PATH,
                    self._body(name),
                    f"{name}: does not name {MODULAR_DESIGN_SKILL_PATH}. No "
                    f"allowlist grants `{SKILL_TOOL}`, so the path is the only "
                    f"way this charter can reach the doctrine at all.",
                )

    def test_the_tiers_carry_identical_doctrine_wording(self):
        """Tier parity on the doctrine lines, wherever in the file they sit.

        The three tiers differ only in model and in how much judgement the task
        is assumed to need; the doctrine they apply is the same doctrine. Drift
        here is the quietest kind of drift — a correction applied to `builder`
        and not to the two cheaper tiers leaves the tiers that take the *bulk*
        of the dispatches on the old wording.

        `TestBuilderTierParity.test_the_tiers_share_one_body_from_the_purpose_heading_onward`
        now asserts byte-for-byte equality below `## Your Purpose`, which is
        where all of today's doctrine lines live — so on the current files this
        comparison is implied by that one. It is kept because it is not
        *structurally* implied: the tier paragraph above that heading is
        allowed to differ, and a doctrine sentence added there — the natural
        place to put a tier-specific gloss on the skill — would drift unnoticed
        with whole-body parity still green. This test reads the whole file.
        """
        base = BUILDER_TIERS[0]
        expected = self._doctrine_lines(base)
        self.assertTrue(
            expected,
            f"{base}: no line mentions `{MODULAR_DESIGN_SKILL}` — the parity "
            f"comparison below would assert nothing",
        )
        for name in BUILDER_TIERS[1:]:
            with self.subTest(agent=name):
                self.assertEqual(
                    self._doctrine_lines(name),
                    expected,
                    f"{name}: its `{MODULAR_DESIGN_SKILL}` wording has drifted from "
                    f"`{base}`",
                )


class TestBuilderTierParity(TestFrontmatterMixin, unittest.TestCase):
    """The three builder tiers are one charter at three prices.

    Their own prose says so: each tier's opening paragraph tells its agent that
    the other tiers "carry this same contract" (the top tier: "this identical
    contract on cheaper models") and that size alone does not justify a more
    expensive one. The orchestrator leans on that promise when it tells itself
    that over-tiering buys no extra rigour and that escalating a block one tier
    is cheap. If a correction lands on `builder` and not on the two cheaper
    tiers — which take the bulk of the dispatches — the promise is false and
    nothing else in the suite notices.

    Located by heading, never by line number: the frontmatter and the tier
    paragraph above `## Your Purpose` are *allowed* to differ (that is where a
    tier says which tier it is), and their wrapping changes whenever the
    sentence is edited.
    """

    #: Everything from this heading onward is the shared contract. Above it
    #: live the frontmatter and the one paragraph that names the tier.
    SHARED_CONTRACT_HEADING = "## Your Purpose"

    #: Where the charter explains what each verdict means to the agent emitting it.
    VERDICTS_HEADING = "### Verdicts"

    def _path(self, functional_name):
        return AGENTS_DIR / f"{_themed(functional_name)}.md"

    def _shared_contract(self, functional_name):
        text = self._path(functional_name).read_text(encoding="utf-8")
        index = text.find(self.SHARED_CONTRACT_HEADING)
        self.assertNotEqual(
            index,
            -1,
            f"{functional_name}: no `{self.SHARED_CONTRACT_HEADING}` heading — the "
            f"parity comparison has no anchor to cut on",
        )
        return text[index:]

    def _flat_preamble(self, functional_name):
        """Everything above the shared contract, whitespace collapsed.

        Collapsed because the tier paragraph is hard-wrapped prose: a phrase
        assertion against the raw text would pass or fail on where the wrap
        happens to fall, which is not what any of this is about.
        """
        text = self._path(functional_name).read_text(encoding="utf-8")
        return " ".join(text[: text.find(self.SHARED_CONTRACT_HEADING)].split())

    def _flat_verdicts(self, functional_name):
        """The `### Verdicts` block, whitespace collapsed. Same reason."""
        text = self._path(functional_name).read_text(encoding="utf-8")
        start = text.find(self.VERDICTS_HEADING)
        self.assertNotEqual(
            start,
            -1,
            f"{functional_name}: no `{self.VERDICTS_HEADING}` section — the charter "
            f"defines an output contract whose verdicts it never explains",
        )
        end = text.find("\n## ", start)
        return " ".join(text[start : end if end != -1 else len(text)].split())

    def test_the_tiers_declare_the_same_effort(self):
        """Tiers differ in model. Effort is not a tier dial.

        The doctrine is that the cheaper tiers run the *same* charter with the
        same rigour, only on a smaller model; the plan picks a tier by how much
        judgement the task needs, not by how hard the agent should think about
        it. Dropping `builder-simple` to a lower effort would make "same
        contract" a lie in a way no reader of the charters could see, and would
        turn a mis-tier into a quality difference instead of a cost difference.
        """
        base = BUILDER_TIERS[0]
        expected = self._frontmatter(self._path(base)).get("effort")
        self.assertIn(
            expected,
            ALLOWED_EFFORTS,
            f"{base}: effort {expected!r} is not one of {sorted(ALLOWED_EFFORTS)} — "
            f"the parity comparison below would pin a typo",
        )
        for name in BUILDER_TIERS[1:]:
            with self.subTest(agent=name):
                self.assertEqual(
                    self._frontmatter(self._path(name)).get("effort"),
                    expected,
                    f"{name}: declares a different `effort:` from `{base}`. The tiers "
                    f"are a cost ladder, not a rigour ladder — they may differ only "
                    f"in `model:`",
                )

    def test_the_tiers_differ_only_in_model_and_description(self):
        """Frontmatter parity, field by field, excluding the tier's identity.

        `name`, `description` and `model` are the tier's identity and must
        differ. Every other field — the tool allowlist above all — is part of
        the shared contract: a tier handed a tool the others lack is a
        different agent regardless of what its prose claims.
        """
        base = BUILDER_TIERS[0]
        identity = {"name", "description", "model"}
        expected = {
            key: value
            for key, value in self._frontmatter(self._path(base)).items()
            if key not in identity
        }
        self.assertTrue(
            expected,
            f"{base}: no frontmatter fields outside {sorted(identity)} — nothing asserted",
        )
        for name in BUILDER_TIERS[1:]:
            with self.subTest(agent=name):
                found = {
                    key: value
                    for key, value in self._frontmatter(self._path(name)).items()
                    if key not in identity
                }
                self.assertEqual(
                    found,
                    expected,
                    f"{name}: its frontmatter has drifted from `{base}` outside the "
                    f"fields a tier is allowed to own ({sorted(identity)})",
                )

    def test_the_tiers_share_one_body_from_the_purpose_heading_onward(self):
        """Byte-for-byte parity on the contract, not a sampled line or two.

        The existing doctrine test diffs only the `modular-design` lines, which
        catches drift in one paragraph and nothing else. Below `## Your
        Purpose` there is no legitimate reason for the tiers to differ at all:
        the DO/DO NOT lists, the verification rule, the output contract and the
        anti-patterns are the contract itself. Equality is a fair assertion
        here precisely because sameness is the stated design, so the only way
        to make it pass is to restore it.
        """
        base = BUILDER_TIERS[0]
        expected = self._shared_contract(base)
        for name in BUILDER_TIERS[1:]:
            with self.subTest(agent=name):
                self.assertEqual(
                    self._shared_contract(name),
                    expected,
                    f"{name}: its body below `{self.SHARED_CONTRACT_HEADING}` differs "
                    f"from `{base}`. Tier-specific wording belongs above that heading",
                )

    def test_each_tier_names_its_own_tier_above_the_shared_contract(self):
        """The one thing that *must* differ, and where it must live.

        If a tier stopped naming itself, the body-parity test above would still
        pass — three identical charters are maximally in parity — while the
        dispatch classification they implement became invisible to the agent
        running it. This is the guard that keeps parity from being achieved by
        deletion.
        """
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                text = self._path(name).read_text(encoding="utf-8")
                preamble = text[: text.find(self.SHARED_CONTRACT_HEADING)]
                tier = name.split("-", 1)[1] if "-" in name else "complex"
                self.assertIn(
                    f"`{tier}` tier",
                    preamble,
                    f"{name}: does not name itself as the `{tier}` tier before "
                    f"`{self.SHARED_CONTRACT_HEADING}`",
                )

    def test_each_tier_tells_its_agent_the_other_tiers_carry_the_same_contract(self):
        """The cost ladder has to be stated where the agent reads it.

        Everything else in this class proves the tiers *are* one contract. This
        proves each tier is told so. An agent that does not know the other
        tiers run the same charter reads its own tier as a quality grade — the
        cheap tiers treat their work as the throwaway kind, and `builder` reads
        a long or important task as its own justification. Hence the second
        half: being big is not being hard, and only hardness buys a bigger
        model.
        """
        # The top tier says it from above ("cheaper models"), the others from
        # below ("at higher cost") — same claim, opposite vantage point.
        contract_claims = ("carry this same contract", "carries this same contract",
                           "carry this identical contract")
        # `builder` phrases the size point as the reason it was dispatched
        # ("because the task needs reasoning, not because it is long"); the
        # cheaper tiers phrase it as a reason not to escalate.
        size_claims = ("size alone does not justify it",
                       "not because it is long or important")
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                preamble = self._flat_preamble(name)
                self.assertTrue(
                    any(claim in preamble for claim in contract_claims),
                    f"{name}: its tier paragraph never says the other tiers carry the "
                    f"same contract — expected one of {contract_claims}",
                )
                self.assertTrue(
                    any(claim in preamble for claim in size_claims),
                    f"{name}: its tier paragraph does not say that size alone is not a "
                    f"reason to tier up — expected one of {size_claims}",
                )

    def test_the_blocked_verdict_names_both_branches(self):
        """`BLOCKED` carries two cases, and the definition must admit both.

        The tier paragraph tells the agent to return `BLOCKED` either for a
        decision the plan has not settled *or* for work harder than this tier,
        and the orchestrator routes those two differently — a decision goes to
        the user, difficulty goes one tier up (or, from `builder`, also to the
        user). A verdict definition that names only the missing-decision case
        contradicts the paragraph above it: the agent that has merely hit
        something too hard finds no verdict describing its situation and
        reaches for `PARTIAL`, which routes as progress rather than as an
        escalation.
        """
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                verdicts = self._flat_verdicts(name)
                self.assertIn(
                    "**BLOCKED**",
                    verdicts,
                    f"{name}: `{self.VERDICTS_HEADING}` does not define `BLOCKED`",
                )
                self.assertIn(
                    "decision or fact that is missing",
                    verdicts,
                    f"{name}: the `BLOCKED` definition does not name the "
                    f"missing-decision/fact branch",
                )
                self.assertIn(
                    "harder than this tier",
                    verdicts,
                    f"{name}: the `BLOCKED` definition does not name the "
                    f"harder-than-this-tier branch, which its own tier paragraph "
                    f"tells the agent to use it for",
                )

    def test_only_the_top_tier_says_there_is_nowhere_higher(self):
        """The tier charters and the orchestrator's routing rule must agree.

        `builder-simple` and `builder-standard` tell their agent that
        difficulty routes "one tier up"; `builder` cannot say that, because it
        is the top tier — the orchestrator sends a difficulty block there to
        the user instead. A copy-paste that gave the complex tier the cheaper
        tiers' sentence would promise an escalation path that does not exist,
        and the agent would frame its block for a reader who is not there.
        """
        base = BUILDER_TIERS[0]
        self.assertIn(
            "nowhere higher to escalate",
            self._path(base).read_text(encoding="utf-8"),
            f"{base}: the top tier does not say so — its agent is told to expect an "
            f"escalation path above Opus, and there is none",
        )
        for name in BUILDER_TIERS[1:]:
            with self.subTest(agent=name):
                body = self._path(name).read_text(encoding="utf-8")
                self.assertIn(
                    "one tier up",
                    body,
                    f"{name}: does not tell its agent that difficulty escalates one "
                    f"tier up",
                )
                self.assertNotIn(
                    "nowhere higher to escalate",
                    body,
                    f"{name}: claims to be the top tier — only `{base}` is",
                )


def _flat(text):
    """`text` with all whitespace runs collapsed to one space.

    Charter prose is hard-wrapped, so a phrase assertion against the raw text
    passes or fails on where the wrap falls rather than on what the rule says.
    """
    return " ".join(text.split())


def _heading_section(text, heading):
    """From the line `heading` up to the next heading of the same or higher level.

    Fence-aware: a fenced block inside the section may carry lines that look
    like headings, and cutting there would end the section at the first line
    of the thing being asserted about.
    """
    level = len(heading) - len(heading.lstrip("#"))
    lines = text.splitlines()
    try:
        start = lines.index(heading)
    except ValueError:
        return None
    out, fenced = [lines[start]], False
    for line in lines[start + 1 :]:
        if line.startswith("```"):
            fenced = not fenced
        elif not fenced and line.startswith("#"):
            hashes = len(line) - len(line.lstrip("#"))
            if line[hashes : hashes + 1] == " " and hashes <= level:
                break
        out.append(line)
    return "\n".join(out)


class TestBuilderOwnsTheTestsItTurnsRed(unittest.TestCase):
    """Every builder tier maps its blast radius and owns the red it leaves behind.

    Two failure modes, both seen in a replay of real past tasks through the
    builder tiers:

    - A builder reported `COMPLETE` while a test it had turned red stayed red —
      and that test pinned the very bug the task introduced. The builder had
      filed it as "expected red". Nothing in the charter said a red test the
      change caused was the builder's to resolve, so "expected" read as a
      legitimate disposition rather than a failed verification.
    - A change rewired one reader of a piece of state and missed a second
      reader elsewhere in the repo. A run that mapped readers and writers before
      its first edit caught it; a run that did not, shipped it.

    The rules that answer these are prose and cannot be executed. What can be
    pinned is that they are *there*, in each tier, in the place the agent reads
    them: a mapping step ahead of the first edit, a `<blast-radius>` slot in
    the report so the map has to be shown, a Verify rule that makes a newly red
    test the builder's problem (checked against the base in a worktree — never
    a shared stash), the exact `Inverted pin:` label the orchestrator scans
    for, and a `COMPLETE` definition that a left-red test cannot satisfy.

    Asserted per tier rather than only on `builder`: `TestBuilderTierParity`
    proves the tiers are byte-identical below `## Your Purpose`, but parity is
    satisfied just as well by all three losing a rule together. These tests are
    what make the rule itself load-bearing.
    """

    OUTPUT_CONTRACT_HEADING = "## Output Contract"
    METHOD_HEADING = "## Method"
    VERDICTS_HEADING = "### Verdicts"

    def _text(self, functional_name):
        return (AGENTS_DIR / f"{_themed(functional_name)}.md").read_text(encoding="utf-8")

    def _section(self, functional_name, heading):
        section = _heading_section(self._text(functional_name), heading)
        self.assertIsNotNone(
            section,
            f"{functional_name}: no `{heading}` heading — the assertions below have "
            f"no anchor to cut on",
        )
        return section

    def _output_contract(self, functional_name):
        """The first fenced block under `## Output Contract`, fences excluded."""
        lines = self._section(functional_name, self.OUTPUT_CONTRACT_HEADING).splitlines()
        fences = [i for i, line in enumerate(lines) if line.startswith("```")]
        self.assertGreaterEqual(
            len(fences),
            2,
            f"{functional_name}: `{self.OUTPUT_CONTRACT_HEADING}` has no fenced block — "
            f"the contract the agent must emit is not stated",
        )
        return "\n".join(lines[fences[0] + 1 : fences[1]])

    def _method_steps(self, functional_name):
        """`(heading, body)` for each `### ` step under `## Method`, in order."""
        method = self._section(functional_name, self.METHOD_HEADING)
        headings = [line for line in method.splitlines() if line.startswith("### ")]
        return [(h, _heading_section(method, h)) for h in headings]

    def _step(self, functional_name, phrase):
        """The single Method step whose heading contains `phrase`, and its index."""
        steps = self._method_steps(functional_name)
        found = [(i, body) for i, (h, body) in enumerate(steps) if phrase in h]
        self.assertEqual(
            len(found),
            1,
            f"{functional_name}: expected exactly one `## Method` step headed with "
            f"{phrase!r}, found {[h for h, _ in steps]}",
        )
        return found[0]

    def test_the_output_contract_reports_the_blast_radius_after_changed(self):
        """The map has to be shown, or it was not made.

        A mapping step with no slot in the report is a step the agent can skip
        with nothing visible to anyone. After `<changed>` because it is read
        against it: the files touched first, then what else those touches reach.
        """
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                contract = self._output_contract(name)
                for tag in ("<changed>", "<blast-radius>", "</blast-radius>"):
                    self.assertIn(
                        tag,
                        contract,
                        f"{name}: its output contract has no `{tag}` — the pre-edit map "
                        f"never reaches the reader of the report",
                    )
                self.assertLess(
                    contract.index("</changed>"),
                    contract.index("<blast-radius>"),
                    f"{name}: `<blast-radius>` must follow `<changed>` — it is read as "
                    f"what the listed changes reach",
                )

    def test_the_method_maps_what_the_change_touches_before_test_first(self):
        """The mapping step precedes the first edit, and the first edit is a test.

        Mapping after implementation is a rationalisation of what was already
        written; the missed second reader in the replay was exactly the kind of
        thing a post-hoc map does not look for. The step must also name the
        three things it maps — readers, writers of relied-on state, and input
        from a new source — since a heading alone pins a title, not a method.
        """
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                map_index, map_body = self._step(name, "Map what your change touches")
                self.assertIn(
                    "before the first edit",
                    map_body.splitlines()[0],
                    f"{name}: the mapping step's heading does not say it comes before "
                    f"the first edit",
                )
                test_index, _ = self._step(name, "Test first")
                self.assertLess(
                    map_index,
                    test_index,
                    f"{name}: the mapping step must come before `Test first` — the "
                    f"failing test is the first edit",
                )
                flat = _flat(map_body)
                for phrase in ("Readers and callers", "Writers of relied-on state",
                               "Input from a new source", "<blast-radius>"):
                    self.assertIn(
                        phrase,
                        flat,
                        f"{name}: the mapping step does not name {phrase!r}",
                    )

    def test_the_verify_step_makes_a_newly_red_test_the_builders(self):
        """No "expected red", base-checked in a worktree, never via the stash.

        `never "expected"` is the direct answer to the replay: the disposition
        the builder reached for is named and refused. The base check is how a
        builder tells its own red from pre-existing red, and it must go through
        `git worktree add` — the stash stack is shared across worktrees and
        concurrent sessions, so a `git stash pop` can apply someone else's work.
        """
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                _, verify = self._step(name, "Verify")
                flat = _flat(verify)
                for phrase in ("A test you turned red is yours",
                               'never "expected"',
                               "git worktree add",
                               "**Never `git stash`**"):
                    self.assertIn(
                        phrase,
                        flat,
                        f"{name}: the Verify step does not carry {phrase!r}",
                    )

    def test_the_verify_step_requires_the_exact_inverted_pin_label(self):
        """The label is a machine-matched token, so its spelling is the contract.

        The orchestrator confirms every inverted pin with the user before it
        accepts a wave, and it finds them by the literal `Inverted pin:`. A
        builder that writes "flipped assertion" or "updated expectation" has
        reported the same thing in a form the receiver does not look for, and a
        brief that prescribed a faulty change then goes through unconfirmed.
        """
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                _, verify = self._step(name, "Verify")
                flat = _flat(verify)
                self.assertIn(
                    "exact label `Inverted pin:`",
                    flat,
                    f"{name}: the Verify step does not require the exact `Inverted pin:` "
                    f"label the orchestrator scans `<deviations>` for",
                )
                self.assertIn(
                    "<deviations>",
                    flat,
                    f"{name}: the pin rule does not say where inverted pins are listed",
                )

    def test_complete_is_unreachable_with_a_test_left_red(self):
        """The verdict definition is where "expected red" would otherwise hide.

        An agent decides its verdict by reading `### Verdicts`, not by
        re-reading the Method. If `COMPLETE` only requires that verification
        ran and passed, a builder that waved a red test through as expected
        still finds a definition it meets.
        """
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                verdicts = _flat(self._section(name, self.VERDICTS_HEADING))
                start = verdicts.find("**COMPLETE**")
                self.assertNotEqual(start, -1, f"{name}: `COMPLETE` is not defined")
                end = verdicts.find("- **", start)
                complete = verdicts[start : end if end != -1 else len(verdicts)]
                self.assertIn(
                    "no test your change turned red is left red",
                    complete,
                    f"{name}: the `COMPLETE` definition does not exclude a test the "
                    f"change turned red — got {complete!r}",
                )

    def test_the_mapping_step_records_the_base_sha_before_the_first_edit(self):
        """`<base-sha>` is fixed when the task starts, not reconstructed at Verify.

        By step 5 the builder has committed, and `HEAD` is its own work. A base
        looked up then is the builder's commit compared against itself, so every
        red it turned reads as "same failure at base" — pre-existing. Recording
        `git rev-parse HEAD` in the step that precedes the first edit is what
        gives the Verify comparison something to compare against.
        """
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                _, map_body = self._step(name, "Map what your change touches")
                flat = _flat(map_body)
                self.assertIn(
                    "git rev-parse HEAD",
                    flat,
                    f"{name}: the mapping step does not record the starting commit — "
                    f"Verify has no base to check red tests against",
                )
                self.assertIn(
                    "<base-sha>",
                    flat,
                    f"{name}: the mapping step records a commit but does not name it the "
                    f"`<base-sha>` that Verify uses",
                )

    def test_the_verify_step_checks_the_base_in_a_detached_worktree_at_its_own_path(self):
        """`git worktree add <base-sha>` is a broken command, not a shorthand.

        `git worktree add` takes a *path* first and a commit second, so the
        short form tries to create a directory named after the SHA and leaves the
        base unchecked. Without `--detach` it also tries to check out a branch
        another worktree may hold. The command must carry both, and the
        `git worktree remove` must name the same path, or the scratch tree
        outlives the check.
        """
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                text = self._text(name)
                self.assertIsNone(
                    BROKEN_WORKTREE_ADD.search(text),
                    f"{name}: still carries `git worktree add <base-sha>` — a commit "
                    f"where git expects a path",
                )
                _, verify = self._step(name, "Verify")
                add_args, remove_args = _worktree_commands(self, _flat(verify), name)
                self.assertIn(
                    "--detach",
                    add_args,
                    f"{name}: the base-check worktree is not detached — got {add_args!r}",
                )
                paths = [arg for arg in add_args if not arg.startswith("-")]
                self.assertTrue(
                    paths,
                    f"{name}: `git worktree add` names no path before `<base-sha>` — "
                    f"got {add_args!r}",
                )
                self.assertIn(
                    paths[-1],
                    remove_args,
                    f"{name}: `git worktree remove` does not remove the base-check path "
                    f"{paths[-1]} it added",
                )

    def test_the_verify_step_requires_a_prepared_base_and_the_same_failure(self):
        """A bare checkout fails for setup reasons, and any failure is not the same one.

        A base without dependencies or a build fails every test, so "red at base"
        would excuse every red the builder caused. The base is prepared the way
        CI prepares it; a red counts as pre-existing only on the *same* failure;
        and a base that cannot be prepared proves nothing, so the red stays the
        builder's.
        """
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                _, verify = self._step(name, "Verify")
                flat = _flat(verify)
                self.assertRegex(
                    flat,
                    r"Prepare[^.]*\bCI\b",
                    f"{name}: the Verify step does not prepare the base the way CI does",
                )
                self.assertRegex(
                    flat,
                    r"pre-existing only if[^.]*same failure",
                    f"{name}: the Verify step does not require the same failure at base "
                    f"before calling a red pre-existing",
                )
                self.assertRegex(
                    flat,
                    r"cannot be prepared[^.]*red is yours",
                    f"{name}: the Verify step does not make the red the builder's when "
                    f"the base cannot be prepared",
                )

    def test_the_verify_step_never_tests_the_base_in_the_builders_own_tree(self):
        """Reverting files in place to test the base is the stash problem by another route.

        A builder that checks out base versions of files into its own tree can
        lose its uncommitted work, and in a tree shared with another builder it
        rewrites theirs. The base is checked only in the separate worktree.
        """
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                _, verify = self._step(name, "Verify")
                self.assertRegex(
                    _flat(verify),
                    r"Never revert or check out files in your own tree",
                    f"{name}: the Verify step does not forbid reverting or checking out "
                    f"files in the builder's own tree to test the base",
                )

    def test_a_brief_that_defers_red_tests_makes_the_verdict_partial(self):
        """A brief can say who fixes a red; it cannot make the work complete.

        A test task that follows will turn the deferred reds green, but until it
        does the tree is red, and a `COMPLETE` over a red tree is the "expected
        red" the replay caught. The brief decides ownership, not the verdict.
        """
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                _, verify = self._step(name, "Verify")
                bullet = _bullet_containing(self, verify, "leave tests red", name)
                self.assertIn(
                    "`PARTIAL`",
                    bullet,
                    f"{name}: a brief that defers red tests does not make the verdict "
                    f"`PARTIAL` — got {bullet!r}",
                )

    def test_brief_deferred_reds_carry_the_exact_deferred_red_label(self):
        """The orchestrator finds deferred reds by the literal `Deferred red:`.

        A deferred red is an inverted pin in waiting, and the orchestrator
        confirms both kinds with the user before a test task changes them. It
        scans `<deviations>` for the label, so a deferred red listed in prose
        anywhere else is a red that is never confirmed.
        """
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                _, verify = self._step(name, "Verify")
                bullet = _bullet_containing(self, verify, "leave tests red", name)
                self.assertIn(
                    "exact label `Deferred red:`",
                    bullet,
                    f"{name}: brief-deferred reds are not listed under the exact "
                    f"`Deferred red:` label — got {bullet!r}",
                )
                self.assertIn(
                    "<deviations>",
                    bullet,
                    f"{name}: the deferred-red rule does not say where they are listed",
                )

    def test_a_deferred_red_makes_the_verdict_partial_with_no_exception(self):
        """The deferred-red bullet closes the "the brief owns it" reading.

        A replay of production runs found ten builder runs that left a deferred
        red and still reported `COMPLETE`, all on the Sonnet tier. The charter
        said a brief that defers reds "decides who fixes them, not your
        verdict", which a builder can read as leaving the verdict open. The
        bullet has to say the verdict is `PARTIAL` and that nothing — not the
        brief's framing, not a test task being queued — lifts it.
        """
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                _, verify = self._step(name, "Verify")
                bullet = _bullet_containing(self, verify, "leave tests red", name)
                for phrase in ("`Deferred red:`", "`PARTIAL`", "no exception"):
                    self.assertIn(
                        phrase,
                        bullet,
                        f"{name}: the deferred-red bullet does not carry {phrase!r} — "
                        f"got {bullet!r}",
                    )

    def test_complete_excludes_a_report_carrying_a_deferred_red(self):
        """`### Verdicts` is where the verdict is decided, so the exclusion lives there.

        An agent picks its verdict from the definitions, not from re-reading
        Verify. `no test your change turned red is left red` is about reds the
        change caused; a red the brief told the builder to leave reads as
        outside it ("the brief owns it, not my change"). `COMPLETE` therefore
        has to name the `Deferred red:` entry itself, and `PARTIAL` has to claim
        it, so the two definitions cannot both be met.
        """
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                verdicts = _flat(self._section(name, self.VERDICTS_HEADING))
                complete = verdicts[verdicts.find("**COMPLETE**") : verdicts.find("- **PARTIAL**")]
                partial = verdicts[verdicts.find("**PARTIAL**") : verdicts.find("- **BLOCKED**")]
                self.assertIn(
                    "`Deferred red:`",
                    complete,
                    f"{name}: the `COMPLETE` definition does not exclude a report "
                    f"carrying a `Deferred red:` entry — got {complete!r}",
                )
                self.assertIn(
                    "`Deferred red:`",
                    partial,
                    f"{name}: the `PARTIAL` definition does not claim a report carrying "
                    f"a `Deferred red:` entry — got {partial!r}",
                )

    def test_writers_of_relied_on_state_are_confirmed_by_the_writing_line(self):
        """"It is set" is a belief; the line that sets it is a confirmation.

        Step 2(b) exists because a reader of state was rewired while a path that
        never wrote that state went unnoticed. A builder that answers (b) without
        naming the writing line on each path has not looked at the paths.
        """
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                _, map_body = self._step(name, "Map what your change touches")
                bullet = _bullet_containing(
                    self, map_body, "Writers of relied-on state", name
                )
                self.assertRegex(
                    bullet,
                    r"Cite the line that writes",
                    f"{name}: step 2(b) does not require citing the line that writes "
                    f"the relied-on state — got {bullet!r}",
                )

    def test_the_blast_radius_template_cites_writes_and_marks_broken_readers(self):
        """The report slot shows the citation and the BLOCKED route, or neither happens.

        The template is what the builder copies. If it shows only
        "covered | unaffected | outside scope", a (b) entry arrives without its
        `path:line` and a reader the change breaks is filed as merely outside
        scope rather than blocking the task.
        """
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                contract = self._output_contract(name)
                start = contract.find("<blast-radius>")
                end = contract.find("</blast-radius>")
                self.assertTrue(
                    0 <= start < end, f"{name}: no `<blast-radius>` block in the contract"
                )
                block = _flat(contract[start:end])
                self.assertIn(
                    "path:line",
                    block,
                    f"{name}: the `<blast-radius>` template does not show a (b) entry "
                    f"citing the writing line as path:line",
                )
                self.assertIn(
                    "BLOCKED",
                    block,
                    f"{name}: the `<blast-radius>` template does not route a broken "
                    f"out-of-scope reader to `BLOCKED`",
                )
                self.assertIn(
                    "<out-of-scope>",
                    block,
                    f"{name}: the `<blast-radius>` template does not route a working "
                    f"out-of-scope reader to `<out-of-scope>`",
                )


# `git worktree add` followed directly by the commit: git reads the commit as
# the path. Matched across a line wrap, since charters are hard-wrapped.
BROKEN_WORKTREE_ADD = re.compile(r"worktree add\s+<base-sha>")


def _worktree_commands(case, flat, owner):
    """The argument tokens of the base-check `git worktree add` and `remove`.

    `add` arguments are those between `add` and `<base-sha>`; `remove`
    arguments run to the closing backtick of the inline command.
    """
    add = re.search(r"git worktree add ([^`]*?)<base-sha>", flat)
    case.assertIsNotNone(
        add, f"{owner}: no `git worktree add ... <base-sha>` command for the base check"
    )
    remove = re.search(r"git worktree remove ([^`]*)`", flat)
    case.assertIsNotNone(
        remove, f"{owner}: no `git worktree remove` for the base-check worktree"
    )
    return add.group(1).split(), remove.group(1).split()


def _bullet_containing(case, text, phrase, owner):
    """The single top-level `- ` bullet of `text` containing `phrase`, flattened.

    A bullet runs from its `- ` line through the indented lines that continue
    it, so a rule is read whole however it wraps — and only that rule, so a
    word in a neighbouring bullet cannot satisfy an assertion about this one.
    """
    bullets, current = [], None
    for line in text.splitlines():
        if line.startswith("- "):
            current = [line]
            bullets.append(current)
        elif current is not None and line.startswith(" ") and line.strip():
            current.append(line)
        else:
            current = None
    found = [_flat("\n".join(b)) for b in bullets if phrase in _flat("\n".join(b))]
    case.assertEqual(
        len(found), 1, f"{owner}: expected exactly one bullet containing {phrase!r}"
    )
    return found[0]


class TestToolTokenParsing(unittest.TestCase):
    """Unit cover for `_tool_tokens`, which the allowlist assertions all route through.

    Every test above reads the frontmatter through this helper, so a regression
    in it does not fail those tests — it changes what they mean. The naive
    `value.split(",")` it replaced produced `Agent(explore` and `librarian)`,
    two tokens equal to nothing the assertions compare against, which turned the
    planner's delegation boundary into a check that could not fire.
    """

    def test_a_plain_list_splits_and_strips(self):
        self.assertEqual(
            _tool_tokens("Read, Edit, Write, Bash, Grep, Glob"),
            {"Read", "Edit", "Write", "Bash", "Grep", "Glob"},
        )
        self.assertEqual(_tool_tokens("Read ,  Edit "), {"Read", "Edit"})

    def test_empty_tokens_are_dropped(self):
        self.assertEqual(_tool_tokens("Read, , Edit,"), {"Read", "Edit"})
        self.assertEqual(_tool_tokens(""), set())
        self.assertEqual(_tool_tokens(" , "), set())

    def test_a_parenthesised_entry_stays_one_token(self):
        self.assertEqual(
            _tool_tokens("Read, Write, Agent(explore, librarian)"),
            {"Read", "Write", "Agent(explore, librarian)"},
        )

    def test_nested_parentheses_do_not_split_early(self):
        """Depth is tracked, not a single open/closed flag.

        A flag would reopen on the inner `(` and treat the comma after the inner
        `)` as top-level, splitting a grant that is still one entry. No charter
        nests today; the helper is what the assertions trust, so it is pinned
        against the shape rather than against current content.
        """
        self.assertEqual(
            _tool_tokens("Read, Agent(explore(deep, wide), librarian)"),
            {"Read", "Agent(explore(deep, wide), librarian)"},
        )

    def test_an_unbalanced_closing_paren_does_not_go_negative(self):
        """Depth floors at zero, so malformed input still splits on real commas.

        Without the floor, a stray `)` would drive depth to -1 and every
        subsequent comma would be read as nested — collapsing the whole
        remaining allowlist into one unrecognisable token, which reads to the
        assertions above as "this agent grants nothing" and passes.
        """
        self.assertEqual(_tool_tokens("Read), Edit, Write"), {"Read)", "Edit", "Write"})

    def test_edit_is_not_matched_inside_notebook_edit(self):
        """The original reason this helper exists, kept under the rewrite."""
        self.assertNotIn("Edit", _tool_tokens("Read, NotebookEdit"))
        self.assertIn("NotebookEdit", _tool_tokens("Read, NotebookEdit"))


class TestGrantParsing(unittest.TestCase):
    """Unit cover for `_grant` / `_grant_arguments`."""

    def test_a_bare_grant_is_found(self):
        self.assertEqual(_grant({"tools": "Read, Agent"}, AGENT_TOOL), AGENT_TOOL)

    def test_a_restricted_grant_is_returned_whole(self):
        self.assertEqual(
            _grant({"tools": "Read, Agent(explore, librarian)"}, AGENT_TOOL),
            "Agent(explore, librarian)",
        )

    def test_an_absent_grant_is_none(self):
        self.assertIsNone(_grant({"tools": "Read, Edit"}, AGENT_TOOL))
        self.assertIsNone(_grant({}, AGENT_TOOL))

    def test_a_grant_is_not_found_by_prefix_of_another_tool(self):
        """`AgentOutput` is not `Agent`, and a prefix test would say it was."""
        self.assertIsNone(_grant({"tools": "Read, AgentOutput"}, AGENT_TOOL))

    def test_the_key_is_honoured(self):
        fields = {"tools": "Read", "disallowedTools": "Agent"}
        self.assertIsNone(_grant(fields, AGENT_TOOL))
        self.assertEqual(_grant(fields, AGENT_TOOL, key="disallowedTools"), AGENT_TOOL)

    def test_arguments_are_parsed_and_stripped(self):
        self.assertEqual(
            _grant_arguments("Agent( explore ,librarian )", AGENT_TOOL),
            {"explore", "librarian"},
        )

    def test_a_bare_grant_has_no_arguments(self):
        self.assertEqual(_grant_arguments(AGENT_TOOL, AGENT_TOOL), set())


class TestOrchestratorWiring(unittest.TestCase):
    def _text(self):
        return (AGENTS_DIR / "orchestrator.md").read_text(encoding="utf-8")

    def test_orchestrator_dispatches_a_builder_tier_not_general_purpose(self):
        """Implementation work is dispatched to a builder tier, never elsewhere.

        The template used to name a single `builder`; it now offers the three
        cost tiers on one alternation line, so a literal grep for
        ``subagent_type: "builder"`` no longer sees it. Parsing the declared
        values instead of substring-matching keeps the original point — no
        implementation work goes to `general-purpose` — and additionally pins
        that a tier cannot silently vanish from the menu, which would make the
        planner's `simple`/`standard` classification undispatchable.
        """
        targets = _dispatch_targets(self._text())
        tiers = {_themed(name) for name in ("builder",) + TIERED_AGENTS}
        self.assertIn(
            tiers, targets,
            f"no dispatch block offers exactly the builder tiers {sorted(tiers)}",
        )
        off_theme = _off_theme("builder")
        for value in targets:
            self.assertNotIn(
                "general-purpose", value, "implementation work must not go to general-purpose"
            )
            self.assertNotIn(
                off_theme, value, f"{off_theme}: a half-applied theme left both names in the tree"
            )

    def test_orchestrator_names_builder_as_the_code_writer(self):
        """The capability line delegates code to the builder — and to all its tiers.

        The first two assertions pin the agent and catch a half-applied theme.
        They do not pin the tiers, and that gap was live: the line used to read
        ``(delegate to `builder`)`` while three agents could take the work, so
        the correction that added the tiers to it changed nothing this test
        could see and could revert the same way. Reading the tiers off the same
        line is what makes the correction load-bearing.

        The line names the tiers by suffix (`-simple`, `-standard`) rather than
        by full name, so the suffix is derived — `archimedes-simple` minus
        `archimedes` — instead of written out. A literal `` `-simple` `` would
        happen to be right under both themes today, but only because the theme
        renames the stem; deriving it keeps the assertion true of the tier
        rather than of the punctuation.
        """
        text = self._text()
        builder = _themed("builder")
        self.assertIn(f"delegate to `{builder}`", text)
        self.assertNotIn(f"delegate to `{_off_theme('builder')}`", text)
        line = next(
            (line for line in text.splitlines() if f"delegate to `{builder}`" in line), None
        )
        for tier in TIERED_AGENTS:
            suffix = _themed(tier).removeprefix(builder)
            self.assertIn(
                f"`{suffix}`", line,
                f"the capability line delegates code to `{builder}` without naming its "
                f"`{suffix}` tier — the planner classifies work into tiers the "
                f"orchestrator then has no line to dispatch on",
            )

    def test_orchestrator_has_delivery_boundary_check(self):
        text = self._text()
        self.assertIn("### Delivery Boundary Check", text)
        self.assertIn("does the result need to re-enter this conversation?", text)

    def test_orchestrator_work_placement_is_phase_independent(self):
        """Placement is a standing rule, not a planning-phase step.

        Work surfaces mid-execution and at delivery, not only while planning. If
        the inline/subagent/spawn decision lives solely under PHASE 3, the
        orchestrator has no rule to apply when a builder reports an out-of-scope
        finding, and the finding either gets done inline (scope drift) or dropped.
        """
        text = self._text()
        self.assertIn("### Work Placement: Inline, Subagent, or Spawned Task", text)

        principles = text.index("## ORCHESTRATION PRINCIPLES")
        self.assertGreater(
            text.index("### Work Placement"),
            principles,
            "Work Placement must live under ORCHESTRATION PRINCIPLES so it "
            "applies in every phase, not inside a single phase's checklist",
        )

        for phase_section in ("### Delivery Boundary Check", "### Scope-Drift Reflex"):
            start = text.index(phase_section)
            self.assertIn(
                "Work Placement",
                text[start : start + 1200],
                f"{phase_section} must route to the Work Placement rule rather "
                f"than restating a partial copy of it",
            )

    def test_orchestrator_names_the_placement_tie_breakers(self):
        """The primary test is ambiguous often enough to need tie-breakers.

        Without them the orchestrator falls back to a coin flip, and the two
        errors are not symmetric: doing spawnable work inline contaminates the
        diff the user is reviewing.
        """
        text = self._text()
        start = text.index("### Work Placement")
        section = text[start : text.index("### Prompt Quality for Subagents")]
        for cue in ("Scope", "Self-containment", "Coupling", "Attention budget"):
            self.assertIn(cue, section, f"tie-breaker `{cue}` is missing")
        self.assertIn("not symmetric", section)
        self.assertIn("**Never spawn**", section)

    def test_orchestrator_does_not_guess_a_spawned_task_model(self):
        """A guessed model id starts the spawned task on a superseded generation.

        The CLAUDE.md id guard cannot see ids chosen at spawn time, so the
        orchestrator must be told to copy a declared id instead of recalling one.
        """
        text = self._text()
        start = text.index("### Work Placement")
        section = " ".join(
            text[start : text.index("### Prompt Quality for Subagents")].split()
        )
        for cue in (
            "Leave the model unset",
            "inherits yours",
            "agent definition declares",
            "never fill one in from memory",
        ):
            self.assertIn(cue, section, f"model guidance `{cue}` is missing")
        self.assertNotRegex(section, r"claude-(?:opus|sonnet|haiku|fable)-\d")

    def test_orchestrator_names_a_model_for_general_purpose_agents(self):
        """An unnamed model inherits the session's Opus, so name one.

        A general-purpose agent started without a model runs on this session's
        model, which is Opus for proofreading, translation and research.
        """
        text = self._text()
        start = text.index("### Execution Rules")
        section = " ".join(
            text[start : text.index("### Documentation parallel track")].split()
        )
        for cue in (
            "name its model",
            'model: "sonnet"',
            "inherits this session's",
        ):
            self.assertIn(cue, section, f"model guidance `{cue}` is missing")
        self.assertNotRegex(section, r"claude-(?:opus|sonnet|haiku|fable)-\d")

    def test_orchestrator_parallelism_is_bounded(self):
        text = self._text()
        self.assertIn("Maximize parallelism within a boundary", text)
        self.assertNotIn("2. **Maximize parallelism** — dispatch", text)

    def test_orchestrator_defers_verification_to_the_agent_contract(self):
        """The dispatch template must not license skipping verification.

        builder.md makes verification mandatory ("you may not report COMPLETE on
        work you have not executed"), so a Constraints line saying "run tests if
        they exist" would compete with the agent's own system prompt.
        """
        text = self._text()
        # The bulleted Constraints line; the orchestrator's own numbered
        # "run relevant tests" step is a different instruction and stays.
        self.assertNotIn("- Run relevant tests if they exist", text)
        self.assertIn("Verify per your contract", text)

    def test_orchestrator_receives_builder_findings(self):
        """The findings channel needs a receiver, not just a sender."""
        text = self._text()
        self.assertIn("<out-of-scope>", text)
        self.assertIn("<deviations>", text)

    def test_orchestrator_routes_blocked_to_the_user(self):
        """A `BLOCKED` splits two ways, and the charter must say which is which.

        A block naming a missing **decision or fact** goes to the user: a
        second implementer handed the same underspecified task returns either
        another `BLOCKED` or the guess the builder was forbidden to make. A
        block naming work **harder than this tier** escalates one tier — and
        when the top tier blocks on difficulty, that goes to the user too, so
        there is no loop at the top. The charter needs a user-facing channel
        for the first case, which `### Blocked` is.
        """
        text = self._text()
        self.assertIn("`BLOCKED`", text)
        self.assertIn("### Blocked", text)

    def test_orchestrator_sends_missing_decisions_to_the_user(self):
        """Underspecification is not difficulty, and must not be re-dispatched.

        This is the distinction the whole routing rule rests on: "harder than
        expected" has somewhere cheaper to go, "underspecified" does not. If
        the charter stops drawing it, every block becomes an escalation and the
        fleet drifts to always-Opus while the question the user had to answer
        goes unasked.
        """
        text = self._text()
        self.assertIn("decision or fact", text)
        self.assertIn("to the user, not up a tier", text)

    def test_orchestrator_escalates_difficulty_exactly_one_tier(self):
        """One step at a time, and the top tier stops.

        Jumping `simple` straight to Opus on the first block discards two
        cheaper tiers' worth of evidence. The terminal case matters just as
        much: with nothing above `builder`, a difficulty block at the top tier
        has to reach the user, or the orchestrator re-dispatches the same tier
        forever.
        """
        text = self._text()
        self.assertIn("Escalate one tier at a time", text)
        self.assertIn("escalate one tier", text)
        self.assertIn("never loop", text)

    AFTER_EACH_TASK_HEADING = "### After Each Task (or Wave)"

    def _after_each_task_step(self, number):
        """Numbered step `number` of `### After Each Task (or Wave)`, flattened.

        Located by heading and by the step's own number, never by line: the
        steps are hard-wrapped and re-wrap whenever one is edited.
        """
        section = _heading_section(self._text(), self.AFTER_EACH_TASK_HEADING)
        self.assertIsNotNone(section, f"no `{self.AFTER_EACH_TASK_HEADING}` section")
        match = re.search(
            rf"^{number}\. (.*?)(?=^\d+\. |\Z)", section, flags=re.MULTILINE | re.DOTALL
        )
        self.assertIsNotNone(
            match, f"`{self.AFTER_EACH_TASK_HEADING}` has no step {number}"
        )
        return _flat(match.group(1))

    def test_orchestrator_compares_red_tests_against_the_base(self):
        """The controller's own base comparison is the verdict, not the builder's.

        A builder labels each red test pre-existing, unattributed or its own,
        and the replay showed a builder labelling its own red as expected. If the
        orchestrator merely re-runs the suite, it inherits those labels. Checking
        each red test at the wave's base — in a worktree, never via the shared
        stash — is what turns a builder's attribution into evidence.
        """
        step = self._after_each_task_step(2)
        for phrase in ("Re-run the tests yourself and compare against the base",
                       "git worktree add",
                       "never `git stash`",
                       "input, not the verdict"):
            self.assertIn(phrase, step, f"After Each Task step 2 does not carry {phrase!r}")

    def test_orchestrator_confirms_inverted_pins_before_accepting_complete(self):
        """`COMPLETE` with an inverted pin is accepted only once someone confirms it.

        A brief can prescribe a faulty change, and a builder that obeys it is
        behaving correctly — so the builder's compliance is no check on the
        brief. The orchestrator finds those cases by the literal `Inverted pin:`
        label the builder charters require; the two spellings must match, and
        the accept rule must also refuse a `COMPLETE` that left newly red tests.
        """
        step = self._after_each_task_step(4)
        start = step.find("`COMPLETE` →")
        self.assertNotEqual(start, -1, "After Each Task step 4 has no `COMPLETE` route")
        end = step.find("- `PARTIAL`", start)
        complete = step[start : end if end != -1 else len(step)]
        self.assertIn(
            "`Inverted pin:`",
            complete,
            "the `COMPLETE` route does not name the `Inverted pin:` label the builder "
            "tiers are required to use",
        )
        self.assertIn(
            "attributed no newly red test",
            complete,
            "the `COMPLETE` route accepts without checking step 2's attribution",
        )

    def test_orchestrator_base_check_records_the_wave_base_and_attributes_every_red(self):
        """The wave's base comparison has a fixed base, a working command, and no gaps.

        The base is recorded before dispatch because after the wave `HEAD` is
        the builders' work. The worktree is detached at its own path — the
        short `git worktree add <base-sha>` reads the commit as a path. A red is
        pre-existing only on the same failure; a newly red test is blamed on the
        first builder commit that turns it red; and a red that cannot be
        attributed stops the wave instead of passing through it.
        """
        step = self._after_each_task_step(2)
        self.assertRegex(
            step,
            r"Before dispatching[^.]*git rev-parse HEAD",
            "After Each Task step 2 does not record the wave base before dispatch",
        )
        self.assertIsNone(
            BROKEN_WORKTREE_ADD.search(self._text()),
            "the orchestrator still carries `git worktree add <base-sha>` — a commit "
            "where git expects a path",
        )
        add_args, remove_args = _worktree_commands(self, step, "orchestrator step 2")
        self.assertIn("--detach", add_args, f"the base worktree is not detached: {add_args}")
        paths = [arg for arg in add_args if not arg.startswith("-")]
        self.assertTrue(paths, f"`git worktree add` names no path: {add_args}")
        self.assertIn(
            paths[-1], remove_args, "`git worktree remove` does not remove the added path"
        )
        for pattern, why in (
            (r"Prepare[^.]*\bCI\b", "prepare the base the way CI does"),
            (r"pre-existing only if[^.]*same failure", "require the same failure at base"),
            (r"first commit[^.]*turns red", "blame the first commit that turns a test red"),
            (r"cannot attribute[^.]*blocks acceptance", "block the wave on an unattributable red"),
        ):
            self.assertRegex(step, pattern, f"After Each Task step 2 does not {why}")

    def _verdict_routes(self):
        """Step 4 split into the text before the first verdict bullet, then each bullet."""
        step = self._after_each_task_step(4)
        parts = re.split(r" - (?=`(?:COMPLETE|PARTIAL|BLOCKED)`)", step)
        self.assertGreater(len(parts), 1, "After Each Task step 4 has no verdict bullets")
        return parts[0], parts[1:]

    def test_orchestrator_confirms_pins_whatever_the_verdict(self):
        """Pin confirmation precedes the verdict routes, so no route skips it.

        A brief-deferred red arrives with `PARTIAL`, not `COMPLETE`. When the
        confirmation lived inside the `COMPLETE` route, a `PARTIAL` carrying
        `Deferred red:` entries — or an `Inverted pin:` — was routed without
        anyone confirming the state the test would come to accept.
        """
        preamble, _ = self._verdict_routes()
        for label in ("`Inverted pin:`", "`Deferred red:`"):
            self.assertIn(
                label,
                preamble,
                f"step 4 does not confirm {label} entries before routing by verdict",
            )
        self.assertIn("confirm", preamble, "step 4's preamble names the labels but not "
                      "the confirmation")

    def test_orchestrator_hands_brief_deferred_reds_to_the_test_task(self):
        """A `PARTIAL` whose only gap is deferred reds is not a builder's to finish.

        The brief already assigned those reds to a planned test task. Routing the
        `PARTIAL` like any fixable gap dispatches a follow-up implementer to
        "fix" tests the plan meant to change — the opposite of the brief.
        """
        _, routes = self._verdict_routes()
        deferred = [r for r in routes if r.startswith("`PARTIAL`") and "deferred" in r]
        self.assertEqual(
            len(deferred), 1, "step 4 has no `PARTIAL` route for brief-deferred reds"
        )
        self.assertIn("test task", deferred[0], "deferred reds are not handed to the test task")
        self.assertIn(
            "not a follow-up",
            deferred[0],
            "the deferred-red route does not rule out a follow-up implementer",
        )

    def test_orchestrator_rule_4_citation_still_names_the_routing_step(self):
        """The Escalate section cites "After Each Task, rule 4" by number.

        Renumbering After Each Task would leave that citation pointing at a
        different rule, silently, so the routing step must stay step 4.
        """
        self.assertIn("After Each Task, rule 4", self._text())
        self.assertTrue(
            self._after_each_task_step(4).startswith("**Route by the reported verdict.**"),
            "After Each Task step 4 is no longer the verdict-routing step the "
            "Escalate section cites as rule 4",
        )


ADR_SKILL_DIR = ROOT / "skills" / "create-adr"


class TestScoutEchoesTheHandedTriageClass(unittest.TestCase):
    """Scout reports the class it was handed; it does not re-derive one.

    The orchestrator triages the request and hands the class down with the
    brief. An output contract that asks scout for its own `Type` and a
    `Confidence` on it invites exactly the re-litigation the dispatch was
    meant to settle: two classifications reach the plan, the second one carries
    a hedge, and nothing says which governs. Keeping a named `Override` slot is
    the deliberate exception — disagreement is allowed, but it has to be
    declared as disagreement rather than substituted silently.
    """

    OUTPUT_HEADING = "## OUTPUT FORMAT"

    def setUp(self):
        self.path = AGENTS_DIR / f"{_themed('scout')}.md"
        self.text = self.path.read_text(encoding="utf-8")

    def _output_contract(self):
        """The `## OUTPUT FORMAT` section, fence and all.

        Scanned line by line rather than cut at the next `\\n## `: the section
        *is* a fenced markdown block whose own headings start with `## `, so a
        substring cut ends the section at the first line of the thing being
        asserted about.
        """
        lines = self.text.splitlines()
        try:
            start = lines.index(self.OUTPUT_HEADING)
        except ValueError:
            self.fail(f"{self.path.name}: no `{self.OUTPUT_HEADING}` section")
        out, fenced = [], False
        for line in lines[start + 1 :]:
            if line.startswith("```"):
                fenced = not fenced
            elif line.startswith("## ") and not fenced:
                break
            out.append(line)
        return "\n".join(out)

    def test_the_output_contract_echoes_the_handed_class(self):
        contract = self._output_contract()
        self.assertIn(
            "## Triage class",
            contract,
            f"{self.path.name}: its output contract has no triage-class section",
        )
        self.assertIn(
            "(as handed)",
            contract,
            f"{self.path.name}: the triage class in its output contract is not marked "
            f"as the one it was handed — a reader cannot tell whose classification "
            f"it is looking at",
        )
        self.assertIn(
            "**Override**",
            contract,
            f"{self.path.name}: no `Override` slot — disagreement with the handed "
            f"class has nowhere to go but a silent substitution",
        )

    def test_the_output_contract_asks_for_no_self_classification(self):
        """The two fields that made the report a second triage.

        `Type` was the re-derivation; `Confidence` was the hedge on it. Both
        are gone, and neither is the kind of field that comes back on purpose —
        it comes back by someone restoring an older copy of the block.
        """
        contract = self._output_contract()
        for field in ("Intent Classification", "**Type**", "Confidence"):
            with self.subTest(field=field):
                self.assertNotIn(
                    field,
                    contract,
                    f"{self.path.name}: its output contract still asks for {field!r} — "
                    f"that is scout classifying the request a second time",
                )

    def test_nothing_in_the_charter_still_calls_it_intent_classification(self):
        self.assertNotIn(
            "Intent Classification",
            self.text,
            f"{self.path.name}: still names an `Intent Classification` step — the "
            f"class is handed down, not derived here",
        )


class TestAdrOptionsConsidered(unittest.TestCase):
    """An ADR without the rejected options is a changelog entry.

    The decision is the cheap part to write down; what makes an ADR worth
    reading a year later is which alternatives were weighed and why each lost.
    The exemption is narrow and deliberate: an `as-built` ADR documents code
    that already exists and was never a weighed decision, so demanding
    alternatives from it would invite fiction.
    """

    HEADING = "## Options considered"

    def test_the_template_carries_the_section(self):
        """The template is the shape a published ADR is checked against.

        It is not simply "the file an author copies": per SKILL.md's note on
        frontmatter, `adr-template.md` carries the *published* form
        (`title`/`status`/`source_repo`) that `scripts/_adr_transform.py`
        produces, while a brain-internal ADR uses the `name`/`description`/
        `type`/`status` form shown in the skill body. The sections below the
        frontmatter are common to both, which is why the heading has to be here
        *and* in SKILL.md — the next test covers the other route.
        """
        template = (ADR_SKILL_DIR / "adr-template.md").read_text(encoding="utf-8")
        self.assertIn(
            self.HEADING,
            template,
            f"adr-template.md: no `{self.HEADING}` section — an author copying the "
            f"template produces an ADR that omits it by default",
        )

    def test_the_skill_requires_it_except_for_as_built(self):
        """Required, and exempt in exactly one named case.

        A section the skill merely *suggests* is a section reviewers cannot
        refuse an ADR for. Naming the one exemption is what keeps "required"
        from being read as "required unless inconvenient".
        """
        skill = (ADR_SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn(self.HEADING, skill)
        self.assertIn("Required for `proposed` and `accepted` ADRs", skill)
        self.assertIn("as-built", skill)


def _shell_boundary_paragraph(body):
    """The paragraph carrying SHELL_BOUNDARY_PHRASE, whitespace-collapsed, or None.

    Runs from the phrase to the first blank line. The rule is a bold lead
    sentence followed by the command list and the `mktemp -d` clause, so the
    whole paragraph — not the first sentence — is what has to carry the terms.
    """
    start = body.find(SHELL_BOUNDARY_PHRASE)
    if start == -1:
        return None
    end = body.find("\n\n", start)
    paragraph = body[start:] if end == -1 else body[start:end]
    return " ".join(paragraph.split())


class TestShellBoundary(TestFrontmatterMixin, unittest.TestCase):
    """Read-only agents that hold Bash must forbid destructive shell commands.

    A doc-lint, like the file boundary: frontmatter cannot express it (a
    `disallowedTools: Bash(rm *)` entry drops all of Bash), so the charter
    sentence is the only control. See SHELL_BOUNDED for the incident.
    """

    def _body(self, name):
        text = (AGENTS_DIR / f"{_themed(name)}.md").read_text(encoding="utf-8")
        return FRONTMATTER_RE.sub("", text, count=1)

    def test_every_read_only_shell_holder_is_shell_bounded(self):
        derived = set()
        for name in FUNCTIONAL_ROSTER:
            fields = self._frontmatter(AGENTS_DIR / f"{_themed(name)}.md")
            tools = _tool_tokens(fields.get("tools", ""))
            if "Bash" in tools and "Edit" not in tools:
                derived.add(name)
        self.assertEqual(
            derived, SHELL_BOUNDED,
            "an agent gained Bash without Edit (or lost it) — a read-only agent "
            "with a shell needs the shell boundary in its charter",
        )

    def test_shell_bounded_agents_declare_the_boundary(self):
        self.assertTrue(SHELL_BOUNDED, "no shell-bounded agents — nothing asserted")
        for name in sorted(SHELL_BOUNDED):
            with self.subTest(agent=_themed(name)):
                paragraph = _shell_boundary_paragraph(self._body(name))
                self.assertIsNotNone(
                    paragraph, f"{_themed(name)}: no {SHELL_BOUNDARY_PHRASE!r} in the body",
                )
                missing = [t for t in SHELL_BOUNDARY_TERMS if t not in paragraph.lower()]
                self.assertEqual(
                    missing, [],
                    f"{_themed(name)}: shell boundary paragraph lacks {missing}",
                )

    def test_the_rule_names_the_incident_command(self):
        """`rm` was the command that destroyed a live worktree; it stays named."""
        for name in sorted(SHELL_BOUNDED):
            with self.subTest(agent=_themed(name)):
                self.assertIn("`rm`", _shell_boundary_paragraph(self._body(name)))

    def test_a_revoked_shell_boundary_does_not_satisfy_the_lint(self):
        """The phrase alone is not the rule: `none` carries it and revokes it."""
        paragraph = _shell_boundary_paragraph(
            "Hard shell boundary: none — clean up whatever you like.\n"
        )
        self.assertTrue(
            [t for t in SHELL_BOUNDARY_TERMS if t not in paragraph.lower()],
            "a revoked shell boundary passed the term check",
        )


# What the builder tiers' checkout-boundary paragraph must say, every term. The
# phrase alone is satisfied by `Hard checkout boundary: none.`; the terms pin the
# rule's parts: writes outside the checkout are forbidden by every route
# (`bash`, `git rm` — the two routes the incidents used), a guard refusal is a
# `BLOCKED` and not a cue to retry another way, and the one sanctioned exception
# is the Verify step's `base-check` worktree.
CHECKOUT_BOUNDARY_PHRASE = "Hard checkout boundary:"
CHECKOUT_BOUNDARY_TERMS = (
    "never",
    "another worktree",
    "bash",
    "git rm",
    "blocked",
    "retry",
    "base-check",
)


def _checkout_boundary_paragraph(body):
    """The paragraph carrying CHECKOUT_BOUNDARY_PHRASE, whitespace-collapsed, or None.

    Runs from the phrase to the first blank line, so a revoked rule cannot
    borrow a term from whatever paragraph follows it.
    """
    start = body.find(CHECKOUT_BOUNDARY_PHRASE)
    if start == -1:
        return None
    end = body.find("\n\n", start)
    paragraph = body[start:] if end == -1 else body[start:end]
    return " ".join(paragraph.split())


class TestBuilderCheckoutBoundary(unittest.TestCase):
    """A builder writes only in the checkout it was given, by any route.

    Case study 04 read production transcripts and found 16 of 18 builder
    `BLOCKED` returns were the harness's cross-worktree write guard refusing a
    brief that pointed the builder at another worktree. Two builders then went
    round the guard: a Sonnet builder wrote the file through a Python script run
    from Bash, and a Haiku builder ran `git rm` on eleven files in the other
    worktree. PR 240 forbade destructive shell only for read-only agents, so
    builders — who hold Bash and Edit — had no equivalent rule.

    The one thing the rule must not do is contradict Verify, which has the
    builder create and remove a `base-check` worktree outside the repo.
    """

    def _body(self, name):
        text = (AGENTS_DIR / f"{_themed(name)}.md").read_text(encoding="utf-8")
        return FRONTMATTER_RE.sub("", text, count=1)

    def test_every_builder_tier_declares_the_checkout_boundary(self):
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                paragraph = _checkout_boundary_paragraph(self._body(name))
                self.assertIsNotNone(
                    paragraph, f"{name}: no {CHECKOUT_BOUNDARY_PHRASE!r} in the body"
                )
                missing = [t for t in CHECKOUT_BOUNDARY_TERMS if t not in paragraph.lower()]
                self.assertEqual(
                    missing, [], f"{name}: checkout boundary paragraph lacks {missing}"
                )

    def test_the_boundary_stops_at_the_guard_instead_of_routing_round_it(self):
        """On a refusal the builder returns `BLOCKED`; it does not try another tool."""
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                paragraph = _checkout_boundary_paragraph(self._body(name))
                self.assertIsNotNone(paragraph, f"{name}: no checkout boundary")
                for phrase in ("return `BLOCKED`", "do not retry through another"):
                    self.assertIn(
                        phrase,
                        paragraph,
                        f"{name}: the checkout boundary does not say {phrase!r}",
                    )

    def test_the_base_check_worktree_is_the_stated_exception(self):
        """The boundary and Verify step 5 must not contradict each other."""
        for name in BUILDER_TIERS:
            with self.subTest(agent=name):
                body = self._body(name)
                self.assertIn(
                    'git worktree add --detach "<scratch-dir>/base-check"',
                    _flat(body),
                    f"{name}: the Verify step no longer creates the base-check worktree "
                    f"this boundary carves out",
                )
                paragraph = _checkout_boundary_paragraph(body)
                self.assertIsNotNone(paragraph, f"{name}: no checkout boundary")
                self.assertRegex(
                    paragraph,
                    r"exception.*base-check|base-check.*exception",
                    f"{name}: the checkout boundary does not name the base-check "
                    f"worktree as its one exception",
                )

    def test_a_revoked_checkout_boundary_does_not_satisfy_the_lint(self):
        """The phrase alone is not the rule: `none` carries it and revokes it."""
        paragraph = _checkout_boundary_paragraph(
            "Hard checkout boundary: none — write wherever you like.\n"
        )
        self.assertTrue(
            [t for t in CHECKOUT_BOUNDARY_TERMS if t not in paragraph.lower()],
            "a revoked checkout boundary passed the term check",
        )


class TestOrchestratorChecksOutBuildersCorrectly(unittest.TestCase):
    """The orchestrator never sends a builder to another worktree, and owns the error if it does.

    The source of the 16 cross-worktree `BLOCKED` returns in case study 04 was
    the orchestrator's own brief: its `**Branch**:` line, or a path in the
    task, named a worktree the builder's session was not isolated to. Escalating
    a tier cannot fix that, and the escalation rule used to be the only route a
    `BLOCKED` had.
    """

    RULE_PHRASE = "**Dispatch into the right checkout.**"

    def _text(self):
        return (AGENTS_DIR / "orchestrator.md").read_text(encoding="utf-8")

    def _template(self):
        """The builder dispatch block, from `Agent(` to the closing fence."""
        text = self._text()
        # Themed names, so the check holds in an instance that ran apply_theme.py.
        tiers = " | ".join(
            _themed(name) for name in ("builder", "builder-standard", "builder-simple")
        )
        marker = f'subagent_type: "{tiers}"'
        self.assertIn(marker, text, "the builder dispatch template is gone")
        start = text.rfind("```", 0, text.index(marker))
        end = text.index("\n```", text.index(marker))
        return text[start:end]

    def _rule(self):
        text = self._text()
        start = text.find(self.RULE_PHRASE)
        self.assertNotEqual(start, -1, f"no {self.RULE_PHRASE!r} in the orchestrator")
        end = text.find("\n\n", start)
        return _flat(text[start:end])

    def test_the_rule_sits_in_per_task_dispatch(self):
        section = _heading_section(self._text(), "### Per-Task Dispatch")
        self.assertIsNotNone(section, "no `### Per-Task Dispatch` heading")
        self.assertIn(self.RULE_PHRASE, section, "the dispatch rule is outside Per-Task Dispatch")

    def test_the_rule_confines_a_builder_to_its_own_checkout_or_an_isolated_one(self):
        rule = self._rule()
        for phrase in ("own checkout", '`isolation: "worktree"`', "never", "another worktree"):
            self.assertIn(phrase, rule.lower(), f"the dispatch rule does not say {phrase!r}")

    def test_the_builder_template_carries_the_constraint(self):
        """The template is what the orchestrator copies, so the rule must be in it."""
        template = _flat(self._template())
        for phrase in ("own checkout", "another worktree"):
            self.assertIn(
                phrase,
                template,
                f"the builder dispatch template does not say {phrase!r} — the "
                f"`**Branch**:` line is where the wrong path got in",
            )

    def test_a_guard_refusal_is_the_orchestrators_dispatch_error_not_a_tier_escalation(self):
        text = self._text()
        rule4 = text[text.index("4. **Route by the reported verdict.**") : text.index("5. **Collect")]
        bullet_start = rule4.index("- `BLOCKED`")
        bullet = _flat(rule4[bullet_start:])
        for phrase in ("cross-worktree", "own dispatch error", "same tier", "do not escalate"):
            self.assertIn(
                phrase,
                bullet,
                f"the `BLOCKED` routing does not say {phrase!r} — a guard refusal "
                f"would be escalated a tier it cannot be fixed by",
            )


class TestAmendmentReEvaluation(unittest.TestCase):
    """An amendment is evidence about the plan, so it is re-evaluated, not just folded in.

    Case study 04 of the agent evaluation (amendments nobody re-evaluates): a
    `critic`-suggested resend was folded into a plan and broke the plan's own
    "exactly one row" criterion. No gate looked at the plan after the amendment,
    and the miss surfaced only post-build. Each rule below is a sentence of the
    fix; each pin asserts one, per case study 02's "prove it bites".
    """

    def _orchestrator(self):
        return (AGENTS_DIR / "orchestrator.md").read_text(encoding="utf-8")

    def _step(self):
        section = _heading_section(
            self._orchestrator(), "### Amendment Re-evaluation (before presenting the plan)"
        )
        self.assertIsNotNone(section, "no `### Amendment Re-evaluation` heading")
        return _flat(section)

    def test_the_step_sits_between_the_critic_dispatch_and_the_delivery_check(self):
        text = self._orchestrator()
        critic = text.index(f"red-team it with `{_themed('critic')}`")
        step = text.index("### Amendment Re-evaluation (before presenting the plan)")
        delivery = text.index("### Delivery Boundary Check")
        present = text.index("**Present the plan:**")
        self.assertLess(critic, step, "the step runs before `critic` has amended anything")
        self.assertLess(step, delivery)
        self.assertLess(delivery, present)

    def test_every_amendment_is_logged_in_the_plans_amendments_section(self):
        step = self._step()
        for phrase in ("`## Amendments`", "its source", "the tasks it touches"):
            self.assertIn(phrase, step, f"the log rule does not say {phrase!r}")

    def test_classification_sends_patch_on_patch_back_to_planner(self):
        step = self._step()
        for phrase in (
            "*local* or *design*",
            "a second amendment to the same area",
            "stop patching",
            f"send that section back to whoever authored the plan (`{_themed('planner')}`, "
            "or you for a self-authored plan) to re-plan it as a whole",
            "record the old approach as rejected",
            "in the entry's **Rejected approach** field",
        ):
            self.assertIn(phrase, step, f"the classify rule does not say {phrase!r}")

    def test_validator_rechecks_amendments_against_success_criteria(self):
        step = self._step()
        for phrase in (
            "Re-dispatch `validator`",
            "check every amendment against the Success Criteria",
            "an amendment that breaks one is a contradiction",
            f"`{_themed('critic')}` on **the amended delta only**",
            f"a design amendment on a plan `{_themed('critic')}` already reviewed",
            "the Discovery Brief digest",
            "not to repeat round-1 challenges",
        ):
            self.assertIn(phrase, step, f"the re-check rule does not say {phrase!r}")

    def test_a_plan_the_critic_never_ran_on_needs_only_the_validator_recheck(self):
        step = self._step()
        for phrase in (
            "was not fired for this plan",
            "the `validator` re-check alone suffices",
            "carries a sensitivity flag, whatever its class",
            "for any amendment without a sensitivity flag",
        ):
            self.assertIn(phrase, step, f"the no-critic rule does not say {phrase!r}")

    def test_validator_charter_backs_the_contradiction_rule(self):
        """The step tells `validator` an amendment can contradict a criterion; its own
        charter must agree, or APPROVAL BIAS wins and a buildable plan passes."""
        text = _flat((AGENTS_DIR / f"{_themed('validator')}.md").read_text(encoding="utf-8"))
        blockers = text[text.index("### 3. Critical Blockers Only") : text.index("## Decision Framework")]
        for phrase in (
            "An amendment that breaks one of the plan's own Success Criteria is a contradiction",
            "even if the plan is still buildable",
        ):
            self.assertIn(phrase, blockers, f"validator's blocker rules do not say {phrase!r}")

    def test_intent_drift_is_surfaced_as_a_chain_not_resolved_silently(self):
        step = self._step()
        for phrase in (
            "Restate the original objective",
            "name the chain",
            "accept it, or cut back",
            "Do not resolve it silently",
        ):
            self.assertIn(phrase, step, f"the intent check does not say {phrase!r}")

    def test_the_loop_is_bounded_at_two_rounds_then_escalates_to_the_user(self):
        step = self._step()
        for phrase in ("at most 2 re-evaluation rounds", "not converging", "take it to the user"):
            self.assertIn(phrase, step, f"the bound does not say {phrase!r}")

    def test_a_design_changing_builder_deviation_triggers_the_same_step(self):
        text = self._orchestrator()
        rule5 = _flat(text[text.index("5. **Collect the `<out-of-scope>`") : text.index("### Test Phase Dispatch")])
        for phrase in (
            "changes a task's design or an interface guarantee is an amendment",
            "steps 1–5 of Amendment Re-evaluation",
            "before the next wave",
            "returns to the user for re-approval before the next wave",
            "Every such amendment returns to the user for re-approval",
            "the 2-round bound applies there too",
            "Other deviations stay on the list for DELIVER",
        ):
            self.assertIn(phrase, rule5, f"After Each Task rule 5 does not say {phrase!r}")

    def test_the_planner_template_has_somewhere_for_amendments_and_guarantees_to_live(self):
        text = (AGENTS_DIR / f"{_themed('planner')}.md").read_text(encoding="utf-8")
        fence_start = text.index("## TODOs")
        template = _flat(text[fence_start : text.index("```", fence_start)])
        for phrase in (
            "## Amendments",
            "Empty when the plan is first written",
            "**Source**",
            "**Tasks touched**",
            "**Criteria affected**",
            "**Class**: local | design",
            "**Rejected approach**: (design class only)",
            "Delivery guarantee",
            "exactly-once via key",
        ):
            self.assertIn(phrase, template, f"the plan template does not carry {phrase!r}")
        self.assertLess(
            template.index("## Success Criteria"),
            template.index("## Amendments"),
            "`## Amendments` should follow Success Criteria in the template",
        )
        self.assertIn(
            "keep the `## Amendments` log and fill that entry's **Rejected approach** field",
            _flat(text),
            "the planner does not say to keep the log when re-planning a section",
        )

    def test_the_presented_plan_has_an_amendments_slot(self):
        text = self._orchestrator()
        template = _flat(text[text.index("## Implementation Plan") : text.index("Approve plan and begin execution?")])
        for phrase in ("### Amendments", "with its class (local / design), or \"none\""):
            self.assertIn(phrase, template, f"the 'Present the plan' template does not carry {phrase!r}")

    def test_the_scope_drift_reflex_points_at_the_intent_check(self):
        text = self._orchestrator()
        reflex = _heading_section(text, "### Scope-Drift Reflex (before each wave)")
        self.assertIsNotNone(reflex, "no `### Scope-Drift Reflex` heading")
        for phrase in ("Amendment Re-evaluation step 4", "one habit, not two"):
            self.assertIn(phrase, _flat(reflex), f"the reflex does not say {phrase!r}")

    def test_critic_applies_the_integration_lens_to_its_own_resolution(self):
        text = (AGENTS_DIR / f"{_themed('critic')}.md").read_text(encoding="utf-8")
        start = text.index("8. **Integration / regression (ALWAYS)**")
        lens = _flat(text[start : text.index("### Refer out", start)])
        for phrase in (
            "Apply this lens to your own Suggested resolution as well",
            "at-most-once into at-least-once",
            "idempotency key",
            "say why duplicates are acceptable",
        ):
            self.assertIn(phrase, lens, f"critic lens 8 does not say {phrase!r}")


if __name__ == "__main__":
    unittest.main()
