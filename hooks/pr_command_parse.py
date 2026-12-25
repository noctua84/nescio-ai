"""Pure parsing layer for the PR QA gate: decide whether a tool call opens a pull
request, and extract what the gate needs to evaluate it (cwd, head, base, body
text, draft flag). Knows nothing about verdicts or policy; that lives in the gate.

Two entry points:

* ``is_candidate(event)`` runs on every Bash/PowerShell call machine-wide. It is
  one precompiled regex search, never raises, and returns False on anything odd.
* ``parse(event)`` returns one ``PrRequest`` per PR creation found: ``gh pr
  create``, ``gh api .../pulls`` as a POST, or the GitHub MCP
  ``create_pull_request`` tool. ``[]`` means no PR is being created (including
  ``gh pr create --help``). ``ParseError`` is raised only when the text matches
  the ``gh pr create`` fallback regex but its structure could not be read (the
  gate then fails closed, decision D5). Any other exception propagates.

``PrRequest.body_file_text`` holds the text of ``--body-file`` for gh, and the
``body`` argument for MCP; ``PrRequest.body_text`` holds the value of ``--body`` /
``-b`` (or the ``body=`` field of ``gh api``); ``PrRequest.heredoc_text`` holds the
heredoc / here-string bodies attached to the PR command's own segment (or inside its
``--body "$(cat <<'EOF' ...)"``). The gate runs ``find_override`` on each of those and
on nothing else. A request whose ``cwd`` is ``UNKNOWN_CWD`` runs somewhere the command
text does not reveal: a ``cd`` / ``pushd`` / ``popd`` form the tracker does not follow
(``cd "$VAR"``, ``cd -``, a glob, ``pushd -n``, ``env -C``). ``cwd_changed`` says the
command changes directory anywhere. The only I/O is reading ``--body-file``. Stdlib only.
"""
from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass, replace
from pathlib import PurePosixPath

from shell_text import (  # noqa: E402
    CD_BASH, CD_PS, CHDIR_TEXT, CONTINUATION, HEREDOC_MARK, INERT, RUNNERS, SCOPE_CLOSE,
    SCOPE_OPEN, command_word, has_dir_word, join_continuations, mark_scopes,
    mentions_chdir, native_path, prog, take_heredocs, track_dir, wrapper_chdir,
)
from shell_text import UNKNOWN_CWD  # noqa: E402,F401  (re-exported for callers)
from shell_write_targets import _split_segments  # noqa: E402

KIND_GH_PR = "gh_pr_create"
KIND_GH_API = "gh_api"
KIND_MCP = "mcp"
KIND_UNPARSED = "unparsed"

_SHELL_TOOLS = frozenset({"Bash", "PowerShell"})
# `gh [global flags] pr create|new` (`new` is gh's alias). The gh word may be quoted
# (`"gh" pr create`) and `-R o/r` may sit before `pr`.
_PR_CREATE_TEXT = (r"gh(?:\.exe)?['\"]?\s+(?:-\S+\s+(?:[^-\s]\S*\s+)?)*pr\s+(?:create|new)\b")
# Permissive on purpose: this is only "might this be a PR creation". `gh` counts unless a
# word character, `-` or `.` precedes it, so `)gh`, `}gh`, `$(true)gh` all count while
# `ghost`, `my-gh` and `x.gh` do not. A false positive costs one `parse()` call.
_WORD_START = r"(?<![\w.-])"
_PR_CREATE = re.compile(_WORD_START + _PR_CREATE_TEXT, re.IGNORECASE)
_CANDIDATE = re.compile(
    _WORD_START + r"(?:" + _PR_CREATE_TEXT + r"|gh(?:\.exe)?\s+api\b[^\n]*\bpulls\b)",
    re.IGNORECASE,
)
_MCP_TOOL = re.compile(r"^mcp__.+__create_pull_request$")
# Decision D5: the only text that justifies ParseError.
_FALLBACK = _PR_CREATE
_PULLS_ENDPOINT = re.compile(r"(^|/)pulls/?$")
# The marker counts only as the first text on a line, never mid-prose. It is searched
# only in what feeds the PR: the parsed `--body` value, the body file, the heredocs
# attached to the PR command; never the raw command line.
# Up to three leading spaces is paragraph text in Markdown; four or more, or a tab,
# starts an indented code block, which is documentation like a fenced one.
_OVERRIDE = re.compile(r"^ {0,3}QA-Override:[ \t]*([^\r\n]*)")
# A body that is exactly `$(echo ...)` / `$(printf ...)`: the one substitution read.
_ECHO_SUBST = re.compile(r"\A\$\([ \t]*(?:echo|printf)[ \t]+(.*?)[ \t]*\)\Z", re.DOTALL)
_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
_LINE_BREAK = re.compile(r"\r\n|\r|\n")
_OVERRIDE_TAIL = re.compile(r"""(?:[\s"')]|\bEOF)+$""")
_BODY_FILE_CAP = 2_000_000

