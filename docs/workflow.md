# The Spike Loop

No framework. Each PoC carries a question, and a small loop answers it. Three files in the PoC repo hold all persistent state.

| File | Location | What it holds |
|---|---|---|
| `poc-spec/POC.md` | `poc-spec/` | One page, written once: the question, ranked assumptions and risks, the success check, scope in and out, timebox for the first pass |
| `poc-spec/LOG.md` | `poc-spec/` | Append-only dated entries of a few lines: what was tried, learned, dead ends, decision, next question |
| `verify.sh` | repo root | Runs the PoC and exits non-zero if the success check fails. An unedited stub fails on purpose. If a PoC cannot be scripted, `poc-spec/POC.md` declares a manual check with exact steps |

`SUMMARY.md` (written on stop or harden), `README.md`, `CLAUDE.md` and `.env.example` stay at the repo root. In the older layout, from before 0.2.0, `POC.md` and `LOG.md` sit at the repo root too: it still works, and README.md says how to move it by hand.

## The loop

Lost? `/spike-loop:poc-help` lists the commands and reads `poc-spec/POC.md` and `poc-spec/LOG.md` to say what to run next. Every command also ends with a `Next:` line.

1. **Start** (about 10 minutes). `/spike-loop:poc-start`. It asks the tier, whether the PoC is tied to a deal, and interviews you for the question, the riskiest assumptions, how you will know it worked, and the timebox. It records the PoC's language (from `pyproject.toml`, `package.json` or `go.mod`, or your answer) and the commit it starts from, and copies the constitution for that language into `poc-spec/CONSTITUTION.md`: the formatter, linter, type checker and test runner to use, and the rule that 80% of the lines you add or change must be covered by unit tests. Write the tests as you build. Then it agrees the **Shape** with you: the kind of job, framework, datastore and how it runs, proposed from the plugin's architecture guides (`architecture/` in the plugin), with the customer's existing stack winning when the PoC is meant to prove something about it. You change lines, ask why or ask for alternatives as often as you like; when you say it is ready, the `design-reviewer` agent reviews it, and you revise or agree. Only your explicit agreement ends the loop: `poc-spec/POC.md` then says `Shape agreed:` with the review result, and the log has a `Shape agreed` entry. Stop part-way and the Shape stays `proposed, not agreed`; `/spike-loop:poc-start` again continues it, and `/spike-loop:poc-help` points there. A PoC with no language skips the Shape. Read and correct `poc-spec/POC.md`: that review matters most.
   **Design** (tier 2). `/spike-loop:poc-design` turns the agreed Shape into `poc-spec/DESIGN.md`: components, data model, interfaces, run setup, decisions with their reasons and the alternatives considered, risks with how they are tested, and an ordered build plan whose chunks are `/spike-loop:poc-build <task> | done when <condition>`. The same loop as the Shape: change sections, ask why or for alternatives, say it is ready, the `design-reviewer` (Opus) reviews it, you revise or agree; a changed design is reviewed again before your agreement is recorded as `Design agreed:` with a log entry. `/spike-loop:poc-start` names it as the next step at tier 2, and `/spike-loop:poc-help` while it is not agreed. Stop part-way and `/spike-loop:poc-design` continues it (`/spike-loop:poc-checkpoint pause design` writes a hand-off). Later, `/spike-loop:poc-checkpoint pivot` reopens only the sections a pivot affects, and `/spike-loop:poc-design` revises those and has them reviewed again.
2. **Research** (only if the question depends on facts). `/spike-loop:poc-research <question>`. Public docs from vendor sources, internal documents from the sources you set up. Returns a cited half page.
3. **Build** (timeboxed, one unit of work per session). In the main session, staying within `poc-spec/POC.md`. New ideas go in `poc-spec/LOG.md` under Later. `/spike-loop:poc-build <task> | done when <condition>` hands a bounded chunk to the implementer in a separate git worktree. The worktree starts from the remote default branch (`origin/<default>`) when there is a remote, so unpushed commits are not in it unless `worktree.baseRef` is set to `"head"`. With no remote it starts from your current commit. Uncommitted work is never in it. The command checks and tells you which of your commits the worktree lacks. The change stays on the worktree's branch until you merge it.
4. **Verify.** `/spike-loop:poc-verify`. Pass or fail with only the relevant errors. A manual check comes back as needs-human, never passed. After two failed fix attempts use `/spike-loop:poc-debug`, or `/spike-loop:poc-checkpoint iterate` and then `/clear`.
5. **Capture** (about 2 minutes). `/spike-loop:poc-log`.
6. **Decide** with `/spike-loop:poc-checkpoint <iterate | pivot | harden | stop | pause>`. It writes one outcome entry to `poc-spec/LOG.md`, ending with a State line a fresh session can resume from:
   - **Iterate**: refine the question. Run `/spike-loop:poc-checkpoint iterate`, then `/clear`, then `/spike-loop:poc-help` in the fresh session.
   - **Pivot**: edit `poc-spec/POC.md` because the learning invalidated an assumption. `/spike-loop:poc-checkpoint pivot` makes the edit with you, then `/clear` and `/spike-loop:poc-help`.
   - **Harden**: `/spike-loop:poc-harden`.
   - **Stop**: record the answer and run `/spike-loop:poc-checkpoint stop` to write `SUMMARY.md`.
   - **Pause**: stop mid-step with no loop decision, for example during spec or plan work. `/spike-loop:poc-checkpoint pause <topic>` also writes a hand-off file under `poc-spec/handoffs/`.

