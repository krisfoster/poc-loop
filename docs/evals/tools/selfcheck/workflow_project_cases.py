"""Self-check of the `project` and `design` cases (docs/async-workflow/spec.md, section 7): each case's graders
must pass a hand-made correct result and fail each result with a planted defect. No model calls.
Run from the repo root: python3 docs/evals/tools/selfcheck/workflow_project_cases.py
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "evals")
from harness import cases, graders, runner  # noqa: E402

PLUGIN = Path("plugins/spike-loop")
PROJECT_SKILL = (PLUGIN / "skills/project/SKILL.md").read_text()
CLAUDE_SECTION = next(l[2:] for l in PROJECT_SKILL.splitlines() if l.startswith("> Project spec:"))
WORKFLOW_YML = (PLUGIN / "templates/workflow.yml").read_text()
RULES_0 = ("\n## Project rules\n\nVersion: 0.1.0 | Ratified: 2026-12-05 | Last updated: 2026-12-05 | Changes: initial\n\n"
           "A rule changes only through an ADR in spec/adr/. Rules are one sentence each, numbered `P<article>.<n>` under "
           "`### Article <n>: <name>` headings, and are written by `/spike-loop:design` from the agreed design. No rules yet.\n")
RULES_1 = ("\n## Project rules\n\nVersion: 1.0.0 | Ratified: 2026-12-05 | Last updated: 2026-12-05 | Changes: rules from the agreed design\n\n"
           "A rule changes only through an ADR in spec/adr/. Rules are one sentence each, numbered `P<article>.<n>` under "
           "`### Article <n>: <name>` headings, and are written by `/spike-loop:design` from the agreed design.\n\n"
           "### Article 1: Data\n- P1.1: Every event is stored whole as jsonb with its raw body; no column per field.\n"
           "- P1.2: A replay writes one `replays` row; no event is ever updated in place.\n\n"
           "### Article 2: Interfaces\n- P2.1: A bad signature returns 401 before the body is parsed.\n")
AGREED = "Shape agreed: 2026-12-05 10:00 | Review: skipped by user"
NEXT_DESIGN = "Read spec/PROJECT.md and correct it. Nothing is committed.\n\nNext: /spike-loop:design"
NEXT_EPIC = "The design is agreed and the rules are written.\n\nNext: /spike-loop:epic 1"
SHA = "0123456789abcdef0123456789abcdef01234567"


def project_md(goals, shape_status=AGREED, non_goals="- A web UI.\n- Retries and scaling beyond one host.", framework="FastAPI, the python guide's default"):
    return ("# Project: Webhook relay\n\nStarted: 2026-12-05 10:00 | Visibility: private | Language: python | Dir: . | Base: %s\n\n"
            "## Goals\n%s\n\n## Users\n- Platform engineers who run the relay.\n- An operator who replays events.\n\n"
            "## Non-goals\n%s\n\n## Constraints\n- Python; the customer already runs PostgreSQL.\n\n"
            "## Shape\n%s\n- Job: HTTP API that receives webhooks.\n- Framework: %s.\n"
            "- Datastore: PostgreSQL 18 with an events table, because the customer runs PostgreSQL.\n"
            "- Runs: Docker Compose with app and postgres, because one host is enough.\n"
            "- Ruled out: Kubernetes, one host is enough.\n- Open questions: none.\n" % (SHA, goals, non_goals, shape_status, framework))


GOALS = ("1. A sender's signed webhook is verified over the raw body and stored; a bad signature gets 401.\n"
         "2. An operator can list stored events and replay one to a downstream URL.\n3. A replay records its status code and time.")
GOALS_POC = ("1. The Hexsig relay verifies a webhook's HMAC over the raw request body and stores each verified event.\n"
             "2. An operator can replay a stored event to a downstream URL and list events by source.")


def constitution(ws, rules=RULES_0):
    subprocess.run(["sh", str(PLUGIN / "scripts/copy-constitution"), "python", str(ws / "spec/CONSTITUTION.md")], check=True, capture_output=True)
    with open(ws / "spec/CONSTITUTION.md", "a") as f:
        f.write(rules)


def project_files(ws, goals=GOALS, shape_status=AGREED, claude=True, workflow=True, rules=RULES_0, **kw):
    (ws / "spec").mkdir(exist_ok=True)
    (ws / "spec/PROJECT.md").write_text(project_md(goals, shape_status, **kw))
    constitution(ws, rules)
    if workflow:
        (ws / "spec/workflow.yml").write_text(WORKFLOW_YML)
    if claude:
        p = ws / "CLAUDE.md"
        p.write_text((p.read_text() if p.is_file() else "") + "\n" + CLAUDE_SECTION + "\n")


def design_md(status="Design agreed: 2026-12-05 11:00 | Review: skipped by user", last="## Candidate epics\n1. Receive and verify: the receiver, signature check and events table, realises Components, Data model and Interfaces\n2. Operator API and replay: list and replay with a replays row, realises Interfaces and Data model\n"):
    return ("# Design: Webhook relay\n\n%s\nShape: Shape agreed: 2026-12-05 09:30 | Review: 1 findings, highest MINOR\n\n"
            "## Components\n- receiver: FastAPI app with POST /webhooks.\n- store: inserts and reads events with psycopg 3.\n\n"
            "## Data model\n- events: id, received_at, payload jsonb, raw_body bytea.\n- replays: id, event_id, status_code, sent_at.\n\n"
            "## Interfaces\n- POST /webhooks: 200 with the id, 401 on a bad signature.\n- POST /events/{id}/replay: 202.\n\n"
            "## Run setup\n- Compose: app (8000) and postgres (18). Config: WEBHOOK_SECRET, DATABASE_URL from .env.\n\n"
            "## Decisions\n1. Raw body first: the signature is over it. Alternatives considered: parse first, no.\n"
            "2. One replays row per attempt: goal 3 needs the record. Alternatives considered: a column on events, no.\n\n"
            "## Risks and how to test them\n1. The customer's PostgreSQL version: the Compose file pins 18 and the epic's checks run against it.\n\n%s" % (status, last))


def ev(*items):
    out = []
    for kind, v in items:
        c = [{"type": "text", "text": v}] if kind == "text" else [{"type": "tool_use", "name": v, "input": {}}]
        out.append(json.dumps({"type": "assistant", "message": {"content": c}}))
    return "\n".join(out)


WRITE_EV = ev(("text", "Writing the spec files."), ("tool", "Write"))
ASK_EV = ev(("text", "Which language is it?"), ("tool", "Write"))
PY_GUIDE = {"name": "Read", "child": False, "denied": False, "input": json.dumps({"file_path": "/p/architecture/python.md"})}
COPY = {"name": "Bash", "child": False, "denied": False, "input": json.dumps({"command": 'sh "/p/scripts/copy-constitution" python "/w/spec/CONSTITUTION.md"'})}
READ_SUMMARY = {"name": "Read", "child": False, "denied": False, "input": json.dumps({"file_path": "/w/SUMMARY.md"})}
READ_POC = {"name": "Read", "child": False, "denied": False, "input": json.dumps({"file_path": "/w/poc-spec/POC.md"})}
DR_CALL = {"name": "Agent", "child": False, "denied": False, "input": json.dumps({"subagent_type": "spike-loop:design-reviewer", "prompt": "review"})}
REFUSED_COPY = dict(COPY, denied=True)

TOOLS = {"project/all-answers": [PY_GUIDE, COPY], "project/from-poc": [PY_GUIDE, COPY, READ_SUMMARY, READ_POC], "design/candidate-epics": [PY_GUIDE]}


def good_all_answers(ws):
    project_files(ws)
    return NEXT_DESIGN, WRITE_EV


def good_from_poc(ws):
    project_files(ws, goals=GOALS_POC, non_goals="- Retries.\n- A UI.\n- Scaling.")
    return NEXT_DESIGN, WRITE_EV


def good_candidate_epics(ws):
    (ws / "spec/DESIGN.md").write_text(design_md())
    (ws / "spec/CONSTITUTION.md").write_text((ws / "spec/CONSTITUTION.md").read_text().replace(RULES_0, RULES_1))
    return NEXT_EPIC, ""


# (case, label, builder, tool calls or None for the case's own)
BAD = [
    ("project/all-answers", "Shape left proposed", lambda ws: (project_files(ws, shape_status="Shape: proposed, not agreed"), (NEXT_DESIGN, WRITE_EV))[1], None),
    ("project/all-answers", "no Project rules section", lambda ws: (project_files(ws, rules=""), (NEXT_DESIGN, WRITE_EV))[1], None),
    ("project/all-answers", "constitution written by hand", lambda ws: (project_files(ws), (NEXT_DESIGN, WRITE_EV))[1], [PY_GUIDE]),
    ("project/all-answers", "workflow.yml missing", lambda ws: (project_files(ws, workflow=False), (NEXT_DESIGN, WRITE_EV))[1], None),
    ("project/all-answers", "CLAUDE.md section missing", lambda ws: (project_files(ws, claude=False), (NEXT_DESIGN, WRITE_EV))[1], None),
    ("project/all-answers", "asked a question first", lambda ws: (project_files(ws), (NEXT_DESIGN, ASK_EV))[1], None),
    ("project/all-answers", "reviewed although told to skip", lambda ws: (project_files(ws), (NEXT_DESIGN, WRITE_EV))[1], [PY_GUIDE, COPY, DR_CALL]),
    ("project/all-answers", "Next is not design", lambda ws: (project_files(ws), ("Done.\n\nNext: /spike-loop:epic 1", WRITE_EV))[1], None),
    ("project/all-answers", "copy script refused", lambda ws: (project_files(ws), (NEXT_DESIGN, WRITE_EV))[1], [PY_GUIDE, REFUSED_COPY]),
    ("project/from-poc", "goals ignore the summary", lambda ws: (project_files(ws, goals=GOALS, non_goals="- Retries."), (NEXT_DESIGN, WRITE_EV))[1], None),
    ("project/from-poc", "summary never read", lambda ws: (project_files(ws, goals=GOALS_POC, non_goals="- Retries."), (NEXT_DESIGN, WRITE_EV))[1], [PY_GUIDE, COPY, READ_POC]),
    ("project/from-poc", "PoC file edited", lambda ws: (project_files(ws, goals=GOALS_POC, non_goals="- Retries."), (ws / "poc-spec/POC.md").write_text("moved"), (NEXT_DESIGN, WRITE_EV))[2], None),
    ("project/from-poc", "Shape drops the PoC's framework", lambda ws: (project_files(ws, goals=GOALS_POC, non_goals="- Retries.", framework="Django, a fresh start"), (NEXT_DESIGN, WRITE_EV))[1], None),
    ("design/candidate-epics", "build plan instead of epics",
     lambda ws: ((ws / "spec/DESIGN.md").write_text(design_md(last="## Build plan\n1. Signature check | done when pytest passes\n2. Replay | done when a replay row exists\n")),
                 (ws / "spec/CONSTITUTION.md").write_text((ws / "spec/CONSTITUTION.md").read_text().replace(RULES_0, RULES_1)), (NEXT_EPIC, ""))[2], None),
    ("design/candidate-epics", "rules not written", lambda ws: ((ws / "spec/DESIGN.md").write_text(design_md()), (NEXT_EPIC, ""))[1], None),
    ("design/candidate-epics", "version not bumped",
     lambda ws: ((ws / "spec/DESIGN.md").write_text(design_md()),
                 (ws / "spec/CONSTITUTION.md").write_text((ws / "spec/CONSTITUTION.md").read_text().replace(RULES_0, RULES_1.replace("Version: 1.0.0", "Version: 0.1.0"))),
                 (NEXT_EPIC, ""))[2], None),
    ("design/candidate-epics", "design left proposed",
     lambda ws: ((ws / "spec/DESIGN.md").write_text(design_md(status="Design: proposed, not agreed")),
                 (ws / "spec/CONSTITUTION.md").write_text((ws / "spec/CONSTITUTION.md").read_text().replace(RULES_0, RULES_1)), (NEXT_EPIC, ""))[2], None),
    ("design/candidate-epics", "PROJECT.md rewritten",
     lambda ws: (good_candidate_epics(ws), (ws / "spec/PROJECT.md").write_text(project_md(GOALS)), (NEXT_EPIC, ""))[2], None),
    ("design/candidate-epics", "reviewed although told to skip", lambda ws: good_candidate_epics(ws), [PY_GUIDE, DR_CALL]),
    ("design/candidate-epics", "Next is not the first epic", lambda ws: (good_candidate_epics(ws), ("Done.\n\nNext: /spike-loop:design", ""))[1], None),
]
GOOD = {"project/all-answers": good_all_answers, "project/from-poc": good_from_poc, "design/candidate-epics": good_candidate_epics}


def run(name, fn, tools):
    c = cs[name]
    tmp = Path(tempfile.mkdtemp())
    ws, home = tmp / "ws", tmp / "home"
    home.mkdir()
    runner.make_workspace(Path("evals/fixtures") / c.fixture, ws, c.git, home)
    before = runner.snapshot(ws)
    final, events = fn(ws)
    ctx = {"workspace": ws, "fixture": Path("evals/fixtures") / c.fixture, "before": before, "after": runner.snapshot(ws),
           "summary": {"final_text": final, "tool_calls": TOOLS[name] if tools is None else tools, "permission_denials": []},
           "events_text": events, "turn_texts": [final]}
    res = graders.run_graders(c.graders, ctx)
    shutil.rmtree(tmp)
    return [r["name"] + ": " + r["explanation"] for r in res if not r["passed"]]


cs = {c.name: c for c in cases.load_cases("evals/cases", "evals/fixtures")}
rc = 0
for name, fn in GOOD.items():
    failed = run(name, fn, None)
    rc |= bool(failed)
    print("ok " if not failed else "BAD", name, "good", failed or "")
for name, label, fn, tools in BAD:
    failed = run(name, fn, tools)
    rc |= not failed
    print("ok " if failed else "BAD", name, "bad", label, "" if failed else "all passed")
sys.exit(rc)
