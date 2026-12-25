"""End-to-end coverage for two pre-PR QA gate fixes: the PR prefilter and parser errors.

Bug 1, the prefilter: ``is_candidate`` counts ``gh`` as the start of a PR command
whenever no word character, ``-`` or ``.`` precedes it. Bash runs ``gh`` straight
after a case-arm ``)`` or a ``$(...)`` with no blank between them, so those forms are
gated: they deny where no verdict is recorded and allow where a PASS is. ``ghost``,
``my-gh`` and ``a.gh`` name other programs and are not candidates. (The brace form
``{ x; }gh`` was dropped: bash 5.2 rejects it as a syntax error.)

Bug 2, parser errors fail closed: once a command passes the prefilter, any exception
from ``parse`` is handled the way a ``ParseError`` is. The command becomes an
``unparsed`` request at the session cwd, so it denies for a missing verdict, denies
with the unknown-cwd reason if it changes directory, and allows on a recorded PASS
exactly as a ``ParseError`` does. A command that is not a candidate never reaches
``parse``, so the gate stays silent.

Layout (as in test_pr_qa_gate_runner_cd_and_heredoc_terminator.py): ``<tmp>/e2e`` is
not a repository (``GIT_CEILING_DIRECTORIES`` stops git at ``<tmp>``).
``e2e/recorded`` has a PASS verdict for HEAD; ``e2e/repo`` has none. Every case goes
through ``gate.evaluate`` and asserts the decision plus a stable reason substring.
"""
import os
from unittest import mock

from _pr_qa_gate_fixture import GateRepoCase, gate  # noqa: E402

import pr_command_parse as pcp  # noqa: E402

UNKNOWN = "which repo"  # the unknown-cwd deny ("cannot tell which repo ...")
MISSING = "missing verdict"
NOT_GATING = "not gating"  # the old fail-open note for a non-ParseError exception

# Shell forms where `gh` follows a character other than a word character, `-` or `.`.
# Bash 5.2 runs `gh pr create` in each one (checked with `bash -n` and a stub `gh`).
CASE_ARM = 'case "$1" in deploy)gh pr create --fill;;esac'
SUBST = "$(true)gh pr create --fill"
REDIRECT_THEN_SEMI = "true>/dev/null;gh pr create --fill"


class _E2eCase(GateRepoCase):
    def setUp(self):
        super().setUp()
        os.environ["GIT_CEILING_DIRECTORIES"] = self.tmp.as_posix()
        self.parent = self.tmp / "e2e"
        self.repo = self.make_repo("e2e/repo")          # no verdict
        self.recorded = self.make_repo("e2e/recorded")  # PASS for HEAD
        self.record(repo=self.recorded)
        self.assertEqual(gate.locate_store(self.parent), (None, None),
                         "fixture parent dir must not be inside a git repo")


# --- Bug 1: the prefilter ---------------------------------------------------------
class PrefilterCandidateFormsTest(_E2eCase):

    def test_gh_after_a_non_word_character_denies_in_the_unrecorded_repo(self):
        for cmd in (CASE_ARM, SUBST, REDIRECT_THEN_SEMI):
            with self.subTest(cmd=cmd):
                self.assertTrue(pcp.is_candidate(self.bash(cmd)),
                                f"prefilter skipped {cmd!r}")
                self.assert_deny(self.bash(cmd), MISSING)

    def test_case_arm_and_substitution_forms_allow_in_the_recorded_repo(self):
        for cmd in (CASE_ARM, SUBST):
            with self.subTest(cmd=cmd):
                self.assert_allow(self.bash(cmd, cwd=self.recorded))

    def test_brace_close_before_gh_is_a_candidate(self):
        # `${x}gh` runs `gh` when x is empty; the prefilter must at least pass it on.
        for cmd in ("${x}gh pr create --fill", "x}gh pr create --fill"):
            with self.subTest(cmd=cmd):
                self.assertTrue(pcp.is_candidate(self.bash(cmd)))

    def test_other_programs_and_plain_commands_are_not_candidates(self):
        for cmd in ("ghost pr create", "my-gh pr create", "a.gh pr create", "echo hi"):
            with self.subTest(cmd=cmd):
                self.assertFalse(pcp.is_candidate(self.bash(cmd)),
                                 f"prefilter matched {cmd!r}")

    def test_non_candidates_stay_silent_in_the_unrecorded_repo(self):
        for cmd in ("ghost pr create", "my-gh pr create", "a.gh pr create", "echo hi"):
            with self.subTest(cmd=cmd):
                self.assert_allow(self.bash(cmd))


