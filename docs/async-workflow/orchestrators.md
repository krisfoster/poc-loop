# Spec: the orchestrators

Status: draft 2, 2026-12-05, written after the build on `feat-async-workflow`. It describes the orchestration as built: `queue.py`, `runner.py`, the `Next:` chain, and the phase guide `scripts/phase.py` (section 3, built after draft 1 found the gap). Its decisions are D48 to D51 in `decisions.md`. Read `spec.md` first for the state machine, the files and the commands; this document is about who moves what, when, and how a person and the runner hand over to each other.

How to read the evidence. **(built)** marks behaviour that exists on the branch and is pinned by a test named in section 9. **(spec)** marks behaviour the design asks for and nothing enforces yet. Everything else is design.

## 1. What orchestrates what

There is no single orchestrator. Four layers each move one kind of thing, and each layer's state lives somewhere the others can read without talking to it:

| Layer | Moves | State lives in | Built as |
|---|---|---|---|
| The phase guide | A project from one phase to the next (shaped, designed, wired, running) | `spec/` files on the default branch, read as markers | `scripts/phase.py` (section 3), called by `poc-help`, `queue`, `epic`, `feature` and the runner's start, plus the `Next:` line of every command and the refusal gate in `design` **(built)** |
| The queue | One issue to its next transition, and the housekeeping before the pick | GitHub labels, timeline events, pull requests; `runs.log` for spend | `runner/queue.py` **(built)** |
| The runner | One transition from a claim to a delivered outbox | Its home (`runs.log`, `pending/`, `control.git`) and the sandboxed run directory | `runner/runner.py` **(built)** |
| A person | Everything the first three refuse to: agreements, answers, unblocking, merging | Their head, recorded into the files and the issues by the interactive commands | `project`, `design`, `setup`, `epic`, `feature`, `answer`, `queue` **(built)** |

Two rules hold across the layers:

1. **No orchestrator holds state another cannot rebuild.** The phase is a function of the `spec/` files. The queue is a function of GitHub plus `runs.log`. The runner's `pending/` ADRs are also in the issue's comment, and `runs.log` can be lost at the cost of a feature's spend count restarting (D22). Nothing is lost when a runner machine is wiped except the sum of what it spent.
2. **A person and the runner use the same commands.** `refine <n>` by hand and `refine <n> --inbox --outbox` under the runner write the same outbox and end in the same state. So a person can step in at any transition, do it by hand, and step out again without the runner noticing anything but a changed label.

## 2. The project phases

A project moves through five phases. Each has one marker that says it has been reached, one command that moves it, and one command that reports it. Markers are lines in tracked files, so the phase of a checkout is the phase of its branch, and the runner's phase is the default branch's.

| # | Phase | Reached when (the marker) | Moved by | Who |
|---|---|---|---|---|
| 0 | Unstarted | No `spec/PROJECT.md` | `project` (or `project --from-poc`) | A person |
| 1 | Shaping | `spec/PROJECT.md` exists with the line `Shape: proposed, not agreed` | `project continue the Shape`, until the person agrees the Shape | A person, with the design reviewer |
| 2 | Shaped | `spec/PROJECT.md` has a `Shape agreed:` line | `design`, until the person agrees the design and then the Project rules | A person, with the design reviewer |
| 3 | Designed | `spec/DESIGN.md` has a `Design agreed:` line and `spec/CONSTITUTION.md` has `Version: 1.0.0` or later in its Project rules header | `setup`, then setting the two dollar caps and committing `spec/` and `.github/` to the default branch | A person |
| 4 | Wired | On the default branch, `spec/workflow.yml` exists with both dollar caps numeric, `.github/ISSUE_TEMPLATE/feature.md` exists, and the repository has the `state:refining` label | `epic`, `feature`, `audit` or `deps` add issues; the runner or a person works them | A person adds work; the queue and the runner move it |
| 5 | Running | At least one open issue carries a `state:` label or a priority with no `state:` label | The issue state machine (`spec.md` section 1, and section 4 below) | The queue, the runner, a person |

Phase 4 and 5 are not separated in the files: a wired project with no issues is a running project whose queue is idle, and `queue` says so with `next: idle` and `Next: /spike-loop:epic <title>`.

**Going back.** Two markers send a project back without deleting anything:

- `spec/DESIGN.md` with `Design: proposed, not agreed (reopened: <sections>)`: a pivot recorded by hand through an ADR. The project is in phase 2 again for the named sections; `design` revises only those. The queue keeps running meanwhile (D49): issues already refined were refined against the old design, so a person decides, per issue, whether to leave it, send it back with `state:refining`, or close it. The phase guide names the reopened sections so they can.
- A Project rule changed by an ADR: no phase change. The rule's version bumps and `refine` and `implement` read the current rules on their next run.

Nothing moves a project forward unattended: every phase up to Wired needs a person's explicit agreement (the Shape, the design, the rules) or a credential only a person can create (the token). That is by design (D1 to D12): the unattended part begins at an issue, never at a document.

### 2.1 What support exists today

What a person gets at each hand-over, as built:

- **Every command ends with one `Next:` line** naming the command to run next, including the arguments, and the tests check each skill prints exactly one **(built**, `tests/test_skills_contract.py`). The chain is: `project` to `design` to `epic 1` to `refine <n>` (or the runner) to `implement <n>` (or the runner) to review and merge the PR; `setup` sits between `design` and `epic` and its `Next:` says to set the caps and commit `spec/` first.
- **Refusal gates** stop a command started too early and send the person back: `design` refuses without an agreed Shape (`Next: /spike-loop:project continue the Shape`); `epic` and `feature` run the phase guide first and stop with its `next:` command when the project is not `wired` (no agreed design, rules below 1.0.0, a cap unset, a template or a label missing); every project command ends with `Next: /spike-loop:project` when `spec/PROJECT.md` is missing; the runner refuses to start while the default branch is not `wired`, naming the marker it could not find **(built**, `tests/test_phase.py`, `tests/test_workflow_runner.py`).
- **Two "where am I" commands.** `poc-help` with no arguments recognises a repository with `spec/PROJECT.md` and no PoC files as a project, prints `Phase: <phase> (<because>)` from the guide, and either ends with the guide's `next:` command or, when the project is wired, prints the queue line from `queue.py status` and ends with the queue's pick **(built)**. `queue` does the same check with the labels, then prints the queue by state with ages and claims and the pick as a command to type **(built)**.
- **Within phase 5**, the queue and the runner carry an issue through every state without a person, and `queue` tells a person what the runner would do next so they can do it by hand instead.

### 2.2 What was missing in draft 1

Three gaps, found when the hand-overs were written up and closed by section 3:

1. **The phase was computed in prose, by a model.** `poc-help`'s project branch was a paragraph a Haiku session followed; it checked `PROJECT.md` and `DESIGN.md` but not the constitution's version, the caps, the templates or the labels, so a project between Designed and Wired got the queue's pick (which fails on the missing labels) rather than `Next: /spike-loop:setup`. The smoke run also showed a turn-capped Haiku session printing two `Next:` lines.
2. **`queue` routed only to `project`.** With `spec/PROJECT.md` present but nothing else, it ran `queue.py status`, which fails on a repository with no remote or no `gh` sign-in, and the person got a `queue:` error line rather than the phase they were in.
3. **No command said "the design is reopened".** `design` read the marker and revised, but `poc-help` and `queue` did not report it, so a person who came back to a reopened project after a pause found out only when `epic` read the status line.

## 3. The phase guide

