# Docs guide

Checked: 2026-12-17

The rules the `docs` agent reviews and writes documentation against. A doc that breaks a rule is a finding; a rule that cannot be checked in this session (for example, a product claim that needs the web) is reported as unchecked, not guessed.

## Rules

1. **The README starts the project from a clean clone.** A reader with only the repository and the tools it names can get from `git clone` to the project running, by the steps in the README alone. It names the prerequisites, the config the project reads (and points to `.env.example`), the command that starts it and what the reader should then see.
2. **Run steps were actually run.** Every command in a doc was run, in this session or by the change's own tests or acceptance checks, with the output the doc shows. A step that could not be run is marked as not run, never presented as checked.
3. **No secrets, no internal names.** A doc holds no key, token, password or connection string, no customer name, no internal hostname or URL, no personal data. Use a placeholder or a reference to where the secret lives (`.env`, never its value). A public repository gets the strictest reading.
4. **No em dashes.** Use a comma, a colon, parentheses or a new sentence.
5. **Examples match the code.** A function name, flag, option, path, environment variable, output or default shown in a doc is the one in the code now. Check each against the source, not against another doc.
6. **Stale docs are checked against the code.** For every file the change touches, search the docs for mentions of it, and for the names it adds, renames or removes; a doc that still describes the old behaviour is stale and is fixed or reported. A change a user can see with no doc change is a finding.

## Scope of a docs change

- Edit only what the change makes missing or stale. Do not rewrite docs the change does not touch, and keep each doc's voice and structure.
- Write modes may edit `README.md` and Markdown under `docs/`. Everything else is report-only: the specification (`spec/`), the changelog, constitutions, skills, agents, this architecture folder (including this file), templates, code and tests.
- Rank findings `BLOCKER` (a doc that leaks a secret or leads a reader to destroy data), `MAJOR` (a user-visible change with no doc, a false doc, a README that does not start the project, a run step not run) or `MINOR` (wording, structure, a stale detail with no effect on a reader following the steps).
