#!/usr/bin/env python3
"""A stand-in for the `sbx` CLI, used by the eval sandbox tests. It never starts a sandbox.

`exec` runs the command on this machine, in the given directory, with an environment like a real sandbox's: proxy
variables the harness must keep and variables it must drop. Every call is appended to $FAKE_SBX_LOG as one JSON line.
$FAKE_SBX_FAIL names a verb (`version`, `ls`, `create`, `rm`) that exits 1. An `exec` whose command has an
argument equal to $FAKE_SBX_EXEC_125 exits 125, as sbx does when it cannot run a command.

Network: a session exec (one with -p) adds one request to each host in $FAKE_SBX_REACH (comma-separated) and in
$FAKE_SBX_BLOCK, kept in $FAKE_SBX_LOG.net.json and returned by `policy log NAME --json`. Setup commands add to
$FAKE_SBX_SETUP_REACH, so a test can tell traffic outside the session apart. `policy check network` allows the
host unless $FAKE_SBX_DEFAULT_DENY is set, and fails as an uninitialised policy does with $FAKE_SBX_POLICY_UNSET.
"""
import json
import os
import subprocess
import sys

SANDBOX_ENV = {"HTTPS_PROXY": "http://proxy.fake:3128", "NO_PROXY": "localhost", "GH_TOKEN": "fake-gh-token",
               "CLAUDE_MODEL": "fake-model-override", "PATH": os.environ.get("PATH", "")}


def _net_path():
    log = os.environ.get("FAKE_SBX_LOG")
    return log + ".net.json" if log else None


def _net_add(name, kind, hosts):
    p = _net_path()
    if not p or not hosts:
        return
    state = json.load(open(p)) if os.path.exists(p) else {}
    box = state.setdefault(name, {"allowed": {}, "blocked": {}})
    for h in hosts.split(","):
        box[kind][h] = box[kind].get(h, 0) + 1
    json.dump(state, open(p, "w"))


def main():
    argv = sys.argv[1:]
    log = os.environ.get("FAKE_SBX_LOG")
    if log:
        with open(log, "a") as f:
            f.write(json.dumps(argv) + "\n")
    verb = argv[0] if argv else ""
    if verb == os.environ.get("FAKE_SBX_FAIL"):
        sys.stderr.write("fake sbx: %s failed\n" % verb)
        sys.exit(1)
    if verb == "version":
        print("sbx version v0.0.0-fake")
    elif verb == "ls":
        print("[]")
    elif verb in ("create", "rm", "stop"):
        pass
    elif argv[:3] == ["policy", "check", "network"] and os.environ.get("FAKE_SBX_POLICY_UNSET"):
        sys.stderr.write("error: global network policy has not been initialized\n")
        sys.exit(1)
    elif argv[:3] == ["policy", "check", "network"]:
        print(json.dumps({"allowed": not os.environ.get("FAKE_SBX_DEFAULT_DENY"), "target": argv[-1]}))
    elif argv[:2] == ["policy", "log"]:
        if os.environ.get("FAKE_SBX_FAIL") == "policy-log":
            sys.exit(1)
        name = argv[2]
        p = _net_path()
        box = (json.load(open(p)) if p and os.path.exists(p) else {}).get(name, {"allowed": {}, "blocked": {}})
        print(json.dumps({kind: [{"sandbox_id": name, "host": h, "count": n} for h, n in box[kind].items()]
                          for kind in ("allowed", "blocked")}))
    elif verb == "exec":
        rest = argv[1:]
        cwd = None
        if rest[:1] == ["-w"]:
            cwd, rest = rest[1], rest[2:]
        name, cmd = rest[0], rest[1:]
        if not name.startswith(("spike-eval-", "spike-loop-")) or os.environ.get("FAKE_SBX_EXEC_125") in cmd:
            sys.exit(125)
        if any("update-ca-certificates" in a for a in cmd):
            sys.exit(0)  # the trust-store update needs root in a real sandbox; here it is only logged
        if "-p" in cmd:
            _net_add(name, "allowed", os.environ.get("FAKE_SBX_REACH"))
            _net_add(name, "blocked", os.environ.get("FAKE_SBX_BLOCK"))
        else:
            _net_add(name, "allowed", os.environ.get("FAKE_SBX_SETUP_REACH"))
        try:
            sys.exit(subprocess.run(cmd, cwd=cwd, env=SANDBOX_ENV).returncode)
        except OSError:
            sys.exit(127)
    else:
        sys.exit(2)


if __name__ == "__main__":
    main()