# `gh pr create` flags that take a value (consumed so a value is never read as a flag).
_PR_VALUE_FLAGS = frozenset({
    "--assignee", "-a", "--base", "-B", "--body", "-b", "--body-file", "-F",
    "--head", "-H", "--label", "-l", "--milestone", "-m", "--project", "-p",
    "--recover", "--reviewer", "-r", "--template", "-T", "--title", "-t",
    "--repo", "-R",
})
_API_VALUE_FLAGS = frozenset({
    "-X", "--method", "-f", "-F", "--field", "--raw-field", "--input", "-H",
    "--header", "-q", "--jq", "-t", "--template", "--hostname", "--cache",
    "-p", "--preview",
})
_API_FIELD_FLAGS = frozenset({"-f", "-F", "--field", "--raw-field"})


class ParseError(Exception):
    """A PR creation was positively identified but its structure is unreadable."""


@dataclass(frozen=True)
class PrRequest:
    kind: str
    cwd: str
    head: str | None = None
    base: str | None = None
    body_file_text: str | None = None
    draft: bool = False
    body_text: str | None = None
    heredoc_text: str | None = None
    cwd_changed: bool = False


def is_candidate(event: dict) -> bool:
    """Cheap prefilter: one regex search, never raises."""
    try:
        name = event.get("tool_name")
        if name in _SHELL_TOOLS:
            cmd = (event.get("tool_input") or {}).get("command")
            return (isinstance(cmd, str)
                    and _CANDIDATE.search(CONTINUATION.sub("", cmd)) is not None)
        return isinstance(name, str) and _MCP_TOOL.match(name) is not None
    except Exception:
        return False


def find_override(text: str | None) -> str | None:
    """Reason from the first ``QA-Override:`` line, or None. May be empty or short.

    Only a line that starts with the marker counts (up to three leading spaces, no
    tab). A mention inside prose, backticks, a fenced code block or an indented code
    block (four or more leading spaces, or a tab) is documentation, not an override.
    """
    if not text:
        return None
    fence = ""
    for line in _LINE_BREAK.split(text):
        f = _FENCE.match(line)
        if f:
            if not fence:
                fence = f.group(1)
            elif f.group(1)[0] == fence[0] and len(f.group(1)) >= len(fence):
                fence = ""
            continue
        if fence:
            continue
        m = _OVERRIDE.search(line)
        if m:
            return _OVERRIDE_TAIL.sub("", m.group(1)).strip()
    return None


def parse(event: dict) -> list[PrRequest]:
    name = event.get("tool_name")
    tool_input = event.get("tool_input") or {}
    cwd = event.get("cwd") or os.getcwd()
    if isinstance(name, str) and _MCP_TOOL.match(name):
        return [_mcp_request(tool_input, cwd)]
    if name in _SHELL_TOOLS:
        command = tool_input.get("command")
        if isinstance(command, str):
            return _scan(command, cwd, powershell=(name == "PowerShell"))
    return []


# --- helpers -----------------------------------------------------------------

def _bare(head: str | None) -> str | None:
    """Drop an ``owner:`` prefix from a head ref."""
    if not head:
        return None
    return head.split(":", 1)[-1] or None


def _mcp_request(args: dict, cwd: str) -> PrRequest:
    def text(key: str) -> str | None:
        v = args.get(key)
        return v if isinstance(v, str) and v else None
    return PrRequest(
        kind=KIND_MCP, cwd=cwd, head=_bare(text("head")), base=text("base"),
        body_file_text=text("body"), draft=args.get("draft") is True,
    )


