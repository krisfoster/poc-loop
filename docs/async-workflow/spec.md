# Spec: the asynchronous, issue-driven workflow

Status: draft 3, 2026-12-05, after reviews R.1 and R.3 (`docs/async-workflow/review.md`), all findings applied. Decisions taken while building are in `decisions.md`. The orchestration (the project phases and their hand-overs, the queue, the runner, and the phase guide that is specified but not built) is in `orchestrators.md`. Written from `proposal.md` after the maintainer's decisions D1 to D12 (recorded there, section 9) and the `-p` probe in `findings.md`. The plan is `plan.md`. Target version: 1.0.0, because the command surface grows and the external-writes principle changes.

Maintainer decisions (2026-12-05): one plugin, not two; bare command names under the `spike-loop:` namespace, with the project start called `project`; state labels with a `state:` prefix; a local runner first and a GitHub Action later, both calling the same one-transition skills; answers on `needs-human` issues count from people with write access (checked through the collaborators permission endpoint, since `author_association` values do not mean write access); caps are turns and cost per session, rounds and no-progress per feature, time only as a hang and dead-runner backstop; project files in a tracked `spec/` folder; a person merges feature PRs, `/deps` PRs may auto-merge per repo; one help command; a fine-grained PAT created with a guided setup; ADRs in a trimmed MADR form, written only for decisions made after the design is agreed; the constitution borrows Dark Factory's form (articles of numbered rules, a version header) and not its content.

How to read the evidence. **(read)** marks a claim from the plugin files on `main` at `38a587f`. **(docs)** marks a claim from the Claude Code or GitHub docs read on 2026-12-05, through a summarising agent or the reviewer, so check the wording before quoting it outside this repo. **(probe)** marks a claim measured in `findings.md`. Everything else is design.

## Problem

The plugin is a synchronous PoC loop: one question, one person, one session at a time, three files in `poc-spec/`, every step typed by hand, every agreement given by hand, and nothing written outside the repo **(read**, `docs/workflow.md`). The maintainer wants a product-development loop on top of it:

1. A project starts with a constitution and a design, as a PoC does, but for a product with goals rather than one question.
2. Work is held as GitHub issues: epics with a full spec, features under them, each reviewed automatically and refined for two or three rounds until a specification is good enough to implement without a person, or until it is clear that a person must decide something.
3. An orchestrator picks issues up by label and runs the next step unattended: refine, implement (generation, verification and review in rounds, then a pull request), and the producers that file new work (an architecture and security audit, Dependabot alerts).
4. People step in only where an issue says it needs them, by answering questions in a comment, or by merging.

Today's pieces fit this but each hands back to a person after one step: `/poc-build` runs the implementer once and the user merges the worktree **(read)**; `/poc-review` and `/poc-harden` stop on BLOCKER or MAJOR findings and wait **(read)**; the Shape and design loops end only on the user's explicit agreement **(read)**. Nothing claims, labels or comments on an issue, and the three state files assume one PoC per repo.

## Goals

1. Every transition of an issue is one command that takes the issue number, needs nothing from its caller but the caps and a copy of the issue, never asks a question, and ends by saying where the issue now stands.
2. A person can run every command by hand, and a runner can run the same commands unattended, with the same results.
3. Specs and code are checked by a deterministic layer first (lint, the coverage gate) and a model reviewer second, and "ready" means the deterministic layer passes and the reviewer has no BLOCKER or MAJOR finding, never that a reviewer approved.
4. A feature that needs a decision only a person can make is marked and waits, with the questions and the defaults written on the issue, and resumes without a person typing a command once the questions are answered.
5. The unattended path is safe to leave running: it acts only on text written by people with write access to the repo, the session that runs model-written code holds no GitHub credential and cannot reach the runner's files, it stops on caps and says why, it runs inside a sandbox, and it writes nowhere but the repository's own issues, pull requests and `feature/*` branches.
6. The `poc-*` commands, their behaviour and the files they write are unchanged. The contract tests are widened where the new skills and agents need it (plan 1.7), and every existing assertion about the `poc-*` skills keeps holding.

## Non-goals

- Merging pull requests, except the per-repo auto-merge of `/deps` PRs (D10). Review comments on a PR are a person's to act on; the workflow does not read them in 1.0.0.
- A runner that reacts to GitHub events. A plugin cannot run on a schedule or react to an event **(docs**, no such hook event), so the runner is a polling script shipped with the plugin and a documented setup.
- Cloud scheduled tasks and GitHub Actions in 1.0.0. The skills and the outbox are designed so that both can call them later; neither is built or tested in 1.0.0.
- Several repositories from one runner, or several runners on one repository. One runner, one repo, one issue at a time; the claim protects against a second runner started by mistake, not against two started on purpose.
- A new reviewer rubric for code. `reviewer` keeps its seven items **(read)** and gains the project rules and a machine-readable finding line.
- Replacing `poc-spec/` for PoCs. A project has `spec/`; a PoC keeps `poc-spec/`.
- Dependabot version-update PRs. GitHub opens those itself; `/deps` covers security alerts.
- Windows.

## Design

### 1. The state machine

Each issue has at most one `state:` label, which says what the next step is. The claim is a separate status label, `in-progress` (section 2). The transitions, the command that makes each, and who starts it:

| From | Command | To | Started by |
|---|---|---|---|
| no `state:` label, any type label but `epic`, a priority set, no open blocker | `refine <n>` (its first step is triage) | `state:refining` and on, or `state:needs-human` with the questions, or `state:ready-to-implement` (a `dependencies` issue whose fix is a same-major bump, after lint) | runner, or a person |
| `state:refining` | `refine <n>` | `state:ready-to-implement`, or `state:needs-human`, or `state:blocked` | runner, or a person |
| `state:needs-human` with a qualifying answer comment | `refine <n>` (it applies the answers first) | as above | runner, or a person after `answer <n>` |
| `state:ready-to-implement`, no open blocker | `implement <n>` | `state:pr-open` (set by the runner or the by-hand skill after the PR exists), or `state:blocked` | runner, or a person |
| `state:pr-open`, PR merged | the merge, then the runner's `queue` script | closed (the PR says `Fixes #n`), and the runner removes `state:pr-open` and `in-progress` from it within one pass; "done" means the issue is closed | a person, branch protection, runner |
| `state:pr-open`, PR closed without a merge, or no PR found | the runner's `queue` script | `state:blocked` with a comment | runner |
| `in-progress` whose last `labeled` event is older than the stale-claim age | the runner's `queue` script | the label removed, `state:blocked` with a comment | runner |
| `state:blocked` | a person removes the label and sets the state to resume from | that state | a person |

An issue with an open `blocked by` dependency is never picked; `refine` lists the blockers in its comment and otherwise treats the issue normally, and `implement` is not started while one is open.

Epics: `epic <title>` writes the epic and its features, has the epic reviewed, applies the review, opens the epic issue labelled `epic` and each feature as a sub-issue labelled `feature` with the epic's priority and area and no `state:` label, and prints the `refine` command for each. An epic has no `state:` label of its own; GitHub's sub-issue progress bar is its state.

Producers: `audit` and `deps` open issues with a type, a priority and (for `audit`) an area label and no `state:` label, so they enter through `refine`'s triage like a hand-written feature.

### 2. Labels and the claim

The existing type, priority and area families **(read**, `docs/issues.md`) are kept. One new family, state, with one colour, and one new status label:

| Label | Meaning |
|---|---|
| `state:refining` | The next step is a refine run |
| `state:needs-human` | Waiting for a person to answer the questions in the latest `Questions for a person` comment. The label stays until `refine` has applied the answers |
| `state:ready-to-implement` | The spec converged; the next step is an implement run |
| `state:pr-open` | A pull request that fixes the issue is open |
| `state:blocked` | A run stopped on a cap, a refused call, an untrusted edit, a rejected PR or a stale claim; the last comment says why and what to do |
| `in-progress` | Status, beside the state label: a run holds this issue. Set by the claim, removed by the release or the stale check |

`docs/issues.md` gains the family, the status label, and the rules "at most one `state:` label per issue" and "`in-progress` is set and removed only by the workflow". The rule "labels are never used for grouping or order" stays. `scripts/labels` creates all four families and `in-progress` in a target repo with `gh label create --force`, the same way this repository's were created **(read)**.

**The claim** (D18) is one step: read the labels, stop with `lost` if `in-progress` is present, else add it. Staleness is the age of the issue's most recent `labeled` timeline event for `in-progress`, read through the timeline API, so a crash right after the label is added still goes stale. The claimant also posts an informational comment (`Claimed by spike-loop (<runner id>) at <UTC time>`, with the marker) so a person reading the issue sees it; nothing reads that comment back. **Release** removes `in-progress`. Two runners started within the same second, against the one-runner rule, may both claim; the result is a duplicated run, and the lock file (section 9) prevents it on one machine.

### 3. Files

**In a target repo**, all under a tracked `spec/` folder (D9), named in a `CLAUDE.md` section that `project` appends:

| File | Written by | Holds |
|---|---|---|
| `spec/PROJECT.md` | `project`, once | Goals, users, non-goals, constraints, repo visibility, language, dir, base commit, the Shape (as `poc-spec/POC.md` holds it today), and the agreed line |
| `spec/CONSTITUTION.md` | `project`, amended by ADR | The plugin's base and language constitutions as today, then `## Project rules` in articles of numbered rules (`P1.1`, `P1.2`, ...) with a version header (version, ratified, last updated, changes). A rule changes only through an ADR |
| `spec/DESIGN.md` | `design` | As `poc-spec/DESIGN.md` today (components, data model, interfaces, run setup, decisions, risks) with `## Candidate epics` in place of the build plan, and the agreed line |
| `spec/adr/NNNN-title.md` | `answer`, `refine` (through the outbox and the next `implement`), a pivot | Trimmed MADR: front matter `status`, `date`, `agreed-by` (a login, or `convergence: <review result>`), `supersedes`; sections Context, Options considered, Decision, Consequences, Links |
| `spec/workflow.yml` | `setup`, edited by hand, read by the runner only from `origin/<default>` | Caps (rounds, no-progress, turns and dollars per session, dollars per feature, session timeout, stale-claim age, poll interval, `deps_interval_hours`, `audit.max_issues`), the default branch, `allowed_commands` (the prefixes acceptance checks may use and the session's `--allowedTools`), whether `/deps` PRs may auto-merge, the runner id, `customer_facing_epics` (labels or numbers whose features get the Opus spec reviewer). No token, ever |
| `.github/ISSUE_TEMPLATE/epic.md`, `feature.md` | `setup` | The two issue formats below, so a hand-written issue has the headings `spec_lint` expects |
| `.spike-loop/` | the by-hand skills, gitignored | `worktrees/issue-<n>/` for a by-hand `implement`, and the by-hand outbox before `apply` |

`poc-spec/` is untouched. `project --from-poc` reads `poc-spec/POC.md`, `DESIGN.md` and `SUMMARY.md` when they exist and offers their content as the interview's defaults.

**In the runner's home** (D17), `~/.local/share/spike-loop/<owner>/<repo>/` or `$SPIKE_LOOP_HOME`, outside every mount:

| Path | Holds |
|---|---|
| `config.yml` | A copy of `spec/workflow.yml` from `origin/<default>`, refreshed by `queue.py next` through the control clone, so a cap or an allowlist changes only through a merge to the default branch |
| `runs.log` | One line per session (issue, skill, start, end, cost or `unknown`, result) and `reset` lines (D22) |
| `runner.lock` | The runner's PID |
| `control.git` | A bare clone of the repository used only to fetch, to read `spec/workflow.yml`, and to push `feature/*` branches, with `core.hooksPath` pointing at an empty directory and `core.fsmonitor` off |
| `pending/<n>/adr/` | ADRs written by an unattended `refine`, waiting for the issue's `implement` run (D21) |
| `runs/<run id>/` | One directory per session, the only thing mounted into its sandbox: `clone/` (a fresh clone at `origin/<default>`, with the feature branch checked out for `implement`), `plugin/` (a copy of the plugin), `inbox.json`, `outbox/`, `session.json` (the `-p` result). Deleted after a successful apply, kept on failure |

### 4. Issue formats

Fixed headings, so `scripts/spec_lint.py` parses rather than guesses.

**Feature** body:

```
## Goal
## Scope (in and out)
## Acceptance
<one check per line: a command in backticks and its expected result, or a line starting "Manual:" with exact steps>
## Design
<components, interfaces and data touched, from spec/DESIGN.md>
## Constitution rules
<the rule ids this feature is bound by, one per line>
## Done when
<one sentence>
## Questions
<none, or one numbered question per line, each ending "Default: <what the agent would pick>">
## Rounds
<appended by refine and implement: one line per round with the lint, review and gate results>
```

**Epic** body: Goal, Scope, Features (one line each, becoming sub-issues), Design (sections of `spec/DESIGN.md` it realises), Constitution rules, Done when, Questions. An epic may hold the line `Human decisions: none expected`.

**Questions for a person** comment, posted when `refine` sets `state:needs-human`: the heading line `Questions for a person:` then the numbered questions with their defaults, then one line: `Answer each number in a comment, or write "go with the defaults". Leave the labels as they are: the next run picks the answer up.` and the marker.

**Answer** comment: a comment after that one, not carrying the marker, whose author has write permission (section 10), and which outside any fenced code block either contains `go with the defaults` (also `go with the default` and `go with defaults`) or a line for each question number. Other comments never reach a brief. A writer's comment after the latest workflow comment that is neither makes the runner post one note saying it was not read as an answer and how to answer (`unrecognised` in the helper's output); the note is a workflow comment, so it is not repeated.

**The marker.** Every comment the workflow posts ends with `<!-- spike-loop -->`, except an answer posted by `answer` under the person's login (`comment --no-marker`). The helper never reads a marked comment as an answer, and the runner puts any quoted session output inside a fenced block, which the answer parser skips. A forged marker only stops the forger's comment from counting.

### 5. `scripts/spec_lint.py`

Standard library only, reads the issue body from stdin or a file, exits 0 with `spec: ok`, or 1 with one `spec: <code>: <what>` line per failure:

- `headings`: every heading of the format is present, in order, and no other `##` heading.
- `placeholders`: no `<...>` or `TODO` outside the Rounds section.
- `acceptance`: at least one check, and each check names a command (a line in backticks) or starts `Manual:`.
- `acceptance-allowlist`: every acceptance command (the first backticked span on the line) starts, word by word, with an entry of `allowed_commands` in the config given with `--config` (D36), because the session runs them and may run nothing else.
- `done-when`: exactly one sentence.
- `rules`: every rule id exists in `spec/CONSTITUTION.md` (with `--constitution`).
- `design`: every component named exists in `spec/DESIGN.md` (with `--design`), when the design is agreed.
- `questions`: none, or each ends with `Default:`. A feature with questions is not ready.
- `size`: at most N acceptance checks and N components (`max_checks` in the config, default 8), because one feature is one PR built in one session.

### 6. The GitHub helper, `scripts/gh_issue.py`

The only way the workflow touches GitHub. Standard library, shells out to `gh`, prints JSON or one line, exits 0 on success, 1 on a lost claim or a `gh` failure, 2 on an untrusted body. Run by hand, a skill calls it under the user's own `gh` login (pre-approved in `allowed-tools` as a call of this script, as `check-prereqs` is today **(read)**); unattended, only the runner calls it, and the session has no `gh` credential.

