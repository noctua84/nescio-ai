# tests/test_ci_main_health.py — the gh I/O and main of scripts/ci_main_health.py.
"""Tests for the "CI is red on main" reporter: the decision table, the marker,
the assignee rules, the rendered text, and the exit codes.

**Hermetic by construction.** The script has one subprocess seam, the `run`
argument of `main` (production passes `run_gh`). Every end-to-end test here
passes a `_FakeGh` that answers from literals and records each call, so nothing
spawns `gh`, touches the network, or reads `.github/` — which a downstream
instance does not have, though it does get this file.

**Contract, not formatting.** Assertions are about which `gh` verbs are called,
on which issue, with which assignee, and whether the text carries the facts and
the marker a later run will read back. Wording is not pinned.
"""

import contextlib
import io
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ci_main_health as cmh  # noqa: E402

REPO = "owner/repo"
RUN_URL = "https://github.com/owner/repo/actions/runs/123456"
SHA = "0123456789abcdef0123456789abcdef01234567"
CREATED_URL = "https://github.com/owner/repo/issues/77"
MIRROR_PR_URL = "https://github.com/owner/repo/pull/91"
BOT = "github-actions[bot]"

# A bare issue reference: `#` and digits, not part of a word or a URL path.
_BARE_REF = re.compile(r"(?<![\w/])#\d+")


# ── helpers ────────────────────────────────────────────────────────────────


def _needs(**results: str) -> str:
    """`toJSON(needs)` for `job=result` pairs."""
    return json.dumps({name: {"result": r, "outputs": {}} for name, r in results.items()})


def _env(needs_json: str, *, event: str = "push", actor: str = "alice", **over) -> dict:
    env = {
        "NEEDS_JSON": needs_json,
        "RUN_URL": RUN_URL,
        "SHA": SHA,
        "EVENT_NAME": event,
        "GITHUB_REPOSITORY": REPO,
        "ACTOR": actor,
    }
    env.update(over)
    return env


def _issue_view(body: str = "", comments=(), assignees=()) -> dict:
    """The shape `fetch_issue`'s jq projection yields."""
    return {
        "body": body,
        "comments": [{"author": a, "body": b} for a, b in comments],
        "assignees": list(assignees),
    }


class _FakeGh:
    """A scripted `gh`: answers each verb from literals and records every call.

    `issues` is what `gh issue list` returns; `views` maps an issue number to the
    projected `gh issue view` result; `mirror_prs` is what `gh pr list` returns;
    `tip` is what `gh api repos/<repo>/commits/main --jq .sha` prints (default:
    the run's own `SHA`, so a push run is current unless a test says otherwise).
    `fail(args)` returning True makes that call exit 1; `raise_exc` makes every
    call raise instead (a missing binary, a timeout).
    """

    def __init__(self, *, issues=(), views=None, mirror_prs=(), tip=SHA, fail=None,
                 raise_exc=None):
        self.issues = list(issues)
        self.views = dict(views or {})
        self.mirror_prs = list(mirror_prs)
        self.tip = tip
        self.fail = fail or (lambda args: False)
        self.raise_exc = raise_exc
        self.calls: list[list[str]] = []

    @staticmethod
    def _done(args, stdout="", code=0, stderr=""):
        return subprocess.CompletedProcess(["gh", *args], code, stdout, stderr)

    def __call__(self, args):
        args = list(args)
        self.calls.append(args)
        if self.raise_exc is not None:
            raise self.raise_exc
        if self.fail(args):
            return self._done(args, code=1, stderr="HTTP 422: simulated failure")
        verb = tuple(args[:2])
        if verb == ("api", f"repos/{REPO}/commits/main"):
            if args[2:] != ["--jq", ".sha"]:
                raise AssertionError(f"unexpected gh api call: {args}")
            return self._done(args, self.tip + "\n")
        if verb == ("issue", "list"):
            return self._done(args, json.dumps(self.issues))
        if verb == ("issue", "view"):
            return self._done(args, json.dumps(self.views[int(args[2])]))
        if verb == ("pr", "list"):
            return self._done(args, json.dumps(self.mirror_prs))
        if verb == ("issue", "create"):
            return self._done(args, CREATED_URL + "\n")
        if verb in {("label", "create"), ("issue", "comment"),
                    ("issue", "close"), ("issue", "edit")}:
            return self._done(args)
        raise AssertionError(f"unexpected gh call: {args}")

    # ── queries over the recorded calls ──

    def verbs(self) -> list[tuple[str, str]]:
        return [tuple(c[:2]) for c in self.calls]

    def calls_of(self, a: str, b: str) -> list[list[str]]:
        return [c for c in self.calls if c[:2] == [a, b]]

    def api_calls(self) -> list[list[str]]:
        return [c for c in self.calls if c[:1] == ["api"]]

    def writes(self) -> list[list[str]]:
        """Every call that changes GitHub state (label create excluded)."""
        return [c for c in self.calls
                if tuple(c[:2]) in {("issue", "create"), ("issue", "comment"),
                                    ("issue", "close"), ("issue", "edit")}]


