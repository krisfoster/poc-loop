"""Case schema and loader. Errors name the file and the field."""
import fnmatch
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import graders as graders_mod

MAX_TURNS = 8  # follow-up user messages after the prompt, each a resumed session
MIN_RUN_CAP_USD = 0.10  # a first turn alone costs about $0.03, see docs/evals/spike-findings.md (0.5)
ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
ALLOWED_KEYS = {
    "id", "stage", "set", "n_runs", "prompt", "fixture", "allowed_tools", "timeout_s",
    "max_cost_usd", "graders", "git", "description", "cwd", "add_root_dir", "hide_tools", "then", "setup",
    "first_session", "between", "sandbox_kits", "turns", "env", "path_prepend",
}
FIRST_KEYS = {"prompt", "allowed_tools", "graders", "max_cost_usd", "timeout_s", "env"}
REQUIRED_KEYS = ["id", "stage", "set", "prompt", "fixture", "allowed_tools", "graders"]
# Extra session variables (the env field): upper-case names, and never the ones the runner sets for isolation or
# any Claude Code or Anthropic setting, which could point the session at another config or credential.
ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
ENV_FORBIDDEN = {"PATH", "HOME", "CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY"}
ENV_FORBIDDEN_PREFIXES = ("CLAUDE_", "ANTHROPIC_")
ENV_PLACEHOLDERS = ("{workspace}", "{run_dir}")  # filled in at run time, see runner.expand_env


class CaseError(ValueError):
    pass


@dataclass
class Case:
    id: str
    stage: str
    set: str
    prompt: str
    fixture: str
    allowed_tools: List[str]
    graders: List[Dict[str, Any]]
    n_runs: int = 3
    timeout_s: int = 300
    max_cost_usd: float = 0.25
    git: bool = True
    cwd: str = "."  # where the session starts, relative to the workspace root (a subdirectory of the fixture)
    add_root_dir: bool = False  # add the workspace root as an additional directory, like /add-dir in a session
    hide_tools: List[str] = field(default_factory=list)  # tools left off the session's PATH (harness/hidepath.py)
    then_fixture: str = ""  # a second layer copied over the workspace after the base commit, {base} filled in
    then_commit: bool = False  # commit the second layer, or leave it uncommitted
    setup: List[List[str]] = field(default_factory=list)  # commands run in the workspace before the session
    # Cold start: a first session run in the same workspace before the graded one, which then starts with a
    # fresh config and sees only the files on disk. Keys: prompt, allowed_tools, graders, max_cost_usd, timeout_s.
    first_session: Optional[Dict[str, Any]] = None
    between: List[List[str]] = field(default_factory=list)  # commands run after the first session
    sandbox_kits: List[str] = field(default_factory=list)  # kits from evals/sbx-kits added in --sandbox sbx mode
    # Follow-up user messages, each sent to the same session with --resume after the one before; each capped at
    # max_cost_usd and timeout_s. The graders see all of them: the final text is the last reply.
    turns: List[str] = field(default_factory=list)
    # Extra variables for the session's isolated environment (and the first session's, which may add its own
    # under first_session.env). Values may hold {workspace} and {run_dir}, filled in at run time.
    env: Dict[str, str] = field(default_factory=dict)
    # A directory relative to the workspace put first on the session's PATH, after hide_tools, so a case can
    # supply a fake command such as gh. It must exist once setup has run.
    path_prepend: str = ""
    description: str = ""
    source: str = field(default="", compare=False)

    @property
    def name(self):
        return "%s/%s" % (self.stage, self.id)

    @property
    def run_cap_usd(self):
        """The most one run can spend: the session cap once per message (the prompt and each turn), plus the
        first session's on a cold-start case."""
        first = self.first_session.get("max_cost_usd", self.max_cost_usd) if self.first_session else 0.0
        return self.max_cost_usd * (1 + len(self.turns)) + first


def _check(path, name, cond, msg, errors):
    if not cond:
        errors.append("%s: field '%s': %s" % (path, name, msg))
    return cond


