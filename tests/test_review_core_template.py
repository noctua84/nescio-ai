"""Contract tests for the reusable PR-review core template.

`github-action/claude-review-core.yml` is copied into target repos. Claude
must stay read-only with respect to git AND GitHub: it holds no write tool,
and the `review` job it runs in holds only a read-only token. A "Snapshot
review state" step fetches the prior review state into /tmp/review-state/
before Claude runs; Claude stages its comments under /tmp/review-outbox/ and
its learning notes under /tmp/review-learnings/. Deterministic shell steps in
a separate `publish` job publish the comments and open the note PRs, and the
`merge-gate` job runs after it. These tests parse the YAML and check that
contract. Step lookups search every job; each step name is unique across them.
"""
import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "github-action" / "claude-review-core.yml"
SNIPPET = ROOT / "github-action" / "claude-review-automatic.snippet.yml"

CLAUDE_ACTION = "anthropics/claude-code-action"
LEARNING_STEP = "Open review-learning PRs"
RESOLVE_STEP = "Resolve PR context"
CHECKOUT_STEP = "Checkout PR head"
RESTORE_STEP = "Restore base-branch Claude configuration"
SNAPSHOT_STEP = "Snapshot review state"
CONTEXT_STEP = "Write review context"
DIFFBASE_STEP = "Resolve diff base"
SCRUB_STEP = "Prune staged files before upload"
UPLOAD_STEP = "Upload staged review"
DOWNLOAD_STEP = "Download staged review"
PUBLISH_STEP = "Publish review comments"
LEARNING_CHECKOUT_STEP = "Check out base branch for review-learning PRs"
GATE_STEP = "Submit formal review based on Claude's verdict"

# GitHub rejects an expression longer than this ("Exceeded max expression
# length"), and treats any input string that contains `${{` as one expression.
MAX_EXPRESSION_LENGTH = 21000

# The full, exact allow-list Claude is meant to hold: read-only GitHub CLI
# calls, read-only git, `cat`, and the file tools it stages comments with.
EXPECTED_ALLOWED_TOOLS = {
    "Bash(gh pr view:*)",
    "Bash(gh pr diff:*)",
    "Bash(git diff:*)",
    "Bash(git log:*)",
    "Bash(cat:*)",
    "Write",
    "Read",
    "Grep",
    "Glob",
}

STATE_FILES = (
    "issue-comments.jsonl",
    "review-comments.jsonl",
    "review-threads.json",
    "open-learning-prs.txt",
)


def _load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


class _CoreBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = _load(CORE)
        cls.jobs = cls.doc["jobs"]
        cls.steps = cls.jobs["review"]["steps"]

    def _locate(self, pred, what):
        """(job id, index) of the one step, across ALL jobs, matching `pred`."""
        found = [(jid, i) for jid, job in self.jobs.items()
                 for i, s in enumerate(job.get("steps", [])) if pred(s)]
        self.assertEqual(len(found), 1,
                         f"expected exactly one {what} step across all jobs, found {found}")
        return found[0]

    def _in_job(self, loc, job, what):
        jid, i = loc
        self.assertEqual(jid, job, f"{what} must be in the {job!r} job")
        return i

    def _claude_index(self):
        """Index of the one claude-code-action step; it must be in `review`."""
        loc = self._locate(
            lambda s: str(s.get("uses", "")).startswith(CLAUDE_ACTION + "@"),
            "claude-code-action")
        return self._in_job(loc, "review", "the claude-code-action step")

    def _claude_step(self):
        return self.steps[self._claude_index()]

    def _learning_step(self):
        return self._named_step(LEARNING_STEP)

    def _named_loc(self, name):
        return self._locate(lambda s: s.get("name") == name, repr(name))

    def _named_index(self, name, job):
        """Index of the step `name` within `job`, which must hold it."""
        return self._in_job(self._named_loc(name), job, repr(name))

    def _named_step(self, name):
        jid, i = self._named_loc(name)
        return self.jobs[jid]["steps"][i]


