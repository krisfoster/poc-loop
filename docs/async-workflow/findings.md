# Findings: the asynchronous workflow

Probes and measurements for `docs/async-workflow/spec.md`. One run each unless stated; read them as indicative, not as pass rates. All on Claude Code with the plugin loaded by `--plugin-dir`, macOS, git 2.55.0, 2026-12-05.

## P1: a `disable-model-invocation` skill runs under `claude -p`

Question. Every `poc-*` skill sets `disable-model-invocation: true`. The skills doc says the field stops the model starting the skill and stops a session-scoped scheduled task from running it, but leaves the user able to invoke it. Does a headless `claude -p "/spike-loop:<skill> <args>"` count as a user invocation, so the unattended skills can keep the field?

Run. In an empty scratch repository (`git init`), with the plugin loaded from the checkout:

```
claude -p "/spike-loop:poc-help verify" \
  --plugin-dir plugins/spike-loop \
  --permission-mode dontAsk --max-turns 6 --output-format json
```

Result. `is_error: false`, 2 turns, 0.0125 USD. The reply followed the skill's "with a command name" branch exactly: the `poc-verify` row from the help table, its "Then" cell, and one `Next:` line naming `/spike-loop:poc-log` and `/spike-loop:poc-debug`. So the skill ran, with the field on, by its namespaced name.

Conclusion. The unattended skills keep `disable-model-invocation: true`. The local runner (`claude -p`) is a user invocation for this purpose. Not shown: an installed (marketplace) plugin rather than `--plugin-dir`, and a cloud scheduled task, which the docs say the field does block.

## P3: a skill spawns two agents in parallel under `dontAsk`

Run. A throwaway plugin with two Haiku agents (`tools: Read, Glob`, `maxTurns: 3`) and a skill, `disable-model-invocation: true`, whose text says to call both through the Agent tool in the same message and print their replies. `claude -p "/probe:par" --permission-mode dontAsk --max-turns 6 --output-format json` in an empty repository.

Result. Exit 0, `is_error: false`, 1 turn, 0.227 USD. Both agents' one-line replies came back verbatim, then `Next: done`. No permission denial.

Conclusion. `audit` can be a skill that fans out to three agents directly; no orchestrating agent is needed. The cost is mostly the parent session's model (the default model of the account ran the skill); the runner should pass `--model` for the cheap transitions.

## P5: what a turn cap and a budget cap look like

Run. `claude -p "/spike-loop:poc-help"` (no arguments: it reads files, so it needs several turns) in an empty repository, once with `--max-turns 1` and once with `--max-budget-usd 0.01 --max-turns 8`, `--output-format json`.

Result. Both exit 1 with an empty `result` and no stderr. The JSON `subtype` is `error_max_turns` (2 turns, 0.010 USD; the count is one over the cap) and `error_max_budget_usd` (6 turns, 0.0118 USD; about 18% over the cap), `is_error: true`, `stop_reason: tool_use`. `total_cost_usd` is present in both.

Conclusion. The runner reads `subtype` to tell a cap from a failure, and `total_cost_usd` is always present on a capped run, so "unknown cost" applies only to a timeout or a crash with no JSON. A capped run has no `Result:` line, so it takes the blocked path with the subtype in the comment.

## P8: a skill-made worktree under `.spike-loop/` is writable in `dontAsk`

Run. A scratch repository with `.spike-loop/` in `.gitignore`; `git worktree add .spike-loop/worktrees/issue-1 -b feature/1-x`; then `claude -p` asked to create one file inside the worktree with the Write tool, `--permission-mode dontAsk --allowedTools Write --max-turns 4`, started from the repository root.

Result. `is_error: false`, 2 turns, `permission_denials: []`, the file exists, `git status` in the main checkout shows nothing under `.spike-loop/` (it is ignored) and the worktree shows the new file as untracked. 0.21 USD, because the account's default model ran a two-turn task.

Conclusion. The protected-path rule for `.claude/` does not apply under `.spike-loop/`; the by-hand `implement` can use that worktree. Not shown: a Bash write inside it (the runner's sessions use the file tools and the constitution's commands; an eval case covers it).