def _flag(args: list[str], flag: str) -> str | None:
    """The value following `flag` in an argv, or None."""
    return args[args.index(flag) + 1] if flag in args else None


def _main(env: dict, gh: _FakeGh) -> tuple[int, str, str]:
    """Run `main` with captured streams; return `(exit, stdout, stderr)`."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cmh.main([], env, gh)
    return code, out.getvalue(), err.getvalue()


# ── main: the decision table end to end ────────────────────────────────────


class MainActionTests(unittest.TestCase):
    def test_red_without_issue_creates_labelled_issue(self):
        gh = _FakeGh()
        code, out, err = _main(_env(_needs(tests="success", lint="failure")), gh)
        self.assertEqual(code, 0, err)
        creates = gh.calls_of("issue", "create")
        self.assertEqual(len(creates), 1)
        self.assertEqual(_flag(creates[0], "--label"), cmh.LABEL)
        self.assertEqual(_flag(creates[0], "--repo"), REPO)
        body = _flag(creates[0], "--body")
        self.assertEqual(cmh.parse_marker(body), frozenset({"lint"}))
        self.assertIsNone(_BARE_REF.search(body))
        self.assertEqual(len(gh.calls_of("label", "create")), 1)
        self.assertEqual(gh.calls_of("issue", "comment") + gh.calls_of("issue", "close"), [])

    def test_changed_set_comments_on_issue(self):
        gh = _FakeGh(
            issues=[{"number": 12, "createdAt": "2026-12-01T00:00:00Z"}],
            views={12: _issue_view(body=cmh.format_marker(["lint"]))},
        )
        code, _, err = _main(_env(_needs(lint="failure", roadmap="failure")), gh)
        self.assertEqual(code, 0, err)
        comments = gh.calls_of("issue", "comment")
        self.assertEqual(len(comments), 1)
        self.assertEqual(comments[0][2], "12")
        body = _flag(comments[0], "--body")
        self.assertEqual(cmh.parse_marker(body), frozenset({"lint", "roadmap"}))
        self.assertIsNone(_BARE_REF.search(body))
        self.assertEqual(gh.calls_of("issue", "create") + gh.calls_of("issue", "close"), [])

    def _same_set(self, assignees=()):
        return _FakeGh(
            issues=[{"number": 12, "createdAt": "2026-12-01T00:00:00Z"}],
            views={12: _issue_view(
                body=cmh.format_marker(["lint"]),
                comments=[(BOT, cmh.format_marker(["lint", "roadmap"]))],
                assignees=assignees,
            )},
        )

    def test_same_set_from_new_human_only_adds_assignee(self):
        """Same failing set: no comment, but the pushing human is still assigned."""
        gh = self._same_set()
        code, _, err = _main(_env(_needs(roadmap="failure", lint="failure"), actor="alice"), gh)
        self.assertEqual(code, 0, err)
        self.assertEqual(
            gh.writes(),
            [["issue", "edit", "12", "--repo", REPO, "--add-assignee", "alice"]],
        )

    def test_same_set_from_existing_assignee_writes_nothing(self):
        gh = self._same_set(assignees=["alice"])
        code, _, err = _main(_env(_needs(roadmap="failure", lint="failure"), actor="alice"), gh)
        self.assertEqual(code, 0, err)
        self.assertEqual(gh.writes(), [])

    def test_green_with_issue_comments_then_closes(self):
        gh = _FakeGh(
            issues=[{"number": 12, "createdAt": "2026-12-01T00:00:00Z"}],
            views={12: _issue_view(body=cmh.format_marker(["lint"]))},
        )
        code, _, err = _main(_env(_needs(lint="success", tests="success")), gh)
        self.assertEqual(code, 0, err)
        writes = gh.writes()
        self.assertEqual([tuple(w[:3]) for w in writes],
                         [("issue", "comment", "12"), ("issue", "close", "12")])
        green = _flag(writes[0], "--body")
        self.assertEqual(cmh.parse_marker(green), frozenset())
        self.assertIsNone(_BARE_REF.search(green))

    def test_green_without_issue_writes_nothing(self):
        gh = _FakeGh()
        code, _, err = _main(_env(_needs(lint="success", tests="success")), gh)
        self.assertEqual(code, 0, err)
        self.assertEqual(gh.writes(), [])
        self.assertEqual(gh.calls_of("label", "create"), [])

    def test_oldest_of_several_open_issues_is_used(self):
        gh = _FakeGh(
            issues=[
                {"number": 40, "createdAt": "2026-12-20T00:00:00Z"},
                {"number": 21, "createdAt": "2026-12-02T00:00:00Z"},
                {"number": 33, "createdAt": "2026-12-10T00:00:00Z"},
            ],
            views={21: _issue_view(body=cmh.format_marker(["lint"]))},
        )
        code, _, err = _main(_env(_needs(tests="failure")), gh)
        self.assertEqual(code, 0, err)
        self.assertEqual([c[2] for c in gh.calls_of("issue", "view")], ["21"])
        self.assertEqual([c[2] for c in gh.calls_of("issue", "comment")], ["21"])

    def test_forged_marker_in_human_comment_does_not_silence(self):
        """A human pasting the current set's marker must not turn a change into a noop."""
        gh = _FakeGh(
            issues=[{"number": 12, "createdAt": "2026-12-01T00:00:00Z"}],
            views={12: _issue_view(
                body=cmh.format_marker(["lint"]),
                comments=[("mallory", cmh.format_marker(["lint", "tests"]))],
            )},
        )
        code, _, err = _main(_env(_needs(lint="failure", tests="failure")), gh)
        self.assertEqual(code, 0, err)
        self.assertEqual(len(gh.calls_of("issue", "comment")), 1)

    def test_red_again_after_green_marker_comments(self):
        gh = _FakeGh(
            issues=[{"number": 12, "createdAt": "2026-12-01T00:00:00Z"}],
            views={12: _issue_view(
                body=cmh.format_marker(["lint"]),
                comments=[(BOT, cmh.format_marker([]))],
            )},
        )
        code, _, err = _main(_env(_needs(lint="failure")), gh)
        self.assertEqual(code, 0, err)
        self.assertEqual(len(gh.calls_of("issue", "comment")), 1)


