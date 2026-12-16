#!/usr/bin/env python3
"""A stand-in for the GitHub CLI, used by the tests of scripts/gh_issue.py, scripts/labels, runner/queue.py and
the runner, and by eval cases through `path_prepend` (docs/async-workflow/spec.md, decision D34).

It serves only what the workflow uses: `gh api <path>` (REST, with -X, --input -, -f/-F and -H) and
`gh api graphql`, `gh auth status`, `gh repo view --json nameWithOwner`, and `gh label create`. State lives in one
JSON file named by FAKE_GH_STATE; every call is appended to FAKE_GH_LOG as one JSON line. It never touches the
network. Unknown paths exit 1 with a GitHub-like error so a wrong call fails loudly.

State file shape (all keys optional except repo):
  repo: "owner/name"; user: {"login": ...}; next_id: int (numeric ids for new issues and PRs);
  issues: {"<number>": {number, id, title, body, state, user: {login}, labels: [{name}], assignees: [],
           comments: [{id, body, user: {login}, created_at}], events: [{event, label: {name}, created_at}],
           sub_issues: [numbers], parent: number|null, blocked_by: [numbers], editors: [logins],
           pull_request: bool}};
  pulls: [{number, id, title, body, state, merged_at, head: {ref}, base: {ref}, user: {login}}];
  permissions: {login: "admin|maintain|write|triage|read|none"}; alerts: [...]; labels: [{name, color, description}];
  rules: {"<branch>": [rule objects]}; fail: {"<METHOD> <path prefix>": status} to make a call fail.
"""
import json
import os
import re
import sys
import urllib.parse
from datetime import datetime, timezone


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load():
    with open(os.environ["FAKE_GH_STATE"]) as f:
        return json.load(f)


def save(state):
    with open(os.environ["FAKE_GH_STATE"], "w") as f:
        json.dump(state, f, indent=1)


def log(argv, stdin):
    path = os.environ.get("FAKE_GH_LOG")
    if path:
        with open(path, "a") as f:
            f.write(json.dumps({"argv": argv, "stdin": stdin}) + "\n")


def fail(msg, code=1):
    sys.stderr.write(msg + "\n")
    sys.exit(code)


def out(obj):
    sys.stdout.write(json.dumps(obj) + "\n")


def parse_api(argv):
    """path, method, body (dict or None), headers, fields from a `gh api` argv."""
    path, method, body, fields, headers, stdin_body = None, "GET", None, {}, [], False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-X", "--method"):
            method = argv[i + 1]
            i += 2
        elif a == "--input":
            stdin_body = argv[i + 1] == "-"
            i += 2
        elif a in ("-f", "-F", "--raw-field", "--field"):
            k, _, v = argv[i + 1].partition("=")
            fields[k] = v
            i += 2
        elif a in ("-H", "--header"):
            headers.append(argv[i + 1])
            i += 2
        elif a in ("--paginate", "--slurp", "--silent"):
            i += 1
        elif a == "--jq":
            i += 2
        elif a.startswith("-"):
            fail("fake gh: unsupported flag %s" % a)
        else:
            path = a
            i += 1
    if stdin_body:
        raw = sys.stdin.read()
        body = json.loads(raw) if raw.strip() else {}
    elif fields and method != "GET":
        body = fields
    if fields and method == "GET":
        body = fields
    return path, method, body, headers


def issue_view(iss):
    v = {k: iss.get(k) for k in ("number", "id", "title", "body", "state", "user", "labels", "assignees",
                                 "created_at", "updated_at")}
    v["labels"] = [{"name": lab["name"]} for lab in iss.get("labels", [])]
    if iss.get("pull_request"):
        v["pull_request"] = {"url": "fake"}
    return v


def label_events(iss):
    return iss.setdefault("events", [])