def changes_directory(command: str) -> bool:
    """Generous, for a command that could not be parsed: does the raw text change
    directory anywhere (``cd``, ``pushd``, ``Set-Location``, ``env -C``...)?"""
    return CHDIR_TEXT.search(command) is not None


def _scan(command: str, event_cwd: str, *, powershell: bool) -> list[PrRequest]:
    text, bodies = take_heredocs(command.replace("\x01", ""), powershell)
    text = join_continuations(text, powershell)
    if not powershell:
        text = mark_scopes(text)
    segments = _split_segments(text, powershell=powershell)
    if segments is None:
        if _FALLBACK.search(join_continuations(command, powershell)):
            raise ParseError("unbalanced quotes in a command that creates a PR")
        return []
    cwd, found, moves = event_cwd, [], False
    cd_names = CD_PS if powershell else CD_BASH
    stack: list[str] = []  # pushd/popd directory stack of the current scope
    scopes: list[tuple[str, list[str]]] = []  # (cwd, stack) saved at each open paren
    for seg in segments:
        marker = seg.strip()
        if marker == SCOPE_OPEN:
            scopes.append((cwd, list(stack)))
            continue
        if marker == SCOPE_CLOSE:
            if scopes:  # a stray `)` (a `case` pattern) has nothing to restore
                cwd, stack = scopes.pop()
            continue
        fed = [bodies[int(n)] for n in HEREDOC_MARK.findall(seg)]  # heredocs of this command
        seg = HEREDOC_MARK.sub("", seg)
        try:
            # Read backslashes before ordinary characters as path separators.
            words = shlex.split(re.sub(r"\\(?=[A-Za-z0-9._-])", "/", seg), posix=True)
        except ValueError:
            if _FALLBACK.search(seg):
                raise ParseError("unreadable segment in a command that creates a PR")
            continue
        idx = command_word(words)
        if idx >= len(words):
            continue
        cmd = PurePosixPath(words[idx].replace("\\", "/")).name.lower()
        args = words[idx + 1:]
        moves = moves or mentions_chdir(words, idx)
        # `env -C d` / `sudo -D d` run the wrapped command somewhere the tracker never sees.
        at = UNKNOWN_CWD if wrapper_chdir(words, idx) else cwd
        req = None
        if cmd in cd_names:
            cwd = track_dir(cmd, cwd, stack, event_cwd, args, powershell)
        elif cmd in ("gh", "gh.exe"):
            req = _gh(args, at)
        elif _expanded_gh(words[idx], args, at) or _hides_pr_create(words, idx):
            # Backstop: the words say a PR is created but the shape was not understood.
            req = PrRequest(KIND_UNPARSED, at)
        elif powershell and prog(words[idx]) not in INERT and has_dir_word(words):
            cwd = UNKNOWN_CWD  # `(cd repo)`, `{ cd repo }`: not the command word, not followed
        if req is not None:
            found.append(replace(req, heredoc_text="\n\n".join(fed) or None))
    return [replace(r, cwd_changed=True) for r in found] if moves else found


# A shell expansion inside a word: `${x}`, `$(...)`, `$x`, a backtick pair, a lone `$`.
_EXPANSION = re.compile(r"\$\{[^}]*\}|\$\([^)]*\)|\$\w+|`[^`]*`|\$|`")


def _expanded_gh(word: str, args: list[str], cwd: str) -> bool:
    """True when the command word carries an expansion and could run ``gh`` (``${x}gh``,
    ``"$x"gh`` once the quotes are read, ``gh$x``) and the words after it are a PR
    creation. Nothing is evaluated: bash runs ``gh`` when ``x`` is empty. Generous on
    purpose: a false positive only denies."""
    low = PurePosixPath(word.replace("\\", "/")).name.lower()
    if "$" not in low and "`" not in low:
        return False
    rest = _EXPANSION.sub("", low)
    ends = ("gh", "gh.exe")
    if not (low.endswith(ends) or rest.endswith(ends)):
        return False
    return _gh(args, cwd) is not None


