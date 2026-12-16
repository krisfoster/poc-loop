# Design: Spike Loop

Design agreed: 2026-12-08 12:11 | Review: 3 rounds, 31 findings, highest MAJOR (fixed, one filed as #143) | Amended: 2026-12-09 by ADR 0001 (Run setup, Decision 7, Risks 4 and 5, epic 3) and ADR 0002 (Run setup, Release line), 2026-12-16 by ADR 0003 (Data model, Runner home)
Shape: Shape agreed: 2026-12-07 22:15 | Review: 4 findings, highest MINOR

## Components
- PoC skills (`plugins/spike-loop/skills/poc-*`): the commands that take a proof of concept from a question and success check to a package, each ending with a `Next:` line.
- Issue-driven skills (`skills/project`, `design`, `setup`, `epic`, `feature`, `refine`, `answer`, `implement`, `audit`, `deps`, `queue`): the commands that write the spec files and issues, and the unattended transitions the runner calls.
- Agents (`agents/`): read-only reviewers (`spec-reviewer`, `design-reviewer`, `reviewer`, `reviewer-lite`, `security-reviewer`, `verifier`) and the workers (`researcher`, `debugger`, `packager`, `implementer`, `implementer-branch`), each with a brief and no history; the `research-protocol` skill is preloaded into several of them.
- Scripts (`scripts/`): standard-library helpers: `gh_issue.py` (the one way the workflow touches GitHub), `spec_lint.py`, `phase.py`, `diff_coverage.py`, `store_token.py`, `guide_age.py`, `session_state.py`, `time_check.py`, `labels`, `copy-constitution`, `check-prereqs`, and `skills/poc-sources/scripts/spike_sources.py`.
- Tests (`tests/`): the `unittest` suite run by `./verify.sh`, with fakes for `gh`, `claude` and `sbx`; it covers the scripts, the runner and the spec lint.
- Runner (`runner/runner.py`, `queue.py`, the `spike-loop-session` sandbox kit): polls issues, claims one, runs a skill in a fresh clone inside a Docker Sandbox, applies the session's outbox, pushes only the feature branch and opens the pull request.
- Evals (`evals/`): the harness, cases, fixtures and committed baselines that test model behaviour.
- Docs and templates (`docs/`, and under `plugins/spike-loop/` the `templates/`, `constitutions/` and `architecture/` folders): the spec, the findings, the guides and the files the skills copy.
- Hooks (`plugins/spike-loop/hooks/`): the session-start hook that reports the project's phase; `tests/test_session_hook.py` covers it.

## Data model
- Project files: `spec/PROJECT.md`, `spec/DESIGN.md`, `spec/CONSTITUTION.md` (numbered Project rules, ids like `P1.1`, changed only by an ADR), `spec/workflow.yml` (caps, allowed commands), `spec/adr/NNNN-slug.md`.
- Issue: a body in a fixed format (Goal, Scope, Acceptance, Design, Constitution rules, Done when, Questions, Rounds), one type label, one priority label, at least one `area:` label on a feature, bug or spike, and one `state:` label (`refining`, `needs-human`, `ready-to-implement`, `pr-open`, `blocked`) plus `in-progress` while claimed.
- Session files: an inbox in, an outbox out. Unattended, the runner's session directory holds `inbox.json` and `outbox/`; by hand, `implement` uses `.spike-loop/inbox/n.json` and `.spike-loop/outbox/n/`. The outbox holds `issue`, `body.md`, `comment.md`, `state`, `result`, `adr/`, `pr.md`, `branch` and `open/k.md` for each new issue to open.
- Runner home: `config.yml` (the copy of `spec/workflow.yml`), `runner.lock` (one runner per machine), `gitleaks.toml` (the secret-scan config the runner writes on every start: default rules, no allowlist), `runs.log` (one JSON object per line: a run with issue, skill, cost, result and times, or a `reset` line), `control.git` (a bare clone), `pending/` (ADRs waiting for implement), `runs/` (one folder per session).

## Interfaces
- Slash commands under the `spike-loop:` namespace, each ending with a `Next:` line, after a `Result:` line where the command has one.
- `gh_issue.py` with the subcommands `read`, `claim`, `release`, `set-state`, `edit-body`, `comment`, `open`, `blocked-by`, `pr`, `pr-state`, `prs`, `alerts`, `search`, `permission`, `apply`, `events` and `whoami`: reads an issue as an inbox, writes through the outbox, marks workflow comments, trusts a body only when its author and every editor have write permission.
- `runner --repo owner/name [--once skill [n]] [--probe] [--audit-network] [--unsandboxed-ok] [--home dir]`: exit 0 on success, 1 when `--probe` fails, 2 on a refusal to start or a runner error.
- `spec_lint.py` and `phase.py`: print lint codes and a three-line phase (`phase:`, `next:`, `because:`).
- `evals/run_eval.py list|dry-run|run|baseline|compare|report`.

## Run setup
- Install: the one-plugin marketplace in this repository; only `plugins/spike-loop/` is copied into a user's plugin cache.
- Runner: `op run --env-file` with a file outside the repo, then `sh plugins/spike-loop/runner/runner --repo owner/name --audit-network`, with Docker Sandboxes signed in and `gitleaks` installed.
- Configuration: `spec/workflow.yml` on the default branch, read from there only. Secrets by name only: `SPIKE_GH_TOKEN` and `GH_TOKEN` as `op://` references in a file outside the repository.
- Checks: `./verify.sh` (about five minutes); `tools/test-py39.sh` by hand for the Python 3.9 floor (about six minutes, needs 3.9 installed or network access, never run by a session); the evals by hand.
- Release: rename the changelog's Unreleased section, set `version` in `plugins/spike-loop/.claude-plugin/plugin.json`, and tag `v` plus the version by hand. 1.0.0 is issue #95; the Python 3.9 run and the changelog check are built (#147, #148), and probe P7 (#89) is closed with its writer and reader checks not run (ADR 0002).
- Test data: none stored; tests use fakes (`fake_gh.py`, `fake_claude.py`, `fake_sbx.py`) and temporary directories, and eval fixtures are small repositories under `evals/fixtures/`.

## Decisions
1. Work is GitHub issues with `state:` labels, not a local queue: a person sees and changes the state in the place they already review. Alternatives considered: a JSON queue file, which hides the work from reviewers.
2. The runner holds the GitHub login and sessions hold none: a prompt-injected session cannot reach GitHub. Alternatives considered: a token in the sandbox, which puts every issue body one injection from a write; a GitHub Action, which moves the same risk into a hosted runner (issue #96).
3. A body is trusted only when its author and every editor have write permission: an issue body is the main input an attacker can influence. Alternatives considered: trust the author only, which misses an edit by someone else.
4. Relations between issues are GitHub sub-issues and "blocked by", never labels: the platform keeps them consistent. Alternatives considered: `epic:` and `blocked` labels, which drift.
5. A design change or a Project rule change goes through an ADR; the run never edits `spec/DESIGN.md` or the constitution (D53). Alternatives considered: let the run edit them, which needs a reviewer rule for who may amend a rule.
6. Dollar caps are measured defaults, 3 per session and 8 per feature (D55), with a network audit that blocks an issue whose session reached a host outside the kit's list. Alternatives considered: no cap, which lets a runaway session spend without limit.
7. Standard library only, Python 3.9 floor, one runner (a shell wrapper, `runner.py` and `queue.py`): nothing to install in a user's plugin cache, and the `python3` that ships with macOS Command Line Tools is 3.9, which many users have and no other. The risk of an end-of-life interpreter is accepted for scripts that use only the standard library, on one condition, met by #147: a test run on Python 3.9 exists before 1.0.0, because the 3.11 toolchain cannot see a 3.10 or newer feature. Alternatives considered: dependencies in the scripts, which the cache would have to carry.
8. Model behaviour is tested by eval cases with committed baselines; the harness runs a case in a sandbox with a hidden `gh`. Alternatives considered: unit tests only, which cannot see a skill's behaviour.

## Risks and how to test them
1. Two runners claim the same issue (probe P4): the claim is not atomic. A second runner is unsupported (PROJECT.md Shape); the runner README covers only `runner.lock`, which stops a second copy on one machine, so epic 2 adds the limit to the README. An acceptance check for any claim change runs the P4 race against a fake `gh`.
2. A session reaches a host it should not: tested by the runner's host-matching test (`outside_allowlist`), which passes a GitHub host and look-alike hosts and expects each to be refused.
3. A skill's text drifts and the unattended run misbehaves: tested by the eval case for that skill, run live once before merge (`queue` and `setup` have none yet: epic 3).
4. A script uses syntax newer than Python 3.9 and the 3.11 toolchain does not notice: tested by `tools/test-py39.sh`, a 3.9 run of the script tests (#147), run by hand before a release and after a change to a script.
5. The changelog and `plugin.json` disagree at release: tested by `tests/test_changelog_version.py`, which checks that the newest versioned heading equals the version (#148).
6. A feature costs more than its cap: tested by the runner's feature-budget test with a fake `runs.log`, and by the cap measurements in `docs/measurements.md`.

## Candidate epics
1. Repository policy: Dependabot policy with the eval fixtures excluded, a changelog entry on every change, realises Run setup and Goal 4. Pinned third-party actions wait for a workflow to exist, after 1.0.0.
2. Runner hardening: label sync when a pull request merges, a guard or documented limit for a second runner (a sentence in the runner README), a P4 race test against `fake_gh.py` for Risk 1, realises Runner, Scripts, Interfaces, Data model and Risks 1 and 2 (the label sync and the claim both change `gh_issue.py` and the outbox). It also fixes `setup`'s Finish step (#143), which prints a runner command that does not run (it passes `--root`, which the runner lacks) and points at `.env` in the repository, not the file outside it that Run setup names. The GitHub Action and App identity are not in 1.0.0: see issue #96.
3. Test and eval coverage: eval cases for `queue` and `setup` (`poc-help` already has four), baseline refresh, realises Tests, Evals and Risk 3 (Risks 4 and 5 are built: #147, #148).
4. Documentation in the loop, after 1.0.0 (no goal in PROJECT.md calls for it yet): a docs subagent that reviews and writes documentation, realises Docs and templates and Agents.
5. PoC skills upkeep: keep the `poc-*` commands working beside the issue-driven ones, realises PoC skills, Issue-driven skills and Hooks.