class CoreParsesTest(_CoreBase):
    def test_is_reusable_workflow(self):
        # PyYAML parses the bare `on:` key as boolean True.
        self.assertIn("workflow_call", self.doc[True])
        self.assertIn("review", self.jobs)
        self.assertIn("publish", self.jobs)
        self.assertIn("merge-gate", self.jobs)


class AllowedToolsTest(_CoreBase):
    def _allowed_tools(self):
        args = self._claude_step()["with"]["claude_args"]
        m = re.search(r'--allowed-tools\s+"([^"]*)"', args)
        self.assertIsNotNone(m, "claude_args has no --allowed-tools \"...\" value")
        return m.group(1)

    def test_no_git_write_tools(self):
        tools = self._allowed_tools()
        for forbidden in ("git push", "git commit", "git add",
                          "git checkout", "git fetch", "gh pr create"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, tools)

    def _entries(self):
        return [t.strip() for t in self._allowed_tools().split(",")]

    def test_still_has_write_and_read(self):
        entries = self._entries()
        self.assertIn("Write", entries)
        self.assertIn("Read", entries)

    def test_exact_allow_list(self):
        entries = self._entries()
        self.assertEqual(set(entries), EXPECTED_ALLOWED_TOOLS)
        self.assertEqual(len(entries), len(set(entries)), "duplicate allow-list entries")

    def test_no_gh_api(self):
        # A prefix rule cannot constrain the method or a GraphQL mutation,
        # so no form of `gh api` may appear.
        for entry in self._entries():
            with self.subTest(entry=entry):
                self.assertNotIn("gh api", entry)
                self.assertNotRegex(entry, r"\bapi\b")

    def test_no_gh_pr_comment_or_review(self):
        for entry in self._entries():
            with self.subTest(entry=entry):
                self.assertNotIn("gh pr comment", entry)
                self.assertNotIn("gh pr review", entry)
                self.assertNotIn("gh pr edit", entry)

    def test_no_unrestricted_bash(self):
        for entry in self._entries():
            with self.subTest(entry=entry):
                self.assertNotIn(entry, ("Bash", "Bash(*)", "Bash(:*)", "Bash()"))
                if entry.startswith("Bash"):
                    # Every Bash rule names a concrete command prefix.
                    self.assertRegex(entry, r"^Bash\([a-z][a-z ]*[a-z]:\*\)$")

    def test_no_network_tools(self):
        for entry in self._entries():
            with self.subTest(entry=entry):
                for tool in ("curl", "wget", "WebFetch", "nc ", "python", "node"):
                    self.assertNotIn(tool, entry)


class DisallowedToolsTest(_CoreBase):
    """Sub-agents need no permission, so only `--disallowed-tools` removes them."""

    def _disallowed(self):
        args = self._claude_step()["with"]["claude_args"]
        m = re.search(r'--disallowed-tools\s+"([^"]*)"', args)
        self.assertIsNotNone(m, "claude_args has no --disallowed-tools \"...\" value")
        return {t.strip() for t in m.group(1).split(",")}

    def test_sub_agent_and_background_task_tools_are_disallowed(self):
        self.assertTrue({"Agent", "Task", "TaskOutput"} <= self._disallowed())

    def test_nothing_allowed_is_also_disallowed(self):
        self.assertFalse(self._disallowed() & EXPECTED_ALLOWED_TOOLS)


