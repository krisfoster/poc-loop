# Measurements

## How to read this

One run per variant, on one small task. The dollar figures are indicative of how the variants compare on that task, not a benchmark, and differences under about 30% are noise. The case for the loop on this evidence is independent verification and review plus repo hygiene, not a token saving.

Question: does the loop give better quality and lower token use than one plain Opus session? Short answer from one small task: it did not lower cost until harden was trimmed, and then it only came close. Treat everything here as one run per variant on one task, not as a benchmark.

## Method

A standard-library Python webhook receiver (HMAC check, replay window, size limit, a dozen specified status codes), the same spec text for every arm. Quality is a hidden 23-check suite plus an independent Opus review of each result. Usage comes from the `result` event of `claude -p --output-format stream-json`, which includes subagent models. Two bugs in my own hidden test surfaced on the first arm and were fixed, then every arm was scored with the fixed version. Some edge probes were written after I saw the reviewer's findings.

- **A**: one Opus session, no subagents, then a review.
- **B**: separate fresh sessions: start (Opus), build (Sonnet), verify (Haiku), log (Haiku), harden (Sonnet main, Opus reviewer), package (Sonnet).
- **B2**: start, build and log merged into one Sonnet session at low effort, a Sonnet reviewer without connector tools.
- **B3**: B2 plus a trimmed harden: one low-effort reviewer call capped at 12 tool calls, one packager call, no audit loop. This became the lean path.

## Results

| | A + review | B | B2 | B3 |
|---|---|---|---|---|
| Total cost | $1.17 | $3.16 | $2.56 | $1.38 |
| Output tokens | 19.8k | 67.5k | 66.6k | 24.6k |
| Cache write / read | 100k / 395k | 417k / 2.93M | 492k / 3.32M | 290k / 1.40M |
| Hidden suite | 23/23 | 23/23 | 23/23 | 23/23 |
| Two crash inputs handled | no (1 of 2) | yes | yes | yes |
| `Allow` header on 405 | no | yes | yes | no |

## What drove the cost

- Every fresh session re-pays the baseline context (tools, skills, agent lists): 55k to 90k cache-write tokens, even for a step that appends five lines.
- Harden was about 60% of B's cost. Most of the spend was output and cache writes inside the reviewer and packager subagents, not the model choice.
- The first Opus start session cost nearly as much as all of A's build.

## Caveats

- One run each, on a small task where a plain session finishes in seven turns, so there was no long context for subagents to protect.
- Build cost varied about 30% between runs, so smaller differences are noise.
- B3 stopped at the review gate on a finding that also applies to A and B. It was packaged afterwards, so add about $0.05 for a like-for-like total.
- The cheaper reviewer had no web tools and low effort, and it reviewed different code, so its recall against the other arms is unknown.

The argument for the loop on this evidence is independent verification and review, and repo hygiene, not a token saving. A longer task is the next test.

## The runner: cost per session and per feature (2026-12-06 and 2026-12-07, issue #93)

Source: the runner's `runs.log` for the throwaway repository, 19 runs over five small features of a health-check service, `claude -p` in a sandbox, model `sonnet`, one run each. The cost is the `total_cost_usd` the session reports, an estimate, not a bill. Quality was not measured here: no hidden suite, only that each `implement` run opened a pull request whose checks ran. The first feature is the 2026-12-06 loop, the rest are manual run 4.5 (`docs/async-workflow/findings.md`).

| Feature | `refine` runs (USD) | `implement` runs (USD) | Total |
|---|---|---|---|
| #1 health route | 2 (0.51, 0.68) | 1 (1.15) | 2.34 |
| #5 | 1 (0.38) | 1 (0.78) | 1.16 |
| #6 | 2 (0.41, 0.48) | 1 (0.39) | 1.28 |
| #4 history route | 7 (0.24, 0.43, 0.50, 0.54, 0.25, 0.51, 0.52) | 2 (1.23, blocked by the audit; 1.14, the rerun) | 5.37 |
| #9 | 2 (0.41, 0.57), stopped at a question | none | 0.98 |

- A `refine` session cost 0.24 to 0.68 USD (median about 0.46); an `implement` session 0.39 to 1.23 USD, the longest taking 22 minutes.
- A feature that went straight through cost 1.2 to 2.3 USD. #4 cost 5.4 because it took seven `refine` runs and a failed `implement` run: reviewer questions with obvious defaults (D54, #135), a reply the runner did not read (#134) and the network audit (#132). All three are fixed since; a repeat run has not been measured, so the cost of a feature like #4 now is a guess.
- The dollar caps follow from that (D55): 3 USD per session, 8 per feature. They stop a runaway; they are not a budget.

Caveats: five features on one small project and one model, so the spread is not a distribution. Larger features, a customer-facing epic (reviewed with `opus`) or a `spec-reviewer` that raises more rounds will cost more, and the caps are changed in `spec/workflow.yml` by pull request. The hidden-check comparison of the loop against a plain session (the method at the top of this file) was not repeated for the issue-driven workflow.
