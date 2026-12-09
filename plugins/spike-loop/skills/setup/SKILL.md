---
name: setup
description: Sets a repository up for the issue-driven workflow's runner: guides the creation of a fine-grained GitHub token (the token never passes through this session), stores its 1Password reference in ~/.config/spike-loop/OWNER-REPO.env (outside the repository), creates the labels, writes spec/workflow.yml and the issue templates, and checks the token and the branch protection. Use when the user types /setup in a project that has spec/PROJECT.md.
disable-model-invocation: true
model: sonnet
effort: medium
argument-hint: "[--repo owner/name]"
allowed-tools:
  - Bash(sh ${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs *)
  - Bash(sh "${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs" *)
  - Bash(sh ${CLAUDE_PLUGIN_ROOT}/scripts/labels *)
  - Bash(sh "${CLAUDE_PLUGIN_ROOT}/scripts/labels" *)
  - Bash(python3 ${CLAUDE_PLUGIN_ROOT}/scripts/gh_issue.py *)
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gh_issue.py" *)
  - Bash(printenv HOME)
  - Bash(mkdir -p "*/.config/spike-loop")
  - Bash(chmod 600 "*/.config/spike-loop/*.env")
  - Bash(op run --env-file "*/.config/spike-loop/*.env" -- python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gh_issue.py" --repo * search)
  - Bash(op run --env-file "*/.config/spike-loop/*.env" -- python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gh_issue.py" --repo * alerts)
---
# setup

Arguments: "$ARGUMENTS". Never use em dashes in anything you write. Do not commit.

This command never reads, prints, logs or stores a token value. The person creates the token in their browser and stores it from their own terminal; this session only ever sees the 1Password reference.

**Prerequisites.** Before anything else, run `sh "${CLAUDE_PLUGIN_ROOT}/scripts/check-prereqs" setup git python3 gh gh-auth` as a command on its own, never joined to another with `;` or `&&`, and read its output. If the last line is `prereqs: missing ...`, print each `MISSING:` line as it is, change nothing, and end with `Next: install what is missing, then run /spike-loop:setup again`. Print any `skipped:` line and leave out the step that needs that tool. If the check cannot run (refused, not found, no POSIX shell, or a `prereqs: usage error` line), say so in one line and continue: a command that needs a missing tool will fail with its own error. This check covers any agent this command starts: when you brief an agent, say "prerequisites checked".

**Paths.** Every path in this command is relative to the repo root. Find the root with `git -C "<target>" rev-parse --show-toplevel`, where `<target>` is the project path given in the arguments if this command takes one and one is given, otherwise the directory the session was started in (an agent uses the repo root named in its brief, and outside a git repository the root is `<target>`). The shell can be reset to the start directory between calls, and is in an agent, so run a command that needs the working directory (it uses a relative path or runs a script there) as `cd "<root>" && <command>`, run git as `git -C "<root>" <subcommand>`, and run any other command as it is (such as `date`, a script by its absolute path, or `chmod` or `tail` given a `<root>/<path>`), unless a step names another directory. File tools (Read, Write, Edit, Glob, Grep) resolve a relative path against the start directory, so give them `<root>/<path>` in full, and use them to check, read and list files. If a shell command or tool is refused (for example `cd ... was blocked`) because the repo root is outside the directories this session may use, do not work around it: say so (an agent reports it and stops), and tell the user to start the session at the repo root or run `/add-dir "<root>"`. A relative project path in the arguments is relative to the directory the session was started in, only to find the root. Everything else is relative to the root.

**Shell calls.** Permissions judge a whole Bash call, and a command built on a shell variable or `$(...)` is refused before it runs, whatever is allowed. So send one command per Bash call, never joined to another with `;`, `&&`, `||` or `|`, except as `cd "<dir>" && <command>` with the directory written out: run `date` and each git command as a call of its own. Write paths out in full, never in a variable (`R=...`, `$TMPDIR`). Read, list and search files with Read, Glob and Grep, not `cat`, `head`, `tail`, `ls` or `grep`, and write or append to a file with Write or Edit, never with `>`, `>>`, a heredoc or `tee`. If a call is refused, do not retry it in another form: carry on without it, and say in one line which command could not run.

**Spec folder.** The project files are `spec/PROJECT.md`, `spec/CONSTITUTION.md`, `spec/DESIGN.md` and `spec/workflow.yml` at the repo root. Read each with the Read tool, given `<root>/spec/<file>` in full. If `spec/PROJECT.md` is missing, print `Result: none` and end with `Next: /spike-loop:project`.

1. **Repository.** The repository is `--repo owner/name` from the arguments, else the one `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gh_issue.py" whoami` runs against (print the login it returns, which is the identity the runner will act as; under a fine-grained token that is the token's owner). Read `<root>/.gitignore` and `<root>/.env.example` if they exist, never `.env`.

2. **The token, created by the person.** Print these permissions for a fine-grained personal access token scoped to this one repository: Issues read and write, Pull requests read and write, Contents read and write, Metadata read, Dependabot alerts read. Print the creation page `https://github.com/settings/personal-access-tokens/new` and ask the person to create the token there and copy it. Then print one shell line for the person to run in their own terminal, exactly this, with `<vault>` replaced by the vault they name (ask once, default `Private`) and `<item>` by `spike-loop-<owner>-<name>`:

   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/store_token.py" "<vault>" "<item>"`

   Say that the script asks for the token without echo, refuses an empty one, and gives it to 1Password as an item template on stdin, so it is never in an argument, a file or the output; that it prints `stored: op://<vault>/<item>/credential` on success; and that it must be run in the person's own terminal, not with `!` in this session (there is no terminal to read the token from). Wait for the person to say it is stored. If it printed `not stored`, say why from its line and print the command again. Do not run the line yourself and do not ask for the token.

3. **The reference.** The token file is `<home>/.config/spike-loop/<owner>-<name>.env`, outside the repository, where `<home>` is the output of `printenv HOME` (run as a command on its own; file tools need an absolute path). The path is fixed: do not honour `XDG_CONFIG_HOME`. Create the directory with `mkdir -p "<home>/.config/spike-loop"` when it is missing. Write the two lines `SPIKE_GH_TOKEN=op://<vault>/<item>/credential` and `GH_TOKEN=op://<vault>/<item>/credential` to that file with Write or Edit. When the file already exists, Read it and replace only its `SPIKE_GH_TOKEN=` and `GH_TOKEN=` lines, keeping every other line. Then run `chmod 600 "<home>/.config/spike-loop/<owner>-<name>.env"` as a command on its own, so the mode does not depend on the editor's default. Do not write `<root>/.env`. Add `SPIKE_GH_TOKEN=` to `<root>/.env.example` if that file exists and lacks it. Never print the token file.

4. **Ignore rules.** Make sure `<root>/.gitignore` has a line `.env` and a line `.spike-loop/`; add the missing ones with Edit and say which were added.

5. **Labels.** Run `sh "${CLAUDE_PLUGIN_ROOT}/scripts/labels" --repo <owner/name>` as a command on its own and show its last line.

6. **Config and templates.** If `<root>/spec/workflow.yml` is missing, copy `${CLAUDE_PLUGIN_ROOT}/templates/workflow.yml` to it with Read and Write, and say that `max_budget_usd_per_session` and `max_budget_usd_per_feature` start at 3 and 8 USD, measured on a small project (`docs/measurements.md`), and that the person changes them in a pull request if their features cost more or less. The runner refuses to start if either is removed or not a number. Never overwrite an existing one. Copy `${CLAUDE_PLUGIN_ROOT}/templates/feature.md` and `epic.md` to `<root>/.github/ISSUE_TEMPLATE/` the same way, never overwriting.

7. **Checks under the token.** Run `op run --env-file "<token file>" -- python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gh_issue.py" --repo <owner/name> search` as a command on its own and `op run --env-file "<token file>" -- python3 "${CLAUDE_PLUGIN_ROOT}/scripts/gh_issue.py" --repo <owner/name> alerts` as another, with `<token file>` the file step 3 wrote; say for each whether it worked. Then check the default branch's rules with `gh api repos/<owner>/<name>/rules/branches/<default branch>` and say whether a rule requires a pull request; if none does, warn in one line that a pushed `feature/*` branch could be merged without review and name the Settings page, and carry on.

8. **Finish.** Print the runner command: `op run --env-file ~/.config/spike-loop/<owner>-<name>.env -- sh "${CLAUDE_PLUGIN_ROOT}/runner/runner" --repo <owner/name> --audit-network`, with `<owner>-<name>` and `<owner/name>` replaced by the real repository (the file is the one step 3 wrote; the person's shell expands the `~`), and that the runbook is `${CLAUDE_PLUGIN_ROOT}/runner/README.md`. End with `Next: commit spec/ and .github/, then run /spike-loop:epic <title> to add work, or start the runner`. The budget caps have defaults in the template, so do not ask for them.
