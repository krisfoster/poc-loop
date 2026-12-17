# CLAUDE.md

This repo is a public Claude Code plugin and one-plugin marketplace holding the Spike Loop PoC workflow. The plugin itself is `plugins/spike-loop/` (skills under `skills/`, subagents under `agents/`, plus `scripts/`, `hooks/`, `constitutions/` and `architecture/`), the marketplace's only entry; only that folder is copied into a user's plugin cache. `evals/`, `docs/` and `tests/` stay at the repo root.

## Repo rules

- Before any `git push`, `gh pr create` or `gh repo create --push`, review the outgoing changes for secrets and confidential information: customer names, internal hostnames and URLs, CRM or deal data, personal data, connector or workspace IDs. Scanners match patterns, not meaning. Never use `--no-verify`.
- This repo is public. Nothing from a user's own research-sources file, notes or connector list may be committed. User configuration lives outside the repo, in `~/.config/spike-loop/`.
- Checks: `./verify.sh` runs the Python constitution's four jobs (ruff format, ruff check, mypy `--strict`, pytest; about five minutes). `pyproject.toml` exempts the code that predates the toolchain (`plugins/`, `tests/`, `evals/`, `docs/`); new Python outside those trees, such as `tools/`, is checked in full. Run the tests alone with `python3 -m unittest discover -s tests`.
- Python 3.9: run `tools/test-py39.sh` by hand, on a host with Python 3.9 installed or network access, before tagging a release and after any change to a script under `plugins/spike-loop/scripts/`. `./verify.sh` runs on 3.11 and cannot see syntax newer than 3.9, the floor in P4.1. An unattended session must not run it: uv downloads 3.9 from GitHub.
- Spell check: run `typos` on changed files before committing. Add intentional words to `_typos.toml`.
- Config lives in `.env` (gitignored), loaded by `.envrc`. Secrets are 1Password references run with `op run`. Never print, cat or commit `.env`.
- Never use em dashes in skills, agents or docs.
- Changelog: every pull request that changes the repo adds one line to `## Unreleased` in `CHANGELOG.md`, in the existing form (bullet, change in bold, issue number in parentheses, one or two sentences of what and why, no em dash). The author runs `python3 tools/changelog_check.py --issue <n>` before opening the pull request, and an `implement` session runs it before it commits; it fails a branch with no added line. Exempt: a branch whose diff touches only files under `docs/` and `spec/` (and `CHANGELOG.md`), and a release commit (only `CHANGELOG.md` and `plugins/spike-loop/.claude-plugin/plugin.json`); a release commit that touches other files, such as the `Status:` line in `README.md`, uses the `Changelog: none` trailer. Any other branch that needs no entry says so with a `Changelog: none` trailer line in one of its commit messages. An unattended `implement` session may use the trailer without approval, but its pull request body must say why.

## Issues

All bugs, security findings and future features are tracked as GitHub issues on this repo, following [docs/issues.md](docs/issues.md). When you find a bug, a security problem or a follow-up feature, propose an issue for it rather than leaving it only in a findings file or handoff note.

- Every issue gets exactly one type label (`bug`, `security`, `feature`, `epic`, `chore`, `dependencies`, `spike`; `bug` plus `security` is the one allowed pair) and exactly one `priority:` label (`critical`, `high`, `medium`, `low`). Features, bugs and spikes also get at least one `area:` label. No priority yet: `needs-triage`.
- Related work goes under an issue labelled `epic`, attached as GitHub sub-issues. Order between issues is a "blocked by" dependency. Never use labels for either.
- A security issue that could be exploited in shipped code is never opened as a public issue: use a private report (`SECURITY.md`) and open the public issue only after the fix is released. Low-risk findings (for example a vulnerable package in an eval fixture) can be public.
- Ask before creating, editing, labelling or closing an issue: show the title, labels and body first.
- A pull request that fixes an issue says `Fixes #<n>`.

Project spec: `spec/`. All paths are relative to the repo root. At session start read `spec/PROJECT.md`, `spec/DESIGN.md` and the Project rules in `spec/CONSTITUTION.md`. Work is tracked as GitHub issues with state labels (`docs/issues.md` of the spike-loop plugin): never set or remove a `state:` or `in-progress` label by hand except to unblock an issue. Follow `spec/CONSTITUTION.md`: its tooling, its tests and its Project rules. Decisions after the design is agreed are ADRs under `spec/adr/`.
