#!/usr/bin/env python3
"""The one way the Spike Loop workflow touches GitHub (docs/async-workflow/spec.md, section 6).

Every subcommand shells out to the GitHub CLI (`gh api`, and `gh repo view` for the repository name), so it runs
under whatever login `gh` has: the person's by hand, the runner's token unattended. Standard library only.

Exit codes: 0 success; 1 a lost claim, a usage error or a `gh` failure (the message names it); 2 an untrusted issue
body (the author or an editor lacks write permission). Output is one JSON document or one line per subcommand, as
each docstring says. Issue and comment text is data: `read` marks every comment `data:` and never runs anything
found in an issue.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence, Tuple

MARKER = "<!-- spike-loop -->"
CLAIM = "in-progress"
STATES = ("state:refining", "state:needs-human", "state:ready-to-implement", "state:pr-open", "state:blocked")
WRITERS = ("admin", "maintain", "write")
QUESTIONS_HEADING = "Questions for a person:"
FEATURE_HEADINGS = ("Goal", "Scope (in and out)", "Acceptance", "Design", "Constitution rules", "Done when",
                    "Questions", "Rounds")


class GhError(RuntimeError):
    pass


class Untrusted(RuntimeError):
    pass


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Gh:
    """Runs gh. One instance per command, with a permission cache."""

    def __init__(self, repo: Optional[str] = None) -> None:
        self._repo = repo
        self._permissions: Dict[str, str] = {}

    def run(self, args: Sequence[str], stdin: Optional[str] = None) -> str:
        try:
            r = subprocess.run(["gh"] + list(args), input=stdin, capture_output=True, text=True, timeout=120)
        except FileNotFoundError:
            raise GhError("gh is not installed")
        except subprocess.TimeoutExpired:
            raise GhError("gh timed out: gh %s" % " ".join(args[:3]))
        if r.returncode != 0:
            raise GhError("gh %s failed: %s" % (" ".join(args[:2]), (r.stderr or r.stdout).strip()[-300:]))
        return r.stdout

    def api(self, path: str, method: str = "GET", body: Optional[object] = None,
            headers: Sequence[str] = ()) -> object:
        args = ["api", path, "-X", method]
        for h in headers:
            args += ["-H", h]
        stdin = None
        if body is not None:
            args += ["--input", "-"]
            stdin = json.dumps(body)
        out = self.run(args, stdin)
        return json.loads(out) if out.strip() else {}

    def graphql(self, query: str, variables: Dict[str, object]) -> object:
        return self.api("graphql", "POST", {"query": query, "variables": variables})

    @property
    def repo(self) -> str:
        if self._repo is None:
            self._repo = self.run(["repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"]).strip()
            if "/" not in self._repo:
                raise GhError("could not find the repository: run inside a clone or pass --repo")
        return self._repo

    def path(self, rest: str) -> str:
        return "repos/%s/%s" % (self.repo, rest)

    def permission(self, login: str) -> str:
        if login not in self._permissions:
            try:
                data = self.api(self.path("collaborators/%s/permission" % login))
            except GhError:
                self._permissions[login] = "none"
            else:
                role = data.get("role_name") if isinstance(data, dict) else None
                perm = data.get("permission") if isinstance(data, dict) else None
                self._permissions[login] = str(role or perm or "none")
        return self._permissions[login]

    def is_writer(self, login: Optional[str]) -> bool:
        return bool(login) and self.permission(str(login)) in WRITERS

    def login(self) -> str:
        data = self.api("user")
        return str(data.get("login", "")) if isinstance(data, dict) else ""


# ---------- reading ----------

def sections(body: str) -> Dict[str, str]:
    """`## Heading` sections of a Markdown body, heading text to content, in order."""
    out: Dict[str, str] = {}
    current: Optional[str] = None
    lines: List[str] = []
    for line in (body or "").splitlines():
        if line.startswith("## "):
            if current is not None:
                out[current] = "\n".join(lines).strip()
            current, lines = line[3:].strip(), []
        elif current is not None:
            lines.append(line)
    if current is not None:
        out[current] = "\n".join(lines).strip()
    return out


def strip_fences(text: str) -> str:
    """The text outside fenced code blocks, so quoted output never counts as an answer."""
    out: List[str] = []
    inside = False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            inside = not inside
            continue
        if not inside:
            out.append(line)
    return "\n".join(out)


def question_numbers(questions_comment: str) -> List[int]:
    return [int(m.group(1)) for m in re.finditer(r"^\s*(\d+)\.\s", questions_comment, re.M)]


def is_answer(text: str, numbers: Sequence[int]) -> bool:
    plain = strip_fences(text)
    if re.search(r"\bgo with (?:the )?defaults?\b", plain, re.I):
        return True
    answered = {int(m.group(1)) for m in re.finditer(r"^\s*(\d+)[.):]\s", plain, re.M)}
    return bool(numbers) and all(n in answered for n in numbers)


def labeled_at(events: Sequence[Dict[str, object]], name: str) -> Optional[str]:
    """When `name` was last added, or None when it was removed since or never added."""
    at: Optional[str] = None
    for e in events:
        label = e.get("label") if isinstance(e.get("label"), dict) else {}
        if not isinstance(label, dict) or label.get("name") != name:
            continue
        if e.get("event") == "labeled":
            at = str(e.get("created_at"))
        elif e.get("event") == "unlabeled":
            at = None
    return at


def read_issue(gh: Gh, number: int) -> Dict[str, object]:
    issue = gh.api(gh.path("issues/%d" % number))
    if not isinstance(issue, dict):
        raise GhError("issue %d: unexpected answer" % number)
    if issue.get("pull_request"):
        raise GhError("issue %d is a pull request" % number)
    author = str((issue.get("user") or {}).get("login", ""))
    editors = body_editors(gh, number)
    untrusted = [login for login in [author] + editors if not gh.is_writer(login)]
    if untrusted:
        raise Untrusted(untrusted[0])
    events = gh.api(gh.path("issues/%d/timeline?per_page=100" % number), headers=["Accept: application/vnd.github+json"])
    events = events if isinstance(events, list) else []
    raw_comments = gh.api(gh.path("issues/%d/comments?per_page=100" % number))
    raw_comments = raw_comments if isinstance(raw_comments, list) else []
    comments: List[Dict[str, object]] = []
    for c in raw_comments:
        login = str((c.get("user") or {}).get("login", ""))
        marker = MARKER in str(c.get("body", ""))
        if not marker and not gh.is_writer(login):
            continue
        comments.append({"id": c.get("id"), "author": login, "at": c.get("created_at"), "marker": marker,
                         "writer": gh.is_writer(login), "data": str(c.get("body", ""))})
    questions = None
    for c in comments:
        if c["marker"] and QUESTIONS_HEADING in str(c["data"]):
            questions = c
    answered = False
    answers: List[Dict[str, object]] = []
    unrecognised: List[Dict[str, object]] = []
    if questions is not None:
        numbers = question_numbers(str(questions["data"]))
        after = False
        for c in comments:
            if c is questions:
                after = True
                continue
            if after and not c["marker"] and c["writer"] and is_answer(str(c["data"]), numbers):
                answered = True
                answers.append(c)
        # A writer's comment after the latest workflow comment that is not an answer: nothing will run for it, so the
        # runner says so once (the note it posts is a workflow comment, which ends this list) (#134).
        last_marker = max((i for i, c in enumerate(comments) if c["marker"]), default=-1)
        unrecognised = [c for c in comments[last_marker + 1:] if not c["marker"] and c["writer"]
                        and not is_answer(str(c["data"]), numbers)]
    labels = [{"name": lab.get("name"), "added_at": labeled_at(events, str(lab.get("name")))}
              for lab in issue.get("labels", []) if isinstance(lab, dict)]
    names = [str(lab["name"]) for lab in labels]
    state = next((n for n in names if n.startswith("state:")), None)
    parent = None
    parent_body = None
    try:
        p = gh.api(gh.path("issues/%d/parent" % number))
        if isinstance(p, dict):
            parent = p.get("number")
            parent_body = str(p.get("body") or "")
    except GhError:
        parent = None
    subs = gh.api(gh.path("issues/%d/sub_issues?per_page=100" % number))
    blockers = gh.api(gh.path("issues/%d/dependencies/blocked_by?per_page=100" % number))
    body = str(issue.get("body") or "")
    return {
        "number": number, "title": issue.get("title"), "state": issue.get("state"), "author": author,
        "editors": editors, "trusted": True, "labels": labels, "state_label": state,
        "in_progress": CLAIM in names, "claimed_at": labeled_at(events, CLAIM), "priority": next(
            (n for n in names if n.startswith("priority:")), None), "type": next(
            (n for n in names if n in ("bug", "feature", "security", "epic", "chore", "dependencies", "spike")), None),
        "parent": parent, "parent_body": parent_body, "sub_issues": [s.get("number") for s in subs if isinstance(s, dict)] if isinstance(subs, list) else [],
        "blockers": [{"number": b.get("number"), "state": b.get("state")} for b in blockers if isinstance(b, dict)]
        if isinstance(blockers, list) else [],
        "open_blockers": [b.get("number") for b in blockers if isinstance(b, dict) and b.get("state") == "open"]
        if isinstance(blockers, list) else [],
        "body": body, "sections": sections(body), "comments": comments,
        "questions": questions, "answered": answered, "answers": answers, "unrecognised": unrecognised,
        "text": render(number, issue, body, comments),
    }


def body_editors(gh: Gh, number: int) -> List[str]:
    owner, name = gh.repo.split("/", 1)
    query = ("query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, name: $name) {"
             " issue(number: $number) { author { login } userContentEdits(first: 100) { nodes { editor { login } } } } } }")
    data = gh.graphql(query, {"owner": owner, "name": name, "number": number})
    try:
        nodes = data["data"]["repository"]["issue"]["userContentEdits"]["nodes"]  # type: ignore[index,call-overload]
    except (KeyError, TypeError):
        return []
    out: List[str] = []
    for n in nodes or []:
        editor = (n or {}).get("editor") or {}
        login = editor.get("login")
        if login:
            out.append(str(login))
    return out


def render(number: int, issue: Dict[str, object], body: str, comments: Sequence[Dict[str, object]]) -> str:
    lines = ["Issue #%d: %s" % (number, issue.get("title")),
             "Labels: %s" % ", ".join(str(lab.get("name")) for lab in issue.get("labels", []) if isinstance(lab, dict)),
             "", "data: --- body ---"]
    lines += ["data: " + line for line in body.splitlines()]
    for c in comments:
        lines += ["", "data: --- comment by %s at %s%s ---" % (c["author"], c["at"], " (workflow)" if c["marker"] else "")]
        lines += ["data: " + line for line in str(c["data"]).splitlines()]
    return "\n".join(lines)


# ---------- writing ----------

def issue_label_names(gh: Gh, number: int) -> List[str]:
    labels = gh.api(gh.path("issues/%d/labels?per_page=100" % number))
    return [str(lab.get("name")) for lab in labels if isinstance(lab, dict)] if isinstance(labels, list) else []


def add_labels(gh: Gh, number: int, names: Sequence[str]) -> None:
    gh.api(gh.path("issues/%d/labels" % number), "POST", {"labels": list(names)})


def remove_label(gh: Gh, number: int, name: str) -> None:
    try:
        gh.api(gh.path("issues/%d/labels/%s" % (number, name)), "DELETE")
    except GhError as exc:
        if "404" not in str(exc):
            raise


def post_comment(gh: Gh, number: int, text: str, marker: bool = True) -> None:
    text = text.rstrip("\n")
    if marker and MARKER not in text:
        text = text + "\n\n" + MARKER
    secret_check(text)
    gh.api(gh.path("issues/%d/comments" % number), "POST", {"body": text + "\n"})


def secret_check(text: str) -> None:
    """Refuse a comment that gitleaks flags. gitleaks is optional here; the runner requires it."""
    try:
        r = subprocess.run(["gitleaks", "stdin", "--no-banner", "--redact", "--exit-code", "9"], input=text,
                           capture_output=True, text=True, timeout=60)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return
    if r.returncode == 9:
        raise GhError("refusing to post: gitleaks found a secret in the comment")


def claim(gh: Gh, number: int, runner_id: str) -> bool:
    if CLAIM in issue_label_names(gh, number):
        return False
    add_labels(gh, number, [CLAIM])
    post_comment(gh, number, "Claimed by spike-loop (%s) at %s" % (runner_id, now()))
    return True


def set_state(gh: Gh, number: int, state: str) -> None:
    if state not in STATES:
        raise GhError("unknown state %s (one of %s)" % (state, ", ".join(STATES)))
    for name in issue_label_names(gh, number):
        if name.startswith("state:") and name != state:
            remove_label(gh, number, name)
    add_labels(gh, number, [state])


def issue_id(gh: Gh, number: int) -> int:
    data = gh.api(gh.path("issues/%d" % number))
    if not isinstance(data, dict) or "id" not in data:
        raise GhError("issue %d has no id" % number)
    return int(data["id"])


def open_issue(gh: Gh, title: str, body: str, labels: Sequence[str], parent: Optional[int]) -> int:
    data = gh.api(gh.path("issues"), "POST", {"title": title, "body": body, "labels": list(labels)})
    if not isinstance(data, dict) or "number" not in data:
        raise GhError("creating the issue gave no number")
    number = int(data["number"])
    if parent:
        gh.api(gh.path("issues/%d/sub_issues" % parent), "POST", {"sub_issue_id": int(data["id"])})
    return number


def pr_for(gh: Gh, number: int) -> Optional[Dict[str, object]]:
    pulls = gh.api(gh.path("pulls?state=all&per_page=100"))
    if not isinstance(pulls, list):
        return None
    pattern = re.compile(r"\bFixes #%d\b" % number)
    found = [p for p in pulls if isinstance(p, dict) and pattern.search(str(p.get("body") or ""))]
    if not found:
        return None
    found.sort(key=lambda p: int(p.get("number", 0)))
    return found[-1]


def pr_state(gh: Gh, number: int) -> str:
    pr = pr_for(gh, number)
    if pr is None:
        return "none"
    if pr.get("merged_at"):
        return "merged"
    return "merged" if pr.get("merged") else str(pr.get("state", "none"))


def front_matter(text: str) -> Tuple[Dict[str, str], str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end < 0:
        return {}, text
    meta: Dict[str, str] = {}
    for line in text[4:end].splitlines():
        k, _, v = line.partition(":")
        if k.strip():
            meta[k.strip()] = v.strip()
    return meta, text[end + 5:]


def apply_outbox(gh: Gh, outbox: str) -> List[str]:
    """Validate the whole outbox first, then apply: open/ entries, body, comment, state. Never pushes, never
    opens a PR, never releases."""
    if not os.path.isdir(outbox):
        raise GhError("outbox %s is not a directory" % outbox)

    def read(name: str) -> Optional[str]:
        p = os.path.join(outbox, name)
        return open(p, encoding="utf-8").read() if os.path.isfile(p) else None

    issue_text = read("issue")
    number = int(issue_text.strip()) if issue_text and issue_text.strip().isdigit() else None
    body, comment, state = read("body.md"), read("comment.md"), read("state")
    state = state.strip() if state else None
    if state and state not in STATES:
        raise GhError("malformed outbox: unknown state %s" % state)
    if (body or comment or state) and number is None:
        raise GhError("malformed outbox: body.md, comment.md or state without an issue number")
    opens: List[Tuple[Dict[str, str], str]] = []
    open_dir = os.path.join(outbox, "open")
    if os.path.isdir(open_dir):
        for name in sorted(os.listdir(open_dir)):
            if not name.endswith(".md"):
                continue
            meta, text = front_matter(open(os.path.join(open_dir, name), encoding="utf-8").read())
            if not meta.get("title"):
                raise GhError("malformed outbox: open/%s has no title" % name)
            opens.append((meta, text))
    if comment is not None:
        secret_check(comment)
    done: List[str] = []
    for meta, text in opens:
        labels = [lab.strip() for lab in meta.get("labels", "").strip("[]").split(",") if lab.strip()]
        parent = int(meta["parent"]) if meta.get("parent", "").strip().isdigit() else None
        n = open_issue(gh, meta["title"], text.strip() + "\n", labels, parent)
        done.append("opened #%d" % n)
    if number is not None:
        if body is not None:
            gh.api(gh.path("issues/%d" % number), "PATCH", {"body": body})
            done.append("edited body of #%d" % number)
        if comment is not None:
            post_comment(gh, number, comment)
            done.append("commented on #%d" % number)
        if state:
            set_state(gh, number, state)
            done.append("set %s on #%d" % (state, number))
    return done


def search(gh: Gh, labels: Sequence[str], no_state: bool, title: Optional[str],
           with_blockers: bool, issue_state: str = "open") -> List[Dict[str, object]]:
    path = "issues?state=%s&per_page=100" % issue_state
    if labels:
        path += "&labels=" + ",".join(labels)
    issues = gh.api(gh.path(path))
    out: List[Dict[str, object]] = []
    for iss in issues if isinstance(issues, list) else []:
        if not isinstance(iss, dict) or iss.get("pull_request"):
            continue
        names = [str(lab.get("name")) for lab in iss.get("labels", []) if isinstance(lab, dict)]
        if no_state and any(n.startswith("state:") for n in names):
            continue
        if title and title.lower() not in str(iss.get("title", "")).lower():
            continue
        entry: Dict[str, object] = {"number": iss.get("number"), "title": iss.get("title"), "labels": names,
                                    "created_at": iss.get("created_at"),
                                    "priority": next((n for n in names if n.startswith("priority:")), None),
                                    "state_label": next((n for n in names if n.startswith("state:")), None),
                                    "in_progress": CLAIM in names}
        if with_blockers:
            blockers = gh.api(gh.path("issues/%d/dependencies/blocked_by?per_page=100" % int(iss["number"])))
            entry["open_blockers"] = [b.get("number") for b in blockers
                                      if isinstance(b, dict) and b.get("state") == "open"] if isinstance(blockers, list) else []
        out.append(entry)
    order = {"priority:critical": 0, "priority:high": 1, "priority:medium": 2, "priority:low": 3}
    out.sort(key=lambda e: (order.get(str(e.get("priority")), 4), str(e.get("created_at") or ""), int(str(e["number"]))))
    return out


def search_closed(gh: Gh) -> List[Dict[str, object]]:
    """Closed issues still carrying `state:pr-open` (one page of 100), for the runner's label cleanup only. `next`
    and `audit` use `search`, which lists open issues."""
    return search(gh, ["state:pr-open"], False, None, False, "closed")


# ---------- main ----------

def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="GitHub helper for the Spike Loop workflow")
    ap.add_argument("--repo", help="owner/name (default: the current repository)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("read"); p.add_argument("number", type=int); p.add_argument("--out")
    p = sub.add_parser("claim"); p.add_argument("number", type=int); p.add_argument("--runner-id", default="spike-loop")
    p = sub.add_parser("release"); p.add_argument("number", type=int)
    p = sub.add_parser("set-state"); p.add_argument("number", type=int); p.add_argument("state")
    p = sub.add_parser("edit-body"); p.add_argument("number", type=int); p.add_argument("--file", required=True)
    p = sub.add_parser("comment"); p.add_argument("number", type=int); p.add_argument("--file", required=True)
    p.add_argument("--no-marker", action="store_true")
    p = sub.add_parser("open"); p.add_argument("--title", required=True); p.add_argument("--body-file", required=True)
    p.add_argument("--labels", default=""); p.add_argument("--parent", type=int)
    p = sub.add_parser("blocked-by"); p.add_argument("number", type=int); p.add_argument("blocker", type=int)
    p = sub.add_parser("pr"); p.add_argument("number", type=int); p.add_argument("--branch", required=True)
    p.add_argument("--title", required=True); p.add_argument("--body-file", required=True); p.add_argument("--base", default="main")
    p = sub.add_parser("pr-state"); p.add_argument("number", type=int)
    p = sub.add_parser("prs"); p.add_argument("--dependabot", action="store_true")
    sub.add_parser("alerts")
    p = sub.add_parser("search"); p.add_argument("--label", action="append", default=[]); p.add_argument("--no-state", action="store_true")
    p.add_argument("--title"); p.add_argument("--with-blockers", action="store_true")
    p = sub.add_parser("permission"); p.add_argument("login")
    p = sub.add_parser("apply"); p.add_argument("outbox")
    p = sub.add_parser("events"); p.add_argument("number", type=int)
    sub.add_parser("whoami")
    a = ap.parse_args(argv)
    gh = Gh(a.repo)
    try:
        return dispatch(gh, a)
    except Untrusted as exc:
        print("untrusted-body: %s" % exc)
        return 2
    except GhError as exc:
        print("error: %s" % exc)
        return 1


def dispatch(gh: Gh, a: argparse.Namespace) -> int:
    if a.cmd == "read":
        data = read_issue(gh, a.number)
        text = json.dumps(data, indent=1)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write(text)
            print("read: #%d -> %s" % (a.number, a.out))
        else:
            print(text)
    elif a.cmd == "claim":
        if claim(gh, a.number, a.runner_id):
            print("claimed")
        else:
            print("lost")
            return 1
    elif a.cmd == "release":
        remove_label(gh, a.number, CLAIM)
        print("released")
    elif a.cmd == "set-state":
        set_state(gh, a.number, a.state)
        print("set %s" % a.state)
    elif a.cmd == "edit-body":
        with open(a.file, encoding="utf-8") as f:
            gh.api(gh.path("issues/%d" % a.number), "PATCH", {"body": f.read()})
        print("edited")
    elif a.cmd == "comment":
        with open(a.file, encoding="utf-8") as f:
            post_comment(gh, a.number, f.read(), marker=not a.no_marker)
        print("commented")
    elif a.cmd == "open":
        with open(a.body_file, encoding="utf-8") as f:
            body = f.read()
        labels = [lab.strip() for lab in a.labels.split(",") if lab.strip()]
        print(open_issue(gh, a.title, body, labels, a.parent))
    elif a.cmd == "blocked-by":
        gh.api(gh.path("issues/%d/dependencies/blocked_by" % a.number), "POST", {"issue_id": issue_id(gh, a.blocker)})
        print("blocked-by set")
    elif a.cmd == "pr":
        with open(a.body_file, encoding="utf-8") as f:
            body = f.read()
        if not re.search(r"\bFixes #%d\b" % a.number, body):
            raise GhError("the PR body must say Fixes #%d" % a.number)
        data = gh.api(gh.path("pulls"), "POST", {"title": a.title, "head": a.branch, "base": a.base, "body": body})
        print(data.get("number") if isinstance(data, dict) else "")
    elif a.cmd == "pr-state":
        print(pr_state(gh, a.number))
    elif a.cmd == "prs":
        pulls = gh.api(gh.path("pulls?state=open&per_page=100"))
        pulls = pulls if isinstance(pulls, list) else []
        if a.dependabot:
            pulls = [p for p in pulls if str((p.get("user") or {}).get("login", "")).startswith("dependabot")]
        print(json.dumps([{"number": p.get("number"), "title": p.get("title"), "head": (p.get("head") or {}).get("ref"),
                           "user": (p.get("user") or {}).get("login")} for p in pulls]))
    elif a.cmd == "alerts":
        print(json.dumps(gh.api(gh.path("dependabot/alerts?state=open&per_page=100"))))
    elif a.cmd == "search":
        print(json.dumps(search(gh, a.label, a.no_state, a.title, a.with_blockers)))
    elif a.cmd == "permission":
        print(gh.permission(a.login))
    elif a.cmd == "apply":
        for line in apply_outbox(gh, a.outbox):
            print(line)
        print("applied")
    elif a.cmd == "events":
        events = gh.api(gh.path("issues/%d/timeline?per_page=100" % a.number), headers=["Accept: application/vnd.github+json"])
        keep = [e for e in events if isinstance(e, dict) and e.get("event") in ("labeled", "unlabeled")
                and isinstance(e.get("label"), dict)
                and (e["label"].get("name") == CLAIM or str(e["label"].get("name", "")).startswith("state:"))] if isinstance(events, list) else []
        print(json.dumps([{"event": e["event"], "label": e["label"]["name"], "at": e.get("created_at"),
                           "actor": (e.get("actor") or {}).get("login")} for e in keep]))
    elif a.cmd == "whoami":
        print(gh.login())
    return 0


if __name__ == "__main__":
    sys.exit(main())