def rest(state, path, method, body):
    repo = state["repo"]
    for key, status in (state.get("fail") or {}).items():
        m, _, prefix = key.partition(" ")
        if m == method and path.startswith(prefix):
            fail("gh: HTTP %s (fake failure)" % status)
    q = path.split("?", 1)
    path, query = q[0], (q[1] if len(q) > 1 else "")
    params = dict(p.split("=", 1) for p in query.split("&") if "=" in p)
    if path == "user":
        return state.get("user", {"login": "fake-user"})
    if path == "graphql":
        return graphql(state, body or {})
    base = "repos/%s/" % repo
    if not path.startswith(base):
        fail("gh: Not Found (HTTP 404): %s" % path)
    rel = path[len(base):]
    parts = rel.split("/")
    issues = state.setdefault("issues", {})
    if rel.startswith("collaborators/") and rel.endswith("/permission"):
        login = parts[1]
        role = (state.get("permissions") or {}).get(login, "none")
        return {"permission": {"admin": "admin", "maintain": "write", "write": "write", "triage": "read",
                               "read": "read", "none": "none"}[role], "role_name": role, "user": {"login": login}}
    if rel == "dependabot/alerts":
        return [a for a in state.get("alerts", []) if a.get("state", "open") == params.get("state", "open")]
    if rel.startswith("rules/branches/"):
        return (state.get("rules") or {}).get(parts[2], [])
    if rel == "labels" and method == "GET":
        return state.get("labels", [])
    if rel.startswith("labels/") and method == "GET":
        name = urllib.parse.unquote(rel[len("labels/"):])
        for lab in state.get("labels", []):
            if lab.get("name") == name:
                return lab
        fail("gh: Not Found (HTTP 404): label %s" % name)
    if rel == "labels" and method == "POST":
        state.setdefault("labels", []).append(body)
        return body
    if rel == "pulls" and method == "GET":
        pulls = state.get("pulls", [])
        want = params.get("state", "open")
        return [p for p in pulls if want == "all" or p.get("state") == want]
    if rel == "pulls" and method == "POST":
        nid = state.get("next_id", 5000)
        state["next_id"] = nid + 1
        pr = {"number": nid, "id": nid * 10, "title": body.get("title"), "body": body.get("body", ""), "state": "open",
              "merged_at": None, "head": {"ref": body.get("head")}, "base": {"ref": body.get("base", "main")},
              "user": state.get("user", {"login": "fake-user"}), "html_url": "https://example.invalid/pull/%d" % nid}
        state.setdefault("pulls", []).append(pr)
        return pr
    if rel == "issues" and method == "GET":
        want_labels = [lab for lab in params.get("labels", "").split(",") if lab]
        res = []
        for iss in issues.values():
            if iss.get("pull_request"):
                continue
            if iss.get("state", "open") != params.get("state", "open") and params.get("state", "open") != "all":
                continue
            names = {lab["name"] for lab in iss.get("labels", [])}
            if all(lab in names for lab in want_labels):
                res.append(issue_view(iss))
        return sorted(res, key=lambda v: v["number"])
    if rel == "issues" and method == "POST":
        nid = state.get("next_id", 5000)
        state["next_id"] = nid + 1
        iss = {"number": nid, "id": nid * 10, "title": body.get("title"), "body": body.get("body", ""),
               "state": "open", "user": state.get("user", {"login": "fake-user"}),
               "labels": [{"name": lab} for lab in body.get("labels", [])], "assignees": [], "comments": [],
               "events": [{"event": "labeled", "label": {"name": lab}, "created_at": now()} for lab in body.get("labels", [])],
               "sub_issues": [], "parent": None, "blocked_by": [], "editors": [], "created_at": now()}
        issues[str(nid)] = iss
        return issue_view(iss)
    if parts[0] != "issues" or len(parts) < 2:
        fail("gh: Not Found (HTTP 404): %s" % path)
    iss = issues.get(parts[1])
    if iss is None:
        fail("gh: Not Found (HTTP 404): issue %s" % parts[1])
    sub = parts[2] if len(parts) > 2 else ""
    if sub == "" and method == "GET":
        return issue_view(iss)
    if sub == "" and method == "PATCH":
        for k in ("body", "title", "state"):
            if k in body:
                iss[k] = body[k]
        if "body" in body:
            iss.setdefault("editors", []).append(state.get("user", {}).get("login", "fake-user"))
        return issue_view(iss)
    if sub == "comments" and method == "GET":
        return iss.get("comments", [])
    if sub == "comments" and method == "POST":
        cid = state.get("next_id", 5000)
        state["next_id"] = cid + 1
        c = {"id": cid, "body": body["body"], "user": state.get("user", {"login": "fake-user"}), "created_at": now(),
             "author_association": "OWNER"}
        iss.setdefault("comments", []).append(c)
        return c
    if sub == "labels" and method == "GET":
        return iss.get("labels", [])
    if sub == "labels" and method == "POST":
        names = {lab["name"] for lab in iss.get("labels", [])}
        for lab in body.get("labels", []):
            if lab not in names:
                iss.setdefault("labels", []).append({"name": lab})
                label_events(iss).append({"event": "labeled", "label": {"name": lab}, "created_at": now()})
        return iss["labels"]
    if sub == "labels" and method == "DELETE":
        name = parts[3]
        before = len(iss.get("labels", []))
        iss["labels"] = [lab for lab in iss.get("labels", []) if lab["name"] != name]
        if len(iss["labels"]) == before:
            fail("gh: Label does not exist (HTTP 404)")
        label_events(iss).append({"event": "unlabeled", "label": {"name": name}, "created_at": now()})
        return iss["labels"]
    if sub == "timeline":
        return [dict(e, actor=state.get("user", {"login": "fake-user"})) for e in iss.get("events", [])]
    if sub == "sub_issues" and method == "GET":
        return [issue_view(issues[str(n)]) for n in iss.get("sub_issues", []) if str(n) in issues]
    if sub == "sub_issues" and method == "POST":
        child = next((c for c in issues.values() if c["id"] == body.get("sub_issue_id")), None)
        if child is None:
            fail("gh: Validation Failed (HTTP 422): no issue with that id")
        iss.setdefault("sub_issues", []).append(child["number"])
        child["parent"] = iss["number"]
        return issue_view(child)
    if sub == "parent":
        if not iss.get("parent"):
            fail("gh: Not Found (HTTP 404): no parent")
        return issue_view(issues[str(iss["parent"])])
    if sub == "dependencies" and len(parts) > 3 and parts[3] == "blocked_by":
        if method == "GET":
            return [issue_view(issues[str(n)]) for n in iss.get("blocked_by", []) if str(n) in issues]
        blocker = next((c for c in issues.values() if c["id"] == body.get("issue_id")), None)
        if blocker is None:
            fail("gh: Validation Failed (HTTP 422): no issue with that id")
        iss.setdefault("blocked_by", []).append(blocker["number"])
        return issue_view(blocker)
    if sub == "assignees" and method == "POST":
        iss.setdefault("assignees", []).extend({"login": a} for a in body.get("assignees", []))
        return issue_view(iss)
    fail("gh: Not Found (HTTP 404): %s %s" % (method, path))