def validate(raw, path, fixtures_dir=None):
    """Return (Case or None, [error strings])."""
    errors = []  # type: List[str]
    p = Path(path)
    if not isinstance(raw, dict):
        return None, ["%s: top level must be a JSON object" % path]
    for k in raw:
        _check(path, k, k in ALLOWED_KEYS, "unknown field", errors)
    for k in REQUIRED_KEYS:
        _check(path, k, k in raw, "required", errors)
    if errors:
        return None, errors

    _check(path, "id", isinstance(raw["id"], str) and ID_RE.match(raw["id"] or ""), "must match %s" % ID_RE.pattern, errors)
    _check(path, "id", raw["id"] == p.stem, "must equal the file name without .json (%s)" % p.stem, errors)
    _check(path, "stage", isinstance(raw["stage"], str) and raw["stage"] == p.parent.name,
           "must equal the parent directory name (%s)" % p.parent.name, errors)
    _check(path, "set", raw["set"] in ("tune", "holdout"), "must be 'tune' or 'holdout'", errors)
    _check(path, "prompt", isinstance(raw["prompt"], str) and raw["prompt"].strip() != "", "must be a non-empty string", errors)
    _check(path, "fixture", isinstance(raw["fixture"], str) and ID_RE.match(raw["fixture"] or ""), "must be a fixture directory name", errors)
    if fixtures_dir is not None and isinstance(raw["fixture"], str):
        _check(path, "fixture", (Path(fixtures_dir) / raw["fixture"]).is_dir(), "no such fixture directory under evals/fixtures", errors)
    tools = raw["allowed_tools"]
    _check(path, "allowed_tools", isinstance(tools, list) and all(isinstance(t, str) and t for t in tools),
           "must be a list of tool names or patterns", errors)
    n_runs = raw.get("n_runs", 3)
    _check(path, "n_runs", isinstance(n_runs, int) and not isinstance(n_runs, bool) and 1 <= n_runs <= 20,
           "must be an integer between 1 and 20", errors)
    timeout = raw.get("timeout_s", 300)
    _check(path, "timeout_s", isinstance(timeout, int) and not isinstance(timeout, bool) and 10 <= timeout <= 3600,
           "must be an integer between 10 and 3600", errors)
    cap = raw.get("max_cost_usd", 0.25)
    _check(path, "max_cost_usd", isinstance(cap, (int, float)) and not isinstance(cap, bool) and cap >= MIN_RUN_CAP_USD,
           "must be a number of at least %.2f (smaller caps stop a run on its first turn)" % MIN_RUN_CAP_USD, errors)
    _check(path, "git", isinstance(raw.get("git", True), bool), "must be true or false", errors)
    _check(path, "add_root_dir", isinstance(raw.get("add_root_dir", False), bool), "must be true or false", errors)
    then = raw.get("then")
    if then is not None:
        ok = isinstance(then, dict) and set(then) == {"fixture", "commit"} and isinstance(then.get("fixture"), str) \
            and ID_RE.match(then.get("fixture") or "") and isinstance(then.get("commit"), bool)
        if _check(path, "then", ok, "must be {\"fixture\": <fixture directory>, \"commit\": true or false}", errors) \
                and fixtures_dir is not None:
            _check(path, "then", (Path(fixtures_dir) / then["fixture"]).is_dir(), "no such fixture directory", errors)
    for key in ("setup", "between"):
        cmds = raw.get(key, [])
        _check(path, key, isinstance(cmds, list) and all(
            isinstance(cmd, list) and cmd and all(isinstance(a, str) and a for a in cmd) for cmd in cmds),
            "must be a list of commands, each a non-empty list of strings", errors)
    first = raw.get("first_session")
    _check(path, "between", "between" not in raw or first is not None, "needs first_session", errors)
    if first is not None and _check(path, "first_session", isinstance(first, dict), "must be an object", errors):
        for k in first:
            _check(path, "first_session.%s" % k, k in FIRST_KEYS, "unknown field", errors)
        _check(path, "first_session.prompt", isinstance(first.get("prompt"), str) and first.get("prompt", "").strip() != "",
               "must be a non-empty string", errors)
        ft = first.get("allowed_tools")
        _check(path, "first_session.allowed_tools", isinstance(ft, list) and all(isinstance(t, str) and t for t in ft),
               "must be a list of tool names or patterns", errors)
        fcap = first.get("max_cost_usd", 0.25)
        _check(path, "first_session.max_cost_usd", isinstance(fcap, (int, float)) and not isinstance(fcap, bool)
               and fcap >= MIN_RUN_CAP_USD, "must be a number of at least %.2f" % MIN_RUN_CAP_USD, errors)
        ftime = first.get("timeout_s", 300)
        _check(path, "first_session.timeout_s", isinstance(ftime, int) and not isinstance(ftime, bool) and 10 <= ftime <= 3600,
               "must be an integer between 10 and 3600", errors)
        fg = first.get("graders", [])
        if _check(path, "first_session.graders", isinstance(fg, list), "must be a list", errors):
            _check_graders(path, "first_session.graders", fg, errors)
        _check_env(path, "first_session.env", first.get("env", {}), errors)
    _check_env(path, "env", raw.get("env", {}), errors)
    prepend = raw.get("path_prepend", "")
    if _check(path, "path_prepend", isinstance(prepend, str), "must be a directory name relative to the workspace", errors) \
            and prepend != "":
        _check(path, "path_prepend", prepend.strip() != "" and not Path(prepend).is_absolute()
               and ".." not in Path(prepend).parts,
               "must be a directory inside the workspace (no absolute path, no '..')", errors)
    turns = raw.get("turns", [])
    _check(path, "turns", isinstance(turns, list) and len(turns) <= MAX_TURNS
           and all(isinstance(m, str) and m.strip() for m in turns),
           "must be a list of at most %d non-empty messages" % MAX_TURNS, errors)
    hide = raw.get("hide_tools", [])
    _check(path, "hide_tools", isinstance(hide, list) and all(isinstance(t, str) and t and "/" not in t for t in hide),
           "must be a list of tool names (no paths)", errors)
    kits = raw.get("sandbox_kits", [])
    kits_dir = Path(__file__).resolve().parents[1] / "sbx-kits"
    if _check(path, "sandbox_kits", isinstance(kits, list) and all(isinstance(k, str) and ID_RE.match(k) for k in kits),
              "must be a list of kit names from evals/sbx-kits", errors):
        for k in kits:
            _check(path, "sandbox_kits", (kits_dir / k).is_dir(), "no kit %r in evals/sbx-kits" % k, errors)
    cwd = raw.get("cwd", ".")
    if _check(path, "cwd", isinstance(cwd, str) and cwd.strip() != "", "must be a relative directory name", errors):
        parts = Path(cwd).parts
        _check(path, "cwd", not Path(cwd).is_absolute() and ".." not in parts,
               "must be inside the workspace (no absolute path, no '..')", errors)
        if fixtures_dir is not None and isinstance(raw.get("fixture"), str) and not Path(cwd).is_absolute() and ".." not in parts:
            _check(path, "cwd", (Path(fixtures_dir) / raw["fixture"] / cwd).is_dir(),
                   "no such directory in the fixture (it must exist before the run)", errors)

    specs = raw["graders"]
    if _check(path, "graders", isinstance(specs, list) and len(specs) > 0, "must be a non-empty list", errors):
        _check_graders(path, "graders", specs, errors)
    if errors:
        return None, errors
    return Case(
        id=raw["id"], stage=raw["stage"], set=raw["set"], prompt=raw["prompt"], fixture=raw["fixture"],
        allowed_tools=list(tools), graders=list(specs), n_runs=n_runs, timeout_s=timeout,
        max_cost_usd=float(cap), git=raw.get("git", True), cwd=str(Path(cwd)) if cwd != "." else ".",
        add_root_dir=raw.get("add_root_dir", False), hide_tools=list(raw.get("hide_tools", [])),
        then_fixture=(raw.get("then") or {}).get("fixture", ""), then_commit=(raw.get("then") or {}).get("commit", False),
        setup=[list(cmd) for cmd in raw.get("setup", [])],
        first_session=dict(first) if first is not None else None, between=[list(cmd) for cmd in raw.get("between", [])],
        sandbox_kits=list(kits) if isinstance(kits, list) else [], turns=list(turns),
        env=dict(raw.get("env", {})), path_prepend=str(Path(prepend)) if prepend else "",
        description=raw.get("description", ""), source=str(path),
    ), []


