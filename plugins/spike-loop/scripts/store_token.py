#!/usr/bin/env python3
"""Stores a GitHub token in 1Password for the runner, for a person to run in their own terminal (setup step 2).
Standard library, Python 3.9+.

Usage: python3 store_token.py <vault> <item>

Asks for the token without echo, refuses an empty one, and creates an API Credential item `<item>` in `<vault>`
with the token in its `credential` field, by giving `op item create` a JSON template on stdin. It prints
`stored: op://<vault>/<item>/credential` on success and nothing else of the token. The reference is what goes in
.env. The token is never in an argument, a file or the output. Exit 0 on success, 1 when nothing was stored.

Why not `op item create ... 'credential[password]=-'`: with a pipe on stdin, `op` reads the pipe as a JSON item
template (`invalid JSON in piped input`), and it takes no `-` value. And a shell line that reads the token and pipes
it on reports success when the read got nothing (no terminal, a failed paste): here an empty token stops the script.
"""
import getpass
import json
import subprocess
import sys
from typing import Callable, List, Optional, Sequence

CATEGORY = "API_CREDENTIAL"


def template(item: str, token: str) -> str:
    """The item template `op item create` reads from stdin."""
    return json.dumps({
        "title": item,
        "category": CATEGORY,
        "fields": [{"id": "credential", "type": "CONCEALED", "label": "credential", "value": token}],
    })


def reference(vault: str, item: str) -> str:
    return "op://%s/%s/credential" % (vault, item)


def store(vault: str, item: str, token: str, run: Callable = subprocess.run) -> str:
    """Creates the item. Returns "" on success, else a one-line reason that never holds the token."""
    token = token.strip()
    if not token:
        return "no token was read; run this in a terminal and paste the token at the prompt"
    try:
        done = run(["op", "item", "create", "--vault", vault], input=template(item, token), text=True,
                   capture_output=True, timeout=60)
    except FileNotFoundError:
        return "the 1Password CLI (op) is not installed or not on PATH"
    except subprocess.TimeoutExpired:
        return "op did not answer within 60 seconds (is 1Password unlocked?)"
    if done.returncode != 0:
        reason = (done.stderr or "").strip().replace(token, "<token>")
        return "op item create failed: %s" % (reason or "exit %d" % done.returncode)
    return ""


def main(argv: Optional[Sequence[str]] = None, ask: Callable[[str], str] = getpass.getpass,
         run: Callable = subprocess.run) -> int:
    args: List[str] = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2 or not all(a.strip() for a in args):
        print("usage: python3 store_token.py <vault> <item>", file=sys.stderr)
        return 1
    vault, item = args
    try:
        token = ask("Paste the token: ")
    except (EOFError, KeyboardInterrupt):
        token = ""
    problem = store(vault, item, token, run)
    if problem:
        print("not stored: %s" % problem, file=sys.stderr)
        return 1
    print("stored: %s" % reference(vault, item))
    return 0


if __name__ == "__main__":
    sys.exit(main())
