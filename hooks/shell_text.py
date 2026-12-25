"""Policy-free shell-text helpers for the PR command parser: take out heredocs and
here-strings, join line continuations, mark subshell scopes, find the real command
word past wrappers and shell keywords, and follow ``cd``. Knows nothing about PRs or
``gh``; that lives in ``pr_command_parse``. Segment splitting itself lives in
``shell_write_targets``. Stdlib only.
"""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import PurePosixPath

from shell_write_targets import _WRAPPERS  # noqa: E402

_DURATION = re.compile(r"^\d+(?:\.\d+)?[smhd]?$")
_ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
# `<<` only when it is not part of a here-string `<<<`, which has no body.
_HEREDOC = re.compile(r"(?<!<)<<(?!<)-?[ \t]*(['\"]?)([A-Za-z_][\w-]*)\1")
_PS_HERESTRING = re.compile(r"@(['\"])[ \t]*\r?\n(.*?)\r?\n\1@", re.DOTALL)
_MSYS_DRIVE = re.compile(r"^/([A-Za-z])(/|$)")
# Prefilter widening: drop `\<newline>` (bash) and backtick-newline (PowerShell) so a
# command split over lines still reads as one.
CONTINUATION = re.compile(r"[\\`]\r?\n")
_NEWLINE = re.compile(r"\r?\n")
# Scope markers `mark_scopes` puts between segments; `\x01` is stripped from the
# command first, so user text cannot forge one.
SCOPE_OPEN = "\x01SCOPE_OPEN"
SCOPE_CLOSE = "\x01SCOPE_CLOSE"
# `take_heredocs` leaves `\x01HD<n>\x01` where body n was, so a segment can tell which
# bodies feed its command. Callers strip `\x01` from the command first.
HEREDOC_MARK = re.compile("\x01HD(\\d+)\x01")

# Words that may precede the command word at the start of a segment.
_SHELL_KEYWORDS = frozenset({"if", "then", "elif", "else", "do", "while", "until",
                             "!", "{", "("})
_ALL_WRAPPERS = _WRAPPERS | {"timeout", "ionice", "stdbuf", "setsid"}
# Wrapper flags that consume the next word as their value.
_WRAPPER_VALUE_FLAGS = {
    "nice": frozenset({"-n", "--adjustment"}),
    "env": frozenset({"-u", "--unset", "-C", "--chdir", "-S"}),
    "timeout": frozenset({"-s", "--signal", "-k", "--kill-after"}),
    "sudo": frozenset({"-u", "-g", "-h", "-p", "-C", "-D", "-R", "-T", "-U"}),
    "ionice": frozenset({"-c", "-n", "-p"}),
    "stdbuf": frozenset({"-i", "-o", "-e"}),
}
# Commands that only print or search their arguments: `gh pr create` among their
# words is text, not a command.
INERT = frozenset({"echo", "printf", "grep", "egrep", "fgrep", "rg", "ag", "man",
                   "which", "whereis", "type", "help"})
# Commands that run their arguments as shell text or as a command line.
RUNNERS = frozenset({"bash", "sh", "zsh", "dash", "ksh", "fish", "eval", "xargs",
                     "pwsh", "powershell", "cmd", "su", "watch", "ssh", "parallel",
                     "invoke-expression", "iex", "invoke-command", "icm"})
CD_BASH = frozenset({"cd", "pushd", "popd"})
CD_PS = frozenset({"cd", "pushd", "popd", "chdir", "sl", "set-location", "push-location",
                   "pop-location"})
