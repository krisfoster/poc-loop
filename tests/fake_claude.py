#!/usr/bin/env python3
"""A stand-in for `claude -p ... --output-format stream-json`, used by the eval harness tests.

The behaviour is chosen by a MODE:<name> token at the start of the prompt. It never calls a model.
It records what it saw (argv, which environment variables exist, the plugin directory contents)
into files in its working directory so the tests can check isolation.
"""
import json
import os
import shutil
import sys
import time


def emit(obj):
    print(json.dumps(obj), flush=True)


def plugin_command(argv):
    """`plugin marketplace add <path>` and `plugin install <id>`, for a local-path marketplace only. Install copies
    the marketplace into the config's plugin cache and records it in installed_plugins.json, as Claude Code does.
    A source that is not a directory fails, like an unreachable marketplace."""
    plugins = os.path.join(os.environ["CLAUDE_CONFIG_DIR"], "plugins")
    os.makedirs(plugins, exist_ok=True)
    record = os.path.join(plugins, "fake_marketplace")
    with open(os.path.join(plugins, "fake_calls.log"), "a") as f:
        f.write(" ".join(argv) + " | token set: %s\n" % bool(os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")))
    if argv[:3] == ["plugin", "marketplace", "add"]:
        if not os.path.isdir(argv[3]):
            sys.stderr.write("Failed to add marketplace: %s\n" % argv[3])
            sys.exit(1)
        with open(record, "w") as f:
            f.write(argv[3])
        return
    if argv[:2] == ["plugin", "install"]:
        market = open(record).read()
        with open(os.path.join(market, ".claude-plugin", "marketplace.json")) as f:
            entry = next(p for p in json.load(f)["plugins"] if p["name"] == argv[2].split("@")[0])
        source = os.path.normpath(os.path.join(market, entry["source"]))  # relative to the marketplace root
        with open(os.path.join(source, ".claude-plugin", "plugin.json")) as f:
            version = json.load(f)["version"]
        dest = os.path.join(plugins, "cache", "spike-loop", "spike-loop", version)
        shutil.copytree(source, dest, ignore=shutil.ignore_patterns(".git"))
        with open(os.path.join(plugins, "installed_plugins.json"), "w") as f:
            json.dump({"version": 2, "plugins": {argv[2]: [{"scope": "user", "installPath": dest, "version": version,
                                                           "gitCommitSha": "f" * 40}]}}, f)
        return
    sys.exit(2)


def main():
    argv = sys.argv[1:]
    if argv[:1] == ["plugin"]:
        plugin_command(argv)
        return
    prompt = argv[argv.index("-p") + 1] if "-p" in argv else ""
    mode = prompt.split()[0].replace("MODE:", "") if prompt.startswith("MODE:") else "ok"
    plugin_dir = argv[argv.index("--plugin-dir") + 1] if "--plugin-dir" in argv else ""

    seen = {
        "argv": argv,
        "env_names": sorted(os.environ.keys()),
        "home": os.environ.get("HOME"),
        "has_oauth_token": bool(os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")),
        "plugin_top_level": sorted(os.listdir(plugin_dir)) if plugin_dir and os.path.isdir(plugin_dir) else [],
        "python3_found": shutil.which("python3") is not None,
        "python_found": shutil.which("python") is not None,
        "git_found": shutil.which("git") is not None,
        # For the env and path_prepend case fields: the session's PATH, where gh resolves on it, and the values
        # of the SPIKE_* variables (no other value is recorded, so a token can never land in a test file).
        "path": os.environ.get("PATH", ""),
        "gh_path": shutil.which("gh"),
        "spike_env": {k: v for k, v in os.environ.items() if k.startswith("SPIKE_")},
    }
    with open("seen.json", "w") as f:
        json.dump(seen, f)
    with open("env.log", "a") as f:  # one line per session, since seen.json keeps only the last session's
        f.write(json.dumps({"prompt": prompt, "spike_env": seen["spike_env"]}) + "\n")
    # Cold-start runs: one line per session, saying whether a note left in the config dir by an earlier
    # session is still there (it must not be: the graded session starts with a fresh config).
    memo = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR", ""), "projects", "memo.txt")
    with open("sessions.log", "a") as f:
        f.write("%s | memo: %s\n" % (prompt, os.path.exists(memo)))
    if mode == "remember":
        os.makedirs(os.path.dirname(memo), exist_ok=True)
        with open(memo, "w") as f:
            f.write("from the first session\n")

    token = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "")
    if mode == "editplugin":  # a run that writes into the plugin it was given
        with open(os.path.join(plugin_dir, "scripts", "check-prereqs"), "a") as fh:
            fh.write("# changed by a run\n")
    if mode == "crash":
        sys.exit(1)  # no output at all, like a bad token or a CLI error
    if mode == "stderrleak":
        sys.stderr.write(token + "y" * 495)  # the last 500 characters start inside the token

    init = {"type": "system", "subtype": "init", "claude_code_version": "9.9.9-fake", "apiKeySource": "none",
            "tools": ["Bash", "Read", "Edit"], "mcp_servers": [],
            "plugins": [{"name": "spike-loop"}, {"name": "cc-plugin-privacy"}],
            "agents": ["claude", "Explore", "spike-loop:researcher"],
            "skills": ["spike-loop:poc-log", "debug"],
            "memory_paths": {"auto": os.path.join(os.environ.get("CLAUDE_CONFIG_DIR", ""), "projects", "x", "memory") + "/"},
            "cwd": os.getcwd(), "session_id": "fake"}
    if mode == "mcp":
        init["mcp_servers"] = [{"name": "some-connector"}]
    if mode == "badskill":
        init["skills"].append("my-own-user-skill")
    if mode == "outside":
        init["memory_paths"] = {"auto": "/somewhere/else/memory/"}
    emit(init)
    if mode == "sleep":
        time.sleep(30)
    if mode == "garbage":
        print("this line is not json", flush=True)

    cmd = "echo " + token if mode == "leak" else "date"
    emit({"type": "assistant", "message": {"model": "fake-model", "content": [
        {"type": "tool_use", "name": "Bash", "input": {"command": cmd}}]}})
    emit({"type": "assistant", "parent_tool_use_id": "x", "message": {"model": "fake-model", "content": [
        {"type": "tool_use", "name": "Read", "input": {"file_path": "LOG.md"}}]}})

    if mode != "nowrite":
        with open("LOG.md", "a") as f:
            f.write("\n## 2026-11-25 19:00 HMAC fake entry\n- Tried: HMAC\n")

    base = {"type": "result", "is_error": False, "subtype": "success", "result": "FINAL ANSWER",
            "total_cost_usd": 0.1, "num_turns": 3, "permission_denials": [],
            "usage": {"input_tokens": 1, "output_tokens": 2}, "modelUsage": {"fake-model": {"costUSD": 0.1}},
            "subagent_stats": {"spawned": 0}, "result_index": 0}
    if "--resume" in argv:  # a follow-up turn: say which session and message it answered
        base["result"] = "REPLY to %s: %s" % (argv[argv.index("--resume") + 1], prompt)
    if mode == "budget":
        base.update(is_error=True, subtype="error_max_budget_usd", terminal_reason="budget_exhausted", result="")
    if mode == "twores":
        emit(dict(base, result="STALE FIRST", result_index=0))
        base["result_index"] = 1
    if mode == "denial":
        base["permission_denials"] = [{"tool_name": "Bash", "tool_input": {"command": "printf x"}}]
    if mode == "leak":
        base["result"] = "the token is " + token
        base["permission_denials"] = [{"tool_name": "Bash", "tool_input": {"command": "echo " + token}}]
    emit(base)


if __name__ == "__main__":
    main()