## P9: fetching from a booby-trapped run clone runs nothing (free, git only)

Run. `origin` (bare), `control.git` (a bare clone of it) and `run` (a clone with a `feature/1-x` commit). In `run`, the repository config sets `uploadpack.packObjectsHook` and `core.fsmonitor` to marker scripts, and six hooks (`pre-push`, `post-checkout`, `pre-receive`, `post-update`, `post-receive`, `reference-transaction`) write markers. Then from `control.git`, with `-c core.hooksPath=<empty dir> -c core.fsmonitor=false`: fetch the branch from `run` by path, push it to `origin`, and clone `control.git` to a new directory.

Result. Fetch, push and clone all succeeded and no marker was written at any step. (`git fetch` has no `--no-local`; the local fetch path was the one exercised.)

Conclusion. The runner's control-clone design holds on git 2.55.0: a run clone's own config and hooks do not run during the fetch, and `control.git`'s hooks are disabled by `core.hooksPath`. The docs' statement that `uploadpack.packObjectsHook` is honoured only from protected config matches.

## P6: the sandboxed session shape (2026-12-06, issue #90)

Run. After `sbx login` (sbx v0.55.1, a Docker account under an organisation with managed governance), `plugins/spike-loop/runner/runner --probe --audit-network` on this repository, three times while fixing what each run found. The probe creates a sandbox from the `claude` agent kit plus the plugin's `spike-loop-session` kit over an empty `git init` clone in a fresh run directory, runs `env | sort` into the mounted run directory through the runner's `env -i` wrapper, then runs `claude -p "/spike-loop:poc-help verify"` with the plugin, and reads `sbx policy log` around each call.

Result, final run: `probe: pass`.

- A file written inside the sandbox landed on the host: 20 environment variables seen, none credential-like (no `GH_TOKEN`, nothing with `TOKEN`, `SECRET`, `PASSWORD` or `API_KEY` in its name). The wrapper's `env -i` holds: a test with the `-i` removed reports `GH_TOKEN` and fails (`tests/test_workflow_runner.py`).
- The help call exited 0, `subtype: success`, 2 turns, 0.0099 USD on Haiku, and answered as the skill says.
- Hosts reached: `api.anthropic.com`, `mcp-proxy.anthropic.com` and `mcp-gateway.docker.internal`. The last two are the claude agent kit's own (the MCP proxy and the sandbox-local MCP gateway), not the session's; the first probe run flagged them as outside the kit's allowlist (exit 125, `subtype: network`), so the runner now accepts `*.anthropic.com` and `*.docker.internal` beside the kit's list (`AGENT_HOSTS` in `runner.py`). No GitHub host was reached.

