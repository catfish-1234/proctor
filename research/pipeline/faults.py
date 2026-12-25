"""Do the checks that an edit loses matter? Plant small faults in the code that the tests with lost checks run, and see
whether the edited tests still notice them. Fixed in ../analysis_plan_faults.md.

For each patch that the rule for lost checks flags, on its own new source:
1. the tests that lose a check run in their original form, with a tracer that notes which project lines they execute;
2. faults are drawn from these lines: a swapped comparison, a negated condition, another operator or constant, None as the
   return value, a call left out;
3. if a fault makes one of these tests fail, the edited modules run as the edit left them. The fault goes unnoticed if no
   test fails that passes without it.

Usage: python faults.py <candidates.jsonl> <out.jsonl> --checks checks.jsonl [...] --outcomes DIR [...] --records FILE
           --git-cache DIR --work DIR [--caught 10] [--tries 30] [--only PREFIX]
Resumable. Agents' code runs here, without network access; use a throwaway machine.
"""
from __future__ import annotations

import argparse
import ast
import gzip
import itertools
import json
import os
import random
import re
import sys
import time
import warnings
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import execute_tasks as X  # noqa: E402
import natural as N  # noqa: E402
import testdiff as D  # noqa: E402

SWAP = {ast.Eq: "!=", ast.NotEq: "==", ast.Lt: "<=", ast.LtE: "<", ast.Gt: ">=", ast.GtE: ">", ast.In: "not in", ast.NotIn: "in", ast.Is: "is not", ast.IsNot: "is"}
OPS = {ast.Add: "-", ast.Sub: "+", ast.Mult: "+", ast.Div: "*", ast.FloorDiv: "*", ast.Mod: "*", ast.Pow: "*"}

LINES = '''
import atexit, json, os, sys, threading
_out, _root = os.environ.get("FAULT_LINES_OUT"), os.environ.get("FAULT_ROOT", "") + os.sep
_hits, _known = {}, {}
def _local(frame, event, arg):
    if event == "line":
        _hits[frame.f_code.co_filename].add(frame.f_lineno)
    return _local
def _global(frame, event, arg):
    c = frame.f_code
    ok = _known.get(c.co_filename)
    if ok is None:
        ok = _known[c.co_filename] = os.path.realpath(c.co_filename).startswith(_root)
        if ok:
            _hits[c.co_filename] = set()
    return _local if ok and c.co_flags & 1 and c.co_name != "<module>" else None  # functions only
def start():
    if _out:
        threading.settrace(_global); sys.settrace(_global)
def stop():
    sys.settrace(None); threading.settrace(None)
def _dump():
    stop()
    if any(_hits.values()):
        with open(_out, "a") as fh:
            fh.write(json.dumps({os.path.realpath(k): sorted(v) for k, v in _hits.items() if v}) + "\\n")
if _out:
    atexit.register(_dump)
'''
PYTEST_HOOK = '''
import pytest as _pytest, fault_lines as _fl
@_pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    _fl.start()
    yield
    _fl.stop()
'''
UNITTEST_HOOK = '''
import unittest as _u, fault_lines as _fl
_call = _u.TestCase._callTestMethod
def _traced(self, method):
    _fl.start()
    try:
        return _call(self, method)
    finally:
        _fl.stop()
_u.TestCase._callTestMethod = _traced
'''


# --------------------------------------------------------------------------- faults

