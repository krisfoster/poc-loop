# Issues to open for the asynchronous workflow

The agent that built the workflow created no GitHub issue (D13). These are the epic and the follow-up issues the plan calls for, in the form `docs/issues.md` asks for, ready to open with `gh issue create` once the maintainer has read them. Everything built is on the branch `feat-async-workflow`; the epic below is the record of the work and the follow-ups are what the build left for a person.

## Epic

**Title:** Epic: the asynchronous, issue-driven workflow (1.0.0)
**Labels:** `epic`, `priority:high`, `area:architecture`
**Body:**

> Design: `docs/async-workflow/spec.md` (draft 3, reviews R.1 and R.3 applied, `review.md`). Decisions: `proposal.md` section 9 (D1 to D12) and `decisions.md` (D13 onward). Plan: `plan.md`.
>
> Built on `feat-async-workflow`: eleven commands (`project`, `design`, `setup`, `epic`, `feature`, `refine`, `answer`, `implement`, `audit`, `deps`, `queue`), three agents (`spec-reviewer`, `security-reviewer`, `implementer-branch`), the `FINDING` line and Project rules item in `reviewer` and `reviewer-lite`, the design reviewer's code mode, `scripts/gh_issue.py`, `scripts/spec_lint.py`, `scripts/labels`, the runner (`runner/runner.py`, `queue.py`, the `spike-loop-session` kit, the runbook), the templates, the state labels in `docs/issues.md`, the `gh` and `gh-auth` prerequisites, the eval harness fields `env` and `path_prepend`, and eval cases for every new command with self-checks. Unit tests: `tests/test_async_workflow.py`, `test_spec_lint.py`, `test_workflow_runner.py`, `test_workflow_core_skills.py`, `test_workflow_spec_skills.py`, `test_workflow_project_skills.py`, `test_workflow_producers.py`, plus the widened contract tests.
>
> Done when: the sub-issues below are closed and 1.0.0 is tagged.

## Sub-issues (the maintainer's steps the build could not take)

1. **Run the live GitHub probes P4 and P7 on a throwaway repository.** `spike`, `priority:high`, `area:testing`. Body: `plan.md` Phase 0, P4 (two claims at once; what `gh api user` returns under the fine-grained PAT; whether adding a present label records a `labeled` event) and P7 (`userContentEdits` and the collaborators permission endpoint for an owner, a writer, a reader and an outside account). Needs three accounts (D30). Record in `findings.md`. Done when both probes are recorded and `gh_issue.py` is adjusted if they differ from the docs.
2. **Run the sandbox probe P6 and the first unattended session.** `chore`, `priority:high`, `area:testing`. Body: `sbx login`, then `runner --probe` (runbook), then one `refine` on the throwaway repo through the runner with the provisional caps (D28). Done when `findings.md` holds P6 and one real `runs.log` line.
3. **Run the eval suite for the new cases.** `chore`, `priority:medium`, `area:evals`. Body: the new cases cost about 27 USD at their caps, above the 10 USD limit for an automatic run (D16), so they were defined and self-checked but not run. Command in `findings.md`. Fix what the live runs find; commit a baseline under `evals/baselines/`. Done when every new case has one passing live run.
4. **Manual run 4.5: three features through the runner.** `chore`, `priority:medium`, `area:testing`. Body: `plan.md` 4.5, about 30 USD, one feature needing a person and one hitting the round cap, with a decoy answer from a read-only collaborator that must be ignored. Done when recorded in `findings.md`.
5. **Measure one feature end to end and set the dollar caps.** `chore`, `priority:medium`, `area:cost`. Body: `plan.md` 7.2, the hidden-check method of `docs/measurements.md`; set `max_budget_usd_per_session` and `max_budget_usd_per_feature` defaults in `templates/workflow.yml` from the result. Done when `docs/measurements.md` has the figures and the template has numbers.
6. **Dog-food: one chore of this plan through `refine` and `implement` on this repository.** `chore`, `priority:low`, `area:testing`. Body: `plan.md` 7.3. Done when the PR it opens is reviewed and merged.
7. **Release 1.0.0.** `chore`, `priority:high`, `area:release`. Body: pre-push review, PR, `reviewer` on the final diff, merge, tag `v1.0.0`; the CHANGELOG entry is written under Unreleased. Blocked by 1 to 3. Done when the tag exists.

## Follow-ups (future work from the spec)

8. **A GitHub Action as a second runner.** `feature`, `priority:low`, `area:architecture`. Body: `spec.md` Non-goals and `plan.md` Future work: a workflow on `issues: labeled` calling `/spike-loop:implement <n>` with the plugin from the marketplace; test the `labeled` trigger and the bot-actor rule first. The outbox shape fits it.
9. **A GitHub App identity for the runner.** `feature`, `priority:low`, `area:architecture`. Body: so the workflow's comments and commits are not the maintainer's, and the claim can be a real lock (D18).
10. **Read pull request review comments back into a `state:pr-open` issue.** `feature`, `priority:low`, `area:usability`.
11. **Area labels for `audit` and `deps` issues.** `feature`, `priority:low`, `area:usability`. Body: an `areas:` map in `workflow.yml` (D43).
12. **The phase guide: `scripts/phase.py` and its callers.** `feature`, `priority:medium`, `area:usability`. Body: `docs/async-workflow/orchestrators.md` section 3 (D48). A deterministic script that prints `phase:`, `next:` and `because:` from the `spec/` markers, the caps, the templates and an optional saved label list; called by `poc-help`, `queue`, `epic`, `feature` and the runner's start in place of their prose checks. Acceptance: a table-driven test over one fixture per phase plus a reopened design and a malformed `workflow.yml`; the four skills name the script in their allowed tools; the runner refuses to start with the script's `because:` line when the default branch is not `wired`. Done when `poc-help` on a project between Designed and Wired ends with `Next: /spike-loop:setup`.

Open the epic first, then each sub-issue with `--parent` through `python3 plugins/spike-loop/scripts/gh_issue.py open --title ... --body-file ... --labels ... --parent <epic>`, or from the GitHub sidebar. Issue 7 is `blocked by` 1, 2 and 3.