## Fresh sessions and the State line

A skill cannot clear context, so you do. `/spike-loop:poc-checkpoint` makes that safe: it writes the outcome entry with a one-line State (branch, commit, uncommitted paths, unmerged `poc-build` worktrees, what is waiting on you, and how to resume), reads it back, and only then prints `Next:` with the `/clear`. In the fresh session, `/spike-loop:poc-help` compares the State with the repo and prints the resume step, or says the State may be stale and what changed. After `pause <topic>`, the resume step names the hand-off file to read first.

The same check also runs without you typing anything. In headless probes, a session asked to "continue" read the log and acted on the resume step directly, without `poc-help`. So the plugin's `SessionStart` hook runs the check at startup and when context is cleared, and adds one line to Claude's context: the State matches, with the resume command, or it may be stale, with what differs and `/spike-loop:poc-help` to run first. Outside a PoC with a State line it adds nothing. It is read-only and has a 5 second timeout. See the README's "Session start hook".

## Match the ceremony to the task

| Tier | When | What you do |
|---|---|---|
| 0 | You can describe the change in one sentence | Just ask. No files |
| 1 | A bounded experiment, under a few hours | `poc-spec/POC.md` as a few lines, one or two `poc-spec/LOG.md` entries, lean harden |
| 2 | A multi-day or customer-facing PoC | Full loop, `/spike-loop:poc-checkpoint` between passes, the Opus reviewer and a full harden |
| 3 | Production-bound work growing out of a PoC | Write a real spec in a fresh session |

## Who does what

| Step | Agent | Model |
|---|---|---|
| Verify | `verifier` | Haiku, Bash and Read only |
| Review, tier 2 | `reviewer` | Opus, read-only |
| Review, tier 1 | `reviewer-lite` | Sonnet, read-only, 12 tool calls |
| Design review (shape or design, before you agree to it) | `design-reviewer` | Sonnet, or Opus when the caller passes it at tier 2; read-only, 15 tool calls |
| Debug | `debugger` | Opus, read-only |
| Research | `researcher`, or `researcher-internal` after setup | Sonnet, read-only |
| Package | `packager` | Sonnet, writes README, docs, `.env.example` and run scripts only, never stages or commits |
| Build chunk | `implementer` | Sonnet, own worktree when called through the Agent tool as `poc-build` does, no MCP tools |

## Harden

`/spike-loop:poc-harden` reads the tier in `poc-spec/POC.md`. Both paths start with the **coverage gate**: the constitution's format check, lint and type check, then the unit tests, then the share of new or changed lines they cover, measured against the commit the PoC started from by `scripts/diff_coverage.py`. Below 80%, a failing test or a format, lint or type error stops harden with the files and lines to fix; you can go on only by saying so, and the override is written to `poc-spec/LOG.md` at once and noted in the README. A PoC in a language with no constitution skips the gate and the log says so. The gate runs before the review so the cheap, exact checks fail fast. Tier 1 then takes the lean path: one `reviewer-lite` call, a stop for you on any BLOCKER or MAJOR finding, one `packager` call, one final gate (`./verify.sh` plus `gitleaks` and `typos` if installed), one log entry. Tier 2, a missing tier, or `/spike-loop:poc-harden full` takes the full path: a scan up front, the Opus `reviewer`, then packaging and the gate. Neither path stages, commits or pushes.

## Beyond a PoC: the issue-driven workflow

Tier 3 in the table above now has commands. A product is a project with `spec/PROJECT.md`, `spec/DESIGN.md` and a `spec/CONSTITUTION.md` whose Project rules are numbered and changed only through an ADR (`/spike-loop:project`, `/spike-loop:design`). Work is held as GitHub issues in a fixed format with one `state:` label each (`/spike-loop:epic`, `/spike-loop:feature`), and two unattended commands move an issue along: `/spike-loop:refine` (triage, a person's answers, rounds of spec lint and spec review) and `/spike-loop:implement` (rounds of the branch implementer, the coverage gate, the acceptance checks and the reviewer, then the pull request). A person steps in where an issue says `state:needs-human` (`/spike-loop:answer`) and merges. The runner in `plugins/spike-loop/runner/` does the unattended commands in a fresh clone inside a Docker Sandbox with no GitHub credential, applying each run's outbox to the issue afterwards. Two producers file new work: `/spike-loop:audit` and `/spike-loop:deps`. The design is `docs/async-workflow/spec.md`; the runbook is `plugins/spike-loop/runner/README.md`. The PoC loop above is unchanged: the project files live in `spec/`, never in `poc-spec/`.

The principle below that nothing is written to an external system holds for the PoC loop. The issue-driven workflow writes to the repository's own GitHub issues, pull requests and `feature/*` branches, and nowhere else.

## Rules that keep it honest

- Ask for evidence (the command and its output), not a claim of done.
- Agents declare success early. A concrete check and your reading of its output are the defense.
- The timebox is soft. `/spike-loop:poc-log` and `/spike-loop:poc-checkpoint` show elapsed against budget. Nothing nags in the background.
- Nothing from the workflow is written to any external system. The outcome lives in `SUMMARY.md` in the repo. In a public repo, keep customer names and deal details out of every file.