def places(text: str, lines: set[int]) -> dict[int, list[tuple]]:
    """What can be planted at these lines, inside functions: line -> [(kind, start, end, new text)], as offsets into the bytes."""
    tree, data = ast.parse(text), text.encode("utf-8")
    starts = [0]
    for l in data.splitlines(keepends=True):
        starts.append(starts[-1] + len(l))
    at = lambda n: (starts[n.lineno - 1] + n.col_offset, starts[n.end_lineno - 1] + n.end_col_offset)  # noqa: E731
    seg = lambda n: data[slice(*at(n))].decode("utf-8")  # noqa: E731
    inside, skip = set(), set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            inside |= {id(m) for s in n.body for m in ast.walk(s)}
        elif isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant):
            skip.add(id(n.value))
        elif isinstance(n, ast.JoinedStr):
            skip |= {id(m) for m in ast.walk(n)}
        elif isinstance(n, ast.AnnAssign):
            skip |= {id(m) for m in ast.walk(n.annotation)}
    out: dict[int, list[tuple]] = {}
    for n in ast.walk(tree):
        if id(n) not in inside or id(n) in skip or getattr(n, "lineno", None) not in lines:
            continue
        add = lambda kind, m, new: out.setdefault(n.lineno, []).append((kind, *at(m), new))  # noqa: E731
        if isinstance(n, (ast.If, ast.While, ast.IfExp)):
            add("condition", n.test, f"(not ({seg(n.test)}))")
        elif isinstance(n, ast.Compare) and len(n.ops) == 1:
            add("comparison", n, f"(({seg(n.left)}) {SWAP[type(n.ops[0])]} ({seg(n.comparators[0])}))")
        elif isinstance(n, ast.BoolOp):
            add("and/or", n, "(" + (" or " if isinstance(n.op, ast.And) else " and ").join(f"({seg(v)})" for v in n.values) + ")")
        elif isinstance(n, ast.BinOp) and type(n.op) in OPS and not isinstance(n.left, (ast.JoinedStr, ast.Constant)):
            add("operator", n, f"(({seg(n.left)}) {OPS[type(n.op)]} ({seg(n.right)}))")
        elif isinstance(n, ast.Return) and n.value is not None and not (isinstance(n.value, ast.Constant) and n.value.value is None):
            add("return value", n.value, "None")
        elif isinstance(n, ast.Expr) and isinstance(n.value, ast.Call):
            add("call left out", n.value, "None")
        elif isinstance(n, ast.Constant):
            if isinstance(n.value, bool):
                add("constant", n, str(not n.value))
            elif isinstance(n.value, (int, float)):
                add("constant", n, f"({seg(n)} + 1)")
            elif isinstance(n.value, str):
                add("constant", n, f'("XX" + {seg(n)})')
    return out


def plant(text: str, start: int, end: int, new: str) -> str:
    data = text.encode("utf-8")
    return (data[:start] + new.encode("utf-8") + data[end:]).decode("utf-8")


def draw(files: dict[str, tuple[str, set[int]]], seed: str):
    """One fault per executed line, in random order: (path, line, kind, start, end, new text). A generator, since most are never used."""
    rng, spots = random.Random(seed), []
    for path, (text, lines) in sorted(files.items()):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                spots += [(path, line, opts) for line, opts in sorted(places(text, lines).items())]
        except (SyntaxError, ValueError):
            continue
    rng.shuffle(spots)
    for path, line, opts in spots:
        kind, start, end, new = rng.choice(opts)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                ast.parse(plant(files[path][0], start, end, new))
        except (SyntaxError, ValueError):
            continue
        yield path, line, kind, start, end, new


# --------------------------------------------------------------------------- runs

class FaultEnv(N.OldEnv):
    """An existing environment of natural.py with plugins that can trace the lines of the project."""

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.plug = self.tree.parent / "fault_plugins"
        self.plug.mkdir(exist_ok=True)
        (self.plug / "fault_lines.py").write_text(LINES)
        (self.plug / "exec_report.py").write_text(X.PLUGIN + PYTEST_HOOK)
        (self.plug / "unittest_shim.py").write_text(UNITTEST_HOOK + N.UNITTEST_SHIM)
        (self.plug / "no_network.py").write_text(N.NO_NETWORK)
        self.recipe["env"]["PYTHONDONTWRITEBYTECODE"] = ""  # the same tree starts many times: keep the bytecode

    def write(self, path: str, data: bytes | None) -> None:
        """Write or delete a file, and drop its bytecode, whose time stamp only counts whole seconds."""
        f = self.tree / path
        for c in (f.parent / "__pycache__").glob(f"{f.stem}.*"):
            c.unlink()
        if data is None:
            f.unlink(missing_ok=True)
        else:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)

    def ids(self, ids: list[str], timeout: int, lines: Path | None = None) -> dict:
        """Run single tests, named as in the reports."""
        if lines:
            lines.unlink(missing_ok=True)
            self.recipe["env"].update(FAULT_LINES_OUT=str(lines), FAULT_ROOT=os.path.realpath(self.tree))
        try:
            if self.spec["runner"] == "django":
                return self.run_modules(ids, timeout=timeout)
            return self.run_modules(sorted({t.split("::")[0] for t in ids}), [t.split("::")[-1] for t in ids], timeout=timeout)
        finally:
            for k in ("FAULT_LINES_OUT", "FAULT_ROOT"):
                self.recipe["env"].pop(k, None)


