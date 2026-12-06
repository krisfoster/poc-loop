# Proposal: the asynchronous, issue-driven workflow

Status: decisions agreed 2026-12-05 (section 9), carried into `docs/async-workflow/spec.md` and `plan.md`. Written 2026-12-05 from the plugin at 0.6.0 (unreleased changes included) and the workflow sketch in the conversation that started it. Nothing here is built. The `-p` invocation question in section 6 was settled the same day: see `findings.md`, P1.

## 1. What changes, in one paragraph

The Spike Loop today is a synchronous, single-question PoC loop: one person, one session at a time, three files in `poc-spec/`, every step typed by hand, every agreement given by hand, nothing written outside the repo. The new workflow is a product-development loop: a project with a constitution and a design, epics and features held as GitHub issues, an orchestrator that picks up issues by label and runs generation, review and implementation unattended, and people who step in only where an issue says it needs them. The two share their foundations (constitutions, architecture guides, the design reviewer, the implementer in a worktree, the coverage gate, the reviewer rubric, the "generate, review, revise until it converges" loop) and differ in state (GitHub issues instead of `LOG.md`), in trigger (labels instead of a typed command) and in who agrees (a convergence rule instead of a person, except where a person is asked for).

## 2. The new workflow as a state machine

Everything the orchestrator does is a transition on an issue's labels. Writing it down this way is what makes the unattended part safe: each skill does exactly one transition, claims the issue before it starts, and leaves a comment saying what it did.

```
                 /epic, /feature (interactive or orchestrated)
                            |
                            v
   +------------------- needs-triage -------------------+
   |  triage: does this feature need a decision          |
   |  only a person can make?                            |
   +------------+----------------------------+-----------+
                | no                         | yes
                v                            v
          state:refining                state:needs-human
     (2 to 3 rounds: spec lint,       (comment lists the questions;
      spec reviewer, revise)           a person answers in a comment,
                |                      or says "go with the defaults",
                | converged            and removes the label)
                v                            |
       state:ready-to-implement  <-----------+
                |
                | implement (orchestrated or /implement <n>)
                v
         state:implementing  --- rounds: implementer, coverage gate,
                |                reviewer, fix ... until no BLOCKER
                |                or MAJOR and the gate passes
                v
          state:pr-open  (PR says "Fixes #n"; merging is a separate
                |         process, by a person or branch protection)
                v
             closed (by the merge)

   Any state --> state:blocked  when the round cap, the cost cap or
                                a refused tool stops the run; the
                                comment says why and what to do.
```

Epics follow a shorter path: `/epic` writes the epic and its feature list, the spec reviewer reviews it, the skill applies the changes, and the epic's features are opened as sub-issues in `needs-triage`.

Two more producers feed the queue without a person: `/audit` (the architecture review that orchestrates specialists and files issues) and `/deps` (Dependabot alerts turned into implementation tickets). Both open issues in `needs-triage` with a type label, and triage decides whether they go straight to refining.

## 3. How each part of the sketch maps onto the plugin

