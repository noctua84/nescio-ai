# tests/test_ci_main_health_protocol.py — all of scripts/ci_main_health_protocol.py.
"""Tests for the main-health issue protocol: what counts as failing, the decision
table, the marker, the assignee rules, the stale-run check, and the rendered text.

**Pure by construction.** The module under test does no I/O — no subprocess, no
`gh`, no environment — so every test here calls a function with literals and
checks the value it returns or the `InputError` it raises.

**Contract, not formatting.** Assertions are about the facts and the marker a
later run will read back. Wording is not pinned.
"""

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ci_main_health_protocol as cmh  # noqa: E402

RUN_URL = "https://github.com/owner/repo/actions/runs/123456"
SHA = "0123456789abcdef0123456789abcdef01234567"
MIRROR_PR_URL = "https://github.com/owner/repo/pull/91"
BOT = "github-actions[bot]"

# A bare issue reference: `#` and digits, not part of a word or a URL path.
_BARE_REF = re.compile(r"(?<![\w/])#\d+")


# ── helpers ────────────────────────────────────────────────────────────────


def _needs(**results: str) -> str:
    """`toJSON(needs)` for `job=result` pairs."""
    return json.dumps({name: {"result": r, "outputs": {}} for name, r in results.items()})


# ── parse_needs ────────────────────────────────────────────────────────────


class ParseNeedsTests(unittest.TestCase):
    def test_only_failure_is_failing(self):
        failing, cancelled = cmh.parse_needs(_needs(
            tests="success", lint="failure", roadmap="skipped",
            docs_tests="cancelled", codex_mirror="failure",
        ))
        self.assertEqual(failing, ["codex_mirror", "lint"])
        self.assertEqual(cancelled, ["docs_tests"])

    def test_all_green_is_empty(self):
        self.assertEqual(cmh.parse_needs(_needs(tests="success", lint="skipped")), ([], []))

    def test_malformed_json_is_input_error(self):
        with self.assertRaises(cmh.InputError):
            cmh.parse_needs("{not json")

    def test_non_object_is_input_error(self):
        with self.assertRaises(cmh.InputError):
            cmh.parse_needs(json.dumps([{"result": "failure"}]))

    def test_entry_without_result_is_input_error(self):
        with self.assertRaises(cmh.InputError):
            cmh.parse_needs(json.dumps({"tests": {"outputs": {}}}))

    def test_hostile_job_id_is_rejected(self):
        """A job id is the only needs-derived text that reaches a body."""
        with self.assertRaises(cmh.InputError):
            cmh.parse_needs(json.dumps({"x #12": {"result": "failure"}}))


# ── carry_cancelled ────────────────────────────────────────────────────────


class CarryCancelledTests(unittest.TestCase):
    def test_cancelled_job_last_reported_failing_stays_failing(self):
        carried = cmh.carry_cancelled(
            ["docs-tests"], ["codex-mirror"], frozenset({"docs-tests", "codex-mirror"})
        )
        self.assertEqual(carried, ["codex-mirror", "docs-tests"])

    def test_cancelled_job_not_previously_reported_is_not_added(self):
        carried = cmh.carry_cancelled(["docs-tests"], ["codex-mirror"], frozenset({"docs-tests"}))
        self.assertEqual(carried, ["docs-tests"])

    def test_previous_failure_that_is_not_cancelled_is_not_carried(self):
        """A job that ran and passed is green now; only cancelled ones carry."""
        carried = cmh.carry_cancelled(["lint"], ["tests"], frozenset({"lint", "roadmap"}))
        self.assertEqual(carried, ["lint"])

    def test_no_previous_set_returns_failing_unchanged(self):
        self.assertEqual(cmh.carry_cancelled(["lint"], ["tests"], None), ["lint"])

    def test_empty_previous_set_carries_nothing(self):
        self.assertEqual(cmh.carry_cancelled(["lint"], ["tests"], frozenset()), ["lint"])

    def test_result_is_sorted_and_deduplicated(self):
        carried = cmh.carry_cancelled(["b", "z"], ["a", "z"], frozenset({"a", "z"}))
        self.assertEqual(carried, ["a", "b", "z"])

    def test_carried_set_equal_to_previous_decides_noop(self):
        previous = frozenset({"docs-tests", "codex-mirror"})
        carried = cmh.carry_cancelled(["docs-tests"], ["codex-mirror"], previous)
        self.assertEqual(cmh.decide(carried, 12, previous), cmh.NOOP)


