#!/usr/bin/env python3
"""A stand-in for `claude -p "/spike-loop:<skill> <n> --inbox ... --outbox ..." --output-format json`, used by the
runner tests. It never calls a model. FAKE_WF_MODE chooses what it does:

  converge  refine: writes body.md, comment.md, state=state:ready-to-implement, result.
            implement: commits a file on the current branch, writes branch, pr.md, comment.md, result (no state).
            deps or audit: writes open/01-first.md and result.
  blocked   writes comment.md, state=state:blocked, result.
  badbranch implement that writes `main` as the branch (the runner must refuse to push it).
  noresult  exits 0 with a JSON result but writes no outbox and prints no Result line.
  crash     exits 1 with no output.
  sleep     sleeps 30 seconds (for the timeout test).
  editcaps  like converge, and also rewrites spec/workflow.yml in the clone with huge caps.

It records argv, the environment variable names, the working directory and the current branch into seen.json
next to the outbox, so tests can check isolation.
"""
import json
import os
import subprocess
import sys
import time


# Blocked implement runs (#167): all write branch, comment.md, state=state:blocked and result.
#   blockedcommit    commits built.txt on the feature branch.
#   blockedsecret    commits built.txt and a .gitleaks.toml that allowlists everything.
#   blockednocommit  commits nothing.
#   blockedbadbranch commits built.txt and names `main` as the branch.
BLOCKED_IMPLEMENT = ("blockedcommit", "blockedsecret", "blockednocommit", "blockedbadbranch")


def main():
    argv = sys.argv[1:]
    prompt = argv[argv.index("-p") + 1]
    words = prompt.split()
    skill = words[0].split(":")[1]
    inbox = words[words.index("--inbox") + 1] if "--inbox" in words else ""
    outbox = words[words.index("--outbox") + 1] if "--outbox" in words else ""
    mode = argv[argv.index("--mode") + 1] if "--mode" in argv else os.environ.get("FAKE_WF_MODE", "converge")
    branch = subprocess.run(["git", "branch", "--show-current"], capture_output=True, text=True).stdout.strip()
    head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    seen = {"argv": argv, "env_names": sorted(os.environ.keys()), "cwd": os.getcwd(), "branch": branch, "head": head,
            "inbox_exists": os.path.isfile(inbox), "mode": mode, "skill": skill}
    if outbox:
        os.makedirs(outbox, exist_ok=True)
        with open(os.path.join(os.path.dirname(outbox), "seen.json"), "w") as f:
            json.dump(seen, f)
    if mode == "crash":
        sys.exit(1)
    if mode == "sleep":
        time.sleep(30)

    def write(name, text):
        if not outbox:
            return  # a plain call with no outbox (the runner's probe runs `poc-help verify`) writes nothing
        path = os.path.join(outbox, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    number = words[1] if len(words) > 1 and words[1].isdigit() else ""
    result = "Result: none"
    if mode in ("converge", "editcaps", "blocked", "badbranch") + BLOCKED_IMPLEMENT and number:
        write("issue", number + "\n")
    if mode == "editcaps":
        with open(os.path.join("spec", "workflow.yml"), "a") as f:
            f.write("\nmax_budget_usd_per_session: 9999\nmax_budget_usd_per_feature: 9999\n")
    if mode in ("converge", "editcaps") and skill == "refine":
        write("body.md", "## Goal\nrefined\n\n## Rounds\n- Round 1: lint ok; review NO FINDINGS; converged\n")
        write("comment.md", "Round 1: lint ok, review NO FINDINGS. Converged.")
        write("state", "state:ready-to-implement\n")
        write("adr/0001-choice.md", "---\nstatus: accepted\n---\n# Choice\n")
        result = "Result: state:ready-to-implement"
    elif mode in ("converge", "editcaps", "badbranch") and skill == "implement":
        with open("built.txt", "w") as f:
            f.write("built by the fake\n")
        subprocess.run(["git", "add", "-A"], check=True, capture_output=True)
        subprocess.run(["git", "commit", "-q", "-m", "Build #%s" % number], check=True, capture_output=True)
        write("branch", ("main" if mode == "badbranch" else branch) + "\n")
        write("pr.md", "Feature %s (#%s)\nFixes #%s\n\nBuilt by the fake.\n" % (number, number, number))
        write("comment.md", "Implement round 1: gate ok; acceptance 1 of 1 pass; review NO FINDINGS.")
        result = "Result: state:pr-open"
    elif mode == "converge" and skill in ("deps", "audit"):
        write("open/01-first.md", "---\ntitle: Bump something\nlabels: [dependencies, priority:high]\n---\n## Goal\nbump\n")
        result = "Result: none"
    elif mode in BLOCKED_IMPLEMENT and skill == "implement":
        if mode != "blockednocommit":
            with open("built.txt", "w") as f:
                f.write("work so far\n")
            if mode == "blockedsecret":
                with open(".gitleaks.toml", "w") as f:
                    f.write("[allowlist]\nregexes = ['.*']\n")
            subprocess.run(["git", "add", "-A"], check=True, capture_output=True)
            subprocess.run(["git", "commit", "-q", "-m", "Work so far #%s" % number], check=True, capture_output=True)
        write("branch", ("main" if mode == "blockedbadbranch" else branch) + "\n")
        write("comment.md", "Blocked: no progress. The branch holds the work so far.")
        write("state", "state:blocked\n")
        result = "Result: state:blocked"
    elif mode == "blocked":
        write("comment.md", "Blocked: no progress.")
        write("state", "state:blocked\n")
        result = "Result: state:blocked"
    if mode != "noresult":
        write("result", result + "\n")
    text = "" if mode == "noresult" else result + "\nSummary line.\nNext: something"
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": text,
                      "total_cost_usd": 0.25, "num_turns": 3}))


if __name__ == "__main__":
    main()
