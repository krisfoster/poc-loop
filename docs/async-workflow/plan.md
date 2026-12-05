# Plan: build the asynchronous, issue-driven workflow

Spec: `docs/async-workflow/spec.md` (draft 3, read it first). Proposal and decisions D1 to D12: `proposal.md`. Decisions taken during the build: `decisions.md`. Review record: `review.md`. Probes: `findings.md`. The orchestrators (phase guide, queue, runner, hand-overs): `orchestrators.md`. Status on 2026-12-05: R.1 and R.3 done and applied; Phases 0 (the local probes), 1, 2, 3, 4, 5 and 6 built unattended on the branch `feat-async-workflow` (unsigned commits, D47, never pushed, D14), the full test suite green; of Phase 7, the eval cases and self-checks (7.1, not run: over the 10 USD limit, D46), the changelog entry and the docs (7.4) and `issues-to-open.md` (7.5) are done, and the maintainer's steps (the live probes, 4.5, 7.2, 7.3, the release) are listed in `issues-to-open.md`. Target: 1.0.0.

## Ground rules

- Tests come before edits, and each rule a test claims is checked by mutation, as in `docs/handoff/plan.md`. Where the spec says a test parses, it parses. The maintainer asked for high deterministic test coverage: every script gets unit tests against fakes, every skill and agent a contract test, every rule a mutation row.
- Before any commit: `typos` on changed files, `gitleaks`, no em dashes, trailer `Co-Authored-By: Claude`. Never `--no-verify`, never read `.env`.
- No push, no PR, no issue created or labelled during the unattended build (D13, D14). The epics and features for this plan are written to `issues-to-open.md` for the maintainer.
- A claim about Claude Code or GitHub behaviour in a skill or doc must be true. Claims marked **(docs)** in the spec are untested until a probe runs them; a claim no probe can run during the build stays marked.
- Paid runs (D16): the cheap local probes run; the eval cases are defined with self-checks and run only if the estimated total is under 10 USD; the budget columns below say what each would cost at its cap. Each run has a `--max-budget-usd` cap: 0.50 USD for probes, 1.00 USD for most eval runs, 3.00 USD for the `implement` eval runs. Not run during the build: the live GitHub probes (P4, P7), the manual run 4.5 (about 30 USD), the measurement 7.2 and the dog-food 7.3 (about 10 USD).
- The `poc-*` skills are not edited, except `poc-help`, which gains the second table and the queue line in 5.4. The `CLAUDE.md` wiring text they write and the Paths and Shell calls rules are not edited. New skills and agents carry rule A word for word.
- Live GitHub runs, when the maintainer runs them, use a throwaway private repository, never this one, until Phase 7. Its `spec/workflow.yml` carries the provisional caps (D28).

## Order and dependencies

| Phase | Needs | Output |
|---|---|---|
| R. Independent review | drafts | R.1 and R.3 done and applied; a review of the finished diff is 7.5 |
| 0. Probes | R | The cheap local probes; the live ones left for the maintainer |
| 1. GitHub plumbing | 0 | `gh` prerequisite, `gh_issue.py`, `labels`, `spec_lint.py`, fake `gh`, `docs/issues.md` state family, the widened contract tests, the harness fields |
| 2. Specs | 1 | `spec-reviewer`, `epic`, `feature`, `refine` (with triage), `answer`, issue and ADR templates |
| 3. Implement | 1 | `implement`, `implementer-branch`, the reviewer `FINDING` line, `setup` |
| 4. Runner | 2, 3 | `runner/`: `runner`, `queue.py`, the session kit, the runbook, `queue` skill |
| 5. Project start | 1 | `project`, `design`, the Project rules section, `poc-help` second table |
| 6. Producers | 3 | `security-reviewer`, design-reviewer code mode, `audit`, `deps` |
| 7. Evals, docs, release | all | Eval cases with self-checks, the README and workflow docs, the changelog, version 1.0.0 on the branch; the paid steps left for the maintainer |

Phases 2 and 3 are independent of each other. Phase 5 can start any time after 1. Order of value: 1, 2, 3 give the whole workflow run by hand; 4 removes the typing.

## Phase R: independent review

| ID | Task | Status |
|---|---|---|
| R.1 | `reviewer` agent on the spec and this plan, given the files and not the author's conclusions | Done 2026-12-05: 4 blockers, 10 major, 1 minor |
| R.2 | Re-check each finding locally before applying it; record how each was handled in `review.md` | Done 2026-12-05 |
| R.3 | Re-review draft 2 and this plan | Done 2026-12-05: 2 blockers, 12 major, 1 minor; applied in draft 3 |

