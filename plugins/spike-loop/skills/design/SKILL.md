---
name: design
description: Writes spec/DESIGN.md for a project from its agreed Shape (components, data model, interfaces, run setup, decisions, risks and candidate epics), iterates on it with the user and the design reviewer until the user agrees, then proposes the Project rules the agreed decisions imply and writes them to spec/CONSTITUTION.md on the user's agreement. Use when the user types /design, to start a design, continue one not yet agreed, revise sections a pivot reopened, or write the rules of an agreed design.
disable-model-invocation: true
model: opus
effort: medium
argument-hint: "[changes, or continue]"
allowed-tools:
  - Bash(sh ${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs *)
  - Bash(sh "${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs" *)
  - Bash(sh ${CLAUDE_PLUGIN_ROOT}/scripts/copy-constitution *)
  - Bash(sh "${CLAUDE_PLUGIN_ROOT}/scripts/copy-constitution" *)
  - Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/guide_age.py *)
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/guide_age.py" *)
---
# design

Arguments: "$ARGUMENTS". Never use em dashes in anything you write. Do not commit.

**Prerequisites.** Before anything else, run `sh "${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs" design git python3:optional` as a command on its own, never joined to another with `;` or `&&`, and read its output. If the last line is `prereqs: missing ...`, print each `MISSING:` line as it is, change nothing, and end with `Next: install what is missing, then run /spike-loop:design again`. Print any `skipped:` line and leave out the step that needs that tool. If the check cannot run (refused, not found, no POSIX shell, or a `prereqs: usage error` line), say so in one line and continue: a command that needs a missing tool will fail with its own error. This check covers any agent this command starts: when you brief an agent, say "prerequisites checked".

**Paths.** Every path in this command is relative to the repo root. Find the root with `git -C "<target>" rev-parse --show-toplevel`, where `<target>` is the project path given in the arguments if this command takes one and one is given, otherwise the directory the session was started in (an agent uses the repo root named in its brief, and outside a git repository the root is `<target>`). The shell can be reset to the start directory between calls, and is in an agent, so run a command that needs the working directory (it uses a relative path or runs a script there) as `cd "<root>" && <command>`, run git as `git -C "<root>" <subcommand>`, and run any other command as it is (such as `date`, a script by its absolute path, or `chmod` or `tail` given a `<root>/<path>`), unless a step names another directory. File tools (Read, Write, Edit, Glob, Grep) resolve a relative path against the start directory, so give them `<root>/<path>` in full, and use them to check, read and list files. If a shell command or tool is refused (for example `cd ... was blocked`) because the repo root is outside the directories this session may use, do not work around it: say so (an agent reports it and stops), and tell the user to start the session at the repo root or run `/add-dir "<root>"`. A relative project path in the arguments is relative to the directory the session was started in, only to find the root. Everything else is relative to the root.

**Shell calls.** Permissions judge a whole Bash call, and a command built on a shell variable or `$(...)` is refused before it runs, whatever is allowed. So send one command per Bash call, never joined to another with `;`, `&&`, `||` or `|`, except as `cd "<dir>" && <command>` with the directory written out: run `date` and each git command as a call of its own. Write paths out in full, never in a variable (`R=...`, `$TMPDIR`). Read, list and search files with Read, Glob and Grep, not `cat`, `head`, `tail`, `ls` or `grep`, and write or append to a file with Write or Edit, never with `>`, `>>`, a heredoc or `tee`. If a call is refused, do not retry it in another form: carry on without it, and say in one line which command could not run.

**Spec folder.** The project files are `spec/PROJECT.md`, `spec/CONSTITUTION.md`, `spec/DESIGN.md` and `spec/workflow.yml` at the repo root. Read each with the Read tool, given `<root>/spec/<file>` in full. If `spec/PROJECT.md` is missing, say so and end with `Next: /spike-loop:project`. This command writes nothing outside `spec/` and `CLAUDE.md` at the repo root (it edits only `spec/DESIGN.md` and `spec/CONSTITUTION.md`), and it never commits.

The design lives in `spec/DESIGN.md`, next to `spec/PROJECT.md`. Its status line, the first line after the title, is one of:

- `Design: proposed, not agreed`: being written or revised.
- `Design: proposed, not agreed (reopened: <sections>)`: agreed once, then a pivot reopened the named sections. There is no checkpoint command here: a pivot is recorded by hand. A change to an agreed design or to a Project rule goes through an ADR under `spec/adr/`, written by `/spike-loop:answer` or by hand from `${CLAUDE_PLUGIN_ROOT}/templates/adr.md`, and the person then sets this status line, naming the sections the ADR reopens.
- `Design agreed: <YYYY-MM-DD HH:MM> | Review: <result>`: agreed.

1. **Read.** Read `spec/PROJECT.md`, the `## Project rules` section of `spec/CONSTITUTION.md`, `spec/DESIGN.md` if it exists, and every file under `spec/adr/` if there are any (Glob `<root>/spec/adr/*.md`): an accepted ADR is a decision the design must keep. If `spec/PROJECT.md` is missing, say so and end with `Next: /spike-loop:project`. If `spec/CONSTITUTION.md` is missing, run `sh "${CLAUDE_PLUGIN_ROOT}/scripts/copy-constitution" <language> "<root>/spec/CONSTITUTION.md"` as a command on its own, with the header's `Language`, and append the Project rules block as `/spike-loop:project` writes it (version 0.1.0, no rules yet) with Edit, saying in one line that it was missing.
2. **Check the Shape.** The design is built on the agreed Shape. If `spec/PROJECT.md` has the line `Shape: proposed, not agreed`, stop and end with `Next: /spike-loop:project continue the Shape`. If it has no `## Shape` section or no `Shape agreed:` line, stop and say the design needs an agreed Shape first, ending with `Next: /spike-loop:project to agree the Shape`.
3. **Where to start.**
   - No `spec/DESIGN.md`: go to Propose.
   - `Design: proposed, not agreed`: a design is in progress. Show its open points (the Decisions without a reason, the Risks without a test, anything the arguments name), and go to Revise. Do not rewrite the design from the start.
   - `Design: proposed, not agreed (reopened: <sections>)`: read the newest ADR under `spec/adr/` for what changed. Revise only the named sections to match it, show what changed, and go to Revise. Leave every other section as it is; if a change needs another section too, name it and ask before editing it.
   - `Design agreed:`: say the design is agreed, and that a change to it or to a Project rule goes through an ADR under `spec/adr/` and the reopened status line, as described above. If the `## Project rules` section of `spec/CONSTITUTION.md` still says `No rules yet`, go to step 9 to propose the rules. Otherwise stop, ending with `Next: /spike-loop:epic 1` for the first candidate epic not yet opened.
