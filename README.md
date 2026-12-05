# spike-loop

A small PoC workflow for [Claude Code](https://claude.com/claude-code), packaged as a plugin. Write down the question and the success check, build in a timeboxed loop, verify and review with cheap isolated subagents, then package for handoff.

Status: 0.6.0, early. The measurements are one run per variant on one small task, so read them as indicative only: see [how to read them](docs/measurements.md#how-to-read-this).

## What you get

| Command | Does |
|---|---|
| `/spike-loop:poc-help` | Lists the commands, explains one (`/spike-loop:poc-help verify`), and says where your PoC stands and what to run next |
| `/spike-loop:poc-start` | Interviews you, then writes `poc-spec/POC.md` (question, success check, ranked risks, scope, language, the commit it starts from), `poc-spec/LOG.md`, a failing `verify.sh` stub and `poc-spec/CONSTITUTION.md` (the tooling and test rules for the PoC's language), then agrees the Shape with you (framework, datastore, how it runs, from the plugin's architecture guides), reviewed by the design reviewer before you agree. Run it again to continue a Shape not yet agreed |
| `/spike-loop:poc-design` | Tier 2: writes `poc-spec/DESIGN.md` from the agreed Shape (components, data model, interfaces, run setup, decisions with their reasons, risks and how to test them, and a build plan in `/spike-loop:poc-build` chunks), then iterates on it with you and the design reviewer until you agree. A pivot reopens only the sections it affects |
| `/spike-loop:poc-log` | Appends a short dated entry to `poc-spec/LOG.md` and shows time used against the timebox |
| `/spike-loop:poc-verify` | Runs `verify.sh` or the project's own check in a Haiku subagent, returns pass or fail with only the relevant errors |
| `/spike-loop:poc-research` | Answers a factual question from primary sources with dates and versions. Uses your internal documents once set up |
| `/spike-loop:poc-sources` | One-time setup and later updates of the internal sources the researcher may read, see [docs/updating-sources.md](docs/updating-sources.md) |
| `/spike-loop:poc-review` | Independent review of a diff or PoC (Opus) |
| `/spike-loop:poc-debug` | Root cause after a failed fix, in a read-only subagent |
| `/spike-loop:poc-build` | One bounded chunk of an approved plan, built in a separate git worktree (it starts from the remote default branch, and you merge the result) |
| `/spike-loop:poc-package` | README, run steps, `.env.example`, clean-clone test, secret scan |
| `/spike-loop:poc-harden` | Coverage gate (format, lint, type check, tests, 80% of new code covered), then review, package, final gate. Lean path for small PoCs, full path with `full` |
| `/spike-loop:poc-checkpoint` | End-of-session summary with a State line a fresh session can resume from, `pause [topic]` for a hand-off file, and `SUMMARY.md` on stop or harden |

Every command ends with a line starting `Next:` that names the command to run next, so you do not have to remember the flow. Run `/spike-loop:poc-help` any time to see the commands and where the current PoC stands.

### The issue-driven workflow

For a product rather than a one-question PoC, the plugin has a second command family (1.0.0, see [docs/async-workflow/spec.md](docs/async-workflow/spec.md)): a project with a constitution and a design in a tracked `spec/` folder, work held as GitHub issues with `state:` labels, and a runner that refines specs and implements features unattended in a fresh clone inside a Docker Sandbox, with no GitHub credential in the session. People answer the questions an issue raises and merge the pull requests.

| Command | Does |
|---|---|
| `/spike-loop:project` | Starts a product: interviews for goals, users, non-goals, constraints and visibility (or takes them from a hardened PoC with `--from-poc`), writes `spec/PROJECT.md`, `spec/CONSTITUTION.md` with an empty Project rules section, `spec/workflow.yml` and the `CLAUDE.md` section, then agrees the Shape with you after a design review |
| `/spike-loop:design` | Writes `spec/DESIGN.md` from the agreed Shape with candidate epics in place of a build plan, agrees it with you after a design review, then proposes the Project rules the decisions imply and writes them to `spec/CONSTITUTION.md` at 1.0.0 on your agreement |
| `/spike-loop:setup` | Guides a fine-grained GitHub token into 1Password (it never passes through the session), writes its reference to `.env`, creates the labels, writes `spec/workflow.yml` and the issue templates, checks the token and the branch protection, and prints the runner command |
| `/spike-loop:epic` | Writes an epic and its features in the fixed issue format, has the `spec-reviewer` review it and applies the findings until you say it is ready, then opens the epic and its features as GitHub sub-issues |
| `/spike-loop:feature` | Writes one feature in the fixed format with one spec review and opens it, under an epic or alone |
| `/spike-loop:refine` | One unattended step for a feature issue: triage, apply a person's answers, then rounds of `spec_lint.py` and the `spec-reviewer` until the spec converges (`state:ready-to-implement`), needs a person (`state:needs-human`, with the questions and defaults on the issue) or runs out of rounds (`state:blocked`) |
| `/spike-loop:answer` | Works through a `state:needs-human` issue's questions one at a time, says what each answer changes elsewhere, posts the answer under your login and writes an ADR when a design choice was settled |
| `/spike-loop:implement` | One unattended implementation run on `feature/<n>-<slug>`: the branch implementer, the coverage gate, the acceptance checks and the `reviewer` in rounds until it converges or stops making progress, then the pull request (by hand) or its outbox for the runner |
| `/spike-loop:audit` | Runs the `design-reviewer` (code mode), the `reviewer` and the `security-reviewer` in parallel on the codebase, de-duplicates against open issues and files at most `audit_max_issues` new issues |
| `/spike-loop:deps` | Turns open Dependabot alerts into implementation-ready issues, one per manifest, skipping alerts Dependabot already has a PR for |
| `/spike-loop:queue` | Shows the queue by state with ages, claims and stale claims, and the transition the runner would pick next |

The runner (`plugins/spike-loop/runner/`, runbook in its [README](plugins/spike-loop/runner/README.md)) polls the issues, claims one, runs `refine`, `implement` or `deps` with `claude -p` in a sandboxed fresh clone, applies what the skill wrote to the issue, pushes only `feature/*` branches and opens the pull request. Caps and allowlists come from `spec/workflow.yml` on the default branch. Decisions taken while building this are in [docs/async-workflow/decisions.md](docs/async-workflow/decisions.md).

Eleven subagents back these (`verifier`, `reviewer`, `reviewer-lite`, `design-reviewer`, `spec-reviewer`, `security-reviewer`, `debugger`, `researcher`, `packager`, `implementer`, `implementer-branch`). The research and review ones cannot edit files or write to a connector. They do keep `Bash` and web access, so their read-only rule is a prompt rule, not a sandbox: do not point them at untrusted content you would not paste into a chat. See [docs/workflow.md](docs/workflow.md) for how the pieces fit.

### Session start hook

The plugin ships one `SessionStart` hook (`plugins/spike-loop/hooks/hooks.json`). It runs at startup and after `/clear`. In a PoC whose last `poc-spec/LOG.md` entry has a State line from `/spike-loop:poc-checkpoint`, it adds one line to Claude's context: either that the State matches the repo, with the resume command, or that it may be stale and what differs, with `/spike-loop:poc-help` to run first. Everywhere else it prints nothing. It is `scripts/session_state.py`. It is read-only: it runs `git --no-optional-locks` with `core.fsmonitor` off, so it never refreshes the index or starts a monitor program from the repo's own git config. If that config sets anything else that makes git run a program (a clean or smudge filter, a gpg program, `log.showSignature`, a diff command), the hook prints nothing and runs no `git status` at all. It prints no file contents, and it has a 5 second timeout. It takes about 0.2 s. `/hooks` lists it. Claude Code has no switch for one plugin hook, so to stop it, disable the plugin or set `disableAllHooks`.

## Install

1. Add the marketplace, then install the plugin. The install is user scope by default, so the commands work from any repo.

   ```bash
   claude plugin marketplace add krisfoster/poc-loop
   claude plugin install spike-loop@spike-loop
   ```

2. Restart Claude Code.
3. In a git repo, start a PoC with `/spike-loop:poc-start`.

To try a clone without installing: `claude --plugin-dir /path/to/poc-loop/plugins/spike-loop`.

### Update

```bash
claude plugin marketplace update spike-loop
claude plugin update spike-loop@spike-loop
```

Restart Claude Code to apply it. Changes between versions are in [CHANGELOG.md](CHANGELOG.md).

### Uninstall

```bash
claude plugin uninstall spike-loop@spike-loop
claude plugin marketplace remove spike-loop
```

Add `--keep-data` to the first command to keep the plugin's data directory. Your sources file in `~/.config/spike-loop/` and the generated `researcher-internal` agent in `~/.claude/agents/` are yours and are not removed. Delete them by hand if you want them gone.

## Internal research sources (first use)

Public research works immediately. To let the researcher read your internal documents (wiki, drive, chat, email, meeting notes, local repos), run `/spike-loop:poc-sources` once, either right after install or when `/spike-loop:poc-research` offers it. It finds the read-only connector tools you have, asks you which to allow, records where your documents live, and generates a read-only `researcher-internal` agent. Restart Claude Code afterwards. Everything it writes stays on your machine, outside this repo. Full guide, including how to update later: [docs/updating-sources.md](docs/updating-sources.md).

## Design notes

- No framework. Three files carry the state: `poc-spec/POC.md` (written once), `poc-spec/LOG.md` (append only), `verify.sh` (exits non-zero on failure). A stub that fails on purpose cannot pass by accident.
- Working documents live in `poc-spec/`, so one folder can be left out of a public repo or a customer hand-off. `README.md`, `CLAUDE.md`, `verify.sh`, `.env.example` and `SUMMARY.md` stay at the repo root. The packager warns when `poc-spec/` would travel with a PoC that is public or tied to a deal.
- Older layout: a PoC started before 0.2.0 has `POC.md` and `LOG.md` at the repo root. It works as is. To move it, run `mkdir poc-spec && git mv POC.md LOG.md poc-spec/` (use `mv` if they are untracked) and update the paths in the `CLAUDE.md` section that `/spike-loop:poc-start` wrote. Nothing is moved for you.
- Commands find the repo root with git, so they are designed to work from a subdirectory as long as the session may use the root. If one is refused for that reason it says so: start the session at the repo root, or run `/add-dir` with the root. The shell snippets assume a POSIX shell, and Windows is untested.
- Subagents get no conversation history, so each slash command takes its target in the arguments.
- Auto-delegation by description proved unreliable in testing (delegated on 2 of 10 prompts that should), so every agent has an explicit slash command.
- Connectors are allowlisted by exact tool name, never by wildcard, because a plugin agent that omits `tools` inherits every tool including writes.

## Requirements

Claude Code with plugin support, `git`, and a POSIX shell (Git Bash on Windows). Python 3.9+ (standard library) for the session start hook, the research sources helper and the time check in `poc-log`, `poc-checkpoint` and `poc-help` (without it the hook fails and the session starts as usual). The packager's clean-clone copy uses `tar`, which macOS, Linux and Git for Windows include. `gitleaks` and `typos` are used by `/spike-loop:poc-harden` if installed, and skipped with a note if not. The optional `gh-issues` plugin (a third-party GitHub issues pane, `/issues`, that can hand an issue to Claude) is reported by `/spike-loop:poc-help` when it is missing, with its install commands; nothing installs it for you, and it can create, label and close issues without the rules in [docs/issues.md](docs/issues.md). For a Python, Node/TypeScript or Go PoC, the harden coverage gate also needs that language's tools: `uv` with pytest, pytest-cov, ruff and mypy in the project; or node, npm, vitest, prettier, eslint and (for TypeScript) typescript; or go and golangci-lint. See [`constitutions/`](plugins/spike-loop/constitutions/). Each command checks what it needs before it starts and says how to install anything missing. Details: [`docs/prerequisites.md`](docs/prerequisites.md).

## Development

```bash
python3 -m unittest discover -s tests
```

The plugin is `plugins/spike-loop/`, the marketplace's only entry. Only that folder is copied into a user's plugin cache on install; `evals/`, `docs/` and `tests/` stay in the repo.

Contributions: keep prose free of em dashes, keep skill names equal to their folder names, and never commit a sources file, connector IDs or workspace names. See `CLAUDE.md`.

Bugs, security findings and features are tracked as GitHub issues with type, priority and area labels; related work is grouped under an epic with sub-issues. See [docs/issues.md](docs/issues.md). To report a vulnerability privately, see [SECURITY.md](SECURITY.md).

## License

MIT, see [LICENSE](LICENSE).