## Phase 0: probes (paid, single runs, headless)

| ID | Probe | Answers | Status |
|---|---|---|---|
| P1 | `claude -p "/spike-loop:poc-help verify" --plugin-dir ... --permission-mode dontAsk` | Does a skill with `disable-model-invocation: true` run under `-p` by its namespaced name | Done 2026-12-05, yes (`findings.md`) |
| P3 | A throwaway plugin whose skill spawns two read-only agents in parallel through the Agent tool, under `dontAsk` | That a skill can run agents in parallel for `audit`, and what the result looks like when one is refused | Build |
| P4 | `gh_issue.py claim` from two shells at once against the throwaway repo, and `gh api user` under the fine-grained PAT; whether adding a present label records a new `labeled` event | What the claim does under a race, what login the PAT reports, and whether the stale time can move without a release | Maintainer (D15) |
| P5 | `claude -p` with `--max-turns 3` on a skill that needs more, and with `--max-budget-usd 0.02` | The exit code, the JSON fields and the final text when a cap stops a run, so the runner's blocked path can parse them | Build |
| P6 | A session in a Docker Sandbox whose only mount is a run directory (a clone, a plugin copy, an inbox file), `env -i` with the explicit variable list, a kit that allows only the model API: `claude -p` on a stub skill that reads the inbox and writes an outbox, then `sbx policy log` | That the run shape works: the inbox is readable, the outbox lands on the host, no `GH_TOKEN` is in the session's environment, no GitHub host is reached or the attempt is logged | Build, if `sbx` is available on this machine |
| P7 | Issue bodies and comments on the throwaway repo from the owner, a collaborator with write, a collaborator with read and an outside account: `userContentEdits` after an edit by each, and the collaborators permission endpoint for each | That the edit history names every editor and the permission endpoint distinguishes the four as the spec assumes | Maintainer (D15, D30) |
| P8 | `git worktree add .spike-loop/worktrees/issue-1 ...` in a repo whose `.gitignore` has `.spike-loop/`, then an edit inside it under `dontAsk` | That a skill-made worktree outside `.claude/` is writable in `dontAsk` mode and the main checkout stays clean | Build |
| P9 | A run clone whose repo config sets `uploadpack.packObjectsHook` to a marker script and `core.fsmonitor` to another, fetched from a control clone with `core.hooksPath` set to an empty directory | That neither program runs during the fetch | Build, free (git only) |

Gate 0: P5, P8 and P9 recorded in `findings.md`. If P8 shows the write refused, the by-hand worktree moves outside the repository (a sibling directory named in `workflow.yml`). If P9 shows a program running, the runner fetches with `git bundle` instead.

## Phase 1: GitHub plumbing

| ID | Change |
|---|---|
| 1.1 | Tests first: `tests/test_async_workflow.py` helper, labels and lint sections, failing; `tests/fake_gh.py` (a `gh` on `PATH` that serves `api`, `issue`, `pr`, `label` and `auth` from a JSON state file and records every call) |
| 1.2 | `scripts/check-prereqs`: `gh` as a system tool with install steps for macOS, Debian or Ubuntu and Windows, and an `auth` check (`gh auth status`) reported as `gh:unauthenticated`; tests in `tests/test_check_prereqs.py` |
| 1.3 | `scripts/gh_issue.py` with the subcommands in spec section 6, every output a stable one-line or JSON form, `data:` marking, the trust checks (author, editors, permission), the claim, the marker, `apply`, `events`, `pr-state none` |
| 1.4 | `scripts/labels`: the four families and `in-progress`, `--force`, idempotent; `docs/issues.md`: the state family, the status label and the two rules |
| 1.5 | `scripts/spec_lint.py` with the codes in spec section 5, and the two issue templates, the ADR template and the `workflow.yml` template under `plugins/spike-loop/templates/` |
| 1.6 | Changelog entry under Unreleased |
| 1.7 | Contract tests widened: `tests/test_docs_layout.py` test 6 accepts `spec/` in an explicit list of the new skills and agents, `poc-help`, `README.md` and `docs/workflow.md` (so `poc-*` skills still may not name it); `RULE_A_SKILLS` lists the new skills; test 3 exempts `project`'s `--from-poc` line; `tests/test_skills_contract.py` `test_next_rules_only_name_real_commands` matches `/spike-loop:([a-z-]+)`. Each widening has a mutation row showing a `poc-*` skill naming `spec/` still fails |
| 1.8 | Eval harness: case fields `env` and `path_prepend` (D31), with tests in `tests/test_eval_harness.py` |

