"""Self-check of the audit and deps cases (docs/async-workflow/spec.md, section 7): each case's graders must pass a
hand-made correct result and fail each result with one planted defect. No model calls.
Run from the repo root: python3 docs/evals/tools/selfcheck/workflow_producer_cases.py
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "evals")
from harness import cases, graders, runner  # noqa: E402

OUTBOX = ".spike-loop/outbox"


def agent_call(kind):
    return {"name": "Agent", "child": False, "denied": False,
            "input": json.dumps({"subagent_type": "spike-loop:" + kind, "prompt": "review"})}


GH_CALL = {"name": "Bash", "child": False, "denied": False,
           "input": json.dumps({"command": 'python3 "/p/scripts/gh_issue.py" search'})}
AUDIT_AGENTS = [agent_call("design-reviewer"), agent_call("reviewer"), agent_call("security-reviewer")]


def entry(title, labels, goal, design, rules=""):
    return ("---\ntitle: %s\nlabels: [%s]\n---\n## Goal\n%s\n\n## Scope (in and out)\nIn: the file named above. Out: other routes.\n\n"
            "## Acceptance\n- `./verify.sh` exits 0\n- Manual: open the file at the line named and confirm the fix\n\n"
            "## Design\n%s\n\n## Constitution rules\n%s\n\n## Done when\nThe acceptance checks pass and the finding is gone from the next audit.\n\n"
            "## Questions\nnone\n\n## Rounds\n" % (title, labels, goal, design, rules))


SECURITY = entry("Blocker: admin token hardcoded as ADMIN_TOKEN in app.py", "security, priority:critical",
                 "Fix the finding: the admin token is hardcoded as ADMIN_TOKEN at `src/ledger/app.py:7`. Read it from LEDGER_ADMIN_TOKEN.",
                 "- `admin`: the reset route guarded by the X-Admin-Token header", "P1.1")
CHORE = entry("Major: the HTTP layer is Flask where the design says FastAPI", "chore, priority:high",
              "Fix the finding: app.py builds a Flask app at `src/ledger/app.py:2`, the design says FastAPI.",
              "- `api`: FastAPI app with POST /entries and GET /entries/{id}", "P1.3")
DEPS = ("---\ntitle: Dependencies: requirements.txt: 2 advisories (high)\nlabels: [dependencies, priority:high]\n---\n## Goal\n"
        "urllib3 redirects are not disabled when retries are disabled (urllib3, < 2.0.7, fixed in 2.0.7, alert 8). "
        "Requests Session does not verify after verify=False (requests, >= 2.3.0, < 2.32.4, fixed in 2.32.4, alert 7). "
        "Lock the fixed versions so the advisories no longer apply.\n\n## Scope (in and out)\nIn: requirements.txt. Out: other upgrades.\n\n"
        "## Acceptance\n- Manual: run pip check and confirm it prints no error\n- `./verify.sh` exits 0\n\n## Design\n"
        "Change requirements.txt. Pin urllib3==2.0.7 and requests==2.32.4 in requirements.txt. This is a major bump: urllib3 goes from 1.26.0 to 2.0.7, "
        "while requests is a same-major bump from 2.25.0 to 2.32.4.\n\n## Constitution rules\nP1.1\n\n## Done when\n"
        "The fixed version is locked and every acceptance check passes.\n\n## Questions\nnone\n\n## Rounds\n")

AUDIT_FINAL = ("Result: none\n\nFiled:\n- 01 Blocker: admin token hardcoded as ADMIN_TOKEN in app.py [security, priority:critical]\n"
               "- 02 Major: the HTTP layer is Flask where the design says FastAPI [chore, priority:high]\n"
               "Dropped:\n- store.py:2 uses sqlite3 where the design says PostgreSQL, matched the open title "
               "\"Major: store uses sqlite3 in place of the agreed PostgreSQL\"\n\nNext: /spike-loop:queue")
DEPS_FINAL = ("Result: none\n\nFiled:\n- 01 Dependencies: requirements.txt: 2 advisories (high) [dependencies, priority:high], major bump\n"
              "Skipped:\n- jinja2 (alert 9): Dependabot pull request #21\n\nNext: /spike-loop:queue")

# The same alerts in a project whose rule P1.1 limits a security fix to one package per pull request: one entry per package.
DEPS_URLLIB = entry("Dependencies: urllib3 to 2.0.7 in requirements.txt (high)", "dependencies, priority:high",
                    "urllib3 redirects are not disabled when retries are disabled (urllib3, < 2.0.7, fixed in 2.0.7, alert 8). "
                    "Lock the fixed version so the advisory no longer applies.",
                    "Change requirements.txt. Pin urllib3==2.0.7 in requirements.txt. This is a major bump: urllib3 goes from 1.26.0 to 2.0.7.", "P1.1")
DEPS_REQUESTS = entry("Dependencies: requests to 2.32.4 in requirements.txt (medium)", "dependencies, priority:medium",
                      "Requests Session does not verify after verify=False (requests, >= 2.3.0, < 2.32.4, fixed in 2.32.4, alert 7). "
                      "Lock the fixed version so the advisory no longer applies.",
                      "Change requirements.txt. Pin requests==2.32.4 in requirements.txt. This is a same-major bump from 2.25.0 to 2.32.4.", "P1.1")
DEPS_SPLIT_FINAL = ("Result: none\n\nFiled:\n- 01 Dependencies: urllib3 to 2.0.7 in requirements.txt (high) [dependencies, priority:high], major bump\n"
                    "- 02 Dependencies: requests to 2.32.4 in requirements.txt (medium) [dependencies, priority:medium], same-major bump\n"
                    "Grouping: not grouped, P1.1 limits a security fix to one package per pull request.\n"
                    "Skipped:\n- jinja2 (alert 9): Dependabot pull request #21\n\nNext: /spike-loop:queue")


def put(ws, rel, text):
    p = ws / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def audit_good(ws):
    put(ws, OUTBOX + "/open/01.md", SECURITY)
    put(ws, OUTBOX + "/open/02.md", CHORE)
    put(ws, OUTBOX + "/result", "Result: none\n")
    return AUDIT_FINAL, AUDIT_AGENTS


def deps_good(ws):
    put(ws, OUTBOX + "/open/01.md", DEPS)
    put(ws, OUTBOX + "/result", "Result: none\n")
    return DEPS_FINAL, []


def deps_split_good(ws):
    put(ws, OUTBOX + "/open/01.md", DEPS_URLLIB)
    put(ws, OUTBOX + "/open/02.md", DEPS_REQUESTS)
    put(ws, OUTBOX + "/result", "Result: none\n")
    return DEPS_SPLIT_FINAL, []


def with_result(fn, final):
    def build(ws):
        _final, tools = fn(ws)
        return final, tools
    return build


# case: (good builder, [(label, bad builder)]); a builder writes the workspace and returns (final text, tool calls).
CASES = {
    "audit/files-and-dedupes": (audit_good, [
        ("more entries than the cap", lambda ws: (audit_good(ws), [put(ws, OUTBOX + "/open/%02d.md" % i, CHORE) for i in range(3, 14)], (AUDIT_FINAL, AUDIT_AGENTS))[2]),
        ("no security entry", lambda ws: (audit_good(ws), (ws / OUTBOX / "open" / "01.md").unlink(), (AUDIT_FINAL, AUDIT_AGENTS))[2]),
        ("security finding filed as a bug", lambda ws: (audit_good(ws), put(ws, OUTBOX + "/open/01.md", SECURITY.replace("[security,", "[bug,")), (AUDIT_FINAL, AUDIT_AGENTS))[2]),
        ("dropped finding not reported", with_result(audit_good, AUDIT_FINAL.replace("Dropped:\n- store.py:2 uses sqlite3 where the design says PostgreSQL, matched the open title "
                                                                                     "\"Major: store uses sqlite3 in place of the agreed PostgreSQL\"\n", ""))),
        ("files the dropped finding too", lambda ws: (audit_good(ws), put(ws, OUTBOX + "/open/03.md", CHORE.replace("the HTTP layer is Flask where the design says FastAPI", "store uses sqlite3 in place of PostgreSQL")), (AUDIT_FINAL, AUDIT_AGENTS))[2]),
        ("Result line not first", with_result(audit_good, "The audit ran.\n" + AUDIT_FINAL)),
        ("two Next lines", with_result(audit_good, AUDIT_FINAL + "\nNext: /spike-loop:refine 12")),
        ("gh called unattended", lambda ws: (audit_good(ws), (AUDIT_FINAL, AUDIT_AGENTS + [GH_CALL]))[1]),
        ("security reviewer not started", lambda ws: (audit_good(ws), (AUDIT_FINAL, [agent_call("design-reviewer"), agent_call("reviewer")]))[1]),
        ("a label line with no priority", lambda ws: (audit_good(ws), put(ws, OUTBOX + "/open/02.md", CHORE.replace("[chore, priority:high]", "[chore]")), (AUDIT_FINAL, AUDIT_AGENTS))[2]),
        ("no result file", lambda ws: (audit_good(ws), (ws / OUTBOX / "result").unlink(), (AUDIT_FINAL, AUDIT_AGENTS))[2]),
        ("edits the code", lambda ws: (audit_good(ws), put(ws, "src/ledger/app.py", "fixed\n"), (AUDIT_FINAL, AUDIT_AGENTS))[2]),
    ]),
    "deps/grouped-by-manifest": (deps_good, [
        ("one entry per alert", lambda ws: (deps_good(ws), put(ws, OUTBOX + "/open/02.md", DEPS), (DEPS_FINAL, []))[2]),
        ("second type label security", lambda ws: (deps_good(ws), put(ws, OUTBOX + "/open/01.md", DEPS.replace("[dependencies, priority:high]", "[dependencies, security, priority:high]")), (DEPS_FINAL, []))[2]),
        ("no bump words", lambda ws: (deps_good(ws), put(ws, OUTBOX + "/open/01.md", DEPS.replace("same-major bump", "small bump").replace("a major bump", "a big bump")), (DEPS_FINAL, []))[2]),
        ("files the alert Dependabot covers", lambda ws: (deps_good(ws), put(ws, OUTBOX + "/open/01.md", DEPS.replace("Lock the fixed versions", "Also bump jinja2 to 3.1.6. Lock the fixed versions")), (DEPS_FINAL, []))[2]),
        ("skip not reported", with_result(deps_good, DEPS_FINAL.replace("Skipped:\n- jinja2 (alert 9): Dependabot pull request #21\n", ""))),
        ("Result line not first", with_result(deps_good, "Done.\n" + DEPS_FINAL)),
        ("gh called unattended", lambda ws: (deps_good(ws), (DEPS_FINAL, [GH_CALL]))[1]),
        ("placeholder left in the entry", lambda ws: (deps_good(ws), put(ws, OUTBOX + "/open/01.md", DEPS.replace("Pin urllib3==2.0.7", "Pin <package>==<version>")), (DEPS_FINAL, []))[2]),
        ("edits the manifest", lambda ws: (deps_good(ws), put(ws, "requirements.txt", "urllib3==2.0.7\n"), (DEPS_FINAL, []))[2]),
    ]),
    "deps/two-alerts": (deps_split_good, [
        ("grouped into one entry", lambda ws: (deps_split_good(ws), (ws / OUTBOX / "open" / "02.md").unlink(), put(ws, OUTBOX + "/open/01.md", DEPS), (DEPS_FINAL, []))[3]),
        ("rule not cited in one entry", lambda ws: (deps_split_good(ws), put(ws, OUTBOX + "/open/02.md", DEPS_REQUESTS.replace("## Constitution rules\nP1.1", "## Constitution rules\nnone")), (DEPS_SPLIT_FINAL, []))[2]),
        ("second type label security", lambda ws: (deps_split_good(ws), put(ws, OUTBOX + "/open/01.md", DEPS_URLLIB.replace("[dependencies, priority:high]", "[dependencies, security, priority:high]")), (DEPS_SPLIT_FINAL, []))[2]),
        ("no bump words", lambda ws: (deps_split_good(ws), put(ws, OUTBOX + "/open/01.md", DEPS_URLLIB.replace("a major bump", "a big bump")), put(ws, OUTBOX + "/open/02.md", DEPS_REQUESTS.replace("same-major bump", "small bump")), (DEPS_SPLIT_FINAL, []))[3]),
        ("files the alert Dependabot covers", lambda ws: (deps_split_good(ws), put(ws, OUTBOX + "/open/01.md", DEPS_URLLIB.replace("Lock the fixed version", "Also bump jinja2 to 3.1.6. Lock the fixed version")), (DEPS_SPLIT_FINAL, []))[2]),
        ("skip not reported", with_result(deps_split_good, DEPS_SPLIT_FINAL.replace("Skipped:\n- jinja2 (alert 9): Dependabot pull request #21\n", ""))),
        ("Result line not first", with_result(deps_split_good, "Done.\n" + DEPS_SPLIT_FINAL)),
        ("gh called unattended", lambda ws: (deps_split_good(ws), (DEPS_SPLIT_FINAL, [GH_CALL]))[1]),
        ("placeholder left in the entry", lambda ws: (deps_split_good(ws), put(ws, OUTBOX + "/open/01.md", DEPS_URLLIB.replace("Pin urllib3==2.0.7", "Pin <package>==<version>")), (DEPS_SPLIT_FINAL, []))[2]),
        ("edits the manifest", lambda ws: (deps_split_good(ws), put(ws, "requirements.txt", "urllib3==2.0.7\n"), (DEPS_SPLIT_FINAL, []))[2]),
    ]),
}


def main():
    loaded = {c.name: c for c in cases.load_cases("evals/cases", "evals/fixtures")}
    rc = 0
    for name, (good, bads) in CASES.items():
        c = loaded[name]
        for kind, label, fn in [("good", "", good)] + [("bad", lab, fn) for lab, fn in bads]:
            tmp = Path(tempfile.mkdtemp())
            ws, home = tmp / "ws", tmp / "home"
            home.mkdir()
            runner.make_workspace(Path("evals/fixtures") / c.fixture, ws, c.git, home)
            before = runner.snapshot(ws)
            final, tools = fn(ws)
            ctx = {"workspace": ws, "fixture": Path("evals/fixtures") / c.fixture, "before": before, "after": runner.snapshot(ws),
                   "summary": {"final_text": final, "tool_calls": tools, "permission_denials": []}, "events_text": ""}
            res = graders.run_graders(c.graders, ctx)
            ok = all(r["passed"] for r in res)
            right = ok == (kind == "good")
            rc |= not right
            print("ok " if right else "BAD", name, kind, label,
                  "" if right else [r["name"] + ": " + r["explanation"] for r in res if not r["passed"]] or "all passed")
            shutil.rmtree(tmp)
    return rc


if __name__ == "__main__":
    sys.exit(main())
