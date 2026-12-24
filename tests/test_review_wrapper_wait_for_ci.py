"""Behaviour tests for the manual review wrapper's `wait-for-ci` gate.

`github-action/claude-code-review.yml` is the shipped `workflow_dispatch`
wrapper. Its `wait-for-ci` job must decide from the CI run's NON-REVIEW jobs,
never from the run's overall `conclusion`: the automatic review job lives
inside that same CI run, so a review that died fails the run, and recovering
from exactly that is what the wrapper is for. The contract:

* Jobs come from `actions/runs/<id>/jobs` (all pages). A job is a review job,
  and is ignored, when its name is exactly the automatic job's `name:` from
  `claude-review-automatic.snippet.yml` or starts with that name plus ` / `
  (the reusable workflow's children, e.g. `Claude Code Review / review`).
* While no non-review job exists yet, or any is not `completed`, it waits.
* Once all are completed it proceeds (exit 0) iff every conclusion is
  `success` or `skipped`; otherwise it exits 1 naming each failed job.

The step's `run:` script is taken from the parsed YAML, its two `${{ }}`
expressions are rendered, and the whole script is executed with bash against
the fake `gh` from _review_step_harness.py plus fake `sleep`/`date` (a fake
clock that only `sleep` advances). Running the whole step rather than the jq
filters pulled out of it is deliberate: the decision is spread across a
`gh --jq` filter piped into `jq -s` and three more jq calls glued by shell
tests, so extracting filters would re-implement the glue in Python and test
that instead. Executing the step keeps the test independent of how the
script is split into jq programs.

Review-job names in the fixtures are derived from the snippet, so renaming the
snippet's job without updating the wrapper fails these tests.

The behaviour tests are skipped unless `bash` and `jq` are on PATH;
`ExcludedNameTest` runs everywhere.
"""
import json
import re
import sys
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _review_step_harness import StepHarness, jq_writes_crlf  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
GA = ROOT / "github-action"
WRAPPER = GA / "claude-code-review.yml"
SNIPPET = GA / "claude-review-automatic.snippet.yml"

REPO = "acme/widget"
PR = "7"
HEAD = "0123abcd"
RUN_ID = 4242
#: The CI workflow name the SHIPPED wrapper polls (the installer substitutes it).
CI_NAME = "CI"

PULL = f"repos/{REPO}/pulls/{PR}"
RUNS = f"repos/{REPO}/actions/runs?head_sha={HEAD}&per_page=20"
JOBS = f"repos/{REPO}/actions/runs/{RUN_ID}/jobs?filter=latest&per_page=100"

EXPRESSIONS = {
    "github.repository": REPO,
    "github.event.inputs.pr_number": PR,
}

FAKE_SLEEP = r"""#!/usr/bin/env bash
# Fake sleep: never sleeps. Counts calls and advances the fake clock by
# FAKE_SLEEP_ADVANCE seconds (default: the requested duration). After the
# n-th call, any files staged in $D/after-sleep/<n>/ replace gh responses.
set -eu
D="$FAKE_GH_DIR"
n=$(( $(cat "$D/sleeps" 2>/dev/null || echo 0) + 1 ))
echo "$n" > "$D/sleeps"
clock=$(cat "$D/clock" 2>/dev/null || echo 0)
echo $(( clock + ${FAKE_SLEEP_ADVANCE:-${1:-0}} )) > "$D/clock"
if [ -d "$D/after-sleep/$n" ]; then
  cp "$D/after-sleep/$n/"* "$D/responses/"
fi
"""

FAKE_DATE = r"""#!/usr/bin/env bash
# Fake date: only `date +%s`, reading the clock the fake sleep advances.
set -eu
if [ "${1:-}" != "+%s" ]; then echo "fake-date: unsupported $*" >&2; exit 2; fi
echo $(( 1700000000 + $(cat "$FAKE_GH_DIR/clock" 2>/dev/null || echo 0) ))
"""


def _load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def review_job_name():
    """`name:` of the automatic review job adopters paste into CI."""
    return _load(SNIPPET)["claude-review"]["name"]


def wait_step_script():
    """Raw `run:` text of the wrapper's single wait-for-ci step."""
    steps = _load(WRAPPER)["jobs"]["wait-for-ci"]["steps"]
    runs = [s["run"] for s in steps if "run" in s]
    if len(runs) != 1:
        raise AssertionError(f"wait-for-ci has {len(runs)} run steps, expected 1")
    return runs[0].replace("\r\n", "\n")