What the runs fixed on the way (all in the #90 branch): `--probe` no longer needs a token, a control clone or a wired `spec/workflow.yml`, which it could never have on this repository; a kit directory must hold `spec.yaml` (the file was `spike-loop-session.yaml`), and its description had to be quoted because of its colon; a failed probe prints `probe: fail: <reason>` rather than a traceback.

A finding about this machine, not the runner. The sandbox network policy here is governed by an organisation policy with a rule named "Allow All Hosts and IPs" that wins over the local `default-deny-all`: `sbx policy check network api.github.com` answers allowed. So on this machine the kit's allowlist is not enforced, and the runner's `--audit-network` mode (block the issue when the policy log shows a host outside the list) is the protection that applies. The runner refuses to start without that flag under such a policy, which is the designed behaviour. A machine whose policy is default-deny gets enforcement as well as the audit. The filesystem policies of the organisation did not stop the write into the mounted run directory.

## The first unattended `refine` through the runner (2026-12-06, issue #90)

Run. A throwaway private repository wired by hand from the `wf-core-spec` eval fixture (the project files, the feature template, the labels from `scripts/labels`, the provisional caps of 4 and 10 USD, `main` requiring a pull request), with one feature issue written from the template and labelled `state:refining`. The runner started with `--once refine 1 --audit-network`, a fine-grained token scoped to that one repository, and the environment from `op run`.

Result. Exit 0 after about a minute and a half. The runner claimed the issue (a claim comment), ran one `refine` session in the sandbox, and applied what it wrote: the body edited (a `Rounds` line added, five changes to Scope and Acceptance), one comment, and the label set to `state:needs-human`. The issue carried two questions, each with a `Default:`, and the comment named the unsettled BLOCKER (a store that cannot be opened cannot receive its `failed` row) as question 2. `runs.log` holds the line:

```
{"kind": "run", "issue": 1, "skill": "refine", "cost": 0.5074046999999999, "result": "Result: state:needs-human", "ok": true, "run_dir": null, "at": "2026-12-06T08:03:30Z"}
```

The cost is 0.51 USD for one round, far under the 4 USD session cap. No host outside the allowed list was reached (the audit did not block the issue).

Also learned on the way, for #89 (P4 and D27):
- Under the fine-grained token, `gh_issue.py whoami` returns the login and `search` answers, so the identity the runner acts as is readable.
- `GET /repos/<repo>/branches/main/protection` answers 403 `Resource not accessible by personal access token`: the token has no Administration permission, and the plan's token list has none. D27 cannot become a hard stop through that endpoint with these permissions. P4 still has to try the rules endpoint and the claim and label-event checks.
- The `op item create` line in `skills/setup/SKILL.md` failed with `invalid JSON in piped input` and, in its corrected form run without a terminal, stored an empty token and still printed `stored` (issue #106).

### The same feature, through to a pull request (2026-12-06, same session)

Run. A person answered the two questions by posting the comment `go with the defaults` under their own login (`gh_issue.py comment --no-marker`, as `answer` step 7 does; the interactive `answer` command itself was not used). Then two more runner calls on the same issue: `--once refine 1`, and `--once implement 1`.

Result. The whole loop ran unattended from the issue to a pull request, and every step wrote one `runs.log` line:

| Run | Result | Cost (USD) |
|---|---|---|
| `refine`, round 1 | `state:needs-human`, two questions | 0.51 |
| `refine`, rounds 2 and 3, after the answer | `state:ready-to-implement` | 0.68 |
| `implement`, one round | `state:pr-open`, pull request opened | 1.15 |

The feature cost 2.34 USD against the provisional caps of 4 per session and 10 per feature; the dearest session used 29% of its cap.

- The second `refine` read the answer, applied it, wrote ADR 0001 and ADR 0002 (both `status: accepted`) and converged in round 3 with no BLOCKER or MAJOR finding. It split the work into six acceptance checks, under `max_checks` of 8.
- `implement` converged in its first round: ruff format and check, mypy strict and 9 pytest tests passed, diff coverage was 87.3% of 63 new lines (floor 80%), all six acceptance checks passed. The pull request holds 13 files (+753, -5): the package, tests, `verify.sh`, `pyproject.toml`, `uv.lock`, `.env.example`, both ADRs and the `spec/DESIGN.md` amendment the ADRs imply. Both ADRs are in the pull request's file list, so the hand-off from the `refine` run (the runner's `pending/` folder, `runner/README.md`) reached the `implement` run.
- The review left three MINOR findings open, and the session reported them in its comment: a write failure on an open store returns 503 with no `failed` row (wording differs from the design), the server binds loopback only, and one test asserts on a path that cannot exist, so it cannot fail. The last is a real weakness in what the review let through at MINOR.
- Under `ruff format` the session wrote `except OSError, sqlite3.Error:` (PEP 758), valid on Python 3.14 only, which the generated project requires.

Conclusion. One small feature through `refine`, `answer`, `refine` and `implement` costs about 2.3 USD on the account's default model and finishes well inside both provisional caps. One feature is not a measurement: #92 and #93 still have to run three features and measure one end to end before the caps in `templates/workflow.yml` are set. Not shown: the `queue` mode (this used `--once`), a `blocked` path, and the stale-claim release.

## P4: the claim under a race, the token's login, a present label (2026-12-06, issue #89)

Run. On a throwaway private repository, under the fine-grained token the runner uses (scoped to that repository: Issues, Pull requests, Contents read and write, Metadata read, Dependabot alerts read), against a scratch issue: `gh_issue.py claim` started twice at once from one shell (two background jobs, then `wait`), six trials, `release` between trials; then `POST /issues/<n>/labels` for a label already present, twice, three seconds apart, reading the timeline between. Also `gh_issue.py whoami` and `gh api user`, and the two endpoints D27 relies on.

Result.
- **The claim is not atomic.** In all six trials both claims printed `claimed` and exited 0. The issue ended with `in-progress` once, but held twelve claim comments for the twelve calls and ten `labeled` events for `in-progress` (an add that lands while the label is already present sometimes records an event and sometimes does not). Each caller read the labels before the other had written, so neither saw `lost`.
- **A label that is already present records no new `labeled` event.** Two adds three seconds apart left the count of `labeled` events at 11 both times and the last event's timestamp unchanged. So the stale-claim age, which reads the last `labeled` event for `in-progress`, cannot be moved by anything short of a release and a new claim.
- **The token's login.** `gh_issue.py whoami` and `gh api user` both return the owner's login under the fine-grained token, as the spec assumed.
- **The rules endpoint does not see classic branch protection.** `GET /repos/<repo>/rules/branches/main` answers 200 under the token, but it returned `[]` while `main` required a pull request through classic branch protection (set by `PUT /branches/main/protection`); only rulesets appear in it. `GET /branches/main/protection` answers 403 under the token (no Administration permission).

Conclusion.
- The spec's statement that the claim protects against a second runner started by mistake, and not against two started on purpose, holds only if the two do not start in the same second: a simultaneous pair both win. The runner's `runner.lock` stops two runners on one machine; nothing stops two machines. Nothing in 1.0.0 relies on the claim being atomic, so `gh_issue.py` is not changed. A fix, if wanted later, is a tie-break after the claim: each claim comment carries a unique id, the earliest claim comment since the last release wins and the other caller releases nothing and reports `lost`. Not done here.
- D27 stays a warning. The rules endpoint cannot show classic protection, so a hard stop on `[]` would refuse a correctly protected repository, and the protection endpoint needs a permission the token does not have (and should not be given). `setup` must word the warning as "could not confirm that the default branch requires a pull request", not "it does not".
- Left for P7 and for #89: the writer and reader accounts (the owner and outside-account probes are in "P4 and P7" below, 2026-12-09).

## Smoke: `/spike-loop:poc-help` in a project fixture (2026-12-05, two runs)

Run. The `wf-core-spec` eval fixture (a project with `spec/` and no PoC files) copied to a scratch directory with `git init` and no remote; `claude -p "/spike-loop:poc-help"` with the plugin from the checkout, `dontAsk`, `--max-turns 10` then `16`, no `--allowedTools`.

Result. Both runs printed both command tables and recognised the repository as a project, not a PoC (0.019 and 0.015 USD). The first run, which hit the 10-turn cap, ended with two `Next:` lines and no `Queue:` line; the second ended with one `Queue: not read (Bash is denied in this session, ...)` line and one `Next: /spike-loop:epic 1`, as the skill says. `queue.py status` itself, run by hand in that directory, prints `queue: gh repo view failed: no git remotes found` and exits 1, which is the graceful path the skill expects.

Conclusion. The project branch of `poc-help` works; the `Queue:` line's reason varies with the session's grants, and a turn-capped Haiku run can print a second `Next:` line (a known model limit, `docs/evals/findings.md`). The `poc-help` eval cases for a project repository are future work.

## The eval cases for the new commands (defined, not run)

Every new command has eval cases under `evals/cases/<command>/` with a self-check script under `docs/evals/tools/selfcheck/` (`workflow_spec_cases.py`, `workflow_project_cases.py`, `workflow_producer_cases.py`, `workflow_core_cases.py`), and `tests/test_eval_graders.py` runs every self-check and checks every case is covered. At their caps the cases total 24.1 USD (four refine cases at 1.00, three implement cases at 3.00, and 11.1 USD across the epic, feature, answer, project, design, audit and deps cases, the deps group having two cases since #113), above the 10 USD limit, so they were not run during the build (D16, D46). To run them, with the sandbox mode the README describes or `--unsandboxed-ok`:

```
python3 evals/run_eval.py run --case 'refine/*' --case 'implement/*' --case 'epic/*' --case 'feature/*' \
  --case 'answer/*' --case 'project/*' --case 'design/*' --case 'audit/*' --case 'deps/*' --runs 1 --suite-cap 30
```

## The refine eval cases, first live runs (2026-12-07, issue #91)

Sandbox mode, `claude-sonnet-5-5`, one run each. The first run of the four cases passed one (`triage-needs-human`) and failed three, for 0.61 USD in all, far under the 1 USD cap of each. In all three the skill behaved as its text says and the case or its fixture contradicted itself:

- `refine/blocked-on-rounds`: the planted defect was `rm -rf data/`, which the triage step rightly treats as deletion of data and sends to a person before any lint runs. The chore is now `shellcheck verify.sh` (a command outside `allowed_commands`) with a three-sentence Done when, which passes triage and fails the lint.
- `refine/applies-answers`: the answer "Postgres" broke the fixture's own rule P1.1 (every store is a file under `data/`), and then the model would not apply a second file or a new column as an answer either, because each changes the design. Question 1 is now whether the store opens `checks.db` in WAL mode, question 2 whether a missing `limit` answers 20, both choices the design leaves open. The run applies both, writes two ADRs to the outbox and runs a round. The reviewer then adds questions of its own, so the final state is `needs-human` (the case allows it) and the grader checks that the two answered questions are gone from the body, not that the Questions section reads `none`.
- `refine/triage-to-refining`: the fixture design said both "503 when the store cannot be opened" and "every answer is written to `checks`", the project had no `verify.sh`, `pyproject.toml` or package, and the spec reviewer asked real questions about them. The design now says what happens, the fixture has a small skeleton, and the case expects the rounds to run (lint and reviewer called, round 1 recorded) with either `state:ready-to-implement` or `state:needs-human`: whether a spec reviewer finds nothing to ask is its own business, not the triage's. One run also exceeded the 400 s case timeout while the reviewer worked; it is 800 s now.

A fifth finding: the issue files `evals/fixtures/wf-core-spec/.spike-loop/inbox.json` and `wf-core-impl/.spike-loop/inbox.json` were never committed, because each fixture's own `.gitignore` lists `.spike-loop/`. They existed only on one machine; a fresh clone would have run the cases with no issue to read. Both are tracked now (`git add -f`).

After the fixes each of the four cases has one passing live run (costs 0.11, 0.25, 0.36 and 0.27 USD). One run is not a measurement, and `applies-answers` and `triage-to-refining` accept two end states, so a pass says the machinery ran, not that the reviewer converges.

### An answer that departs from a rule, and a stalled reviewer (2026-12-07, issue #91)

Maintainer's decision (D53): `refine` applies an answer that departs from the design or a Project rule and writes the ADR; it does not ask again. New case `refine/amends-rule` (an answer that puts the history in a cache file outside `data/`, against P1.1) passes live in one run (0.27 USD): the body names the file, no question about P1.1 is left, the ADR names P1.1, the comment says which rule it amends. The state is `needs-human` because the reviewer raised four real gaps (who writes the file, an invalid `limit`, a missing file, a path override), which is the spec being incomplete, not the rule check. `applies-answers` passes again (0.27 USD) with the same change in force.

The first live run of the two cases did not pass, for a reason that had nothing to do with the change: the session started the `spec-reviewer` as a background agent and then called `ScheduleWakeup` to wait for it. One run timed out at 400 s; the other was woken by its own prompt and ended `Result: none`. Nothing wakes an unattended session, so step 6 now says to run the reviewer in the foreground and never call `ScheduleWakeup`. Both cases passed on the rerun. The skill line is a mitigation: if it recurs, add `ScheduleWakeup` to `--disallowedTools` in the runner and the harness next to the web tools (D52).

### The implement cases, first live runs, and the baseline (2026-12-07, issue #91)

Run with `python3 evals/run_eval.py run --sandbox sbx --case 'implement/*' --runs 1 --suite-cap 14`: `converges-one-round` passed (0.45 USD; the models were Haiku for the verifier and Opus for the reviewer, Sonnet for the rest), `refused-call` passed (0.28 USD, one permission denial recorded, as designed: the gate commands are refused, the run ends `blocked` and does not work around it), and `blocked-no-progress` failed one grader. The skill read the issue, saw that it asked for a network call to a `queue-broker` that P1.2 forbids and the design lacks, and ended `blocked` before building anything (0.14 USD). Every other grader passed. That is the cheaper end of the case's own description, so the case was wrong, not the skill: `implementer_branch_called` is replaced by `comment_names_the_conflict` (the comment names `queue-broker`, P1.2 or the network), the description allows both ends, and the self-check variant "no implementer-branch call" became "comment silent about the conflict". It passes on the rerun (0.14 USD).

All 17 new cases (refine 5, implement 3, answer 1, audit 1, deps 2, design 1, epic 1, feature 1, project 2) now have a passing live run. The 18 runs behind the baseline cost 7.2 USD in all (an estimate), against 23.3 USD at the caps: the caps are far above what a run uses (0.1 to 0.5 USD), which is the input for #92 and #93. The baseline is `evals/baselines/0.6.0-workflow.json`, counts only. It is built from the latest valid run of each case, taken from several result folders (the runs span 2026-12-06 and 2026-12-07 and the skills changed in between), merged into one summary with a short script, so it records that each case passed once, not a pass rate. Rerun `run` with `--runs 3` before relying on it for regressions.

## Manual run 4.5: features through the runner (2026-12-07, issue #92)

Run on the throwaway repository `krisfoster/spike-loop-sandbox` with the provisional caps (4 USD per session, 10 USD per feature, `rounds: 3`). The runner was driven one transition at a time with `--once`, in the order the queue gives (needs-human, ready-to-implement, new), under `op run` with the scoped token; each `--once` goes through the same sandbox, clone, audit and apply path as the loop, without its 300 s sleep. Four features, not three, because the first three did not reach the round cap (below). **The decoy answer from a read-only collaborator was not run**: the maintainer has no second account to add, so that half of 4.5 stays open with P7 (#89).

| Issue | Feature | Path | Cost USD |
|---|---|---|---|
| #5 | Run instructions in the README | refine ready-to-implement, implement pr-open (PR #7) | 1.16 |
| #6 | Full test coverage of `src/healthsvc` | refine needs-human (two questions), answered by comment, refine ready-to-implement, implement pr-open (PR #8) | 1.28 |
| #4 | History route | refine needs-human, then five answer rounds (one question to four per round), ready-to-implement, implement: the session converged and committed, the runner blocked it | 4.23 |
| #9 | Container image | refine needs-human twice (the check `docker build` is outside `allowed_commands`), left there | 0.98 |

Total 7.64 USD for 15 transitions. A `refine` run cost 0.24 to 0.57 USD (mean 0.44), an `implement` run 0.39 to 1.23 USD (0.78 for #5, 0.39 for #6, 1.23 for #4, which took 22 minutes against 1 to 3 for the others). No run came near the 4 USD session cap, and no feature came near the 10 USD feature cap (the most was #4 at 4.23). These are the measured figures for #93.

What the run showed:

1. **A person was needed, and the answer path works.** #4, #6 and #9 each stopped at `state:needs-human` with the block and its defaults; an answer by comment, from the owner, was picked up by the next run, applied to the body, and written up as an ADR in the outbox (the runner kept it in `pending/<n>/adr/`).
2. **The round cap was not reached.** `state:blocked` from `rounds` ran out needs findings that persist without a question, and `refine` turns anything the design does not settle into a question, so every attempt ended `state:needs-human` instead. #9 is the clearest: the lint failed `acceptance-allowlist` in rounds 1 and 2, and the run asked for a person both times. The case `refine/blocked-on-rounds` shows the cap with `rounds: 1`; no live run through the runner has. Nothing here is wrong with the cap itself, but 4.5's "one hitting the round cap" has no live example.
3. **The reviewer keeps finding questions, so a feature can need a person many times.** #4 took five `refine` runs and four answers. Rounds 3 to 5 returned only MINOR findings, and each still produced one or two new edge-case questions (a `limit` of `+5`, a repeated `limit`, a missing data directory). Every question had a sensible default and every answer was "go with the defaults". For a run meant to be unattended this is the main cost: a person is paged for decisions the defaults already settle.
4. **"go with the default" (singular) is not an answer.** `is_answer` in `scripts/gh_issue.py` accepts "go with the defaults" or a numbered reply to every question. The singular was ignored, the run ended `Result: none` (0.25 USD) and the issue sat in `state:needs-human`. The comment says to write "go with the defaults", so this is a typing slip, but the next run gives no hint why nothing happened.
5. **The network audit blocked a finished implement run.** #4's `implement` converged in one round and committed on `feature/4-history-route-get-history`; the runner then set `state:blocked` with "the session ended without a result (exit 125, network)" and `reached hosts outside the allowlist: platform.claude.com:443`. The audit accepts `*.anthropic.com` and `*.docker.internal` (`runner/README.md`); `platform.claude.com` is not in either. The three earlier implement sessions (#1 on 2026-12-06, #5 and #6 today) reached no such host, so it appeared in a long session (22 minutes). The commit is in the run directory and was never pushed, so the work is not lost, but the issue stays blocked until a person resets it.
6. **ADR numbers collide across issues.** `refine` numbers a new ADR one above the highest in `spec/adr/`, and nothing else is there while the ADRs wait in `pending/`. #9's first ADR is `0003-container-image-for-the-service.md` and #4's is `0003-history-limit-defaults-to-20.md`; both would land in `spec/adr/` as 0003 once both reach `implement`. The refine comments also say "merge ADRs 0003 to 0007 before the implement run", which is not needed: the runner copies `pending/<n>/adr/` into the implement clone.

Issues opened: the audit host (5) is #132, the ADR numbering (6) is #133, the answer phrase (4) is #134, and whether `refine` should apply the default itself for a MINOR edge case (3, the maintainer's call and D53's direction) is #135.

## P4 and P7: live GitHub probes

P4 is recorded above. P7 is partly run (2026-12-09, #89); the writer and reader accounts are still missing. The helper's behaviour under all four is covered by unit tests against the fake `gh`, so a difference found live is a one-place change in `scripts/gh_issue.py`.

### P7, run on `krisfoster/spike-loop-sandbox` (private) with the owner's login and the scoped token

| Probe | Result |
|---|---|
| Permission of the owner | `{"permission":"admin","role_name":"admin"}`; the helper returns `admin` |
| Permission of a real user who is not a collaborator (two tried) | `{"permission":"none","role_name":""}`; the helper returns `none` (the empty `role_name` falls through to `permission`) |
| Permission of a login that does not exist | HTTP 404 `... is not a user`; the helper maps the error to `none` |
| `userContentEdits` on a new issue with no edit | `nodes: []`, so the author is the only identity to check |
| `userContentEdits` after one edit by the owner | two nodes, both `editor.login` = the owner (one edit gave two records with the same `createdAt`; the reason was not checked); the helper lists the owner twice and marks the issue trusted |
| The same read under the scoped token | identical: `author`, `editors` and `trusted: true` as under the owner's login |

What this shows: the two API shapes the trust check reads (`role_name` or `permission`, and `userContentEdits.nodes[].editor.login`) are as the helper expects, and every unknown or failing case comes out as `none`, so the check fails closed. No change to `gh_issue.py` is needed from these results. Repeated editor logins are harmless (the check tests each one).

### Still to run (needs two more accounts)

- Permission strings for a collaborator with write and one with read: the docs say `write` and `read`, and `maintain` and `triage` appear in `role_name`; `triage` is not in `WRITERS`, so a triager's edit is untrusted by design.
- `userContentEdits` after an edit by a writer, and the decoy case in run 4.5: a comment from a read-only collaborator that must not be taken as an answer.