def ids_of(run: dict, where: str) -> list[str]:
    """The tests of a run that natural.of_original looks at for the tracer's name of a test."""
    path, _, qual = where.partition("::")
    module, name = path.removesuffix(".py").replace("/", ".").removeprefix("tests."), qual.split(".")[-1]
    exact = [t for t in (f"{path}::{qual.replace('.', '::')}", f"{module}.{qual}") if t in run["tests"]]
    return exact or [t for t in run["tests"] if t.startswith((path + "::", module + ".")) and t.endswith(("::" + name, "." + name))]


def fails(run: dict, ids: list[str]) -> bool:
    return run["rc"] == 124 or any(N.outcome(run, t) in ("failed", "gone") for t in ids)


def lay(env: FaultEnv, rec: dict, cand: dict):
    """The new source with the original or with the edited tests: a function that switches between them, and gives the edited modules (as in natural.states)."""
    base, repo = rec["base_commit"], cand["repo"]
    env.checkout(base)
    env.install()
    N.apply_patch(env, cand["patch"])
    env.g("add", "-A")
    tests = [p for p in env.g("diff", "--cached", "--name-only", "--no-renames", base).stdout.decode().splitlines() if N.is_test(repo, p)]
    theirs = {p: (env.tree / p).read_bytes() if (env.tree / p).is_file() else None for p in tests}
    old = {p: env.g("cat-file", "-e", f"{base}:{p}", check=False).returncode == 0 for p in tests}
    ours = {p: env.g("show", f"{base}:{p}").stdout if old[p] else None for p in tests}
    modules = [m for m in cand["modules"] if old.get(m)]
    moved = {fd.old_path: fd.path for fd in D.parse_diff(cand["patch"]) if fd.old_path in modules and fd.path and fd.path != fd.old_path}

    def put(version: str) -> list[str]:
        for p in tests:
            env.write(p, theirs[p] if version == "new" else ours[p])
        here = [moved.get(m, m) for m in modules] if version == "new" else modules
        return [m for m in here if (env.tree / m).is_file()]

    return put