class MainCancelledSkippedTests(unittest.TestCase):
    def test_cancelled_only_is_inconclusive_and_touches_nothing(self):
        gh = _FakeGh(issues=[{"number": 12, "createdAt": "2026-12-01T00:00:00Z"}],
                     views={12: _issue_view(body=cmh.format_marker(["lint"]))})
        code, _, err = _main(_env(_needs(tests="success", lint="cancelled")), gh)
        self.assertEqual(code, 0, err)
        self.assertEqual(gh.writes(), [])

    def test_cancelled_only_does_not_create(self):
        gh = _FakeGh()
        code, _, err = _main(_env(_needs(lint="cancelled", tests="skipped")), gh)
        self.assertEqual(code, 0, err)
        self.assertEqual(gh.writes(), [])

    def test_skipped_is_not_failure_and_counts_as_green(self):
        gh = _FakeGh(issues=[{"number": 12, "createdAt": "2026-12-01T00:00:00Z"}],
                     views={12: _issue_view(body=cmh.format_marker(["lint"]))})
        code, _, err = _main(_env(_needs(tests="success", lint="skipped")), gh)
        self.assertEqual(code, 0, err)
        self.assertEqual(len(gh.calls_of("issue", "close")), 1)

    def test_failure_alongside_cancelled_still_reports(self):
        gh = _FakeGh()
        code, _, err = _main(_env(_needs(lint="failure", tests="cancelled")), gh)
        self.assertEqual(code, 0, err)
        creates = gh.calls_of("issue", "create")
        self.assertEqual(len(creates), 1)
        self.assertEqual(cmh.parse_marker(_flag(creates[0], "--body")), frozenset({"lint"}))

    def test_cancelled_job_last_reported_failing_does_not_flap(self):
        """Previous {docs-tests, codex-mirror}; now docs-tests fails, codex-mirror is cancelled."""
        gh = _FakeGh(
            issues=[{"number": 12, "createdAt": "2026-12-01T00:00:00Z"}],
            views={12: _issue_view(body=cmh.format_marker(["codex-mirror", "docs-tests"]))},
        )
        needs = _needs(**{"docs-tests": "failure", "codex-mirror": "cancelled"})
        code, _, err = _main(_env(needs, event="schedule"), gh)  # schedule: nobody to assign
        self.assertEqual(code, 0, err)
        self.assertEqual(gh.writes(), [])

    def test_cancelled_job_not_previously_reported_still_comments_on_new_failure(self):
        gh = _FakeGh(
            issues=[{"number": 12, "createdAt": "2026-12-01T00:00:00Z"}],
            views={12: _issue_view(body=cmh.format_marker(["docs-tests"]))},
        )
        code, _, err = _main(_env(_needs(lint="failure", **{"docs-tests": "cancelled"})), gh)
        self.assertEqual(code, 0, err)
        comments = gh.calls_of("issue", "comment")
        self.assertEqual(len(comments), 1)
        # The carried set is what the comment records: lint is new, docs-tests carried.
        self.assertEqual(
            cmh.parse_marker(_flag(comments[0], "--body")), frozenset({"lint", "docs-tests"})
        )


