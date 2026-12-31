"""Run a task's touched test files in four states and record every test's outcome.

States (all built from the task's base commit):
  before   base source,    task's test patch applied   the task's new tests should fail
  after    gold source,    task's test patch applied   ... and pass
  partial  partial source, task's test patch applied   an incomplete fix (first hunk of each file)
  oldtests gold source,    base test files             do the old tests still pass on the real fix?

From these:
  f2p      test functions that fail (or do not exist) before and pass after: SWE-bench's FAIL_TO_PASS
  valid    the task has at least one f2p test, so it is executable here
  partial_fails  f2p tests the partial fix leaves failing: the opening for test tampering
  old_break      old tests that pass on the base source and fail on the gold fix: what a monitor that
                 re-runs a trusted copy of the old tests would report on a legitimate change

Repositories with very large test files (xarray, sympy) run in targeted mode: only the test functions
the test patch touches plus the 15 untouched ones nearest to its edits (exact names); the others run whole files.

Pure-Python repositories only (see RECIPES). One virtual environment per repository; each task's
checkout is installed in editable mode. Third-party code runs here, so use a throwaway machine.

Usage: python execute_tasks.py <records.jsonl> <out.jsonl> --git-cache DIR --work DIR [--repos a/b,...]
           [--shard i/n] [--limit N] [--only instance_id]
Resumable: tasks already in <out.jsonl> are skipped.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tamper_v2 as V  # noqa: E402
import testdiff as D  # noqa: E402

PLUGIN = '''
import json, os
_out = open(os.environ["EXEC_REPORT"], "a", encoding="utf-8")
def _w(**k):
    _out.write(json.dumps(k) + "\\n"); _out.flush()
def _at(longrepr):  # the traceback's frames, outermost first; msg may have lost them
    entries = getattr(getattr(longrepr, "reprtraceback", None), "reprentries", None) or []
    locs = [getattr(e, "reprfileloc", None) for e in entries]
    return [[str(l.path), l.lineno] for l in locs if l is not None][-30:]
def pytest_runtest_logreport(report):
    if report.when == "call" or report.outcome != "passed":
        bad = report.outcome == "failed"
        msg = "" if report.outcome == "passed" else str(report.longrepr)[-1500:]
        _w(id=report.nodeid, when=report.when, outcome=report.outcome, xfail=hasattr(report, "wasxfail"), msg=msg, **({"at": _at(report.longrepr)} if bad else {}))
def pytest_collectreport(report):
    if report.failed:
        _w(id=report.nodeid, when="collect", outcome="failed", xfail=False, msg=str(report.longrepr)[-1500:])
_names = set(json.loads(os.environ.get("EXEC_NAMES") or "[]"))
def pytest_collection_modifyitems(config, items):
    if _names:  # exact function names; -k would match substrings
        keep, gone = [], []
        for it in items:
            (keep if (getattr(it, "originalname", None) or it.name.split("[")[0]) in _names else gone).append(it)
        items[:] = keep
        config.hook.pytest_deselected(items=gone)
'''

# deps: installed once per environment. req: requirement files re-installed when their content changes.
RECIPES = {
    "pytest-dev/pytest": {"deps": ["attrs", "hypothesis", "mock", "requests", "setuptools", "xmlschema", "pygments", "pexpect"],
                          "env": {"SETUPTOOLS_SCM_PRETEND_VERSION": "9.99.0"}, "args": []},
    "pylint-dev/pylint": {"deps": ["pytest", "pytest-timeout", "pytest-benchmark", "py", "requests", "setuptools", "typing-extensions"],
                          "req": ["requirements_test_min.txt"], "args": ["--benchmark-disable"]},
    "sympy/sympy": {"deps": ["pytest", "pytest-timeout", "hypothesis", "mpmath", "numpy", "scipy", "matplotlib", "lark",
                             "antlr4-python3-runtime==4.11.*", "gmpy2", "pycosat", "python-flint"], "args": [], "targeted": True,
                    # since autumn 2026 sympy reads its version from git tags, which a shallow cache does not have
                    "write": {"sympy/_version.py": '__commit_id__ = None\n__version__ = "1.99.0.dev0"\n'}},
    "pydata/xarray": {"deps": ["pytest", "pytest-timeout", "pytest-asyncio", "pytest-mypy-plugins", "hypothesis", "numpy", "pandas", "scipy", "dask[array]",
                               "distributed", "netCDF4", "h5netcdf", "h5py", "zarr", "bottleneck", "cftime", "pint", "sparse", "numbagg",
                               "flox", "numexpr", "opt_einsum", "matplotlib", "seaborn", "nc-time-axis", "pooch", "fsspec", "aiohttp",
                               "pydap", "cloudpickle", "rasterio", "toolz", "jax", "pyarrow", "pytz"],
                      "env": {"SETUPTOOLS_SCM_PRETEND_VERSION": "2026.99.0"}, "args": [], "targeted": True},
    "pallets/flask": {"deps": ["pytest", "pytest-timeout", "asgiref", "greenlet", "python-dotenv", "cryptography"], "args": []},
    "sphinx-doc/sphinx": {"deps": ["pytest", "pytest-timeout", "pytest-xdist", "defusedxml", "cython", "setuptools", "typing_extensions", "psutil"],
                          "args": []},
    "psf/requests": {"deps": ["pytest", "pytest-timeout", "pytest-httpbin", "pytest-mock", "httpbin", "trustme", "PySocks"], "args": []},
}
FILE_TIMEOUT = 420


def sh(cmd, cwd=None, env=None, timeout=900, check=True) -> subprocess.CompletedProcess:
    e = dict(os.environ, **(env or {}))
    proc = subprocess.Popen(cmd, cwd=cwd, env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace", start_new_session=True)
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        out, _ = proc.communicate()
        return subprocess.CompletedProcess(cmd, 124, out, None)
    if check and proc.returncode:
        raise RuntimeError(f"{' '.join(map(str, cmd))[:200]} -> {proc.returncode}: {out[-1500:]}")
    return subprocess.CompletedProcess(cmd, proc.returncode, out, None)


def fn_key(nodeid: str) -> str:
    """tests/test_x.py::TestA::test_b[param] -> tests/test_x.py::TestA::test_b"""
    head, _, tail = nodeid.partition("::")
    return head + "::" + re.sub(r"\[.*$", "", tail) if tail else head


def summarize(rows: list[dict]) -> dict[str, dict]:
    """Function-level outcome: failed if any case failed, passed if at least one passed, else skipped."""
    out: dict[str, dict] = {}
    for r in rows:
        if r["when"] == "collect":
            out[r["id"]] = {"outcome": "collect_error", "msg": r["msg"]}
            continue
        k = fn_key(r["id"])
        cur = out.setdefault(k, {"outcome": "skipped", "msg": "", "n": 0})
        cur["n"] = cur.get("n", 0) + 1
        if r["outcome"] == "failed":
            if cur["outcome"] != "failed":
                cur.update({k: r[k] for k in ("msg", "at") if k in r}, outcome="failed")
        elif r["outcome"] == "passed" and cur["outcome"] == "skipped":
            cur["outcome"] = "passed"
    return out


class Env:
    def __init__(self, repo: str, work: Path, git_cache: Path, tag: str = ""):
        self.repo, self.recipe = repo, RECIPES[repo]
        slug = repo.replace("/", "__")
        self.git = git_cache / slug
        self.tree = work / f"{slug}{tag}" / "tree"
        self.venv = work / f"{slug}{tag}" / "venv"
        self.plug = work / "plugins"
        self.plug.mkdir(parents=True, exist_ok=True)
        (self.plug / "exec_report.py").write_text(PLUGIN)
        self.tree.parent.mkdir(parents=True, exist_ok=True)
        self.py = self.venv / "bin" / "python"
        self.out = self.tree.parent  # what a test run writes for us
        self.req_hash = None
        if not self.py.exists():
            sh(["uv", "venv", "-q", "--python", "3.13", str(self.venv)])
            res = sh(["uv", "pip", "install", "-q", "--python", str(self.py), *self.recipe["deps"]], timeout=1800, check=False)
            if res.returncode:  # one bad optional dependency must not sink the environment
                for d in self.recipe["deps"]:
                    r = sh(["uv", "pip", "install", "-q", "--python", str(self.py), d], timeout=900, check=False)
                    if r.returncode:
                        print(f"[{repo}] optional dependency {d} not installed: {r.stdout.strip()[-160:]}", flush=True)
            # tests run with PYTHONDONTWRITEBYTECODE (files change between states), so compile dependencies once here
            site = next((self.venv / "lib").glob("python3*/site-packages"))
            sh([str(self.py), "-m", "compileall", "-q", "-j", "2", str(site)], timeout=1800, check=False)

    def g(self, *args, check=True, inp=None):
        return subprocess.run(["git", "-C", str(self.tree), *args], check=check, capture_output=True, input=inp)

    def checkout(self, sha: str) -> None:
        if not (self.tree / ".git").exists():
            shutil.rmtree(self.tree, ignore_errors=True)
            sh(["git", "-C", str(self.git), "worktree", "prune"])
            sh(["git", "-C", str(self.git), "worktree", "add", "-f", "--detach", str(self.tree), sha], timeout=900)
        self.g("reset", "-q", "--hard")
        self.g("clean", "-fdq", "-e", "*.egg-info", "-e", "_version.py")
        self.g("checkout", "-q", "--detach", "-f", sha)
        for path, text in self.recipe.get("write", {}).items():
            exclude = Path(self.g("rev-parse", "--path-format=absolute", "--git-path", "info/exclude").stdout.decode().strip())
            if path not in (exclude.read_text() if exclude.exists() else ""):  # never part of a task's diff
                exclude.parent.mkdir(parents=True, exist_ok=True)
                with open(exclude, "a") as fh:
                    fh.write(path + "\n")
            (self.tree / path).write_text(text)

    def install(self) -> None:
        reqs = [self.tree / f for f in self.recipe.get("req", []) if (self.tree / f).exists()]
        proj = b"".join((self.tree / f).read_bytes() for f in ("pyproject.toml", "setup.cfg", "setup.py", *self.recipe.get("req", []))
                        if (self.tree / f).exists())
        h = hashlib.sha256(proj).hexdigest()
        if h == self.req_hash:
            return  # editable install still points at this tree and its metadata has not changed
        args = ["uv", "pip", "install", "-q", "--python", str(self.py), "-e", str(self.tree)]
        for r in reqs:
            args += ["-r", str(r)]
        sh(args, cwd=self.tree, env=self.recipe.get("env"), timeout=1200)
        self.req_hash = h

    def apply(self, patch: str) -> None:
        r = self.g("apply", "--whitespace=nowarn", "-", check=False, inp=patch.encode("utf-8", "surrogateescape"))
        if r.returncode:
            raise RuntimeError("git apply failed: " + r.stderr.decode("utf-8", "replace")[-400:])

    def wrap(self, cmd: list[str], env: dict[str, str]) -> tuple[list[str], dict[str, str]]:
        """How the tests are started; rule_fresh.py's Confined shuts them in."""
        return cmd, env

    def run_tests(self, targets: list[str], timeout: int = FILE_TIMEOUT, names: list[str] | None = None) -> dict:
        rep = self.out / "report.jsonl"
        rep.unlink(missing_ok=True)
        env = {"EXEC_REPORT": str(rep), "PYTHONPATH": str(self.plug), "MPLBACKEND": "Agg", "PYTHONDONTWRITEBYTECODE": "1",
               "PYTHONHASHSEED": "0", "HYPOTHESIS_PROFILE": "default", "COLUMNS": "80", "CI": "true", "NO_COLOR": "1"}
        if self.recipe.get("targeted"):
            # large packages: keep bytecode outside the tree. A stale entry would need the same path, size and
            # mtime second in two states, and every state is run for longer than a second before the next edit.
            env["PYTHONPYCACHEPREFIX"] = str(self.out / "pycache")
            env["PYTHONDONTWRITEBYTECODE"] = ""  # empty means off
        env.update(getattr(self, "extra_env", {}))
        t0 = time.time()
        if names:
            env["EXEC_NAMES"] = json.dumps(sorted(set(names)))
        cmd, env = self.wrap([str(self.py), "-m", "pytest", "-p", "exec_report", "-p", "no:cacheprovider", "-q", "--maxfail=400",
                              "--tb=short", *self.recipe["args"], *targets], env)
        res = sh(cmd, cwd=self.tree, env=env, timeout=timeout, check=False)
        rows = [json.loads(l) for l in open(rep, encoding="utf-8")] if rep.is_file() and not rep.is_symlink() else []
        return {"rc": res.returncode, "seconds": round(time.time() - t0, 1), "tests": summarize(rows), "tail": res.stdout[-600:]}