4. **Read the guides.** Read `${CLAUDE_PLUGIN_ROOT}/architecture/<language>.md` (the header's `Language`), `${CLAUDE_PLUGIN_ROOT}/architecture/datastores.md` and `${CLAUDE_PLUGIN_ROOT}/architecture/running.md`, and any manifest at the root that shows the existing stack (`pyproject.toml`, `package.json`, `go.mod`, `compose.yaml`, `docker-compose.yml`, `Dockerfile`), never `.env`. If a guide cannot be read because the plugin folder is outside the directories this session may use, do not work around it: say so in one line, name `/add-dir "${CLAUDE_PLUGIN_ROOT}"`, and carry on, noting under Decisions that the design was not checked against the guides. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/guide_age.py"` as a command on its own (not when the prerequisites check skipped `python3`). If its last line is `guides: stale`, say in one line when the guides were last checked and that versions and licences may have changed since. If it printed `guides: could not check (<reason>)` or could not run, say so in one line and carry on. When a choice depends on a version, a licence or whether a project is still maintained, and the guides are stale or do not cover it, offer `/spike-loop:poc-research <that fact>` and list the fact under Decisions as unchecked until it is checked.
5. **Propose.** Write `<root>/spec/DESIGN.md` with the Write tool from the template below, every placeholder filled and no angle brackets anywhere in the file, because a leftover placeholder is found by its angle brackets: write a path parameter as `{id}`, and a format or example in words or backticks (`a hex digest`, `unix seconds`), never as `<hex>`. It follows the agreed Shape: a change to the Shape is a pivot, not part of the design. Keep it to what the goals need, at most about 120 lines. Each decision has its reason and the alternatives considered. Each risk is a constraint or an open question from `spec/PROJECT.md`, or an assumption the design makes, with how an epic's acceptance checks will test it. The last section is `## Candidate epics`: a numbered list, each line `<title>: <one sentence>, realises <design sections>`, in build order, each small enough for a handful of features and naming the sections of this design it realises; together they cover every component. They are candidates: `/spike-loop:epic <number>` writes one as an issue. Copy the Shape's agreed line into the `Shape:` line. Show the design and ask the user to change a section, ask why, ask for an alternative, or say it is ready for review. End with `Next: reply with changes to the design, or say it is ready for review`.
6. **Revise.** For each reply that questions or changes the design, answer it, edit `spec/DESIGN.md` in place with Edit, show what changed, and ask again with the same `Next:` line. Repeat as often as the user wants. The status line keeps its `proposed, not agreed` form.
7. **Review.** When the user says the design is ready for review, or agrees to a design not yet reviewed, call the `spike-loop:design-reviewer` agent through the Agent tool with `model: opus`. Brief it with the repo root, "review `spec/DESIGN.md` against the agreed Shape and the goals in `spec/PROJECT.md`; this is a product, not a PoC, and there is no PoC file", the sections a pivot reopened if any, the customer's existing stack if known, and "prerequisites checked". Show its findings as it returned them. For each BLOCKER or MAJOR finding, propose a change to the design. If a BLOCKER is left, say plainly that the design as it stands cannot meet the goals. Ask whether to revise or to agree to the design as it stands, and end with `Next: reply with changes to the design, or say you agree to it`.
8. **Agree.** Only the user's explicit agreement to the design as it now stands ends the loop. A request for changes, an answer to another question, or silence is not agreement. The arguments may give the agreement in advance ("agree to the design as proposed"): that counts as agreement to the design exactly as you first propose it, so show it, say in one line that the agreement came from the arguments, and record it; it does not cover a design you changed afterwards. When the user agrees to a design that has changed since its last review (or was never reviewed), review it first: if the review has no BLOCKER or MAJOR finding, show it and record the agreement; otherwise show the findings and ask again. The user can say to skip the review. Skip the review only when the user says so explicitly, in the arguments or in a reply. Then replace the status line with `Design agreed: <YYYY-MM-DD HH:MM> | Review: <result>` (time from `date '+%Y-%m-%d %H:%M'`), where `<result>` is `no findings` or `<n> findings, highest <BLOCKER, MAJOR or MINOR>` from the last review, or `skipped by user`.
9. **Project rules.** From the agreed Decisions (and the Shape), propose the rules that constrain later work: one numbered rule per decision that does, and none for a decision that does not (a choice of name or a detail no later feature can break is not a rule). A rule is one sentence a reviewer can check against code, with the id `P<article>.<n>`, grouped in articles under headings such as `### Article 1: Data`, `### Article 2: Interfaces`, `### Article 3: Running` and `### Article 4: Security`; leave out an article with no rule and add one when a decision fits none. Each rule is a list item `- P<article>.<n>: <rule>`. Show them and ask the user to change, drop or add a rule, or agree. Revise on request, as in step 6. Only the user's explicit agreement to the rules as they now stand writes them. The arguments may give it in advance ("agree the rules as proposed"), which covers the rules exactly as first proposed. On agreement, edit `<root>/spec/CONSTITUTION.md` with Edit: under `## Project rules`, replace `No rules yet.` with the articles and their rules, bump `Version:` to `1.0.0`, set `Last updated:` to today's date (from `date '+%Y-%m-%d'`) and `Changes:` to `rules from the agreed design`. Keep the sentence that a rule changes only through an ADR. If the user wants no rules, leave the constitution as it is and say so: `/spike-loop:design` proposes them again from an agreed design.
10. **Finish.** After the design is agreed and the rules are written or declined, end with one line starting `Next:` naming the first candidate epic: `Next: /spike-loop:epic 1`.
11. **Stopping part-way.** If the user stops before agreeing, the design stays `proposed, not agreed`, or agreed with `No rules yet.` in the constitution. Say that `/spike-loop:design` continues it from where it stopped.

## Template

### DESIGN.md
````markdown
# Design: <the project's title>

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
1. <a constraint, an open question or an assumption>: <how an epic's acceptance checks test it>

## Candidate epics
1. <title>: <one sentence>, realises <design sections>
````