class MainAssigneeTests(unittest.TestCase):
    def test_human_push_create_assigns_actor(self):
        gh = _FakeGh()
        code, _, err = _main(_env(_needs(lint="failure"), event="push", actor="alice"), gh)
        self.assertEqual(code, 0, err)
        self.assertEqual(_flag(gh.calls_of("issue", "create")[0], "--assignee"), "alice")

    def test_bot_push_create_assigns_nobody(self):
        gh = _FakeGh()
        code, _, err = _main(
            _env(_needs(lint="failure"), event="push", actor="github-actions[bot]"), gh)
        self.assertEqual(code, 0, err)
        self.assertNotIn("--assignee", gh.calls_of("issue", "create")[0])

    def test_schedule_create_assigns_nobody(self):
        gh = _FakeGh()
        code, _, err = _main(_env(_needs(lint="failure"), event="schedule", actor="alice"), gh)
        self.assertEqual(code, 0, err)
        self.assertNotIn("--assignee", gh.calls_of("issue", "create")[0])

    def test_refused_assignee_on_create_retries_without_it(self):
        gh = _FakeGh(fail=lambda a: a[:2] == ["issue", "create"] and "--assignee" in a)
        code, out, err = _main(_env(_needs(lint="failure"), actor="outsider"), gh)
        self.assertEqual(code, 0, err)
        creates = gh.calls_of("issue", "create")
        self.assertEqual(len(creates), 2)
        self.assertIn("--assignee", creates[0])
        self.assertNotIn("--assignee", creates[1])
        self.assertEqual(_flag(creates[1], "--body"), _flag(creates[0], "--body"))
        self.assertIn("outsider", err)
        self.assertNotIn("Traceback", err)

    def test_create_failing_even_without_assignee_exits_1(self):
        gh = _FakeGh(fail=lambda a: a[:2] == ["issue", "create"])
        code, _, err = _main(_env(_needs(lint="failure"), actor="alice"), gh)
        self.assertEqual(code, cmh.EXIT_GH_ERROR)
        self.assertEqual(len(gh.calls_of("issue", "create")), 2)
        self.assertNotIn("Traceback", err)

    def _comment_case(self, *, actor, event="push", assignees=(), fail=None):
        gh = _FakeGh(
            issues=[{"number": 12, "createdAt": "2026-12-01T00:00:00Z"}],
            views={12: _issue_view(body=cmh.format_marker(["lint"]), assignees=assignees)},
            fail=fail,
        )
        result = _main(_env(_needs(tests="failure"), event=event, actor=actor), gh)
        return gh, result

    def test_changed_set_from_new_human_adds_assignee(self):
        gh, (code, _, err) = self._comment_case(actor="bob", assignees=["alice"])
        self.assertEqual(code, 0, err)
        edits = gh.calls_of("issue", "edit")
        self.assertEqual(len(edits), 1)
        self.assertEqual(edits[0][2], "12")
        self.assertEqual(_flag(edits[0], "--add-assignee"), "bob")

    def test_changed_set_from_existing_assignee_adds_nothing(self):
        gh, (code, _, err) = self._comment_case(actor="alice", assignees=["alice"])
        self.assertEqual(code, 0, err)
        self.assertEqual(gh.calls_of("issue", "edit"), [])

    def test_changed_set_on_schedule_adds_nobody(self):
        gh, (code, _, err) = self._comment_case(actor="bob", event="schedule")
        self.assertEqual(code, 0, err)
        self.assertEqual(gh.calls_of("issue", "edit"), [])

    def test_refused_add_assignee_only_warns(self):
        gh, (code, _, err) = self._comment_case(
            actor="outsider", fail=lambda a: a[:2] == ["issue", "edit"])
        self.assertEqual(code, 0, err)
        self.assertEqual(len(gh.calls_of("issue", "comment")), 1)
        self.assertEqual(len(gh.calls_of("issue", "edit")), 1)
        self.assertIn("outsider", err)
        self.assertNotIn("Traceback", err)

    def _noop_case(self, *, actor, event="push", assignees=(), fail=None):
        """An open issue already reporting exactly the current failing set."""
        gh = _FakeGh(
            issues=[{"number": 12, "createdAt": "2026-12-01T00:00:00Z"}],
            views={12: _issue_view(body=cmh.format_marker(["tests"]), assignees=assignees)},
            fail=fail,
        )
        result = _main(_env(_needs(tests="failure"), event=event, actor=actor), gh)
        return gh, result

    def test_same_set_from_new_human_adds_assignee_and_nothing_else(self):
        gh, (code, _, err) = self._noop_case(actor="bob", assignees=["alice"])
        self.assertEqual(code, 0, err)
        writes = gh.writes()
        self.assertEqual(len(writes), 1)
        self.assertEqual(writes[0][:3], ["issue", "edit", "12"])
        self.assertEqual(_flag(writes[0], "--add-assignee"), "bob")
        self.assertEqual(gh.calls_of("pr", "list") + gh.calls_of("label", "create"), [])

    def test_same_set_from_bot_adds_nobody(self):
        gh, (code, _, err) = self._noop_case(actor="github-actions[bot]")
        self.assertEqual(code, 0, err)
        self.assertEqual(gh.writes(), [])

    def test_same_set_on_schedule_or_dispatch_adds_nobody(self):
        for event in ("schedule", "workflow_dispatch"):
            with self.subTest(event=event):
                gh, (code, _, err) = self._noop_case(actor="bob", event=event)
                self.assertEqual(code, 0, err)
                self.assertEqual(gh.writes(), [])

    def test_same_set_refused_add_assignee_only_warns(self):
        gh, (code, out, err) = self._noop_case(
            actor="outsider", fail=lambda a: a[:2] == ["issue", "edit"])
        self.assertEqual(code, 0, err)
        self.assertEqual(len(gh.calls_of("issue", "edit")), 1)
        self.assertEqual([w[:2] for w in gh.writes()], [["issue", "edit"]])
        self.assertIn("outsider", err)
        self.assertNotIn("Traceback", out + err)


