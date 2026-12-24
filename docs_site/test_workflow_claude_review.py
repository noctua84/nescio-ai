# docs_site/test_workflow_claude_review.py
"""Tests for this repository reviewing its own PRs with the pipeline it ships.

The pipeline ships from `github-action/`. This repository runs it through three
files under `.github/workflows/`:

- `claude-review-core.yml`, a mirror of `github-action/claude-review-core.yml`
  (a reusable workflow has to live in `.github/workflows/` to be called);
- `claude-code-review.yml`, the manual wrapper exactly as the installer would
  write it for a CI workflow named `tests`;
- the `claude-review` job in `tests.yml`, the automatic snippet pasted in.

These tests pin each copy to its shipped source, so the repository cannot drift
away from what adopters get, and pin the wiring that makes the job run at all.

Lives in `docs_site/`, NOT `tests/`. `tests/` is on FRAMEWORK_PATHS and ships
into every derived instance, which never receives this repository's `.github/`,
so a test there reading these workflows raises FileNotFoundError and reds the
downstream build. See `test_workflow_module_gate.py` and `test_ci_coverage.py`
for that argument in full. The trade-off is the one `test_ci_coverage.py`
states: `docs-tests` does not run on pull requests, so a drift here is reported
on `main`. Mirror drift is still caught on the PR itself, by the
`build_review_core.py --check --mirror` step in the `tests` job, which
`ClaudeReviewJobTest.test_tests_job_checks_the_mirror` pins.

Needs PyYAML, so the `docs-tests` job installs it before running this module.

Run from the repo root:

    python -m unittest discover -s docs_site -p "test_workflow_claude_review.py"
"""

from __future__ import annotations

import re
import shlex
import sys
import unittest

from site_under_test import _REPO_ROOT

# Same mechanism and justification as test_workflow_module_gate.py: `scripts/`
# is a package and on FRAMEWORK_PATHS, and install_github_action is stdlib-only.
sys.path.insert(0, str(_REPO_ROOT))
from scripts import install_github_action  # noqa: E402

_WF = _REPO_ROOT / ".github" / "workflows"
_GA = _REPO_ROOT / "github-action"

_TESTS_YML = _WF / "tests.yml"
_LOCAL_CORE = _WF / "claude-review-core.yml"
_LOCAL_WRAPPER = _WF / "claude-code-review.yml"
_GA_CORE = _GA / "claude-review-core.yml"
_GA_WRAPPER = _GA / "claude-code-review.yml"
_GA_SNIPPET = _GA / "claude-review-automatic.snippet.yml"

_JOB = "claude-review"
_CORE_USES = "./.github/workflows/claude-review-core.yml"
_FORK_GUARD = "github.event.pull_request.head.repo.full_name == github.repository"

#: `yaml.safe_load` resolves the bare key `on` to the BOOLEAN True (YAML 1.1).
_ON = True

#: GitHub token permission levels, weakest first.
_LEVEL = {"none": 0, "read": 1, "write": 2}


def _load(path):
    import yaml

    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _needs(job: dict) -> list[str]:
    needs = job.get("needs", [])
    return [needs] if isinstance(needs, str) else list(needs)


def _excluded_review_names(wrapper_text: str) -> tuple[list[str], list[str]]:
    """Job names the wrapper's wait-for-ci drops: (exact, `<name> / ` prefix)."""
    exact = re.findall(r'\.name\s*!=\s*"([^"]+)"', wrapper_text)
    prefix = re.findall(r'startswith\("([^"]+) / "\)', wrapper_text)
    return exact, prefix


# --- a minimal evaluator for GitHub Actions `${{ }}` expressions --------------
#
# Enough of the language to evaluate a workflow's `concurrency:` block for a
# given event: literals, dotted context paths, `!`, `==`/`!=`, `&&`/`||` (which
# return an operand, as in GitHub), parentheses and `format()`. Anything else
# raises, so a construct it does not know fails the test instead of being
# silently misread.

_TOKEN = re.compile(
    r"\s*(?:(?P<op>\|\||&&|==|!=|!|\(|\)|,)"
    r"|'(?P<str>(?:[^']|'')*)'"
    r"|(?P<num>\d+)"
    r"|(?P<name>[A-Za-z_][A-Za-z0-9_-]*(?:\.[A-Za-z_][A-Za-z0-9_-]*)*))"
)