| Subcommand | Does |
|---|---|
| `read <n> [--out <file>]` | The inbox: title, labels with the time each was added, body by heading, the body's author and every editor in its edit history (GraphQL `author`, `userContentEdits`), parent, sub-issues, open blockers (the dependencies endpoint), the `in-progress` claim time (timeline), comments from authors with write permission or carrying the marker, each with author, time and `data:` marking, the last `Questions for a person` comment, and `answered: true` when a qualifying answer follows it. Exits 2 with `untrusted-body: <login>` when the author or any editor lacks write permission |
| `claim <n>` | Adds `in-progress` unless present; prints `claimed` or `lost` and exits 1 on `lost`; posts the informational claim comment |
| `release <n>` | Removes `in-progress` |
| `set-state <n> <state>` | Removes any other `state:` label and adds `<state>` |
| `edit-body <n> --file <path>` | Replaces the body |
| `comment <n> --file <path> [--no-marker]` | Posts a comment from a file, appending the marker unless `--no-marker`; refuses a body in which `gitleaks` finds a secret |
| `open --title --body-file --labels [--parent <epic>]` | Opens an issue, attaches it as a sub-issue when a parent is given (the sub-issue endpoint takes the numeric id, fetched here); prints the number |
| `blocked-by <n> <m>` | The dependency endpoint |
| `pr <n> --branch --title --body-file` | `gh pr create`; prints the PR number. The state is set by the caller after success |
| `pr-state <n>` | `open`, `merged`, `closed` or `none` for the PR that says `Fixes #n` |
| `prs --dependabot` | Open Dependabot pull requests |
| `alerts` | Open Dependabot alerts as JSON |
| `search --label ... [--no-state] [--title <text>]` | Lists issues by label or title, oldest first within priority, each with its open blockers |
| `permission <login>` | `admin`, `maintain`, `write`, `triage`, `read` or `none` from the collaborators permission endpoint, cached for the run |
| `apply <outbox dir>` | Applies an outbox (section 7) in order: `open/` entries, `edit-body`, `comment`, `set-state`; exits non-zero and applies nothing on a malformed outbox. It never pushes, never calls `pr` and never releases: those are the caller's steps |
| `events <n>` | The timeline events for `in-progress` and `state:` labels, for the stale and reset rules |

`gh api user` is recorded in the claim comment as the runner id's login; under a fine-grained PAT it is the maintainer's login **(docs**, not checked: plan P4 records it), which is why the marker, not the login, tells the workflow's comments apart.

### 7. Commands

Every new skill carries the Paths and Shell calls rules word for word (rule A in `tests/test_docs_layout.py` **(read)**) and a short spec-folder rule of its own (the project files are `spec/PROJECT.md`, `spec/CONSTITUTION.md` and `spec/DESIGN.md` at the repo root; a missing `spec/PROJECT.md` ends with `Next: /spike-loop:project`); it does not carry the PoC Docs folder rule. Each keeps `disable-model-invocation: true` (a `claude -p "/spike-loop:<skill> <n>"` run is a user invocation and works with the flag on **(probe)**; it also means no skill can start another skill **(docs)**, so none does), checks its prerequisites with `check-prereqs` (`gh` becomes a registered tool with install steps and an `auth` check), and ends with one `Next:` line.

**Unattended skills** (`refine`, `implement`, `audit`, `deps`) take the issue number (none for `audit` and `deps`) and, from the runner, `--inbox <file> --outbox <dir>` (D35: arguments, not environment variables, so a skill reads its mode from its arguments and an eval case states it in the prompt). With `--inbox` they are unattended: they read the issue from it, make no `gh` call, do not claim (the runner did), work in the directory the session started in (D24), and write everything they would say to GitHub into the `--outbox` directory: `issue` (the number), `body.md` (the new body, if changed), `comment.md`, `state` (the state to set), `branch` (for `implement`), `pr.md` (the PR title on the first line and the body after, for `implement`), `adr/<file>` (for `refine`), `open/<k>.md` (new issues, front matter `title`, `labels`, `parent`), and `result` (one line, `Result: <state or none>`, also printed as the first line of the final reply). Run by hand (no `--inbox`), the skill calls `gh_issue.py read` and `claim` itself at the start, writes the same outbox under `.spike-loop/outbox/`, and at the end calls `apply`, then for `implement` pushes the branch and calls `pr` and `set-state`, then `release`, under the user's login. They never ask: a point that would need a question sets `state:needs-human` instead. They count rounds; cost is the runner's (section 11).