# --- Bug 2: a parser exception on a candidate fails closed --------------------------
class ParserErrorFailsClosedTest(_E2eCase):

    def run_with_parse_raising(self, exc: BaseException, event: dict):
        with mock.patch.object(gate, "parse", side_effect=exc) as patched:
            result, err = self.run_gate(event)
        return result, err, patched

    def test_runtime_error_on_a_candidate_denies_in_the_unrecorded_repo(self):
        result, err, patched = self.run_with_parse_raising(
            RuntimeError("boom"), self.bash("gh pr create --fill"))
        self.assertTrue(patched.called, "the patched parse was never reached")
        self.assertIsInstance(result, str, f"expected deny, got allow; stderr: {err!r}")
        self.assertIn(MISSING, result.lower())
        self.assertNotIn(NOT_GATING, err)

    def test_runtime_error_is_handled_exactly_as_a_parse_error(self):
        # The contract is parity with ParseError, in every repo and for a cd form.
        cases = (("unrecorded", "gh pr create --fill", self.repo),
                 ("recorded", "gh pr create --fill", self.recorded),
                 ("recorded, cd", "cd ../repo && gh pr create --fill", self.recorded))
        for label, cmd, cwd in cases:
            with self.subTest(case=label):
                event = self.bash(cmd, cwd=cwd)
                want, _, _ = self.run_with_parse_raising(pcp.ParseError("x"), event)
                got, err, _ = self.run_with_parse_raising(RuntimeError("boom"), event)
                self.assertEqual(got is None, want is None,
                                 f"RuntimeError gave {got!r}, ParseError gave {want!r}; "
                                 f"stderr: {err!r}")
                if want is not None:
                    self.assertEqual(got, want)

    def test_runtime_error_with_a_recorded_pass_mirrors_a_parse_error_and_allows(self):
        # An unparsed request is checked at the session cwd: a PASS for HEAD there
        # allows it, for a ParseError and therefore for any other parser exception.
        event = self.bash("gh pr create --fill", cwd=self.recorded)
        want, _, _ = self.run_with_parse_raising(pcp.ParseError("x"), event)
        self.assertIsNone(want, "a ParseError with a recorded PASS no longer allows")
        got, err, _ = self.run_with_parse_raising(RuntimeError("boom"), event)
        self.assertIsNone(got, f"expected allow, got deny: {got}")
        self.assertNotIn(NOT_GATING, err)

    def test_runtime_error_after_a_cd_denies_with_the_unknown_cwd_reason(self):
        result, err, _ = self.run_with_parse_raising(
            RuntimeError("boom"), self.bash("cd ../repo && gh pr create --fill",
                                            cwd=self.recorded))
        self.assertIsInstance(result, str, f"expected deny, got allow; stderr: {err!r}")
        self.assertIn(UNKNOWN, result.lower())

    def test_other_exception_types_also_fail_closed(self):
        for exc in (ValueError("v"), KeyError("k"), IndexError("i"), TypeError("t")):
            with self.subTest(exc=type(exc).__name__):
                result, err, _ = self.run_with_parse_raising(
                    exc, self.bash("gh pr create --fill"))
                self.assertIsInstance(result, str, f"expected deny; stderr: {err!r}")
                self.assertIn(MISSING, result.lower())

    def test_non_candidate_with_a_raising_parser_stays_silent(self):
        result, err, patched = self.run_with_parse_raising(
            RuntimeError("boom"), self.bash("echo hi"))
        self.assertIsNone(result, f"expected silence, got deny: {result}")
        self.assertFalse(patched.called, "parse ran for a non-candidate command")
        self.assertEqual(err, "")


# --- An expansion in the command word: bash runs `gh` when the expansion is empty ----
EXPANDED_GH = (
    "${x}gh pr create --fill",
    '"$x"gh pr create --fill',
    "$(printf '')gh pr create --fill",
    "`true`gh pr create --fill",
)


class ExpansionInCommandWordTest(_E2eCase):

    def test_expanded_gh_denies_in_the_unrecorded_repo(self):
        for cmd in EXPANDED_GH:
            with self.subTest(cmd=cmd):
                self.assertTrue(pcp.is_candidate(self.bash(cmd)))
                self.assert_deny(self.bash(cmd), MISSING)

    def test_expanded_gh_parses_to_an_unparsed_request(self):
        for cmd in ("${x}gh pr create --fill", '"$x"gh pr create --fill',
                    "FOO=1 ${x}gh pr new", "gh$x pr create"):
            with self.subTest(cmd=cmd):
                got = pcp.parse(self.bash(cmd))
                self.assertEqual([r.kind for r in got], [pcp.KIND_UNPARSED])

    def test_expanded_gh_allows_in_the_recorded_repo(self):
        # Checked against the session cwd's HEAD verdict, exactly like any unparsed request.
        self.assert_allow(self.bash("${x}gh pr create --fill", cwd=self.recorded))

    def test_expanded_gh_after_a_cd_denies_with_the_unknown_cwd_reason(self):
        self.assert_deny(self.bash('cd ../repo && "$x"gh pr create --fill',
                                   cwd=self.recorded), UNKNOWN)

    def test_expansion_followed_by_other_words_stays_silent(self):
        for cmd in ("echo ${x}ghost", "${x}ghost pr create", "${x}gh pr list",
                    "${x}gh pr create --help"):
            with self.subTest(cmd=cmd):
                self.assertEqual(pcp.parse(self.bash(cmd)), [])
        self.assert_allow(self.bash("echo ${x}ghost"))