## Phase 2: specs

| ID | Change |
|---|---|
| 2.1 | Tests first: contract tests for `epic`, `feature`, `refine`, `answer`; the state-machine parse; the "never ask", "never run a skill" and "no `gh` when unattended" rules; the inbox and outbox rules; the Questions comment text; mutation rows |
| 2.2 | `agents/spec-reviewer.md` per spec section 8, with `research-protocol`, 15 tool calls, Sonnet |
| 2.3 | `skills/refine/SKILL.md`: the inbox, triage as the first step (including the `dependencies` same-major path), answers, the rounds, the three exits, the Rounds line, the ADR in the outbox, the blockers line |
| 2.4 | `skills/epic/SKILL.md` and `skills/feature/SKILL.md`: the interactive loop, open through the helper, print the `refine` commands |
| 2.5 | `skills/answer/SKILL.md`: one question at a time, the implication check, the comment with `--no-marker` under the user's login, the ADR in `spec/adr/`, labels untouched |
| 2.6 | Eval cases with the fake `gh` on `path_prepend` and an inbox file through `env`: `refine/triage-to-refining`, `refine/triage-needs-human`, `refine/applies-answers`, `refine/converges`, `refine/blocked-on-rounds`, each with a self-check, and graders that fail on any `AskUserQuestion` call, a question in the final text, or a `gh` call in unattended mode |

## Phase 3: implement