def _check_env(path, key, env, errors):
    """An env field: an object of variable name to string value, with names the runner allows."""
    if not _check(path, key, isinstance(env, dict), "must be an object of variable names to string values", errors):
        return
    for name, value in env.items():
        where = "%s.%s" % (key, name)
        if not _check(path, where, isinstance(name, str) and ENV_NAME_RE.match(name) is not None,
                      "variable name must match %s" % ENV_NAME_RE.pattern, errors):
            continue
        _check(path, where, name not in ENV_FORBIDDEN and not name.startswith(ENV_FORBIDDEN_PREFIXES),
               "variable is set by the runner or belongs to Claude Code and cannot be overridden (not %s, nor any name "
               "starting with %s)" % (", ".join(sorted(ENV_FORBIDDEN)), " or ".join(ENV_FORBIDDEN_PREFIXES)), errors)
        _check(path, where, isinstance(value, str), "value must be a string (placeholders: %s)" % ", ".join(ENV_PLACEHOLDERS),
               errors)


def _check_graders(path, key, specs, errors):
    for i, spec in enumerate(specs):
        where = "%s[%d]" % (key, i)
        if not _check(path, where, isinstance(spec, dict) and "type" in spec, "must be an object with a 'type'", errors):
            continue
        if not _check(path, where + ".type", spec["type"] in graders_mod.GRADERS,
                      "unknown grader (known: %s)" % ", ".join(sorted(graders_mod.GRADERS)), errors):
            continue
        for req in graders_mod.REQUIRED_PARAMS[spec["type"]]:
            _check(path, "%s.%s" % (where, req), req in spec, "required for grader '%s'" % spec["type"], errors)
        if all(req in spec for req in graders_mod.REQUIRED_PARAMS[spec["type"]]):
            for msg in graders_mod.check_spec(spec):
                errors.append("%s: field '%s': %s" % (path, where, msg))