| Sketch | What exists today | Fit | What is missing |
|---|---|---|---|
| Start: plan the project, choose tech, frameworks, datastores, write a constitution and a design doc | `/poc-start` (interview, language detection, constitution copy, the Shape loop with the design reviewer), `/poc-design` (`DESIGN.md` with components, data model, interfaces, run setup, decisions, risks, build plan), `architecture/*.md`, `constitutions/*.md`, `scripts/copy-constitution`, `design-reviewer` | Strong. The Shape and design loops are exactly the "propose, revise, review, agree" conversation wanted. | `POC.md` is shaped around one question, one success check and a timebox. A project needs a brief (goals, non-goals, users, constraints) instead. The design's build plan (chunks for `/poc-build`) becomes a list of candidate epics. The constitution today is tooling and tests only; the project needs project rules too (architecture rules from the design, security rules, "never do X" decisions), because the spec reviewer and the code reviewer must check against them. |
| Epics with a full spec, saved to GitHub, reviewed automatically by a specialised agent that updates the epic | The design loop pattern; `design-reviewer` as the archetype of a read-only reviewer that returns ranked findings; `docs/issues.md` already defines `epic` with sub-issues and `blocked by` dependencies, and the labels exist on this repo | Pattern yes, target no. Nothing in the plugin writes to GitHub, and the workflow doc says so as a principle ("nothing is written to any external system"). | A `gh` prerequisite in `scripts/check-prereqs`. A label bootstrap for a target repo. A GitHub helper script so skills do not improvise `gh` calls (read an issue as structured text, post a comment, swap labels, add a sub-issue, claim). An `/epic` skill. A `spec-reviewer` agent (reviews a spec, not a plan and not code). The epic template. |
| Iterate over an epic's features, decide whether each needs a person | Nothing | Gap | A `triage` step (inside `/epic`, and in the orchestrator for issues that arrive without one) with a written rule for what counts as "needs a person": a choice the design does not settle, a change to the constitution or the design, anything touching money, data deletion, auth, external systems, or anything the spec reviewer marks BLOCKER twice. |
| Features that need no person: 2 to 3 rounds of generation and review with evals and checks against the constitution, then `ready-to-implement` | The Shape and design loops already do generate, review, revise. The eval harness shows how to run a skill headless and grade it deterministically. | Pattern yes. | A `/feature` skill (write or refine a feature spec as an issue). A deterministic `spec_lint.py` (the "evals and checks": has a done-when, has acceptance checks a verifier can run, names the epic, names the files or components it touches, no placeholders, cites the constitution rules it is bound by, size within a bound). A `/refine <n>` skill that runs lint, spec reviewer, revise for up to N rounds and then labels `ready-to-implement` or `needs-human` with the unresolved findings as the questions. |
| Features that need a person: label plus a comment with the questions; answers by comment or "go with the defaults"; label removed; orchestrator picks it up | Nothing | Gap | The label and comment format (one numbered question per line, each with the default the agent would pick). The orchestrator's rule for reading the answer (only from a collaborator, see security below). |
| A skill to work through a feature or epic that needs a person, iteratively, testing the implications of each answer | The Shape loop is this conversation, for a Shape. | Pattern yes. | An `/answer <n>` skill: reads the issue and its questions, works through them with the person, for each answer says what it changes elsewhere (other features in the epic, the design, the constitution), posts the answer comment, updates the spec, removes `needs-human`. |
| Asynchronous after start: `/epic` and `/feature` at any time; features ideally under an epic but not required | `docs/issues.md`: features get an area label; grouping is by sub-issue | Fine. | A rule for an orphan feature: allowed, labelled `feature` with no parent, triaged like any other. |
| Implementation: take a feature (interactive or from the orchestrator), iterate unattended under the constitution, 2 to 3 review rounds before a PR, keep going past 3 if findings or failures continue; merging separate | `/poc-build` (implementer in an isolated worktree, agreed design in the brief, commits in the worktree, never pushes), `/poc-verify`, `/poc-review` and the `reviewer` rubric (including "departs from the agreed design"), `/poc-harden`'s coverage gate (format, lint, type check, tests, 80% diff coverage against a base), `/poc-debug` | Strong, but every piece is single-shot and hands back to a person: the person merges the worktree, fixes the findings, re-runs. | An `/implement <n>` skill that owns the loop: one worktree for the whole feature (not one per implementer call, see 5.3), implementer round, coverage gate, reviewer, implementer fixes from the findings, repeat; exit on convergence, on a hard cap (cost, wall clock, rounds), or on a refused call. Then push the branch and open the PR with `Fixes #n`, the rounds summarised in the PR body. The `reviewer` keeps its rubric; the `implementer` keeps "never push" and the skill does the push. |
| An architectural review agent that orchestrates specialists (architecture, code review, security) and files tickets | `reviewer` (correctness, secrets, reproducibility, claims, basic security, invariants, agreed design), `design-reviewer` (a plan against the guides) | Partial. There is no security specialist and no review of a whole codebase against the design (the reviewer reviews a diff). | An `/audit` skill that runs three specialists in parallel through the Agent tool (`design-reviewer` pointed at the code versus the design, `reviewer` on the codebase or the diff since the last audit, a new `security-reviewer` with its own rubric: authn and authz, input handling, secrets at rest and in logs, dependency and container hygiene, exposed surfaces), merges and de-duplicates their findings against open issues, and files one issue per finding with type, priority and area labels in `needs-triage`. |
| A Dependabot agent that files tickets detailed enough for unattended implementation | `tests/test_fixture_locks.py` fails on a lock with a known advisory, and #30 was fixed by hand after a Dependabot alert | Gap | A `/deps` skill: `gh api repos/{owner}/{repo}/dependabot/alerts --state open`, one issue per alert (or per manifest when several alerts share one), with the advisory, the vulnerable range, the fixed version, the manifest and lock file to change, the command to re-lock, how to check it (tests, the lock test), labelled `dependencies` plus `security` with a priority from the advisory severity. Alerts Dependabot can fix itself (version-update PRs) are skipped and said so. |

