# Prerequisites

What the Spike Loop commands need on your machine, how each is checked, and how to install it. The source of truth is the checker, `scripts/check-prereqs`; a test keeps this page in step with it. Design: `docs/prereqs/spec.md`.

Each command that needs a tool runs the checker as its first step. A missing **required** tool stops the command before it changes anything, with a message naming what to install and a `Next:` line. A missing **optional** tool skips only the step that uses it, and the command says so.

| Tool | Required? | Used by | For | Check | Install |
|---|---|---|---|---|---|
| `git` | required | every command except `poc-sources`, and every agent | finding the repo root and reading its state | `git --version` | macOS: `xcode-select --install` or `brew install git`; Debian or Ubuntu: `sudo apt install git`; Windows: install Git for Windows (https://git-scm.com/download/win) |
| `python3` | required for `poc-sources` and `poc-harden`, optional for `poc-research`, `poc-log`, `poc-checkpoint`, `poc-help`, `poc-start` and `poc-design` | `poc-sources`, `poc-harden`, `poc-research`, `poc-log`, `poc-checkpoint`, `poc-help`, `poc-start`, `poc-design` | the research sources helper (`poc-research` then uses public sources only); the coverage gate's measuring script; the time check in `poc-log`, `poc-checkpoint` and `poc-help` (skipped without it); the architecture guides' age check in `poc-help`, `poc-start` and `poc-design` (skipped without it) | `python3` runs and is 3.9 or later | macOS: `xcode-select --install` or `brew install python`; Debian or Ubuntu: `sudo apt install python3`; Windows: install Python 3 from https://www.python.org and make sure `python3` runs in Git Bash |
| `gitleaks` | optional | `poc-harden`, `poc-package` and the `packager` agent | the secret scan (skipped without it) | on `PATH` | macOS: `brew install gitleaks`; Debian or Ubuntu and Windows: see https://github.com/gitleaks/gitleaks#installing |
| `typos` | optional | `poc-harden` | the spell check (skipped without it) | on `PATH` | macOS: `brew install typos-cli`; Debian or Ubuntu and Windows: see https://github.com/crate-ci/typos#install |
| `gh-issues` | optional | `poc-help` | the GitHub issues pane (`/issues`), a third-party plugin for browsing issues and handing one to Claude; `poc-help` says so when it is missing and leaves out nothing | `claude plugin list --json` shows `gh-issues@claude-gh-issues` enabled | a third-party plugin, so read https://github.com/Jajaho/claude-code-github-issues first; then run `claude plugin marketplace add Jajaho/claude-code-github-issues` and `claude plugin install gh-issues@claude-gh-issues`, and sign in to the GitHub CLI with `gh auth login` |
| `uv` | required for Python PoCs | `poc-harden` (the coverage gate) | running the Python tools (the default runner) | `uv --version` | macOS: `brew install uv`; Debian or Ubuntu: `curl -LsSf https://astral.sh/uv/install.sh | sh`; Windows: see https://docs.astral.sh/uv/getting-started/installation/ |
| `node` | required for Node PoCs | `poc-harden` (the coverage gate) | running the Node tools | `node --version` | macOS: `brew install node`; Debian or Ubuntu: `sudo apt install nodejs npm`; Windows: install Node.js from https://nodejs.org |
| `npm` | required for Node PoCs | `poc-harden` (the coverage gate) | running the Node tools (`npm exec --no --`) | `npm --version` | macOS: `brew install node`; Debian or Ubuntu: `sudo apt install npm`; Windows: npm comes with Node.js from https://nodejs.org |
| `go` | required for Go PoCs | `poc-harden` (the coverage gate) | the Go tests and coverage | `go version` | macOS: `brew install go`; Debian or Ubuntu: `sudo apt install golang-go`; Windows: install Go from https://go.dev/dl/ |
| `golangci-lint` | required for Go PoCs | `poc-harden` (the coverage gate) | the Go lint | `golangci-lint --version` | macOS: `brew install golangci-lint`; Debian or Ubuntu and Windows: see https://golangci-lint.run/welcome/install/ |
| `python-test` | required for Python PoCs | `poc-harden` (the coverage gate) | pytest, pytest-cov and coverage, in the project's environment | `<runner> python -c "import pytest, pytest_cov, coverage"` | `uv add --dev pytest pytest-cov`, or with poetry `poetry add --group dev pytest pytest-cov`; if they are already in pyproject.toml, run `uv sync` first |
| `ruff` | required for Python PoCs | `poc-harden` (the coverage gate) | the format check and lint | `<runner> ruff --version` | `uv add --dev ruff`, or with poetry `poetry add --group dev ruff` |
| `mypy` | required for Python PoCs | `poc-harden` (the coverage gate) | the type check | `<runner> mypy --version` | `uv add --dev mypy`, or with poetry `poetry add --group dev mypy` |
| `prettier` | required for Node PoCs | `poc-harden` (the coverage gate) | the format check | `npm exec --no -- prettier --version` | `npm install --save-dev prettier` |
| `eslint` | required for Node PoCs | `poc-harden` (the coverage gate) | the lint | `npm exec --no -- eslint --version` | `npm install --save-dev eslint` |
| `tsc` | required for TypeScript PoCs (with a `tsconfig.json`) | `poc-harden` (the coverage gate) | the type check | `npm exec --no -- tsc --version` | `npm install --save-dev typescript@~6.0` (typescript-eslint does not support TypeScript 7 yet) |

The language tools (from `uv` down) are checked only by the coverage gate of `/spike-loop:poc-harden`, for the PoC's language (`docs/constitutions/spec.md`). The project tools (`python-test`, `ruff`, `mypy`, `prettier`, `eslint`, `tsc`) are checked inside the project, through its own runner: the `Runner:` field of `POC.md` if set, else `poetry run` when the project has only a `poetry.lock`, else the project's `.venv` when it has no lock file, else `uv run --no-sync`, which never installs anything. They are added to the project, not to the machine.

## Baseline

These come with a POSIX shell, so they are listed and not checked one by one: `date`, `mktemp`, `chmod`, `grep`, `ls`, `tail`, `sed`, `sh`, and `tar` (not POSIX, but part of macOS, Linux and Git for Windows; the packager's clean-clone copy uses it). Claude Code runs its Bash tool in a POSIX shell on macOS and Linux, and in Git Bash on Windows when it is installed. On Windows without Git Bash, Claude Code's shell is PowerShell, where the checker cannot run: the commands say so and continue, and a command that needs a missing tool fails with its own error. Claude Code on Windows can also offer a PowerShell tool; the commands pre-approve the checker for the Bash tool only. Windows is untested.

## Not checked

- Tools your project needs (`docker`, `make`, `npm` and the like). `/spike-loop:poc-verify` reports a missing one as a failure.
- The Claude Code version.
