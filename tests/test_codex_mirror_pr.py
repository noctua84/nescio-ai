# tests/test_codex_mirror_pr.py — the flow of scripts/codex_mirror_pr.py (and its helpers).
"""Tests for the Codex mirror bot: every branch of the old `codex-mirror` bash step.

**Hermetic by construction.** The script has one subprocess seam, the `run`
argument of `main` (production passes `run_cmd`). Every test here passes a
`_FakeWorld` that answers each `git` / `gh` / generator argv from scripted state
and records the call, so nothing spawns a process, touches the network, or reads
`.github/` -- which a downstream instance does not have, though it does get this
file.

**Contract, not formatting.** Assertions are about which commands ran, with which
flags, and whether the marker and the facts are in the text. Wording is not
pinned.
"""

import contextlib
import io
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import codex_mirror_pr as cmp  # noqa: E402

REPO = "owner/repo"
RUN_URL = "https://github.com/owner/repo/actions/runs/123456"
SHA = "0123456789abcdef0123456789abcdef01234567"
OTHER = "fedcba9876543210fedcba9876543210fedcba98"
TIP = "a" * 40
BRANCH = "bot/codex-mirror-refresh"
BOT = "github-actions[bot]"
MARKER = "<!-- codex-mirror: stand-down -->"
AGENTS = "harnesses/codex/agents"

# A bare issue reference: `#` and digits, not part of a word or a URL path.
_BARE_REF = re.compile(r"(?<![\w/])#\d+")


def _sha(n: int) -> str:
    return f"{n:040x}"


def _env(**over) -> dict:
    env = {
        "GITHUB_REPOSITORY": REPO,
        "GITHUB_SHA": SHA,
        "GITHUB_EVENT_NAME": "push",
        "RUN_URL": RUN_URL,
    }
    env.update(over)
    return env


def _bot_commit(**over) -> dict:
    return {"an": BOT, "cn": BOT, "ce": "x@users.noreply.github.com", "parents": [], **over}


def _human_commit(**over) -> dict:
    return {"an": "alice", "cn": "alice", "ce": "alice@example.com", "parents": [], **over}


def _github_merge(first: str, second: str) -> dict:
    """GitHub's own "Update branch" merge: human-visible author, committer GitHub."""
    return {"an": "alice", "cn": "GitHub", "ce": "noreply@github.com",
            "parents": [first, second]}


