"""Fixture matrix for hooks/pr_qa_gate.py, part 2: PR bodies and overrides.

Rows 17-21, 26 and 32-35 of the TA3 table (plan post-build-qa.md). Shares
_pr_qa_gate_fixture.py with test_pr_qa_gate.py.
"""
import unittest

from _pr_qa_gate_fixture import OVERRIDE, GateRepoCase, git  # noqa: E402

TABLE = "| a | b |\n|---|---|\n| 1 | 2 |"


class OverrideTest(GateRepoCase):
    """Rows 17-21: a QA-Override line with a real reason allows and is logged."""

    def test_row17_inline_override_allows_and_logs_one_line(self):
        self.assert_allow(self.bash(f'gh pr create --title t --body "{OVERRIDE}"'))
        lines = self.override_lines()
        self.assertEqual(len(lines), 1)
        self.assertIn("ship it without review", lines[0]["reason"])
        self.assertEqual(lines[0]["kind"], "gh_pr_create")

    def test_row17_override_wins_over_a_fail_record(self):
        self.record(verdict="FAIL")
        self.assert_allow(self.bash(f'gh pr create --title t --body "{OVERRIDE}"'))
        self.assertEqual(len(self.override_lines()), 1)

    def test_row18_short_reason_denies_as_too_short(self):
        self.assert_deny(self.bash('gh pr create --title t --body "QA-Override: ok"'),
                         "too short")
        self.assertEqual(self.override_lines(), [])

    def test_row18_reason_of_fourteen_chars_is_too_short(self):
        reason = "x" * 14
        self.assert_deny(self.bash(f'gh pr create --body "QA-Override: {reason}"'),
                         "too short")

    def test_row18_reason_of_fifteen_chars_is_enough(self):
        reason = "y" * 15
        self.assert_allow(self.bash(f'gh pr create --body "QA-Override: {reason}"'))

    def test_placeholder_reason_counts_as_no_override(self):
        reason = self.assert_deny(
            self.bash('gh pr create --title t --body "QA-Override: <reason>"'),
            "missing verdict")
        self.assertNotIn("too short", reason)
        self.assertEqual(self.override_lines(), [])

    def test_placeholder_prefix_counts_as_no_override(self):
        # The template line `QA-Override: <reason> is how you bypass...` is not a reason.
        for text in ["<reason> is how you bypass the gate",
                     "<reason>: user said ship it without review",
                     "`<reason>` is how you bypass the gate",
                     "<the user's own words> then more text to pass length"]:
            with self.subTest(text=text):
                reason = self.assert_deny(
                    self.bash(f'gh pr create --title t --body "QA-Override: {text}"'),
                    "missing verdict")
                self.assertNotIn("too short", reason)
                self.assertEqual(self.override_lines(), [])

    def test_placeholder_prefix_in_a_body_file_counts_as_no_override(self):
        (self.repo / "body.md").write_text(
            "Summary\n\nQA-Override: <reason> is how you bypass the gate\n", encoding="utf-8")
        self.assert_deny(self.bash("gh pr create --title t --body-file body.md"),
                         "missing verdict")
        self.assertEqual(self.override_lines(), [])

    def test_angle_bracket_later_in_the_reason_is_still_an_override(self):
        self.assert_allow(self.bash(
            'gh pr create --title t --body "QA-Override: user said ship <it> without review"'))
        self.assertEqual(len(self.override_lines()), 1)

    def test_row19_body_without_override_denies(self):
        self.assert_deny(
            self.bash('gh pr create --title t --body "Just a normal PR body."'),
            "missing verdict")
        self.assertEqual(self.override_lines(), [])

    def test_row20_body_file_with_override_allows(self):
        (self.repo / "body.md").write_text(f"Summary\n\n{OVERRIDE}\n", encoding="utf-8")
        for flag in ("--body-file body.md", "-F body.md", "--body-file=body.md"):
            with self.subTest(flag=flag):
                self.assert_allow(self.bash(f"gh pr create --title t {flag}"))
        self.assertEqual(len(self.override_lines()), 3)

    def test_row20_body_file_without_override_denies(self):
        (self.repo / "body.md").write_text("Summary only\n", encoding="utf-8")
        self.assert_deny(self.bash("gh pr create --title t --body-file body.md"),
                         "missing verdict")

    def test_row20_body_file_is_read_relative_to_the_cd_target(self):
        other = self.make_repo("other")
        (other / "body.md").write_text(f"{OVERRIDE}\n", encoding="utf-8")
        cmd = f'cd "{other.as_posix()}" && gh pr create --title t -F body.md'
        self.assert_allow(self.bash(cmd))
        self.assertEqual(len(self.override_lines(other)), 1)

    def test_row21_heredoc_override_allows(self):
        cmd = ('gh pr create --title t --body "$(cat <<\'EOF\'\n'
               "## Summary\n\nShipping at the user's request.\n\n"
               f"{OVERRIDE}\nEOF\n)\"")
        self.assert_allow(self.bash(cmd))
        lines = self.override_lines()
        self.assertEqual(len(lines), 1)
        self.assertIn("ship it without review", lines[0]["reason"])