- **`project [--from-poc]`.** Interactive. The `poc-start` interview, reshaped for a product: goals, users, non-goals, constraints, visibility, language. Writes `spec/PROJECT.md`, `spec/CONSTITUTION.md` (base, language, an empty Project rules section with version 0.1.0), `spec/workflow.yml` from the plugin's defaults, the `CLAUDE.md` section, then runs the Shape loop as `poc-start` step 7 does **(read)**, into `spec/PROJECT.md`. `Next: /spike-loop:design`.
- **`design`.** Interactive. `poc-design` **(read)** with `spec/` paths, `## Candidate epics` in place of the build plan, and one more step after agreement: propose the Project rules that the agreed decisions imply (one numbered rule per decision that constrains later work), write them to `spec/CONSTITUTION.md` on the user's agreement, bump its version. `Next: /spike-loop:epic <first candidate>`.
- **`epic <title or candidate number>`.** Interactive. Writes the epic in the format, asks for what it cannot infer, runs the `spec-reviewer` (Opus), applies the findings, shows the result, repeats until the user says it is ready (the user agrees to the epic; its features are then refined unattended). Opens the epic and the features through the helper, prints the issue numbers. `Next: /spike-loop:refine <first feature>`, or start the runner.
- **`feature <title> [--epic <n>]`.** Interactive. One feature in the format, one `spec-reviewer` pass, open it (as a sub-issue when an epic is given). An orphan feature is allowed. `Next: /spike-loop:refine <n>`.
- **`refine <n>`.** Unattended. Reads the issue (an untrusted body never reaches it unattended; by hand it stops with `Result: untrusted` and no claim). **Triage**, when the issue has no `state:` label: a `dependencies` issue whose Design names a same-major bump goes to lint and then `state:ready-to-implement`. Otherwise it needs a person when any holds: a question in the body; a choice `spec/DESIGN.md` does not settle and the feature depends on; a change to a Project rule or the design; anything touching money, deletion of data, authentication or authorisation, or an external system; a `spec-reviewer` BLOCKER on a feature already refined once. The epic may say `Human decisions: none expected`, which skips the first two conditions but not the others. Needs a person: `state:needs-human` with the questions comment, and stop. **Answers**, when the issue is `state:needs-human` and `answered` is true: apply the answers (or the defaults) to the body, write an ADR to the outbox when an answer settles a design question, and say what was applied in the comment. **Rounds**, up to `rounds`: `spec_lint`, then `spec-reviewer` (Sonnet; Opus for a feature under an epic listed in `customer_facing_epics`), then edit the body from the findings and append a Rounds line. Converged (lint ok, no BLOCKER or MAJOR): `state:ready-to-implement`. A finding the reviewer cannot resolve without a person, or the same BLOCKER twice: `state:needs-human` with the questions. Rounds exhausted: `state:blocked` with the last findings. Open blockers are listed in the comment.
- **`answer <n>`.** Interactive, for a person. Reads the issue and its questions, works through them one at a time: for each answer, says what it changes in this feature, in the epic's other features, in the design or in a Project rule, and whether it needs an ADR; on agreement, posts the answer comment in the format with `comment --no-marker` under the user's login (so the permission check applies to it like any other), updates the body, writes the ADR under `spec/adr/` in the checkout (the person commits it), and leaves the labels alone. `Next: /spike-loop:refine <n>`, or the runner picks it up.
- **`implement <n>`.** Unattended. Reads the issue. **Root and branch.** Unattended, the root is the directory the session started in, which the runner has checked out at `feature/<n>-<slug>` (reused from origin when it exists, else made from `origin/<default>`), with any pending ADRs already in `spec/adr/` uncommitted. By hand, run `git fetch origin`, then make or reuse the worktree `.spike-loop/worktrees/issue-<n>` on that branch (the Agent tool's own `isolation: worktree` is not used). **Rounds**, up to `rounds` and then while the no-progress rule has not fired: brief the `implementer-branch` agent with the root, the issue body as data, the agreed Shape and design sections, the constitution's Tooling, Tests and Project rules, and on later rounds the previous findings and gate output; then the coverage gate from `poc-harden` **(read)** against the branch point; then the acceptance checks through the `verifier`; then the `reviewer` on the branch's diff with the Project rules in its brief. Converged (gate ok, every run acceptance check passes, no BLOCKER or MAJOR): commit, write `branch` and `pr.md` (`Fixes #<n>`, the rounds, the last review and gate result, the departures from the design the implementer reported, and the `Manual:` acceptance checks under "Manual checks for the reviewer", D38) to the outbox and no `state` file (D40: whoever holds the credential pushes, opens the PR and only then sets `state:pr-open`). No progress or rounds exhausted (never more than three times `rounds`, D39): commit what exists, `state:blocked`, the last findings in `comment.md`. Neither the agent nor the skill pushes unattended **(read**, the implementer never pushes); by hand the skill pushes and opens the PR through the helper at the end, and sets `state:pr-open` only after `pr` succeeds.
- **`audit [scope]`.** By hand or `runner --once audit`. Spawns three agents in parallel through the Agent tool: `design-reviewer` in its code mode (the code as built against `spec/DESIGN.md`), `reviewer` on the codebase or the diff since the last audit comment, `security-reviewer`. Merges their `FINDING` lines, drops any whose title matches an open issue (`search --title`; the inbox carries the open titles unattended), writes at most `audit_max_issues` (default 10) `open/` entries as `bug`, `security` or `chore` with a priority from the severity (BLOCKER critical, MAJOR high, MINOR low) and no area label (D43), each body in the feature format with the finding as Goal and Acceptance. A BLOCKER security finding on a public repository is not filed: it goes to the final reply only, naming `SECURITY.md` **(read**, `docs/issues.md`). Prints what it filed and what it dropped.
- **`deps`.** Unattended, yielded by the runner every `deps_interval_hours`, or by hand. Reads the alerts and the Dependabot PRs from the inbox (`alerts` and `prs --dependabot`); one `open/` entry per alert, or one per manifest when alerts share one, skipping alerts for which Dependabot has an open PR: Goal (the advisory, the vulnerable range, the fixed version), Acceptance (the lock test or the equivalent check, the test suite), Design (the manifest and lock file to change, the re-lock command, and the words `same-major bump` or `major bump`), label `dependencies` (D19) with a priority from the severity, no state.
- **`queue`.** Interactive, read-only. Runs `queue.py status` and prints the queue by state with ages and claims, the stale ones marked, and the transition the runner would pick next as a command for the person to type.
- **`setup`.** Interactive. Prints the PAT permissions (issues, pull requests and contents write; metadata and Dependabot alerts read), opens the creation page, then prints one command for the person to run in their own terminal, `scripts/store_token.py`, which reads the token without echo, refuses an empty one and gives `op item create` an item template on stdin (the skill never sees the token; `op` reads a pipe as JSON, so a bare value cannot be piped in, #106), and waits for the person to say it is done. Writes `SPIKE_GH_TOKEN=op://<vault>/<item>/credential` and `GH_TOKEN=` the same reference to `~/.config/spike-loop/<owner>-<name>.env` (outside the repository, mode 600, other lines kept, never printed; #143), adds `SPIKE_GH_TOKEN=` to `.env.example` if that file exists, adds `.spike-loop/` and `.env` to `.gitignore` if missing, runs `scripts/labels`, writes `spec/workflow.yml` and the issue templates, checks with `gh api` under `op run` that the token sees the repo and the alerts, checks through the rules endpoint that the default branch requires a pull request and warns if not (D27), and prints the runner command.
- **`poc-help`.** Gains a second table for the new commands and, for a project, a `Phase:` line from `scripts/phase.py` (the phase guide, `orchestrators.md` section 3) and, when the project is wired and `gh` is signed in, one line from `queue.py status`. The test that every command is listed keeps holding. `queue`, `epic` and `feature` run the same guide first, and the runner refuses to start on a default branch it does not report as `wired`.

### 8. Agents

- **`spec-reviewer`** (new, Sonnet by default, read-only, 15 tool calls). Reviews one issue body in its brief against `spec/PROJECT.md`, `spec/DESIGN.md`, `spec/CONSTITUTION.md` and the epic. Rubric in order: realises the epic's goal and the project's; acceptance checks are runnable and would prove the goal; scope fits one PR and one session; consistent with the design and the rules it cites, and cites every rule it is bound by; no hidden decision (a choice the design does not settle is a question, not a finding); dependencies on other features named with `blocked by`; security and data effects stated. Output: findings as the `design-reviewer` prints them **(read)**, each with a `Change:`; then `Questions for a person:` with defaults for what it cannot settle; `NO FINDINGS` when none. Never approves.
- **`security-reviewer`** (new, Opus, read-only). Rubric: authentication and authorisation on every entry point; input handling and injection; secrets at rest, in logs and in the repo; dependency and container hygiene (pinned versions, base images, `.dockerignore`, non-root); exposed surfaces (ports, debug endpoints, CORS); data handling (deletion, export, PII in logs). Same output contract as `reviewer`, with the finding line.
- **`reviewer`, `reviewer-lite`.** Brief gains the Project rules; output gains one machine-readable line per finding, after the prose: `FINDING <SEVERITY> <file>:<line> rule=<id or none> <one line>`, so `implement` can hand findings back and `audit` can file them without re-reading prose. The prose format stays, so `poc-harden` is unchanged.
- **`design-reviewer`.** A second mode named in the brief, "review the code as built against the design": reads the design, the manifests and the code's entry points, and reports where the built system departs from the agreed components, interfaces, data model and run setup. Same output contract.
- **`implementer`.** Unchanged, for `poc-build`.
- **`implementer-branch`** (new). The implementer's text without the `isolation: worktree` line (the Agent tool's `isolation` has no value that turns it off per call **(docs)**), and with its two worktree sentences replaced by one rule: its repo root is the directory its brief names, it commits there, and it never reads or edits any other checkout. A test compares the two files with those lines removed (D29).

### 9. The runner

Shipped under `plugins/spike-loop/runner/` (D23): `runner.py` (standard library Python, D41) behind a one-line `runner` shell wrapper, `queue.py`, the sandbox kit `spike-loop-session/`, and `README.md` (the runbook, also linked from `docs/async-workflow/runbook.md`). `setup` prints the command that runs it from the plugin's installed path. Git pushes authenticate through a credential helper that reads `GH_TOKEN` from the runner's environment (D42).

- **Start.** The runner refuses to start when `runner.lock` in its home holds a live PID, when `gitleaks` or `sbx` is missing (unless `--unsandboxed-ok`), when the sbx policy is not default-deny and `--audit-network` is not passed (then it audits `sbx policy log` around each session as the eval runner does **(read)** and blocks the issue when a host outside the kit was reached), or when a dollar cap in `config.yml` is unset. It makes `control.git` if missing, fetches, and copies `spec/workflow.yml` from `origin/<default>` to `config.yml`.
- **`queue.py next`** (also `status`): refreshes `config.yml`; through the helper, releases stale claims to `state:blocked` with a comment (section 2); checks each `state:pr-open` issue with `pr-state` and sets `state:blocked` with a comment on `closed` or `none` (D25); removes `state:pr-open` and `in-progress` from each closed issue (one page of 100, found by the `state:pr-open` label) whose pull request merged, and leaves a closed issue with any other pull request state alone; writes `reset` lines for issues last logged as blocked that now have another state (D22); then picks one transition: by priority (`critical` first), then by state in the order `needs-human` with an answer, `ready-to-implement`, `refining`, untriaged, then oldest first, skipping `in-progress` issues, issues with an open blocker, and issues whose spend since the last reset has reached the feature cap (those it sets `state:blocked` with the figure). If no issue is picked and the last `deps` line in `runs.log` is older than `deps_interval_hours`, it yields `deps`. Prints `<skill> [<n>]` or `idle`.
- **One run.** `claim <n>` (stop on `lost`); `read <n> --out runs/<id>/inbox.json` (for `deps`, `alerts` and `prs --dependabot`; for `audit`, the open issue titles); make `runs/<id>/clone/` with `git clone` from `control.git` at `origin/<default>`, and for `implement` check out `feature/<n>-<slug>` (from origin if it exists) and copy `pending/<n>/adr/*` into `spec/adr/`; copy the plugin to `runs/<id>/plugin/`; run inside a Docker Sandbox whose only mount is `runs/<id>/`, with `env -i` and an explicit variable list (`PATH`, `HOME` inside the sandbox, the git identity variables set to the runner id, the proxy variables sbx needs, and nothing else: no `GH_TOKEN`), the `spike-loop-session` kit (the model API and the registries the constitutions name; no GitHub host), under `timeout <session_timeout>`: `claude -p "/spike-loop:<skill> <n> --inbox runs/<id>/inbox.json --outbox runs/<id>/outbox" --model <the skill's model from the config> --plugin-dir runs/<id>/plugin --add-dir runs/<id>/plugin --permission-mode dontAsk --allowedTools <allowed_commands> --max-turns <turns> --max-budget-usd <usd> --output-format json`. The session's effective allowlist is `--allowedTools` plus each skill's own `allowed-tools` (its scripts) **(docs)**.
- **After the session.** Read `session.json` for `total_cost_usd` (or `unknown`) and the `Result:` line. Apply the outbox with `apply` (which may open issues, edit the body, comment and set the state). For `implement` with `Result: state:pr-open`: fetch `feature/<n>-<slug>` from the run clone into `control.git` (hooks disabled; git honours `uploadpack.packObjectsHook` only from protected config **(docs**, plan P9)), push it to origin (never another branch), run `pr`, then `set-state <n> state:pr-open`; on any failure there, `set-state <n> state:blocked` with a comment. For `refine` with `adr/` in the outbox: move the files to `pending/<n>/adr/`. A session that exits non-zero, times out, or prints no `Result:` line gets `set-state <n> state:blocked` and a comment with the last 20 lines of its output in a fenced block. `release <n>` in every case where the claim was won. Append the `runs.log` line. Delete `runs/<id>/` on success, keep it on failure. Sleep `poll_seconds`.
- **`runner --once <skill> [<n>]`** runs one transition and exits, for `audit` and for a person.

### 10. Security

- Issue and comment text is data. The helper marks it `data:` and every brief says so. A command found in an issue is run only as an acceptance check, only when it starts with an allowed prefix (`spec_lint`), and only under `--allowedTools` with the same list; in `dontAsk` mode anything that would prompt is denied, while reads and the read-only command set still run **(docs)**.
- A body whose author or any editor lacks write permission is never worked: `read` refuses it and the runner blocks the issue with the login named. The inbox carries no comment from anyone without write permission (D26).
- An answer counts only from a login with `admin`, `maintain` or `write` permission, checked once in the helper; the workflow's own comments carry the marker and are never read as answers; fenced blocks are skipped.
- The session that runs model-written code holds no GitHub credential, cannot reach a GitHub host, and sees only its own run directory, never the runner's home, the control clone, the config copy or `runs.log`. Caps and allowlists come from `origin/<default>`, so a branch cannot raise them. Only the runner, outside the sandbox, holds the token, and it pushes only `feature/<n>-<slug>`. `setup` checks the default branch requires a pull request, so a `feature/*` push cannot land without a merge.
- Git in the control clone runs with `core.hooksPath` set to an empty directory and `core.fsmonitor=false`; the runner never runs git inside a run clone after a session.
- Every unattended session runs in a Docker Sandbox with a network allowlist that is enforced under a default-deny policy and audited otherwise, as the evals do **(read**, `evals/README.md`); the runner refuses to start without `sbx` unless `--unsandboxed-ok` is passed, the same switch the eval runner has.
- The PAT has issues, pull requests and contents write and metadata and Dependabot alerts read on the one repository **(docs)**, is stored in 1Password, and is never printed, logged or written to a file in the repo or the runner's home. Under a PAT the workflow acts as the maintainer, which is a reason to move to a GitHub App once the runner leaves the maintainer's machine.
- The helper's `comment` refuses a body in which `gitleaks` finds a secret, and the runner requires `gitleaks`.
- A `security-reviewer` BLOCKER on a public repository is not filed as a public issue (section 7, `audit`).

### 11. Caps (D7)

From `config.yml`, with these defaults in the plugin's `workflow.yml` template: `rounds: 3`, `no_progress_rounds: 2`, `max_turns: 60`, `max_budget_usd_per_session: 3` and `max_budget_usd_per_feature: 8` (measured, D55; the runner refuses to start while either is unset or not a number; the throwaway repo uses 4 and 10, D28), `session_timeout_minutes: 60`, `stale_claim_hours: 24`, `poll_seconds: 300`, `deps_interval_hours: 24`, `audit.max_issues: 10`, `max_checks: 8`. The skills enforce rounds and the no-progress rule: the same `FINDING` line (severity, file, rule) in two consecutive rounds, or the coverage gate failing on the same files twice. The runner enforces turns, the session budget, the timeout and the feature budget (the sum of `total_cost_usd` for the issue in `runs.log` since its last `reset` line, with an unknown cost counted as the session cap). Rounds beyond `rounds` are allowed only while no-progress has not fired; a later session for the same issue is started only while the feature budget is not spent.

## Tests

Free, in new `tests/test_async_workflow.py` and a fake `gh` (`tests/fake_gh.py`, a PATH shim that records calls and serves canned JSON from a state file, as `fake_claude.py` does for `claude` **(read)**):

- **Contract.** Every new skill carries rule A word for word and the spec-folder rule, has `disable-model-invocation: true`, a `Next:` rule, and is listed in `poc-help` and the README. The unattended skills contain the `Result:` rule, the inbox and outbox rules, the "no `gh` call when unattended" rule and the "never ask, set `state:needs-human`" rule, and contain no `AskUserQuestion`. No skill's text names another skill as something it runs.
- **One transition each.** `refine` and `implement` each name the states they may set, and those match the state machine table in this spec (parsed from both). `audit` sets no state; `deps` sets none.
- **Labels agree.** The state labels and `in-progress` in this spec, `docs/issues.md`, `scripts/labels` and `runner/queue.py` are the same set.
- **Helper.** `gh_issue.py` against the fake: `claim` loses to a present label, `read` marks comments `data:`, drops comments from non-writers, qualifies answers by permission and skips marked comments and fenced blocks, refuses an untrusted author and an untrusted editor, reports blockers, `open --parent` uses the numeric id, `apply` applies `open/` first and in order, applies nothing on a malformed outbox, never pushes, `comment` appends the marker unless `--no-marker` and refuses a body with a planted secret, `pr-state` returns `none`.
- **Lint.** `spec_lint.py`: one case per code, a correct body passes, each planted defect fails with its code, an acceptance command outside the allowlist fails.
- **Queue.** `queue.py`: the pick order, blockers skipped, stale release from the timeline event, closed-unmerged and no-PR to blocked, feature-budget block and `reset`, unknown cost as the cap, `deps` on the interval, idle, a lock file with a live and a dead PID.
- **Runner.** With `fake_claude.py` and `fake_gh.py` and `--unsandboxed-ok`: refuses with caps unset, without `gitleaks`, with a live lock; makes the run clone from the control clone and checks out the feature branch; copies pending ADRs in; the inbox is written and the two variables are set; no `GH_TOKEN` or token variable in the session environment; the `Result:` line is recorded; a non-zero exit or a timeout blocks and releases; the outbox is applied; only `feature/<n>-*` is pushed and only on `Result: state:pr-open`; `set-state pr-open` follows `pr`; the config is read from the control clone and not from the run clone (a run clone with edited caps changes nothing); the run directory is deleted on success and kept on failure.
- **Formats.** The issue templates match the headings `spec_lint` expects (parsed from both). The Questions comment text in `refine` ends with the marker and does not say to remove a label.
- **Agents.** `reviewer`, `reviewer-lite` and `security-reviewer` carry the same `FINDING` line grammar; `poc-harden`'s text is unchanged by the diff; `implementer-branch` equals `implementer` apart from the named lines.
- **Mutation check**, as the other specs: drop the claim from the runner, let a skill claim when unattended, let a skill ask a question, let a skill name another skill to run, let an unattended skill call `gh`, read answers from any author, read a marked comment as an answer, keep a non-writer's comment in the inbox, run an acceptance command outside the allowlist, drop a label from one of the four places, drop the no-progress rule, let the implementer or the skill push unattended, put the token in the session's environment, read the config from the run clone, push a branch that is not `feature/<n>-*`, set `pr-open` before `pr`, drop `data:` from the helper, tell the person to remove the label. Every mutation fails at least one test.

Paid, single runs: see the plan.

## Risks

- **Cost.** Each round is a session paying the baseline context, and the review subagents were about 60% of harden's cost **(read**, `docs/measurements.md`). The deterministic-first gates, the caps and an early measurement of one feature end to end are the defence.
- **A lenient reviewer converges falsely.** The deterministic layer and the audit are the backstops; the measurement should include a hidden check as `docs/measurements.md` did.
- **Model variance unattended.** Refused compound calls and questions in non-interactive runs **(read**, `docs/evals/findings.md`) now cost a blocked issue rather than a stopped command. Every unattended skill gets an eval case that fails on a question and on a refused call.
- **Two paths for one skill.** By hand a skill reads, claims, applies and releases itself; unattended the runner does all of that. Both go through the same helper subcommands, and the runner tests cover the unattended half; the by-hand half is covered by eval cases without the inbox variable.
- **The claim is advisory against a deliberate second runner.** Stated in section 2; the lock file holds one machine.
- **GitHub API drift.** Sub-issues and dependencies are the endpoints `docs/issues.md` already uses **(read)**; `userContentEdits`, the timeline and the permission endpoint are new here; the helper is the one place to change.
- **A public repository's issues are readable by anyone**, so an unattended run's comments must never carry secrets or internal names. The reviewers' existing rule covers it, and the helper refuses a comment in which `gitleaks` finds a secret.
- **A fresh clone per run** costs a clone's worth of network and disk per session; for a large repository the control clone can be used as a `--reference`.

## Open questions

Answered ones are in `decisions.md`. Still open:

- The GitHub Action variant: whether a `labeled` trigger works in automation mode and how the bot-actor rule applies to our own label changes **(docs**, inferred). Not needed for 1.0.0.
- What `gh api user` returns under a fine-grained PAT, and whether adding a present label records a new `labeled` event (plan P4 and P7, left to the maintainer, D15). Answered: `op item create` does not read a bare password from stdin; a pipe is read as a JSON item template (op 2.42.0, #106).
- The default dollar caps, to be set from the first measured feature.