## 4. What stays, what changes, what is new

### Stays as it is

- The `poc-*` commands and their tier 1 and 2 PoC loop. A PoC is still the right tool for answering one question in a timebox, and the new workflow is tier 3 of the existing table ("production-bound work growing out of a PoC: write a real spec in a fresh session"), now with commands behind it.
- The constitutions (base plus language), the architecture guides, `scripts/copy-constitution`, `scripts/diff_coverage.py`, `scripts/check-prereqs`, the Paths, Shell calls and Docs folder rules every skill carries, the tests that enforce them, and the eval harness.
- The agents `implementer`, `verifier`, `debugger`, `researcher`, `packager`, `reviewer`, `reviewer-lite`, `design-reviewer`, with small extensions (below).
- The principle that a reviewer returns findings and never approves. In the unattended path "approval" becomes a convergence rule (no BLOCKER or MAJOR, lint passes, within the round cap), not a reviewer saying yes.

### Changes

- The principle "nothing from the workflow is written to any external system" becomes "the PoC loop writes nothing outside the repo; the issue-driven workflow writes to the repository's own GitHub issues and pull requests, and nowhere else". It should be stated that narrowly, and the skills should be tested for it (the eval harness already audits hosts reached).
- `reviewer`: its brief gains the constitution's project rules, and its finding format gains a stable machine-readable line per finding (severity, file, line, rule) so `/implement` can hand findings back to the implementer and `/audit` can file them, without a model re-parsing prose.
- `implementer`: unchanged rules, but it must be able to run in a worktree the caller made, not only one the Agent tool makes (5.3).
- `design-reviewer`: a second mode, "review the code as built against the agreed design", for `/audit`.
- `docs/issues.md`: the state labels are added as a documented status family. The rule "labels are never used for grouping or order" stays.
- `/poc-help`: either lists the new commands too, or a second help command does. The test that every command appears in help and the README still holds either way.
- `disable-model-invocation`: every `poc-*` skill sets it to true so the model never starts one on its own. The new skills keep it, on the reading that a `claude -p "/spike-loop:<skill>"` run counts as a user invocation (section 6, to be tested first). If that test fails, the unattended skills drop the field, get narrow descriptions, and `tests/test_skills_contract.py` gets a rule for which skills carry it.

### New