_PUSH = frozenset({"pushd", "push-location"})
_POP = frozenset({"popd", "pop-location"})
# The working directory when the command moves it somewhere that cannot be read from
# the text (`cd "$VAR"`, `cd -`, an untracked `popd`). Never a real path: callers must
# check for it before handing a cwd to git or the filesystem.
UNKNOWN_CWD = "\x01UNKNOWN_CWD"
# A target the shell would expand or compute, so the text does not name the directory.
_UNREADABLE_TARGET = re.compile(r"[$`(){*?\[]")
_REDIRECT = re.compile(r"^(?:\d*|&)(?:>>?|<)(.*)$")
# A directory-changing word inside a string a runner executes (`bash -c 'cd x && …'`).
CHDIR_TEXT = re.compile(
    r"(?<![\w.$-])(?:cd|pushd|popd|chdir|sl|set-location|push-location|pop-location)(?![\w.-])"
    r"|\b(?:env|sudo)\b[^;&|\n]*?\s(?:-C|-D|--chdir)", re.IGNORECASE)


def prog(word: str) -> str:
    """Lower-cased program name of a command word: no directory, no ``.exe``."""
    name = PurePosixPath(word.replace("\\", "/")).name.lower()
    return name[:-4] if name.endswith(".exe") else name


def command_word(words: list[str]) -> int:
    """Index of the real command word: past ``VAR=x`` prefixes, shell keywords
    (``if``, ``then``, ``!``...) and wrappers with their flags and values."""
    i, wrapper = 0, None
    while i < len(words):
        w = words[i]
        if w in _SHELL_KEYWORDS:
            i, wrapper = i + 1, None
        elif _ENV_ASSIGN.match(w):
            i += 1
        elif PurePosixPath(w.replace("\\", "/")).name.lower() in _ALL_WRAPPERS:
            i, wrapper = i + 1, PurePosixPath(w.replace("\\", "/")).name.lower()
        elif wrapper and w.startswith("-") and len(w) > 1:
            takes_value = w in _WRAPPER_VALUE_FLAGS.get(wrapper, ())
            i += 2 if takes_value and i + 1 < len(words) else 1
        elif wrapper == "timeout" and _DURATION.match(w):
            i, wrapper = i + 1, None
        else:
            break
    return i


def take_heredocs(command: str, powershell: bool) -> tuple[str, list[str]]:
    """``(text, bodies)``: blank out heredoc / here-string bodies, which are free text
    and would otherwise unbalance quotes (an apostrophe in a PR body), and return them.
    A marker (``HEREDOC_MARK``, index into ``bodies``) sits right after each heredoc
    operator, so the segment it lands in is the command the body feeds. A heredoc with
    no terminator line is left alone."""
    bodies: list[str] = []
    if powershell:
        def blank(m: re.Match) -> str:
            bodies.append(m.group(2))
            return f"''\x01HD{len(bodies) - 1}\x01"
        return _PS_HERESTRING.sub(blank, command), bodies
    out, pos = [], 0
    while True:
        m = _HEREDOC.search(command, pos)
        if not m:
            break
        eol = command.find("\n", m.end())
        if eol < 0:
            break
        word = m.group(2)
        # A line ends the heredoc only if it is the delimiter word, then optional blanks
        # and either `)` or the end of the line (a CR from CRLF input is the line end).
        # Bash 5.2 accepts `EOF)" --base main`: the substitution closes while `--base main`
        # stays part of the command. Only `<<-` strips leading tabs before the test; a
        # plain `<<` delimiter must sit at column 0, and spaces are never stripped.
        tabs = m.group(0).startswith("<<-")
        delim = re.compile(re.escape(word) + r"(?=[ \t]*\r?(?:\)|$))")
        idx, end = eol + 1, -1
        while idx <= len(command):
            nl = command.find("\n", idx)
            line_end = len(command) if nl < 0 else nl
            raw = command[idx:line_end]
            text = raw.lstrip("\t") if tabs else raw
            if delim.match(text):
                # Resume right after the delimiter word, not after the whole line: bash
                # accepts `EOF)"` (with a warning), and the `)"` still closes the
                # substitution the heredoc sits in.
                end = idx + len(raw) - len(text) + len(word)
                break
            if nl < 0:
                break
            idx = nl + 1
        if end < 0:
            pos = m.end()
            continue
        bodies.append(command[eol + 1:idx])
        out.append(f"{command[pos:m.end()]} \x01HD{len(bodies) - 1}\x01{command[m.end():eol]}")
        pos = end
    out.append(command[pos:])
    return "".join(out), bodies


