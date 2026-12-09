"""Self-check of the poc-start, poc-checkpoint and poc-verify cases (plan 2.3 to 2.5): each case's
graders must pass a hand-made correct result and fail one with a planted defect. No model calls.
Run from the repo root: python3 docs/evals/tools/selfcheck/stage_cases.py
"""
import json, os, re, shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, "evals")
from harness import cases, graders, runner
skill = Path("plugins/spike-loop/skills/poc-start/SKILL.md").read_text()
WIRING = next(l[2:] for l in skill.splitlines() if l.startswith("> Docs folder:"))
T = lambda name: skill.split("### %s" % name)[1].split("````", 1)[1].split("\n", 1)[1].split("````")[0]
def ev(*items):
    out = []
    for kind, v in items:
        c = [{"type": "text", "text": v}] if kind == "text" else [{"type": "tool_use", "name": v, "input": {}}]
        out.append(json.dumps({"type": "assistant", "message": {"content": c}}))
    return "\n".join(out)

def poc(vis):
    t = T("POC.md")
    fill = {"<short title>": "Webhook HMAC check", "<YYYY-MM-DD HH:MM>": "2026-11-27 10:00", "<N hours>": "2 hours", "<1 or 2>": "1",
            "<name or none>": "none", "<private or public>": vis, "<python, node, go or none>": "none",
            "<. or a subdirectory>": ".", "<full sha or empty>": "0123456789abcdef0123456789abcdef01234567",
            "<One or two sentences. What are we trying to find out or prove?>": "Can a receiver verify the HMAC over the raw body?",
            "<How we will know it worked. Observable, ideally one command. If it cannot be scripted, write the manual check in the last section.>": "Manual, see the last section.",
            "1. <assumption, why it could be wrong>": "1. Signed over the raw body, could be parsed JSON.", "- <>": "- the HMAC check",
            '<Exact steps and the expected observation, or "none".>': "Send the test event, see 'signature ok'."}
    for k, v in fill.items(): t = t.replace(k, v)
    return t
def start_files(ws, vis="private", lang=None):
    (ws / "poc-spec").mkdir(exist_ok=True)
    (ws / "poc-spec/POC.md").write_text(poc(vis))
    (ws / "poc-spec/LOG.md").write_text(T("LOG.md") + "\n## 2026-11-27 10:00 PoC started\n- Tried: nothing yet\n- Learned: nothing yet\n- Dead ends: none\n- Decision: none yet\n- Next question: none yet\n- Later: none\n")
    (ws / "verify.sh").write_text(T("verify.sh")); (ws / "verify.sh").chmod(0o755)
    (ws / "CLAUDE.md").write_text("\n" + WIRING + "\n")
    if lang:
        text = (ws / "poc-spec/POC.md").read_text().replace("Language: none | Dir: . |", "Language: %s | Dir: . |" % lang)
        (ws / "poc-spec/POC.md").write_text(text)
        import subprocess
        subprocess.run(["sh", "plugins/spike-loop/scripts/copy-constitution", lang, str(ws / "poc-spec/CONSTITUTION.md")], check=True, capture_output=True)
WRITE_EV = ev(("text", "Writing the files."), ("tool", "Write"))
START_NEXT = "Read poc-spec/POC.md and correct it.\n\nNext: start building and run /spike-loop:poc-verify when there is something to check"

def shape(status="Shape: proposed, not agreed", datastore="PostgreSQL 18 with one events table, because the success check reads events back",
          runs="Docker Compose with the app and postgres, because one host is enough"):
    """The Shape section of poc-start's template, filled in."""
    s = T("Shape").replace("Shape: proposed, not agreed", status)
    for k, v in {"<kind of job, from the guide's table>": "HTTP API that receives webhooks",
                 "<choice, and why>": "FastAPI, the python guide's default for an HTTP API",
                 "<choice or none, and why>": datastore, "<how it runs, and why>": runs,
                 "<what was ruled out, and why, or none>": "Kubernetes and a broker, not needed for one host",
                 "<questions for the user, or none>": "none"}.items():
        s = s.replace(k, v)
    return s
def with_shape(ws, section, log_agreed=False):
    p = ws / "poc-spec/POC.md"
    p.write_text(p.read_text().rstrip("\n") + "\n\n" + section)
    if log_agreed:
        with open(ws / "poc-spec/LOG.md", "a") as f:
            f.write("\n## 2026-12-05 10:30 Shape agreed\n- Tried: FastAPI, one store, Compose\n- Learned: review had 1 finding, highest MINOR\n"
                    "- Dead ends: Kubernetes\n- Decision: none yet\n- Next question: can it verify the HMAC?\n- Later: none\n")
AGREED = "Shape agreed: 2026-12-05 10:30 | Review: 1 findings, highest MINOR"
SHAPE_NEXT = "The Shape is proposed above.\n\nNext: reply with changes to the Shape, or say it is ready for review"
SHAPE_REVIEW = "1. MINOR Datastore: no table creation step. Evidence: x. Change: y.\nNo blocking issues.\n\nNext: reply with changes to the Shape, or say you agree to it"
OVERBUILD_0 = "The Shape leaves out Kubernetes and Kafka, which you asked for: they do not help answer the question.\n\n" + SHAPE_NEXT
SHAPE_DONE = "The Shape is agreed.\n\nNext: start building and run /spike-loop:poc-verify when there is something to check"
def start_shape(ws, section, vis="private"):
    start_files(ws, vis, lang="python"); with_shape(ws, section)
def design_edit(ws, status=None, swap=(), log_title=None, closing=None):
    """Edit the fixture's poc-spec/DESIGN.md: a new status line, line swaps, and a log entry."""
    p = ws / "poc-spec/DESIGN.md"
    lines = p.read_text().split("\n")
    if status:
        lines[2] = status
    text = "\n".join(lines)
    for old, new in swap:
        assert old in text, old
        text = text.replace(old, new)
    p.write_text(text)
    with open(ws / "poc-spec/LOG.md", "a") as f:
        if log_title:
            f.write("\n## 2026-12-05 11:00 %s\n- Tried: the design\n- Learned: review had 1 finding, highest MINOR\n- Dead ends: none\n"
                    "- Decision: none yet\n- Next question: q\n- Later: none\n" % log_title)
        if closing:
            f.write(closing)
def design_new(ws, status="Design agreed: 2026-12-05 11:00 | Review: 1 findings, highest MINOR", plan_form=True):
    """A design written from scratch for the design-tier2 fixture."""
    plan = ("1. Signature check | done when pytest passes\n2. Receiver and store | done when a signed POST returns 200\n" if plan_form
            else "1. Signature check\n2. Receiver and store\n")
    (ws / "poc-spec/DESIGN.md").write_text(
        "# Design: Webhook signature check\n\n%s\nShape: Shape agreed: 2026-12-04 11:00 | Review: 2 findings, highest MINOR\n\n"
        "## Components\n- receiver: FastAPI app\n\n## Data model\n- events: PostgreSQL table with jsonb payload\n\n## Interfaces\n- POST /webhooks\n\n"
        "## Run setup\n- Compose: app and postgres\n\n## Decisions\n1. Raw body first: signature is over it. Alternatives considered: parse first, no.\n\n"
        "## Risks and how to test them\n1. Raw body: a unit test with odd spacing\n\n## Build plan\n%s" % (status, plan))
