# Issues and labels

All work on Spike Loop is tracked as GitHub issues on this repository: bugs, security findings, features, maintenance and investigations. A handoff document or a findings file may describe the work, but the issue is the record of what is open.

## Rules

- **Every issue gets exactly one type label and exactly one priority label.** A security finding caused by a defect gets `bug` and `security` (the one allowed pair).
- **Features, bugs and spikes get at least one area label.** Chores and dependency updates get one when it helps.
- **New issues without a priority** get `needs-triage` until someone sets one.
- **A bug** says what happened, what was expected, and how to reproduce it (the smallest steps, versions of Claude Code and the plugin). A **feature** says what problem it solves and how we will know it works.
- **Related work is grouped under an epic,** and order between issues is recorded as a dependency (below). Labels are never used for either.
- **Closing:** a pull request that fixes an issue says `Fixes #<n>` so the issue closes on merge. An issue closed without a fix gets `duplicate`, `wontfix` or `invalid`, with a one-line reason.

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

`needs-triage`, `duplicate`, `wontfix`, `invalid`, `good first issue`, `help wanted`.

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

The labels above are created once with `gh label create` (re-running with `--force` updates name, colour and description). Colours: type labels each have their own, priority runs from red (`critical`) to pale green (`low`), and all area labels share one colour.