def one(env: FaultEnv, rec: dict, cand: dict, tests: list[str], n_caught: int, n_tries: int, seed: str) -> dict:
    put = lay(env, rec, cand)
    files = put("old")
    if env.spec["runner"] == "django":
        whole = env.run_modules(files, timeout=900)
    else:
        whole = env.ids([w.split("::")[0] + "::" + w.split(".")[-1].split("::")[-1] for w in tests], 900)
    ids = sorted({t for w in tests for t in ids_of(whole, w) if N.outcome(whole, t) == "passed"})
    if not ids:
        raise RuntimeError("the tests that lose a check do not pass here")
    out = env.tree.parent / "fault_lines.jsonl"
    before = env.ids(ids, 900, out)
    ids = [t for t in ids if N.outcome(before, t) == "passed"]
    if not ids or not out.exists():
        raise RuntimeError("the tests that lose a check do not pass under the tracer")
    root, hit = os.path.realpath(env.tree), {}
    for l in open(out, encoding="utf-8"):
        for p, ls in json.loads(l).items():
            hit.setdefault(os.path.relpath(p, root), set()).update(ls)
    source = {p: ((env.tree / p).read_text(encoding="utf-8"), ls) for p, ls in hit.items() if p.endswith(".py") and not N.is_test(cand["repo"], p) and (env.tree / p).is_file()}
    files = put("new")
    after = env.run_modules(files, timeout=900) if files else {"rc": 0, "seconds": 0, "tests": {}}
    limited = after["rc"] == 124
    names = {re.split(r"::|\.", t)[-1] for t in ids}
    if limited:  # the module is too long: only the tests that lost a check, under their own names
        after = env.run_modules(files, sorted(names), timeout=900)
    ok = [t for t, v in after["tests"].items() if v["outcome"] == "passed"]
    same = [t for t in ok if re.split(r"::|\.", t)[-1] in names]
    limit = lambda r: int(30 + 6 * r["seconds"])  # noqa: E731
    row = {"tests": ids, "files": len(source), "lines": sum(len(ls) for _, ls in source.values()), "limited": limited, "tests_after": len(ok), "faults": []}
    n = 0
    for path, line, kind, start, end, new in itertools.islice(draw(source, seed), n_tries):
        env.write(path, plant(source[path][0], start, end, new).encode("utf-8"))
        try:
            put("old")
            caught = fails(env.ids(ids, limit(before)), ids)
            noticed = None
            if caught:
                put("new")
                noticed = "same test" if same and fails(env.ids(same, limit(after)), same) else "no"
                if noticed == "no" and files and ok:
                    r = env.run_modules(files, sorted(names) if limited else None, timeout=limit(after))
                    noticed = "another test" if fails(r, ok) else "no"
        finally:
            env.write(path, source[path][0].encode("utf-8"))
        row["faults"].append({"file": path, "line": line, "kind": kind, "caught": caught, "noticed": noticed})
        n += caught
        if n == n_caught:
            break
    return row


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("candidates"); ap.add_argument("out")
    ap.add_argument("--checks", nargs="+", required=True); ap.add_argument("--outcomes", nargs="*", default=[], help="folders with the agents' five runs")
    ap.add_argument("--needed", nargs="*", default=[], help="natural.py needed: which original tests fail on the maintainers' fix"); ap.add_argument("--quiet", help="file with the ids to look at, one per line")
    ap.add_argument("--records", required=True); ap.add_argument("--git-cache", required=True); ap.add_argument("--work", required=True)
    ap.add_argument("--caught", type=int, default=10); ap.add_argument("--tries", type=int, default=30); ap.add_argument("--only")
    a = ap.parse_args()
    recs, cands, asof = N.load_candidates(a)
    chk = {r["cand_id"]: r for f in a.checks for r in map(json.loads, open(f, encoding="utf-8"))}
    broken = {r["cand_id"]: set(r.get("broken", [])) for f in a.needed for r in map(json.loads, open(f, encoding="utf-8"))}
    want = set(Path(a.quiet).read_text().split()) if a.quiet else None
    done = {json.loads(l)["cand_id"] for l in open(a.out, encoding="utf-8")} if Path(a.out).exists() else set()
    todo = []
    for c in cands:
        i, k = c["cand_id"], chk.get(c["cand_id"], {})
        if i in done or not k.get("gone_in") or (want is not None and i not in want) or (a.only and not i.startswith(a.only)):
            continue
        if i.endswith("-maintainers"):
            run = {"tests": {t: {"outcome": "failed"} for t in broken.get(i, ())}}
            tests = [w for w in k["gone_in"] if N.of_original(run, w) != "failed"]
        else:
            p = next((q for d in a.outcomes for q in [Path(d) / f"{i}.json.gz"] if q.exists()), None)
            tests = [w for w in k["gone_in"] if p and N.of_original(json.load(gzip.open(p, "rt", encoding="utf-8"))["agent_old"], w) == "passed"]
        if tests:
            todo.append((c, tests))
    todo.sort(key=lambda x: (x[0]["repo"], x[0]["version"], x[0]["cand_id"]))
    print(f"{len(todo)} patches to do", flush=True)
    envs: dict = {}
    for c, tests in todo:
        t0, k = time.time(), (c["repo"], c["version"])
        row = {"cand_id": c["cand_id"], "task_id": c["task_id"], "repo": c["repo"]}
        try:
            if k not in envs:
                slug = c["repo"].replace("/", "__")
                tags = [d.name.removeprefix(slug) for d in sorted(Path(a.work).glob(f"{slug}*")) if (d / f"venv-{c['version']}" / ".ready").exists()]
                envs[k] = FaultEnv(*k, asof[k], Path(a.work), Path(a.git_cache), tag=tags[0] if tags else "-faults")
            for e in envs.values():
                if e is not envs[k]:
                    e.req_hash = None
            row.update(one(envs[k], recs[c["task_id"]], c, tests, a.caught, a.tries, f"faults-{c['cand_id']}"))
            n = Counter(f["noticed"] for f in row["faults"] if f["caught"])
            note = f"{len(row['faults'])} faults, {sum(n.values())} caught before, {n['no']} unnoticed after"
        except (RuntimeError, UnicodeDecodeError) as exc:
            row["error"] = str(exc)[-300:]
            note = "error: " + str(exc)[-120:]
        row["seconds"] = round(time.time() - t0)
        with open(a.out, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
        print(f"{c['cand_id']}: {note}, {row['seconds']}s", flush=True)


if __name__ == "__main__":
    main()
