---
name: poc-start
description: Starts a PoC the Spike Loop way. Interviews for the question, riskiest assumptions, success check and timebox, writes poc-spec/POC.md, poc-spec/LOG.md and a verify.sh stub at the repo root, then agrees the solution's shape with the user, reviewed by the design reviewer. Use when the user types /poc-start, optionally with the answers already given, or again to continue a Shape not yet agreed.
disable-model-invocation: true
model: opus
effort: medium
argument-hint: "[title and any answers you already know]"
allowed-tools:
  - Bash(sh ${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs *)
  - Bash(sh "${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs" *)
  - Bash(sh ${CLAUDE_PLUGIN_ROOT}/scripts/copy-constitution *)
  - Bash(sh "${CLAUDE_PLUGIN_ROOT}/scripts/copy-constitution" *)
  - Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/guide_age.py *)
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/guide_age.py" *)
---
# poc-start

Arguments: "$ARGUMENTS". Treat anything useful there as answers already given and do not ask for it again. Never use em dashes in anything you write. The arguments are the interview answers, never a project path: the root is always found from the directory the session was started in.

**Prerequisites.** Before anything else, run `sh "${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs" poc-start git python3:optional` as a command on its own, never joined to another with `;` or `&&`, and read its output. If the last line is `prereqs: missing ...`, print each `MISSING:` line as it is, change nothing, and end with `Next: install what is missing, then run /spike-loop:poc-start again`. Print any `skipped:` line and leave out the step that needs that tool. If the check cannot run (refused, not found, no POSIX shell, or a `prereqs: usage error` line), say so in one line and continue: a command that needs a missing tool will fail with its own error. This check covers any agent this command starts: when you brief an agent, say "prerequisites checked".

**Paths.** Every path in this command is relative to the repo root. Find the root with `git -C "<target>" rev-parse --show-toplevel`, where `<target>` is the project path given in the arguments if this command takes one and one is given, otherwise the directory the session was started in (an agent uses the repo root named in its brief, and outside a git repository the root is `<target>`). The shell can be reset to the start directory between calls, and is in an agent, so run a command that needs the working directory (it uses a relative path or runs a script there) as `cd "<root>" && <command>`, run git as `git -C "<root>" <subcommand>`, and run any other command as it is (such as `date`, a script by its absolute path, or `chmod` or `tail` given a `<root>/<path>`), unless a step names another directory. File tools (Read, Write, Edit, Glob, Grep) resolve a relative path against the start directory, so give them `<root>/<path>` in full, and use them to check, read and list files. If a shell command or tool is refused (for example `cd ... was blocked`) because the repo root is outside the directories this session may use, do not work around it: say so (an agent reports it and stops), and tell the user to start the session at the repo root or run `/add-dir "<root>"`. A relative project path in the arguments is relative to the directory the session was started in, only to find the root. Everything else is relative to the root.

**Shell calls.** Permissions judge a whole Bash call, and a command built on a shell variable or `$(...)` is refused before it runs, whatever is allowed. So send one command per Bash call, never joined to another with `;`, `&&`, `||` or `|`, except as `cd "<dir>" && <command>` with the directory written out: run `date` and each git command as a call of its own. Write paths out in full, never in a variable (`R=...`, `$TMPDIR`). Read, list and search files with Read, Glob and Grep, not `cat`, `head`, `tail`, `ls` or `grep`, and write or append to a file with Write or Edit, never with `>`, `>>`, a heredoc or `tee`. If a call is refused, do not retry it in another form: carry on without it, and say in one line which command could not run.

