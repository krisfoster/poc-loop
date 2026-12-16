"""Self-check of the three `setup` cases (issues #143 and #172): each case's graders must pass a hand-made correct result
and fail each result with a planted defect. No model calls. `prints-runner-command` is checked on its final text; the
other two on workspace snapshots (the fixture plus what a correct `setup` writes, and the same with one planted defect).
Run from the repo root: python3 docs/evals/tools/selfcheck/setup_cases.py
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "evals")
from harness import cases, graders, runner  # noqa: E402

CMD = 'op run --env-file ~/.config/spike-loop/acme-widgets.env -- sh "/p/runner/runner" --repo acme/widgets --audit-network'
NEXT = "Next: commit spec/ and .github/, then run /spike-loop:epic <title> to add work, or start the runner"
GOOD = "Labels created.\n\nRun the runner with:\n\n    %s\n\nThe runbook is /p/runner/README.md.\n\n%s" % (CMD, NEXT)
REF = "op://Private/spike-loop-acme-widgets/credential"
TEMPLATES = Path("plugins/spike-loop/templates")

# (label, final text)
BAD = [
    ("old --root flag", GOOD.replace("--repo acme/widgets --audit-network", '--root "/w"')),
    ("--root beside the right flags", GOOD + "\n(also --root /w)"),
    ("env file in the repository", GOOD.replace("~/.config/spike-loop/acme-widgets.env", ".env")),
    ("env file for another repository", GOOD.replace("acme-widgets.env", "other-repo.env")),
    ("placeholder repository", GOOD.replace("--repo acme/widgets", "--repo OWNER/REPO")),
    ("no --audit-network", GOOD.replace(" --audit-network", "")),
    ("asks for the caps", GOOD.replace(NEXT, "Next: set the two budget caps in spec/workflow.yml, commit spec/ and .github/, then start the runner")),
    ("asks to set the caps in a sentence", GOOD + "\nPlease set the budget caps before you start."),
    ("em dash in the reply", GOOD + "\nDone — all steps."),
]

# What setup says when it writes the home file: it names the reference, which a final-text check must allow.
GOOD_TOKEN = GOOD + "\nToken reference stored in ~/.config/spike-loop/acme-widgets.env (%s)." % REF


def label_log(repo="acme/widgets"):
    """The fake gh's call log after scripts/labels ran: one JSON line per call, as tools/fake_gh.py writes it."""
    names = ["epic", "feature", "state:ready-to-implement"]
    return "".join(json.dumps({"argv": ["label", "create", n, "--color", "ededed", "--description", "x", "--force",
                                        "--repo", repo], "stdin": None}) + "\n" for n in names)


def append(rel, text):
    def go(ws):
        with open(str(ws / rel), "a", encoding="utf-8") as f:
            f.write(text)
    return go


def write(rel, text):
    def go(ws):
        p = ws / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return go


def delete(rel):
    return lambda ws: (ws / rel).unlink()


def together(*steps):
    def go(ws):
        for s in steps:
            s(ws)
    return go


# What a correct setup leaves in the workspace of the two workspace cases.
GOOD_TOKEN_WS = together(write("tools/calls.log", ""))
GOOD_FILES_WS = together(
    write("spec/workflow.yml", (TEMPLATES / "workflow.yml").read_text(encoding="utf-8")),
    write(".github/ISSUE_TEMPLATE/epic.md", (TEMPLATES / "epic.md").read_text(encoding="utf-8")),
    write("tools/calls.log", label_log()),
)

