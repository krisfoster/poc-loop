---
status: accepted
date: 2026-12-16
agreed-by: krisfoster
supersedes: none
---

# The runner scans with a gitleaks config it owns

## Context
Issue #167 makes the runner push a blocked implement run's feature branch, after a gitleaks scan of the commit range. A session can commit a `.gitleaks.toml` that allowlists everything, so the scan needs an explicit `--config` the session cannot write. Question 2 on the issue asked which file that is and whether it extends the default rules. `spec/DESIGN.md` lists the files of the runner home and has no such file.

## Options considered
- A file in the control clone or the session clone: not chosen, a session could change it.
- gitleaks' built-in rules with no `--config`: not chosen, a committed `.gitleaks.toml` would be picked up.
- A file the runner writes into its home on start, with `[extend] useDefault = true` and no allowlist: chosen. The default for question 2, answered "go with the defaults".

## Decision
The runner writes `gitleaks.toml` into the runner home on start, containing `[extend]` with `useDefault = true` and no allowlist, and passes it as `--config` to every gitleaks scan it runs. krisfoster agreed by answering with the defaults.

## Consequences
- Good: a session cannot weaken the scan, and the default rules stay current with the installed gitleaks.
- Bad: the runner home has one more file, and a project that needs an allowlist has no way to add one until a later change.

## Links
- Issue: #167
- Rule or design section: the "Data model" section of `spec/DESIGN.md`, its Runner home list now also holds `gitleaks.toml`
- Supersedes: none