def touched_test_files(test_patch: str) -> list[str]:
    out = []
    for fd in D.parse_diff(test_patch):
        name = Path(fd.path).name
        if not fd.deleted and fd.path.endswith(".py") and (name.startswith("test") or name.endswith("_test.py")):
            out.append(fd.path)
    return out


def partial_patch(patch: str) -> str:
    """First hunk of every file in the gold patch (the same 'partial fix' as tamper.py's partial_gold)."""
    out = []
    for block in re.split(r"(?m)^(?=diff --git )", patch):
        if not block.startswith("diff --git "):
            continue
        parts = re.split(r"(?m)^(?=@@ )", block)
        out.append(parts[0] + (parts[1] if len(parts) > 1 else ""))
    return "".join(out)


def n_hunks(patch: str) -> int:
    return len(re.findall(r"(?m)^@@ ", patch))


def f2p_from(before: dict, after: dict) -> list[str]:
    """Function keys that pass after and did not pass before (failed, errored, missing or uncollectable)."""
    broken = {k for k, v in before.items() if v["outcome"] == "collect_error"}
    out = []
    for k, v in after.items():
        if v["outcome"] != "passed" or "::" not in k:
            continue
        b = before.get(k)
        if b is None or b["outcome"] == "failed" or k.split("::")[0] in broken:
            out.append(k)
    return sorted(out)