One deterministic script, `scripts/phase.py`, in the mould of `scripts/time_check.py`: standard library, reads files only, prints three lines, exits 0. The skills call it instead of reasoning about markers **(built**, `tests/test_phase.py`).

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phase.py" --root <root> [--labels <file> | --gh-labels]
```

Output, always three lines:

```
phase: <unstarted | shaping | shaped | designed | wired | reopened: <sections>>
next: <the command, with arguments, or "queue" when the queue decides>
because: <one sentence naming the marker that was or was not found>
```

Rules:

- The phase is the first row of the table in section 2 whose marker is missing, read top down. Each marker is read from one place only, outside fenced code (R.5 G2 to G4): the Shape status is the first non-blank line under `## Shape` in `PROJECT.md` (`Shape: proposed, not agreed` is `shaping`, and so is no `Shape agreed:` line there); the design status is the first non-blank line after the title of `DESIGN.md` and nothing else (no `Design agreed:` there is `shaped`); the rules version is the first `Version:` line of the `## Project rules` section (below `1.0.0`, or no such section or line, is `designed` with `next: /spike-loop:design`); the two caps are read with `spec_lint.parse_config`, the parser the runner and the queue use, and each must be a finite number above zero (R.5 G5, G6: otherwise `designed` with `next: /spike-loop:setup` and the cap named); then the `feature.md` template; otherwise `wired` with `next: queue`.
- A reopened design (`Design: proposed, not agreed (reopened: <sections>)`) is reported as the phase, `reopened: <sections>`, but does not stop the checks below it (R.5 G1, D49): when they hold, `next:` is `queue`, so the queue, `poc-help` and the runner go on while a person revises the named sections; `epic` and `feature` refuse until `design` closes them. When a marker below it is missing, `next:` is that marker's command.
- The labels check is optional, because the read-only skills cannot save a file for it (D51): `--gh-labels` makes the script run `gh label list --search state:refining --json name` in the root itself (one search, so the size of the label set does not matter, R.5 G9), `--labels <file>` takes that command's saved output or one name per line, and with neither the labels are not checked and `because:` says so. A `gh` failure, an unreadable labels file, or output that is not a list of label names (an error message, `null`, nothing) is also "not checked", never "absent" (R.5 G7): a sign-in problem must not send a wired project back to `setup`. Only `[]` from `gh`, or a file holding `[]`, means the label is absent.
- The script never writes, never prints more than three lines, and reads GitHub only through `--gh-labels`. A missing file is reported as missing; a file that exists but is not UTF-8 text is reported as "could not be read (<reason>)" (R.5 G8); both count as the marker being absent.

Who calls it:

- `poc-help` (project branch, without the labels: its prerequisites do not require `gh`) and `queue` (with `--gh-labels`) call it first, print `Phase: <phase> (<because>)`, and run `queue.py status` only when `next:` is `queue`; otherwise their `Next:` is the guide's `next:`. When the script printed no `phase:` line (refused, not found, an error) they print `Phase: not read (<reason>)` and still end with one `Next:` (R.5 G10); when `python3` is skipped, `poc-help` says to install it rather than pointing at `queue`, which needs it too (R.5 G11). This replaced the prose in `poc-help` step 3 and the spec-folder rule in `queue`.
- `epic` and `feature` call it with `--gh-labels` as their gate and stop when the phase is not `wired`, with the guide's `next:` as their `Next:`, or `/spike-loop:design` when the guide says `queue` under a reopened design (before, `epic` checked only the design and `feature` nothing).
- The runner's `refresh()` evaluates the same function in process over the default branch's files, read with `git show` from `control.git`, and the label by name from the API (`labels/state:refining`: 404 is absent, any other error is not checked); it refuses to start, and stops a running loop, when `next:` is not `queue`, with the phase, the `because:` line and the `next:` command as the reason. The two older refusals (no `workflow.yml` on the default branch, a cap unset) stay in front of it with their own messages, and the default branch name from the config is refused unless `git check-ref-format --branch` accepts it and it does not start with `-` (R.5 G12).

Tests (`tests/test_phase.py`): a table of thirty cases over in-memory and on-disk trees (every phase, a reopened design wired and not, a rules version of 0.1.0, no version line, a version in an appendix or under a `###` heading, each cap unset, quoted, `nan`, negative, nested or behind a byte order mark, a malformed `workflow.yml`, a missing template, missing and empty labels, labels unchecked and checked, a proposed Shape inside a fence) asserting the three lines exactly; the reopened rule; the unreadable reader; the Shape, status-line and version parsers; the caps against the shared parser on every sample; the labels parser; `--gh-labels` searching for the label in the root, and `gh` missing, failing, printing an error, printing nothing or printing `[]`; the project fixtures existing and having the phase their names say; and a contract test that the four skills name the script in their allowed tools and their text and that the runner acts on `next:`. The runner's side is in `tests/test_workflow_runner.py`: a seed without the template, a repository without the label, a reopened design that still runs, a template only on another branch, an option-like branch name, the loop stopping on a refused refresh, and `repo_labels` on 404 and on another error.

## 4. The issue phases, from a person's side

`spec.md` section 1 gives the state machine. This is the same machine read from a person's chair: what each state is asking of them, and how they move an issue by hand when they want to.