# ── decide ─────────────────────────────────────────────────────────────────


class DecideTests(unittest.TestCase):
    def test_failing_without_issue_creates(self):
        self.assertEqual(cmh.decide(["lint"], None, None), cmh.CREATE)

    def test_changed_set_comments(self):
        self.assertEqual(cmh.decide(["lint", "tests"], 5, frozenset({"lint"})), cmh.COMMENT)

    def test_same_set_is_noop(self):
        self.assertEqual(cmh.decide(["tests", "lint"], 5, frozenset({"lint", "tests"})), cmh.NOOP)

    def test_missing_marker_comments_rather_than_noop(self):
        self.assertEqual(cmh.decide(["lint"], 5, None), cmh.COMMENT)

    def test_green_with_issue_closes(self):
        self.assertEqual(cmh.decide([], 5, frozenset({"lint"})), cmh.CLOSE)

    def test_green_without_issue_is_noop(self):
        self.assertEqual(cmh.decide([], None, None), cmh.NOOP)

    def test_red_after_green_marker_comments(self):
        """A reopened issue whose last marker is the empty "green" set."""
        self.assertEqual(cmh.decide(["lint"], 5, frozenset()), cmh.COMMENT)


# ── markers ────────────────────────────────────────────────────────────────


class MarkerTests(unittest.TestCase):
    def test_round_trip(self):
        marker = cmh.format_marker(["tests", "lint"])
        self.assertEqual(cmh.parse_marker(f"text\n\n{marker}"), frozenset({"lint", "tests"}))

    def test_empty_marker_is_empty_set_not_none(self):
        self.assertEqual(cmh.parse_marker(cmh.format_marker([])), frozenset())

    def test_no_marker_is_none(self):
        self.assertIsNone(cmh.parse_marker("just a human edit"))
        self.assertIsNone(cmh.parse_marker(""))

    def test_last_marker_in_text_wins(self):
        text = cmh.format_marker(["a"]) + "\n" + cmh.format_marker(["b"])
        self.assertEqual(cmh.parse_marker(text), frozenset({"b"}))

    def test_latest_bot_comment_beats_body(self):
        body = cmh.format_marker(["a"])
        comments = [
            {"author": BOT, "body": cmh.format_marker(["a", "b"])},
            {"author": BOT, "body": cmh.format_marker(["c"])},
        ]
        self.assertEqual(cmh.latest_marker(body, comments), frozenset({"c"}))

    def test_body_used_when_no_bot_comment_has_a_marker(self):
        body = cmh.format_marker(["a"])
        comments = [{"author": BOT, "body": "no marker here"}]
        self.assertEqual(cmh.latest_marker(body, comments), frozenset({"a"}))

    def test_forged_marker_in_human_comment_is_ignored(self):
        body = cmh.format_marker(["a"])
        comments = [
            {"author": BOT, "body": cmh.format_marker(["b"])},
            {"author": "mallory", "body": cmh.format_marker(["x", "y"])},
        ]
        self.assertEqual(cmh.latest_marker(body, comments), frozenset({"b"}))

    def test_forged_marker_does_not_replace_body_marker(self):
        body = cmh.format_marker(["a"])
        comments = [{"author": "mallory", "body": cmh.format_marker(["x"])}]
        self.assertEqual(cmh.latest_marker(body, comments), frozenset({"a"}))

    def test_every_bot_login_spelling_counts(self):
        for login in ("github-actions", "github-actions[bot]", "app/github-actions"):
            with self.subTest(login=login):
                comments = [{"author": login, "body": cmh.format_marker(["z"])}]
                self.assertEqual(cmh.latest_marker("", comments), frozenset({"z"}))

    def test_no_marker_anywhere_is_none(self):
        self.assertIsNone(cmh.latest_marker("hand-written", [{"author": BOT, "body": "hi"}]))


# ── pick_oldest / assignee_for ─────────────────────────────────────────────


class PickOldestTests(unittest.TestCase):
    def test_none_when_empty(self):
        self.assertIsNone(cmh.pick_oldest([]))

    def test_oldest_by_created_at(self):
        issues = [
            {"number": 3, "createdAt": "2026-12-20T00:00:00Z"},
            {"number": 9, "createdAt": "2026-12-01T00:00:00Z"},
            {"number": 5, "createdAt": "2026-12-10T00:00:00Z"},
        ]
        self.assertEqual(cmh.pick_oldest(issues)["number"], 9)

    def test_tie_broken_by_number(self):
        t = "2026-12-01T00:00:00Z"
        issues = [{"number": 8, "createdAt": t}, {"number": 4, "createdAt": t}]
        self.assertEqual(cmh.pick_oldest(issues)["number"], 4)