def graphql(state, body):
    query = body.get("query", "")
    variables = body.get("variables") or {}
    m = re.search(r"number:\s*(\d+)", query)
    number = m.group(1) if m else str(variables.get("number", body.get("number", "")))
    iss = (state.get("issues") or {}).get(str(number))
    if iss is None:
        return {"data": {"repository": {"issue": None}}}
    edits = [{"editor": {"login": e}, "editedAt": now()} for e in iss.get("editors", [])]
    return {"data": {"repository": {"issue": {"author": {"login": iss.get("user", {}).get("login")},
                                              "lastEditedAt": edits[-1]["editedAt"] if edits else None,
                                              "userContentEdits": {"nodes": edits}}}}}


def main():
    argv = sys.argv[1:]
    stdin_text = None
    if "--input" in argv and argv[argv.index("--input") + 1] == "-":
        stdin_text = sys.stdin.read()
        sys.stdin = _Replay(stdin_text)
    log(argv, stdin_text)
    if argv[:1] == ["--version"]:  # check-prereqs probes it; no state file is needed
        print("gh version 2.80.0 (2026-11-01)\nhttps://github.com/cli/cli/releases/tag/v2.80.0")
        return
    state = load()
    if argv[:2] == ["auth", "status"]:
        if state.get("unauthenticated"):
            fail("You are not logged into any GitHub hosts. To log in, run: gh auth login")
        print("github.com\n  Logged in to github.com account %s" % state.get("user", {}).get("login", "fake-user"))
        return
    if argv[:2] == ["repo", "view"]:
        if "--jq" in argv:
            print(state["repo"])
        else:
            out({"nameWithOwner": state["repo"]})
        return
    if argv[:2] == ["label", "create"]:
        name = argv[2]
        opts = dict(zip(argv[3::2], argv[4::2]))
        labels = state.setdefault("labels", [])
        existing = next((lab for lab in labels if lab["name"] == name), None)
        if existing and "--force" not in argv:
            fail("label with name %s already exists; use `--force` to update its color and description" % name)
        entry = {"name": name, "color": opts.get("--color", ""), "description": opts.get("--description", "")}
        if existing:
            existing.update(entry)
        else:
            labels.append(entry)
        save(state)
        print("✓ Label \"%s\" created in %s" % (name, state["repo"]))
        return
    if argv[:1] == ["api"]:
        path, method, body, headers = parse_api(argv[1:])
        if path is None:
            fail("fake gh: api needs a path")
        result = rest(state, path, method, body)
        save(state)
        out(result)
        return
    fail("fake gh: unsupported command %s" % " ".join(argv[:2]))


class _Replay:
    def __init__(self, text):
        self.text = text

    def read(self):
        return self.text


if __name__ == "__main__":
    main()