| State | What it asks of a person | How a person moves it |
|---|---|---|
| no `state:` label | Nothing, if it has a priority: the next `refine` triages it. An issue with no priority is invisible to the queue until a person sets one | Add a `priority:` label. Add `blocked by` dependencies now, before triage |
| `state:refining` | Nothing. Read the Rounds section of the body to see what each round changed | To hurry it: `refine <n>` by hand. To take it out: set `state:blocked` or close it |
| `state:needs-human` | Answer the questions in the latest `Questions for a person` comment. Either `answer <n>`, which walks through them and posts in the format, or a comment in the format by anyone with write permission. "Go with the defaults" is a complete answer | The label stays; the next `refine` applies the answers. Nothing to relabel |
| `state:ready-to-implement` | Nothing, unless they want to read the final spec before code is written. This is the last moment a spec change is cheap | To change the spec first: edit the body and set `state:refining`. To hurry it: `implement <n>` by hand |
| `in-progress` (beside a state) | Wait. A run holds it | Never add or remove by hand. If the run is dead, the stale check releases it after `stale_claim_hours`; sooner, `gh_issue.py release <n>` from a terminal |
| `state:pr-open` | Review and merge the pull request, or close it | Merging closes the issue (`Fixes #n`). Closing the PR unmerged sends the issue to `state:blocked` on the runner's next pass (D25) |
| `state:blocked` | Read the last comment: it names the cause and the fix. Fix it, then set the state to resume from | Remove `state:blocked`, add `state:refining` or `state:ready-to-implement`. The queue writes a `reset` line so the feature's spend starts again (D22) |
| closed | Nothing | Reopening an issue puts it back exactly where its labels say |

Three things a person can do at any time and the orchestration respects:

- **Reorder** by changing `priority:` labels: the queue sorts by priority first on every pass.
- **Sequence** by adding `blocked by` dependencies: the queue never picks an issue with an open blocker, and `implement` refuses one by hand.
- **Pause an issue** by setting `state:blocked` with a comment of their own. **Pause everything** by stopping the runner (`SIGTERM`); nothing in flight is lost beyond the session's own timeout.

What a person cannot do through labels: make the runner skip the spec review, raise a cap (that is a merge to `spec/workflow.yml`), or push to a branch other than `feature/<n>-<slug>`.

## 5. The queue

`runner/queue.py` decides. It is a pure function of GitHub's state, `config.yml` and `runs.log`, run in two modes: `status` reads and prints (the `queue` skill, `poc-help`), `next` also performs the housekeeping writes (the runner, each pass) **(built**, `tests/test_workflow_runner.py`).