def join_continuations(command: str, powershell: bool) -> str:
    """Remove line continuations (bash ``\\<newline>``, PowerShell backtick-newline,
    ``\\r\\n`` too) outside single quotes, as the shell does, so ``gh \\<nl> pr
    create`` reads as one command. Dropped, not spaced: ``g\\<nl>h`` is ``gh``."""
    esc = "`" if powershell else "\\"
    if esc not in command:
        return command
    out: list[str] = []
    quote = ""
    i, n = 0, len(command)
    while i < n:
        ch = command[i]
        if ch == esc and quote != "'" and i + 1 < n:
            m = _NEWLINE.match(command, i + 1)
            if m:
                i = m.end()
            else:
                out.append(ch + command[i + 1])
                i += 2
            continue
        if ch in "'\"":
            quote = "" if quote == ch else (quote or ch)
        out.append(ch)
        i += 1
    return "".join(out)


def mark_scopes(command: str) -> str:
    """Bash only. ``_split_segments`` drops ``(``, ``)`` and backticks, which hides
    where a subshell or command substitution ends. Put a marker segment in their
    place so ``_scan`` can restore the cwd at the close. Quote handling matches the
    splitter, so a paren inside quotes is left alone."""
    out: list[str] = []
    quote = ""
    in_tick = False
    i, n = 0, len(command)
    while i < n:
        ch = command[i]
        if quote:
            out.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < n:
                out.append(command[i + 1])
                i += 1
            elif ch == quote:
                quote = ""
        elif ch == "\\" and i + 1 < n:
            out.append(ch + command[i + 1])
            i += 1
        elif ch in "'\"":
            quote = ch
            out.append(ch)
        elif ch == "(":
            out.append(f";{SCOPE_OPEN};")
        elif ch == ")":
            out.append(f";{SCOPE_CLOSE};")
        elif ch == "`":
            out.append(f";{SCOPE_CLOSE if in_tick else SCOPE_OPEN};")
            in_tick = not in_tick
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _single_target(args: list[str], powershell: bool, flags: tuple[str, ...]) -> str | None:
    """The one literal target of a directory-changing command, or None when the form is
    not one the tracker understands. Allowlist: ``flags`` (bash) or ``-Path`` /
    ``-LiteralPath`` (PowerShell), then exactly one target with nothing the shell would
    expand (``$``, backtick, ``(``, a glob, ``~user``, ``~-``). Anything else, a bare
    command included, is None."""
    target, i = None, 0
    while i < len(args):
        a = args[i]
        i += 1
        if powershell and a.lower() in ("-path", "-literalpath"):
            if i >= len(args) or target is not None:
                return None
            target, i = args[i], i + 1
        elif a in flags and not powershell:
            continue
        elif a.startswith("-") or target is not None:  # `cd -`, `-n`, `-StackName`, `a b`
            return None
        else:
            target = a
    if not target or _UNREADABLE_TARGET.search(target):
        return None
    if target.startswith("~") and target != "~" and not target.startswith("~/"):
        return None
    return target


def _resolve(cwd: str, event_cwd: str, args: list[str], powershell: bool,
             flags: tuple[str, ...] = ("-L", "-P", "--")) -> tuple[str, bool]:
    """``(new_cwd, moved)``; ``moved`` is False when the target is not a directory. A
    form the tracker does not understand gives ``(UNKNOWN_CWD, True)``."""
    target = _single_target(_clean_args(args), powershell, flags)
    if target is None:
        return UNKNOWN_CWD, True
    target = os.path.expanduser(target)
    if os.name == "nt":
        target = _MSYS_DRIVE.sub(lambda m: m.group(1).upper() + ":/", target)
    if cwd == UNKNOWN_CWD:  # only an absolute path can resolve it again
        if not (os.path.isabs(target) or target.startswith("/")):
            return cwd, True
        new = os.path.normpath(target)
    else:
        new = os.path.normpath(os.path.join(cwd, target))
    # A failed `cd` leaves the shell where it was, and a `;` chain runs on regardless.
    return (new, True) if os.path.isdir(new) else (cwd, False)


