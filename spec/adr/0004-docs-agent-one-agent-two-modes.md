---
status: accepted
date: 2026-12-17
agreed-by: krisfoster
supersedes: none
---

# One docs agent with two modes, called by implement

## Context
Issue #127 asks for a docs subagent that reviews and writes documentation in the loop. Three points were open: whether it is one agent or two, whether it may go ahead before 1.0.0 (#95) although `spec/DESIGN.md` places documentation in the loop (candidate epic 4) after 1.0.0 and lists no `docs` agent in its Components, and which steps must call it. Adding an agent amends the Components list of the design, so it needs an ADR (P3.1).

## Options considered
- Two agents, one for review and one for write: not chosen, two prompts to keep in step with one rules file.
- Wait until after 1.0.0: not chosen, the owner wants the docs for a change to travel in the same pull request now.
- Call it from `audit`, `poc-package` and `poc-harden` as well: not chosen, each becomes a follow-up issue.
- One agent `docs` with review and write modes chosen by its brief, called by `implement` only, ahead of 1.0.0: chosen. The default for all three questions, answered "go with the defaults".

## Decision
Add one agent `docs` with a read-only review mode and a write mode limited to Markdown docs, called only by `implement` after the code converges. The feature may go ahead before 1.0.0. krisfoster agreed by answering with the defaults. Because a run never edits `spec/DESIGN.md` (P3.1), a person adds `docs` to its Components list (Agents) when merging.

## Consequences
- Good: the docs for a change travel in the same pull request, against one written rules file.
- Bad: the design's Components list is out of date until a person edits it, and `audit`, `poc-package`, `poc-harden` and the changelog entry stay without docs checks until their follow-up issues land.

## Links
- Issue: #127
- Rule or design section: the "Components" list (Agents) and candidate epic 4 of `spec/DESIGN.md`
- Supersedes: none