Skills (D3): `project` (the project start), `design` (project-level design), `epic`, `feature`, `refine`, `answer`, `implement`, `audit`, `deps`, `queue` (the orchestrator's one pass: list, pick, run, report), `setup` (the token, labels and config utility, D12), and the orchestrator runner itself (a script, see section 6).

Agents: `spec-reviewer`, `security-reviewer`. Possibly `triager` if triage proves too variable as a step inside a skill.

Scripts: `gh_issue.py` (the one GitHub helper), `labels` (bootstrap a target repo's labels), `spec_lint.py`, `claim` and `release` as subcommands of the helper, a `budget` check for unattended runs (rounds, wall clock, cost from the `result` event, as the eval harness already reads it).

Files in a target repo: `PROJECT.md` (the brief), `CONSTITUTION.md` (base, language, project rules), `DESIGN.md` (project level), issue templates under `.github/ISSUE_TEMPLATE/` for epic and feature, and a `.github/spike-loop.yml` (or a section in `CLAUDE.md`) recording the label names, the default branch, the caps and the people allowed to answer.

## 5. Design points that decide whether the unattended part works

### 5.1 Claiming, idempotency and crashes

Two orchestrator runs must never work the same issue. Each skill's first write is a claim: add `state:implementing` (or `state:refining`) and assign the issue to the bot identity in one `gh` call, after re-reading the labels, and stop if the claim was lost. Every transition is re-runnable: a skill that finds its own comment and label from an earlier crashed run continues from there rather than starting again. A claim older than a configured age with no PR and no new comment is stale, and the next `queue` pass releases it to `state:blocked` with a comment. This is the same discipline the checkpoint State line gives the PoC loop, moved into labels.

### 5.2 Caps and the "keep going past three rounds" rule

The sketch says to continue past three rounds while findings or failures keep coming. Unattended, that needs a stop that is not a person: a wall-clock cap, a cost cap read from the session's `result` event (the eval harness already does this), and a "no progress" rule (the same finding, by rule and file, surviving two rounds). On any cap the skill labels `state:blocked`, posts what is left and the last findings, and leaves the branch pushed so a person can pick it up. The caps live in the target repo's config file so they are per project, and the defaults are conservative.

### 5.3 One worktree per feature

`/poc-build` relies on the implementer's `isolation: worktree`, which makes a new worktree per Agent call. A feature with several rounds needs one branch and one worktree for the whole run, so `/implement` makes the worktree itself (`git worktree add` on a branch named from the issue), and briefs the implementer with that path as its root. This changes the current rule that the brief never names a path (that rule exists because the Agent tool's worktree is unknown to the caller), and needs the implementer's `isolation` to be overridable or a second implementer agent definition without it. It is the one place the existing contract tests (`tests/test_skills_contract.py`) will need to change on purpose.

### 5.4 Prompt injection through issues and comments

An unattended agent that reads issue bodies and comments is reading text anyone can write on a public repository. The rules: act only on comments whose `author_association` is OWNER, MEMBER or COLLABORATOR (and, if configured, only named logins); treat all issue text as data in the briefs (the agents already treat content as data, and the skills should say it); never run a command that appears in an issue; and never let an issue body change the caps or the labels the orchestrator reacts to. `/answer` is the one path where a person's comment changes the plan, and it checks the author before it reads the answers.

### 5.5 Identity and permissions

The orchestrator writes to GitHub, so it needs a token with issues and pull-requests write and contents write on the target repo, and nothing else. A fine-grained personal access token or a GitHub App installation token, held as a 1Password reference in `.env` and run with `op run`, as the repo rule says. The bot should commit under its own identity so its commits and comments are distinguishable from a person's. The implementer's "never make up a git identity" rule stays; the orchestrator sets the identity in the environment before it starts a session.

### 5.6 Run it in a sandbox

The implementation loop runs tests, package installs and arbitrary code from a PR branch without a person watching. The eval harness already runs headless sessions inside Docker Sandboxes with a network allowlist and audits the hosts reached. The orchestrator should reuse that: each `/implement` and `/audit` run in its own sandbox with the repo checked out, the GitHub API and the package registries the constitution names as the only hosts, and the token injected by the sandbox's credential proxy rather than copied into the sandbox. This is also what makes a broad `Bash` grant acceptable in an unattended run.

### 5.7 What "evals and checks against the constitution" means, concretely

Two layers, as in harden. Deterministic first: `spec_lint.py` for specs and the existing coverage gate for code, both free and exact, both stopping a round before any model is asked to review. Then the model reviewer with the constitution's project rules in its brief and a rule-coded finding line. The constitution gains a numbered rules section so a finding can cite `C-7` and `spec_lint` can check that a spec names the rules it is bound by.

## 6. Where the orchestrator runs

A plugin cannot run on a schedule or react to a GitHub event by itself: there is no hook event for either (the hook list has session, tool, task and file events only). So the skills are the unit of work, and something outside the plugin starts a session per issue. Checked against the Claude Code docs on 2026-12-05 (headless, routines, GitHub Actions, sub-agents and skills pages); the items marked unconfirmed were not found in the docs and need a test on a throwaway repo.

What the platform gives us:

- **Headless runs of plugin commands.** `claude -p "/spike-loop:implement 123"` is the documented pattern, with the plugin installed or passed with `--plugin-dir`. The caps the unattended loop needs exist as flags: `--max-turns`, `--max-budget-usd` (a client-side estimate that counts subagent spend and can overshoot, so leave headroom) and `--output-format json` (gives `total_cost_usd` and `session_id`, which the eval harness already reads). Unattended permissions come from `--permission-mode dontAsk` or `--permission-prompts none` plus `--allowedTools`; a plugin agent cannot set its own permission mode, so the runner sets it. Do not use `--bare`, which skips the plugin's hooks.
- **`disable-model-invocation: true` and unattended starts.** The skills doc says the field stops the model starting a skill on its own and stops a session-scoped scheduled task from running it, but leaves the user able to invoke it. A `claude -p "/spike-loop:implement 123"` run is a user invocation, so the local runner should work with the field kept on, which is what we want: the model must never start `/implement` by itself in an interactive session. This is implied by the docs' invocation table, not stated for `-p`, so it is the first thing to test. If it fails, the unattended skills drop the field and get narrow descriptions instead. Cloud scheduled tasks and `/loop` would need the field off in any case, which is one more reason the local runner comes first.
- **Nested subagents.** A subagent may spawn subagents up to three layers below the main conversation (`CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH`), and a plugin agent gets the Agent tool only if its `tools` list names it. So `/audit` can be a skill that spawns the three specialists directly (one layer), or an orchestrating agent that spawns them (two layers). Whether `isolation: worktree` works for an agent spawned by an agent is unconfirmed, which is another reason for `/implement` to make its own worktree (5.3).
- **GitHub Actions** (`anthropics/claude-code-action@v1`) in automation mode runs on any GitHub event, can load a plugin from a marketplace URL (`plugin_marketplaces` and `plugins` inputs) and run `prompt: "/spike-loop:implement 123"`, and can comment and open PRs with `contents`, `issues` and `pull-requests` write. A `labeled` trigger is inferred from "any event", not shown in an example. Two constraints matter: the actor needs write access, and a bot actor (our own orchestrator adding a label) is rejected unless listed in `allowed_bots`; and pushes made with the default `GITHUB_TOKEN` do not start other workflows, so a chain of label-triggered steps needs an app token or a PAT.
- **Cloud scheduled tasks** (`/schedule`, formerly routines) run a full Claude Code session on Anthropic's infrastructure with the repo cloned fresh, push to `claude/` branches, can open PRs, and can be fired by cron (one hour minimum), by an API call, or by GitHub issue events including `labeled`. Whether they can install our plugin is unconfirmed: the docs mention skills committed to the repo, not user plugins. They run in auto mode with a classifier, which is a different permission model from the one the plugin is tested under.
- **The Agent SDK** is a library you host. It adds in-process control (permission callbacks, streamed progress, shared state) that a cron job does not have, but for "poll, pick an issue, start a session" the docs' own advice is that cron with `claude -p` or an Action is simpler. It also needs API-key auth, not a claude.ai login.

Three candidate runners, and a recommendation:

| Runner | How | For | Against |
|---|---|---|---|
| **Local runner** (cron, a Pane loop or `/loop`) | A script lists issues by state label with `gh`, picks one, starts `claude -p "/spike-loop:<skill> <n>"` inside a Docker Sandbox with the caps as flags, and records the result | Reuses the eval harness almost as it is (isolated `HOME`, sandbox, network audit, cost from the `result` event). Nothing to deploy. Your login and your plugin install. Fastest to build and to debug | Runs only while your machine is up. Polling, not events. One machine, so one queue |
| **GitHub Actions** on `issues: labeled` | A workflow per transition (`state:ready-to-implement` starts `/implement`, `needs-triage` starts `/refine`) with the plugin loaded from the marketplace | Event-driven, no polling. Runs where the repo is, on an ephemeral runner, with a log per run anyone on the repo can read. Scales to several repos by copying one file | The label trigger is inferred and needs a test. Token plumbing (`allowed_bots`, an app token so our labels start the next workflow). Billing is an API key or a `setup-token` credential in a secret. Cannot use Docker Sandboxes as the isolation layer |
| **Cloud scheduled tasks** | A task per transition fired by the issue `labeled` event or hourly | No infrastructure at all | Plugin support unconfirmed, hourly minimum for cron, a permission classifier the skills were not tested under, research preview |

Recommendation: build the skills so that one command does one transition on one issue and needs nothing from its caller but the issue number and the caps. Then the runner is a thin shell around `claude -p`, and the three options are deployment choices, not design choices. Start with the local runner in Docker Sandboxes, because the eval harness has already solved isolation, cost reading and network audit for exactly this shape and because every failure is on your machine where you can read it. Move the stable transitions (`/implement`, `/refine`, `/deps`) to a label-triggered GitHub Action once the skills have eval baselines, and test the `labeled` trigger and the bot-actor rule on a throwaway repo before relying on them. Keep cloud scheduled tasks as a later option to re-check when plugin support is documented.

The runner itself stays out of the plugin directory (`scripts/` at the repo root or a documented one-file script users copy), because it holds deployment choices (sandbox, token, schedule) that a plugin should not impose.

## 7. Migration plan

Phases, each an epic on this repository with its features as sub-issues, built with the existing workflow until the new one can build itself. Each phase ships behind new commands and changes nothing a `poc-*` user sees.

1. **Decisions.** Work through section 9 and record the answers in this file as agreed; then this file becomes `docs/async-workflow/spec.md` and `plan.md` in the repo's usual layout.
2. **GitHub plumbing.** `gh` in `check-prereqs`; `scripts/gh_issue.py` with `read`, `comment`, `labels`, `claim`, `release`, `sub-issue`, `blocked-by`, `pr`; `scripts/labels` to create the label set in a target repo; a fake `gh` for tests (as `tests/fake_claude.py` does for `claude`); `docs/issues.md` gains the state labels. No skill changes yet.
3. **Project start.** `project-start` writes `PROJECT.md`, `CONSTITUTION.md` (base, language, a project-rules section with numbered rules) and runs the Shape loop; `design` at project level writes `DESIGN.md` whose last section is candidate epics instead of build chunks; the design reviewer is reused as is. Decide whether this is new commands or a mode of `/poc-start` and `/poc-design` (D3).
4. **Specs.** `spec-reviewer` agent, `spec_lint.py`, `/epic` (write, review, apply, open the epic and its features as sub-issues), `/feature` (one feature, under an epic or not), `/refine <n>` (the unattended rounds), `/answer <n>` (the human path). Eval cases with a scratch GitHub repository or the fake `gh`.
5. **Implementation.** `/implement <n>`: the one-worktree loop, caps, the PR. The implementer change for a caller-made worktree. The reviewer's rule-coded finding line. Run first interactively, then from `queue`.
6. **Orchestrator.** `/queue` (one pass: list issues by state label, pick by priority then age, run the one transition, report), the runner script around it (the decision in section 6), claiming and stale-claim release, the sandbox wrapping. A runbook in `docs/`.
7. **Producers.** `/audit` with `security-reviewer` and the design reviewer's code mode; `/deps`. Both file issues through the helper.
8. **Evals and release.** Cases for every new skill (the harness already has headless, multi-turn and cold-start cases and a sandbox mode); a `compare` baseline; version 1.0.0 because the command surface and the external-writes principle change.

A reasonable order of value: phases 2, 4 and 5 give an interactive version of the whole workflow (you run `/epic`, `/refine`, `/implement` yourself) before anything polls; phase 6 then removes the typing. Phases 3 and 7 can follow.

## 8. Risks

- **Cost.** Each unattended round is a fresh session paying the baseline context (55k to 90k cache-write tokens per session in the measurements), and the review subagents were about 60% of harden's cost. A feature that takes five rounds costs five sessions plus their subagents. The caps and the deterministic-first gates are the defence; the measurement should be redone on the new loop early, as `docs/measurements.md` did for the PoC loop.
- **Model variance in unattended paths.** The findings in `docs/evals/findings.md` (compound shell calls refused, asking a question in a non-interactive run, wording drift) all bite harder with nobody watching. Every unattended skill needs the "never ask, label `needs-human` instead" rule and an eval case that fails on a question.
- **A spec reviewer and an implementer that agree with each other.** Convergence can be false if the reviewer is too lenient. The deterministic layer and the hidden-test style of the measurements are the check; the arch audit is the backstop.
- **Scope of a plugin.** A plugin cannot run on a schedule by itself (section 6). The runner is outside the plugin, and the docs must say what the user has to set up.

## 9. Decisions

Worked through on 2026-12-05. Agreed items are recorded as decisions; two are still in discussion.

### Agreed

- **D1. One plugin.** `spike-loop` gains the new command family; the `poc-*` loop stays as tiers 1 and 2. Version 1.0.0 when it ships.
- **D2. Dark Factory: borrow the structure, not the content.** See 9.1 below for the review of its ADR template and constitution.
- **D4. State labels use the `state:` prefix**, in the style of `priority:`: `state:refining`, `state:needs-human`, `state:ready-to-implement`, `state:implementing`, `state:pr-open`, `state:blocked`. `needs-triage` stays as it is (it already exists and means "no priority yet").
- **D5. Local runner first, GitHub Action later.** Both call the same one-transition skills.
- **D6. Answers count from people with write access.** Agreed as OWNER, MEMBER and COLLABORATOR; amended after review R.1 (finding 7, `review.md`): those `author_association` values do not mean write access on GitHub, so the helper checks the collaborators permission endpoint for `admin`, `maintain` or `write` instead, which is what the decision meant. No login allowlist for now.
- **D8. Triage rule as written in section 3**, and an epic may mark all its features as needing no person, with triage still able to escalate one feature.
- **D9. Project files live in a tracked `spec/` folder**: `spec/PROJECT.md`, `spec/CONSTITUTION.md`, `spec/DESIGN.md`, `spec/adr/`. `poc-spec/` stays for PoCs.
- **D10. Merging.** A person merges feature PRs. `/deps` PRs may auto-merge when the checks pass, per repo in its config.
- **D11. One help command**, two tables, plus the queue's state when the repo has the state labels.
- **D12. A fine-grained PAT, created with a setup utility.** GitHub has no API for creating fine-grained PATs, so the utility guides the creation rather than doing it: it prints the exact repository permissions (issues: write, pull requests: write, contents: write, metadata: read), opens the creation page, then takes the token once, stores it in 1Password with `op item create`, writes the `op://` reference into `.env`, checks it works with read calls against the target repo, creates the labels and writes the repo's config file. The token is never printed or written in plain text.

### In discussion

- **D3. Bare command names.** Agreed, with one rename. The docs (skills, plugin create and loading pages, read 2026-12-05) say a plugin's skills are always namespaced, `/spike-loop:epic`, and that two plugins or a plugin and a personal skill with the same name both load with no error; a bare `/epic` resolves to a personal or project skill if one exists, and whether it reaches a plugin skill at all is not documented. So a collision costs nothing, and the plugin's own `Next:` lines already print the namespaced form. Checked across the plugins and user skills installed here: `epic`, `feature`, `refine`, `answer`, `implement`, `audit`, `deps`, `queue`, `design` and `setup` have no namesake; `start` has four (productivity, zoom, bio-research and slipway plugins), so the project-start command is `project` instead, to keep menus unambiguous. Agents follow the same rule (`spike-loop:spec-reviewer`), and a user agent of the same name wins the bare name, so skills call agents by their namespaced name as `poc-build` already does.
- **D7. Caps: which ones are worth having.** See 9.2.

### 9.1 Review of the Dark Factory ADR template and constitution

Read on 2026-12-05 from `claude_work/Dark_Factory`: `.darkfactory/templates/adr-template.md`, `adr-readme.md`, `.specify/memory/constitution.md`, and the harvested catalogue (105 ADRs from `adr/madr`, log4brains and others).

The ADR template is the full MADR 4 template, unchanged: YAML front matter (`status`, `date`, `decision-makers`, `consulted`, `informed`), then Context and Problem Statement, Decision Drivers, Considered Options, Decision Outcome with Consequences, Pros and Cons of the Options, Links. Status values `proposed`, `accepted`, `deprecated`, `superseded`, with only `accepted` counting as a constraint, and `NNNN-title.md` numbering. It is a sound, well-known format and nothing in it is wrong. It does not fit as it stands, for three reasons:

- Pros and Cons of the Options repeats Decision Drivers and Consequences in a second shape. For a record an agent writes and an agent reads, one shape is enough; the design's current one-line form (`decision: reason. Alternatives considered: what, and why not`) already carries the content.
- The people fields (`decision-makers`, `consulted`, `informed`) assume a meeting. Here a decision is agreed by a person in `/answer` or by the convergence rule in `/refine`, and the record should say which.
- The Links section points at the Dark Factory catalogue. Ours should link the issue, the constitution rule or design section the decision changes, and the ADR it supersedes.

Decision: a trimmed MADR for `spec/adr/NNNN-title.md`, keeping the numbering and the four status values: front matter `status`, `date`, `agreed-by` (a login, or `convergence: <review result>` for an unattended decision), `supersedes`; sections Context, Options considered (one line each with why not), Decision, Consequences (good and bad), Links (issue, constitution rule or design section, superseded ADR). The design's Decisions section stays one line per decision and links to an ADR when one exists. An ADR is written only for a decision made after the design is agreed (in `/answer`, in a pivot, or by `/refine` when it settles a design question), because that is where the history matters; the design doc already records the decisions made before agreement.

The Dark Factory constitution is worth borrowing from in form and not in content. Its form: articles of numbered rules, a version header (version, ratified, last updated, changes) and the rule that an ADR is the only thing that may supersede an article. That is exactly the numbered-rules section section 5.7 asks for, and the header gives the reviewers a version to cite. Its content (microservices by default, an nginx gateway in every design, KNative, a Kubernetes migration path for every solution) contradicts the plugin's architecture guides, which start from one process and one Postgres and treat Kubernetes as a later step with a stated reason. The `spec/CONSTITUTION.md` for a project is therefore: the plugin's base and language constitutions as today, plus a "Project rules" section in articles with numbered rules, written during `project` from the agreed design and amended only through an ADR.

### 9.2 Caps: time, turns, cost or rounds

The question was whether a wall-clock cap is useful at all, since turns are the better measure. The caps have different jobs and most of them are not time:

| Cap | Job | Where it lives |
|---|---|---|
| `--max-turns` per session | Stops a session that is looping (retrying a refused call, re-reading files). The one measure of "is it still making progress" the platform gives for free | The runner's `claude -p` flags |
| `--max-budget-usd` per session | Stops a session that is expensive without looping (large subagent fan-out). An estimate that can overshoot, so set with headroom | The runner's flags |
| Rounds per feature | Stops the generate, review, fix cycle. The default is 3; the cycle continues past 3 only while the no-progress rule has not fired | The skill, from the repo config |
| No-progress rule | The real convergence test: the same finding (rule and file) surviving two rounds, or the coverage gate failing on the same lines twice, means another round will not help. This is what makes "keep going past 3" safe | The skill |
| Cost per feature | The sum of the sessions' `total_cost_usd`, so one feature cannot consume the day's budget over many cheap-looking rounds | The runner, summed across rounds and written to the issue |
| Wall clock per session | A backstop for a hang, not a quality control: a test suite that never ends, a network stall, a package install waiting on a prompt. Turns do not catch this, because a hung tool call is one turn. The coverage gate already wraps tests in `timeout 600` for the same reason | `timeout` around `claude -p` in the runner, generous |
| Stale-claim age | Crash detection: a `state:implementing` label with no PR, no comment and no session for this long means the runner died. Nothing but time can detect this | The `queue` pass |

So: turns and cost are the per-session caps, rounds and no-progress are the per-feature caps, and time keeps only its two backstop jobs (a hung session, a dead runner). Proposed defaults, all in the repo config: 3 rounds, no-progress after 2 identical rounds, 60 turns per session (the implementer's own `maxTurns` is 50), a per-session and per-feature dollar figure to set after the first measured runs, 60 minutes per session as the hang backstop, 24 hours stale-claim age.
