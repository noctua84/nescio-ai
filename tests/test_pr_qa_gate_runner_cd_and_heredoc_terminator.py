"""End-to-end coverage for Minor 1 and Minor 2 of the third QA gate re-review
(docs/reports/2026-12-25-1236-post-build-qa-gate-rereview-3.md).

Minor 1, runner ``cd`` from a recorded repo: a ``cd`` inside a runner string
(``bash -c`` / ``sh -c`` / ``eval`` / ``xargs sh -c`` / ``pwsh -c`` / ``cmd /c``),
or anywhere in a command the parser cannot read, means the PR may open somewhere
other than the session cwd. The session cwd's PASS verdict must not be borrowed:
the gate denies with the unknown-cwd reason. A valid PR-fed ``QA-Override:`` still
allows (unlogged, as for every unknown cwd) when it comes from a heredoc on the
runner segment; a ``--body-file`` inside the runner string is not read. A runner with no ``cd`` keeps being
evaluated against the session repo.

Minor 2, heredoc terminator sharing a line with ``)"``: ``--body "$(cat <<'EOF'
... EOF)"`` is accepted by bash 5.2. Its override must count exactly as the
canonical form with ``)"`` on its own line does, and the logged reason must be
only the reason text.

Layout (as in test_pr_qa_gate_cwd_allowlist_and_override_source.py): ``<tmp>/e2e``
is not a repository (``GIT_CEILING_DIRECTORIES`` stops git at ``<tmp>``).
``e2e/recorded`` (repo A, the session cwd for Minor 1) has a PASS verdict for
HEAD; ``e2e/repo`` (repo B, its sibling) has none. Every case goes through
``gate.evaluate`` (or the hook script on stdin) and asserts the decision plus a
stable reason substring.
"""
import json
import os
import subprocess
import sys

from _pr_qa_gate_fixture import SCRIPT, GateRepoCase, gate  # noqa: E402

GOOD = "long enough reason here please"  # 30 chars: a valid reason
UNKNOWN = "which repo"  # the unknown-cwd deny ("cannot tell which repo ...")
MISSING = "missing verdict"
SHORT = "too short"
NOT_GATING = "not in a git repo"