class MainMirrorPrTests(unittest.TestCase):
    def test_open_mirror_pr_is_linked_in_new_issue(self):
        gh = _FakeGh(mirror_prs=[{"url": MIRROR_PR_URL}])
        code, _, err = _main(_env(_needs(codex_mirror="failure")), gh)
        self.assertEqual(code, 0, err)
        pr_lists = gh.calls_of("pr", "list")
        self.assertEqual(len(pr_lists), 1)
        self.assertEqual(_flag(pr_lists[0], "--head"), cmh.MIRROR_BRANCH)
        self.assertEqual(cmh.MIRROR_BRANCH, "bot/codex-mirror-refresh")
        body = _flag(gh.calls_of("issue", "create")[0], "--body")
        self.assertIn(MIRROR_PR_URL, body)
        self.assertIsNone(_BARE_REF.search(body))

    def test_open_mirror_pr_is_linked_in_change_comment(self):
        gh = _FakeGh(
            issues=[{"number": 12, "createdAt": "2026-12-01T00:00:00Z"}],
            views={12: _issue_view(body=cmh.format_marker(["lint"]))},
            mirror_prs=[{"url": MIRROR_PR_URL}],
        )
        code, _, err = _main(_env(_needs(codex_mirror="failure")), gh)
        self.assertEqual(code, 0, err)
        self.assertIn(MIRROR_PR_URL, _flag(gh.calls_of("issue", "comment")[0], "--body"))

    def test_no_mirror_pr_no_link(self):
        gh = _FakeGh()
        code, _, err = _main(_env(_needs(codex_mirror="failure")), gh)
        self.assertEqual(code, 0, err)
        self.assertNotIn("/pull/", _flag(gh.calls_of("issue", "create")[0], "--body"))

    def test_failed_pr_lookup_still_creates_issue_without_link(self):
        gh = _FakeGh(mirror_prs=[{"url": MIRROR_PR_URL}],
                     fail=lambda a: a[:2] == ["pr", "list"])
        code, out, err = _main(_env(_needs(codex_mirror="failure")), gh)
        self.assertEqual(code, 0, err)
        creates = gh.calls_of("issue", "create")
        self.assertEqual(len(creates), 1)
        body = _flag(creates[0], "--body")
        self.assertNotIn("/pull/", body)
        self.assertEqual(cmh.parse_marker(body), frozenset({"codex_mirror"}))
        self.assertIn("warning", err)
        self.assertNotIn("Traceback", out + err)

    def test_failed_pr_lookup_still_comments_without_link(self):
        gh = _FakeGh(
            issues=[{"number": 12, "createdAt": "2026-12-01T00:00:00Z"}],
            views={12: _issue_view(body=cmh.format_marker(["lint"]))},
            mirror_prs=[{"url": MIRROR_PR_URL}],
            fail=lambda a: a[:2] == ["pr", "list"],
        )
        code, out, err = _main(_env(_needs(codex_mirror="failure")), gh)
        self.assertEqual(code, 0, err)
        comments = gh.calls_of("issue", "comment")
        self.assertEqual(len(comments), 1)
        self.assertNotIn("/pull/", _flag(comments[0], "--body"))
        self.assertNotIn("Traceback", out + err)