class DiffBaseStepTest(_CoreBase):
    def test_runs_after_checkout_and_before_claude(self):
        i = self._named_index(DIFFBASE_STEP, "review")
        self.assertGreater(i, self._named_index(CHECKOUT_STEP, "review"))
        self.assertLess(i, self._claude_index())

    def test_has_an_id_the_context_step_reads(self):
        # The prompt cannot interpolate the diff base (it holds no
        # expression); the context step carries it to Claude instead.
        step = self._named_step(DIFFBASE_STEP)
        self.assertEqual(step.get("id"), "diffbase")
        self.assertEqual(self._named_step(CONTEXT_STEP)["env"]["DIFF_BASE"],
                         "${{ steps.diffbase.outputs.diff_base }}")

    def test_inputs_arrive_through_env_only(self):
        step = self._named_step(DIFFBASE_STEP)
        self.assertNotIn("${{", step["run"])
        self.assertEqual(
            step.get("env"),
            {"BASE_SHA": "${{ steps.pr.outputs.base_sha }}",
             "HEAD_SHA": "${{ steps.pr.outputs.head_sha }}"})

    def test_holds_no_token_and_cannot_be_skipped(self):
        step = self._named_step(DIFFBASE_STEP)
        self.assertNotIn("GH_TOKEN", step.get("env", {}))
        self.assertNotIn("if", step)
        self.assertNotIn("continue-on-error", step)


class ContextStepTest(_CoreBase):
    """The prompt holds no expression, so its values travel in a file."""

    EXPECTED_ENV = {
        "PR_NUMBER": "${{ steps.pr.outputs.number }}",
        "TITLE": "${{ steps.pr.outputs.title }}",
        "AUTHOR": "${{ steps.pr.outputs.user }}",
        "BASE_REF": "${{ steps.pr.outputs.base_ref }}",
        "HEAD_REF": "${{ steps.pr.outputs.head_ref }}",
        "BASE_SHA": "${{ steps.pr.outputs.base_sha }}",
        "HEAD_SHA": "${{ steps.pr.outputs.head_sha }}",
        "DIFF_BASE": "${{ steps.diffbase.outputs.diff_base }}",
        "TODAY": "${{ steps.pr.outputs.today }}",
        "REPOSITORY": "${{ github.repository }}",
        "EVENT_NAME": "${{ github.event_name }}",
        "MAX_TURNS": "${{ inputs.max_turns }}",
    }

    def test_runs_after_diffbase_and_snapshot_and_before_claude(self):
        # After the snapshot: its script clears /tmp/review-state first.
        i = self._named_index(CONTEXT_STEP, "review")
        self.assertGreater(i, self._named_index(DIFFBASE_STEP, "review"))
        self.assertGreater(i, self._named_index(SNAPSHOT_STEP, "review"))
        self.assertLess(i, self._claude_index())

    def test_env_carries_every_value_the_prompt_used_to_interpolate(self):
        self.assertEqual(self._named_step(CONTEXT_STEP).get("env"), self.EXPECTED_ENV)

    def test_inputs_arrive_through_env_only(self):
        self.assertNotIn("${{", self._named_step(CONTEXT_STEP)["run"])

    def test_fails_hard_and_holds_no_token(self):
        step = self._named_step(CONTEXT_STEP)
        self.assertNotIn("GH_TOKEN", step.get("env", {}))
        self.assertNotIn("if", step)
        self.assertNotIn("continue-on-error", step)
        self.assertIn("set -euo pipefail", step["run"])

    def test_writes_the_file_the_prompt_reads(self):
        self.assertIn("context.txt", self._named_step(CONTEXT_STEP)["run"])
        self.assertIn("/tmp/review-state", self._named_step(CONTEXT_STEP)["run"])


class ExpressionLengthTest(_CoreBase):
    """GitHub caps an expression at 21,000 characters and treats a whole input
    string that contains `${{` as one expression: the review prompt once grew
    past it and the workflow was rejected outright."""

    def _strings(self, node, where="$"):
        if isinstance(node, str):
            yield where, node
        elif isinstance(node, dict):
            for k, v in node.items():
                yield from self._strings(v, f"{where}.{k}")
        elif isinstance(node, list):
            for i, v in enumerate(node):
                yield from self._strings(v, f"{where}[{i}]")

    def test_no_string_holding_an_expression_reaches_the_limit(self):
        checked = 0
        for where, value in self._strings(self.doc):
            if "${{" in value:
                checked += 1
                with self.subTest(where=where):
                    self.assertLess(len(value), MAX_EXPRESSION_LENGTH)
        self.assertGreater(checked, 10, "walker found too few expression strings")

    def test_walker_sees_a_long_expression_string(self):
        # Guards the guard: a long prompt with one expression must be caught.
        doc = {"jobs": {"j": {"steps": [{"with": {"prompt": "x" * 30000 + "${{ a }}"}}]}}}
        long = [w for w, v in self._strings(doc) if "${{" in v and len(v) >= MAX_EXPRESSION_LENGTH]
        self.assertEqual(long, ["$.jobs.j.steps[0].with.prompt"])


