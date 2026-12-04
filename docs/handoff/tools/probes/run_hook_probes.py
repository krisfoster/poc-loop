"""Probes H1 to H3 for issue #28 (a SessionStart hook for the staleness check). Paid, single runs, Haiku.

P4 and P4b (run_probes.py) loaded the hook with --plugin-dir. These install a throwaway plugin from a
local marketplace into an isolated config, as a user would, and start the session without
--plugin-dir. The plugin's hook records its working directory, environment and stdin to a file in
--work, then runs the hook script
(the #28 prototype, since shipped as scripts/session_state.py, run with --plain).

- H1: startup, a PoC repo with a fresh State, the session started in a subdirectory.
- H2: startup, a plain directory (the hook must print nothing).
- H1b: as H1, asked directly about hook text. H1c: as H1, the hook prints JSON additionalContext.
- H1s: as H1 on Sonnet.
- H3: stream-json with /clear in the same PoC repo (the clear matcher, installed).

Isolation and the token as in run_probes.py (the token is never printed or saved).
Usage: python3 run_hook_probes.py --work DIR --out DIR --evals-repo PATH [--only H1 ...] [--dry-run]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(REPO / "docs" / "layout" / "tools" / "probes"))
sys.path.insert(0, str(HERE.parent))
import probe_run  # noqa: E402  (isolated_env, digest)
import check_git_rules as rules  # noqa: E402
from run_probes import event_types  # noqa: E402

MAX_COST = "0.10"
PROTOTYPE = REPO / "plugins" / "spike-loop" / "scripts" / "session_state.py"
DIRECT = ("Did a SessionStart hook add any text to your context? If so, quote it verbatim. "
          "If not, reply with just NONE. Do not use any tools.")
ASK = ("If your context contains a line that starts with 'Spike Loop:', repeat that line exactly. "
       "Otherwise reply with just NONE. Do not use any tools.")


def write_market(market, record):
    plugin = market / "hookprobe"
    (market / ".claude-plugin").mkdir(parents=True)
    (plugin / ".claude-plugin").mkdir(parents=True)
    (plugin / "hooks").mkdir()
    (market / ".claude-plugin" / "marketplace.json").write_text(json.dumps({
        "name": "hookprobe-market", "owner": {"name": "probe"},
        "plugins": [{"name": "hookprobe", "source": "./hookprobe", "description": "SessionStart probe"}]}))
    (plugin / ".claude-plugin" / "plugin.json").write_text(json.dumps(
        {"name": "hookprobe", "version": "0.0.1", "description": "SessionStart probe"}))
    (plugin / "hook.sh").write_text(
        '#!/bin/sh\n'
        'input=$(cat)\n'
        '{ echo "---"; echo "pwd=$(pwd)"; echo "CLAUDE_PROJECT_DIR=${CLAUDE_PROJECT_DIR-unset}";\n'
        '  echo "CLAUDE_PLUGIN_ROOT=${CLAUDE_PLUGIN_ROOT-unset}"; echo "stdin=$input"; } >> "%s"\n'
        'start=$(python3 -c "import time; print(time.time())")\n'
        'if [ -f "%s" ]; then python3 -I "%s" --plain | python3 -c "import json,sys; t=sys.stdin.read(); '
        'print(json.dumps({\\"hookSpecificOutput\\": {\\"hookEventName\\": \\"SessionStart\\", '
        '\\"additionalContext\\": t}}) if t else \\"\\")"; else python3 -I "%s" --plain; fi\n'
        'python3 -c "import time; print(\'elapsed=%%.3f\' %% (time.time() - $start))" >> "%s"\n'
        % (record, record.parent / "json-mode", PROTOTYPE, PROTOTYPE, record))
    hooks = {"hooks": {"SessionStart": [{"matcher": "startup|clear", "hooks": [
        {"type": "command", "command": 'sh "${CLAUDE_PLUGIN_ROOT}/hook.sh"'}]}]}}
    (plugin / "hooks" / "hooks.json").write_text(json.dumps(hooks))


def build(work):
    if work.exists():
        shutil.rmtree(str(work))
    work.mkdir(parents=True)
    cfg = work / "empty-gitconfig"
    cfg.write_text("")
    rules.ENV.update({"GIT_CONFIG_GLOBAL": str(cfg), "GIT_CONFIG_NOSYSTEM": "1",
                      "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                      "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"})
    root = rules.new_repo(str(work), "poc")
    line = rules.state_line(rules.gather(root, "new")[0], resume="/spike-loop:poc-build")
    rules.write(os.path.join(root, "poc-spec", "LOG.md"), "# Log\n\n## 2026-12-01 10:00\n- Decision: iterate\n%s\n" % line)
    rules.commit_all(root, "log")
    os.makedirs(os.path.join(root, "src"))
    rules.write(os.path.join(work, "plain", "notes.txt"))
    write_market(work / "market", work / "hook-record.txt")


def plan(work):
    clear_input = "\n".join(json.dumps({"type": "user", "message": {"role": "user", "content": c}}) for c in (
        "Reply with just OK.", "/clear", ASK)) + "\n"
    return [
        ("H1", work / "poc" / "src", ["-p", ASK, "--model", "haiku"], None),
        ("H2", work / "plain", ["-p", ASK, "--model", "haiku"], None),
        ("H1b", work / "poc" / "src", ["-p", DIRECT, "--model", "haiku"], None),
        ("H1c", work / "poc" / "src", ["-p", ASK, "--model", "haiku"], None),  # JSON additionalContext
        ("H1s", work / "poc" / "src", ["-p", ASK, "--model", "sonnet"], None),
        ("H3", work / "poc", ["-p", "--input-format", "stream-json", "--model", "haiku"], clear_input),
    ]


def install(home, market):
    env = probe_run.isolated_env(home, "")
    env.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
    for args in (["plugin", "marketplace", "add", str(market)], ["plugin", "install", "hookprobe@hookprobe-market"]):
        r = subprocess.run(["claude", *args], cwd=str(home), env=env, capture_output=True, text=True, timeout=300)
        print("  %s: exit %s %s" % (" ".join(args[:2]), r.returncode, (r.stdout + r.stderr).strip()[:200]))
        if r.returncode:
            raise SystemExit("install failed")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--evals-repo", required=True)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    work, out = Path(a.work), Path(a.out)
    build(work)
    out.mkdir(parents=True, exist_ok=True)
    runs = [r for r in plan(work) if not a.only or r[0] in a.only]
    if a.dry_run:
        print("prototype on the fixture:", subprocess.run([sys.executable, "-I", str(PROTOTYPE), "--plain", "--root",
                                                            str(work / "poc")], capture_output=True, text=True,
                                                           env=rules.ENV).stdout.strip())
        for label, cwd, argv, _ in runs:
            print(label, "| cwd:", str(cwd).replace(str(work), "<work>"), "|", " ".join(argv))
        return
    sys.path.insert(0, str(Path(a.evals_repo) / "evals"))
    from harness import runner  # noqa: E402
    token, _ = runner.load_token(Path(a.evals_repo))
    print("claude --version:", subprocess.run(["claude", "--version"], capture_output=True, text=True).stdout.strip())
    for label, cwd, argv, stdin in runs:
        home = Path(tempfile.mkdtemp(prefix="probe-home-"))
        try:
            for sub in ("cc", "xdg", "tmp"):
                (home / sub).mkdir()
            print(label)
            install(home, work / "market")
            json_mode = work / "json-mode"
            if label == "H1c":
                json_mode.write_text("")
            elif json_mode.exists():
                json_mode.unlink()
            with open(work / "hook-record.txt", "a") as fh:
                fh.write("=== %s\n" % label)
            cmd = ["claude", *argv, "--output-format", "stream-json", "--verbose", "--max-budget-usd", MAX_COST]
            p = subprocess.run(cmd, cwd=str(cwd), env=probe_run.isolated_env(home, token), input=stdin,
                               capture_output=True, text=True, timeout=300)
            stdout = p.stdout.replace(token, "[REDACTED]")
            (out / (label + ".jsonl")).write_text(stdout)
            probe_run.digest(label, stdout)
            event_types(stdout)
            if p.returncode != 0:
                print("  exit code %s, stderr tail: %s" % (p.returncode, p.stderr.replace(token, "[REDACTED]")[-300:]))
            print()
        finally:
            shutil.rmtree(str(home), ignore_errors=True)
    print("hook record:")
    print((work / "hook-record.txt").read_text().replace(str(work), "<work>"))


if __name__ == "__main__":
    main()
