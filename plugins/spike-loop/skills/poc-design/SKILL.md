---
name: poc-design
description: Writes poc-spec/DESIGN.md for a tier 2 PoC from its agreed Shape (components, data model, interfaces, run setup, decisions, risks and a build plan in /poc-build chunks), then iterates on it with the user and the design reviewer until the user agrees. Use when the user types /poc-design, to start a design, continue one not yet agreed, or revise sections a pivot reopened.
disable-model-invocation: true
model: opus
effort: medium
argument-hint: "[changes, or continue]"
allowed-tools:
  - Bash(sh ${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs *)
  - Bash(sh "${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs" *)
  - Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/guide_age.py *)
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/guide_age.py" *)
---
# poc-design

Arguments: "$ARGUMENTS". Never use em dashes in anything you write. Do not commit.

**Prerequisites.** Before anything else, run `sh "${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs" poc-design git python3:optional` as a command on its own, never joined to another with `;` or `&&`, and read its output. If the last line is `prereqs: missing ...`, print each `MISSING:` line as it is, change nothing, and end with `Next: install what is missing, then run /spike-loop:poc-design again`. Print any `skipped:` line and leave out the step that needs that tool. If the check cannot run (refused, not found, no POSIX shell, or a `prereqs: usage error` line), say so in one line and continue: a command that needs a missing tool will fail with its own error. This check covers any agent this command starts: when you brief an agent, say "prerequisites checked".

**Paths.** Every path in this command is relative to the repo root. Find the root with `git -C "<target>" rev-parse --show-toplevel`, where `<target>` is the project path given in the arguments if this command takes one and one is given, otherwise the directory the session was started in (an agent uses the repo root named in its brief, and outside a git repository the root is `<target>`). The shell can be reset to the start directory between calls, and is in an agent, so run a command that needs the working directory (it uses a relative path or runs a script there) as `cd "<root>" && <command>`, run git as `git -C "<root>" <subcommand>`, and run any other command as it is (such as `date`, a script by its absolute path, or `chmod` or `tail` given a `<root>/<path>`), unless a step names another directory. File tools (Read, Write, Edit, Glob, Grep) resolve a relative path against the start directory, so give them `<root>/<path>` in full, and use them to check, read and list files. If a shell command or tool is refused (for example `cd ... was blocked`) because the repo root is outside the directories this session may use, do not work around it: say so (an agent reports it and stops), and tell the user to start the session at the repo root or run `/add-dir "<root>"`. A relative project path in the arguments is relative to the directory the session was started in, only to find the root. Everything else is relative to the root.

**Shell calls.** Permissions judge a whole Bash call, and a command built on a shell variable or `$(...)` is refused before it runs, whatever is allowed. So send one command per Bash call, never joined to another with `;`, `&&`, `||` or `|`, except as `cd "<dir>" && <command>` with the directory written out: run `date` and each git command as a call of its own. Write paths out in full, never in a variable (`R=...`, `$TMPDIR`). Read, list and search files with Read, Glob and Grep, not `cat`, `head`, `tail`, `ls` or `grep`, and write or append to a file with Write or Edit, never with `>`, `>>`, a heredoc or `tee`. If a call is refused, do not retry it in another form: carry on without it, and say in one line which command could not run.

**Docs folder.** Check these four paths, relative to the repo root, by reading each with the Read tool (it needs no `cd`, a missing file is just an error, and Glob can skip gitignored files, which `poc-spec/` often is): `poc-spec/POC.md`, `poc-spec/LOG.md`, `POC.md`, `LOG.md`. If files exist only under `poc-spec/`, the docs folder `<docs>` is `poc-spec`. If they exist only at the root, `<docs>` is `.` (an older PoC, use it as is). If files exist in both places, stop, say the PoC is half-migrated, name the files, and ask which to keep (an agent reports this and stops). If none exist, follow the command's own step. `<docs>/POC.md` means `poc-spec/POC.md` or `POC.md`, and likewise `<docs>/LOG.md`.

The design lives in `<docs>/DESIGN.md`, next to `<docs>/POC.md`. Its status line, the first line after the title, is one of:

- `Design: proposed, not agreed`: being written or revised.
- `Design: proposed, not agreed (reopened: <sections>)`: agreed once, then a pivot reopened the named sections.
- `Design agreed: <YYYY-MM-DD HH:MM> | Review: <result>`: agreed.

1. **Read.** Resolve the docs folder by the docs-folder rule above. Read `<docs>/POC.md`, the last 40 lines of `<docs>/LOG.md`, and `<docs>/DESIGN.md` if it exists. If the rule stops on a half-migrated PoC, end with `Next:` naming the fix: keep one layout, then run `/spike-loop:poc-design` again. If `<docs>/POC.md` is missing, say so and end with `Next: /spike-loop:poc-start`.
2. **Check the Shape.** The design is built on the agreed Shape. If `<docs>/POC.md` has the line `Shape: proposed, not agreed`, stop and end with `Next: /spike-loop:poc-start continue the Shape`. If it has no `## Shape` section or no `Shape agreed:` line, stop and say the design needs an agreed Shape first, ending with `Next: /spike-loop:poc-start to agree the Shape`. If the header says tier 1, say a design is meant for tier 2 and the agreed Shape is usually enough for tier 1, and go on only if the arguments or the user ask for it; otherwise end with `Next: start building, then /spike-loop:poc-verify`.
3. **Where to start.**
   - No `<docs>/DESIGN.md`: go to Propose.
   - `Design: proposed, not agreed`: a design is in progress. If the last entry's `State:` line names a hand-off file under `poc-spec/handoffs/` in its `resume:` field, read that one file. Show the design's open points (from the hand-off and the design), and go to Revise. Do not rewrite the design from the start.
   - `Design: proposed, not agreed (reopened: <sections>)`: read the last pivot entry in `<docs>/LOG.md` for what changed. Revise only the named sections to match it, show what changed, and go to Revise. Leave every other section as it is; if a change needs another section too, name it and ask before editing it.
   - `Design agreed:`: say the design is agreed, and that a change goes through `/spike-loop:poc-checkpoint pivot`, which reopens the sections it affects. Stop, ending with `Next:` naming the first build-plan chunk as `/spike-loop:poc-build <task> | done when <condition>`, or `/spike-loop:poc-checkpoint pivot` if the arguments asked for a change.
