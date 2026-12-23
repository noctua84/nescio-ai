#!/usr/bin/env python3
"""Open, refresh, or close the bot PR that repairs a stale Codex agent mirror.

THE CODEX MIRROR'S SELF-REPAIR. The `docs-tests` job goes red on main whenever
a charter edit leaves `harnesses/codex/agents/*.toml` stale, and the fix is one
mechanical command. The `codex-mirror` job in `.github/workflows/tests.yml` runs
this script on main; it runs that command and opens a PR with the result, so the
red does not wait for somebody to notice it. It is NOT a merge gate and must not
become one (see the harnesses paragraph in `docs-tests`): nothing here blocks
anybody, and a failure here is reported by `main-health`.

**It branches on the exit code of `gen_codex_agents.py --check`**, because the
codes mean different things:

  0  in sync. If a refresh PR is still open it is now moot, so it is closed with
     a comment, and its branch deleted if the bot is the only one who wrote to
     it. Otherwise nothing happens.
  2  (or anything but 0 and 1) generator error or STALE BUILDER TIERS.
     Regenerating cannot fix this: the cure is `python scripts/render_tiers.py`,
     which edits agents/, a charter change a human should make. The script
     exits 1 with a pointer to it and NEVER opens a PR, because a PR from the
     generator would either be empty or paper over the real defect.
  1  drift: stale, missing, or a STRAY .toml that no charter produces. The
     generator writes files and never deletes one, so it fixes the first two and
     cannot fix the third. So the script regenerates, then runs `--check` AGAIN
     and looks for a diff: if that is still non-zero, or there is nothing to
     commit, the cause is a stray file and the script exits 1 naming it rather
     than opening a PR that would not turn anything green. Stray files are not
     auto-deleted; deleting is a judgement for a human.

**It never overwrites a human.** The branch is rebuilt from main's head every
run and force-pushed, which is only safe while the bot is its sole author. If
the tip of `bot/codex-mirror-refresh` is not bot-safe (see `tip_is_bot_safe`),
somebody has pushed to it: the script comments on the PR ONCE (a hidden marker in
an earlier bot comment says it already did; reading the comments is fail-open, so
a failed read posts), exits 1, and does not push. The push also uses
`--force-with-lease` pinned to the tip it inspected, so a push landing in between
is refused, not clobbered.

**Stale runs write nothing.** On a `push`, if `GITHUB_SHA` is no longer main's
tip, a newer run exists, so this one exits 0 before touching anything: otherwise
a slow run for an old commit could close the PR as "in sync" or force-push an old
regeneration over a newer one. Best-effort: if the tip lookup fails it carries
on. The job's `concurrency` group serialises the runs. When the regenerated files
already equal the branch's, nothing is pushed at all, so a long-lived drift does
not churn the branch on every push to main.

**Why `gh workflow run` after the push.** A push or PR made with the default
GITHUB_TOKEN does not trigger any workflow, so the bot PR would sit without the
required `tests` check and could not be merged. `workflow_dispatch` is the one
trigger the token IS allowed to fire, and a dispatched `tests` run posts its
checks on the branch head SHA, which is the PR's head. That needs `actions:
write`. The dispatched run also runs `docs-tests`, so the PR shows the very job
it is meant to turn green.

**Retrying a lost dispatch.** If the push happened but the dispatch failed (the
job went red after the push), the next run finds the branch already carrying the
regeneration and pushes nothing, so without more it would never dispatch again
and the PR would stay unmergeable. So when nothing was pushed and the PR already
existed, it asks whether a `tests.yml` run exists at the branch tip
(`gh api repos/<repo>/actions/workflows/tests.yml/runs?head_sha=<tip>`, readable
under `actions: write`, no `checks: read` needed) and dispatches when the count
is 0. A failed or unparseable lookup also dispatches: a duplicate run is
harmless, a missing one leaves the PR unmergeable.

**The job ends green when it opens or updates a PR.** The red is already shown by
`docs-tests` and reported by `main-health`; turning this job red as well would
say the same thing twice. It goes red only when it could not do its work.

**Exit codes.**

  0  nothing to do, or a PR was opened / refreshed / closed
  1  it could not do its work: a git or gh call failed, the mirror cannot be
     regenerated, a stray file, or the bot stood down
  2  the inputs were unusable (missing or malformed env var)

**Privacy.** This repo is public and so are its logs. The generator's own output
is echoed (its `--check` output is what names a stray file); every other command's
output is captured and discarded unless the command fails. No bare `#N` appears in
any generated text: release-please would read it as a closing reference.

PERMISSIONS (set on the job): `contents: write` to push the bot branch,
`pull-requests: write` to open, comment on and close the PR, `actions: write` to
dispatch and to list runs. No third-party action is used; `gh` and `git` only.

Layout: this file is the flow and the rationale. `_codex_mirror_git.py` holds the
single subprocess seam and the git / gh questions (`tip_is_bot_safe` lives there);
`_codex_mirror_text.py` holds the generated text.

Env: GITHUB_REPOSITORY, GITHUB_SHA, GITHUB_EVENT_NAME, RUN_URL. `gh` itself reads
GH_TOKEN. Run from the repository root with a full-depth checkout.

Usage (CI):
    python scripts/codex_mirror_pr.py
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass

from _codex_mirror_git import (  # noqa: F401
    BOT_EMAIL,
    BOT_NAME,
    CMD_TIMEOUT,
    CmdError,
    Remote,
    Runner,
    Shell,
    has_test_run,
    inspect_remote,
    open_pr,
    run_cmd,
    stand_down_already_said,
    tip_is_bot_safe,
)
from _codex_mirror_text import (  # noqa: F401
    AGENTS_DIR,
    BRANCH,
    STAND_DOWN_MARKER,
    SUBJECT,
    commit_body,
    in_sync_comment,
    pr_body,
    stand_down_comment,
)
from ci_main_health_protocol import InputError, is_stale_push


EXIT_OK = 0
EXIT_FAILED = 1
EXIT_BAD_INPUT = 2

_EVENT_RE = re.compile(r"^[a-z_]+$")
_REPO_RE = re.compile(r"^[\w.-]+/[\w.-]+$")
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


@dataclass(frozen=True)
class Context:
    """What this workflow run is."""

    repo: str
    sha: str
    event: str
    run_url: str


# ── the flow ───────────────────────────────────────────────────────────────


def close_if_moot(sh: Shell, ctx: Context, src: str) -> int:
    """`--check` is clean: close a leftover refresh PR (keeping a human's commits)."""
    pr = open_pr(sh, ctx.repo)
    if pr is None:
        print("Codex mirror is in sync and no refresh PR is open.")
        return EXIT_OK
    remote = inspect_remote(sh)
    delete = ["--delete-branch"] if remote.safe else []
    if not remote.safe:
        # Closing is harmless, deleting would destroy somebody's commits.
        print(f"::warning::{BRANCH} has commits by {remote.author}; closing the PR but keeping "
              "the branch. Delete it by hand when you no longer need them.")
    sh.exec(["gh", "pr", "close", pr, "--repo", ctx.repo, *delete,
             "--comment", in_sync_comment(src, ctx.run_url)])
    return EXIT_OK


def stand_down(sh: Shell, ctx: Context, src: str, pr: str | None, remote: Remote) -> int:
    if pr is not None and not stand_down_already_said(sh, ctx.repo, pr):
        sh.exec(["gh", "pr", "comment", pr, "--repo", ctx.repo,
                 "--body", stand_down_comment(remote.author, src, ctx.run_url)])
    print(f"::error title=Codex mirror bot stood down::The tip of {BRANCH} is not bot-safe "
          f"(latest author {remote.author}). Nothing was pushed. Merge the PR, or delete the "
          f"branch {BRANCH} so the bot can recreate it.")
    return EXIT_FAILED


def regenerate(sh: Shell) -> int | None:
    """Regenerate and stage; None on success, else the exit code to stop with."""
    gen = sh.generate()
    if gen != 0:
        print(f"::error title=Codex mirror generation failed::gen_codex_agents.py exited {gen} "
              "while writing. See the generator output above. No PR was opened.")
        return EXIT_FAILED
    again = sh.generate("--check")
    changed = sh.exec(["git", "status", "--porcelain", "--", AGENTS_DIR]).stdout.rstrip("\n")
    if again != 0 or not changed:
        paths = changed.replace("\n", " ") or "none"
        print("::error title=Codex mirror drift cannot be fixed by regenerating::After "
              f"regenerating, --check exits {again} and the paths changed under {AGENTS_DIR} "
              f"are: [{paths}]. The usual cause is a stray .toml that no charter produces (the "
              "generator never deletes files): the --check output above names it. Delete it by "
              "hand. No PR was opened.")
        return EXIT_FAILED
    sh.exec(["git", "add", "--", AGENTS_DIR])
    return None


def mirror(sh: Shell, ctx: Context) -> int:
    src = sh.out(["git", "rev-parse", "HEAD"])

    if ctx.event == "push":  # stale-run guard; fail open on an unreadable tip
        tip = sh.try_out(["gh", "api", f"repos/{ctx.repo}/commits/main", "--jq", ".sha"])
        if is_stale_push(ctx.event, ctx.sha, tip):
            print(f"::notice::{ctx.sha} is no longer the tip of main ({tip}); a newer run owns "
                  "the mirror. Nothing was done.")
            return EXIT_OK

    rc = sh.generate("--check")
    if rc == 0:
        return close_if_moot(sh, ctx, src)
    if rc != 1:
        print("::error title=Codex mirror cannot be regenerated::gen_codex_agents.py --check "
              f"exited {rc} (generator error or stale builder tiers). Regenerating cannot fix "
              "that: run python scripts/render_tiers.py, then python scripts/gen_codex_agents.py, "
              "and read the generator output above. No PR was opened.")
        return EXIT_FAILED

    stop = regenerate(sh)  # exit 1: drift. Regenerate, then prove it was enough.
    if stop is not None:
        return stop

    remote = inspect_remote(sh)
    pr = open_pr(sh, ctx.repo)
    if not remote.safe:
        return stand_down(sh, ctx, src, pr, remote)

    pushed = False
    clean = remote.tip and sh.exec(
        ["git", "diff", "--cached", "--quiet", remote.tip, "--", AGENTS_DIR], check=False
    ).returncode == 0
    if clean:
        print(f"{BRANCH} already carries this exact regeneration; not pushing again.")
    else:
        sh.exec(["git", "switch", "-C", BRANCH])
        sh.exec(["git", "-c", f"user.name={BOT_NAME}", "-c", f"user.email={BOT_EMAIL}", "commit",
                 "-m", SUBJECT, "-m", commit_body(src, ctx.run_url)], what="git commit")
        # An empty expectation after the colon means "the branch must not exist".
        sh.exec(["git", "push", f"--force-with-lease=refs/heads/{BRANCH}:{remote.tip}",
                 "origin", f"HEAD:refs/heads/{BRANCH}"])
        pushed = True

    created = pr is None
    if created:
        sh.exec(["gh", "pr", "create", "--repo", ctx.repo, "--base", "main", "--head", BRANCH,
                 "--title", SUBJECT, "--body", pr_body(src, ctx.run_url)])

    if pushed or created:
        sh.exec(["gh", "workflow", "run", "tests.yml", "--repo", ctx.repo, "--ref", BRANCH])
    elif has_test_run(sh, ctx.repo, remote.tip):
        print(f"A tests.yml run already exists at {remote.tip[:7]}; not dispatching again.")
    else:  # a previous dispatch was lost (or the lookup failed): see the module docstring
        print(f"No tests.yml run found at {remote.tip[:7]}; dispatching one.")
        sh.exec(["gh", "workflow", "run", "tests.yml", "--repo", ctx.repo, "--ref", BRANCH])
    return EXIT_OK


def _context(environ: Mapping[str, str]) -> Context:
    """Read and validate the env, or raise `InputError`."""
    keys = ("GITHUB_REPOSITORY", "GITHUB_SHA", "GITHUB_EVENT_NAME", "RUN_URL")
    missing = [k for k in keys if not environ.get(k)]
    if missing:
        raise InputError(f"missing required environment: {', '.join(missing)}")
    repo, sha, event, run_url = (environ[k] for k in keys)
    if not _REPO_RE.match(repo):
        raise InputError(f"unexpected GITHUB_REPOSITORY: {repo!r}")
    if not _SHA_RE.match(sha):
        raise InputError("GITHUB_SHA must be a full lowercase hex commit sha")
    if not _EVENT_RE.match(event):
        raise InputError(f"unexpected GITHUB_EVENT_NAME: {event!r}")
    if not run_url.startswith("https://"):
        raise InputError("RUN_URL must be an https URL")
    return Context(repo=repo, sha=sha, event=event, run_url=run_url)


def main(
    argv: list[str] | None = None,
    environ: Mapping[str, str] | None = None,
    run: Runner = run_cmd,
) -> int:
    """Entry point. `environ` and `run` are injectable so tests need no real env, git or gh."""
    del argv  # no flags; everything arrives by env.
    for stream in (sys.stdout, sys.stderr):  # git and generator text may not be ASCII
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass
    try:
        ctx = _context(os.environ if environ is None else environ)
        return mirror(Shell(run), ctx)
    except InputError as exc:
        print(f"codex-mirror: bad input: {exc}", file=sys.stderr)
        return EXIT_BAD_INPUT
    except CmdError as exc:
        print(f"::error title=Codex mirror could not do its work::{exc}")
        return EXIT_FAILED


if __name__ == "__main__":
    raise SystemExit(main())