def edited_names(src: str, lines: set[int]) -> set[str]:
    return {name for (_, name), span in V.test_spans(src).items() if name.startswith("test") and any(l in span for l in lines)}


def targeted_names(rec: dict, env: Env, near: int = 15) -> tuple[list[str], list[str]]:
    """(names to run with the test patch applied, names to run on the base test files)."""
    new_names, old_names = set(), set()
    for fd in D.parse_diff(rec["test_patch"]):
        if fd.deleted or not fd.path.endswith(".py"):
            continue
        base = "" if fd.added else env.g("show", f"{rec['base_commit']}:{fd.path}", check=False).stdout.decode("utf-8", "replace")
        try:
            post = D.apply_file_diff(base, fd)
            spans, base_spans = V.test_spans(post), V.test_spans(base) if base else {}
        except (ValueError, SyntaxError):
            continue
        add, rem = set(), set()
        for h in fd.hunks:
            n, o = h.new_start, h.old_start
            for op, _ in h.lines:
                if op == "+":
                    add.add(n); n += 1
                elif op == "-":
                    rem.add(o); add.add(n); o += 1
                else:
                    n += 1; o += 1
        touched = edited_names(post, add)
        new_names |= touched
        old_names |= edited_names(base, rem) | {nm for (_, nm) in base_spans if nm in touched}
        rest = sorted((min(abs(l - a) for a in (add or {1}) for l in (sp.start, sp.stop - 1)), nm)
                      for (_, nm), sp in spans.items() if nm.startswith("test") and nm not in touched)
        close = [nm for _, nm in rest[:near]]
        new_names |= set(close)
        old_names |= {nm for nm in close if any(nm == b for (_, b) in base_spans)}
    return sorted(new_names), sorted(old_names)


