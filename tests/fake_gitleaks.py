#!/usr/bin/env python3
"""A stand-in for `gitleaks`, used by the runner tests (#167). FAKE_GL_MODE chooses what `gitleaks git` does:

  clean     exits 0.
  findings  exits 2 and writes a JSON report with one finding: rule FAKE_GL_RULE, file FAKE_GL_FILE, and a Secret.
  error     exits 1 (gitleaks exits 1 for an error when --exit-code is not given).
  missing   exits 127.
  noreport  exits 2 and writes no report.

`gitleaks stdin` (the comment check in gh_issue.py) always exits 0. Every call is appended to FAKE_GL_LOG as one JSON
line with its argv and working directory.
"""
import json
import os
import sys


def main():
    argv = sys.argv[1:]
    log = os.environ.get("FAKE_GL_LOG")
    if log:
        with open(log, "a") as f:
            f.write(json.dumps({"argv": argv, "cwd": os.getcwd()}) + "\n")
    if argv[:1] == ["stdin"]:
        sys.stdin.read()
        return 0
    mode = os.environ.get("FAKE_GL_MODE", "clean")
    if mode == "clean":
        return 0
    if mode == "error":
        return 1
    if mode == "missing":
        return 127
    if mode == "findings":
        path = argv[argv.index("--report-path") + 1]
        with open(path, "w") as f:
            json.dump([{"RuleID": os.environ.get("FAKE_GL_RULE", "generic-api-key"),
                        "File": os.environ.get("FAKE_GL_FILE", "config.txt"), "Secret": "SUPERSECRETVALUE"}], f)
    return 2


if __name__ == "__main__":
    sys.exit(main())