def _hides_pr_create(words: list[str], idx: int) -> bool:
    """True when a segment whose command word is not gh still reads as
    ``gh [flags] pr create|new`` (an unknown wrapper, ``xargs``, ``bash -c``...)."""
    if prog(words[idx]) in INERT:
        return False
    for n, w in enumerate(words):
        if w.startswith("#"):  # the rest of the line is a comment
            words = words[:n]
            break
    runner = prog(words[idx]) in RUNNERS if idx < len(words) else False
    for g, w in enumerate(words):
        if prog(w) == "gh":
            j = g + 1
            while j < len(words) and words[j].startswith("-"):
                j += 2 if words[j] in ("-R", "--repo") else 1
            if (j + 1 < len(words) and words[j].lower() == "pr"
                    and words[j + 1].lower() in ("create", "new")):
                return True
        elif runner and g > idx and _PR_CREATE.search(w):
            return True
    return False


def _gh(args: list[str], cwd: str) -> PrRequest | None:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in ("-R", "--repo") else 1
    rest = [a.lower() for a in args[i:i + 2]]
    if rest[:1] == ["api"]:
        return _gh_api(args[i + 1:], cwd)
    if rest in (["pr", "create"], ["pr", "new"]):
        return _gh_pr_create(args[i + 2:], cwd)
    return None


def _read_body_file(path: str, cwd: str) -> str | None:
    if path == "-":
        return None
    path = native_path(os.path.expanduser(path))
    if cwd == UNKNOWN_CWD and not (os.path.isabs(path) or path.startswith("/")):
        return None  # a relative path under an unknown cwd names no file
    try:
        full = os.path.join(cwd, path)
        with open(full, encoding="utf-8", errors="replace") as fh:
            return fh.read(_BODY_FILE_CAP)
    except (OSError, ValueError):
        return None


def _body_value(value: str | None) -> str | None:
    """The body text for ``find_override``. A value that is exactly ``$(echo ...)`` or
    ``$(printf ...)`` is read as the text it prints; nothing else is evaluated."""
    if value is None:
        return None
    m = _ECHO_SUBST.match(value.strip())
    if not m:
        return value
    try:
        return " ".join(shlex.split(m.group(1), posix=True))
    except ValueError:
        return m.group(1).strip("\"'")


def _gh_pr_create(args: list[str], cwd: str) -> PrRequest | None:
    head = base = body_file = body = None
    draft = False
    i = 0
    while i < len(args):
        tok = args[i]
        i += 1
        if tok in ("--help", "-h"):
            return None
        name = val = None
        if tok in ("--draft", "-d"):
            draft = True
            continue
        if tok.startswith("--") and "=" in tok:
            name, val = tok.split("=", 1)
        elif tok in _PR_VALUE_FLAGS:
            name = tok
            if i < len(args):
                val = args[i]
                i += 1
        elif len(tok) > 2 and tok[0] == "-" and tok[1] in "HBFb":
            name, val = tok[:2], tok[2:]
        if name == "--draft":
            draft = val.lower() != "false"
        elif val is None:
            continue
        elif name in ("--head", "-H"):
            head = _bare(val)
        elif name in ("--base", "-B"):
            base = val or None
        elif name in ("--body-file", "-F"):
            body_file = val
        elif name in ("--body", "-b"):
            body = val
    text = _read_body_file(body_file, cwd) if body_file else None
    return PrRequest(KIND_GH_PR, cwd, head, base, text, draft, _body_value(body))


def _gh_api(args: list[str], cwd: str) -> PrRequest | None:
    endpoint = method = None
    fields: dict[str, str] = {}
    has_body = False
    i = 0
    while i < len(args):
        tok = args[i]
        i += 1
        name = val = None
        if tok.startswith("--") and "=" in tok:
            name, val = tok.split("=", 1)
        elif tok in _API_VALUE_FLAGS:
            name = tok
            if i < len(args):
                val = args[i]
                i += 1
        elif tok.startswith("-"):
            continue
        elif endpoint is None:
            endpoint = tok
            continue
        if name in ("-X", "--method") and val:
            method = val.upper()
        elif name in _API_FIELD_FLAGS and val is not None:
            has_body = True
            key, _, value = val.partition("=")
            fields[key] = value
        elif name == "--input":
            has_body = True
    if endpoint is None or not _PULLS_ENDPOINT.search(endpoint):
        return None
    if not (method == "POST" or (method is None and has_body)):
        return None
    draft = fields.get("draft", "").lower() == "true"
    return PrRequest(KIND_GH_API, cwd, _bare(fields.get("head")), fields.get("base") or None,
                     None, draft, _body_value(fields.get("body")))