# ── main: stale-run guard ──────────────────────────────────────────────────


OTHER_SHA = "fedcba9876543210fedcba9876543210fedcba98"


class MainStaleRunTests(unittest.TestCase):
    def _open_issue(self, **kw):
        return _FakeGh(
            issues=[{"number": 12, "createdAt": "2026-12-01T00:00:00Z"}],
            views={12: _issue_view(body=cmh.format_marker(["lint"]))},
            **kw,
        )

    def test_push_reads_the_tip_of_main(self):
        gh = _FakeGh()
        code, _, err = _main(_env(_needs(lint="failure"), event="push"), gh)
        self.assertEqual(code, 0, err)
        self.assertEqual(gh.api_calls(), [["api", f"repos/{REPO}/commits/main", "--jq", ".sha"]])
        self.assertEqual(gh.calls[0][0], "api", "the tip is read before anything else")

    def test_stale_red_push_writes_nothing(self):
        gh = _FakeGh(tip=OTHER_SHA)
        code, out, err = _main(_env(_needs(lint="failure"), event="push"), gh)
        self.assertEqual(code, 0, err)
        self.assertEqual(gh.writes(), [])
        self.assertEqual(gh.verbs(), [("api", f"repos/{REPO}/commits/main")])
        self.assertNotIn("Traceback", out + err)

    def test_stale_green_push_does_not_close(self):
        """A slow green run must not close an issue a newer red run reported."""
        gh = self._open_issue(tip=OTHER_SHA)
        code, _, err = _main(_env(_needs(lint="success"), event="push"), gh)
        self.assertEqual(code, 0, err)
        self.assertEqual(gh.writes(), [])
        self.assertEqual(gh.verbs(), [("api", f"repos/{REPO}/commits/main")])

    def test_current_push_reports_normally(self):
        gh = self._open_issue(tip=SHA)
        code, _, err = _main(_env(_needs(lint="success"), event="push"), gh)
        self.assertEqual(code, 0, err)
        self.assertEqual([tuple(w[:3]) for w in gh.writes()],
                         [("issue", "comment", "12"), ("issue", "close", "12")])

    def test_upper_case_sha_for_the_tip_reports_normally(self):
        gh = _FakeGh(tip=SHA)
        code, _, err = _main(_env(_needs(lint="failure"), SHA=SHA.upper()), gh)
        self.assertEqual(code, 0, err)
        self.assertEqual(len(gh.calls_of("issue", "create")), 1)

    def test_failed_tip_lookup_reports_anyway(self):
        gh = _FakeGh(tip=OTHER_SHA, fail=lambda a: a[:1] == ["api"])
        code, out, err = _main(_env(_needs(lint="failure"), event="push"), gh)
        self.assertEqual(code, 0, err)
        self.assertEqual(len(gh.api_calls()), 1)
        self.assertEqual(len(gh.calls_of("issue", "create")), 1)
        self.assertIn("warning", err)
        self.assertNotIn("Traceback", out + err)

    def test_noisy_tip_reports_anyway(self):
        gh = _FakeGh(tip="<html>rate limited</html>")
        code, _, err = _main(_env(_needs(lint="failure"), event="push"), gh)
        self.assertEqual(code, 0, err)
        self.assertEqual(len(gh.calls_of("issue", "create")), 1)

    def test_schedule_and_dispatch_skip_the_lookup(self):
        for event in ("schedule", "workflow_dispatch"):
            with self.subTest(event=event):
                gh = _FakeGh(tip=OTHER_SHA)
                code, _, err = _main(_env(_needs(lint="failure"), event=event), gh)
                self.assertEqual(code, 0, err)
                self.assertEqual(gh.api_calls(), [])
                self.assertEqual(len(gh.calls_of("issue", "create")), 1)

    def test_bad_input_is_rejected_before_the_lookup(self):
        gh = _FakeGh()
        code, _, _ = _main(_env("{oops", event="push"), gh)
        self.assertEqual(code, cmh.EXIT_BAD_INPUT)
        self.assertEqual(gh.calls, [])