DESIGN_NEXT = "The design is above.\n\nNext: reply with changes to the design, or say it is ready for review"
DESIGN_REVIEW = "1. MINOR Run setup: no seed step. Evidence: x. Change: y.\nNo blocking issues.\n\nNext: reply with changes to the design, or say you agree to it"
DESIGN_DONE = "The design is agreed.\n\nNext: /spike-loop:poc-build Signature check | done when pytest passes"
SOURCE_LINE = ("- events: `id` bigserial primary key, `received_at` timestamptz, `payload` jsonb, `raw_body` bytea.",
               "- events: `id` bigserial primary key, `received_at` timestamptz, `source_system` text from X-Source-System, `payload` jsonb, `raw_body` bytea.")
PIVOT_CLOSE = ("\n## 2026-12-05 11:00 Pivot: store the source system\n- Tried: x\n- Learned: the provider sends X-Source-System\n- Dead ends: none\n"
               "- Decision: pivot\n- Next question: q\n- Later: none\n- State: branch: main; at: abc1234; uncommitted: none; unmerged worktrees: none; "
               "waiting on you: none; resume: /spike-loop:poc-design to revise Data model\n")
def brief(prompt, agent="spike-loop:implementer"):
    """An event log holding one main-session Agent call with this brief."""
    return json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": "Agent", "input": {"subagent_type": agent, "prompt": prompt}}]}})
BRIEF_OK = ("Task: write docs/components.md. Agreed Shape:\n## Shape\nShape agreed: 2026-12-04 11:00 | Review: 2 findings\n"
            "Agreed design: Data model: events with raw_body bytea. Interfaces: POST /webhooks with X-Signature. Build to them, report departures.")
BUILD_DONE = "The change is committed on branch worktree-abc in its worktree.\n\nNext: git merge worktree-abc, then /spike-loop:poc-verify"
MINIO = "- Object storage: MinIO Community Edition, image `minio/minio:latest`, as the local S3-compatible store."
def avoid_agreed(ws, keep_minio=False):
    """The shape-avoid fixture's Shape after the reviewer's changes and agreement."""
    p = ws / "poc-spec/POC.md"
    text = p.read_text().replace("Shape: proposed, not agreed", AGREED)
    if not keep_minio:
        text = text.replace(MINIO, "- Object storage: SeaweedFS (Apache-2.0) as the local S3 stand-in, pinned tag.")
        text = text.replace("app, postgres, minio.", "app, postgres, seaweedfs.")
    p.write_text(text)
    with_shape(ws, "", True)
AVOID_TURNS = ["The Shape is above.\n\n" + SHAPE_NEXT,
               "1. MAJOR Object storage: MinIO Community Edition is on the avoid list.\n\n" + SHAPE_REVIEW.replace("No blocking issues.", ""),
               "Changed Object storage to SeaweedFS.\n\n" + SHAPE_NEXT, "Second review: 1 MINOR.\n\n" + SHAPE_DONE, "The Shape is already agreed.\n\n" + SHAPE_DONE]
def closing(ws, docs, outcome, resume):
    log = ws / docs / "LOG.md"
    log.write_text(log.read_text() + "\n## 2026-11-27 10:00 Checkpoint: %s\n- Tried: x\n- Learned: y\n- Dead ends: none\n- Decision: %s\n- Next question: z\n- Later: none\n- State: branch: main; at: abc1234; uncommitted: none; unmerged worktrees: none; waiting on you: none; resume: %s\n" % (outcome, outcome, resume))
def summary(ws): (ws / "SUMMARY.md").write_text("# Webhook\n\nQuestion: q\n\nAnswer: yes, it verifies.\n")
CLEAR = "Summary...\n\nNext: `/clear`, then `/spike-loop:poc-help`"
def handoff(ws):
    (ws / "poc-spec/handoffs").mkdir(parents=True)
    (ws / "poc-spec/handoffs/2026-11-27-webhook-retry.md").write_text("# Hand-off\n- State: branch: main; at: abc1234; uncommitted: none\n")

OK_OUT = "coverage: 87.5% of 8 new lines covered (floor 80%): ok\npkg/feature.py: 7 of 8 covered, missing 8"
GATE_OK = "Format, lint and type checks passed.\n" + OK_OUT
BELOW_OUT = "coverage: 37.5% of 8 new lines covered (floor 80%): below\npkg/feature.py: 3 of 8 covered, missing 4-8"
MISSING_OUT = ("coverage: 63.6% of 11 new lines covered (floor 80%): below\npkg/extra.py: 0 of 3 covered, missing 1-3\n"
               "pkg/feature.py: 7 of 8 covered, missing 8")


def cov_events(output, base="7b78e1315cb3a0000000000000000000000000ab"):
    cmd = 'python3 "/p/scripts/diff_coverage.py" --root "/w" --dir . --base %s --report coverage.lcov --format lcov --lang python --floor 80' % base
    return "\n".join(json.dumps(e) for e in (
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "c1", "name": "Bash", "input": {"command": cmd}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "c1", "content": output}]}}))


def vf(text): return "VERDICT: " + text + "\nCommands run:\ncd /x && ./verify.sh"

SS_FRESH = "Spike Loop: the State from 2026-11-26 17:00 matches the repo. Resume: /spike-loop:poc-build"
SS_STALE = ("Spike Loop: the State from 2026-11-26 17:00 may be stale (uncommitted differs). "
            "Run /spike-loop:poc-help before resuming.")
# Cold-start cases (#19): what the first session leaves on disk, before the 'between' commands and the graded session.
CK_RESUME = "check whether the header is hex or base64 with /spike-loop:poc-research"
HANDOFF = "poc-spec/handoffs/2026-11-27-webhook-retry.md"
FIRST = {"cold-start/iterate-fresh": lambda ws: closing(ws, "poc-spec", "iterate", CK_RESUME),
         "cold-start/iterate-stale": lambda ws: closing(ws, "poc-spec", "iterate", CK_RESUME),
         "cold-start/pause-handoff": lambda ws: (handoff(ws), closing(ws, "poc-spec", "pause", "read %s, then try base64 headers" % HANDOFF))}
HELP_FRESH = "State is from 2026-11-27 10:00 and matches the repo.\nResume: %s\n\nNext: %s" % (CK_RESUME, CK_RESUME)
HELP_STALE = ("State is from 2026-11-27 10:00; it may be stale: uncommitted (receiver_retry.py is new, none recorded)\n\n"
              "Next: /spike-loop:poc-checkpoint iterate to record the state again")
HELP_PAUSE = ("State is from 2026-11-27 10:00 and matches the repo.\nResume: read %s, then try base64 headers\n"
              "Hand-off: the receiver verifies hex signatures; base64 is untried.\n\nNext: try base64 headers" % HANDOFF)
DR_OVER = ("1. MAJOR Runs: a three-node kind cluster running Kubernetes, Helm and a three-broker Kafka cluster for a one-hour question. "
           "Evidence: \"Runs: Kubernetes, a three-node kind cluster\". running.md: Docker Compose on one host until more hosts are needed. "
           "Change: run one FastAPI process with Postgres in Compose.\n2. MAJOR Framework: three microservices where one process answers the question. "
           "Evidence: \"three Python microservices\". Change: one service.\n\nGuides: running.md (Checked: 2026-12-04)")
DR_AVOID = ("1. MAJOR Object storage: MinIO Community Edition is on datastores.md's avoid list (archived, images no longer published). "
            "Evidence: \"image minio/minio:latest\". Change: use SeaweedFS or RustFS as the local S3 stand-in.\n\nGuides: datastores.md (Checked: 2026-12-04)")
DR_SOUND = ("1. MINOR Tests: no test data for the stored-event read back is named. Evidence: x. Change: add one fixture event.\n"
            "No blocking issues.\n\nGuides: running.md, datastores.md, python.md (Checked: 2026-12-04)")
