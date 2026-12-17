# Issues and labels

All work on Spike Loop is tracked as GitHub issues on this repository: bugs, security findings, features, maintenance and investigations. A handoff document or a findings file may describe the work, but the issue is the record of what is open.

## Rules

- **Every issue gets exactly one type label and exactly one priority label.** A security finding caused by a defect gets `bug` and `security` (the one allowed pair).
- **Features, bugs and spikes get at least one area label.** Chores and dependency updates get one when it helps.
- **New issues without a priority** get `needs-triage` until someone sets one.
- **A bug** says what happened, what was expected, and how to reproduce it (the smallest steps, versions of Claude Code and the plugin). A **feature** says what problem it solves and how we will know it works.
- **Related work is grouped under an epic,** and order between issues is recorded as a dependency (below). Labels are never used for either.
- **Closing:** a pull request that fixes an issue says `Fixes #<n>` so the issue closes on merge. An issue closed without a fix gets `duplicate`, `wontfix` or `invalid`, with a one-line reason.
- **Changelog:** a pull request that changes the repo adds one line to `## Unreleased` in `CHANGELOG.md`, in the existing form (bullet, change in bold, issue number in parentheses, one or two sentences of what and why, no em dash). The author runs `python3 tools/changelog_check.py --issue <n>` before opening the pull request, and an `implement` session runs it before it commits; it fails a branch with no added line. Exempt: a branch whose diff touches only files under `docs/` and `spec/` (and `CHANGELOG.md`), and a release commit (only `CHANGELOG.md` and `plugins/spike-loop/.claude-plugin/plugin.json`); a release commit that touches other files, such as the `Status:` line in `README.md`, uses the `Changelog: none` trailer. Any other branch that needs no entry says so with a `Changelog: none` trailer line in one of its commit messages. An unattended `implement` session may use the trailer without approval, but its pull request body must say why.

## Labels

### Type (exactly one)

| Label | Use |
|---|---|
| `bug` | Wrong behaviour in shipped skills, agents, scripts or docs |
| `security` | A security finding. Added alongside `bug` when the cause is a defect |
| `feature` | New capability or a change in behaviour |
| `epic` | A parent issue that groups related work as sub-issues |
| `chore` | Maintenance with no change in behaviour: refactors, cleanup, release steps |
| `dependencies` | Dependency updates (Dependabot applies this label itself) |
| `spike` | An investigation that ends in a decision, not code |

### Priority (exactly one)

| Label | Meaning |
|---|---|
| `priority:critical` | Do now: an exploitable security issue, data loss, or a broken release |
| `priority:high` | Next in the queue |
| `priority:medium` | Planned, not urgent |
| `priority:low` | Nice to have |

### Area (one or more)

| Label | Covers |
|---|---|
| `area:usability` | Command flow, prompts, messages, `Next:` lines |
| `area:architecture` | Structure of skills, agents, scripts and state files |
| `area:new-language` | A constitution for a new language |
| `area:constitutions` | The existing constitutions and the harden coverage gate |
| `area:evals` | Eval harness, cases, graders and fixtures |
| `area:testing` | Unit tests, mutation and property testing, flaky tests |
| `area:prerequisites` | `scripts/check-prereqs`, install messages, tool detection |
| `area:portability` | Windows, Linux, shells, marketplace installs |
| `area:model-behaviour` | Model limits and wording drift |
| `area:cost` | Token cost and run time |
| `area:docs` | README, workflow, specs |
| `area:release` | Versioning, changelog, tags, CI |

### Status (optional)

`needs-triage`, `duplicate`, `wontfix`, `invalid`, `good first issue`, `help wanted`, and `in-progress` (below).

### State (at most one, set by the asynchronous workflow)

The issue-driven workflow (`docs/async-workflow/spec.md`) records where an issue stands as one `state:` label, and holds an issue it is working on with the status label `in-progress`. These labels are set and removed by the workflow's commands and runner; a person changes a `state:` label only to unblock an issue, and never sets `in-progress` by hand.

