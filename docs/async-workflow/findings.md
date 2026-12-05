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

## P6: the sandboxed session shape (not run)

`sbx` is installed (v0.55.1) but the daemon is not signed in to Docker on this machine (`sbx policy check` and `sbx ls` answer "not signed in"), and signing in is the maintainer's step. The probe is written up in the plan; the runner's sandbox code follows `evals/harness/sandbox.py` (create with `--skills off --static-mcp none`, one mount, `exec` with `env -i` and the proxy variables kept), which that harness has run (`docs/evals/spike-findings.md`). Run P6 before the first unattended session: `sbx login`, then `plugins/spike-loop/runner/runner --probe` (see the runbook).

## Smoke: `/spike-loop:poc-help` in a project fixture (2026-12-05, two runs)

Run. The `wf-core-spec` eval fixture (a project with `spec/` and no PoC files) copied to a scratch directory with `git init` and no remote; `claude -p "/spike-loop:poc-help"` with the plugin from the checkout, `dontAsk`, `--max-turns 10` then `16`, no `--allowedTools`.

Result. Both runs printed both command tables and recognised the repository as a project, not a PoC (0.019 and 0.015 USD). The first run, which hit the 10-turn cap, ended with two `Next:` lines and no `Queue:` line; the second ended with one `Queue: not read (Bash is denied in this session, ...)` line and one `Next: /spike-loop:epic 1`, as the skill says. `queue.py status` itself, run by hand in that directory, prints `queue: gh repo view failed: no git remotes found` and exits 1, which is the graceful path the skill expects.

Conclusion. The project branch of `poc-help` works; the `Queue:` line's reason varies with the session's grants, and a turn-capped Haiku run can print a second `Next:` line (a known model limit, `docs/evals/findings.md`). The `poc-help` eval cases for a project repository are future work.

## The eval cases for the new commands (defined, not run)

Every new command has eval cases under `evals/cases/<command>/` with a self-check script under `docs/evals/tools/selfcheck/` (`workflow_spec_cases.py`, `workflow_project_cases.py`, `workflow_producer_cases.py`, `workflow_core_cases.py`), and `tests/test_eval_graders.py` runs every self-check and checks every case is covered. At their caps the cases total 23.3 USD (four refine cases at 1.00, three implement cases at 3.00, and 10.3 USD across the epic, feature, answer, project, design, audit and deps cases), above the 10 USD limit, so they were not run during the build (D16, D46). To run them, with the sandbox mode the README describes or `--unsandboxed-ok`:

```
python3 evals/run_eval.py run --case 'refine/*' --case 'implement/*' --case 'epic/*' --case 'feature/*' \
  --case 'answer/*' --case 'project/*' --case 'design/*' --case 'audit/*' --case 'deps/*' --runs 1 --suite-cap 30
```

## P4 and P7: live GitHub probes (not run)

Left to the maintainer (D15, D30): they need a throwaway repository and three accounts. The helper's behaviour under them is covered by unit tests against the fake `gh`, so a difference found live is a one-place change in `scripts/gh_issue.py`.