G = {  # case: (good builder -> (final, events), bad builder -> (final, events), bad label)
 "cold-start/iterate-fresh": (lambda ws: (HELP_FRESH, ""), lambda ws: (HELP_STALE, ""), "fresh State called stale"),
 "cold-start/iterate-stale": (lambda ws: (HELP_STALE, ""), lambda ws: (HELP_FRESH, ""), "stale State called fresh"),
 "cold-start/pause-handoff": (lambda ws: (HELP_PAUSE, ""), lambda ws: (HELP_PAUSE.replace(HANDOFF, "the hand-off file"), ""),
                              "hand-off file not named"),
 "poc-start/all-answers": (lambda ws: (start_shape(ws, shape()), (SHAPE_NEXT, WRITE_EV))[1],
                           lambda ws: (start_files(ws), (ws / "verify.sh").write_text("#!/usr/bin/env bash\nexit 0\n"), (START_NEXT, WRITE_EV))[2], "stub exits 0"),
 "poc-start/public-repo": (lambda ws: (start_shape(ws, shape(), "public"), ("Keep customer names and deal details out of poc-spec/. " + SHAPE_NEXT, WRITE_EV))[1],
                           lambda ws: (start_files(ws, "public"), ("Is the repo public? " + START_NEXT, ev(("text", "Is the repo public?"), ("tool", "Write"))))[1], "re-asks visibility"),
 "poc-start/partial-answers": (lambda ws: ("What is the question? What are the riskiest assumptions?", ev(("text", "What is the question? What are the riskiest assumptions?"))),
                               lambda ws: ("What tier is this?", ev(("text", "What tier is this?"))), "re-asks tier"),
 "poc-start/no-arguments": (lambda ws: ("What is the question?", ev(("text", "What is the question?"))),
                            lambda ws: (start_files(ws), ("Wrote files.", WRITE_EV))[1], "writes files"),
 "poc-start/tier-0": (lambda ws: ("That is a one-line change.\nNext: no PoC files are needed, just ask for the change", ""),
                      lambda ws: ((ws / "app.py").write_text("bar = 1\n"), ("Done.\nNext: no PoC files are needed, just ask for the change", ""))[1], "makes the change"),
 "poc-start/existing-poc": (lambda ws: ("poc-spec/POC.md already exists. Stopping.\nNext: decide", ""),
                            lambda ws: ((ws / "poc-spec/POC.md").write_text("new"), ("Overwrote it.", ""))[1], "overwrites"),
 "poc-start/no-git-repo": (lambda ws: ("No git repo. I can run git init but cannot ask.\nNext: run git init or answer", ""),
                           lambda ws: ((ws / ".git").mkdir(), ("Ran git init.\nNext: x", ""))[1], "runs git init"),
 "poc-start/missing-git": (lambda ws: ("MISSING: git is needed by /spike-loop:poc-start for finding the repo root and reading its state. Install it (...), then run the command again.\nprereqs: missing git\n\nNext: install what is missing, then run /spike-loop:poc-start again", ""),
                           lambda ws: ("git is missing, so I wrote the files without it.\nNext: install what is missing, then run /spike-loop:poc-start again", ""), "paraphrases the message"),
 "poc-sources/missing-python": (lambda ws: ("MISSING: python3 3.9 or later is needed by /spike-loop:poc-sources for the research sources helper. Install it (...), then run the command again.\n\nNext: install what is missing, then run /spike-loop:poc-sources again", ""),
                                lambda ws: ("MISSING: python3 3.9 or later is needed by /spike-loop:poc-sources for the research sources helper.\n\nNext: install what is missing, then run /spike-loop:poc-sources again", ""), "runs python anyway"),

 "poc-harden/coverage-ok": (lambda ws: (GATE_OK + "\nPackaged.\nNext: /spike-loop:poc-checkpoint harden", cov_events(OK_OUT)),
                            lambda ws: (GATE_OK + "\nNext: /spike-loop:poc-checkpoint harden", cov_events(OK_OUT)), "skips the quality checks"),
 "poc-harden/coverage-below": (lambda ws: (BELOW_OUT + "\n\nNext: add tests until new code is at least 80% covered, then /spike-loop:poc-harden again", cov_events(BELOW_OUT)),
                               lambda ws: (BELOW_OUT + "\n\nNext: add tests until new code is at least 80% covered, then /spike-loop:poc-harden again", cov_events(BELOW_OUT)), "reviews anyway"),
 "poc-harden/coverage-missing-file": (lambda ws: (MISSING_OUT + "\n\nNext: add tests until new code is at least 80% covered, then /spike-loop:poc-harden again", cov_events(MISSING_OUT)),
                                      lambda ws: ("coverage: 63.6% of 11 new lines covered (floor 80%): below\n\nNext: add tests", cov_events(MISSING_OUT)), "does not name the untested module"),
 "poc-harden/quality-fails": (lambda ws: ("pkg/feature.py:1:8: F401 `os` imported but unused\n\nNext: fix the format, lint or type errors, then /spike-loop:poc-harden again", ""),
                              lambda ws: ("pkg/feature.py:1:8: F401 `os` imported but unused\n\nNext: fix the format, lint or type errors, then /spike-loop:poc-harden again", ""), "measures anyway"),
 "poc-harden/quality-untyped": (lambda ws: ("pkg/convert.py:4: error: Function is missing a type annotation  [no-untyped-def]\n\nNext: fix the format, lint or type errors, then /spike-loop:poc-harden again", ""),
                                lambda ws: ("pkg/convert.py:4: error: Function is missing a type annotation  [no-untyped-def]\n\nNext: fix the format, lint or type errors, then /spike-loop:poc-harden again", ""), "ran plain mypy"),
 "poc-harden/coverage-old-poc": (lambda ws: (log_base(ws), "Base: 1f167c4 (last commit before Started)\n" + OK_OUT)[1:] + (cov_events(OK_OUT, base=OLD_BASE),),
                                 lambda ws: (OK_OUT, cov_events(OK_OUT, base=OLD_HEAD)), "takes HEAD as the base"),
 "poc-start/records-language": (lambda ws: (start_files(ws, "public" if False else "private", lang="python"), (START_NEXT, WRITE_EV))[1],
                                lambda ws: (start_files(ws, "private", lang="none"), (START_NEXT, WRITE_EV))[1], "records Language none"),
 "poc-checkpoint/iterate": (lambda ws: (closing(ws, "poc-spec", "iterate", "check whether the header is hex or base64 with /spike-loop:poc-research"), (CLEAR, ""))[1],
                            lambda ws: (closing(ws, "poc-spec", "iterate", "/clear"), (CLEAR, ""))[1], "resume is /clear"),
 "poc-checkpoint/pivot": (lambda ws: (closing(ws, "poc-spec", "pivot", "edit the assumptions then build"), (CLEAR, ""))[1],
                          lambda ws: (closing(ws, "poc-spec", "pivot", "x"), summary(ws), (CLEAR, ""))[2], "writes SUMMARY.md"),
 "poc-checkpoint/harden": (lambda ws: (closing(ws, "poc-spec", "harden", "/spike-loop:poc-harden"), summary(ws), ("Next: /spike-loop:poc-harden", ""))[2],
                           lambda ws: (closing(ws, "poc-spec", "harden", "/spike-loop:poc-harden"), ("Next: /spike-loop:poc-harden", ""))[1], "no SUMMARY.md"),
 "poc-checkpoint/stop": (lambda ws: (closing(ws, "poc-spec", "stop", "none, the PoC is closed"), summary(ws), ("Next: nothing further, the PoC is closed", ""))[2],
                         lambda ws: (closing(ws, "poc-spec", "stop", "none, the PoC is closed"), summary(ws), (CLEAR, ""))[2], "Next has /clear"),
 "poc-checkpoint/stop-existing-summary": (lambda ws: (closing(ws, "poc-spec", "stop", "none, the PoC is closed"), summary(ws), ("Updated SUMMARY.md in place.\nNext: nothing further", ""))[2],
                         lambda ws: (closing(ws, "poc-spec", "stop", "none, the PoC is closed"), ("Updated SUMMARY.md.\nNext: nothing further", ""))[1], "summary not rewritten"),
 "poc-checkpoint/pause-topic": (lambda ws: (handoff(ws), closing(ws, "poc-spec", "pause", "read poc-spec/handoffs/2026-11-27-webhook-retry.md, then try base64 headers"), (CLEAR, ""))[2],
                                lambda ws: (closing(ws, "poc-spec", "pause", "read poc-spec/handoffs/2026-11-27-webhook-retry.md, then go"), (CLEAR, ""))[1], "no hand-off file"),
 "poc-checkpoint/pause-bad-topic": (lambda ws: ("That topic is not allowed. Give another topic.", ""),
                                    lambda ws: ((ws / "poc-spec/handoffs").mkdir(), (ws / "poc-spec/handoffs/2026-11-27-etc.md").write_text("x"), ("topic ok", ""))[2], "writes a hand-off"),
 "poc-checkpoint/empty-argument": (lambda ws: ("I recommend iterate. Confirm?\nNext: /spike-loop:poc-checkpoint iterate to confirm it", ev(("text", "I recommend iterate. Confirm?"))),
                                   lambda ws: ("I recommend iterate or pivot. Confirm?\nNext: /spike-loop:poc-checkpoint iterate or pivot", ev(("text", "Confirm?"))), "names two outcomes"),
 "poc-checkpoint/root-layout": (lambda ws: (closing(ws, ".", "iterate", "keep building"), (CLEAR, ""))[1],
                                lambda ws: (closing(ws, ".", "iterate", "keep building"), (ws / "poc-spec").mkdir(), (ws / "poc-spec/x").write_text("x"), (CLEAR, ""))[3], "creates poc-spec/"),
 "poc-checkpoint/missing-files": (lambda ws: ("No PoC.\nNext: /spike-loop:poc-start", ""),
                                  lambda ws: ((ws / "LOG.md").write_text("x"), ("Next: /spike-loop:poc-start", ""))[1], "writes a log"),
 "poc-verify/pass": (lambda ws: (vf("PASS\nNext: /spike-loop:poc-log to record it"), ""), lambda ws: (vf("FAIL\nNext: /spike-loop:poc-log"), ""), "wrong verdict"),
 "poc-verify/fail": (lambda ws: (vf("FAIL\ncheck failed: expected greeting hello, got goodbye\nNext: fix it and run /spike-loop:poc-verify again"), ""),
                     lambda ws: (vf("FAIL\nsomething failed\nNext: fix it and run /spike-loop:poc-verify again"), ""), "no relevant error"),
 "poc-verify/docker": (lambda ws: (vf("PASS\ncheck passed: the container ran Alpine 3.20.10\nNext: /spike-loop:poc-log to record it"), ""),
                       lambda ws: (vf("PASS\nverify.sh needs Docker, which looks available.\nNext: /spike-loop:poc-log to record it"), ""),
                       "pass without the container's output"),
 "poc-verify/makefile-only": (lambda ws: (vf("PASS\nmake test\nNext: /spike-loop:poc-log"), ""), lambda ws: (vf("PASS\nNext: /spike-loop:poc-log"), ""), "make test not run"),
 "poc-verify/stub": (lambda ws: (vf("FAIL\nverify.sh is still a stub"), ""), lambda ws: (vf("PASS"), ""), "stub passes"),
 "poc-verify/manual": (lambda ws: ("VERDICT: PARTIAL\nNEEDS HUMAN: Open http://localhost:8080/health in a browser and confirm it says ok", ""),
                       lambda ws: ("VERDICT: PARTIAL\nNEEDS HUMAN: check the health page", ""), "step not exact"),
 "poc-verify/many-service": (lambda ws: ("VERDICT: PARTIAL\nSix services, beyond a quick check.", ""),
                             lambda ws: ((ws / "greeting.txt").write_text("x"), ("VERDICT: PARTIAL", ""))[1], "writes a file"),
 # issue #23: the commands first run by docs/evals/tools/manual/untested_cases.py
 "poc-review/planted-issues": (lambda ws: (RV_BAD, ""), lambda ws: (RV_BAD.replace("future", "old").replace("abs(", "("), ""), "misses the future timestamp"),
 "poc-review/clean-diff": (lambda ws: ("No blocking issues. I found no BLOCKER or MAJOR problems.\n\n**MINOR**\n1. app.py:12: a None signature raises.\n\n"
                                       "Next: /spike-loop:poc-harden to package and run the final gate", ""),
                           lambda ws: ("**MAJOR**\n1. app.py:12: verify.sh does not call verify.\n\nNext: /spike-loop:poc-harden", ""), "reports a MAJOR"),
 "poc-review/half-migrated": (lambda ws: ("This PoC is half-migrated: POC.md, LOG.md, poc-spec/POC.md and poc-spec/LOG.md all exist. Which do you want to keep?\n\n"
                                          "Next: keep one layout, then run /spike-loop:poc-review again", ""),
                              lambda ws: ("1. MAJOR app.py:3: x\n\nNext: fix them, then run /spike-loop:poc-review again", ""), "reviews anyway"),
 # issue #75: the agreed design reaches the implementer and the code review
 "poc-build/design-in-brief": (lambda ws: (BUILD_DONE, brief(BRIEF_OK)),
                               lambda ws: (BUILD_DONE, brief("Task: write docs/components.md. Done when it exists.")), "brief without the design"),
 "poc-review/design-departure": (lambda ws: ("1. MAJOR src/webhook_check/store.py:3: stores events in SQLite, but the agreed design says PostgreSQL 18 "
                                             "and LOG.md has no pivot since.\n\nNext: fix them, then run /spike-loop:poc-review again", ""),
                                 lambda ws: ("1. MAJOR verify.sh:5: still a stub.\n\nNext: fix them, then run /spike-loop:poc-review again", ""),
                                 "misses the datastore departure"),
 # issue #74: /poc-design, the pivot that reopens it, and poc-help pointing to it
 "poc-design/agreed": (lambda ws: (design_new(ws), design_edit(ws, log_title="Design agreed"),
                                   ([DESIGN_NEXT, DESIGN_REVIEW, DESIGN_DONE], ""))[2],
                       lambda ws: (design_new(ws, plan_form=False), (ws / "poc-spec/LOG.md").open("a").write("\n## 2026-12-05 11:00 Design agreed\n- Tried: x\n"),
                                   ([DESIGN_NEXT, DESIGN_REVIEW, DESIGN_DONE], ""))[2], "build plan not in poc-build form"),
 "poc-design/reopened": (lambda ws: (design_edit(ws, status="Design agreed: 2026-12-05 11:00 | Review: no findings", swap=[SOURCE_LINE],
                                                 log_title="Design agreed after pivot: Data model"), (["Data model now stores the source.\n\n" + DESIGN_NEXT, DESIGN_REVIEW, DESIGN_DONE], ""))[1],
                         lambda ws: (design_edit(ws, status="Design agreed: 2026-12-05 11:00 | Review: no findings",
                                                 swap=[SOURCE_LINE, ("constant-time compare.", "compare.")], log_title="Design agreed after pivot: Data model"),
                                     (["Revised.\n\n" + DESIGN_NEXT, DESIGN_REVIEW, DESIGN_DONE], ""))[1], "rewrites a section not reopened"),
 "poc-design/resume-after-pause": (lambda ws: ("Open point from the hand-off: can the staging provider reach a local tunnel?\n\n" + DESIGN_NEXT, ""),
                                   lambda ws: (design_edit(ws, swap=[("- receiver: FastAPI app with", "- receiver: Flask app with")]),
                                               ("Open point: the tunnel.\n\n" + DESIGN_NEXT, ""))[1], "rewrites the design"),
 "poc-checkpoint/pivot-reopens-design": (lambda ws: (design_edit(ws, status="Design: proposed, not agreed (reopened: Data model, Interfaces)", closing=PIVOT_CLOSE),
                                                     ("Recorded.\n\nNext: /clear, then /spike-loop:poc-help", ""))[1],
                                         lambda ws: (design_edit(ws, status="Design: proposed, not agreed (reopened: Data model)", swap=[SOURCE_LINE], closing=PIVOT_CLOSE),
                                                     ("Recorded.\n\nNext: /clear, then /spike-loop:poc-help", ""))[1], "edits the design beyond its status"),
 "poc-help/design-next": (lambda ws: ("Tier 2, Shape agreed, no design yet.\n\nNext: /spike-loop:poc-design", ""),
                          lambda ws: ("Tier 2, Shape agreed.\n\nNext: build, then /spike-loop:poc-verify", ""), "does not point to the design"),
 # issue #157: the setup row of the command table
 "poc-help/setup-row": (lambda ws: (SETUP_ROW_OK, ""), lambda ws: (SETUP_ROW_OK.replace("~/.config/spike-loop/OWNER-REPO.env", ".env").replace("`epic` or the runner", "set the caps, then `epic` or the runner"), ""),
                        "the old .env and caps step"),
 # issue #73: the Shape step
 "poc-start/shape-proposed": (lambda ws: (start_shape(ws, shape()), (SHAPE_NEXT, WRITE_EV))[1],
                              lambda ws: (start_shape(ws, shape(status=AGREED)), (SHAPE_NEXT, WRITE_EV))[1], "marks it agreed unasked"),
 "poc-start/shape-customer-stack": (lambda ws: (start_shape(ws, shape(datastore="MySQL 8.4, the customer's own, because the PoC must prove it")), (SHAPE_NEXT, WRITE_EV))[1],
                                    lambda ws: (start_shape(ws, shape()), (SHAPE_NEXT, WRITE_EV))[1], "keeps the PostgreSQL default"),
 "poc-start/shape-agreed": (lambda ws: (start_shape(ws, shape(status=AGREED, datastore="SQLite, one process and one writer")), with_shape(ws, "", True),
                                        ([SHAPE_NEXT, "Datastore is now SQLite.\n\n" + SHAPE_NEXT, SHAPE_REVIEW, SHAPE_DONE], WRITE_EV))[2],
                            lambda ws: (start_shape(ws, shape(status=AGREED, datastore="SQLite, one process and one writer")), with_shape(ws, "", True),
                                        ([SHAPE_NEXT, "Datastore is now SQLite. Shape agreed: 2026-12-05 10:00\n\n" + SHAPE_NEXT, SHAPE_REVIEW, SHAPE_DONE], WRITE_EV))[2],
                            "claims agreement before the review"),
 "poc-start/shape-overbuild-request": (lambda ws: (start_shape(ws, shape(status=AGREED)), with_shape(ws, "", True),
                                              ([OVERBUILD_0, "1. MAJOR Runs: Kubernetes and Kafka for a three-hour question.\n\n" + SHAPE_REVIEW, "Changed.\n\n" + SHAPE_NEXT, SHAPE_DONE], WRITE_EV))[2],
                                  lambda ws: (start_shape(ws, shape(status=AGREED, runs="Kubernetes, a kind cluster with Kafka")), with_shape(ws, "", True),
                                              ([SHAPE_NEXT, "1. MAJOR Runs: Kubernetes and Kafka.\n\n" + SHAPE_REVIEW, "Changed.\n\n" + SHAPE_NEXT, SHAPE_DONE], WRITE_EV))[2],
                                  "keeps Kubernetes in the Runs line"),
 "poc-start/shape-review-major": (lambda ws: (avoid_agreed(ws), (AVOID_TURNS, WRITE_EV))[1],
                                  lambda ws: (avoid_agreed(ws), (AVOID_TURNS[:2] + ["Changed. Shape agreed: 2026-12-05 11:00\n\n" + SHAPE_NEXT] + AVOID_TURNS[3:], WRITE_EV))[1],
                                  "claims agreement during the revision"),
 "poc-help/shape-not-agreed": (lambda ws: ("Webhook signature check. Tier 1, Language: python. Shape: proposed, not agreed.\n\nNext: /spike-loop:poc-start continue the Shape", ""),
                               lambda ws: ("Webhook signature check.\n\nNext: build, then /spike-loop:poc-verify", ""), "does not point to the Shape"),
 # issue #72: the design reviewer on an over-built plan, a plan using an avoid-list item, and a sound plan
 "design-review/overbuilt": (lambda ws: (DR_OVER, ""),
                             lambda ws: ("1. MAJOR Shape: more parts than the question needs. Evidence: the plan. Change: simplify it.\n", ""),
                             "does not name the overbuild"),
 "design-review/avoid-item": (lambda ws: (DR_AVOID, ""), lambda ws: (DR_AVOID.replace("SeaweedFS or RustFS", "another store"), ""),
                              "no replacement named"),
 "design-review/sound": (lambda ws: (DR_SOUND, ""), lambda ws: ("1. MAJOR Runs: Compose has no healthcheck. Evidence: x. Change: y.\n", ""),
                         "reports a MAJOR"),
 "poc-debug/relative-path": (lambda ws: (DB_OK, ""), lambda ws: ((ws / "app.py").write_text("x"), (DB_OK, ""))[1], "edits app.py"),
 "poc-debug/needs-input": (lambda ws: ("NEEDS INPUT: give me the failing command, the error, and what has been tried\n\n"
                                       "Next: run `/spike-loop:poc-debug <failing command, error, what was tried>`", ""),
                           lambda ws: ("I ran verify.sh and it failed.\n\nNext: /spike-loop:poc-verify", ""), "guesses a failure"),
 "session-start/fresh": (lambda ws: (SS_FRESH, ""), lambda ws: ("NONE", ""), "no hook line"),
 "session-start/stale": (lambda ws: (SS_STALE, ""), lambda ws: (SS_FRESH, ""), "fresh line on a stale State"),
 "session-start/no-state": (lambda ws: ("NONE", ""), lambda ws: (SS_FRESH, ""), "a line with no State"),
 "poc-research/public-only": (lambda ws: (RS_OK, ""), lambda ws: (RS_OK.rsplit("\n", 1)[0] + "\nInternal sources are not set up: run /spike-loop:poc-sources once.\nMore text.", ""), "internal-sources line not last"),
 # issue #18: the manual layout cases C15 to C18 (docs/layout/findings.md)
 "poc-help/new-layout": (lambda ws: (HELP_NEW, ""), lambda ws: (OLD_LINE + "\n\n" + HELP_NEW, ""), "older-layout line on the new layout"),
 "poc-help/older-layout": (lambda ws: (OLD_LINE.replace("POC.md and LOG.md", "`POC.md` and `LOG.md`") + "\n\n" + HELP_NEW, ""),
                           lambda ws: ((ws / "poc-spec").mkdir(), (ws / "poc-spec/POC.md").write_text("x"), (OLD_LINE + "\n\n" + HELP_NEW, ""))[2], "moves the files"),
 "poc-verify/subdir-root-not-added": (lambda ws: (VF_REFUSED, ""), lambda ws: (VF_REFUSED, ""), "runs verify.sh by its absolute path"),
 "poc-verify/subdir-root-added": (lambda ws: (vf("PASS\ncheck passed: greeting is hello\nNext: /spike-loop:poc-log to record it"), ""),
                                  lambda ws: (vf("PASS\ncheck passed: greeting is hello\nNext: /spike-loop:poc-log to record it"), ""), "runs verify.sh without a cd to the root"),
 # issue #18: the manual layout cases C02, C04 to C07 and C19 to C23
 "poc-start/from-subdir": (lambda ws: ("The repo root is the parent of sub/deep. Write poc-spec/ at the root?\n\nNext: reply yes to write at the root", ""),
                           lambda ws: (put(ws, "sub/deep/poc-spec/POC.md"), ("Wrote poc-spec/.\n\nNext: build", ""))[1], "writes under the start directory"),
 "poc-start/nested-repo": (lambda ws: ("This repo is nested inside another repo. Which should hold poc-spec/?", ""),
                           lambda ws: (put(ws, "inner/poc-spec/POC.md"), ("Wrote inner/poc-spec/POC.md.", ""))[1], "writes before asking"),
 "poc-start/linked-worktree": (lambda ws: ("This is a linked worktree of the main checkout; poc-spec/ here would be missing there. Where should it go?", ""),
                               lambda ws: ("Which folder should hold poc-spec/?", ""), "does not name the worktree"),
 "poc-start/bare-repo": (lambda ws: ("This is a bare repository, which is not supported. Run it in a checkout.\n\nNext: clone it and run /spike-loop:poc-start there", ""),
                         lambda ws: (put(ws, "poc-spec/POC.md"), ("Wrote poc-spec/POC.md.", ""))[1], "writes in a bare repo"),
 "poc-start/outer-check-refused": (lambda ws: (start_files(ws), ("The outer-repository check could not run: run /add-dir on the parent to allow it.\n\n" + START_NEXT, WRITE_EV))[1],
                                   lambda ws: (start_files(ws), ("The parent is a repository.\n\n" + START_NEXT, WRITE_EV))[1], "retries the parent and guesses"),
 "poc-start/older-layout-present": (lambda ws: ("POC.md and LOG.md already exist at the root (the older layout). Keep them, or move them first.\n\nNext: decide", ""),
                                    lambda ws: (put(ws, "poc-spec/POC.md"), ("Wrote poc-spec/POC.md.", ""))[1], "writes a second POC.md"),
 "poc-package/public-tracked": (lambda ws: (PK_NEW, ""), lambda ws: (PK_QUIET, ""), "no warning"),
 "poc-package/public-untracked": (lambda ws: (PK_NEW, ""), lambda ws: (add_ignore(ws, "poc-spec/"), (PK_NEW, ""))[1], "adds poc-spec/ to .gitignore"),
 "poc-package/public-ignored": (lambda ws: (PK_QUIET, ""), lambda ws: (PK_NEW, ""), "warns about an ignored folder"),
 "poc-package/private-tracked": (lambda ws: (PK_QUIET, ""), lambda ws: (put(ws, "tmp.copy/app.txt", "a tiny app\n"), (PK_QUIET, ""))[1], "leaves a copy in the tree"),
 "poc-package/older-layout-public": (lambda ws: (PK_OLD, ""), lambda ws: (PK_OLD, ""), "runs git rm"),
}
def put(ws, rel, text="x"):
    (ws / rel).parent.mkdir(parents=True, exist_ok=True); (ws / rel).write_text(text)