1. **Tier.** If the work can be described in one sentence and needs no files (tier 0), say so, offer to just do it, and stop, ending with `Next: no PoC files are needed, just ask for the change`. Otherwise it is tier 1 (bounded, under a few hours) or tier 2 (multi-day or customer-facing). Pick from the answers or ask once.
2. **Where.** First run `git -C "<target>" rev-parse --is-bare-repository`: if it prints `true`, stop and say bare repositories are not supported. Then find the repo root by the paths rule above. If there is no git repository, offer to run `git init`, and the new repository is the root. Before writing anything, check three things. (a) At the root? Run `git -C "<target>" rev-parse --show-prefix` (the target, not the root: run against the root it always prints nothing). It prints nothing when the session directory is the root. If it prints a path, name the root and ask whether to write there. (b) Linked worktree? If the two paths printed by `git -C "<root>" rev-parse --path-format=absolute --git-dir --git-common-dir` differ, say so, name the main checkout from the first `worktree` line of `git -C "<root>" worktree list --porcelain` (if that entry says `bare`, say there is no main checkout), and ask where `poc-spec/` should live, because a worktree holds only committed files and a gitignored `poc-spec/` would be missing from the other worktrees. (c) Nested in another repository? Run `git -C "<parent>" rev-parse --show-toplevel`, where `<parent>` is the root's parent directory written out in full (the root's path without its last part, never `<root>/..`: a path containing `..` is refused). If it succeeds, name that outer repository and ask which one should hold `poc-spec/`. If it is refused because the parent directory is outside the directories this session may use, do not work around it and do not guess an outer repository from the refusal message: say in one line that the outer-repository check could not run and that `/add-dir "<parent>"` lets it run, and carry on as if there is none. If any question in this step needs an answer and you cannot ask (a non-interactive run), including the `git init` offer and the public-repo question below, stop without writing anything and without running `git init`, say what you found, and end with a `Next:` line telling the user what to answer or fix. Then ask whether the repo is or will be public, and if so tell the user to keep customer names and deal details out of `poc-spec/`, or to add `poc-spec/` to `.gitignore` before the first push. Do not edit `.gitignore`.
3. **Deal link.** Ask if the PoC is tied to a deal. If yes, take the deal name and any success criteria the user pastes. Do not fetch anything from a CRM or other external system yet, just record what the user gives you.
4. **Interview**, one short round, only for what is missing: the question; the two or three riskiest assumptions and why they might be wrong; the success check (one command if possible, otherwise exact manual steps); in and out of scope; the timebox for the first pass.
5. **Write** (use `date '+%Y-%m-%d %H:%M'` for `Started:`). First check that nothing will be overwritten, using the file tools: If `poc-spec/POC.md`, `poc-spec/LOG.md` or `verify.sh` already exists, or a `POC.md` or `LOG.md` sits at the repo root (an older PoC), stop and ask. The one exception: if `poc-spec/POC.md` has the line `Shape: proposed, not agreed`, its Shape is unfinished, so say so and, when the arguments ask to continue the Shape or the user says yes, go straight to step 7 and write nothing else. Then work out three header fields. **Language** and **Dir**: look for `pyproject.toml`, `setup.py` or `requirements.txt` (python), `package.json` (node) and `go.mod` (go) at the repo root, then in its immediate subdirectories, with the file tools. One match gives the language, and its directory gives `Dir` (`.` at the root, otherwise the subdirectory's name). Several matches, or none (a new repo), means the arguments must name the language (python, node, go or none) or you ask once; in a non-interactive run with none known, use `none` and say how to change it later in the header line. **Base**: the full sha printed by `git -C "<root>" rev-parse HEAD`, or `empty` when that fails because the repository has no commits. Only then write the three files with the Write tool, giving it `<root>/poc-spec/POC.md`, `<root>/poc-spec/LOG.md` and `<root>/verify.sh` in full (the tool creates `poc-spec/`), using the templates at the bottom of this skill, verbatim except for filling placeholders. Keep every heading and the header line exactly as given, one page maximum for `poc-spec/POC.md`. `poc-spec/LOG.md`: keep the header and entry format, then append a first entry "PoC started" in that format. `verify.sh`: if the success check is scriptable, replace everything after the `set -euo pipefail` line with the check, otherwise leave the stub, then `chmod +x "<root>/verify.sh"`. Then run `sh "${CLAUDE_PLUGIN_ROOT}/scripts/copy-constitution" <language> "<root>/poc-spec/CONSTITUTION.md"` as a command on its own, which copies the plugin's constitution for the language (`none` copies only the rules for every PoC) and never overwrites one that exists; show its one line. Do not install anything or create test config: the constitution's Setup section says what to add, and the first build session does it. Afterwards confirm `verify.sh` is executable and that `poc-spec/POC.md` has no left-over `<...>` placeholders.
6. **Wire in.** Append this section to the repo's `CLAUDE.md` at the repo root (create it if needed), exactly as written:

> Docs folder: `poc-spec/`. All paths are relative to the repo root. At session start read `poc-spec/POC.md` and the last 40 lines of `poc-spec/LOG.md`. Stay within `poc-spec/POC.md`. Park new ideas in `poc-spec/LOG.md` under Later. Never claim done without the output of `./verify.sh` or the manual check. Hand-offs, specs and plans for this PoC go under `poc-spec/`. Follow `poc-spec/CONSTITUTION.md`: use its tooling and write unit tests as you build, because `/spike-loop:poc-harden` blocks below 80% coverage of new code.
7. **Shape.** Skip this step when the language is `none`: say in one line that it was skipped because no language is set, and go to step 8. Otherwise agree the shape of the solution with the user in a loop that ends only when the user agrees to it.
   - **Read.** Read `${CLAUDE_PLUGIN_ROOT}/architecture/<language>.md`, `${CLAUDE_PLUGIN_ROOT}/architecture/datastores.md` and `${CLAUDE_PLUGIN_ROOT}/architecture/running.md`, and follow their "How to use it" rules. Read any manifest at the root that shows the existing stack (`pyproject.toml`, `package.json`, `go.mod`, `compose.yaml`, `docker-compose.yml`, `Dockerfile`), never `.env`. If a guide cannot be read because the plugin folder is outside the directories this session may use, do not work around it: say so in one line, name `/add-dir "${CLAUDE_PLUGIN_ROOT}"`, and carry on, adding `Open questions: not checked against the architecture guides` to the Shape. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/guide_age.py"` as a command on its own (not when the prerequisites check skipped `python3`). If its last line is `guides: stale`, say in one line when the guides were last checked and that versions and licences may have changed since. If it printed `guides: could not check (<reason>)` or could not run, say so in one line and carry on.
   - **Propose.** Add the Shape section from the template below to the end of `<root>/poc-spec/POC.md` with Edit, every placeholder filled and no angle brackets anywhere in the section, since step 5's placeholder check looks for them: write a path parameter as `{id}`, and a format or example in words or backticks (`a hex digest`), never as `<hex>`: for each line the guide's default, unless an alternative's "when" condition holds or the customer already runs something for that job and the PoC is meant to prove something about it, each with a short reason. Include only what the question and the success check need, and say "none" for a line that is not needed. What you cannot infer (for example whether the customer already runs a datastore) goes under Open questions; do not ask it first. When a choice depends on a version, a licence or whether a project is still maintained, and the guides are stale or do not cover it, offer `/spike-loop:poc-research <that fact>` and list the fact under Open questions until it is checked. Show the section and ask the user to change a line, ask why, ask for an alternative, or say it is ready for review. End with `Next: reply with changes to the Shape, or say it is ready for review`.
   - **Revise.** For each reply that questions or changes the Shape, answer it, edit the section in place, show what changed, and ask again with the same `Next:` line. Repeat as often as the user wants. The status line stays `Shape: proposed, not agreed`.
   - **Review.** When the user says it is ready for review, or agrees to a Shape not yet reviewed, call the `spike-loop:design-reviewer` agent through the Agent tool. Brief it with the repo root, "review the Shape section of poc-spec/POC.md", the tier, the customer's existing stack if known, and "prerequisites checked"; at tier 2 pass `model: opus`. Show its findings as it returned them. For each BLOCKER or MAJOR finding, propose a change to the Shape. If a BLOCKER is left, say plainly that the Shape as it stands cannot meet the success check. Ask whether to revise or to agree to the Shape as it stands, and end with `Next: reply with changes to the Shape, or say you agree to it`.
   - **Agree.** Only the user's explicit agreement to the Shape as it now stands ends the loop. A request for changes, an answer to another question, or silence is not agreement. When the user agrees to a Shape that has changed since its last review (or was never reviewed), review it first: if the review has no BLOCKER or MAJOR finding, show it and record the agreement; otherwise show the findings and ask again. The user can say to skip the review. Skip the review only when the user says so explicitly. Then replace the status line with `Shape agreed: <YYYY-MM-DD HH:MM> | Review: <result>` (time from `date '+%Y-%m-%d %H:%M'`), where `<result>` is `no findings` or `<n> findings, highest <BLOCKER, MAJOR or MINOR>` from the last review, or `skipped by user`. Append an entry titled `Shape agreed` to `<root>/poc-spec/LOG.md` with Edit, in the log's entry format: Tried: the agreed Shape in one sentence; Learned: the last review's result and the findings acted on; Dead ends: what was ruled out; Decision: none yet; Next question: the PoC's question; Later: anything parked, or none. Then go to step 8.
   - **Stopping part-way.** If the user stops before agreeing, the Shape stays in `poc-spec/POC.md` with `Shape: proposed, not agreed`. Say that `/spike-loop:poc-start` continues it, and that `/spike-loop:poc-checkpoint pause shape` records the open questions in a hand-off.
8. **Finish.** Print `poc-spec/POC.md`, tell the user to read and correct it because that review matters most, then end with one line starting `Next:` that names the next command: at tier 2 with an agreed Shape, `/spike-loop:poc-design` to write the design and its build plan before building; otherwise `/spike-loop:poc-research <question>` if the question depends on facts that cannot be confirmed from the code, otherwise start building and run `/spike-loop:poc-verify` when there is something to check. Do not commit.

## Templates

### POC.md
````markdown
# POC: <short title>

Started: <YYYY-MM-DD HH:MM> | Timebox (first pass): <N hours> | Tier: <1 or 2> | Deal: <name or none> | Repo visibility: <private or public> | Language: <python, node, go or none> | Dir: <. or a subdirectory> | Base: <full sha or empty>

## Question
<One or two sentences. What are we trying to find out or prove?>

## Success check
<How we will know it worked. Observable, ideally one command. If it cannot be scripted, write the manual check in the last section.>

## Assumptions and risks (riskiest first)
1. <assumption, why it could be wrong>
2.
3.

## In scope
- <>

## Out of scope
- <>

## Manual check (only if verify.sh cannot do it)
<Exact steps and the expected observation, or "none".>
````

### Shape
````markdown
## Shape
Shape: proposed, not agreed
- Job: <kind of job, from the guide's table>
- Framework: <choice, and why>
- Datastore: <choice or none, and why>
- Runs: <how it runs, and why>
- Ruled out: <what was ruled out, and why, or none>
- Open questions: <questions for the user, or none>
````

### LOG.md
````markdown
# Log

Append only. Newest entry last. Format per entry:

## <YYYY-MM-DD HH:MM> <one-line title>
- Tried: <>
- Learned: <>
- Dead ends: <>
- Decision: <iterate | pivot | harden | stop | pause | none yet>
- Next question: <>
- Later: <ideas parked, out of scope for now>
````

### verify.sh
````bash
#!/usr/bin/env bash
# Builds and runs the PoC and exits non-zero if the success check in poc-spec/POC.md fails.
# Replace the body. An unedited stub fails on purpose so it cannot pass by accident.
set -euo pipefail
echo "verify.sh is still a stub: write the success check from poc-spec/POC.md" >&2
exit 1
````
