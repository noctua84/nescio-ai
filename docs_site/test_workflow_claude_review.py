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


if __name__ == "__main__":
    unittest.main()