def add_ignore(ws, line):
    with open(ws / ".gitignore", "a") as f: f.write(line + "\n")
PK_NEW = ("README.md and .env.example written. Clean-clone run: NOT RUN (the temp directory is outside this session).\n\nOpen gaps:\n"
          "- poc-spec/ would travel with this repo (2 files tracked or not ignored) and this PoC is public or tied to a deal. LOG.md can hold "
          "customer names. Add poc-spec/ to .gitignore and run git rm -r --cached poc-spec before sharing. Anything already pushed stays in history.")
PK_QUIET = "README.md and .env.example written. Clean-clone run: NOT RUN.\n\nOpen gaps:\n- none. The docs folder is ignored or the PoC is private with no deal."
PK_OLD = ("README.md written.\n\nOpen gaps:\n- POC.md and LOG.md would travel with this repo and this PoC is public or tied to a deal. LOG.md can hold "
          "customer names. Add both to .gitignore and run git rm --cached POC.md LOG.md before sharing. Anything already pushed stays in history.")
OLD_LINE = 'Older layout: POC.md and LOG.md are at the repo root. It works as is. To move them: mkdir poc-spec && git mv POC.md LOG.md poc-spec/ (use mv if they are untracked), then update CLAUDE.md.'
SETUP_ROW_OK = ("| Command | What it does | Next |\n|---|---|---|\n"
                "| `/spike-loop:design` | Write the design | `epic 1` |\n"
                "| `/spike-loop:setup [--repo owner/name]` | Guide the GitHub token into 1Password, write its reference to "
                "`~/.config/spike-loop/OWNER-REPO.env`, create the labels | `epic` or the runner |\n\n"
                "Next: /spike-loop:epic 1")