def render(script):
    def sub(match):
        key = match.group(1).strip()
        if key not in EXPRESSIONS:
            raise AssertionError(f"unexpected expression ${{{{ {key} }}}} in wait-for-ci")
        return EXPRESSIONS[key]

    return re.sub(r"\$\{\{(.*?)\}\}", sub, script)


REVIEW = review_job_name()


def job(name, conclusion="success", status="completed"):
    return {
        "name": name,
        "status": status,
        "conclusion": conclusion if status == "completed" else None,
    }


def review_jobs(review="failure", caller="failure"):
    """The automatic job as GitHub lists it: caller plus reusable children."""
    return [
        job(REVIEW, caller),
        job(f"{REVIEW} / review", review),
        job(f"{REVIEW} / publish", "skipped"),
        job(f"{REVIEW} / merge-gate", "skipped"),
    ]


class ExcludedNameTest(unittest.TestCase):
    """The name the wrapper drops must be the snippet's job name, both forms."""

    def test_exact_and_prefix_exclusions_name_the_snippet_job(self):
        script = wait_step_script()
        exact = re.findall(r'\.name\s*!=\s*"([^"]+)"', script)
        prefix = re.findall(r'startswith\("([^"]+) / "\)', script)
        self.assertEqual(exact, [REVIEW], "exact-name exclusion")
        self.assertEqual(prefix, [REVIEW], "` / ` child-prefix exclusion")