class McpTest(GateRepoCase):
    """Row 26: the GitHub MCP create_pull_request tool is gated too."""

    def _input(self, **extra) -> dict:
        return {"owner": "o", "repo": "r", "title": "t", "head": "feature",
                "base": "main", **extra}

    def test_row26_mcp_without_record_denies(self):
        self.assert_deny(self.mcp(self._input(body="plain body")), "missing verdict")

    def test_row26_mcp_with_record_for_head_allows(self):
        self.record("feature")
        self.assert_allow(self.mcp(self._input(body="plain body")))

    def test_row26_mcp_body_override_allows_and_logs(self):
        self.assert_allow(self.mcp(self._input(body=f"Summary\n\n{OVERRIDE}\n")))
        lines = self.override_lines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["kind"], "mcp")

    def test_row26_mcp_draft_without_record_denies(self):
        self.assert_deny(self.mcp(self._input(draft=True)), "missing verdict")

    def test_row26_any_server_name_is_gated(self):
        self.assert_deny(self.mcp(self._input(), tool="mcp__gh_enterprise__create_pull_request"),
                         "missing verdict")


class AwkwardBodyTest(GateRepoCase):
    """Rows 32-35: free-text bodies never break head resolution or the verdict.

    Where it matters, ``--head feat-b`` comes after the body and only feat-b has
    a record, so a body that derails the parser would lose the head and deny.
    """

    def _feat_b_recorded(self) -> None:
        self.branch("feat-b")
        self.commit(self.repo, {"src/app.py": "print('feat-b')\n"}, "feat-b work")
        self.record("feat-b")
        git(self.repo, "checkout", "-q", "feature")

    @staticmethod
    def _heredoc(body: str, tail: str = "") -> str:
        return f"gh pr create --title t --body \"$(cat <<'EOF'\n{body}\nEOF\n)\"{tail}"

    def test_row32_odd_quote_heredoc_with_record_allows(self):
        self.record()
        self.assert_allow(self.bash(self._heredoc('He said "hi')))

    def test_row32_odd_quote_heredoc_without_record_denies(self):
        self.assert_deny(self.bash(self._heredoc('He said "hi')))

    def test_row32_odd_quote_heredoc_with_override_allows(self):
        self.assert_allow(self.bash(self._heredoc(f'He said "hi\n{OVERRIDE}')))
        self.assertEqual(len(self.override_lines()), 1)

    def test_row33_markdown_table_body_keeps_the_head(self):
        self._feat_b_recorded()
        self.assert_allow(self.bash(f'gh pr create --title t --body "{TABLE}" --head feat-b'))

    def test_row33_markdown_table_heredoc_keeps_the_head(self):
        self._feat_b_recorded()
        self.assert_allow(self.bash(self._heredoc(TABLE, " --head feat-b")))

    def test_row33_markdown_table_body_with_head_record_allows(self):
        self.record()
        self.assert_allow(self.bash(f'gh pr create --title t --body "{TABLE}"'))

    def test_row34_backticks_in_body_with_record_allows(self):
        self.record()
        self.assert_allow(self.bash("gh pr create --title t --body 'Run `make test` first'"))
        self.assert_allow(self.bash(self._heredoc("Run `make test` first")))

    def test_row34_backticks_in_body_keep_the_head(self):
        self._feat_b_recorded()
        self.assert_allow(self.bash(self._heredoc("Run `make test` first", " --head feat-b")))

    def test_row35_apostrophe_in_quoted_heredoc_with_record_allows(self):
        self.record()
        self.assert_allow(self.bash(self._heredoc("We don't break the build.")))

    def test_row35_apostrophe_in_quoted_heredoc_keeps_the_head(self):
        self._feat_b_recorded()
        self.assert_allow(self.bash(self._heredoc("We don't break the build.", " --head feat-b")))

    def test_awkward_bodies_without_any_record_still_deny(self):
        for body in ('He said "hi', TABLE, "Run `make test` first", "We don't."):
            with self.subTest(body=body):
                self.assert_deny(self.bash(self._heredoc(body)))


if __name__ == "__main__":
    unittest.main()