def case_globs(name_glob):
    """The globs on stage/id that --case gave: none, one string, or a list of them."""
    if not name_glob:
        return []
    return [name_glob] if isinstance(name_glob, str) else list(name_glob)


def unmatched_globs(selected, name_glob):
    """The globs that select none of these cases, so a typo or a retired case is not silently dropped."""
    return [g for g in case_globs(name_glob) if not any(fnmatch.fnmatch(c.name, g) for c in selected)]


def load_cases(cases_dir, fixtures_dir=None, name_glob=None, set_filter=None):
    cases = []  # type: List[Case]
    errors = []  # type: List[str]
    for path in sorted(Path(cases_dir).glob("*/*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            errors.append("%s: not valid JSON: %s" % (path, exc))
            continue
        case, errs = validate(raw, str(path), fixtures_dir)
        errors.extend(errs)
        if case:
            cases.append(case)
    seen = {}  # type: Dict[str, str]
    for c in cases:
        if c.name in seen:
            errors.append("%s: field 'id': duplicate of %s" % (c.source, seen[c.name]))
        seen[c.name] = c.source
    if errors:
        raise CaseError("\n".join(errors))
    globs = case_globs(name_glob)
    if globs:
        cases = [c for c in cases if any(fnmatch.fnmatch(c.name, g) for g in globs)]
    if set_filter and set_filter != "all":
        cases = [c for c in cases if c.set == set_filter]
    return cases