4. **Read the guides.** Read `${CLAUDE_PLUGIN_ROOT}/architecture/<language>.md` (the header's `Language`), `${CLAUDE_PLUGIN_ROOT}/architecture/datastores.md` and `${CLAUDE_PLUGIN_ROOT}/architecture/running.md`, and any manifest at the root that shows the existing stack (`pyproject.toml`, `package.json`, `go.mod`, `compose.yaml`, `docker-compose.yml`, `Dockerfile`), never `.env`. If a guide cannot be read because the plugin folder is outside the directories this session may use, do not work around it: say so in one line, name `/add-dir "${CLAUDE_PLUGIN_ROOT}"`, and carry on, noting under Decisions that the design was not checked against the guides. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/guide_age.py"` as a command on its own (not when the prerequisites check skipped `python3`). If its last line is `guides: stale`, say in one line when the guides were last checked and that versions and licences may have changed since. If it printed `guides: could not check (<reason>)` or could not run, say so in one line and carry on. When a choice depends on a version, a licence or whether a project is still maintained, and the guides are stale or do not cover it, offer `/spike-loop:poc-research <that fact>` and list the fact under Decisions as unchecked until it is checked.
5. **Propose.** Write `<root>/<docs>/DESIGN.md` with the Write tool from the template below, every placeholder filled and no angle brackets anywhere in the file, because a leftover placeholder is found by its angle brackets: write a path parameter as `{id}`, and a format or example in words or backticks (`a hex digest`, `unix seconds`), never as `<hex>`. It follows the agreed Shape: a change to the Shape is a pivot, not part of the design. Keep it to what the question and the success check need, at most about 120 lines. Each decision has its reason and the alternatives considered. Each risk is one of `<docs>/POC.md`'s assumptions, with how the build plan or `verify.sh` tests it. The build plan is ordered chunks, each small enough for one session, in the form `/spike-loop:poc-build` takes: `<task> | done when <condition>`. Copy the Shape's agreed line into the `Shape:` line. Show the design and ask the user to change a section, ask why, ask for an alternative, or say it is ready for review. End with `Next: reply with changes to the design, or say it is ready for review`.
6. **Revise.** For each reply that questions or changes the design, answer it, edit `<docs>/DESIGN.md` in place with Edit, show what changed, and ask again with the same `Next:` line. Repeat as often as the user wants. The status line keeps its `proposed, not agreed` form.
7. **Review.** When the user says the design is ready for review, or agrees to a design not yet reviewed, call the `spike-loop:design-reviewer` agent through the Agent tool with `model: opus`. Brief it with the repo root, "review `<docs>/DESIGN.md` against the agreed Shape in `<docs>/POC.md`" with the docs folder written out, the tier, the sections a pivot reopened if any, the customer's existing stack if known, and "prerequisites checked". Show its findings as it returned them. For each BLOCKER or MAJOR finding, propose a change to the design. If a BLOCKER is left, say plainly that the design as it stands cannot meet the success check. Ask whether to revise or to agree to the design as it stands, and end with `Next: reply with changes to the design, or say you agree to it`.
8. **Agree.** Only the user's explicit agreement to the design as it now stands ends the loop. A request for changes, an answer to another question, or silence is not agreement. When the user agrees to a design that has changed since its last review (or was never reviewed), review it first: if the review has no BLOCKER or MAJOR finding, show it and record the agreement; otherwise show the findings and ask again. The user can say to skip the review. Then replace the status line with `Design agreed: <YYYY-MM-DD HH:MM> | Review: <result>` (time from `date '+%Y-%m-%d %H:%M'`), where `<result>` is `no findings` or `<n> findings, highest <BLOCKER, MAJOR or MINOR>` from the last review, or `skipped by user`. Append an entry to `<root>/<docs>/LOG.md` with Edit, in the log's entry format, titled `Design agreed`, or `Design agreed after pivot: <sections>` when sections were reopened: Tried: the design in one sentence, or the sections changed; Learned: the last review's result and the findings acted on; Dead ends: alternatives ruled out; Decision: none yet; Next question: the PoC's question; Later: anything parked, or none.
9. **Finish.** After agreement, end with one line starting `Next:` naming the first build-plan chunk not yet done as `/spike-loop:poc-build <task> | done when <condition>`.
10. **Stopping part-way.** If the user stops before agreeing, the design stays `proposed, not agreed`. Say that `/spike-loop:poc-design` continues it, and that `/spike-loop:poc-checkpoint pause design` records the open points in a hand-off.

## Template

### DESIGN.md
````markdown
# Design: <the PoC's title>

Design: proposed, not agreed
Shape: <the Shape agreed line, copied>

## Components
- <component>: <what it is responsible for>

## Data model
<tables or types with their key fields, or none>

## Interfaces
<the API or events: method and path, request, response, errors, or none>

## Run setup
<Compose services and ports, configuration and secrets by name only (values stay in .env), test data>

## Decisions
1. <decision>: <reason>. Alternatives considered: <what, and why not>

## Risks and how to test them
1. <an assumption from the PoC's list>: <how the build plan or verify.sh tests it>

## Build plan
1. <task> | done when <condition>
````