class _E2eCase(GateRepoCase):
    def setUp(self):
        super().setUp()
        os.environ["GIT_CEILING_DIRECTORIES"] = self.tmp.as_posix()
        self.parent = self.tmp / "e2e"
        self.repo = self.make_repo("e2e/repo")          # B: no verdict
        self.recorded = self.make_repo("e2e/recorded")  # A: PASS for HEAD
        self.record(repo=self.recorded)
        self.assertEqual(gate.locate_store(self.parent), (None, None),
                         "fixture parent dir must not be inside a git repo")

    def assert_unknown_deny(self, event: dict) -> str:
        result, err = self.run_gate(event)
        self.assertIsInstance(result, str, f"expected deny, got allow; stderr: {err!r}")
        self.assertIn(UNKNOWN, result.lower())
        self.assertNotIn(NOT_GATING, err)
        return result

    def assert_nothing_logged(self) -> None:
        for repo in (self.repo, self.recorded):
            self.assertEqual(self.override_lines(repo), [], f"override logged in {repo}")

    def hook(self, event: dict) -> dict | None:
        """Run the real hook process; return hookSpecificOutput or None on allow."""
        proc = subprocess.run([sys.executable, str(SCRIPT)],
                              input=json.dumps(event).encode("utf-8"),
                              capture_output=True, timeout=60, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        if not proc.stdout.strip():
            return None
        return json.loads(proc.stdout.decode("utf-8"))["hookSpecificOutput"]


# --- Minor 1: a cd the gate cannot follow, from a recorded repo -------------------
class RunnerCdFromRecordedRepoTest(_E2eCase):

    def test_bash_and_sh_c_with_a_cd_deny(self):
        for cmd in ("bash -c 'cd ../repo && gh pr create --fill'",
                    "sh -c 'cd ../repo && gh pr create --fill'",
                    'bash -c "cd ../repo && gh pr create --fill"'):
            with self.subTest(cmd=cmd):
                self.assert_unknown_deny(self.bash(cmd, cwd=self.recorded))

    def test_eval_with_a_cd_denies(self):
        self.assert_unknown_deny(self.bash('eval "cd ../repo && gh pr create --fill"',
                                           cwd=self.recorded))

    def test_xargs_sh_c_with_a_cd_denies(self):
        for cmd in ("echo x | xargs sh -c 'cd ../repo && gh pr create --fill'",
                    "xargs -0 sh -c 'cd ../repo && gh pr create --fill' < /dev/null"):
            with self.subTest(cmd=cmd):
                self.assert_unknown_deny(self.bash(cmd, cwd=self.recorded))

    def test_pwsh_c_with_a_cd_denies(self):
        cmd = 'pwsh -c "cd ../repo; gh pr create --fill"'
        for tool in ("Bash", "PowerShell"):
            with self.subTest(tool=tool):
                self.assert_unknown_deny(self.bash(cmd, cwd=self.recorded, tool=tool))

    def test_cmd_c_with_a_cd_denies(self):
        self.assert_unknown_deny(self.bash('cmd /c "cd ../repo && gh pr create --fill"',
                                           cwd=self.recorded))

    def test_runner_cd_into_the_recorded_repo_itself_still_denies(self):
        # The gate does not read the runner string, so it cannot know the target is A.
        self.assert_unknown_deny(self.bash("bash -c 'cd ../recorded && gh pr create --fill'",
                                           cwd=self.recorded))

    def test_hook_script_denies_bash_c_cd(self):
        out = self.hook(self.bash("bash -c 'cd ../repo && gh pr create --fill'",
                                  cwd=self.recorded))
        self.assertIsNotNone(out, "expected deny JSON from the hook, got allow")
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn(UNKNOWN, out["permissionDecisionReason"].lower())


class UnparseableCdFromRecordedRepoTest(_E2eCase):

    def test_unbalanced_quote_after_a_cd_denies(self):
        self.assert_unknown_deny(self.bash('cd ../repo && gh pr create --title "x',
                                           cwd=self.recorded))

    def test_hook_script_denies_an_unbalanced_quote_after_a_cd(self):
        out = self.hook(self.bash('cd ../repo && gh pr create --title "x', cwd=self.recorded))
        self.assertIsNotNone(out, "expected deny JSON from the hook, got allow")
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn(UNKNOWN, out["permissionDecisionReason"].lower())


class RunnerCdWithOverrideTest(_E2eCase):

    def test_heredoc_on_the_runner_segment_allows_unlogged(self):
        for runner in ("bash", "sh"):
            cmd = (f"{runner} -c 'cd ../repo && gh pr create --title t --body-file -' "
                   f"<<'EOF'\nSummary\n\nQA-Override: {GOOD}\nEOF")
            with self.subTest(runner=runner):
                self.assert_allow(self.bash(cmd, cwd=self.recorded))
        self.assert_nothing_logged()

    def test_absolute_body_file_inside_the_runner_is_not_read(self):
        # The gate does not read inside runner strings, so a --body-file named there
        # is not a PR-fed override (as an inline --body there is not).
        body = self.repo / "b.md"
        body.write_text(f"Summary\n\nQA-Override: {GOOD}\n", encoding="utf-8", newline="\n")
        cmd = (f"bash -c 'cd ../repo && gh pr create --title t "
               f"--body-file \"{body.as_posix()}\"'")
        self.assert_unknown_deny(self.bash(cmd, cwd=self.recorded))
        self.assert_nothing_logged()

    def test_heredoc_with_a_short_reason_on_the_runner_segment_denies(self):
        cmd = ("bash -c 'cd ../repo && gh pr create --title t --body-file -' "
               "<<'EOF'\nQA-Override: ok\nEOF")
        self.assert_deny(self.bash(cmd, cwd=self.recorded), SHORT)
        self.assert_nothing_logged()


class RecordedRepoControlTest(_E2eCase):

    def test_plain_pr_create_in_the_recorded_repo_allows(self):
        err = self.assert_allow(self.bash("gh pr create --fill", cwd=self.recorded))
        self.assertNotIn(NOT_GATING, err)

    def test_runner_without_a_cd_in_the_recorded_repo_allows(self):
        for cmd in ("bash -c 'gh pr create --fill'", "sh -c 'gh pr create --fill'"):
            with self.subTest(cmd=cmd):
                err = self.assert_allow(self.bash(cmd, cwd=self.recorded))
                self.assertNotIn(NOT_GATING, err)

    def test_runner_without_a_cd_in_the_unrecorded_repo_denies_for_missing_verdict(self):
        # Without a cd the session cwd is still the right repo: no unknown-cwd deny.
        reason = self.assert_deny(self.bash("bash -c 'gh pr create --fill'", cwd=self.repo),
                                  MISSING)
        self.assertNotIn(UNKNOWN, reason.lower())

    def test_followed_cd_into_the_unrecorded_sibling_denies_for_missing_verdict(self):
        # A top-level cd is tracked, so the gate knows the PR opens in B.
        reason = self.assert_deny(self.bash("cd ../repo && gh pr create --fill",
                                            cwd=self.recorded), MISSING)
        self.assertNotIn(UNKNOWN, reason.lower())


# --- Minor 2: heredoc terminator on the same line as `)"` -------------------------
class HeredocTerminatorSharesLineTest(_E2eCase):

    @staticmethod
    def body_cmd(reason: str, closer: str, tail: str = "") -> str:
        return ("gh pr create --title t --body \"$(cat <<'EOF'\n"
                f"Summary\n\nQA-Override: {reason}\n{closer}\"{tail}")

    def test_terminator_and_close_on_one_line_allows_and_logs_the_reason(self):
        self.assert_allow(self.bash(self.body_cmd(GOOD, "EOF)")))
        self.assertEqual([ln["reason"] for ln in self.override_lines()], [GOOD])

    def test_terminator_and_close_on_one_line_with_flags_after_logs_only_the_reason(self):
        self.assert_allow(self.bash(self.body_cmd(GOOD, "EOF)", " --base main")))
        self.assertEqual([ln["reason"] for ln in self.override_lines()], [GOOD])

    def test_close_on_its_own_line_allows(self):
        # Control: the canonical form.
        self.assert_allow(self.bash(self.body_cmd(GOOD, "EOF\n)")))
        self.assertEqual([ln["reason"] for ln in self.override_lines()], [GOOD])

    def test_short_reason_with_terminator_and_close_on_one_line_denies(self):
        self.assert_deny(self.bash(self.body_cmd("ok", "EOF)")), SHORT)
        self.assert_nothing_logged()

    def test_no_override_with_terminator_and_close_on_one_line_denies_for_missing_verdict(self):
        cmd = ("gh pr create --title t --body \"$(cat <<'EOF'\n"
               "Summary\n\nNo override here.\nEOF)\"")
        self.assert_deny(self.bash(cmd), MISSING)
        self.assert_nothing_logged()

    def test_hook_script_allows_terminator_and_close_on_one_line(self):
        out = self.hook(self.bash(self.body_cmd(GOOD, "EOF)")))
        self.assertIsNone(out, f"expected allow from the hook, got {out}")
        self.assertEqual([ln["reason"] for ln in self.override_lines()], [GOOD])


# --- Fourth re-review, first Minor: a heredoc ends only where bash ends it --------
# (docs/reports/2026-12-25-1321-post-build-qa-gate-rereview-4.md). Bash ends a heredoc
# at a line that is the delimiter word, then only blanks and `)` or the end of the
# line; `<<-` also strips leading tabs. A line that merely starts with the word does
# not end it, so a body line such as `EOF; <<X` or `PR A adds the gate` stays body.
# Inline `--body` text stays visible to the gate after an early cut, so the cases
# below also use `--body-file -`, where the heredoc is the only place the override is.
class HeredocTerminatorMatchesBashTest(_E2eCase):

    def test_body_line_starting_with_the_terminator_is_not_one(self):
        # `EOF; <<X` is body text: the heredoc really ends at the second `EOF`, so the
        # `gh pr create` after it is a command and the unrecorded repo denies.
        cmd = "cat <<'EOF'\nEOF; <<X\nEOF\ngh pr create --fill\nX"
        self.assert_deny(self.bash(cmd), MISSING)
        self.assert_nothing_logged()

    def test_pr_delimiter_with_a_body_line_starting_pr_allows(self):
        body = f"PR A adds the gate\n\nQA-Override: {GOOD}\nPR"
        for cmd in (f"gh pr create --title t --body \"$(cat <<'PR'\n{body}\n)\"",
                    f"gh pr create --title t --body-file - <<'PR'\n{body}"):
            with self.subTest(cmd=cmd):
                self.assert_allow(self.bash(cmd))
        self.assertEqual({ln["reason"] for ln in self.override_lines()}, {GOOD})

    def test_eof_foo_body_line_before_the_override_allows(self):
        body = f"EOF foo\nQA-Override: {GOOD}\nEOF"
        for cmd in (f"gh pr create --title t --body \"$(cat <<'EOF'\n{body}\n)\"",
                    f"gh pr create --title t --body-file - <<'EOF'\n{body}"):
            with self.subTest(cmd=cmd):
                self.assert_allow(self.bash(cmd))
        self.assertEqual({ln["reason"] for ln in self.override_lines()}, {GOOD})

    def test_space_indented_terminator_does_not_end_either_operator(self):
        # Bash strips tabs for `<<-`, never spaces: `  EOF` is body text for both.
        for op in ("<<", "<<-"):
            cmd = (f"gh pr create --title t --body-file - {op}'EOF'\n"
                   f"Summary\n  EOF\nQA-Override: {GOOD}\nEOF")
            with self.subTest(op=op):
                self.assert_allow(self.bash(cmd))

    def test_tab_indented_terminator_ends_only_a_dash_heredoc(self):
        dash = (f"gh pr create --title t --body-file - <<-'EOF'\n"
                f"Summary\n\nQA-Override: {GOOD}\n\tEOF")
        self.assert_allow(self.bash(dash))
        plain = (f"gh pr create --title t --body-file - <<'EOF'\n"
                 f"Summary\n\tEOF\nQA-Override: {GOOD}\nEOF")
        self.assert_allow(self.bash(plain))

    def test_crlf_terminator_still_ends_the_heredoc(self):
        # Commands can carry CRLF (see CONTINUATION): `EOF\r` is still the terminator.
        cmd = ("gh pr create --title t --body \"$(cat <<'EOF'\r\n"
               f"Summary\r\n\r\nQA-Override: {GOOD}\r\nEOF\r\n)\"")
        self.assert_allow(self.bash(cmd))


# --- A here-string `<<<` is not a heredoc -----------------------------------------
# `<<<` takes one word and has no body. Read as a heredoc, its word ends the body at a
# later line, so a `gh pr create` after the here-string is hidden inside that body and
# the gate allows a PR with no verdict. Only a heredoc's body is PR-fed text, so a
# here-string carrying `QA-Override:` is not an override source.
class HereStringIsNotAHeredocTest(_E2eCase):

    def test_here_string_does_not_hide_the_pr_create_after_it(self):
        for cmd in ('cat <<< "EOF" > out\ngh pr create --fill\nEOF',
                    'cat <<<EOF > out\ngh pr create --fill\nEOF'):
            with self.subTest(cmd=cmd):
                self.assert_deny(self.bash(cmd), MISSING)
        self.assert_nothing_logged()

    def test_here_string_with_an_override_is_not_a_pr_fed_source(self):
        cmd = f'gh pr create --title t --body-file - <<< "QA-Override: {GOOD}"'
        self.assert_deny(self.bash(cmd), MISSING)
        self.assert_nothing_logged()

    def test_ordinary_heredoc_override_still_allows(self):
        cmd = (f"gh pr create --title t --body-file - <<'EOF'\n"
               f"Summary\n\nQA-Override: {GOOD}\nEOF")
        self.assert_allow(self.bash(cmd))
        self.assertEqual([ln["reason"] for ln in self.override_lines()], [GOOD])

    def test_here_string_before_a_heredoc_on_the_same_line_does_not_stop_it(self):
        cmd = (f"cat <<< x && gh pr create --title t --body-file - <<'EOF'\n"
               f"Summary\n\nQA-Override: {GOOD}\nEOF")
        self.assert_allow(self.bash(cmd))
        self.assertEqual([ln["reason"] for ln in self.override_lines()], [GOOD])


class DocumentedHeredocGapsTest(GateRepoCase):
    """Pins what ``gate.evaluate`` returns today for the heredoc gaps listed under
    "Known gaps in the command parser" in docs_site/docs/hooks.md. The assertions pin
    the gate's current answer, which differs from bash in each case; they should flip
    once the quote-aware heredoc scanner lands.
    """

    def test_trailing_blank_delimiter_hides_a_valid_override(self):
        """Pins a known gap listed in docs_site/docs/hooks.md: ``EOF  `` (trailing
        blanks) ends the body early in the gate, so the override that bash feeds is
        not seen and the gate denies. Should flip once the quote-aware scanner lands."""
        cmd = (f"gh pr create --title t --body-file - <<'EOF'\nSummary\nEOF  \n"
               f"QA-Override: {GOOD}\nEOF")
        self.assert_deny(self.bash(cmd), MISSING)

    def test_bare_eof_paren_hides_a_valid_override(self):
        """Pins a known gap listed in docs_site/docs/hooks.md: a bare ``EOF)`` outside
        any ``$(...)`` ends the body early in the gate, so the override that bash feeds
        is not seen and the gate denies. Should flip once the quote-aware scanner lands."""
        cmd = (f"gh pr create --title t --body-file - <<'EOF'\nSummary\nEOF)\n"
               f"QA-Override: {GOOD}\nEOF")
        self.assert_deny(self.bash(cmd), MISSING)

    def test_arithmetic_shift_is_taken_as_a_heredoc_and_hides_a_following_pr(self):
        """Pins a known gap listed in docs_site/docs/hooks.md: ``<<`` inside arithmetic,
        quotes or a comment is taken as a heredoc, which swallows the ``gh pr create``
        that follows, so the gate allows it. The control without the shift denies.
        Should flip once the quote-aware scanner lands."""
        self.assert_deny(self.bash("echo ok\ngh pr create --fill\nX"), MISSING)
        for prefix in ("echo $((1<<X))", 'echo "<<X"', "echo ok # <<X"):
            with self.subTest(prefix=prefix):
                self.assert_allow(self.bash(f"{prefix}\ngh pr create --fill\nX"))

    def test_stacked_heredoc_hides_a_valid_override_in_the_second_body(self):
        """Pins a known gap listed in docs_site/docs/hooks.md: a second heredoc on the
        same line (``<<'A' <<'B'``) is not tracked, so the override in its body, which
        bash feeds to the command, is not seen and the gate denies. Should flip once the
        quote-aware scanner lands."""
        cmd = (f"gh pr create --title t --body-file - <<'A' <<'B'\nsummary\nA\n"
               f"QA-Override: {GOOD}\nB")
        self.assert_deny(self.bash(cmd), MISSING)