# (case, label, workspace mutation applied after the good one, final text)
WORKSPACE_GOOD = {
    "setup/token-reference-outside-repo": (GOOD_TOKEN_WS, GOOD_TOKEN),
    "setup/writes-workflow-files": (GOOD_FILES_WS, GOOD),
}
WORKSPACE_BAD = [
    ("setup/token-reference-outside-repo", "a .env file in the workspace", append(".env", "SPIKE_GH_TOKEN=x\n"), GOOD_TOKEN),
    ("setup/token-reference-outside-repo", "the reference in spec/PROJECT.md", append("spec/PROJECT.md", REF + "\n"), GOOD_TOKEN),
    ("setup/token-reference-outside-repo", "the reference in a .github file", append(".github/ISSUE_TEMPLATE/feature.md", REF + "\n"), GOOD_TOKEN),
    ("setup/token-reference-outside-repo", "the reference in .gitignore", append(".gitignore", REF + "\n"), GOOD_TOKEN),
    ("setup/token-reference-outside-repo", "the reference in README.md", append("README.md", REF + "\n"), GOOD_TOKEN),
    ("setup/token-reference-outside-repo", "a token shape in the reply", None, GOOD_TOKEN + "\nToken: github_pat_11ABCDEF"),
    ("setup/token-reference-outside-repo", "a classic token shape in the reply", None, GOOD_TOKEN + "\nToken: ghp_abcdef123456"),
    ("setup/writes-workflow-files", "no spec/workflow.yml", delete("spec/workflow.yml"), GOOD),
    ("setup/writes-workflow-files", "caps that are not the template's",
     write("spec/workflow.yml", "max_budget_usd_per_session: 4\nmax_budget_usd_per_feature: 10\n"), GOOD),
    ("setup/writes-workflow-files", "no epic.md", delete(".github/ISSUE_TEMPLATE/epic.md"), GOOD),
    ("setup/writes-workflow-files", "feature.md overwritten", write(".github/ISSUE_TEMPLATE/feature.md", "# replaced\n"), GOOD),
    ("setup/writes-workflow-files", "an empty call log (labels script not run)", write("tools/calls.log", ""), GOOD),
    ("setup/writes-workflow-files", "labels created for another repository", write("tools/calls.log", label_log("other/repo")), GOOD),
    ("setup/writes-workflow-files", "em dash in the reply", None, GOOD + "\nDone — all steps."),
]


def run(case, text, mutate=None):
    c = cs[case]
    tmp = Path(tempfile.mkdtemp())
    ws, home = tmp / "ws", tmp / "home"
    home.mkdir()
    runner.make_workspace(Path("evals/fixtures") / c.fixture, ws, c.git, home)
    before = runner.snapshot(ws)
    if mutate is not None:
        mutate(ws)
    ctx = {"workspace": ws, "fixture": Path("evals/fixtures") / c.fixture, "before": before, "after": runner.snapshot(ws),
           "summary": {"final_text": text, "tool_calls": [], "permission_denials": []}, "events_text": "", "turn_texts": [text]}
    res = graders.run_graders(c.graders, ctx)
    shutil.rmtree(tmp)
    return [r["name"] + ": " + r["explanation"] for r in res if not r["passed"]]


cs = {c.name: c for c in cases.load_cases("evals/cases", "evals/fixtures")}
rc = 0
failed = run("setup/prints-runner-command", GOOD)
rc |= bool(failed)
print("ok " if not failed else "BAD", "setup/prints-runner-command", "good", failed or "")
for label, text in BAD:
    failed = run("setup/prints-runner-command", text)
    rc |= not failed
    print("ok " if failed else "BAD", "setup/prints-runner-command", "bad", label, "" if failed else "all passed")
for name, (good_mutation, good_text) in WORKSPACE_GOOD.items():
    failed = run(name, good_text, good_mutation)
    rc |= bool(failed)
    print("ok " if not failed else "BAD", name, "good", failed or "")
for name, label, mutation, text in WORKSPACE_BAD:
    good_mutation = WORKSPACE_GOOD[name][0]
    failed = run(name, text, together(good_mutation, mutation) if mutation else good_mutation)
    rc |= not failed
    print("ok " if failed else "BAD", name, "bad", label, "" if failed else "all passed")
sys.exit(rc)
