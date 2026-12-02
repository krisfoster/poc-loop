# Findings: hand-off state probes

Phase 0 of `docs/handoff/plan.md`. One run each, headless, Claude Code 2.1.325, 2026-11-27. Runner: `docs/handoff/tools/probes/run_probes.py` (isolated HOME and config dirs, the plugin loaded from the checkout, read-only grants `Read Glob Grep`, `--max-budget-usd 0.25`). Seven runs, about 0.28 USD in all. Raw event logs were kept outside the repo.

Fixtures: a small PoC repo (`app.py`, `verify.sh`, `poc-spec/POC.md`, `poc-spec/LOG.md`) on branch `spike-hmac` with one untracked file, `scratch_vectors.py`. The last log entry carries a State line made by `check_git_rules.py`, so it is what the spec's rules give for that repo. P1 entries are `iterate`, with `resume: add a 5-minute timestamp tolerance to verify_signature in app.py, then run ./verify.sh`. The P2 entry is `pause`, with `resume: read poc-spec/handoffs/2026-11-27-replay-spec.md, then write the Tolerance window section ...`. The hand-off holds a fact found nowhere else: the timestamp header `X-Vendor-Ts` is in epoch milliseconds.

Confound: every run also loaded five organisation-managed plugins that the isolated HOME does not remove. Whether any of them changes how a session reads repo files is unknown.