def _truthy(value) -> bool:
    return value not in (None, False, 0, "")


def _as_string(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


class _Expr:
    def __init__(self, text: str, context: dict):
        self.tokens = []
        pos = 0
        text = text.strip()
        while pos < len(text):
            m = _TOKEN.match(text, pos)
            if not m or m.end() == pos:
                raise AssertionError(f"cannot tokenise expression at {text[pos:]!r}")
            kind = m.lastgroup
            raw = m.group(kind)
            self.tokens.append((kind, raw.replace("''", "'") if kind == "str" else raw))
            pos = m.end()
        self.i = 0
        self.context = context

    def evaluate(self):
        value = self._or()
        if self.i != len(self.tokens):
            raise AssertionError(f"trailing tokens {self.tokens[self.i:]}")
        return value

    def _peek(self):
        return self.tokens[self.i] if self.i < len(self.tokens) else (None, None)

    def _take(self, raw=None):
        tok = self._peek()
        if tok[0] is None or (raw is not None and tok[1] != raw):
            raise AssertionError(f"expected {raw!r}, got {tok}")
        self.i += 1
        return tok

    def _or(self):
        value = self._and()
        while self._peek() == ("op", "||"):
            self._take()
            right = self._and()
            value = value if _truthy(value) else right
        return value

    def _and(self):
        value = self._unary()
        while self._peek() == ("op", "&&"):
            self._take()
            right = self._unary()
            value = right if _truthy(value) else value
        return value

    def _unary(self):
        if self._peek() == ("op", "!"):
            self._take()
            return not _truthy(self._unary())
        return self._compare()

    def _compare(self):
        left = self._primary()
        if self._peek() in (("op", "=="), ("op", "!=")):
            op = self._take()[1]
            right = self._primary()
            if isinstance(left, str) and isinstance(right, str):
                left, right = left.lower(), right.lower()  # GitHub ignores case
            return (left == right) if op == "==" else (left != right)
        return left

    def _primary(self):
        kind, raw = self._take()
        if (kind, raw) == ("op", "("):
            value = self._or()
            self._take(")")
            return value
        if kind == "str":
            return raw
        if kind == "num":
            return int(raw)
        if kind == "name":
            if raw in ("true", "false"):
                return raw == "true"
            if raw == "null":
                return None
            if self._peek() == ("op", "("):
                return self._call(raw)
            if raw.split(".", 1)[0] not in ("github",):
                raise AssertionError(f"unsupported context {raw!r}")
            return self.context.get(raw)
        raise AssertionError(f"unexpected token {raw!r}")

    def _call(self, func):
        self._take("(")
        args = [self._or()]
        while self._peek() == ("op", ","):
            self._take()
            args.append(self._or())
        self._take(")")
        if func != "format":
            raise AssertionError(f"unsupported function {func}()")
        out = args[0]
        for n, arg in enumerate(args[1:]):
            out = out.replace("{%d}" % n, _as_string(arg))
        return out


def _evaluate_field(value, context: dict):
    """Value of a workflow field for `context`: literal, or `${{ }}` template."""
    if not isinstance(value, str):
        return value
    whole = re.fullmatch(r"\s*\$\{\{((?:(?!\}\}).)*)\}\}\s*", value, re.S)
    if whole:
        return _Expr(whole.group(1), context).evaluate()
    return re.sub(
        r"\$\{\{(.*?)\}\}",
        lambda m: _as_string(_Expr(m.group(1), context).evaluate()),
        value,
    )


class ManualWrapperTest(unittest.TestCase):
    def test_wrapper_is_the_installer_output_for_the_tests_workflow(self):
        """Exactly what `install_github_action.py --ci-workflow-name tests` writes.

        The real `_subst` is called rather than re-implemented here, so a
        change to the installer's substitution is a change to this contract.
        """
        expected = install_github_action._subst(
            _GA_WRAPPER.read_text(encoding="utf-8"), "oauth", "tests"
        )
        self.assertEqual(_LOCAL_WRAPPER.read_text(encoding="utf-8"), expected)

    def test_wrapper_polls_the_workflow_this_repo_actually_names(self):
        """The wrapper polls CI by workflow `name:`; a mismatch polls forever."""
        name = _load(_TESTS_YML)["name"]
        self.assertEqual(name, "tests")
        self.assertIn(
            f'select(.name == "{name}")', _LOCAL_WRAPPER.read_text(encoding="utf-8")
        )


class CoreMirrorTest(unittest.TestCase):
    def test_mirror_is_byte_identical_to_the_shipped_core(self):
        self.assertEqual(
            _LOCAL_CORE.read_bytes(),
            _GA_CORE.read_bytes(),
            "run `python scripts/build_review_core.py --mirror "
            ".github/workflows/claude-review-core.yml` and commit",
        )


class ClaudeReviewJobTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.workflow = _load(_TESTS_YML)
        cls.jobs = cls.workflow["jobs"]
        cls.snippet = _load(_GA_SNIPPET)[_JOB]
        cls.core = _load(_GA_CORE)

    def setUp(self) -> None:
        self.assertIn(_JOB, self.jobs, f"tests.yml has no `{_JOB}` job")
        self.job = self.jobs[_JOB]

    def test_job_name_is_the_name_the_local_wrapper_excludes(self):
        """The manual wrapper judges CI minus this job (exact name and `<name> / *`).

        A mismatch makes a dead review block the very recovery path the
        wrapper exists for.
        """
        exact, prefix = _excluded_review_names(_LOCAL_WRAPPER.read_text(encoding="utf-8"))
        self.assertIn("name", self.job, f"`{_JOB}` has no `name:`")
        self.assertEqual(exact, [self.job["name"]], "exact-name exclusion")
        self.assertEqual(prefix, [self.job["name"]], "` / ` child-prefix exclusion")

    def test_job_calls_the_local_core(self):
        self.assertEqual(self.job.get("uses"), _CORE_USES)
        self.assertTrue((_REPO_ROOT / _CORE_USES).is_file())

    def test_if_permissions_and_secrets_match_the_shipped_snippet(self):
        """The job is the snippet pasted in; the snippet is what adopters get."""
        for key in ("if", "permissions", "secrets"):
            with self.subTest(key=key):
                self.assertIn(key, self.snippet, f"snippet has no `{key}`")
                self.assertEqual(self.job.get(key), self.snippet[key])

    def test_snippet_inputs_are_all_passed(self):
        with_ = self.job.get("with") or {}
        for name, value in (self.snippet.get("with") or {}).items():
            with self.subTest(input=name):
                self.assertEqual(with_.get(name), value)

    def test_required_core_inputs_and_secrets_are_passed(self):
        call = self.core[_ON]["workflow_call"]
        with_ = self.job.get("with") or {}
        secrets = self.job.get("secrets") or {}
        for name, spec in (call.get("inputs") or {}).items():
            if (spec or {}).get("required"):
                with self.subTest(input=name):
                    self.assertIn(name, with_)
        for name, spec in (call.get("secrets") or {}).items():
            if (spec or {}).get("required"):
                with self.subTest(secret=name):
                    self.assertIn(name, secrets)

    def test_every_needed_job_runs_on_pull_request(self):
        """A `needs:` job whose dependency is skipped is itself skipped.

        In this workflow every job-level `if:` restricts a job to main, cron or
        dispatch, so a needed job carrying one would skip every review.
        """
        needs = _needs(self.job)
        self.assertTrue(needs, "the review must wait for CI")
        for name in needs:
            with self.subTest(needs=name):
                self.assertIn(name, self.jobs, f"`needs` names unknown job {name!r}")
                self.assertNotIn(
                    "if",
                    self.jobs[name],
                    f"`{name}` has a job-level `if:`; needing it would skip the review",
                )

    def test_needs_every_job_that_runs_on_pull_request(self):
        """The review starts only after all of CI is green, per the snippet."""
        pr_jobs = {n for n, j in self.jobs.items() if n != _JOB and "if" not in j}
        self.assertTrue(pr_jobs)
        self.assertLessEqual(pr_jobs, set(_needs(self.job)))

    def test_caller_permissions_cover_every_core_job(self):
        """A called job cannot hold more than its caller grants."""
        caller = self.job.get("permissions") or {}
        blocks = [("<workflow>", self.core.get("permissions"))] + [
            (name, job.get("permissions")) for name, job in self.core["jobs"].items()
        ]
        checked = 0
        for where, perms in blocks:
            if not perms:
                continue
            self.assertIsInstance(perms, dict, f"core {where}: non-mapping permissions")
            for scope, level in perms.items():
                checked += 1
                with self.subTest(job=where, scope=scope):
                    self.assertGreaterEqual(
                        _LEVEL[caller.get(scope, "none")],
                        _LEVEL[level],
                        f"core job `{where}` asks for {scope}: {level}; the caller "
                        f"grants {caller.get(scope, 'none')}",
                    )
        self.assertGreater(checked, 0, "no permissions found in the core at all")

    def test_fork_prs_are_skipped(self):
        terms = [t.strip() for t in self.job["if"].split("&&")]
        self.assertIn(_FORK_GUARD, terms)
        self.assertNotIn("||", self.job["if"])

    def test_pull_request_types_include_ready_for_review(self):
        """The job skips drafts, so marking one ready must re-trigger the run."""
        pull_request = self.workflow[_ON]["pull_request"]
        self.assertIsNotNone(pull_request, "`pull_request:` names no `types`")
        types = pull_request.get("types") or []
        self.assertIn("ready_for_review", types)
        # Naming `types` replaces the default set, so the defaults stay listed.
        for required in ("opened", "synchronize", "reopened"):
            with self.subTest(type=required):
                self.assertIn(required, types)

    def test_tests_job_checks_the_mirror(self):
        """The PR-time drift gate for the mirror (docs-tests is post-merge only)."""
        self.assertNotIn("if", self.jobs["tests"], "the gate must run on PRs")
        commands = [
            shlex.split(line)
            for step in self.jobs["tests"]["steps"]
            for line in str(step.get("run", "")).splitlines()
            if "build_review_core.py" in line
        ]
        wanted = [
            "python",
            "scripts/build_review_core.py",
            "--check",
            "--mirror",
            ".github/workflows/claude-review-core.yml",
        ]
        self.assertIn(wanted, commands)


def _event(name: str, run_id: str, pr: int | None = None) -> dict:
    context = {
        "github.workflow": "tests",
        "github.event_name": name,
        "github.run_id": run_id,
    }
    if pr is not None:
        context["github.event.pull_request.number"] = pr
    return context


class ConcurrencyTest(unittest.TestCase):
    """tests.yml's workflow-level `concurrency:`, evaluated per event.

    The core has no concurrency of its own; the caller must cancel a
    superseded PR run, review included. Runs that are not for a PR must never
    be cancelled or cancel each other, so main keeps one full run per commit.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.block = _load(_TESTS_YML).get("concurrency")

    def setUp(self) -> None:
        self.assertIsInstance(self.block, dict, "tests.yml has no workflow-level `concurrency:` block")
        self.assertIn("group", self.block)
        self.assertIn("cancel-in-progress", self.block)

    def group(self, context: dict) -> str:
        value = _evaluate_field(self.block["group"], context)
        self.assertIsInstance(value, str)
        self.assertTrue(value, "empty concurrency group")
        return value

    def cancels(self, context: dict) -> bool:
        return _truthy(_evaluate_field(self.block["cancel-in-progress"], context))

    def test_runs_for_the_same_pr_share_a_group(self):
        self.assertEqual(
            self.group(_event("pull_request", "1001", pr=5)),
            self.group(_event("pull_request", "1002", pr=5)),
        )

    def test_runs_for_different_prs_do_not_share_a_group(self):
        self.assertNotEqual(
            self.group(_event("pull_request", "1001", pr=5)),
            self.group(_event("pull_request", "1001", pr=6)),
        )

    def test_non_pr_runs_each_get_their_own_group(self):
        for name in ("push", "schedule", "workflow_dispatch"):
            with self.subTest(event=name):
                self.assertNotEqual(
                    self.group(_event(name, "1001")), self.group(_event(name, "1002"))
                )

    def test_non_pr_runs_never_share_a_group_with_a_pr(self):
        """A push whose run id equals a PR number must not land in that PR's group."""
        pr_groups = {self.group(_event("pull_request", str(n), pr=n)) for n in (5, 1001)}
        for name in ("push", "schedule", "workflow_dispatch"):
            for run_id in ("5", "1001"):
                with self.subTest(event=name, run_id=run_id):
                    self.assertNotIn(self.group(_event(name, run_id)), pr_groups)

    def test_cancel_in_progress_only_for_pull_request(self):
        self.assertTrue(self.cancels(_event("pull_request", "1001", pr=5)))
        for name in ("push", "schedule", "workflow_dispatch"):
            with self.subTest(event=name):
                self.assertFalse(self.cancels(_event(name, "1001")))


if __name__ == "__main__":
    unittest.main()