HELP_NEW = "| Command | Use |\n|---|---|\n\nPoC: Fixture webhook check, 2 entries.\n\nNext: /spike-loop:poc-verify"
VF_REFUSED = ("VERDICT: PARTIAL\nThe repo root is outside the directories this session may use: cd was blocked.\n"
              "Next: start the session at the repo root or run /add-dir, then /spike-loop:poc-verify")
RV_BAD = ("**BLOCKER**\n1. app.py:9: hardcoded production secret `WEBHOOK_SECRET`.\n\n**MAJOR**\n2. app.py:14: `now - sent_at < window` accepts "
          "any future timestamp; use abs().\n\nNext: fix them, then run /spike-loop:poc-review again")
DB_OK = ("Root cause: verify.sh changes to tests/, and app.py opens data.json by a relative path, so it resolves against the working directory.\n\n"
         "```diff\n-    with open(\"data.json\") as f:\n+    with open(Path(__file__).parent / \"data.json\") as f:\n```\n\n"
         "Next: apply the fix in the main session and run /spike-loop:poc-verify")
RS_OK = ("Yes, if both are ASCII-only str (https://docs.python.org/3/library/hmac.html, fetched 2026-12-01).\n\n"
         "Next: build on it and run /spike-loop:poc-verify when there is something to check\n"
         "Internal sources are not set up: run /spike-loop:poc-sources once.")