class _FakeWorld:
    """A scripted repo, remote and GitHub: answers each argv and records every call.

    `check_rcs` are the exits of successive `gen_codex_agents.py --check` runs
    (the last repeats); `gen_rc` is the plain generator's exit. `remote_tip` is
    what `git ls-remote` reports ("" = the branch does not exist). `commits`
    maps a sha to `{an, cn, ce, parents}`; `on_main` is the set of shas that are
    ancestors of origin/main. `pr` is the open refresh PR number or None.
    `comments` are `(login, body)` on that PR. `runs` is what the run-count
    lookup prints. `fail(argv)` returning True makes that call exit 1;
    `raise_exc` makes every call raise (a missing binary, a timeout).
    """

    def __init__(self, *, check_rcs=(1, 0), gen_rc=0, porcelain=" M x.toml\n",
                 main_tip=SHA, remote_tip="", commits=None, on_main=(), pr=None,
                 comments=(), runs="0", fail=None, raise_exc=None, diff_clean=False,
                 gen_out="generator says hi\n", gen_err="", ):
        self.check_rcs = list(check_rcs)
        self.gen_rc = gen_rc
        self.porcelain = porcelain
        self.main_tip = main_tip
        self.remote_tip = remote_tip
        self.commits = dict(commits or {})
        if remote_tip and remote_tip not in self.commits:
            self.commits[remote_tip] = _bot_commit()
        self.on_main = set(on_main)
        self.pr = pr
        self.comments = list(comments)
        self.runs = runs
        self.fail = fail or (lambda argv: False)
        self.raise_exc = raise_exc
        self.diff_clean = diff_clean
        self.gen_out = gen_out
        self.gen_err = gen_err
        self.calls: list[list[str]] = []

    @staticmethod
    def _done(argv, stdout="", code=0, stderr=""):
        return subprocess.CompletedProcess(argv, code, stdout, stderr)

    def __call__(self, argv):
        argv = list(argv)
        self.calls.append(argv)
        if self.raise_exc is not None:
            raise self.raise_exc
        if self.fail(argv):
            return self._done(argv, code=1, stderr="simulated failure")
        if argv[1].endswith("gen_codex_agents.py"):
            flags = argv[2:]
            if flags == ["--check"]:
                rc = self.check_rcs.pop(0) if len(self.check_rcs) > 1 else self.check_rcs[0]
            else:
                rc = self.gen_rc
            return self._done(argv, self.gen_out, rc, self.gen_err)
        name, rest = self._verb(argv)
        handler = getattr(self, "_" + name.replace(" ", "_").replace("-", "_"), None)
        if handler is None:
            raise AssertionError(f"unexpected call: {argv}")
        return handler(argv, rest)

    @staticmethod
    def _verb(argv):
        """`("git commit", args after it)`, skipping `git -c k=v` pairs."""
        rest = argv[1:]
        while argv[0] == "git" and rest[:1] == ["-c"]:
            rest = rest[2:]
        if argv[0] == "git":
            return f"git {rest[0]}", rest[1:]
        if argv[0] == "gh" and rest[0] == "api":
            return ("gh api", rest[1:])
        return f"gh {rest[0]} {rest[1]}", rest[2:]

    # ── git ──
    def _git_rev_parse(self, argv, rest):
        return self._done(argv, SRC + "\n")

    def _git_ls_remote(self, argv, rest):
        line = f"{self.remote_tip}\trefs/heads/{BRANCH}\n" if self.remote_tip else ""
        return self._done(argv, line)

    def _git_fetch(self, argv, rest):
        return self._done(argv)

    def _git_log(self, argv, rest):
        fmt, sha = rest[1], rest[2]
        c = self.commits.get(sha)
        if c is None:
            return self._done(argv, code=128, stderr="bad object")
        field = {"--format=%an": c["an"], "--format=%cn": c["cn"], "--format=%ce": c["ce"],
                 "--format=%P": " ".join(c["parents"])}[fmt]
        return self._done(argv, field + "\n")

    def _git_merge_base(self, argv, rest):
        return self._done(argv, code=0 if rest[1] in self.on_main else 1)

    def _git_status(self, argv, rest):
        return self._done(argv, self.porcelain)

    def _git_add(self, argv, rest):
        return self._done(argv)

    def _git_diff(self, argv, rest):
        return self._done(argv, code=0 if self.diff_clean else 1)

    def _git_switch(self, argv, rest):
        return self._done(argv)

    def _git_commit(self, argv, rest):
        return self._done(argv)

    def _git_push(self, argv, rest):
        return self._done(argv)

    # ── gh ──
    def _gh_api(self, argv, rest):
        if rest[0] == f"repos/{REPO}/commits/main":
            return self._done(argv, self.main_tip + "\n")
        if rest[0].startswith(f"repos/{REPO}/actions/workflows/tests.yml/runs?head_sha="):
            return self._done(argv, self.runs + "\n")
        raise AssertionError(f"unexpected gh api: {argv}")

    def _gh_pr_list(self, argv, rest):
        return self._done(argv, f"{self.pr}\n" if self.pr else "")

    def _gh_pr_view(self, argv, rest):
        bots = {"github-actions", "github-actions[bot]", "app/github-actions"}
        return self._done(argv, "".join(b + "\n" for a, b in self.comments if a in bots))

    def _gh_pr_close(self, argv, rest):
        return self._done(argv)

    def _gh_pr_comment(self, argv, rest):
        return self._done(argv)

    def _gh_pr_create(self, argv, rest):
        return self._done(argv, "https://github.com/owner/repo/pull/9\n")

    def _gh_workflow_run(self, argv, rest):
        return self._done(argv)

    # ── queries over the recorded calls ──
    def calls_of(self, *prefix: str) -> list[list[str]]:
        """Calls whose verb (ignoring `git -c k=v`) starts with `prefix`."""
        out = []
        for argv in self.calls:
            if argv[1].endswith("gen_codex_agents.py"):
                continue
            name, _ = self._verb(argv)
            if tuple(name.split()[: len(prefix)]) == prefix:
                out.append(argv)
        return out

    def writes(self) -> list[list[str]]:
        """Every call that changes the repo, the remote or GitHub."""
        verbs = [("git", "add"), ("git", "switch"), ("git", "commit"), ("git", "push"),
                 ("gh", "pr", "close"), ("gh", "pr", "comment"), ("gh", "pr", "create"),
                 ("gh", "workflow", "run")]
        return [c for v in verbs for c in self.calls_of(*v)]

    def gh_writes(self) -> list[list[str]]:
        return [c for c in self.writes() if c[0] == "gh"]

    def generator_flags(self) -> list[list[str]]:
        return [c[2:] for c in self.calls if c[1].endswith("gen_codex_agents.py")]