class AssigneeForTests(unittest.TestCase):
    def test_human_push_assigns_actor(self):
        self.assertEqual(cmh.assignee_for("push", "alice"), "alice")

    def test_bot_push_assigns_nobody(self):
        self.assertIsNone(cmh.assignee_for("push", "github-actions[bot]"))
        self.assertIsNone(cmh.assignee_for("push", "release-please[bot]"))

    def test_schedule_and_dispatch_assign_nobody(self):
        self.assertIsNone(cmh.assignee_for("schedule", "alice"))
        self.assertIsNone(cmh.assignee_for("workflow_dispatch", "alice"))

    def test_missing_or_invalid_actor_assigns_nobody(self):
        self.assertIsNone(cmh.assignee_for("push", ""))
        self.assertIsNone(cmh.assignee_for("push", "--repo evil"))


# ── rendered text ──────────────────────────────────────────────────────────


class RenderTests(unittest.TestCase):
    def _all_renders(self, mirror_pr):
        failing = ["docs-tests", "roadmap"]
        return {
            "create": cmh.render_create_body(failing, SHA, "push", RUN_URL, mirror_pr),
            "change": cmh.render_change_comment(failing, SHA, "push", RUN_URL, mirror_pr),
            "green": cmh.render_green_comment(RUN_URL),
        }

    def test_no_bare_issue_reference(self):
        for mirror_pr in (None, MIRROR_PR_URL):
            for name, text in self._all_renders(mirror_pr).items():
                with self.subTest(text=name, mirror_pr=mirror_pr):
                    self.assertIsNone(_BARE_REF.search(text), text)

    def test_red_texts_carry_facts_and_marker(self):
        for name in ("create", "change"):
            text = self._all_renders(None)[name]
            with self.subTest(text=name):
                self.assertIn("docs-tests", text)
                self.assertIn("roadmap", text)
                self.assertIn(RUN_URL, text)
                self.assertIn(SHA[:7], text)
                self.assertEqual(cmh.parse_marker(text), frozenset({"docs-tests", "roadmap"}))

    def test_green_comment_records_empty_set(self):
        text = cmh.render_green_comment(RUN_URL)
        self.assertIn(RUN_URL, text)
        self.assertEqual(cmh.parse_marker(text), frozenset())

    def test_mirror_pr_linked_only_when_given(self):
        with_pr = self._all_renders(MIRROR_PR_URL)
        without = self._all_renders(None)
        for name in ("create", "change"):
            with self.subTest(text=name):
                self.assertIn(MIRROR_PR_URL, with_pr[name])
                self.assertNotIn("/pull/", without[name])

    def test_bare_reference_is_refused_not_sent(self):
        """The guard: text that would carry `#N` raises instead of rendering."""
        with self.assertRaises(cmh.InputError):
            cmh.render_create_body(["lint"], "#123456789", "push", RUN_URL, None)


# ── is_stale_push ──────────────────────────────────────────────────────────


OTHER_SHA = "fedcba9876543210fedcba9876543210fedcba98"


class IsStalePushTests(unittest.TestCase):
    def test_push_for_an_older_commit_is_stale(self):
        self.assertTrue(cmh.is_stale_push("push", SHA, OTHER_SHA))

    def test_push_for_the_tip_is_not_stale(self):
        self.assertFalse(cmh.is_stale_push("push", SHA, SHA))

    def test_sha_case_does_not_matter(self):
        self.assertFalse(cmh.is_stale_push("push", SHA.upper(), SHA))

    def test_non_push_is_never_stale(self):
        for event in ("schedule", "workflow_dispatch"):
            with self.subTest(event=event):
                self.assertFalse(cmh.is_stale_push(event, SHA, OTHER_SHA))

    def test_missing_or_invalid_tip_is_not_stale(self):
        """A failed or noisy lookup fails open: reporting twice beats not reporting."""
        for tip in (None, "", "not-a-sha", OTHER_SHA[:7], OTHER_SHA + "00"):
            with self.subTest(tip=tip):
                self.assertFalse(cmh.is_stale_push("push", SHA, tip))


if __name__ == "__main__":
    unittest.main()