def _clean_args(args: list[str]) -> list[str]:
    """Drop a trailing ``# comment`` and redirections (``2>/dev/null``, ``> f``)."""
    out, i = [], 0
    while i < len(args) and not args[i].startswith("#"):
        m = _REDIRECT.match(args[i])
        if m:
            i += 1 if m.group(1) else 2
        else:
            out.append(args[i])
            i += 1
    return out


def chdir(cwd: str, event_cwd: str, args: list[str], powershell: bool) -> str:
    """The cwd after ``cd args``. A bare ``cd``, and any form the tracker does not
    understand, give ``UNKNOWN_CWD``."""
    return _resolve(cwd, event_cwd, args, powershell)[0]


def track_dir(name: str, cwd: str, stack: list[str], event_cwd: str, args: list[str],
              powershell: bool) -> str:
    """The cwd after a ``cd`` / ``pushd`` / ``popd`` (or PowerShell equivalent).
    ``stack`` is the directory stack of the current scope, updated in place. Only the
    forms in ``_single_target`` are followed; any other gives ``UNKNOWN_CWD``, and a
    push or pop we cannot follow also forgets the stack."""
    if name in _POP:
        # `popd +1`, `Pop-Location -StackName s`: not followed. An empty stack is the
        # unseen part of the session's own stack.
        if stack and not _clean_args(args):
            return stack.pop()
        stack.clear()
        return UNKNOWN_CWD
    if name not in _PUSH:
        return chdir(cwd, event_cwd, args, powershell)
    new, moved = _resolve(cwd, event_cwd, args, powershell, ("--",))
    if new == UNKNOWN_CWD:  # `pushd -n x`, `pushd +1`, a bare push, a computed target
        stack.clear()
        return UNKNOWN_CWD
    if moved:  # a failed pushd pushes nothing
        stack.append(cwd)
        return new
    return cwd


def _dir_word(word: str) -> bool:
    return word.lower().strip("({@$&)};") in CD_PS


def has_dir_word(words: list[str]) -> bool:
    """True when any word is a directory-changing word, even decorated (``(cd``)."""
    return any(_dir_word(w) for w in words)


def wrapper_chdir(words: list[str], idx: int) -> bool:
    """True when a wrapper before the command word changes its directory: ``env -C d``,
    ``env --chdir=d``, ``sudo -D d``."""
    wrapper = None
    for w in words[:idx]:
        name = prog(w)
        if name in _ALL_WRAPPERS:
            wrapper = name
        elif wrapper == "env" and (w.startswith("-C") or w.startswith("--chdir")):
            return True
        elif wrapper == "sudo" and (w.startswith("-D") or w.startswith("--chdir")):
            return True
    return False


def mentions_chdir(words: list[str], idx: int) -> bool:
    """Generous: True when the segment could change directory. A directory word
    anywhere, one inside the argument string of a runner (``bash -c 'cd x && …'``), or a
    wrapper's ``--chdir``."""
    runner = idx < len(words) and prog(words[idx]) in RUNNERS
    return (has_dir_word(words) or wrapper_chdir(words, idx)
            or (runner and any(CHDIR_TEXT.search(w) for w in words[idx + 1:])))


def native_path(path: str) -> str:
    """On Windows, turn Git Bash spellings into native paths: ``/c/x`` -> ``C:/x`` and
    ``/tmp/x`` -> the temp directory (what Git Bash mounts there). No spawn."""
    if os.name != "nt":
        return path
    if path == "/tmp" or path.startswith("/tmp/"):
        return tempfile.gettempdir() + path[4:]
    return _MSYS_DRIVE.sub(lambda m: m.group(1).upper() + ":/", path)