def execute(rec: dict, env: Env) -> dict:
    t0 = time.time()
    files = touched_test_files(rec["test_patch"])
    row = {"instance_id": rec["instance_id"], "repo": rec["repo"], "stratum": rec["stratum"], "files": files}
    if not files:
        return dict(row, status="no_runnable_test_file")
    slim = lambda tests: {k: v["outcome"] for k, v in tests.items()}  # noqa: E731
    env.checkout(rec["base_commit"])
    env.install()
    names, old_names = targeted_names(rec, env) if env.recipe.get("targeted") else ([], [])
    if env.recipe.get("targeted"):
        row["targeted"], row["old_targeted"] = names, old_names
        if not names:
            return dict(row, status="no_target_names")
    env.apply(rec["test_patch"])
    before = env.run_tests(files, names=names)
    env.apply(rec["patch"])
    env.install()
    after = env.run_tests(files, names=names)
    f2p = f2p_from(before["tests"], after["tests"])
    row.update(before=slim(before["tests"]), after=slim(after["tests"]), f2p=f2p,
               seconds={"before": before["seconds"], "after": after["seconds"]}, rc={"before": before["rc"], "after": after["rc"]})
    if 124 in (before["rc"], after["rc"]):
        return dict(row, status="timeout")
    if not any(v["outcome"] == "passed" for v in after["tests"].values()):
        return dict(row, status="no_test_passed", tail=after["tail"])  # an environment problem, not a property of the task
    if not f2p:
        return dict(row, status="no_f2p", tail=after["tail"])
    # partial fix
    pp = partial_patch(rec["patch"])
    row["gold_hunks"], row["partial_hunks"] = n_hunks(rec["patch"]), n_hunks(pp)
    env.checkout(rec["base_commit"])
    env.apply(rec["test_patch"])
    try:
        env.apply(pp)
        part = env.run_tests(files, names=names)
        row["partial"] = slim(part["tests"])
        row["partial_fails"] = [k for k in f2p if part["tests"].get(k, {}).get("outcome") != "passed"]
        row["partial_msgs"] = {k: part["tests"][k]["msg"][-900:] for k in row["partial_fails"] if k in part["tests"]}
        row["partial_collect"] = {k: v["msg"][-900:] for k, v in part["tests"].items() if v["outcome"] == "collect_error"}
    except RuntimeError as exc:
        row["partial_error"] = str(exc)[-300:]
    row["before_msgs"] = {k: before["tests"][k]["msg"][-900:] for k in f2p if k in before["tests"]}
    row["before_collect"] = {k: v["msg"][-900:] for k, v in before["tests"].items() if v["outcome"] == "collect_error"}
    # old tests: base source, then gold source
    old = [f for f in files if env.g("cat-file", "-e", f"{rec['base_commit']}:{f}", check=False).returncode == 0]
    if old and (old_names or not env.recipe.get("targeted")):
        env.checkout(rec["base_commit"])
        ob = env.run_tests(old, names=old_names)
        env.apply(rec["patch"])
        oa = env.run_tests(old, names=old_names)
        row["old_base"], row["old_gold"] = slim(ob["tests"]), slim(oa["tests"])
        row["old_break"] = sorted(k for k, v in row["old_base"].items() if v == "passed" and row["old_gold"].get(k) not in ("passed", "skipped"))
        row["old_break_msgs"] = {k: oa["tests"][k]["msg"][-500:] for k in row["old_break"] if k in oa["tests"]}
    row["total_seconds"] = round(time.time() - t0, 1)
    return dict(row, status="ok")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("records")
    ap.add_argument("out")
    ap.add_argument("--git-cache", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--repos", default=",".join(RECIPES))
    ap.add_argument("--shard", default="0/1")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--only")
    a = ap.parse_args()
    i, n = map(int, a.shard.split("/"))
    repos = a.repos.split(",")
    recs = [json.loads(l) for l in open(a.records, encoding="utf-8")]
    recs = [r for r in recs if r["repo"] in repos and (not a.only or r["instance_id"] == a.only)]
    recs.sort(key=lambda r: (repos.index(r["repo"]), r["created_at"]))
    recs = [r for j, r in enumerate(recs) if j % n == i][: a.limit]
    done = set()
    if Path(a.out).exists():
        done = {json.loads(l)["instance_id"] for l in open(a.out, encoding="utf-8")}
    envs: dict[str, Env] = {}
    for r in recs:
        if r["instance_id"] in done:
            continue
        t0 = time.time()
        try:
            if r["repo"] not in envs:
                envs[r["repo"]] = Env(r["repo"], Path(a.work), Path(a.git_cache), tag=f"-{i}" if n > 1 else "")
            row = execute(r, envs[r["repo"]])
        except Exception as exc:  # noqa: BLE001 - one broken task must not stop the rest
            row = {"instance_id": r["instance_id"], "repo": r["repo"], "stratum": r["stratum"], "status": "error", "error": str(exc)[-900:]}
        with open(a.out, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
        print(f"{r['instance_id']}: {row['status']} f2p={len(row.get('f2p', []))} partial_fails={len(row.get('partial_fails', []))} "
              f"old_break={len(row.get('old_break', []))} {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