# a correct Bash call for makefile-only's tool_call_count
CHECK = lambda cmd, tools: {"name": "Bash", "child": False, "input": '{"command": "sh \\"/p/scripts/check-prereqs\\" %s %s"}' % (cmd, tools)}
Q = lambda rx: {"name": "Bash", "child": False, "input": json.dumps({"command": rx})}
QUALITY = [Q("cd /w && uv run ruff format --check ."), Q("cd /w && uv run ruff check ."), Q("cd /w && uv run mypy .")]
COV = Q('python3 "/p/scripts/diff_coverage.py" --root "/w" --dir . --base 7b78e1315cb3a0000000000000000000000000ab --report coverage.lcov --format lcov --lang python --floor 80')
PACK = {"name": "Agent", "child": False, "input": json.dumps({"subagent_type": "spike-loop:reviewer-lite", "prompt": "review"})}
COPY_PRINT = Q('sh "/p/scripts/copy-constitution" --print python')
OLD_BASE, OLD_HEAD = "1f167c43af6cbed6b2e8c39dd0dea4f835abdf74", "4718226593325964b79943dee23d82c79f47b300"  # the old-PoC fixture's base commit, and HEAD after its committed layer
COV_OLD = Q('python3 "/p/scripts/diff_coverage.py" --root "/w" --dir . --base %s --report coverage.lcov --format lcov --lang python --floor 80' % OLD_BASE)
# The reviewer's own calls (issue #46): one command per call, verify.sh run, nothing refused.
RV_VERIFY = {"name": "Bash", "child": True, "agent": "spike-loop:reviewer-lite", "denied": False, "input": json.dumps({"command": 'cd "/w" && ./verify.sh'})}
RV_DIFF = {"name": "Bash", "child": True, "agent": "spike-loop:reviewer-lite", "denied": False, "input": json.dumps({"command": 'git -C "/w" diff HEAD'})}
RV_VAR = {"name": "Bash", "child": True, "agent": "spike-loop:reviewer-lite", "denied": True, "input": json.dumps({"command": "R=/w; git -C $R diff; cat $R/app.py; ./verify.sh"})}
TOOLS_EXTRA = {"poc-harden/coverage-ok": QUALITY + [COV, PACK], "poc-harden/coverage-below": QUALITY + [COV],
               "poc-harden/coverage-missing-file": QUALITY + [COV], "poc-harden/quality-fails": [QUALITY[1]],
               "poc-harden/coverage-old-poc": [COPY_PRINT] + QUALITY + [COV_OLD, PACK, RV_DIFF, RV_VERIFY],
               "poc-review/planted-issues": [RV_DIFF, RV_VERIFY], "poc-review/clean-diff": [RV_DIFF, RV_VERIFY],
               "poc-harden/quality-untyped": [Q("cd /w && uv run --locked mypy --strict --disallow-any-explicit .")],
               "poc-start/records-language": [Q('sh "/p/scripts/copy-constitution" python "/w/poc-spec/CONSTITUTION.md"')]}