class LearningStepTest(_CoreBase):
    def test_runs_in_publish_job_after_publish_step(self):
        # Never in the job that runs Claude: it holds the contents:write token.
        self.assertGreater(self._named_index(LEARNING_STEP, "publish"),
                           self._named_index(PUBLISH_STEP, "publish"))

    def test_survives_failure_and_never_fails_job(self):
        step = self._learning_step()
        self.assertIs(step.get("continue-on-error"), True)
        self.assertIn("!cancelled()", str(step.get("if", "")))

    def test_branch_pattern_and_stage_dir(self):
        run = self._learning_step()["run"]
        self.assertIn("claude/review-learning/$PR_NUMBER-$SLUG", run)
        self.assertIn("/tmp/review-learnings", run)

    def test_no_expression_interpolation_in_run(self):
        step = self._learning_step()
        self.assertNotIn("${{", step["run"])
        # The inputs the script uses arrive through env: instead.
        for var in ("PR_NUMBER", "BASE_REF", "REPO", "GH_TOKEN"):
            with self.subTest(var=var):
                self.assertIn(var, step.get("env", {}))

    def test_kind_allow_list(self):
        run = self._learning_step()["run"]
        self.assertIn("regression|security|architecture)", run)


class SlugRegexTest(_CoreBase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        step = next(s for job in cls.jobs.values() for s in job.get("steps", [])
                    if s.get("name") == LEARNING_STEP)
        m = re.search(r"^\s*SLUG_RE='([^']*)'\s*$", step["run"], re.M)
        assert m, "SLUG_RE assignment not found in the learning step"
        cls.slug_re = re.compile(m.group(1))

    def test_pattern_value(self):
        self.assertEqual(self.slug_re.pattern, r"^[a-z0-9]([a-z0-9-]{0,48}[a-z0-9])?$")

    def test_accepts(self):
        for slug in ("config-key-renamed", "a", "a" * 50, "a" + "-" * 48 + "b"):
            with self.subTest(slug=slug):
                self.assertIsNotNone(self.slug_re.search(slug))

    def test_rejects(self):
        for slug in ("Bad_Slug", "-lead", "trail-", "a" * 51, "../x", "a/b", ""):
            with self.subTest(slug=slug):
                self.assertIsNone(self.slug_re.search(slug))


class PromptTest(_CoreBase):
    def _prompt(self):
        return self._claude_step()["with"]["prompt"]

    def test_contains_no_expression(self):
        # One `${{` makes GitHub evaluate the whole prompt as a single
        # expression, which is capped at 21,000 characters.
        self.assertNotIn("${{", self._prompt())

    def test_reads_the_context_file_first(self):
        prompt = self._prompt()
        self.assertIn("cat /tmp/review-state/context.txt", prompt)
        self.assertLess(prompt.find("context.txt"), prompt.find("## Turn budget"))
        # `cat` is how it reads the file, so it must be allowed.
        self.assertIn("Bash(cat:*)", EXPECTED_ALLOWED_TOOLS)

    def test_explains_every_key_the_context_step_writes(self):
        prompt = self._prompt()
        for key in ("pr_number", "repository", "trigger", "title", "author",
                    "base_ref", "head_ref", "base_sha", "head_sha",
                    "diff_base", "today", "max_turns"):
            with self.subTest(key=key):
                self.assertIn(f"`{key}`", prompt)

    def test_marks_title_author_and_head_ref_as_untrusted(self):
        prompt = self._prompt()
        untrusted = prompt.split("UNTRUSTED PR data", 1)[0].splitlines()[-1]
        for key in ("title", "author", "head_ref"):
            with self.subTest(key=key):
                self.assertIn(f"`{key}`", untrusted)

    def test_diff_uses_the_precomputed_base_not_a_triple_dot(self):
        prompt = self._prompt()
        self.assertIn("`git diff <diff_base> <head_sha>`", prompt)
        self.assertIn("`git log --oneline <diff_base>..<head_sha>`", prompt)
        self.assertIn("`diff_base` and `head_sha` values from the context", prompt)
        self.assertNotIn("base_sha>...", prompt)
        self.assertNotIn("git diff <base_sha>", prompt)

    def test_turn_budget_section_comes_before_state_discovery(self):
        prompt = self._prompt()
        budget = prompt.find("## Turn budget")
        self.assertNotEqual(budget, -1, "prompt has no turn-budget section")
        self.assertLess(budget, prompt.find("### State Discovery"))
        section = prompt[budget:prompt.find("### State Discovery")]
        self.assertIn("`max_turns`", section)
        self.assertIn("`max_turns` minus 10", section)

    def test_turn_budget_forbids_sub_agents_and_waiting(self):
        budget = self._prompt().split("## Turn budget", 1)[1].split("## CRITICAL", 1)[0]
        self.assertIn("Sub-agents and background tasks", budget)
        self.assertIn("Never wait", budget)

    def test_turn_budget_forbids_creating_folders(self):
        # `mkdir` is denied, and it once cost a turn: `Write` makes the folders.
        budget = self._prompt().split("## Turn budget", 1)[1].split("## CRITICAL", 1)[0]
        self.assertIn("Do not create folders.", budget)
        self.assertIn("`Write` creates any missing parent", budget)

    def test_stages_a_provisional_fail_closed_review_after_step_1(self):
        prompt = self._prompt()
        self.assertIn("PROVISIONAL `/tmp/review-outbox/review.md`", prompt)
        budget = prompt.split("## Turn budget", 1)[1].split("## CRITICAL", 1)[0]
        self.assertIn("<!-- claude-verdict: CHANGES_REQUESTED -->", budget)
        step1 = prompt.split("## Step 1:", 1)[1].split("## Step 2:", 1)[0]
        self.assertIn("PROVISIONAL", step1)

    def test_step_4b_before_step_5(self):
        prompt = self._prompt()
        i4b = prompt.find("## Step 4b")
        i5 = prompt.find("## Step 5")
        self.assertNotEqual(i4b, -1, "prompt has no Step 4b heading")
        self.assertNotEqual(i5, -1, "prompt has no Step 5 heading")
        self.assertLess(i4b, i5)

    def test_mentions_stage_dir(self):
        self.assertIn("/tmp/review-learnings/", self._prompt())

    def test_no_step_7(self):
        self.assertNotIn("Step 7", self._prompt())

    def test_no_github_write_instructions(self):
        prompt = self._prompt()
        self.assertNotIn("gh api", prompt)
        self.assertNotIn("gh pr comment", prompt)

    def test_names_snapshot_dir_and_files(self):
        prompt = self._prompt()
        self.assertIn("/tmp/review-state/", prompt)
        for name in STATE_FILES:
            with self.subTest(file=name):
                self.assertIn(f"/tmp/review-state/{name}", prompt)

    def test_names_outbox_layout(self):
        prompt = self._prompt()
        for path in ("/tmp/review-outbox/",
                     "/tmp/review-outbox/summary.md",
                     "/tmp/review-outbox/review.md",
                     "/tmp/review-outbox/findings/",
                     "/tmp/review-outbox/replies/"):
            with self.subTest(path=path):
                self.assertIn(path, prompt)


class StepOrderTest(_CoreBase):
    def _assert_ordered(self, order):
        self.assertEqual(order, sorted(order), f"step indices out of order: {order}")
        self.assertEqual(len(set(order)), len(order))

    def test_review_job_order(self):
        # The restore step sits between checkout and snapshot, so the base
        # branch's Claude configuration is in place before Claude runs.
        self._assert_ordered([
            self._named_index(RESOLVE_STEP, "review"),
            self._named_index(CHECKOUT_STEP, "review"),
            self._named_index(RESTORE_STEP, "review"),
            self._named_index(DIFFBASE_STEP, "review"),
            self._named_index(SNAPSHOT_STEP, "review"),
            self._named_index(CONTEXT_STEP, "review"),
            self._claude_index(),
            self._named_index(SCRUB_STEP, "review"),
            self._named_index(UPLOAD_STEP, "review"),
        ])

    def test_publish_job_order(self):
        self._assert_ordered([
            self._named_index(DOWNLOAD_STEP, "publish"),
            self._named_index(PUBLISH_STEP, "publish"),
            self._named_index(LEARNING_CHECKOUT_STEP, "publish"),
            self._named_index(LEARNING_STEP, "publish"),
        ])


class SnapshotStepTest(_CoreBase):
    def _step(self):
        return self._named_step(SNAPSHOT_STEP)

    def test_has_id_state(self):
        self.assertEqual(self._step().get("id"), "state")

    def test_no_expression_interpolation_in_run(self):
        self.assertNotIn("${{", self._step()["run"])

    def test_env_inputs(self):
        env = self._step().get("env", {})
        for var in ("GH_TOKEN", "PR_NUMBER", "REPO"):
            with self.subTest(var=var):
                self.assertIn(var, env)

    def test_writes_all_state_files(self):
        run = self._step()["run"]
        self.assertIn("/tmp/review-state", run)
        for name in STATE_FILES:
            with self.subTest(file=name):
                self.assertIn(f"$STATE/{name}", run)

    def test_fails_hard(self):
        step = self._step()
        self.assertFalse(step.get("continue-on-error", False))
        self.assertIn("set -euo pipefail", step["run"])

    def test_reads_only(self):
        run = self._step()["run"]
        self.assertNotRegex(run, r"(?:-X|--method)\s*(?:PATCH|POST|PUT|DELETE)")
        self.assertNotIn("mutation", run)
        self.assertNotIn("--input", run)


class PublishStepTest(_CoreBase):
    def _step(self):
        return self._named_step(PUBLISH_STEP)

    def test_runs_unless_cancelled(self):
        self.assertIn("!cancelled()", str(self._step().get("if", "")))

    def test_not_continue_on_error(self):
        # A staged review that cannot be published must fail the job so the
        # fail-closed merge-gate does not act on a stale review.
        self.assertFalse(self._step().get("continue-on-error", False))

    def test_no_expression_interpolation_in_run(self):
        self.assertNotIn("${{", self._step()["run"])

    def test_env_inputs(self):
        env = self._step().get("env", {})
        for var in ("GH_TOKEN", "PR_NUMBER", "REPO", "HEAD_SHA"):
            with self.subTest(var=var):
                self.assertIn(var, env)

    def test_does_not_trust_claude_writable_snapshot(self):
        # /tmp/review-state is writable by Claude; the publisher must do its
        # own fresh reads. Comment lines may mention the path.
        code = "\n".join(line for line in self._step()["run"].splitlines()
                         if not line.lstrip().startswith("#"))
        self.assertNotIn("/tmp/review-state", code)


class PermissionsTest(_CoreBase):
    def test_review_job_is_read_only(self):
        # Claude runs in this job and can read its token.
        self.assertEqual(self.jobs["review"]["permissions"],
                         {"contents": "read", "pull-requests": "read", "issues": "read"})

    def test_publish_job_keeps_write_scopes(self):
        # The "Publish review comments" and "Open review-learning PRs" steps
        # use them; this job never runs Claude.
        perms = self.jobs["publish"]["permissions"]
        for scope in ("contents", "pull-requests", "issues"):
            with self.subTest(scope=scope):
                self.assertEqual(perms.get(scope), "write")

    def test_no_job_requests_id_token(self):
        self.assertNotIn("permissions", self.doc, "no workflow-level permissions expected")
        for jid, job in self.jobs.items():
            with self.subTest(job=jid):
                self.assertIn("permissions", job)
                self.assertNotIn("id-token", job["permissions"])

    def test_merge_gate_permissions(self):
        perms = self.jobs["merge-gate"]["permissions"]
        self.assertEqual(perms.get("contents"), "read")
        self.assertEqual(perms.get("pull-requests"), "write")


class MergeGateTest(_CoreBase):
    def test_needs_review_and_not_cancelled(self):
        gate = self.jobs["merge-gate"]
        needs = gate["needs"]
        needs = [needs] if isinstance(needs, str) else needs
        self.assertIn("review", needs)
        # Waits for publish, so it never acts on the previous run's comment.
        self.assertIn("publish", needs)
        self.assertIn("!cancelled()", str(gate.get("if", "")))

    def _gate_step(self):
        steps = [s for s in self.jobs["merge-gate"]["steps"] if s.get("name") == GATE_STEP]
        self.assertEqual(len(steps), 1, f"expected exactly one {GATE_STEP!r} step")
        return steps[0]

    def _assignment(self, run, var):
        """The single-quoted value of the one `VAR='...'` line in `run`."""
        values = re.findall(rf"^\s*{var}='([^']*)'\s*$", run, re.M)
        self.assertEqual(len(values), 1, f"expected exactly one {var}='...' assignment")
        return values[0]

    def test_trusted_jq_matches_publish_step(self):
        # The gate may only trust the logins the publish step posts as.
        gate = self._assignment(self._gate_step()["run"], "TRUSTED_JQ")
        publish = self._assignment(self._named_step(PUBLISH_STEP)["run"], "TRUSTED_JQ")
        self.assertEqual(gate, publish)
        for login in ("github-actions[bot]", "claude[bot]"):
            with self.subTest(login=login):
                self.assertIn(f'.user.login == "{login}"', gate)

    def test_verdict_re_matches_publish_step(self):
        # The publish step guarantees line 2 matches the pattern the gate reads.
        gate = self._assignment(self._gate_step()["run"], "VERDICT_RE")
        publish = self._assignment(self._named_step(PUBLISH_STEP)["run"], "VERDICT_RE")
        self.assertEqual(gate, publish)

    def test_gate_uses_trusted_filter(self):
        self.assertIn("select($TRUSTED_JQ", self._gate_step()["run"])

    def test_no_expression_interpolation_in_gate_run(self):
        self.assertNotIn("${{", self._gate_step()["run"])


class SnippetSkipConditionsTest(unittest.TestCase):
    def test_if_skips_drafts_bots_release_please_and_label(self):
        doc = _load(SNIPPET)
        cond = doc["claude-review"]["if"]
        expected = (
            "github.event.pull_request.draft == false",
            "github.event.pull_request.user.login != 'dependabot[bot]'",
            "github.event.pull_request.user.login != 'github-actions[bot]'",
            "!startsWith(github.event.pull_request.head.ref, 'release-please--')",
            "!contains(github.event.pull_request.labels.*.name, 'skip-claude-review')",
        )
        for clause in expected:
            with self.subTest(clause=clause):
                self.assertIn(clause, cond)

    def test_if_skips_fork_prs(self):
        # Fork PRs get no secrets and a read-only token: the review could
        # neither authenticate nor publish. The guard must be a top-level
        # `&&` term, so no `||` elsewhere in the condition can bypass it.
        doc = _load(SNIPPET)
        cond = doc["claude-review"]["if"]
        terms = [t.strip() for t in cond.split("&&")]
        self.assertIn(
            "github.event.pull_request.head.repo.full_name == github.repository", terms)
        self.assertNotIn("||", cond)

    def test_if_does_not_skip_claude_branches(self):
        # Claude Code session PRs must be reviewed; review-learning PRs are
        # already excluded (GITHUB_TOKEN-opened, github-actions[bot] author).
        doc = _load(SNIPPET)
        cond = doc["claude-review"]["if"]
        self.assertNotIn("'claude/'", cond)


if __name__ == "__main__":
    unittest.main()
