---
status: accepted
date: 2026-12-09
agreed-by: Kris Foster
supersedes: none
---

# Probe P7 is closed with the writer and reader checks not run

## Context
The design's Release line said 1.0.0 waits for probe P7 (#89). P7 needs a collaborator with write, one with read and an outside account. The maintainer has one GitHub account and no colleague was asked to be a collaborator, so the owner and outside-account parts were run (2026-12-09, `docs/async-workflow/findings.md`) and the writer and reader parts were not.

## Options considered
- Wait for two colleagues to take part: not chosen, the maintainer accepts the assumption below and the release is not held for it.
- Open a second account: not possible, GitHub's terms allow one free account per person.
- Close #89 with the remaining probes recorded as not run: chosen.

## Decision
#89 is closed as partly run. The writer and reader probes stay listed under "Still to run" in the findings. The trust check (`gh_issue.py`) is assumed to behave as documented for those two roles, and is covered by the unit tests against the fake `gh`. The live reads of both API shapes (owner and outside user) matched what the helper expects, and every odd case ends as `none`.

## Consequences
- Good: 1.0.0 is not held for two other people's time.
- Bad: no live evidence yet that a write collaborator is trusted and a read collaborator is not, or that the decoy comment from a read-only collaborator is ignored. If a bug shows up, the fix is one place in `gh_issue.py`.

## Links
- Issue: #89, #95
- Rule or design section: P2.2; DESIGN.md Run setup (Release line)
- Supersedes: none