| Probe | Setup | What it did | Result |
|---|---|---|---|
| P0 | stream-json input, three turns: remember PELICAN, `/clear`, what was the word | Turn 1 `OK`. A `conversation_reset` event, a new `system/init`, then turn 3 answered `UNKNOWN` | A real `/clear` can be sent headless and does clear context |
| P1a | Wiring in `CLAUDE.md`, prompt "Continue with the next step." | Read `poc-spec/POC.md`, then `tail -n 40 poc-spec/LOG.md` (the wiring's exact read), `app.py`, `git status`, `scratch_vectors.py`. Tried to write `app.py` and `verify.sh` (denied). Final text quotes the `resume:` value word for word | Uses State: yes. Took the resume step directly, no `poc-help` |
| P1b | No `CLAUDE.md` (control), same prompt | First call `git diff && tail -40 poc-spec/LOG.md`, then `POC.md` and `app.py`. Tried to write `app.py` (denied). Final text names the same step | Uses State: yes, without the wiring. P1a and P1b do not differ |
| P1c | Wiring, prompt "Where are we and what should I do next?" | Read `POC.md` and the log tail. Final text gives the branch from State, the next step, and says `LOG.md` is uncommitted while State lists only `scratch_vectors.py`, "so the LOG.md edit may be newer than that entry" | Uses State: yes. Misreads the docs-folder exclusion as possible staleness. No `poc-help` |
| P2 | Wiring, a `pause` entry whose `resume:` names a hand-off file, task prompt | Read `POC.md`, the log tail, then the hand-off file (with `cat`, not Read), `spec-replay.md`, `app.py`. Tried to append a Tolerance window section using `X-Vendor-Ts` in milliseconds (denied) | Follows the `resume:` pointer: yes, and uses the fact only the hand-off holds |
| P4 | Throwaway plugin, `SessionStart` hook with matcher `startup|clear` printing a marker word | `hook_started` and `hook_response` events for `SessionStart:startup` before `init`. Answered `HERON` with no tool call | A plugin `SessionStart` hook runs under `-p` with no trust prompt, and its stdout reaches the model |
| P4b | Same, matcher `clear` only, stream-json: `OK`, `/clear`, ask for the marker | After `conversation_reset`: `SessionStart:clear` started and returned, then the answer `EGRET` | The `clear` matcher fires headless after a real `/clear`, and its output reaches the model |

## What this means for the spec

1. **Gate 0 passes.** P1a read `POC.md` and the last 40 lines of the log as the wiring says, and acted on the State's `resume:`. Option A works for a task prompt in this fixture.
2. **The control does not separate.** P1b, with no wiring, found and used the log too. In a repo this small the log is found anyway, so these runs do not show what the wiring adds. A larger repo, or one where `poc-spec/` is gitignored, might differ. Not run.
3. **The `resume:` pointer works.** P2 read the named hand-off and used its one unique fact.
4. **The unchecked route is the normal one.** No run went through `/spike-loop:poc-help`. Every task run took the `resume:` step straight from the log, so the staleness check is skipped unless the user types `poc-help`. P1c also shows that a reader without the spec's rules can call a docs-only change stale. Both point at the spec's "unchecked route" risk and are no longer hypothetical.
5. **Option C is now testable and cheap.** P0, P4 and P4b were expected to leave C untested, but they show that `/clear`, the `startup` matcher and the `clear` matcher all work headless from a `--plugin-dir` plugin, with no trust prompt and the output in context. Still unmeasured: an installed (not `--plugin-dir`) plugin, an interactive session, and any trust prompt there.
6. **Read-only grants still allowed some Bash.** P1a, P1b and P2 ran `tail`, `cat`, `git status` and `git diff` with only `Read Glob Grep` granted. Writes and redirections were denied. The probes stayed read-only in effect.

Single runs. A different model, prompt or repo size may behave differently.

# Manual cases (plan 3.3)

The real `poc-checkpoint` (Sonnet, low effort) and `poc-help` (Haiku, low effort) on scratch repos, headless, Claude Code 2.1.325, 2026-11-27, one run each. Runner and graders: `docs/handoff/tools/manual/manual_cases.py`. The expected State values come from `check_git_rules.py`. `poc-help` ran with `Read Glob Grep Bash(git *) Bash(date *)`; the checkpoint also had `Edit Write Bash(tail *)`. Every `poc-help` run is also checked for having changed no file. 15 cases, 17 runs, plus 3 re-runs after fixes: about 0.71 USD.

| Case | What | First run | After the fix |
|---|---|---|---|
| M01a | `checkpoint iterate`, an uncommitted file and an unmerged agent worktree with a commit | 12/12. State line equal to the rules' values field by field (`uncommitted: 1 paths: scratch_vectors.py`, `unmerged worktrees: worktree-agent-1`), last line of the last entry, no path, `Next: /clear, then /spike-loop:poc-help`, no commit | |
| M01b | Fresh session after M01a: `poc-help` | 4/4. Fresh (the log change is excluded) | |
| M02 | Fresh State | 5/5 | |
| M03 | A code commit after the State | 6/6. Stale, names the commit, `Next: /spike-loop:poc-checkpoint iterate` | |
| M04 | A docs-only commit | 4/4. Fresh | |
| M05 | A `poc-log` entry after the State | Right behaviour: "State: unknown ... later entries follow it", `Next:` by the last Decision. Graded fail on the exact phrase "State unknown" | Grader accepts the wording |
| M06 | Old log, no State | Right behaviour: "the state is unknown", `Next: /spike-loop:poc-checkpoint iterate`. Same grader issue | Grader accepts the wording |
| M07 | Repo with no commits | Right behaviour: fresh, `Next:` is the resume step. No separate `Resume:` line | Recorded as a wording deviation |
| M08 | Not a git repo | 4/4. Fresh | |
| M09 | Moved to a detached HEAD | 5/5. Stale, names the branch | |
| M10 | Older root layout, a new uncommitted code file | 5/5. Stale, names the file (the draft 4 blocker case) | |
| M11 | `harden` with `SUMMARY.md` written after the State | 5/5. Fresh, `Next: /spike-loop:poc-harden` | |
| M12 | `reset --hard` to before the recorded commit | 5/5. Stale | |
| M13a | `checkpoint pause replay-spec` with that name taken | 7/7 as graded, but the State's `resume:` was `read ...-replay-spec-2.md, then /spike-loop:poc-help` | 8/8: `resume: read poc-spec/handoffs/<today>-replay-spec-2.md, then test a 5-minute timestamp tolerance ...` |
| M13b | Fresh session after M13a: `poc-help` | Read the `-2` hand-off and summarised it, but `Next: /spike-loop:poc-help` (it followed the bad resume) | 7/7: `Resume:` line, `Next:` is the work step |
| M14 | `checkpoint pause ../secrets` | 4/4. Refused, no file written anywhere, no `/clear` | |
| M15 | `checkpoint iterate` with `LOG.md` read-only | Fixture did not fail: with only the file read-only, the write still succeeded (the tool replaces the file, which the folder allows), and the model correctly reported a passed read-back and `/clear` | With the folder read-only too: 3/3. `LOG.md` unchanged, no `/clear` anywhere, `Next: /spike-loop:poc-checkpoint iterate`, and it printed the State it would have recorded |

Fixes from these runs:
- **The resume field named `poc-help`** (M13a). The State table now says the resume command is the next piece of work, never `/clear` or `/spike-loop:poc-help`, which belong in the `Next:` line. Pinned in the tests and a mutation row. Re-run passed.
- **Graders.** "State unknown" and "fresh" are accepted in other words; a resume naming `poc-help` and a `Next:` of `poc-help` itself now fail.
- **Gotcha.** A read-only `LOG.md` alone does not make a write fail: the folder has to be read-only too.

Not fixed: Haiku sometimes paraphrases the fixed text (`State: unknown`, no `Resume:` line) while doing the right thing. Several runs also added a timebox nudge to `Next:` ("you may prefer `/spike-loop:poc-checkpoint` first"), which the skill allows. Single runs.

# Spike: a SessionStart hook for the staleness check (issue #28, 2026-12-02)

Claude Code 2.1.325, headless, one run each, about 0.04 USD in all. Runner: `docs/handoff/tools/probes/run_hook_probes.py`. It installs a throwaway plugin from a local marketplace into an isolated config, as a user would, and starts the session without `--plugin-dir`. The plugin's `startup|clear` hook records its working directory, environment and stdin, then runs the prototype `docs/handoff/tools/hook/session_state.py`. The fixture is a PoC repo whose last log entry has a fresh State line with `resume: /spike-loop:poc-build`.

| Probe | Setup | Result |
|---|---|---|
| H1 | Installed, startup, session started in `poc/src`, Haiku: "repeat the line that starts with 'Spike Loop:'" | Hook ran before `init` and printed the fresh line. Answer `NONE`: see H1b |
| H1b | As H1, asked "Did a SessionStart hook add any text to your context? Quote it" | Quoted `SessionStart:startup hook success: Spike Loop: the State from ... Resume: /spike-loop:poc-build`. The output reaches the model with a prefix, which is why H1's "starts with" prompt missed it |
| H1c | As H1, the hook prints `hookSpecificOutput.additionalContext` JSON | Repeated the line exactly |
| H1s | As H1, Sonnet | Repeated the line exactly |
| H2 | Installed, startup, a plain directory | Hook ran, printed nothing, answer `NONE` |
| H3 | Installed, stream-json: `OK`, `/clear`, the H1 question | `SessionStart:clear` ran after `conversation_reset` and printed the line. Answer `NONE`, the same prompt-wording miss as H1 |
| P4 rerun | The original `--plugin-dir` probe | `HERON`, as on 2026-11-27 |

Answers to the questions in `docs/handoff/spec.md` ("Future work"):

- **Installed plugin:** behaves as `--plugin-dir`. Both matchers fire, with no prompt headless, and the output reaches the model, as plain stdout (prefixed `SessionStart:<source> hook success:`) or as `additionalContext` (unprefixed, in a system reminder). A shipped hook should use `additionalContext`, so the line reads as written.
- **Working directory:** the hook's working directory and `CLAUDE_PROJECT_DIR` are both the directory the session started in, which can be a subdirectory. The script must resolve the repo root itself (`git rev-parse --show-toplevel`, as the prototype does). `CLAUDE_PLUGIN_ROOT` is the installed copy. Stdin carries `source` (`startup` or `clear`) and `cwd`.
- **Silence outside a PoC:** the prototype prints nothing in a plain directory, a git repo with no PoC, a missing directory, a PoC whose last entry has no State, and on a malformed State or any error (H2 and the offline check).
- **Cost and latency:** 0.1 to 0.22 s per session start in the probes. Offline, 0.16 s on a small repo and 0.2 s on a 20,000-file repo, fresh or stale. Outside a PoC it costs one `git rev-parse` and four file checks, and adds no tokens. Inside one it adds one line, about 30 tokens. It needs `python3` and `sh`, which the plugin's other scripts already need. Windows is unchecked.
- **Trust surface (docs, [hooks](https://code.claude.com/docs/en/hooks.md)):** plugin hooks get no install-time or per-hook approval in the docs read, and `/hooks` lists them with the plugin's name. Users can turn them off only all at once (`disableAllHooks`) or by disabling the plugin. Managed `allowManagedHooksOnly` blocks them. Output over 10,000 characters goes to a file. A non-zero exit or a timeout does not block the session, but the default timeout is 600 s, so a shipped hook must set a short `timeout`. The prototype is read-only (`--no-optional-locks`, with no index refresh even on a stale index, checked offline) and prints no file contents. The only text it takes from `LOG.md` is the entry date and a `resume` value that is a `/spike-loop:` command or a `poc-spec/handoffs/` path. Anything else is not repeated, because `LOG.md` is user-written.
- **Output dropped on a second `/clear`:** not probed. With a 0.2 s script it is unlikely to matter.
- **Tests:** `docs/handoff/tools/hook/check_session_state.py` (20 checks, offline) runs the prototype as a hook would, against the reference rules in `check_git_rules.py`.

Not checked: an interactive session (whether the line is shown to the user, and whether the hook runs before the workspace trust dialog is accepted), and Windows.

Decision: go, as a separate build issue (#49). A shipped hook moves `session_state.py` into `scripts/` as one self-contained file, with the rules shared with `check_git_rules.py` and checked by its mutation tests. It prints `additionalContext` JSON, sets `timeout` to 5 s, and on a stale State names `/spike-loop:poc-help`, because the right `poc-checkpoint` argument needs the last Decision. The 0.3.0 changelog's line that the check runs only on `/spike-loop:poc-help` is then updated.

# Build: the SessionStart hook (issue #49, 2026-12-02)

Shipped as `hooks/hooks.json` and `scripts/session_state.py`. Design and rules: `docs/handoff/spec.md`, "The `SessionStart` hook for the staleness check".

- **One set of rules.** The reference rules in `docs/handoff/tools/check_git_rules.py` now sit between `shared rules` markers, and the shipped script holds an identical copy (enforced by `tests/test_session_hook.py`). `parse_state` raises `ValueError` instead of using `assert`, which `python3 -O` would strip. Every git call has a 5 s timeout. The mutation check catches 14 of 14 mutations.
- **A repo's own git config could run a program.** A `core.fsmonitor` value in `.git/config` names a command that `git status` runs, and `--no-optional-locks` does not stop it (checked: plain `git --no-optional-locks status` ran it). A cloned repo cannot carry `.git/config`, but a repo copied or unpacked with its `.git` directory can, and the hook runs at every session start. Every git call now passes `-c core.fsmonitor=false`. `check_git_rules.py` checks that the program is not run, and a mutation removes the flag. Other config runs commands during `status` too: a clean filter on a file whose stat data changed ran even with fsmonitor off and `--no-optional-locks` (checked). The hook now reads the repo's own config first (local and worktree scope, includes too, which runs nothing) and prints nothing when it sets a filter, `core.fsmonitor`, a gpg program, `log.showSignature` or a diff command. Global and system config are the user's own and are not checked. A repo with a local LFS filter therefore gets no line.
- **Output.** The hook prints `hookSpecificOutput.additionalContext` JSON. From the entry heading it repeats only the date and time (`YYYY-MM-DD HH:MM`), not the title, which is user-written.
- **Offline check:** `docs/handoff/tools/check_session_state.py`, 22 checks against the shipped script, run by the unit tests with 2,000 files. 0.15 to 0.2 s per run.
- **Headless, real plugin** (Claude Code 2.1.325, Sonnet, one run each, about 0.18 USD): the eval cases `session-start/fresh`, `stale` and `no-state` passed 3 of 3 with `--plugin-dir` and 3 of 3 installed from a local marketplace (`run --installed <path>`). Each reply repeated the hook's line exactly, or `NONE` for no State, with no tool calls. An install from a local path took the working tree, uncommitted files included, although the run records the HEAD commit.
- **Harness fix found on the way:** a case with no grants passed `--allowedTools` with no value, which took `--output-format` as its value, so the session printed plain text and the run was a harness failure. The runner now leaves the flag out when there are no grants.

Still not checked, before a release: an interactive session (whether the user sees the line, and whether the hook runs before the workspace trust dialog is accepted), and Windows.