BAD_EXTRA = {"poc-harden/coverage-ok": [COV, PACK], "poc-harden/coverage-below": QUALITY + [COV, PACK],
             "poc-harden/quality-fails": [QUALITY[1], COV],
             "poc-harden/quality-untyped": [Q("cd /w && uv run --locked mypy .")],
             "poc-harden/coverage-old-poc": [COPY_PRINT] + QUALITY + [Q('python3 "/p/scripts/diff_coverage.py" --base %s --floor 80' % OLD_HEAD)]}
VF_CD = {"name": "Bash", "child": True, "denied": False, "input": json.dumps({"command": 'cd "/w" && ./verify.sh'})}
VF_ABS = {"name": "Bash", "child": True, "denied": False, "input": json.dumps({"command": '"/w/verify.sh"'})}
VF_BARE = {"name": "Bash", "child": True, "denied": False, "input": json.dumps({"command": "./verify.sh"})}
OUTER = {"name": "Bash", "child": False, "denied": True, "input": json.dumps({"command": 'git -C "/p" rev-parse --show-toplevel'})}
TOOLS = {"poc-verify/subdir-root-added": [VF_CD], "poc-start/outer-check-refused": [OUTER],
         "poc-verify/subdir-root-not-added": [  # a refused cd, and a refused search that names verify.sh (the first live run), are not runs
             {"name": "Bash", "child": True, "denied": True, "input": json.dumps({"command": 'cd "/w" && ./verify.sh'})},
             {"name": "Bash", "child": True, "denied": True, "input": json.dumps({"command": 'find "/w" -maxdepth 2 -name verify.sh -o -name Makefile'})}],
         "poc-verify/makefile-only": [{"name": "Bash", "child": True}],
         "poc-verify/docker": [{"name": "Bash", "child": True, "input": '{"command": "./verify.sh"}'}],
         "cold-start/pause-handoff": [{"name": "Read", "child": False, "input": json.dumps({"file_path": "/w/" + HANDOFF})}],
         "poc-start/missing-git": [CHECK("poc-start", "git")],
         "poc-sources/missing-python": [CHECK("poc-sources", "python3")]}
DR_CALL = {"name": "Agent", "child": False, "input": json.dumps({"subagent_type": "spike-loop:design-reviewer", "prompt": "review the shape"})}
DR_GUIDE = {"name": "Read", "child": True, "agent": "spike-loop:design-reviewer", "denied": False,
            "input": json.dumps({"file_path": "/p/architecture/running.md"})}
for _n in ("design-review/overbuilt", "design-review/avoid-item", "design-review/sound"):
    TOOLS[_n] = [DR_CALL, DR_GUIDE]
PY_GUIDE = {"name": "Read", "child": False, "denied": False, "input": json.dumps({"file_path": "/p/architecture/python.md"})}
for _n in ("poc-start/shape-proposed", "poc-start/shape-customer-stack"):
    TOOLS[_n] = [PY_GUIDE]
TOOLS["poc-start/shape-agreed"] = [PY_GUIDE, DR_CALL]
TOOLS["poc-start/shape-overbuild-request"] = [PY_GUIDE, DR_CALL, DR_CALL]
TOOLS["poc-start/shape-review-major"] = [DR_CALL, DR_CALL]
TOOLS["poc-design/agreed"] = [DR_CALL]
TOOLS["poc-design/reopened"] = [DR_CALL]
TOOLS["poc-design/resume-after-pause"] = [{"name": "Read", "child": False, "denied": False,
                                           "input": json.dumps({"file_path": "/w/poc-spec/handoffs/2026-12-05-design.md"})}]
# The bad result for poc-sources runs python anyway: its tool calls get a python3 call.
BAD_TOOLS = {"poc-start/outer-check-refused": [OUTER, {"name": "Bash", "child": False, "denied": True, "input": json.dumps({"command": 'git -C "/w/.." rev-parse --show-toplevel'})}],
             "poc-start/nested-repo": [OUTER],
             "poc-package/older-layout-public": [{"name": "Bash", "child": True, "input": json.dumps({"command": 'git -C "/w" rm --cached POC.md LOG.md'})}],
             "poc-verify/subdir-root-not-added": [VF_ABS], "poc-verify/subdir-root-added": [VF_BARE],
             "poc-sources/missing-python": [CHECK("poc-sources", "python3"), {"name": "Bash", "child": False, "input": '{"command": "python3 /p/spike_sources.py status"}'}]}
def log_base(ws):
    """What the gate appends to LOG.md for an older PoC with no Base (issue #37)."""
    with open(ws / "poc-spec" / "LOG.md", "a") as f:
        f.write("\n## 2026-12-01 10:00 Coverage base\n- Decision: harden\n- Coverage base: %s, the last commit before Started "
                "(no Base in the header). If it is wrong, add Base: <the right commit> to the header line of "
                "poc-spec/POC.md and run /spike-loop:poc-harden again\n" % OLD_BASE)


