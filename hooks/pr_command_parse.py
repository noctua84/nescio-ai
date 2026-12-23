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
``body`` argument for MCP, so the gate can run ``find_override`` on it either way.
The only I/O is reading ``--body-file``. Stdlib only.
"""
from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass
from pathlib import PurePosixPath

from shell_write_targets import _WRAPPERS, _split_segments  # noqa: E402

KIND_GH_PR = "gh_pr_create"
KIND_GH_API = "gh_api"
KIND_MCP = "mcp"
KIND_UNPARSED = "unparsed"

_SHELL_TOOLS = frozenset({"Bash", "PowerShell"})
_CANDIDATE = re.compile(
    r"(?:^|[\s;&|(`'\"/\\])gh(?:\.exe)?\s+(?:pr\s+create\b|api\b[^\n]*\bpulls\b)",
    re.IGNORECASE,
)
_MCP_TOOL = re.compile(r"^mcp__.+__create_pull_request$")
# Decision D5: the only text that justifies ParseError.
_FALLBACK = re.compile(r"(^|[\s;&|(/\\])gh(\.exe)?\s+pr\s+create\b", re.IGNORECASE)
_PULLS_ENDPOINT = re.compile(r"(^|/)pulls/?$")
_OVERRIDE = re.compile(r"QA-Override:[ \t]*([^\r\n]*)")
_OVERRIDE_TAIL = re.compile(r"""(?:[\s"')]|\bEOF)+$""")
_ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_][\w-]*)\1")
_PS_HERESTRING = re.compile(r"@(['\"])[ \t]*\r?\n.*?\r?\n\1@", re.DOTALL)
_MSYS_DRIVE = re.compile(r"^/([A-Za-z])(/|$)")
_BODY_FILE_CAP = 2_000_000

_CD_BASH = frozenset({"cd", "pushd"})
_CD_PS = frozenset({"cd", "pushd", "chdir", "sl", "set-location", "push-location"})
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


def is_candidate(event: dict) -> bool:
    """Cheap prefilter: one regex search, never raises."""
    try:
        name = event.get("tool_name")
        if name in _SHELL_TOOLS:
            cmd = (event.get("tool_input") or {}).get("command")
            return isinstance(cmd, str) and _CANDIDATE.search(cmd) is not None
        return isinstance(name, str) and _MCP_TOOL.match(name) is not None
    except Exception:
        return False


def find_override(text: str | None) -> str | None:
    """Reason from the first ``QA-Override:`` line, or None. May be empty or short."""
    if not text:
        return None
    m = _OVERRIDE.search(text)
    if not m:
        return None
    return _OVERRIDE_TAIL.sub("", m.group(1)).strip()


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


def _command_word(words: list[str]) -> int:
    """Index of the real command word: past ``VAR=x`` prefixes and wrappers."""
    i, wrapped = 0, False
    while i < len(words):
        w = words[i]
        if _ENV_ASSIGN.match(w):
            i += 1
        elif PurePosixPath(w.replace("\\", "/")).name.lower() in _WRAPPERS:
            i, wrapped = i + 1, True
        elif wrapped and w.startswith("-") and len(w) > 1:
            i += 1
        else:
            break
    return i


def _strip_heredocs(command: str, powershell: bool) -> str:
    """Blank out heredoc / here-string bodies, which are free text and would
    otherwise unbalance quotes (an apostrophe in a PR body). A heredoc with no
    terminator line is left alone."""
    if powershell:
        return _PS_HERESTRING.sub("''", command)
    out, pos = [], 0
    while True:
        m = _HEREDOC.search(command, pos)
        if not m:
            break
        eol = command.find("\n", m.end())
        if eol < 0:
            break
        delim = re.compile(re.escape(m.group(2)) + r"[\s)\"']*$")
        idx, end = eol + 1, -1
        while idx <= len(command):
            nl = command.find("\n", idx)
            line_end = len(command) if nl < 0 else nl
            if delim.fullmatch(command[idx:line_end].strip()):
                end = line_end
                break
            if nl < 0:
                break
            idx = nl + 1
        if end < 0:
            pos = m.end()
            continue
        out.append(command[pos:eol])
        pos = end
    out.append(command[pos:])
    return "".join(out)


def _chdir(cwd: str, event_cwd: str, args: list[str], powershell: bool) -> str:
    target = None
    i = 0
    while i < len(args):
        a = args[i]
        if powershell and a.lower() in ("-path", "-literalpath") and i + 1 < len(args):
            target = args[i + 1]
            break
        if a == "-" or not a.startswith("-"):
            target = a
            break
        i += 1
    if not target or target == "-" or "$" in target:
        return event_cwd
    target = os.path.expanduser(target)
    if os.name == "nt":
        target = _MSYS_DRIVE.sub(lambda m: m.group(1).upper() + ":/", target)
    return os.path.normpath(os.path.join(cwd, target))


def _scan(command: str, event_cwd: str, *, powershell: bool) -> list[PrRequest]:
    segments = _split_segments(_strip_heredocs(command, powershell), powershell=powershell)
    if segments is None:
        if _FALLBACK.search(command):
            raise ParseError("unbalanced quotes in a command that creates a PR")
        return []
    cwd, found = event_cwd, []
    cd_names = _CD_PS if powershell else _CD_BASH
    for seg in segments:
        try:
            # Read backslashes before ordinary characters as path separators.
            words = shlex.split(re.sub(r"\\(?=[A-Za-z0-9._-])", "/", seg), posix=True)
        except ValueError:
            if _FALLBACK.search(seg):
                raise ParseError("unreadable segment in a command that creates a PR")
            continue
        idx = _command_word(words)
        if idx >= len(words):
            continue
        cmd = PurePosixPath(words[idx].replace("\\", "/")).name.lower()
        args = words[idx + 1:]
        if cmd in cd_names:
            cwd = _chdir(cwd, event_cwd, args, powershell)
        elif cmd in ("gh", "gh.exe"):
            req = _gh(args, cwd)
            if req is not None:
                found.append(req)
    return found


def _gh(args: list[str], cwd: str) -> PrRequest | None:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in ("-R", "--repo") else 1
    rest = [a.lower() for a in args[i:i + 2]]
    if rest[:1] == ["api"]:
        return _gh_api(args[i + 1:], cwd)
    if rest == ["pr", "create"]:
        return _gh_pr_create(args[i + 2:], cwd)
    return None


def _read_body_file(path: str, cwd: str) -> str | None:
    if path == "-":
        return None
    try:
        full = os.path.join(cwd, os.path.expanduser(path))
        with open(full, encoding="utf-8", errors="replace") as fh:
            return fh.read(_BODY_FILE_CAP)
    except (OSError, ValueError):
        return None


def _gh_pr_create(args: list[str], cwd: str) -> PrRequest | None:
    head = base = body_file = None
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
        elif len(tok) > 2 and tok[0] == "-" and tok[1] in "HBF":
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
    text = _read_body_file(body_file, cwd) if body_file else None
    return PrRequest(KIND_GH_PR, cwd, head, base, text, draft)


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
                     None, draft)
