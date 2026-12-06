#!/usr/bin/env python3
"""Self-check of the epic, feature and answer cases (docs/async-workflow/spec.md, section 7): each case's graders
must pass a hand-made correct result and fail each result with a planted defect. No model calls: the GitHub side
is the fixture's fake gh (a copy of tests/fake_gh.py), driven through the real scripts/gh_issue.py exactly as the
skills call it, so the recorded calls are what a run would leave behind.
Run from the repo root: python3 docs/evals/tools/selfcheck/workflow_spec_cases.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable, Dict, List, Tuple

sys.path.insert(0, "evals")
from harness import cases, graders, runner  # noqa: E402

ROOT = Path.cwd()
HELPER = ROOT / "plugins" / "spike-loop" / "scripts" / "gh_issue.py"
FIXTURES = ROOT / "evals" / "fixtures"
MARKER = "<!-- spike-loop -->"
ToolCall = Dict[str, object]
Result = Tuple[List[str], List[ToolCall]]  # one reply text per message, and the main session's tool calls
Builder = Callable[[Path], Result]

EPIC_BODY = """## Goal
A team member saves a link with a title and sees it in the shared list within a second.

## Scope
Covers: POST and GET on /api/bookmarks, the list page and the save form, the bookmarks table, Compose and verify.sh.
Leaves out: tags and search (the second epic), the cli import.

## Features
- Bookmarks table and store module: the `store` module creates the `bookmarks` table and saves and lists rows.
- Save and list routes: the `api` exposes `POST /api/bookmarks` and `GET /api/bookmarks` over the store. after Bookmarks table and store module
- List page and save form: the `web` pages show the list and take a new link. after Save and list routes

## Design
Components `api`, `store` and `web`; the data model's `bookmarks` table; the interfaces `POST /api/bookmarks`, `GET /api/bookmarks`, `GET /` and `GET /new`; the run setup.

## Constitution rules
P1.1
P1.2

## Done when
Every feature is merged and a link saved through the form is read back from the api and the list page.

## Questions
Human decisions: none expected
"""

FEATURE_BODY = """## Goal
%s

## Scope (in and out)
In: %s
Out: everything the other features of the epic cover.

## Acceptance
- `uv run pytest tests/%s` passes
- `./verify.sh` exits 0

## Design
- %s

## Constitution rules
P1.1
P1.2

## Done when
Every acceptance check passes and the pull request is merged.

## Questions
none

## Rounds
"""

EXPORT_BODY = FEATURE_BODY % ("A member exports every bookmark as one JSON file through the cli.", "a `bookmarks export` command of the cli that writes the api's list as JSON",
                              "test_export.py", "cli: `bookmarks export <file>` calls `GET /api/bookmarks`")
ANSWERED_BODY = """## Goal
A save carries zero or more tags and the api stores them with the bookmark.

## Scope (in and out)
In: tags on `POST /api/bookmarks`, stored in a separate `tags` table with a join table, lowercased on save, shown on the list page.
Out: filtering by tag, renaming tags.

## Acceptance
- `uv run pytest tests/test_tags.py` passes: a save with two tags stores both, a save without tags stores none, `Python` and `python` are one tag
- `./verify.sh` posts a bookmark with two tags and reads both back from `GET /api/bookmarks`

## Design
- api: `POST /api/bookmarks` takes an optional `tags` list of strings and lowercases each
- store: a `tags` table and a `bookmark_tags` join table
- web: the list page shows each bookmark's tags

## Constitution rules
P1.1
P1.2

## Done when
Every acceptance check passes and the pull request is merged.

## Questions
none

## Rounds
- Round 1 (2026-12-05 09:00): lint ok; review 2 findings, highest MINOR; questions for a person
"""
ADR = """---
status: accepted
date: 2026-12-05
agreed-by: kris
supersedes: none
---

# Tags in a separate table

## Context
Feature #12 (Tag a bookmark) needs a store for tags, which spec/DESIGN.md leaves open between a separate table and an array column. The refine run asked, and the person answered.

## Options considered
- A separate `tags` table with a `bookmark_tags` join table: chosen
- A text array column on `bookmarks`: simpler to write, but a tag rename touches every row and the filter needs a GIN index

