"""The git and gh side of the Codex mirror bot: one runner seam and the questions it asks.

`Shell` wraps the single injectable subprocess seam (`run(argv)`; production
passes `run_cmd`) and turns a missing binary, a hang or a failed command into
`CmdError`. The steps below answer questions about the remote: is the bot branch
safe to overwrite, is there an open refresh PR, has the bot already stood down,
does the branch tip have a `tests.yml` run. `codex_mirror_pr.py` owns the flow
and the rationale; this module has no policy of its own beyond "fail closed when
git cannot say who wrote the tip".
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from _codex_mirror_text import BRANCH, STAND_DOWN_MARKER, clean_text
from ci_main_health_protocol import BOT_LOGINS


BOT_NAME = "github-actions[bot]"
BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"
GENERATOR = str(Path(__file__).resolve().parent / "gen_codex_agents.py")
# How far down a stack of "Update branch" merges `tip_is_bot_safe` will walk.
MAX_WALK = 20
# Every command is bounded so this can never hang a CI job.
CMD_TIMEOUT = 120

_SHA_RE = re.compile(r"^[0-9a-f]{40}$")

# The runner contract: `run(argv) -> CompletedProcess[str]`, the full argv
# including `gh` / `git` / the Python executable.
Runner = Callable[[list[str]], "subprocess.CompletedProcess[str]"]


class CmdError(Exception):
    """A command failed or could not run. The message is safe to print."""


def run_cmd(argv: list[str]) -> subprocess.CompletedProcess[str]:
    """Run `argv`, capturing text. Does not raise on a non-zero exit.

    The single subprocess seam. A missing binary raises `OSError` and a hang
    `subprocess.TimeoutExpired`; `Shell`, the only caller, translates both.
    """
    return subprocess.run(
        argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=CMD_TIMEOUT,
    )


@dataclass(frozen=True)
class Remote:
    """The bot branch on origin: its tip ("" if absent), that tip's author, safety."""

    tip: str
    author: str
    safe: bool


class Shell:
    """The runner plus the error translation every call needs."""

    def __init__(self, run: Runner) -> None:
        self.run = run

    def exec(
        self, argv: list[str], *, check: bool = True, what: str | None = None
    ) -> subprocess.CompletedProcess[str]:
        """One command. Raises `CmdError` if it cannot run, or fails and `check`."""
        if what is None:  # `gh pr list`, `gh api`, `git push`: the verb, never the arguments
            what = " ".join(argv[: 3 if argv[0] == "gh" and argv[1] != "api" else 2])
        try:
            proc = self.run(argv)
        except OSError:
            raise CmdError(f"`{what}` could not run: {argv[0]} is not installed") from None
        except subprocess.TimeoutExpired:
            raise CmdError(f"`{what}` timed out after {CMD_TIMEOUT}s") from None
        if check and proc.returncode != 0:
            detail = (proc.stderr.strip() or proc.stdout.strip() or "no detail")[:1500]
            raise CmdError(f"`{what}` failed (exit {proc.returncode}): {detail}")
        return proc

    def out(self, argv: list[str]) -> str:
        """stdout of a command that must succeed, stripped."""
        return self.exec(argv).stdout.strip()

    def try_out(self, argv: list[str]) -> str | None:
        """stdout of a best-effort command, or None if it failed in any way."""
        try:
            proc = self.exec(argv, check=False)
        except CmdError:
            return None
        return proc.stdout.strip() if proc.returncode == 0 else None

    def generate(self, *flags: str) -> int:
        """Run the generator, echo its output (it names a stray file), return its exit."""
        proc = self.exec([sys.executable, GENERATOR, *flags], check=False,
                         what=" ".join(["gen_codex_agents.py", *flags]))
        sys.stdout.write(proc.stdout or "")
        sys.stderr.write(proc.stderr or "")
        sys.stdout.flush()
        return proc.returncode


def open_pr(sh: Shell, repo: str) -> str | None:
    """The number of the open refresh PR, or None."""
    number = sh.out(["gh", "pr", "list", "--repo", repo, "--head", BRANCH, "--state",
                     "open", "--json", "number", "--jq", ".[0].number // empty"])
    if number and not number.isdigit():
        raise CmdError("`gh pr list` returned an unexpected PR number")
    return number or None


def tip_is_bot_safe(sh: Shell, commit: str) -> bool:
    """Is `commit` safe for the bot to overwrite?

    Yes if the bot authored it, or if it is GitHub's own "Update branch" merge of
    main into the branch sitting on top of a safe commit. That merge is what the
    PR page's button makes: committer "GitHub" <noreply@github.com>, exactly two
    parents, the second one already on origin/main (so it adds nothing a human
    wrote), the first the branch's previous tip. Walk first parents so repeated
    clicks stack. Anything else -- a human-authored commit, a merge made locally
    (committer is the human), a merge of a non-main commit -- is NOT safe, and so
    is a git failure along the way (fail closed). This guards against accidents,
    not forgery: a pusher can forge a committer, but anyone who can push can
    overwrite the branch anyway.
    """

    def field(fmt: str) -> str:
        return sh.try_out(["git", "log", "-1", f"--format={fmt}", commit]) or ""

    for _ in range(MAX_WALK):
        if field("%an") == BOT_NAME:
            return True
        if field("%cn") != "GitHub" or field("%ce") != "noreply@github.com":
            return False
        parents = field("%P").split()
        if len(parents) != 2:
            return False
        if sh.exec(["git", "merge-base", "--is-ancestor", parents[1], "origin/main"],
                   check=False).returncode != 0:
            return False
        commit = parents[0]
    return False


def inspect_remote(sh: Shell) -> Remote:
    """The remote's own answer (ls-remote first, not a checkout-time snapshot)."""
    ref = f"refs/heads/{BRANCH}"
    tip = ""
    for line in sh.out(["git", "ls-remote", "--heads", "origin", ref]).splitlines():
        sha, _, name = line.partition("\t")
        if name.strip() == ref and _SHA_RE.match(sha):
            tip = sha
    if not tip:
        return Remote("", "", True)
    sh.exec(["git", "fetch", "--no-tags", "origin", f"+{ref}:refs/remotes/origin/{BRANCH}"])
    author = clean_text(sh.try_out(["git", "log", "-1", "--format=%an", tip]) or "")
    return Remote(tip, author, tip_is_bot_safe(sh, tip))


def stand_down_already_said(sh: Shell, repo: str, pr: str) -> bool:
    """Has a bot comment on the PR already carried the marker? Unreadable means no."""
    logins = ",".join(f'"{login}"' for login in sorted(BOT_LOGINS))
    bodies = sh.try_out([
        "gh", "pr", "view", pr, "--repo", repo, "--json", "comments", "--jq",
        f".comments[] | select(.author.login | IN({logins})) | .body",
    ])
    return STAND_DOWN_MARKER in (bodies or "")


def has_test_run(sh: Shell, repo: str, tip: str) -> bool:
    """Is there a `tests.yml` run at `tip`? A failed or garbled lookup says no."""
    count = sh.try_out(["gh", "api", f"repos/{repo}/actions/workflows/tests.yml/runs"
                        f"?head_sha={tip}", "--jq", ".total_count"])
    return bool(count and count.isdigit() and int(count) > 0)
