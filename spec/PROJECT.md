# Project: Spike Loop

Started: 2026-12-07 22:07 | Visibility: public | Language: python | Dir: . | Base: dbbfcea5dbe93e65f3b9074b339c3dec3c3e61f0

## Goals
1. A person who installs the plugin can take a proof of concept from a written question and success check to a handed-off package with the `/spike-loop:poc-*` commands, and every command ends with a `Next:` line naming the command to run next.
2. A maintainer can start a product with `/spike-loop:project` and `/spike-loop:design`, hold its work as GitHub issues with `state:` labels, and have the runner take an issue from `state:refining` to an open pull request without a person present, within the dollar caps in `spec/workflow.yml`.
3. A change to a skill, agent, script or the runner is caught before merge by the test suite (`./verify.sh`) and, for model behaviour, by the eval cases under `evals/`.
4. A release is a tagged version of the plugin whose changelog names every change a user can see.

## Users
- A Docker sales engineer or other Claude Code user who installs the plugin to run a PoC or a product through the loop.
- The maintainer, who runs the runner on their own machine, reviews every pull request it opens and decides the design.
- A contributor who changes a skill, agent or script and runs the tests and evals.

## Non-goals
- A hosted service or a web interface: the plugin runs inside Claude Code and the runner on a maintainer's machine.
- Support for coding agents other than Claude Code.
- Storing or processing customer data: the repository is public and nothing confidential goes in it.
- A GitHub Action or GitHub App identity for the runner in 1.0.0.

## Constraints
- The repository is public: nothing from a user's research-sources file, notes or connector list is committed.
- Helper scripts use only the Python standard library and run on Python 3.9 or later; the development toolchain needs 3.11 (`pyproject.toml`).
- Skills and agents are Markdown with front matter in the Claude Code plugin format, and only `plugins/spike-loop/` is copied into a user's plugin cache.
- Never use em dashes in skills, agents or docs.
- The runner holds no GitHub credential inside a session and reads `spec/workflow.yml` from the default branch only.

## Shape
Shape agreed: 2026-12-07 22:15 | Review: 4 findings, highest MINOR
- Job: a Claude Code plugin, not a service: Markdown skills and agents plus standard-library Python helper scripts and one runner script. The guide's table has no row for it, so no framework default applies.
- Framework: none. Skills are prompts, scripts use `argparse` and the standard library, and the tests use `unittest` discovered through pytest. A framework would add a dependency a user's plugin cache would have to carry. The scripts keep a Python 3.9 floor on purpose: the `python3` that ships with macOS Command Line Tools is 3.9, and many users of the plugin have no other. The guide lists 3.10 and older as end of life; that risk is accepted for scripts that use only the standard library.
- Datastore: none. State lives in GitHub issues and labels, in files under `spec/` and `.spike-loop/`, and in the runner's own home directory (`runs.log`, a bare clone, pending ADRs); a database would add a service to run.
- Runs: installed into Claude Code through the one-plugin marketplace in this repository. The runner runs on the maintainer's machine, one session at a time; each session runs in a Docker Sandbox with no GitHub credential, and the runner, on the host, holds the `gh` login, applies each session's outbox and opens the pull request. No Compose file, no container image of its own. A second runner on the same repository is unsupported: the claim comment and `stale_claim_hours` recover from one runner's crash, but two simultaneous claims can both win (probe P4).
- Checks and releases: `./verify.sh` is run by hand before a merge, by the maintainer and by a contributor; there is no CI workflow in 1.0.0. The eval cases run by hand with `evals/run_eval.py`, on a change to a skill, agent or the runner, and cost real money (the maintainer approves a run). The plugin's version is the `version` in `plugins/spike-loop/.claude-plugin/plugin.json` (`pyproject.toml` only names the development environment); a release is the changelog's Unreleased section renamed and a tag named `v` plus the version (`v1.0.0`) cut by hand.
- Ruled out: a FastAPI or other HTTP service for the runner (it would need hosting and a credential in a place the design keeps one out of); a database for run state (a JSON-lines log is enough for one runner); a GitHub Action as the runner (kept as issue #96 after 1.0.0); a CI workflow in 1.0.0 (one maintainer, and the checks need a 5-minute test run plus paid evals).
- Open questions: nothing runs the helper scripts' tests on Python 3.9 yet, and no test checks that the changelog's newest heading matches `plugin.json`; both are follow-up chores, not part of the Shape.