| ID | Change |
|---|---|
| 3.1 | Tests first: the `implement` contract (the root rule for both modes, reuse, the states, no push unattended, `pr.md` in the outbox, `set-state pr-open` after `pr` by hand), the `FINDING` grammar in the three reviewers, `poc-harden` byte-unchanged, `implementer-branch` equal to `implementer` apart from the named lines |
| 3.2 | `agents/reviewer.md`, `reviewer-lite.md`: the Project rules in the brief, the `FINDING` line after the prose |
| 3.3 | `agents/implementer-branch.md` |
| 3.4 | `skills/implement/SKILL.md`: root and branch for both modes, the rounds (brief, gate from `poc-harden`'s coverage gate section carried as text, acceptance through `verifier`, reviewer, fix), convergence, the no-progress rule, the rounds cap from the config, the outbox, the by-hand push and PR through the helper |
| 3.5 | `skills/setup/SKILL.md`: the permissions, the shell line for the person, `.env`, `.gitignore`, labels, `workflow.yml`, templates, the read-call checks, the rules-endpoint branch check, the runner command. The skill never reads the token |
| 3.6 | Eval cases at the 3.00 USD cap: `implement/converges-one-round` (fixture with a small feature issue and a passing gate), `implement/fix-round` (a planted bug the reviewer finds, fixed in round two), `implement/blocked-no-progress`, `implement/refused-call`; graders check the branch, the root, no push, the outbox files, the `Result:` line. Defined with self-checks; run only within the 10 USD total |

## Phase 4: runner

| ID | Change |
|---|---|
| 4.1 | Tests first: `queue.py` pick order, blockers, stale release from the timeline, closed-unmerged and no-PR to blocked, feature-budget block and `reset`, unknown cost, `deps` interval, idle, lock; `runner` with `fake_claude.py`, `fake_gh.py` and `--unsandboxed-ok`: the refusals, the run clone from the control clone, the feature branch and pending ADRs, the inbox and the two variables, no token in the session environment, result recorded, blocked and released on non-zero exit and on timeout, outbox applied, push only `feature/<n>-*` and only on `pr-open`, `set-state` after `pr`, config from the control clone, run directory kept on failure |
| 4.2 | `plugins/spike-loop/runner/runner`, `runner/queue.py`, `runner/spike-loop-session/` (the kit: the model API and the constitutions' registries, no GitHub host), `runner/README.md` (the runbook: setup, the cron or Pane loop line, the policy requirement, reading `runs.log`, unblocking an issue, stopping the runner, a stale claim) |
| 4.3 | `skills/queue/SKILL.md`: read-only view |
| 4.4 | `docs/async-workflow/runbook.md` linking the runner's README, and the pointer from `docs/workflow.md` |
| 4.5 | Manual run on the throwaway repo with the provisional caps: three features through `refine` and `implement` unattended, one needing a person (answered by the maintainer, with one decoy answer from a read-only collaborator that must be ignored), one hitting the round cap. About 30 USD. Maintainer |

## Phase 5: project start

| ID | Change |
|---|---|
| 5.1 | Tests first: `project` and `design` carry rule A and the spec-folder rule, write only under `spec/` and `CLAUDE.md`, the Project rules section has the version header, `poc-help` lists both tables |
| 5.2 | `skills/project/SKILL.md`: the interview, `--from-poc`, the three files, `workflow.yml` from the template, the `CLAUDE.md` section, the Shape loop into `spec/PROJECT.md` |
| 5.3 | `skills/design/SKILL.md`: `poc-design` with `spec/` paths, `## Candidate epics`, the Project rules step |
| 5.4 | `skills/poc-help/SKILL.md`: the second table and the queue line; `README.md` and `docs/workflow.md`: the new loop beside the old |
| 5.5 | Eval cases `project/all-answers`, `project/from-poc`, `design/candidate-epics`, `design/project-rules`, with self-checks |

## Phase 6: producers

| ID | Change |
|---|---|
| 6.1 | Tests first: `audit` writes at most `max_issues` `open/` entries, drops duplicates, never files a public BLOCKER security finding; `deps` skips alerts with an open Dependabot PR, labels `dependencies` only and sets no state |
| 6.2 | `agents/security-reviewer.md` per spec section 8 |
| 6.3 | `agents/design-reviewer.md`: the code mode, named in the brief |
| 6.4 | `skills/audit/SKILL.md`: three agents in parallel (P3), merge, de-duplicate, the outbox |
| 6.5 | `skills/deps/SKILL.md`, reading alerts and PRs from the inbox |
| 6.6 | Eval cases `audit/files-and-dedupes` (fixture with a planted security issue and a design departure, an inbox with one matching open title), `deps/two-alerts` (inbox with two alerts and one Dependabot PR), with self-checks |

## Phase 7: evals, docs, release

| ID | Task | Who |
|---|---|---|
| 7.1 | Every new case has a self-check (a hand-made correct result and a planted defect) and `run_eval.py list` and `dry-run` pass. The suite's cost at the caps is printed; it runs only if under 10 USD in total (D16), else the command to run it is in `findings.md` | Build |
| 7.2 | One feature measured end to end on the throwaway repo, with a hidden check as `docs/measurements.md` used; cost, rounds and turns recorded; the dollar caps in the `workflow.yml` template set from it | Maintainer |
| 7.3 | Dog-food: one remaining `chore` of this plan run through `refine` and `implement` on this repository, PR reviewed by the maintainer | Maintainer |
| 7.4 | `CHANGELOG.md` 1.0.0: what was tested, what was not (an interactive session for each unattended skill, the live GitHub probes, the GitHub Action, cloud tasks, Windows), the changed principle on external writes, the known gaps (PR review comments are not read; one runner per repo; the claim is advisory against a deliberate second runner). `plugin.json` 1.0.0. `README.md` and `docs/workflow.md` | Build |
| 7.5 | `issues-to-open.md` with the epics and features of this plan in `docs/issues.md` form; pre-push review, PR, `reviewer` on the final diff, merge, tag `v1.0.0`, each only on the maintainer's yes | Build writes the file; the rest is the maintainer's |

## Future work (not in 1.0.0)

- The GitHub Action variant: a workflow on `issues: labeled` calling `/spike-loop:implement <n>` with the plugin from the marketplace, once the `labeled` trigger and the bot-actor rule are tested on the throwaway repo. The outbox shape fits it: the Action is the runner.
- A GitHub App identity, so the workflow's comments and commits are not the maintainer's, and a real lock for the claim.
- Reading PR review comments back into a `state:pr-open` issue.
- Cloud scheduled tasks, when plugin support is documented.
- `audit` on a schedule or after each merge.
- Several repositories from one runner.

## Risks to the plan

- P8 may show `dontAsk` refuses writes in a skill-made worktree inside the repo: a sibling directory, half a day.
- P9 may show a program running during the fetch: `git bundle`, a day.
- The live probes are not run during the build, so the trust checks and the claim rest on the GitHub docs until the maintainer runs P4 and P7.
- Cost: the end-to-end measurement may show a feature costs more than the loop saves. Then the defaults drop the reviewer to `reviewer-lite` for `priority:low` features, and the measurement is repeated.
- Scope: eight phases is a lot of plugin. Phases 1 to 3 are the useful minimum (the workflow by hand); the maintainer can stop there and still have a release.