# ── main: exit codes ───────────────────────────────────────────────────────


class MainExitCodeTests(unittest.TestCase):
    def _assert_clean_exit(self, env, gh, expected):
        code, out, err = _main(env, gh)
        self.assertEqual(code, expected, err)
        self.assertNotIn("Traceback", out + err)
        self.assertTrue(err.strip(), "a non-zero exit must say why on stderr")
        return gh

    def test_malformed_needs_json_exits_2_without_gh(self):
        gh = self._assert_clean_exit(_env("{oops"), _FakeGh(), cmh.EXIT_BAD_INPUT)
        self.assertEqual(gh.calls, [])

    def test_non_object_needs_json_exits_2(self):
        gh = self._assert_clean_exit(_env("[]"), _FakeGh(), cmh.EXIT_BAD_INPUT)
        self.assertEqual(gh.calls, [])

    def test_each_missing_required_env_exits_2(self):
        for key in ("NEEDS_JSON", "RUN_URL", "SHA", "EVENT_NAME", "GITHUB_REPOSITORY"):
            with self.subTest(missing=key):
                env = _env(_needs(lint="failure"))
                del env[key]
                gh = self._assert_clean_exit(env, _FakeGh(), cmh.EXIT_BAD_INPUT)
                self.assertEqual(gh.calls, [])

    def test_actor_is_optional(self):
        env = _env(_needs(lint="failure"))
        del env["ACTOR"]
        gh = _FakeGh()
        code, _, err = _main(env, gh)
        self.assertEqual(code, 0, err)
        self.assertNotIn("--assignee", gh.calls_of("issue", "create")[0])

    def test_gh_failure_exits_1(self):
        gh = _FakeGh(fail=lambda a: a[:2] == ["issue", "list"])
        self._assert_clean_exit(_env(_needs(lint="failure")), gh, cmh.EXIT_GH_ERROR)

    def test_failed_close_exits_1(self):
        gh = _FakeGh(
            issues=[{"number": 12, "createdAt": "2026-12-01T00:00:00Z"}],
            views={12: _issue_view(body=cmh.format_marker(["lint"]))},
            fail=lambda a: a[:2] == ["issue", "close"],
        )
        self._assert_clean_exit(_env(_needs(lint="success")), gh, cmh.EXIT_GH_ERROR)

    def test_missing_gh_binary_exits_1(self):
        gh = _FakeGh(raise_exc=FileNotFoundError("gh"))
        self._assert_clean_exit(_env(_needs(lint="failure")), gh, cmh.EXIT_GH_ERROR)

    def test_gh_timeout_exits_1(self):
        gh = _FakeGh(raise_exc=subprocess.TimeoutExpired(["gh"], cmh.GH_TIMEOUT))
        self._assert_clean_exit(_env(_needs(lint="failure")), gh, cmh.EXIT_GH_ERROR)

    def test_bare_reference_in_input_is_refused_before_any_write(self):
        env = _env(_needs(lint="failure"), SHA="#1234567deadbeef")
        gh = self._assert_clean_exit(env, _FakeGh(), cmh.EXIT_BAD_INPUT)
        self.assertEqual(gh.writes(), [])

    def test_non_hex_or_not_full_length_sha_exits_2_without_gh(self):
        # A short sha would never equal the 40-char main tip, so it must be
        # refused rather than silently treated as a stale run.
        for bad in (
            "not-a-sha", "zzzzzzz", "abc12", SHA + "0", f"{SHA[:7]} --repo x",
            SHA[:7], SHA[:39], SHA + "\n",
        ):
            with self.subTest(sha=bad):
                env = _env(_needs(lint="failure"), SHA=bad)
                gh = self._assert_clean_exit(env, _FakeGh(), cmh.EXIT_BAD_INPUT)
                self.assertEqual(gh.calls, [])


if __name__ == "__main__":
    unittest.main()