**Inputs.** Every open issue with its labels, `created_at`, open blockers and the `in-progress` flag (`gh_issue.search`); for a claimed issue, its timeline (for the claim's age); for `state:pr-open`, the pull request state; the caps `stale_claim_hours`, `max_budget_usd_per_session`, `max_budget_usd_per_feature`, `deps_interval_hours`; the `run` and `reset` lines of `runs.log`.

**Housekeeping**, in this order, per issue:

1. A claim whose latest `labeled in-progress` event is older than `stale_claim_hours`, or has no event: remove the label, set `state:blocked`, comment. The issue is skipped for the rest of the pass.
2. `state:pr-open` with no claim whose pull request is `closed` or `none`: set `state:blocked`, comment (D25).
3. An issue whose last `runs.log` line ended `state:blocked` and that now carries another state and no claim: append a `reset` line (D22).
4. If a feature cap is set, an issue not blocked, not `pr-open` and not claimed whose spend since its last reset has reached the cap: set `state:blocked`, comment with the figures. A run with no cost counts as the session cap.

**Candidates.** Skip: claimed; `state:blocked`; `state:pr-open`; labelled `epic`; any open blocker; no state and no priority. For `state:needs-human`, read the issue: an untrusted body blocks it with a comment naming the login; an unanswered one is skipped. The rest sort by priority (`critical` first), then state (`needs-human`, `ready-to-implement`, `refining`, untriaged), then `created_at`, then number.

**Decision.** The first candidate gives `next: <skill> <n>` with `refine` for every state but `ready-to-implement`, which gives `implement`. No candidate: `next: deps` when the last `deps` run is older than `deps_interval_hours` (or none exists and the interval is above zero), else `next: idle`. `audit` is never picked (D20).

**Invariants.** `status` changes nothing. A pass picks at most one transition. The queue never sets `in-progress` (the runner's claim does) and never sets `state:pr-open`. Every write it makes carries a comment with the workflow marker saying why.

**Failure.** Any `gh` failure prints `queue: <reason>` and exits 1; the caller prints that line and nothing else about the queue. A pass that fails half way has made each write atomically (label then comment), so the next pass sees a consistent state and redoes what is left.

## 6. The runner

`runner/runner.py` executes **(built**, `tests/test_workflow_runner.py`). One process per repository, one transition at a time.

**Start**, in order, each a refusal that exits before anything else runs: `runner.lock` holds a live PID; `gitleaks` missing; without `--unsandboxed-ok`, `sbx` missing or the network policy not default-deny without `--audit-network`; no token in `GH_TOKEN` and `gh auth token` empty; then make `control.git` if missing, fetch, copy `spec/workflow.yml` from the default branch to `config.yml`, and refuse if the file is missing or a dollar cap is not a number.

**Loop.** Refresh the config from the default branch (so a merged cap change takes effect on the next pass); run the queue's housekeeping and decision with writes on; print its lines; if the pick is not `idle`, run that transition; sleep `poll_seconds`; repeat until a signal or `--max-loops`.

**One transition**, each step either completing or sending the issue to `state:blocked` with a comment that says which step and why:

1. **Claim** (`refine`, `implement`): add `in-progress` unless present; if present, log `lost` and stop. Comment `Claimed by <runner_id> at <UTC>`.
2. **Inbox**: `read` the issue to `runs/<id>/inbox.json` (trust check: an untrusted body blocks the issue and stops); for `deps`, the alerts and Dependabot PRs; for `audit`, the open titles.
3. **Clone**: `git clone` from `control.git` at the default branch; for `implement`, check out `feature/<n>-<slug>` from origin when it exists or create it, and copy `pending/<n>/adr/*` into `spec/adr/` uncommitted.
4. **Plugin**: copy the plugin into the run directory.
5. **Session**: inside a sandbox whose only mount is the run directory, with `env -i` and an explicit variable list that excludes `GH_TOKEN`, under `timeout session_timeout_minutes`: `claude -p "/spike-loop:<skill> <n> --inbox ... --outbox ..." --model <refine_model or implement_model> --plugin-dir --add-dir --permission-mode dontAsk --allowedTools <base tools plus the first words of allowed_commands> --max-turns --max-budget-usd --output-format json`.
6. **Result**: `total_cost_usd` and `subtype` from the JSON; the `Result:` line from `outbox/result`, else the first `Result:` line of the output.
7. **Deliver**: a non-zero exit or no `Result:` line blocks the issue with the subtype and the last 20 lines of output; otherwise `apply` the outbox (open issues, edit the body, comment, set the state, in that order), move `adr/` to `pending/<n>/` for `refine`, and for `implement` with `pr.md` and no `state` file, **publish**: check the branch name is `feature/<n>-<slug>` and the PR body says `Fixes #<n>`, fetch the branch from the run clone into `control.git` with hooks disabled, push only that ref, `POST pulls`, and only then `set-state state:pr-open`; any failure there blocks the issue.
8. **Release** the claim whenever it was won, log the `run` line (issue, skill, cost or `null`, result, ok, the kept run directory on failure), delete the run directory on success.

**Interpreting a session**, for the comment a person reads:

| Exit | `Result:` | `subtype` | The runner does |
|---|---|---|---|
| 0 | `state:<x>` or `none` | `success` | Deliver. A skill never writes `pr-open` (D40): publish sets it after the PR exists |
| 1 | none | `error_max_turns` | Block, naming the subtype and the last 20 lines |
| 1 | none | `error_max_budget_usd` | Block, naming the subtype and the last 20 lines |
| 124 | none | `timeout` | Block, naming the timeout |
| other | none | none | Block with the last 20 lines of output |

**Modes.** `--once <skill> [<n>]` runs one transition and exits: this is how `audit` runs (D20) and how a person runs a single unattended transition with the runner's isolation rather than by hand. `--probe` runs the P6 sandbox probe. `--max-loops N` is for tests.

**Signals.** `SIGTERM` or `Ctrl-C` removes the lock and exits; a session in flight is ended by its own `timeout`, and its claim is released by the stale check on the next start or by hand.

**What the runner never does** (each pinned by a test): pass `GH_TOKEN` into a session; push a ref that is not `feature/<n>-<slug>`; set `state:pr-open` before the pull request exists; run git inside a clone after a session wrote to it; read a body or comment from someone without write permission into a session; merge; create a release.

## 7. Hand-overs between a person and the runner

The two never talk; they read the same labels and comments. What each sees of the other, and how soon:

| A person does | The runner sees it | Within |
|---|---|---|
| Opens an epic with `epic` | New issues with a priority and no state: candidates for `refine` | The next pass (`poll_seconds`) |
| Answers with `answer <n>` or a comment | `answered` true on the `needs-human` issue: a candidate again | The next pass |
| Unblocks by relabelling | A `reset` line, then a candidate | The next pass |
| Changes a priority or a blocker | A new sort order | The next pass |
| Merges a PR | The issue closes; nothing to do | Immediately |
| Closes a PR unmerged | `pr_state` is `closed`: `state:blocked` with a comment | The next pass |
| Edits `spec/workflow.yml` on a branch | Nothing, until it is merged | The pass after the merge |
| Runs `refine <n>` or `implement <n>` by hand | The claim, held under the person's login, then the result labels; the runner's own claim attempt logs `lost` | During the by-hand run |

| The runner does | A person sees it | Where |
|---|---|---|
| Claims | `in-progress` and a `Claimed by` comment | The issue; `queue` marks it |
| Refines | The body edited, a Rounds line, a comment, a new state | The issue |
| Needs a person | `state:needs-human` and a `Questions for a person` comment with defaults | The issue; `queue` lists it first |
| Opens a PR | `state:pr-open`, the PR with `Fixes #n` and the manual checks | The PR |
| Blocks | `state:blocked` and a `Blocked by the runner:` comment naming the fix | The issue; `queue` lists it last |
| Files work (`audit`, `deps`) | New issues with a priority and no state | The repository; `queue` shows them as untriaged |

Everything the runner writes carries the `<!-- spike-loop -->` marker, so a person can filter the workflow's comments from their own, and the helper never reads a marked comment as an answer.

## 8. Future orchestrators

Not in 1.0.0; the shape of the outbox and the queue is chosen so each fits without changing a skill (`plan.md`, Future work; `issues-to-open.md` 8 to 10).

- **A GitHub Action as the runner.** The Action is the runner: triggered on `issues: labeled` for `state:ready-to-implement` and `state:refining`, it claims with the same label, builds the inbox with `GITHUB_TOKEN`, runs the skill with the plugin from the marketplace in the Actions VM (the sandbox), and applies the outbox. What changes: `runs.log` has no home, so the feature spend is kept as a ledger comment on the issue (marked) or read from the Rounds lines; the stale check runs on a schedule trigger; `audit` and `deps` run on `schedule:`. What must be probed first: that a label added by the Action's own token fires or does not fire the `labeled` event (the bot-actor rule), which decides whether the Action can chain transitions.
- **A GitHub App identity**, so comments and commits are not the maintainer's and the claim can be a real lock (a check run), which closes the two-runners-in-one-second hole of D18.
- **Reading PR review comments** into a `state:pr-open` issue, so a requested change becomes a `state:refining` or `state:ready-to-implement` issue rather than a person's by-hand fix.
- **Several repositories from one runner**, which needs only a loop over homes; and **`audit` on an interval**, which needs an `audit_interval_hours` and the issue-count cap already in place.

## 9. Tests that pin this document

| Behaviour | Test |
|---|---|
| Every skill prints exactly one `Next:` line; the `/spike-loop:<skill>` names it uses exist | `tests/test_skills_contract.py` |
| `design` refuses without an agreed Shape; `epic` refuses without an agreed design; `poc-help` lists every command | `tests/test_workflow_project_skills.py`, `tests/test_workflow_spec_skills.py`, `tests/test_prereqs_contract.py` |
| Queue housekeeping, candidates, sort order, decision, `deps` interval, `reset` lines, feature budget | `tests/test_workflow_runner.py` |
| Runner start refusals, claim and `lost`, inbox trust, clone and branch reuse, pending ADRs, session flags and environment, result parsing, deliver and publish rules, blocked comments, lock and signals | `tests/test_workflow_runner.py`, with `tests/fake_gh.py` and `tests/fake_workflow_claude.py` |
| The outbox contract, `apply` order, marker, trust and answer rules | `tests/test_async_workflow.py` |
| The phase guide (section 3): every phase, the parsers, the labels modes, the callers | `tests/test_phase.py` |
| The runner refuses a default branch that is not wired | `tests/test_workflow_runner.py` |

## 10. Decisions taken here

Recorded in `decisions.md` as D48 (the phase guide, specified in draft 1 and built for draft 2), D49 (a reopened design does not pause the queue; a person decides per issue), D50 (the runner's `--once` is the supported way to run one unattended transition with the runner's isolation, and by-hand skills remain the way to run one without it), and D51 (the labels check runs `gh` from inside the script on request, because the read-only callers cannot save its output to a file).