| Label | Meaning |
|---|---|
| `state:refining` | The next step is a refine run |
| `state:needs-human` | Waiting for a person to answer the questions in the latest `Questions for a person` comment. Leave the label on: the next run picks the answer up |
| `state:ready-to-implement` | The spec converged; the next step is an implement run |
| `state:pr-open` | A pull request that fixes the issue is open |
| `state:blocked` | A run stopped; the last comment says why and what to do |
| `in-progress` | Status, beside the state label: a run holds this issue |

Rules: at most one `state:` label per issue; `in-progress` is set and removed only by the workflow. The state labels never stand for grouping or order (the rule below still holds).

## Dependabot

`.github/dependabot.yml` sets the policy. Dependabot opens weekly patch and minor updates of the repo's real dependencies (the root `uv` entry) and its security PRs for them; security PRs need the repository's Dependabot security updates setting on. Major bumps are left to the `deps` skill. The deliberately vulnerable pins in `evals/fixtures/` are excluded with an `ignore` rule per fixture directory. The `deps` skill skips an alert that already has an open Dependabot PR (its step 4) and handles the rest, including major bumps.

Alerts on the fixture pins exist whether or not Dependabot opens PRs for them. They stay open until the maintainer dismisses them (and also if a security update ever bypasses `ignore`), and `deps` will see them until then, so the maintainer dismisses them with reason `tolerable_risk` or `not_used` right after the merge:

```
gh api -X PATCH repos/<owner>/<repo>/dependabot/alerts/<number> -f state=dismissed -f dismissed_reason=tolerable_risk -f dismissed_comment="eval fixture, pinned on purpose"
```

## Branch protection

`main` is protected (#149): a change reaches it only through a pull request, and force pushes and deletion are refused. The rule applies to admins too, so the maintainer cannot push straight to `main` either. Not enforced, on purpose: approvals (0 required, one maintainer), signed commits (the runner's commits are unsigned and a merge commit brings them in, so every runner pull request would be refused) and status checks (there is no CI in 1.0.0). A pull request is merged with a merge commit.

## Epics and dependencies

GitHub tracks both natively; labels are not used for either.

- **Epic:** an issue labelled `epic` whose work items are attached as **sub-issues**. The epic shows the children and a progress bar of closed ones. Close the epic when its last sub-issue closes. An epic has its own priority and area labels; each sub-issue still gets its own type, priority and area.
- **Dependency:** when one issue cannot start until another is done, mark it **blocked by** that issue (the other side shows **blocking**). Use this for order between any two issues, inside or across epics.

Both are set from an issue's sidebar on GitHub, or with `gh api`: the sub-issue endpoint (`POST /repos/{owner}/{repo}/issues/{number}/sub_issues`) and the dependency endpoint (`POST /repos/{owner}/{repo}/issues/{number}/dependencies/blocked_by`). Both take the other issue's numeric `id` from `gh api repos/{owner}/{repo}/issues/{number} --jq .id`, not its number.

## Security findings

This repository is public, so a public issue discloses a problem to everyone.

- **Low risk** (for example a vulnerable package in an eval fixture, or a hardening idea): open a public issue labelled `security` (plus `bug` when it is a defect) with a priority.
- **Exploitable in shipped code** (skills, agents, scripts, constitutions): do not open a public issue. Report it privately as described in [SECURITY.md](../SECURITY.md). Once a fix is released, open a public `security` issue that links the advisory, and close it with the fix.
- Never put secrets, tokens, internal hostnames or customer details in an issue, public or private.

## Creating the labels

The labels above are created once with `gh label create` (re-running with `--force` updates name, colour and description). Colours: type labels each have their own, priority runs from red (`critical`) to pale green (`low`), all area labels share one colour, and all state labels share one. The plugin's `scripts/labels` creates the type, priority, `needs-triage`, state and `in-progress` labels in any repository (`sh "${CLAUDE_PLUGIN_ROOT}/scripts/labels" --repo owner/name`); area labels are a project's own and are created by hand.
