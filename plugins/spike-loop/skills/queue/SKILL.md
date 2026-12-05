---
name: queue
description: Shows the issue-driven workflow's queue for this repository: the issues by state label, their ages and claims, the stale ones, and the transition the runner would pick next, as a command to type. Read-only. Use when the user types /queue.
disable-model-invocation: true
model: haiku
effort: low
argument-hint: ""
allowed-tools:
  - Bash(sh ${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs *)
  - Bash(sh "${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs" *)
  - Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/phase.py *)
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phase.py" *)
  - Bash(python3 ${CLAUDE_PLUGIN_ROOT}/runner/queue.py status *)
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/runner/queue.py" status *)
disallowed-tools:
  - Write
  - Edit
  - NotebookEdit
---
# queue

Arguments: "$ARGUMENTS" (none are read). Never use em dashes. This command only reads and prints. Write nothing, change no label, claim nothing and run nothing that changes a file or an issue.

**Prerequisites.** Before anything else, run `sh "${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs" queue git python3 gh gh-auth` as a command on its own, never joined to another with `;` or `&&`, and read its output. If the last line is `prereqs: missing ...`, print each `MISSING:` line as it is, change nothing, and end with `Next: install what is missing, then run /spike-loop:queue again`. Print any `skipped:` line and leave out the step that needs that tool. If the check cannot run (refused, not found, no POSIX shell, or a `prereqs: usage error` line), say so in one line and continue: a command that needs a missing tool will fail with its own error. This check covers any agent this command starts: when you brief an agent, say "prerequisites checked".

**Paths.** Every path in this command is relative to the repo root. Find the root with `git -C "<target>" rev-parse --show-toplevel`, where `<target>` is the project path given in the arguments if this command takes one and one is given, otherwise the directory the session was started in (an agent uses the repo root named in its brief, and outside a git repository the root is `<target>`). The shell can be reset to the start directory between calls, and is in an agent, so run a command that needs the working directory (it uses a relative path or runs a script there) as `cd "<root>" && <command>`, run git as `git -C "<root>" <subcommand>`, and run any other command as it is (such as `date`, a script by its absolute path, or `chmod` or `tail` given a `<root>/<path>`), unless a step names another directory. File tools (Read, Write, Edit, Glob, Grep) resolve a relative path against the start directory, so give them `<root>/<path>` in full, and use them to check, read and list files. If a shell command or tool is refused (for example `cd ... was blocked`) because the repo root is outside the directories this session may use, do not work around it: say so (an agent reports it and stops), and tell the user to start the session at the repo root or run `/add-dir "<root>"`. A relative project path in the arguments is relative to the directory the session was started in, only to find the root. Everything else is relative to the root.

**Shell calls.** Permissions judge a whole Bash call, and a command built on a shell variable or `$(...)` is refused before it runs, whatever is allowed. So send one command per Bash call, never joined to another with `;`, `&&`, `||` or `|`, except as `cd "<dir>" && <command>` with the directory written out: run `date` and each git command as a call of its own. Write paths out in full, never in a variable (`R=...`, `$TMPDIR`). Read, list and search files with Read, Glob and Grep, not `cat`, `head`, `tail`, `ls` or `grep`, and write or append to a file with Write or Edit, never with `>`, `>>`, a heredoc or `tee`. If a call is refused, do not retry it in another form: carry on without it, and say in one line which command could not run.

**Spec folder.** The project files are `spec/PROJECT.md`, `spec/CONSTITUTION.md`, `spec/DESIGN.md` and `spec/workflow.yml` at the repo root. Do not read them to work out where the project stands: run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phase.py" --root "<root>" --gh-labels` as a command on its own. It reads the markers in those files and the repository's labels and prints three lines, `phase:`, `next:` and `because:`. If it printed no `phase:` line (refused, not found, or an error), print `Phase: not read (<reason>)` and `Result: none`, and end with `Next: fix what the error names, then run /spike-loop:queue again`. Otherwise print the first and the third as one line, `Phase: <phase> (<because>)`. If its `next:` line is not `next: queue`, the project is not wired for the queue yet: print `Result: none` and end with `Next:` set to that line's command. Only when it is `next: queue`, continue with step 1 (a `phase:` line that starts `reopened:` with `next: queue` means the design is being revised while the queue runs: print the line and go on).

1. **Status.** Run `python3 "${CLAUDE_PLUGIN_ROOT}/runner/queue.py" status --root "<root>"` as a command on its own. It prints the queue by state with ages and claims, the stale claims marked, and a last line `next: <skill> <n>`, `next: deps` or `next: idle`. Print its output as it is. If it printed `queue: <reason>` or could not run, print that line and nothing else about the queue: never work out the queue yourself from issue titles.

2. **Next.** End with one line starting `Next:`: for `next: <skill> <n>`, the command `/spike-loop:<skill> <n>` to run that transition by hand, or start the runner; for `next: deps`, `/spike-loop:deps`; for `next: idle`, nothing is waiting, so `/spike-loop:epic <title>` or `/spike-loop:feature <title>` adds work.
