---
status: accepted
date: 2026-12-09
agreed-by: Kris Foster
supersedes: none
---

# The Python 3.9 test run and the changelog check are built

## Context
The agreed design (2026-12-08) listed two checks as not built yet and required before 1.0.0: a test run on Python 3.9 (Risk 4, Decision 7's condition) and a check that the changelog's newest heading equals the plugin version (Risk 5). Both were built by the runner through the issue-driven workflow: `tools/test-py39.sh` (#147, PR #152) and `tests/test_changelog_version.py` (#148, PR #151). The design text must say they exist, so a reader does not plan work that is done, and so Run setup lists the new check.

## Options considered
- Leave the design as it is: the "not built yet" lines would be wrong, and Decision 7's condition would look unmet.
- Edit the design text and record why in an ADR: chosen, because P3.1 sends a change to the design through an ADR.
- Add 3.9 to `./verify.sh` or to CI: not chosen, because 3.9 is outside the dev toolchain (`requires-python = ">=3.11"`), uv downloads it from GitHub when none is installed, and there is no CI in 1.0.0.

## Decision
Risk 4 names `tools/test-py39.sh` as its test and Risk 5 names `tests/test_changelog_version.py`. Run setup's Checks line lists the 3.9 script, run by hand. Decision 7's condition is met. Nothing else in the design changes. The first full 3.9 run on 2026-12-09 passed all 659 tests with 1 skipped, so the script's exclusion list is empty.

## Consequences
- Good: both pre-1.0.0 checks exist, so #95 no longer waits for them; only #89 (probe P7) remains.
- Bad: the 3.9 run is by hand and about six minutes, and a session must not run it (the download is blocked by the network audit), so a release depends on the maintainer remembering it; `CLAUDE.md` says when to run it.

## Links
- Issue: #147, #148
- Rule or design section: P4.1; DESIGN.md Run setup, Decision 7, Risks 4 and 5, Candidate epics (epic 3)
- Supersedes: none