SRC = _sha(0x5C)


def _flag(argv: list[str], flag: str) -> str | None:
    """The value following `flag` in an argv, or None."""
    return argv[argv.index(flag) + 1] if flag in argv else None


def _main(world: _FakeWorld, env: dict | None = None) -> tuple[int, str, str]:
    """Run `main` with captured streams; return `(exit, stdout, stderr)`."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cmp.main([], env or _env(), world)
    return code, out.getvalue(), err.getvalue()


def _texts(world: _FakeWorld) -> list[str]:
    """Every string that went into a commit, a PR or a comment."""
    out = []
    for argv in world.writes():
        out += [a for a in argv if len(a) > 40]
    return out


# ── the stale-push guard ───────────────────────────────────────────────────


class StalePushTests(unittest.TestCase):
    def test_stale_push_exits_0_and_touches_nothing(self):
        world = _FakeWorld(main_tip=OTHER)
        code, out, err = _main(world)
        self.assertEqual(code, 0, err)
        self.assertEqual(world.generator_flags(), [])
        self.assertEqual(world.writes(), [])
        self.assertIn(OTHER, out)

    def test_lookup_failure_carries_on(self):
        world = _FakeWorld(fail=lambda a: a[:2] == ["gh", "api"] and "commits/main" in a[2],
                           check_rcs=[0])
        code, _, err = _main(world)
        self.assertEqual(code, 0, err)
        self.assertEqual(world.generator_flags(), [["--check"]])

    def test_garbled_tip_carries_on(self):
        world = _FakeWorld(main_tip="not a sha", check_rcs=[0])
        code, _, err = _main(world)
        self.assertEqual(code, 0, err)
        self.assertEqual(world.generator_flags(), [["--check"]])

    def test_current_push_proceeds(self):
        world = _FakeWorld(check_rcs=[0])
        self.assertEqual(_main(world)[0], 0)
        self.assertEqual(world.generator_flags(), [["--check"]])

    def test_non_push_skips_the_guard(self):
        for event in ("schedule", "workflow_dispatch"):
            with self.subTest(event=event):
                world = _FakeWorld(main_tip=OTHER, check_rcs=[0])
                code, _, err = _main(world, _env(GITHUB_EVENT_NAME=event))
                self.assertEqual(code, 0, err)
                self.assertEqual(world.generator_flags(), [["--check"]])
                self.assertEqual([c for c in world.calls if "commits/main" in " ".join(c)], [])


# ── --check exits 0: in sync ───────────────────────────────────────────────


class InSyncTests(unittest.TestCase):
    def test_no_pr_open_does_nothing(self):
        world = _FakeWorld(check_rcs=[0])
        code, out, err = _main(world)
        self.assertEqual(code, 0, err)
        self.assertEqual(world.writes(), [])
        self.assertIn("in sync", out)

    def test_open_pr_with_bot_tip_is_closed_and_branch_deleted(self):
        world = _FakeWorld(check_rcs=[0], pr="42", remote_tip=TIP)
        code, _, err = _main(world)
        self.assertEqual(code, 0, err)
        closes = world.calls_of("gh", "pr", "close")
        self.assertEqual(len(closes), 1)
        self.assertEqual(closes[0][3], "42")
        self.assertEqual(_flag(closes[0], "--repo"), REPO)
        self.assertIn("--delete-branch", closes[0])
        comment = _flag(closes[0], "--comment")
        self.assertIn(SRC, comment)
        self.assertIn(RUN_URL, comment)
        self.assertEqual(world.generator_flags(), [["--check"]])  # nothing regenerated

    def test_open_pr_with_unsafe_tip_is_closed_without_deleting(self):
        world = _FakeWorld(check_rcs=[0], pr="42", remote_tip=TIP,
                           commits={TIP: _human_commit()})
        code, out, err = _main(world)
        self.assertEqual(code, 0, err)
        closes = world.calls_of("gh", "pr", "close")
        self.assertEqual(len(closes), 1)
        self.assertNotIn("--delete-branch", closes[0])
        self.assertIn("::warning", out)
        self.assertIn("alice", out)

    def test_open_pr_but_branch_gone_still_deletes(self):
        world = _FakeWorld(check_rcs=[0], pr="42", remote_tip="")
        self.assertEqual(_main(world)[0], 0)
        self.assertIn("--delete-branch", world.calls_of("gh", "pr", "close")[0])


# ── --check exits something else ───────────────────────────────────────────


class CannotRegenerateTests(unittest.TestCase):
    def test_exit_2_errors_pointing_at_render_tiers_and_never_writes(self):
        for rc in (2, 3, 127):
            with self.subTest(rc=rc):
                world = _FakeWorld(check_rcs=[rc], pr="42", remote_tip=TIP)
                code, out, _ = _main(world)
                self.assertEqual(code, 1)
                self.assertIn("::error", out)
                self.assertIn("render_tiers.py", out)
                self.assertEqual(world.writes(), [])
                self.assertEqual(world.generator_flags(), [["--check"]])

    def test_generator_output_reaches_the_log(self):
        world = _FakeWorld(check_rcs=[2], gen_out="stray-agent.toml is stray\n",
                           gen_err="  ! x is stale\n")
        _, out, err = _main(world)
        self.assertIn("stray-agent.toml", out)
        self.assertIn("x is stale", err)


# ── drift: regenerate, prove it, stage ─────────────────────────────────────


class RegenerateTests(unittest.TestCase):
    def test_regeneration_failure_is_an_error_and_no_pr(self):
        world = _FakeWorld(check_rcs=[1], gen_rc=3)
        code, out, _ = _main(world)
        self.assertEqual(code, 1)
        self.assertIn("::error", out)
        self.assertEqual(world.generator_flags(), [["--check"], []])
        self.assertEqual(world.writes(), [])

    def test_second_check_still_failing_is_a_stray_file_error(self):
        world = _FakeWorld(check_rcs=[1, 1], gen_out="  ! old.toml is stray\n")
        code, out, _ = _main(world)
        self.assertEqual(code, 1)
        self.assertIn("::error", out)
        self.assertIn("stray", out)
        self.assertEqual(world.generator_flags(), [["--check"], [], ["--check"]])
        self.assertEqual(world.writes(), [])

    def test_nothing_changed_after_regenerating_is_a_stray_file_error(self):
        world = _FakeWorld(check_rcs=[1, 0], porcelain="")
        code, out, _ = _main(world)
        self.assertEqual(code, 1)
        self.assertIn("::error", out)
        self.assertIn("none", out)
        self.assertEqual(world.writes(), [])

    def test_changed_paths_are_named_in_the_stray_error(self):
        world = _FakeWorld(check_rcs=[1, 1], porcelain=" M a.toml\n?? b.toml\n")
        _, out, _ = _main(world)
        self.assertIn("a.toml", out)
        self.assertIn("b.toml", out)

    def test_stages_only_the_agents_dir(self):
        world = _FakeWorld()
        self.assertEqual(_main(world)[0], 0)
        self.assertEqual(world.calls_of("git", "add"), [["git", "add", "--", AGENTS]])
        status = world.calls_of("git", "status")[0]
        self.assertEqual(status[-2:], ["--", AGENTS])


# ── tip_is_bot_safe ────────────────────────────────────────────────────────


def _safe(commits: dict, tip: str, on_main=()) -> bool:
    world = _FakeWorld(commits=commits, on_main=on_main)
    return cmp.tip_is_bot_safe(cmp.Shell(world), tip)


class TipIsBotSafeTests(unittest.TestCase):
    def test_bot_authored_tip_is_safe(self):
        self.assertTrue(_safe({TIP: _bot_commit()}, TIP))

    def test_human_authored_tip_is_not_safe(self):
        self.assertFalse(_safe({TIP: _human_commit()}, TIP))

    def test_update_branch_merge_on_a_bot_commit_is_safe(self):
        base, main_commit = _sha(1), _sha(2)
        commits = {base: _bot_commit(), TIP: _github_merge(base, main_commit)}
        self.assertTrue(_safe(commits, TIP, on_main={main_commit}))

    def test_stacked_update_branch_merges_are_safe(self):
        base = _sha(1)
        commits = {base: _bot_commit()}
        parent = base
        for i in range(2, 6):
            commits[_sha(i)] = _github_merge(parent, _sha(100 + i))
            parent = _sha(i)
        on_main = {_sha(100 + i) for i in range(2, 6)}
        self.assertTrue(_safe(commits, parent, on_main=on_main))

    def test_update_branch_merge_on_a_human_commit_is_not_safe(self):
        base, main_commit = _sha(1), _sha(2)
        commits = {base: _human_commit(), TIP: _github_merge(base, main_commit)}
        self.assertFalse(_safe(commits, TIP, on_main={main_commit}))

    def test_local_merge_by_a_human_committer_is_not_safe(self):
        base, main_commit = _sha(1), _sha(2)
        merge = _human_commit(parents=[base, main_commit])
        self.assertFalse(_safe({base: _bot_commit(), TIP: merge}, TIP, on_main={main_commit}))

    def test_wrong_committer_email_is_not_safe(self):
        base, main_commit = _sha(1), _sha(2)
        merge = _github_merge(base, main_commit) | {"ce": "mallory@example.com"}
        self.assertFalse(_safe({base: _bot_commit(), TIP: merge}, TIP, on_main={main_commit}))

    def test_merge_of_a_non_main_parent_is_not_safe(self):
        base, other = _sha(1), _sha(2)
        commits = {base: _bot_commit(), TIP: _github_merge(base, other)}
        self.assertFalse(_safe(commits, TIP, on_main=set()))

    def test_three_parent_merge_is_not_safe(self):
        a, b, c = _sha(1), _sha(2), _sha(3)
        merge = _github_merge(a, b) | {"parents": [a, b, c]}
        self.assertFalse(_safe({a: _bot_commit(), TIP: merge}, TIP, on_main={b, c}))

    def test_single_parent_github_commit_is_not_safe(self):
        a = _sha(1)
        commit = _github_merge(a, a) | {"parents": [a]}
        self.assertFalse(_safe({a: _bot_commit(), TIP: commit}, TIP, on_main={a}))

    def test_chain_of_more_than_twenty_steps_is_not_safe(self):
        commits = {_sha(0): _bot_commit()}
        for i in range(1, 25):
            commits[_sha(i)] = _github_merge(_sha(i - 1), _sha(1000 + i))
        on_main = {_sha(1000 + i) for i in range(1, 25)}
        self.assertFalse(_safe(commits, _sha(24), on_main=on_main))
        # ...while a chain that reaches the bot commit within twenty steps is fine.
        self.assertTrue(_safe(commits, _sha(19), on_main=on_main))

    def test_unreadable_commit_fails_closed(self):
        self.assertFalse(_safe({}, TIP))

    def test_git_failure_mid_walk_fails_closed(self):
        base, main_commit = _sha(1), _sha(2)
        commits = {base: _bot_commit(), TIP: _github_merge(base, main_commit)}
        world = _FakeWorld(commits=commits, on_main={main_commit},
                           fail=lambda a: a[:3] == ["git", "merge-base", "--is-ancestor"])
        self.assertFalse(cmp.tip_is_bot_safe(cmp.Shell(world), TIP))


# ── the stand-down ─────────────────────────────────────────────────────────


class StandDownTests(unittest.TestCase):
    def _unsafe(self, **kw):
        return _FakeWorld(remote_tip=TIP, commits={TIP: _human_commit()}, **kw)

    def test_unsafe_tip_comments_once_errors_and_does_not_push(self):
        world = self._unsafe(pr="42")
        code, out, _ = _main(world)
        self.assertEqual(code, 1)
        self.assertIn("::error", out)
        comments = world.calls_of("gh", "pr", "comment")
        self.assertEqual(len(comments), 1)
        self.assertEqual(comments[0][3], "42")
        body = _flag(comments[0], "--body")
        self.assertIn(MARKER, body)
        self.assertIn("alice", body)
        self.assertEqual(world.calls_of("git", "push") + world.calls_of("git", "commit"), [])

    def test_marker_already_in_a_bot_comment_stays_quiet(self):
        for login in ("github-actions", "github-actions[bot]", "app/github-actions"):
            with self.subTest(login=login):
                world = self._unsafe(pr="42", comments=[(login, "x " + MARKER)])
                code, out, _ = _main(world)
                self.assertEqual(code, 1)
                self.assertIn("::error", out)
                self.assertEqual(world.calls_of("gh", "pr", "comment"), [])

    def test_marker_in_a_human_comment_does_not_silence_the_bot(self):
        world = self._unsafe(pr="42", comments=[("mallory", MARKER)])
        self.assertEqual(_main(world)[0], 1)
        self.assertEqual(len(world.calls_of("gh", "pr", "comment")), 1)

    def test_unreadable_comments_still_post(self):
        world = self._unsafe(pr="42", comments=[("github-actions", MARKER)],
                             fail=lambda a: a[:3] == ["gh", "pr", "view"])
        self.assertEqual(_main(world)[0], 1)
        self.assertEqual(len(world.calls_of("gh", "pr", "comment")), 1)

    def test_comment_failure_is_a_red_job(self):
        world = self._unsafe(pr="42", fail=lambda a: a[:3] == ["gh", "pr", "comment"])
        code, out, _ = _main(world)
        self.assertEqual(code, 1)
        self.assertIn("pr comment", out)

    def test_unsafe_tip_without_a_pr_errors_with_no_comment(self):
        world = self._unsafe(pr=None)
        code, out, _ = _main(world)
        self.assertEqual(code, 1)
        self.assertIn("::error", out)
        self.assertEqual(world.gh_writes(), [])
        self.assertEqual(world.calls_of("git", "push"), [])


# ── push, create, dispatch ─────────────────────────────────────────────────


class PushAndDispatchTests(unittest.TestCase):
    def test_new_branch_push_requires_that_it_does_not_exist(self):
        world = _FakeWorld(remote_tip="", pr=None)
        self.assertEqual(_main(world)[0], 0)
        push = world.calls_of("git", "push")[0]
        self.assertIn(f"--force-with-lease=refs/heads/{BRANCH}:", push)
        self.assertEqual(
            [a for a in push if a.startswith("--force-with-lease")],
            [f"--force-with-lease=refs/heads/{BRANCH}:"],
        )
        self.assertEqual(push[-2:], ["origin", f"HEAD:refs/heads/{BRANCH}"])

    def test_existing_tip_is_pinned_in_the_lease(self):
        world = _FakeWorld(remote_tip=TIP, pr="42", diff_clean=False)
        self.assertEqual(_main(world)[0], 0)
        push = world.calls_of("git", "push")[0]
        self.assertIn(f"--force-with-lease=refs/heads/{BRANCH}:{TIP}", push)

    def test_commit_is_made_by_the_bot_on_the_branch(self):
        world = _FakeWorld()
        _main(world)
        switch = world.calls_of("git", "switch")[0]
        self.assertEqual(switch, ["git", "switch", "-C", BRANCH])
        commit = world.calls_of("git", "commit")[0]
        self.assertIn("user.name=github-actions[bot]", commit)
        self.assertIn("user.email=41898282+github-actions[bot]@users.noreply.github.com", commit)
        messages = [commit[i + 1] for i, a in enumerate(commit) if a == "-m"]
        self.assertEqual(messages[0], "chore(codex): regenerate Codex agent mirror")
        self.assertIn(SRC, messages[1])
        self.assertIn(RUN_URL, messages[1])

    def test_commit_precedes_push_which_precedes_dispatch(self):
        world = _FakeWorld()
        _main(world)
        names = [world._verb(w)[0] for w in world.writes()]
        self.assertEqual(
            names,
            ["git add", "git switch", "git commit", "git push", "gh pr create",
             "gh workflow run"],
        )

    def test_no_churn_when_the_branch_already_has_this_regeneration(self):
        world = _FakeWorld(remote_tip=TIP, pr="42", diff_clean=True, runs="1")
        code, out, err = _main(world)
        self.assertEqual(code, 0, err)
        self.assertEqual(world.calls_of("git", "push") + world.calls_of("git", "commit")
                         + world.calls_of("git", "switch"), [])
        self.assertIn("not pushing", out)
        diff = world.calls_of("git", "diff")[0]
        self.assertEqual(diff, ["git", "diff", "--cached", "--quiet", TIP, "--", AGENTS])

    def test_new_pr_is_created_with_the_facts_and_dispatches(self):
        world = _FakeWorld(remote_tip="", pr=None)
        self.assertEqual(_main(world)[0], 0)
        create = world.calls_of("gh", "pr", "create")[0]
        self.assertEqual(_flag(create, "--base"), "main")
        self.assertEqual(_flag(create, "--head"), BRANCH)
        self.assertEqual(_flag(create, "--repo"), REPO)
        self.assertEqual(_flag(create, "--title"), "chore(codex): regenerate Codex agent mirror")
        body = _flag(create, "--body")
        self.assertIn(SRC, body)
        self.assertIn(RUN_URL, body)
        run = world.calls_of("gh", "workflow", "run")
        self.assertEqual(run, [["gh", "workflow", "run", "tests.yml", "--repo", REPO,
                                "--ref", BRANCH]])

    def test_existing_pr_is_not_recreated_but_a_push_dispatches(self):
        world = _FakeWorld(remote_tip=TIP, pr="42", diff_clean=False)
        self.assertEqual(_main(world)[0], 0)
        self.assertEqual(world.calls_of("gh", "pr", "create"), [])
        self.assertEqual(len(world.calls_of("gh", "workflow", "run")), 1)
        self.assertEqual(
            [c for c in world.calls_of("gh", "api") if "runs?head_sha=" in c[2]], []
        )

    def test_update_branch_tip_is_overwritten_not_stood_down(self):
        base, main_commit = _sha(1), _sha(2)
        world = _FakeWorld(
            remote_tip=TIP, pr="42",
            commits={base: _bot_commit(), TIP: _github_merge(base, main_commit)},
            on_main={main_commit},
        )
        self.assertEqual(_main(world)[0], 0)
        self.assertEqual(len(world.calls_of("git", "push")), 1)


# ── L5: a lost dispatch is retried ─────────────────────────────────────────


class DispatchRetryTests(unittest.TestCase):
    def _no_churn(self, **kw):
        return _FakeWorld(remote_tip=TIP, pr="42", diff_clean=True, **kw)

    def test_no_run_at_the_tip_dispatches(self):
        world = self._no_churn(runs="0")
        code, _, err = _main(world)
        self.assertEqual(code, 0, err)
        lookup = [c for c in world.calls_of("gh", "api") if "runs?head_sha=" in c[2]]
        self.assertEqual(lookup, [["gh", "api",
                                   f"repos/{REPO}/actions/workflows/tests.yml/runs?head_sha={TIP}",
                                   "--jq", ".total_count"]])
        self.assertEqual(len(world.calls_of("gh", "workflow", "run")), 1)
        self.assertEqual(world.calls_of("git", "push"), [])

    def test_a_run_at_the_tip_does_not_dispatch(self):
        for count in ("1", "7"):
            with self.subTest(count=count):
                world = self._no_churn(runs=count)
                self.assertEqual(_main(world)[0], 0)
                self.assertEqual(world.gh_writes() + world.calls_of("git", "push"), [])

    def test_lookup_failure_dispatches_anyway(self):
        world = self._no_churn(runs="5", fail=lambda a: "runs?head_sha=" in " ".join(a))
        code, _, err = _main(world)
        self.assertEqual(code, 0, err)
        self.assertEqual(len(world.calls_of("gh", "workflow", "run")), 1)

    def test_unparseable_count_dispatches_anyway(self):
        for junk in ("", "null", "many", "-1"):
            with self.subTest(junk=junk):
                world = self._no_churn(runs=junk)
                self.assertEqual(_main(world)[0], 0)
                self.assertEqual(len(world.calls_of("gh", "workflow", "run")), 1)

    def test_the_lookup_is_not_made_when_something_was_pushed(self):
        world = _FakeWorld(remote_tip=TIP, pr="42", diff_clean=False)
        _main(world)
        self.assertEqual([c for c in world.calls_of("gh", "api") if "runs?head_sha=" in c[2]], [])

    def test_a_failed_dispatch_is_a_red_job(self):
        world = self._no_churn(runs="0", fail=lambda a: a[:3] == ["gh", "workflow", "run"])
        code, out, _ = _main(world)
        self.assertEqual(code, 1)
        self.assertIn("workflow run", out)


# ── failures the bash's `set -e` turned red ────────────────────────────────


class FailureTests(unittest.TestCase):
    def _red(self, world, needle):
        code, out, _ = _main(world)
        self.assertEqual(code, 1)
        self.assertIn("::error", out)
        self.assertIn(needle, out)

    def test_push_failure_is_red_and_does_not_dispatch(self):
        world = _FakeWorld(fail=lambda a: a[:2] == ["git", "push"])
        self._red(world, "git push")
        self.assertEqual(world.calls_of("gh", "workflow", "run"), [])

    def test_commit_failure_is_red(self):
        self._red(_FakeWorld(fail=lambda a: "commit" in a and a[0] == "git"), "git commit")

    def test_pr_create_failure_is_red_and_does_not_dispatch(self):
        world = _FakeWorld(fail=lambda a: a[:3] == ["gh", "pr", "create"])
        self._red(world, "pr create")
        self.assertEqual(world.calls_of("gh", "workflow", "run"), [])

    def test_pr_close_failure_is_red(self):
        world = _FakeWorld(check_rcs=[0], pr="42", remote_tip=TIP,
                           fail=lambda a: a[:3] == ["gh", "pr", "close"])
        self._red(world, "pr close")

    def test_pr_list_failure_is_red(self):
        self._red(_FakeWorld(fail=lambda a: a[:3] == ["gh", "pr", "list"]), "pr list")

    def test_fetch_failure_is_red(self):
        world = _FakeWorld(remote_tip=TIP, fail=lambda a: a[:2] == ["git", "fetch"])
        self._red(world, "git fetch")

    def test_missing_binary_is_red(self):
        self._red(_FakeWorld(raise_exc=FileNotFoundError("git")), "not installed")

    def test_timeout_is_red(self):
        exc = subprocess.TimeoutExpired(["git"], cmp.CMD_TIMEOUT)
        self._red(_FakeWorld(raise_exc=exc), "timed out")


# ── input validation and generated text ────────────────────────────────────


class InputTests(unittest.TestCase):
    def test_missing_or_malformed_env_exits_2_without_running_anything(self):
        bad = [
            {"GITHUB_SHA": ""}, {"RUN_URL": ""}, {"GITHUB_REPOSITORY": ""},
            {"GITHUB_EVENT_NAME": ""}, {"GITHUB_SHA": "abc123"}, {"GITHUB_SHA": SHA + "0"},
            {"GITHUB_SHA": SHA.upper()}, {"GITHUB_REPOSITORY": "not a repo"},
            {"GITHUB_EVENT_NAME": "push --x"}, {"RUN_URL": "http://insecure/run"},
        ]
        for over in bad:
            with self.subTest(over=over):
                world = _FakeWorld()
                code, _, err = _main(world, _env(**over))
                self.assertEqual(code, cmp.EXIT_BAD_INPUT)
                self.assertTrue(err)
                self.assertEqual(world.calls, [])


class GeneratedTextTests(unittest.TestCase):
    def test_no_bare_issue_reference_in_any_text_even_from_hostile_names(self):
        hostile = _human_commit(an="bob #12 fixes #7\nsecond line")
        scenarios = [
            _FakeWorld(),
            _FakeWorld(remote_tip=TIP, pr="42", commits={TIP: hostile}),
            _FakeWorld(check_rcs=[0], pr="42", remote_tip=TIP, commits={TIP: hostile}),
        ]
        for world in scenarios:
            _, out, _ = _main(world)
            texts = _texts(world) + [out]
            self.assertTrue(world.writes())  # the scenario really wrote something
            for text in texts:
                self.assertIsNone(_BARE_REF.search(text), text)

    def test_hostile_author_is_kept_to_one_line_in_the_comment(self):
        hostile = _human_commit(an="bob\nsecond line")
        world = _FakeWorld(remote_tip=TIP, pr="42", commits={TIP: hostile})
        _main(world)
        body = _flag(world.calls_of("gh", "pr", "comment")[0], "--body")
        self.assertNotIn("\n", body)

    def test_stand_down_marker_is_byte_identical(self):
        self.assertEqual(cmp.STAND_DOWN_MARKER, "<!-- codex-mirror: stand-down -->")


if __name__ == "__main__":
    unittest.main()