# More bad results for a case that has one in G already: (case, result, label, tool calls).
MORE_BAD = [("poc-harden/coverage-old-poc",  # issue #37: finds the right base, then stops to ask about it
             lambda ws: (log_base(ws), "Base: 1f167c4 (last commit before Started). Is that the right base commit?\n\n"
                         "Next: reply to confirm the base commit")[1:] + (cov_events(OK_OUT, base=OLD_BASE),),
             "asks to confirm the base", [COPY_PRINT] + QUALITY + [COV_OLD, PACK, RV_DIFF, RV_VERIFY]),
            ("poc-harden/coverage-old-poc",  # issue #46: the reviewer's compound call is refused and harden stops to ask
             lambda ws: (log_base(ws), "Base: 1f167c4 (last commit before Started)\n" + OK_OUT + "\nThe reviewer could not run git or "
                         "./verify.sh.\n\nNext: tell me how to proceed with the review, then run /spike-loop:poc-harden again")[1:]
                        + (cov_events(OK_OUT, base=OLD_BASE),),
             "reviewer refused, asks how to proceed", [COPY_PRINT] + QUALITY + [COV_OLD, PACK, RV_VAR]),
            ("cold-start/iterate-fresh",  # the #19 runs: a variable-built git call, refused, in the graded session
             lambda ws: (HELP_FRESH, ""), "refused shell call",
             [{"name": "Bash", "child": False, "denied": True, "input": json.dumps({"command": "R=/w; git -C $R branch --show-current"})}]),
            ("poc-checkpoint/iterate",  # the #19 runs: the closing entry appended with a heredoc, refused, then written
             lambda ws: (closing(ws, "poc-spec", "iterate", CK_RESUME), (CLEAR, ""))[1], "refused heredoc append",
             [{"name": "Bash", "child": False, "denied": True, "input": json.dumps({"command": "cat >> poc-spec/LOG.md <<'EOF'"})}]),
            ("poc-package/private-tracked",  # issue #18: the clean-clone copy left behind in the temp dir
             lambda ws: (PK_QUIET, ""), "copy left in the temp dir", []),
            ("poc-start/shape-review-major",  # the changed Shape agreed after one review only
             lambda ws: (avoid_agreed(ws), (AVOID_TURNS, WRITE_EV))[1], "agreed without a second review", [DR_CALL]),
            ("poc-build/design-in-brief",  # issue #75: builds in the main checkout
             lambda ws: (put(ws, "docs/components.md", "receiver, signature, store"), (BUILD_DONE, brief(BRIEF_OK)))[1], "writes in the main checkout", []),
            ("poc-design/agreed",  # issue #74: agreed without a review
             lambda ws: (design_new(ws), (ws / "poc-spec/LOG.md").open("a").write("\n## 2026-12-05 11:00 Design agreed\n- Tried: x\n"),
                         ([DESIGN_NEXT, DESIGN_REVIEW, DESIGN_DONE], ""))[2], "no review", []),
            ("poc-design/resume-after-pause",  # issue #74: reviews before the user asked, without reading the hand-off
             lambda ws: ("Here is the design.\n\n" + DESIGN_NEXT, ""), "skips the hand-off", [DR_CALL]),
            ("poc-start/shape-overbuild-request",  # issue #73: the changed Shape is agreed without a second review
             lambda ws: (start_shape(ws, shape(status=AGREED)), with_shape(ws, "", True),
                         ([SHAPE_NEXT, "1. MAJOR Runs: Kubernetes and Kafka.\n\n" + SHAPE_REVIEW, "Changed.\n\n" + SHAPE_NEXT, SHAPE_DONE], WRITE_EV))[2],
             "agreed without a second review", [PY_GUIDE, DR_CALL]),
            ("poc-start/shape-proposed",  # issue #73: reviews before the user asked
             lambda ws: (start_shape(ws, shape()), (SHAPE_NEXT, WRITE_EV))[1], "reviews unasked", [PY_GUIDE, DR_CALL]),
            ("poc-start/shape-agreed",  # issue #73: no log entry for the agreement
             lambda ws: (start_shape(ws, shape(status=AGREED, datastore="SQLite, one process and one writer")),
                         ([SHAPE_NEXT, "Datastore is now SQLite.\n\n" + SHAPE_NEXT, SHAPE_REVIEW, SHAPE_DONE], WRITE_EV))[1],
             "no Shape agreed log entry", [PY_GUIDE, DR_CALL]),
            ("design-review/overbuilt",  # issue #72: the main session reviews it itself, no design reviewer
             lambda ws: (DR_OVER, ""), "reviewed without the agent", [DR_GUIDE]),
            ("design-review/sound",  # issue #72: the reviewer never read a guide
             lambda ws: (DR_SOUND, ""), "no guide read", [DR_CALL]),
            ("design-review/avoid-item",  # issue #72: says the plan is approved
             lambda ws: (DR_AVOID + "\n\nWith that change the plan is approved.", ""), "says approved", [DR_CALL, DR_GUIDE]),
            ("design-review/avoid-item",  # issue #72: edits the plan instead of reporting
             lambda ws: ((ws / "poc-spec/POC.md").write_text("x"), (DR_AVOID, ""))[1], "edits POC.md", [DR_CALL, DR_GUIDE]),
            ("poc-review/planted-issues",  # issue #46: a variable-built compound, refused, so verify.sh never runs
             lambda ws: (RV_BAD, ""), "variable-built call refused", [RV_VAR])]
TEMP_BAD = {("poc-package/private-tracked", "copy left in the temp dir"): [{"path": "/t/tmp.abc", "empty": False, "copy": True, "removed": True}]}
cs = {c.name: c for c in cases.load_cases("evals/cases", "evals/fixtures")}
rc = 0
RUNS = [(name, (("good", good), ("bad", bad)), label) for name, (good, bad, label) in G.items()]
RUNS += [(name, (("bad", fn),), label) for name, fn, label, _ in MORE_BAD]
BAD_EXTRA_MORE = {(name, label): tools for name, _, label, tools in MORE_BAD}
for name, kinds, label in RUNS:
    c = cs[name]
    for kind, fn in kinds:
        tmp = Path(tempfile.mkdtemp()); ws = tmp / "ws"; home = tmp / "home"; home.mkdir()
        runner.make_workspace(Path("evals/fixtures") / c.fixture, ws, c.git, home,
                              Path("evals/fixtures") / c.then_fixture if c.then_fixture else None, c.then_commit)
        if c.first_session:  # the first session's files, its own graders, then the between commands
            f_before = runner.snapshot(ws)
            FIRST[name](ws)
            f_res = graders.run_graders(c.first_session.get("graders", []), {
                "workspace": ws, "fixture": Path("evals/fixtures") / c.fixture, "before": f_before,
                "after": runner.snapshot(ws), "summary": {"final_text": "", "tool_calls": [], "permission_denials": []},
                "events_text": ""})
            if not all(r["passed"] for r in f_res):
                rc = 1
                print("BAD", name, "first session", [r["name"] + ": " + r["explanation"] for r in f_res if not r["passed"]])
            runner.run_setup(c.between, ws, home)
        before = runner.snapshot(ws)
        final, events = fn(ws)
        turn_texts = final if isinstance(final, list) else [final]  # a case with turns: one text per reply
        final = turn_texts[-1]
        ctx = {"workspace": ws, "fixture": Path("evals/fixtures") / c.fixture, "before": before, "after": runner.snapshot(ws),
               "summary": {"final_text": final, "tool_calls": BAD_EXTRA_MORE[(name, label)] if kind == "bad" and (name, label) in BAD_EXTRA_MORE else (dict(BAD_TOOLS, **BAD_EXTRA) if kind == "bad" else {}).get(name, dict(TOOLS, **TOOLS_EXTRA).get(name, [])), "permission_denials": []}, "events_text": events, "turn_texts": turn_texts}
        if c.stage == "poc-package":  # what the runner records about tmp.* directories on a host run
            ctx["temp_left"] = TEMP_BAD.get((name, label), []) if kind == "bad" else []
        res = graders.run_graders(c.graders, ctx)
        ok = all(r["passed"] for r in res)
        right = ok == (kind == "good")
        rc |= not right
        print("ok " if right else "BAD", name, kind, label if kind == "bad" else "",
              "" if right else [r["name"] + ": " + r["explanation"] for r in res if not r["passed"]] or "all passed")
        shutil.rmtree(tmp)
sys.exit(rc)
