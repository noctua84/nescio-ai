# Hooks

Five hooks, all wired into `~/.claude/settings.json` by `install.py`. They
come in two kinds:

- **Observational** — the `Stop` and `SessionStart` hooks describe what
  happened, never what should happen next, and never block a turn or judge it.
- **Guardrails** — three `PreToolUse` hooks deny a tool call before it runs.
  Two of them target one specific agent, turning a rule its charter states into
  enforcement; every other agent passes straight through. The third, the
  pre-PR QA gate, is global: it applies to every agent in every repo.

This page describes what each one does or writes, how long its data stays, and
how to turn it off.

## Stop — `record_stop.py`

Fires once per turn, asynchronously, as the Stop event. It appends one JSONL
line to `<$CLAUDE_CONFIG_DIR or ~/.claude>/learning-trail/<repo_key>.jsonl` and
exits — always, and fast. This file is machine-local: it is never synced and
never committed. It is the learning loop's raw, unreviewed trail; see
[the learning loop on the homepage](index.md#the-learning-loop) for how
`/harvest-memory` later distils it into `memory/`.

### What may land in the trail

Each record carries a timestamp, the session id, a `prompt_id`, the git
worktree and repository paths, the current git branch, the transcript path —
stored verbatim as a pointer and **never opened** by this hook — and a
one-line, truncated preview of the **last assistant message**. That preview is
of the assistant's own reply, not the user's prompt, and no outcome verdict
(pass/fail, clean/flagged) is ever recorded; deriving one honestly would mean
reading the full transcript, which this hook deliberately never does.

### Redaction is best-effort

The preview is checked against a fixed list of known secret shapes — OpenAI,
Stripe, GitHub, AWS, Google, npm and Slack tokens, JWTs, PEM private-key
headers, and URL-embedded credentials. On any hit, the **whole preview** is
blanked to `[redacted]` rather than partially masked; that is a deliberately
coarse trade against trying to surgically excise just the matched substring.
Matching runs before truncation, so a secret that would otherwise straddle the
cut is still caught. A secret in a shape this list does not know is **kept as
written** — this is a known-patterns filter, not a guarantee that no secret
ever reaches the trail.

### Retention is a floor, not a cap

Pruning only runs opportunistically, once a trail file grows past a size
threshold — it is never scheduled, and it never runs on every turn. When it
does run, a record is dropped only if it is **both** older than 14 days **and**
already covered by the repo's harvest watermark. Un-harvested records are kept
**regardless of age**, bounded only by an absolute ceiling on total record
count so that a trail that is never harvested still cannot grow without
bound. Malformed lines, and records whose timestamp cannot be parsed, are
always dropped. In short: nothing is guaranteed to disappear after 14 days —
that number is the earliest a record becomes eligible for pruning, not a
promise that it will be gone by then.

### Deleting or disabling it

The trail is one machine-local file plus a watermark sibling; delete or
truncate `<config>/learning-trail/<repo_key>.jsonl` and
`<config>/learning-trail/<repo_key>.watermark` directly — nothing else holds a
copy. To stop the hook firing at all, remove the `Stop` entry that
`install.py` wrote into `~/.claude/settings.json`.

## SessionStart — `harvest_nudge.py`

Fires synchronously at session start (on `startup`/`resume`, never on
`clear`/`compact`), and whatever it prints to stdout is injected as session
context. It can surface up to five independent things:

- **An unfinished harvest.** If a previous `/harvest-memory` run finished
  without stamping its watermark, a `.harvest-pending-<repo_key>` marker is
  left behind, and this hook reports it. This takes priority over the count
  nudge below for the same repo.
- **Un-harvested records.** If the number of trail records newer than the
  repo's watermark reaches `CLAUDE_HARVEST_NUDGE_THRESHOLD` (default `20`),
  the hook prints a one-line reminder to run `/harvest-memory`. Set the
  environment variable to change the threshold.
- **A fired or near-fired ADR 0002 memory trigger.** The hook shells out to
  `scripts/check_memory_triggers.py` against the current repo's `memory/` and
  prints at most two lines naming any trigger that has fired, or — only when
  none has — any trigger nearing its threshold.
- **A dream is due** (`hooks/dream_nudge.py`). One line when the last `/dream`
  for this repo is at least `CLAUDE_DREAM_NUDGE_DAYS` days old (7 if unset)
  and at least `CLAUDE_DREAM_NUDGE_SESSIONS` sessions (10 if unset) have
  ended since. If `/dream` has never run here, it speaks only once
  `CLAUDE_DREAM_NUDGE_FIRST_SESSIONS` sessions (30 if unset) ended in the
  last 14 days. Sessions are counted from transcript file times; no transcript
  is opened.
- **QA overrides logged.** If the pre-PR QA gate let a pull request through
  on a `QA-Override:` since the last session in this repo, the hook
  (`hooks/qa_override_nudge.py`) prints "N QA override(s) logged since last
  session in <repo>" with up to five entries. It speaks once per new override;
  the watermark is `overrides.seen` in the gate's store (see
  [Where the data lives](#where-the-data-lives)).

Every one of these degrades to silence on its own failure (a missing marker,
an unreadable trail, a trigger-script timeout) rather than raising or
suppressing the others.

### Tuning and disabling it

Set `CLAUDE_HARVEST_NUDGE_THRESHOLD` in the environment to change the
un-harvested-record threshold; it defaults to `20` if unset or unparseable.
Set `CLAUDE_DREAM_NUDGE=0` to silence only the dream reminder. The override
reminder has no switch of its own; it stays silent when nothing new has been
logged. To
stop the hook firing at all, remove the `SessionStart` entry that
`install.py` wrote into `~/.claude/settings.json`.

## PreToolUse — `check_file_guard.py`

Guards the CI-gate agent, `qa-guard` (`cato` under the philosopher theme).
Its charter says it may never edit or create the files that define the checks;
this hook enforces that by denying the tool call. It is wired with the matcher
`Edit|Write|MultiEdit|NotebookEdit|Bash|PowerShell`, so read-only tools never
pay for it, and it returns at once for any agent other than `qa-guard`.

Protected are CI workflows under `.github/workflows/`, `azure-pipelines.yml`,
`.gitlab-ci.yml`, `.pre-commit-config.yaml`, `conftest.py`, linter, type-checker
and test-runner config (`pytest.ini`, `ruff.toml`, `.flake8`, `mypy.ini`,
`setup.cfg`, `tox.ini`, `.pylintrc`, `.coveragerc`), any `Makefile`, the
`[tool.*]` tables of `pyproject.toml`, and the `scripts` object of
`package.json`. Creating a new file of a protected name is denied as well.

File tools are judged exactly: for `pyproject.toml` and `package.json` the edit
is simulated, so a change to `[project]` passes while a change under
`[tool.ruff]` is denied. Shell commands are judged best-effort: known write
forms are parsed for their targets, and any other command that mentions a
protected file is denied unless its command word is on a read-only allowlist.
This is a **tripwire, not a sandbox** — variables, globs and indirection can get
past it, and the orchestrator's `git status --porcelain` audit after the agent
returns is the backstop.

## PreToolUse — `planner_spawn_guard.py`

Guards the planner, `planner` (`plato` under the philosopher theme). Its
charter allows it to spawn only `explore` and `librarian`, but Claude Code
honours that allowlist only when the planner runs as the main thread, not as a
subagent. This hook enforces it in both cases. It is wired with the matcher
`Agent`, so it fires only on subagent spawns, and it allows a spawn only when
`subagent_type` names `explore` or `librarian`. A missing or blank
`subagent_type` would fall back to a general-purpose agent, so it is denied.

### Failure mode and disabling the guards

All three guards are synchronous and wired with `onFailure: "block"` and a
10-second `timeout`. They fail **closed**: an internal error or malformed input
exits 2, which blocks the tool call, so a broken guard stops calls rather than
silently waving them through. (The QA gate's one deliberate fail-open case is
described in its section below.) To remove a guard, delete its `PreToolUse` entry
that `install.py` wrote into `~/.claude/settings.json`. For a single PR, the
QA gate's per-PR escape is `QA-Override:`.

## PreToolUse — `pr_qa_gate.py`

Gates pull-request creation on a recorded QA verdict. Unlike the two guards
above it is not tied to one agent: it applies to every agent in every repo, once
`python install.py` has been re-run to wire it. It is wired with the matcher
`^(Bash|PowerShell|mcp__.*__create_pull_request)$` and no `if` condition; the
script's own prefilter returns before running any subprocess for a command that
is not a PR command. The prefilter is deliberately permissive: it matches `gh` or
`gh.exe` followed by `pr create` / `pr new` (or `api … pulls`) whenever the `gh` is
not preceded by a word character, `-` or `.`, so `)gh`, `$(true)gh` and `;gh` all
count while `ghost` and `my-gh` do not. A false positive costs one parse, never a
wrong allow.

It detects `gh pr create` and `gh pr new` (also with global flags such as
`gh -R owner/repo pr create`, and with a quoted `gh`), a `gh api …/pulls` POST,
and the MCP `create_pull_request` tool. Draft PRs are gated too. The command is
recognised after shell keywords (`if`, `!`, `{`, `(`, loops), after wrappers
(`nice`, `env`, `sudo`, `timeout` and similar), inside `bash -c`, `xargs` and
`eval`, and across line continuations. The `reviewer`
(`pyrrho` under the philosopher theme) writes a report headed with the commit,
tree and verdict, then runs `scripts/record_qa_verdict.py`, which stores a record
for the head tree. The gate allows the PR when any of these holds:

- **A recorded pass.** The head tree (`HEAD^{tree}`) has a `PASS` or
  `PASS_WITH_FINDINGS` record whose report still matches. A report-only commit
  on top of a recorded commit has a different tree, but the earlier verdict
  carries over to it: the delta since the verdicted tree touches only exempt
  paths.
- **A docs-only delta.** The PR delta (merge-base to head, renames counted as a
  delete plus an add) touches only files under `.sisyphus/`, `memory/` or
  `docs/`, with the extensions `.md`, `.mdx`, `.rst`, `.txt`, `.png`, `.jpg` or
  `.svg`.
- **An explicit override.** `QA-Override: <reason>`, with a reason of at least 15
  characters, in what feeds the PR and nothing else: the parsed value of `--body` /
  `-b` (or the `body=` field of `gh api`), the `--body-file` text, the MCP body, or a
  heredoc (PowerShell here-string) attached to the PR command itself, as in
  `gh pr create --body-file - <<'EOF'` or `--body "$(cat <<'EOF' … EOF)"` (the
  `)"` may sit on the terminator line, as bash allows, or on its own line). The raw
  command line is never searched, so a `QA-Override:` in a `git commit -m "…"`, in a
  heredoc fed to another command, or inside a `bash -c '…'` / `xargs` string is not an
  override. The marker counts only as the first text on a line, with at most 3 leading
  spaces and no tab, and not inside a code fence or backticks; deeper indentation is a
  Markdown indented code block and is documentation, like a fence. The reason is that
  one line, so flags after the value (`--base main`, `--title "…"`) never pad it, on
  one line or several. A body that is exactly `$(echo '…')` or `$(printf '…')` is read
  as the text it prints; nothing else is evaluated. A reason that starts with a
  placeholder such as `<reason>` does not count.

A `FAIL` verdict denies and names the report. The deny message tells the agent
to run the reviewer on the exact commit, not to route around the gate, and to
add `QA-Override:` only when the user explicitly asked for it, quoting their
words.

On Windows, a `--body-file` given as a Git Bash path (`/tmp/...`, `/c/...`) is
translated before it is read. `--base` (on the gate and on the recorder) accepts
`main`, `origin/main`, `refs/...` and a SHA; the recorder exits 2 when an
explicit base does not resolve. `--head` resolves the same way: a bare name
checks the local branch first, then `origin`; `origin/x`, `refs/...` and a SHA
also work. A head that does not resolve denies, naming the value.

### Overrides are logged and surfaced

Each override appends a JSON line to `<git-common-dir>/nescio-qa/overrides.log`.
The next session start reports new entries (see
[SessionStart](#sessionstart-harvest_nudgepy)), so an override does not pass
unseen.

### Where it fails open and where it fails closed

- **Open:** only git's own "not a git repository" answer. A working directory
  outside a git repository is allowed, with a note on stderr, but only when the
  command never changes directory. If a `cd` / `pushd` / `Set-Location` / `env -C`
  appears anywhere in the command (even one the tracker followed to a plain folder),
  the same PR command is denied as "could not tell which repository".
- **Closed:** once a command is positively identified as a PR command the gate
  does not guess. Any mention of `gh pr create` or `gh pr new` that cannot be
  parsed is denied, and so is any parser error of any kind, not only a parse
  failure: the gate treats it as an unparsed PR request. Every git failure other than "not a git repository" also
  denies with a reason: a timeout, dubious ownership, a missing working
  directory, a missing `git` binary or any other error.
- **Expansion in the command word:** `${x}gh pr create` and `"$x"gh pr create` run `gh` when `x` is empty. The gate does not evaluate the expansion; it treats the command as an unparsed PR request, checked against the session cwd's HEAD verdict (allowed only with a recorded PASS or a valid override).

A `cd` before the PR command is tracked, so the gate checks the repo the command
will run in. The tracker follows only forms it understands (an allowlist):

- `cd [-L|-P] <path>` and PowerShell `cd` / `Set-Location` / `sl` / `chdir`
  `[-Path|-LiteralPath] <path>`, where the path is a literal: no `$`, backtick,
  `(`, glob character (`*`, `?`, `[`), and `~` only as `~` or `~/…`;
- `pushd <path>` / `Push-Location <path>` with no other flags, and a bare `popd` /
  `Pop-Location` that matches a push in the same command.

Inside `( … )` or backticks a `cd` does not leak out of the subshell, and a `cd` into
a directory that does not exist keeps the previous working directory.

Anything else fails closed, because the command text does not reveal where it goes:
`cd "$VAR"`, `cd $(…)`, `cd -`, a bare `cd` (the home folder), a glob (`cd rep*`),
`cd ~-` or `~user`, `pushd -n` / `pushd +1`, a bare `pushd` / `Push-Location`,
`Push-Location -StackName s`, a `popd` with no matching `pushd`, `env -C` / `--chdir`
(and `sudo -D`) in front of `gh`, and in PowerShell a computed target
(`Set-Location (Join-Path …)`) or a directory word that is not the command word
(`(cd repo)`). A `cd` inside a string the gate cannot read also counts: a runner
string (`bash -c 'cd ../x && gh pr create'`, `sh -c`, `eval`, `xargs sh -c`,
`pwsh -c`, `cmd /c`) or a command whose quotes do not balance. The gate evaluates
such a command against no repository, whatever the session directory is. A runner
string with no `cd` in it is still evaluated at the session directory. The working
directory becomes unknown and the gate denies with a
reason saying it could not tell which repository the command runs in. A later `cd` to
an absolute literal path resolves it again; a relative one does not. `cd` to a literal
path first, or run `gh` from the repo directory (`gh -R` does not help). A valid
`QA-Override:` still allows; it is not logged, because there is no repository to log
it in. After a `cd` the gate cannot follow, a relative `--body-file` is not read (it
names no known file), so put the override inline in `--body` or give an absolute
`--body-file` path.

### Limitations

This is a **guardrail against accidental skips, not a security control.** It
does not see:

- the GitHub web UI;
- `gh` run outside Claude's tool calls, or through shell aliases and functions;
- `gh api graphql`;
- PRs opened by CI (release-please, the GitHub Action);
- pushes after a PR exists, so re-run the reviewer after pushing fixes;
- Codex, which has no hooks: there the reviewer-before-PR rule is prose only.

Known gaps in the command parser:

- `$(gh pr create)` inside double quotes is not recognised.
- `cd x | gh pr create` and `cd x & gh pr create` are not tracked for the
  working directory.
- Text piped into a shell is not detected: `echo "gh pr create" | bash` and
  `printf '…' | sh` open a PR without the gate seeing it.
- An inline override inside a nested-quote substitution, `--body "$(echo "QA-Override: …")"`,
  is not read (single quotes inside are); the gate then denies for a missing verdict.
- A heredoc counts only when it is attached to the PR command. `cat <<'EOF' | gh pr
  create --body-file -`, a heredoc written to a file by another command
  (`cat > body.md <<'EOF'`, then `--body-file body.md`: the file does not exist yet when
  the gate runs) and a PowerShell here-string assigned to a variable first
  (`$body = @'…'@`) are not read; the gate denies for a missing verdict. Put the
  override inline in `--body`, or use `--body-file - <<'EOF'`.
- A heredoc delimiter line with trailing blanks (`EOF  `) ends the body early in
  the gate, but bash does not end it there. The text bash still reads as body is
  then read as commands, and a valid `QA-Override:` in it is not seen: a false
  deny.
- A bare `EOF)` outside any `$(…)` also ends the body early in the gate, while
  bash keeps reading. Same effect: a false deny.
- A `<<` inside quotes, a comment or arithmetic (`$((1<<X))`) is taken as a
  heredoc. The gate then swallows the text up to a later line equal to the word,
  so a `gh pr create` in that text goes unseen: a false allow, for a deliberately
  crafted command only.
- A second heredoc on the same line (`cat <<'A' <<'B'`) is not tracked, so its
  body is read as command text and a `QA-Override:` in it is not seen: a false
  deny.
- A quote- and arithmetic-aware heredoc scanner is a planned follow-up.
- Only the first `QA-Override:` line is considered. A placeholder line before a
  real one denies, which fails safe.
- A rare false deny: `bash -c "git commit -m 'gh pr create'"` is read as a PR
  command.

## Where the data lives

| What | Path | Synced? | Retention |
|---|---|---|---|
| Learning trail | `<$CLAUDE_CONFIG_DIR or ~/.claude>/learning-trail/<repo_key>.jsonl` | Never | Floor of 14 days; un-harvested records survive longer, up to an absolute record cap |
| Harvest watermark | `<config>/learning-trail/<repo_key>.watermark` | Never | Until the next harvest stamps it |
| Dream watermark | `<config>/dreams/<repo_key>/last-dream.json` | Never | Until the next `scripts/dream.py` run stamps it |
| Unfinished-harvest marker | `<config>/learning-trail/.harvest-pending-<repo_key>` | Never | Until `scripts/mark_harvested.py` or `/harvest-memory` succeeds |
| QA verdict records | `<git-common-dir>/nescio-qa/<tree>.json` | Never; shared by all worktrees of a repo | Kept; a record is looked up by tree, so a changed tree needs a new one |
| QA override log | `<git-common-dir>/nescio-qa/overrides.log` | Never | Kept until you delete it |
| QA override watermark | `<git-common-dir>/nescio-qa/overrides.seen` | Never | Advanced each time the session-start reminder reports |
| UI audit store | `<git-common-dir>/nescio-qa/ui/<YYYY-MM-DD-HHMM>-<topic>/` | Never; untracked; not read by the `pr_qa_gate` hook | Never pruned automatically; screenshots, pixel diffs, aria snapshots and `server.pid` written by `ui-auditor` |

## Source

- [`hooks/record_stop.py`](https://github.com/noctua84/nescio-ai/blob/main/hooks/record_stop.py)
- [`hooks/harvest_nudge.py`](https://github.com/noctua84/nescio-ai/blob/main/hooks/harvest_nudge.py)
- [`hooks/check_file_guard.py`](https://github.com/noctua84/nescio-ai/blob/main/hooks/check_file_guard.py)
- [`hooks/planner_spawn_guard.py`](https://github.com/noctua84/nescio-ai/blob/main/hooks/planner_spawn_guard.py)
- [`hooks/pr_qa_gate.py`](https://github.com/noctua84/nescio-ai/blob/main/hooks/pr_qa_gate.py)
- [`hooks/pr_command_parse.py`](https://github.com/noctua84/nescio-ai/blob/main/hooks/pr_command_parse.py)
- [`hooks/shell_text.py`](https://github.com/noctua84/nescio-ai/blob/main/hooks/shell_text.py)
- [`hooks/qa_verdict_store.py`](https://github.com/noctua84/nescio-ai/blob/main/hooks/qa_verdict_store.py)
- [`hooks/qa_override_nudge.py`](https://github.com/noctua84/nescio-ai/blob/main/hooks/qa_override_nudge.py)
- [`scripts/record_qa_verdict.py`](https://github.com/noctua84/nescio-ai/blob/main/scripts/record_qa_verdict.py)
- [`install.py`](https://github.com/noctua84/nescio-ai/blob/main/install.py) — wires all five hooks into `~/.claude/settings.json`
- [Commands](commands.md#harvest-memory) — the `/harvest-memory` command that reads this trail