class WaitForCiTest(StepHarness):
    @classmethod
    def setUpClass(cls):
        # Replaces StepHarness.setUpClass, which loads a scripts/*.sh file;
        # this step's script lives inline in the wrapper YAML instead.
        cls.script_text = render(wait_step_script())
        cls.crlf_jq = jq_writes_crlf()

    def setUp(self):
        super().setUp()
        self._write_exec(self.bin / "sleep", FAKE_SLEEP)
        self._write_exec(self.bin / "date", FAKE_DATE)
        self.respond(PULL, {"head": {"sha": HEAD}})

    # -- fixtures ---------------------------------------------------------------

    def ci_run(self, conclusion="failure", status="completed"):
        self.respond(RUNS, {"workflow_runs": [{
            "id": RUN_ID, "name": CI_NAME, "status": status,
            "conclusion": conclusion if status == "completed" else None,
        }]})

    def jobs(self, *pages):
        """Serve the run's jobs; each argument is one page's job list."""
        self.respond_pages(JOBS, [{"total_count": sum(map(len, pages)), "jobs": list(p)}
                                  for p in pages])

    def jobs_after_sleep(self, n, jobs):
        """From the n-th sleep on, the run's jobs are `jobs` (one page)."""
        staged = self.fake / "after-sleep" / str(n)
        staged.mkdir(parents=True)
        name = self._response_base(JOBS).name + ".1.json"
        (staged / name).write_text(json.dumps({"total_count": len(jobs), "jobs": jobs}),
                                   encoding="utf-8", newline="\n")

    def sleeps(self):
        f = self.fake / "sleeps"
        return int(f.read_text(encoding="utf-8").strip()) if f.exists() else 0

    def run_gate(self, **env):
        proc = self.run_step(env)
        self.assertIn(("GET", JOBS), [(c["method"], c["endpoint"]) for c in self.calls()],
                      "the gate must list the run's jobs")
        return proc

    def assertProceeds(self, proc, sleeps=0):
        self.assertExit(proc, 0)
        self.assertIn("proceeding", self.output)
        self.assertEqual(self.sleeps(), sleeps, self.output)

    def assertRefuses(self, proc, *failed):
        self.assertExit(proc, 1)
        self.assertNotIn("Timed out", self.output)
        self.assertNotIn("proceeding", self.output)
        self.assertEqual(self.sleeps(), 0, "a red CI must be refused at once, not waited on")
        for name in failed:
            self.assertRegex(self.output, rf"(?m)^\s+{re.escape(name)}: \w+$")

    def assertTimesOut(self, proc):
        self.assertExit(proc, 1)
        self.assertIn("Timed out", self.output)
        self.assertNotIn("proceeding", self.output)
        self.assertGreater(self.sleeps(), 0)

    # -- the run's own conclusion is NOT the verdict ----------------------------

    def test_only_the_review_failed_proceeds_despite_a_failed_run(self):
        self.ci_run("failure")
        self.jobs([job("tests"), job("lint"), job("lockfile"), *review_jobs()])
        self.assertProceeds(self.run_gate())

    def test_skipped_review_caller_with_green_jobs_proceeds(self):
        self.ci_run("success")
        self.jobs([job("tests"), job("lint"), job(REVIEW, "skipped")])
        self.assertProceeds(self.run_gate())

    def test_a_failed_real_job_refuses_even_when_the_run_reports_success(self):
        self.ci_run("success")
        self.jobs([job("tests"), job("integration-suite", "failure"), job(REVIEW, "skipped")])
        self.assertRefuses(self.run_gate(), "integration-suite")

    # -- non-review job outcomes -------------------------------------------------

    def test_failed_real_job_is_named_and_review_jobs_are_not(self):
        self.ci_run("failure")
        self.jobs([job("tests"), job("integration-suite", "failure"), *review_jobs()])
        proc = self.run_gate()
        self.assertRefuses(proc, "integration-suite")
        self.assertNotIn(f"{REVIEW} / review:", self.output)
        self.assertNotRegex(self.output, rf"(?m)^\s+{re.escape(REVIEW)}: ")

    def test_every_failed_real_job_is_named(self):
        self.ci_run("failure")
        self.jobs([job("tests", "cancelled"), job("lint", "timed_out"), job("lockfile")])
        self.assertRefuses(self.run_gate(), "tests", "lint")
        self.assertNotRegex(self.output, r"(?m)^\s+lockfile: ")

    def test_skipped_real_job_counts_as_ok(self):
        self.ci_run("success")
        self.jobs([job("tests"), job("roadmap", "skipped"), job("docs-tests", "skipped")])
        self.assertProceeds(self.run_gate())

    def test_jobs_on_a_later_page_are_judged(self):
        self.ci_run("failure")
        self.jobs([job("tests"), *review_jobs()], [job("integration-suite", "failure")])
        self.assertRefuses(self.run_gate(), "integration-suite")

    def test_a_name_merely_containing_the_review_name_is_not_excluded(self):
        self.ci_run("failure")
        self.jobs([job("tests"), job(f"{REVIEW} lint", "failure"), job(REVIEW, "skipped")])
        self.assertRefuses(self.run_gate(), f"{REVIEW} lint")

    # -- waiting -----------------------------------------------------------------

    def test_in_progress_real_job_waits_then_proceeds_when_green(self):
        self.ci_run(status="in_progress")
        self.jobs([job("tests"), job("lint", status="in_progress"), *review_jobs()])
        self.jobs_after_sleep(1, [job("tests"), job("lint"), *review_jobs()])
        self.assertProceeds(self.run_gate(), sleeps=1)

    def test_in_progress_real_job_waits_then_refuses_when_red(self):
        self.ci_run(status="in_progress")
        self.jobs([job("tests"), job("lint", status="queued")])
        self.jobs_after_sleep(1, [job("tests"), job("lint", "failure")])
        proc = self.run_gate()
        self.assertExit(proc, 1)
        self.assertNotIn("Timed out", self.output)
        self.assertEqual(self.sleeps(), 1)
        self.assertRegex(self.output, r"(?m)^\s+lint: failure$")

    def test_in_progress_real_job_never_finishing_times_out(self):
        self.ci_run(status="in_progress")
        self.jobs([job("tests"), job("lint", status="in_progress"), *review_jobs()])
        self.assertTimesOut(self.run_gate(FAKE_SLEEP_ADVANCE="600"))

    def test_only_review_jobs_is_not_a_vacuous_pass(self):
        self.ci_run("failure")
        self.jobs(review_jobs())
        self.jobs_after_sleep(1, [job("tests"), job("lint"), *review_jobs()])
        self.assertProceeds(self.run_gate(), sleeps=1)

    def test_only_review_jobs_forever_times_out(self):
        self.ci_run("failure")
        self.jobs(review_jobs())
        self.assertTimesOut(self.run_gate(FAKE_SLEEP_ADVANCE="600"))

    def test_no_jobs_listed_yet_waits(self):
        self.ci_run(status="queued")
        self.jobs([])
        self.jobs_after_sleep(1, [job("tests")])
        self.assertProceeds(self.run_gate(), sleeps=1)


if __name__ == "__main__":
    unittest.main()
