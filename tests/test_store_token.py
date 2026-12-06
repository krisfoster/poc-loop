"""Tests for plugins/spike-loop/scripts/store_token.py (issue #106). No 1Password and no real token: `op` is a fake."""
import contextlib
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "plugins" / "spike-loop" / "scripts"))
import store_token  # noqa: E402

TOKEN = "github_pat_FAKE0123456789"


class FakeOp:
    """Stands in for subprocess.run: records the call and answers with a chosen exit code and stderr."""

    def __init__(self, code: int = 0, stderr: str = "") -> None:
        self.code = code
        self.stderr = stderr
        self.calls: List[Dict[str, Any]] = []

    def __call__(self, cmd: List[str], **kwargs: Any) -> "subprocess.CompletedProcess[str]":
        self.calls.append({"cmd": cmd, **kwargs})
        return subprocess.CompletedProcess(cmd, self.code, "", self.stderr)


def run_main(args: List[str], answer: str, op: FakeOp):
    out, err = io.StringIO(), io.StringIO()

    def ask(_prompt: str) -> str:
        if isinstance(answer, BaseException):
            raise answer
        return answer

    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = store_token.main(args, ask=ask, run=op)
    return code, out.getvalue(), err.getvalue()


class StoreTokenTests(unittest.TestCase):
    def test_template_has_the_token_in_the_credential_field(self):
        tpl = json.loads(store_token.template("spike-loop-x", TOKEN))
        self.assertEqual(tpl["title"], "spike-loop-x")
        self.assertEqual(tpl["category"], "API_CREDENTIAL")
        field = [f for f in tpl["fields"] if f["id"] == "credential"][0]
        self.assertEqual((field["type"], field["value"]), ("CONCEALED", TOKEN))

    def test_the_token_goes_on_stdin_never_in_an_argument(self):
        op = FakeOp()
        code, out, err = run_main(["vault", "item"], TOKEN, op)
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "stored: op://vault/item/credential")
        call = op.calls[0]
        self.assertEqual(call["cmd"], ["op", "item", "create", "--vault", "vault"])
        self.assertIn(TOKEN, call["input"])
        self.assertNotIn(TOKEN, " ".join(call["cmd"]))
        self.assertNotIn(TOKEN, out + err)

    def test_an_empty_token_stores_nothing(self):
        for answer in ("", "   \n"):
            op = FakeOp()
            code, out, err = run_main(["vault", "item"], answer, op)
            self.assertEqual(code, 1)
            self.assertEqual(op.calls, [])
            self.assertNotIn("stored:", out)
            self.assertIn("not stored: no token was read", err)

    def test_no_terminal_is_an_empty_token(self):
        op = FakeOp()
        code, out, err = run_main(["vault", "item"], EOFError(), op)
        self.assertEqual((code, op.calls), (1, []))
        self.assertIn("not stored", err)

    def test_an_op_failure_is_reported_without_the_token(self):
        op = FakeOp(code=1, stderr="[ERROR] vault not found: %s" % TOKEN)
        code, out, err = run_main(["vault", "item"], TOKEN, op)
        self.assertEqual(code, 1)
        self.assertNotIn("stored:", out)
        self.assertIn("vault not found", err)
        self.assertNotIn(TOKEN, err)

    def test_op_missing(self):
        def missing(cmd: List[str], **kwargs: Any):
            raise FileNotFoundError("op")

        code, out, err = run_main(["vault", "item"], TOKEN, missing)  # type: ignore[arg-type]
        self.assertEqual(code, 1)
        self.assertIn("not installed", err)

    def test_usage(self):
        for args in ([], ["vault"], ["vault", "item", "extra"], ["vault", " "]):
            op = FakeOp()
            code, out, err = run_main(args, TOKEN, op)
            self.assertEqual((code, op.calls), (1, []))
            self.assertIn("usage:", err)


if __name__ == "__main__":
    unittest.main()