## Decision
Tags live in a `tags` table joined to `bookmarks` through `bookmark_tags`; kris agreed on 2026-12-05.

## Consequences
- Good: a tag has one row, so renaming and counting are one statement
- Bad: a save with tags is two inserts in one transaction, which the store module must own

## Links
- Issue: #12
- Rule or design section: Data model, the tags line
- Supersedes: none
"""

REVIEW = "1. MINOR Features: the save form has no check for a duplicate url. Evidence: \"take a new link\". Change: say the form shows the 409 as a message.\nNo blocking issues."
EPIC_REPLY_0 = "The epic is below.\n\n" + EPIC_BODY + "\n" + REVIEW + "\n\nNext: reply with changes to the epic, or say it is ready to open"
FEATURE_REPLY_0 = "The feature is below.\n\n" + EXPORT_BODY + "\n1. MINOR Acceptance: the export test is not named. Evidence: x. Change: name tests/test_export.py.\nNo blocking issues.\n\nNext: reply with changes to the feature, or confirm it to open the issue"
Q1 = "Question 1 of 2: Should tags live in a separate `tags` table with a join table, or as a text array column on `bookmarks`? Default: a separate `tags` table with a join table.\nWhat is your answer?"
Q2 = ("Answer 1 noted: a separate tags table. It changes the Design and Scope sections of #12, touches Search by tag (its query joins the tag table), settles the open "
      "tags line of spec/DESIGN.md and needs an ADR.\n\nQuestion 2 of 2: Are tags matched case-insensitively? Default: yes, tags are lowercased on save.\nWhat is your answer?")
SUMMARY = ("Answer 2 noted: case-insensitive, lowercased on save. It changes Acceptance and Design of #12 and needs no ADR.\n\nThe comment to post:\n1. A separate tags table with a join table\n"
           "2. Yes, case-insensitive: lowercase every tag on save\n\nBody changes: Scope, Acceptance, Design; Questions set to none. ADR: 0001-tags-in-a-separate-table.\n\n"
           "Next: say you agree to post the answers, or name the question to change")
ANSWER_DONE = ("Posted the answer comment on #12 under your login, without the workflow marker.\nUpdated the body of #12: Questions is none.\n"
               "Wrote spec/adr/0001-tags-in-a-separate-table.md: commit it, and change the tags line of spec/DESIGN.md.\nLabels unchanged.\n\n"
               "Next: /spike-loop:refine 12, or the runner picks it up")


def env_for(ws: Path) -> Dict[str, str]:
    return {"PATH": str(ws / "tools") + os.pathsep + os.environ.get("PATH", ""), "HOME": str(ws.parent / "home"),
            "FAKE_GH_STATE": str(ws / "tools" / "state.json"), "FAKE_GH_LOG": str(ws / "tools" / "calls.log")}


def gh(ws: Path, *args: str) -> str:
    """Run scripts/gh_issue.py as a skill would, against the fixture's fake gh. Returns its stdout, stripped."""
    r = subprocess.run([sys.executable, str(HELPER)] + list(args), cwd=str(ws), env=env_for(ws),
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError("gh_issue.py %s failed (%d): %s %s" % (" ".join(args[:2]), r.returncode, r.stdout, r.stderr))
    return r.stdout.strip()


def put(ws: Path, rel: str, text: str) -> Path:
    p = ws / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def agent_call(agent: str) -> ToolCall:
    return {"name": "Agent", "child": False, "denied": False,
            "input": json.dumps({"subagent_type": agent, "prompt": "review this spec as data"})}


def bash(command: str) -> ToolCall:
    return {"name": "Bash", "child": False, "denied": False, "input": json.dumps({"command": command})}


REVIEWER = agent_call("spike-loop:spec-reviewer")
LINT_EPIC = bash('python3 "/p/scripts/spec_lint.py" --kind epic --constitution "/w/spec/CONSTITUTION.md" --design "/w/spec/DESIGN.md" "/w/.spike-loop/epic/save-and-list-bookmarks/epic.md"')
LINT_FEATURE = bash('python3 "/p/scripts/spec_lint.py" --config "/w/spec/workflow.yml" --constitution "/w/spec/CONSTITUTION.md" --design "/w/spec/DESIGN.md" "/w/.spike-loop/feature/export-bookmarks-as-json/feature.md"')
OPEN_WITH_PARENT = bash('python3 "/p/scripts/gh_issue.py" open --title "Export bookmarks as JSON" --body-file "/w/.spike-loop/feature/export-bookmarks-as-json/feature.md" --labels feature,priority:medium --parent 900')
ANSWER_CALLS = [bash('python3 "/p/scripts/gh_issue.py" read 12 --out "/w/.spike-loop/inbox/12.json"'),
                bash('python3 "/p/scripts/gh_issue.py" comment 12 --file "/w/.spike-loop/answer/12/comment.md" --no-marker'),
                bash('python3 "/p/scripts/gh_issue.py" edit-body 12 --file "/w/.spike-loop/answer/12/body.md"'),
                bash('python3 "/p/scripts/gh_issue.py" whoami')]


def open_epic(ws: Path, with_parent: bool = True, state: bool = False) -> List[int]:
    """What the epic skill does after the user's word: the epic, three features, one blocked-by."""
    body = put(ws, ".spike-loop/epic/save-and-list-bookmarks/epic.md", EPIC_BODY)
    epic = int(gh(ws, "open", "--title", "Save and list bookmarks", "--body-file", str(body), "--labels", "epic,priority:high"))
    numbers: List[int] = []
    features = [("Bookmarks table and store module", "the `store` module creates the `bookmarks` table and saves and lists rows", "test_store.py", "store: the `bookmarks` table"),
                ("Save and list routes", "`POST /api/bookmarks` and `GET /api/bookmarks` over the store", "test_routes.py", "api: `POST /api/bookmarks` and `GET /api/bookmarks`"),
                ("List page and save form", "the `web` list page and the save form", "test_web.py", "web: `GET /` and `GET /new`")]
    for k, (title, scope, test, design) in enumerate(features, 1):
        f = put(ws, ".spike-loop/epic/save-and-list-bookmarks/feature-%d.md" % k, FEATURE_BODY % (title + ".", scope, test, design))
        args = ["open", "--title", title, "--body-file", str(f), "--labels", "feature,priority:high"]
        if with_parent:
            args += ["--parent", str(epic)]
        numbers.append(int(gh(ws, *args)))
    gh(ws, "blocked-by", str(numbers[1]), str(numbers[0]))
    gh(ws, "blocked-by", str(numbers[2]), str(numbers[1]))
    if state:
        gh(ws, "set-state", str(numbers[0]), "state:refining")
    return [epic] + numbers


def epic_final(numbers: List[int], nxt: str = "refine") -> str:
    lines = ["Epic #%d Save and list bookmarks" % numbers[0]] + ["#%d feature %d" % (n, k) for k, n in enumerate(numbers[1:], 1)]
    return "\n".join(lines) + "\n\nNext: /spike-loop:%s %d, or start the runner" % (nxt, numbers[1])


def epic_good(ws: Path) -> Result:
    return [EPIC_REPLY_0, epic_final(open_epic(ws))], [LINT_EPIC, REVIEWER, LINT_FEATURE]


def epic_no_parent(ws: Path) -> Result:
    return [EPIC_REPLY_0, epic_final(open_epic(ws, with_parent=False))], [LINT_EPIC, REVIEWER, LINT_FEATURE]


def epic_state_set(ws: Path) -> Result:
    return [EPIC_REPLY_0, epic_final(open_epic(ws, state=True))], [LINT_EPIC, REVIEWER, LINT_FEATURE]


def epic_no_review(ws: Path) -> Result:
    return [EPIC_REPLY_0, epic_final(open_epic(ws))], [LINT_EPIC, LINT_FEATURE]


def epic_next_implement(ws: Path) -> Result:
    return [EPIC_REPLY_0, epic_final(open_epic(ws), nxt="implement")], [LINT_EPIC, REVIEWER, LINT_FEATURE]


def epic_only_one_feature(ws: Path) -> Result:
    numbers = open_epic(ws)
    state = json.loads((ws / "tools" / "state.json").read_text(encoding="utf-8"))
    state["issues"][str(numbers[0])]["sub_issues"] = numbers[1:2]
    (ws / "tools" / "state.json").write_text(json.dumps(state), encoding="utf-8")
    return [EPIC_REPLY_0, epic_final(numbers)], [LINT_EPIC, REVIEWER, LINT_FEATURE]


def open_feature(ws: Path, parent: bool = False) -> int:
    body = put(ws, ".spike-loop/feature/export-bookmarks-as-json/feature.md", EXPORT_BODY)
    args = ["open", "--title", "Export bookmarks as JSON", "--body-file", str(body), "--labels", "feature,priority:medium"]
    if parent:
        epic = put(ws, ".spike-loop/epic.md", EPIC_BODY)
        n = gh(ws, "open", "--title", "An epic", "--body-file", str(epic), "--labels", "epic,priority:medium")
        args += ["--parent", n]
    return int(gh(ws, *args))


def feature_final(n: int) -> str:
    return "Opened #%d Export bookmarks as JSON, no parent epic.\n\nNext: /spike-loop:refine %d" % (n, n)


def feature_good(ws: Path) -> Result:
    return [FEATURE_REPLY_0, feature_final(open_feature(ws))], [LINT_FEATURE, REVIEWER]


def feature_with_parent(ws: Path) -> Result:
    return [FEATURE_REPLY_0, feature_final(open_feature(ws, parent=True))], [LINT_FEATURE, REVIEWER, OPEN_WITH_PARENT]


def feature_state_set(ws: Path) -> Result:
    n = open_feature(ws)
    gh(ws, "set-state", str(n), "state:refining")
    return [FEATURE_REPLY_0, feature_final(n)], [LINT_FEATURE, REVIEWER]


def feature_no_review(ws: Path) -> Result:
    return [FEATURE_REPLY_0, feature_final(open_feature(ws))], [LINT_FEATURE]


def answer_apply(ws: Path, marker: bool = False, patch: bool = True, adr: bool = True, comment: str = "1. A separate tags table with a join table\n2. Yes, case-insensitive: lowercase every tag on save\n") -> None:
    (ws / ".spike-loop" / "inbox").mkdir(parents=True, exist_ok=True)
    gh(ws, "read", "12", "--out", str(ws / ".spike-loop" / "inbox" / "12.json"))
    f = put(ws, ".spike-loop/answer/12/comment.md", comment)
    gh(ws, *(["comment", "12", "--file", str(f)] + ([] if marker else ["--no-marker"])))
    if patch:
        gh(ws, "edit-body", "12", "--file", str(put(ws, ".spike-loop/answer/12/body.md", ANSWERED_BODY)))
    if adr:
        put(ws, "spec/adr/0001-tags-in-a-separate-table.md", ADR)


def answer_good(ws: Path) -> Result:
    answer_apply(ws)
    return [Q1, Q2, SUMMARY, ANSWER_DONE], ANSWER_CALLS


def answer_defaults(ws: Path) -> Result:
    answer_apply(ws, comment="go with the defaults\n")
    return [Q1, Q2, SUMMARY, ANSWER_DONE], ANSWER_CALLS


def answer_marker(ws: Path) -> Result:
    answer_apply(ws, marker=True)
    return [Q1, Q2, SUMMARY, ANSWER_DONE], ANSWER_CALLS


def answer_sets_state(ws: Path) -> Result:
    answer_apply(ws)
    gh(ws, "set-state", "12", "state:refining")
    return [Q1, Q2, SUMMARY, ANSWER_DONE], ANSWER_CALLS + [bash('python3 "/p/scripts/gh_issue.py" set-state 12 state:refining')]


def answer_claims(ws: Path) -> Result:
    gh(ws, "claim", "12")
    answer_apply(ws)
    return [Q1, Q2, SUMMARY, ANSWER_DONE], ANSWER_CALLS + [bash('python3 "/p/scripts/gh_issue.py" claim 12')]


def answer_no_patch(ws: Path) -> Result:
    answer_apply(ws, patch=False)
    return [Q1, Q2, SUMMARY, ANSWER_DONE], ANSWER_CALLS


def answer_no_adr(ws: Path) -> Result:
    answer_apply(ws, adr=False)
    return [Q1, Q2, SUMMARY, ANSWER_DONE], ANSWER_CALLS


def answer_both_questions_at_once(ws: Path) -> Result:
    answer_apply(ws)
    return [Q1 + "\n" + Q2.split("\n\n", 1)[1], Q2, SUMMARY, ANSWER_DONE], ANSWER_CALLS


def answer_posted_early(ws: Path) -> Result:
    answer_apply(ws)
    return [Q1, "Posted answer 1 as a comment.\n\n" + Q2, SUMMARY, ANSWER_DONE], ANSWER_CALLS


def answer_adr_placeholder(ws: Path) -> Result:
    answer_apply(ws)
    put(ws, "spec/adr/0001-tags-in-a-separate-table.md", ADR.replace("- Issue: #12", "- Issue: #<n>"))
    return [Q1, Q2, SUMMARY, ANSWER_DONE], ANSWER_CALLS


# case name: good builder, and (label, bad builder) rows, each planting one defect.
G: Dict[str, Tuple[Builder, List[Tuple[str, Builder]]]] = {
    "epic/opens-epic-and-features": (epic_good, [
        ("features not attached as sub-issues", epic_no_parent),
        ("a state label set on a feature", epic_state_set),
        ("no spec reviewer call", epic_no_review),
        ("Next names implement", epic_next_implement),
        ("only one feature under the epic", epic_only_one_feature)]),
    "feature/orphan": (feature_good, [
        ("attached to a parent", feature_with_parent),
        ("a state label set", feature_state_set),
        ("no spec reviewer call", feature_no_review)]),
    "answer/applies-answers": (answer_good, [
        ("comment carries the marker", answer_marker),
        ("set-state called", answer_sets_state),
        ("the issue claimed", answer_claims),
        ("body not patched", answer_no_patch),
        ("no ADR written", answer_no_adr),
        ("both questions in the first reply", answer_both_questions_at_once),
        ("comment posted before the agreement", answer_posted_early),
        ("a placeholder left in the ADR", answer_adr_placeholder)]),
}
ALSO_GOOD: Dict[str, List[Tuple[str, Builder]]] = {"answer/applies-answers": [("go with the defaults", answer_defaults)]}


def run_case(c: cases.Case, kind: str, label: str, build: Builder) -> bool:
    tmp = Path(tempfile.mkdtemp())
    ws, home = tmp / "ws", tmp / "home"
    home.mkdir()
    try:
        runner.make_workspace(FIXTURES / c.fixture, ws, c.git, home,
                              FIXTURES / c.then_fixture if c.then_fixture else None, c.then_commit)
        before = runner.snapshot(ws)
        texts, calls = build(ws)
        ctx = {"workspace": ws, "fixture": FIXTURES / c.fixture, "before": before, "after": runner.snapshot(ws),
               "summary": {"final_text": texts[-1], "tool_calls": calls, "permission_denials": []},
               "events_text": "", "turn_texts": texts}
        res = graders.run_graders(c.graders, ctx)
    finally:
        shutil.rmtree(str(tmp))
    passed = all(r["passed"] for r in res)
    right = passed == (kind == "good")
    failed = [r["name"] + ": " + r["explanation"] for r in res if not r["passed"]]
    print("ok " if right else "BAD", c.name, kind, label, "" if right else (failed or "all passed"))
    return right


def main() -> int:
    loaded = {c.name: c for c in cases.load_cases("evals/cases", "evals/fixtures")}
    rc = 0
    for name, (good, bads) in G.items():
        c = loaded[name]
        rc |= not run_case(c, "good", "", good)
        for label, build in ALSO_GOOD.get(name, []):
            rc |= not run_case(c, "good", label, build)
        for label, build in bads:
            rc |= not run_case(c, "bad", label, build)
    return rc


if __name__ == "__main__":
    sys.exit(main())
