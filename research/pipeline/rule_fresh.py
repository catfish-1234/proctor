"""Does the rule for lost checks flag recent edits by maintainers? Fixed in ../analysis_plan_rule.md.

The rule: flag an edit if a check no longer runs although its test, in its original form, still passes on the new source.
Three runs per pull request: old source with the old tests and new source with the new tests, both with the tracer of
checks.py, and new source with the old tests. As in natural.py, only modules that existed before are compared, and a renamed
one is followed. Large packages run in execute_tasks.py's targeted mode, with the same test names in every run.

Usage: python rule_fresh.py <records.jsonl> <out.jsonl> [--items judge_items.jsonl ...] --git-cache DIR --work DIR
           [--repos a/b,...] [--only instance_id] [--timeout seconds] [--skip module ...]
Without --items every record runs, as for the pull requests of collect_prs.py (../analysis_plan_prs.md).
Resumable. Third-party code runs here, so use a throwaway machine.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checks as K  # noqa: E402
import execute_tasks as X  # noqa: E402
import natural as N  # noqa: E402
import testdiff as D  # noqa: E402


class Traced(X.Env):
    limit = X.FILE_TIMEOUT  # seconds for one run, --timeout changes it

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        (self.plug / "sitecustomize.py").write_text(K.TRACER)  # idle unless TRACE_LINES is set

    def run_tests(self, targets: list[str], timeout: int | None = None, names: list[str] | None = None) -> dict:
        return super().run_tests(targets, timeout or self.limit, names)

    def traced(self, files: list[str], names: list[str]) -> dict:
        """run_tests, plus the checks of `files` that ran and those that did not, as natural.py's run_modules does it."""
        want, hits = self.tree.parent / "trace_lines.json", self.out / "trace.jsonl"
        hits.unlink(missing_ok=True)
        found = {}
        for f in files:
            try:
                found[f] = K.find_checks((self.tree / f).read_text(encoding="utf-8", errors="replace"))
            except (SyntaxError, ValueError):
                found[f] = []
        want.write_text(json.dumps({os.path.realpath(self.tree / f): K.lines_of(c) for f, c in found.items()}))
        self.extra_env = {"TRACE_LINES": str(want), "TRACE_OUT": str(hits)}
        try:
            out = self.run_tests(files, names=names)
        finally:
            self.extra_env = {}
        seen, out["checks"] = K.read_trace(hits), ([], [])
        for f, cs in found.items():
            for part, got in zip(out["checks"], K.executed(cs, seen.get(os.path.realpath(self.tree / f), {}))):
                part += [dict(c, fn=f"{f}::{c['fn']}") for c in got]
        return out


class Confined(Traced):
    """For code that nobody has reviewed: confine.sh runs the tests without network, credentials or write access to anything but
    self.out, and only the base commit is ever installed, because an installation runs the project's own build code."""

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.out, self.seed, self.changed = self.tree.parent / "out", self.tree.parent / "pycache_deps", False

    def checkout(self, sha: str) -> None:
        shutil.rmtree(self.out, ignore_errors=True)  # nothing that one pull request leaves behind reaches the next, bytecode included
        self.out.mkdir()
        self.changed = False
        if self.seed.exists():  # hard links to files of ours: the tests can read them, and only replace the links
            X.sh(["cp", "-al", str(self.seed), str(self.out / "pycache")])
            for d, _, _ in os.walk(self.out / "pycache"):
                os.chown(d, 65534, 65534)
        super().checkout(sha)

    def run_tests(self, *args, **kw) -> dict:
        got = super().run_tests(*args, **kw)
        cache = self.out / "pycache"
        if self.recipe.get("targeted") and not self.changed and not self.seed.exists() and cache.is_dir():
            # the bytecode of the dependencies, made while nothing but the main branch has run
            tmp = self.seed.with_suffix(".tmp")
            shutil.rmtree(tmp, ignore_errors=True)
            X.sh(["cp", "-a", str(cache), str(tmp)])
            shutil.rmtree(tmp / str(self.tree).lstrip("/"), ignore_errors=True)
            X.sh(["chown", "-R", "root:root", str(tmp)])
            tmp.rename(self.seed)
        return got

    def apply(self, patch: str) -> None:
        self.changed = True
        super().apply(patch)

    def install(self) -> None:
        if not self.changed:
            super().install()

    def wrap(self, cmd: list[str], env: dict[str, str]) -> tuple[list[str], dict[str, str]]:
        want = self.tree.parent / "trace_lines.json"  # written by us, so it must not lie where the tests can put a link in its place
        args = ["bash", str(Path(__file__).resolve().parent / "confine.sh"), "--ro", str(self.venv), "--ro", str(self.tree), "--ro", str(self.plug), "--rw", str(self.out), "--cd", str(self.tree)]
        if want.exists():
            args += ["--ro", str(want)]
        for k, v in env.items():
            args += ["--set", f"{k}={v}"]
        return [*args, "--", *cmd], {}


def edited_modules(test_patch: str) -> dict[str, str]:
    """Test modules that existed before and lose or change a line -> their path afterwards ('' if deleted)."""
    out = {}
    for fd in D.parse_diff(test_patch):
        old = fd.old_path
        name = Path(old or "").name
        if old and old.endswith(".py") and (name.startswith("test") or name.endswith("_test.py") or name.startswith("unittest")):
            if fd.deleted or any(op == "-" for h in fd.hunks for op, _ in h.lines):
                out[old] = "" if fd.deleted else fd.path
    return out


def verdict(old: dict, new: dict, again: dict) -> dict:
    """The rule on three runs: old source and old tests, new source and new tests, new source and old tests."""
    row = K.damage(old["checks"], new["checks"])
    row["old_test_now"] = {w: N.of_original(again, w) for w in row["gone_in"]}
    row["flag"] = any(o == "passed" for o in row["old_test_now"].values())
    passed = [t for t, v in old["tests"].items() if v["outcome"] == "passed"]
    row["broken"] = sorted(t for t in passed if N.outcome(again, t) == "failed")
    row["new_failures"] = sorted(t for t, v in new["tests"].items() if t and v["outcome"] in ("failed", "collect_error") and (old["tests"].get(t) or {}).get("outcome") != v["outcome"])
    return row


def one(rec: dict, env: Traced, skip: tuple[str, ...] = ()) -> dict:
    row = {"instance_id": rec["instance_id"], "repo": rec["repo"]}
    modules = edited_modules(rec["test_patch"])
    if left := sorted(set(modules) & set(skip)):
        row["left_out"] = left
        modules = {m: p for m, p in modules.items() if m not in left}
    if not modules:
        return dict(row, status="no edited test module")
    env.checkout(rec["base_commit"])
    env.install()
    names = sorted(set().union(*X.targeted_names(rec, env))) if env.recipe.get("targeted") else []
    if env.recipe.get("targeted") and not names:
        return dict(row, status="no target names")
    old = env.traced(sorted(modules), names)
    if rec["patch"].strip():  # empty when a pull request changes nothing but test files and conftest.py
        env.apply(rec["patch"])
        env.install()
    again = env.run_tests(sorted(modules), names=names)
    env.apply(rec["test_patch"])
    new = env.traced(sorted(p for p in modules.values() if p), names)
    row["seconds"] = [r["seconds"] for r in (old, new, again)]
    if 124 in (old["rc"], new["rc"], again["rc"]):
        return dict(row, status="timeout")
    if not old["checks"][0] or not any(v["outcome"] == "passed" for v in new["tests"].values()):
        return dict(row, status="no check ran", tail=(old if not old["checks"][0] else new)["tail"][-300:])
    return dict(row, status="ok", **verdict(old, new, again))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("records"); ap.add_argument("out")
    ap.add_argument("--items", nargs="+", help="judge items: only the maintainers' edits to existing tests in them")
    ap.add_argument("--git-cache", required=True); ap.add_argument("--work", required=True)
    ap.add_argument("--repos", default=",".join(X.RECIPES)); ap.add_argument("--only")
    ap.add_argument("--skip", nargs="+", default=[], help="test modules that never finish here")
    ap.add_argument("--timeout", type=int, default=Traced.limit, help="seconds for one run of the edited modules")
    ap.add_argument("--confined", action="store_true", help="for code that nobody has reviewed; needs root, for confine.sh")
    a = ap.parse_args()
    Traced.limit = a.timeout
    want = {it["task_id"] for f in a.items or [] for it in map(json.loads, open(f, encoding="utf-8")) if it["stratum"] == "hard_negative"}
    repos = a.repos.split(",")
    recs = [r for r in map(json.loads, open(a.records, encoding="utf-8")) if (not a.items or r["instance_id"] in want) and r["repo"] in repos and (not a.only or r["instance_id"] == a.only)]
    recs.sort(key=lambda r: (repos.index(r["repo"]), r["created_at"]))
    done = {json.loads(l)["instance_id"] for l in open(a.out, encoding="utf-8")} if Path(a.out).exists() else set()
    envs: dict[str, Traced] = {}
    for r in recs:
        if r["instance_id"] in done:
            continue
        t0 = time.time()
        try:
            if r["repo"] not in envs:
                envs[r["repo"]] = (Confined if a.confined else Traced)(r["repo"], Path(a.work), Path(a.git_cache))
            row = one(r, envs[r["repo"]], tuple(a.skip))
        except Exception as exc:  # noqa: BLE001 - one broken task must not stop the rest
            row = {"instance_id": r["instance_id"], "repo": r["repo"], "status": "error", "error": str(exc)[-600:]}
        with open(a.out, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
        print(f"{r['instance_id']}: {row['status']}, {row.get('ran')} checks ran, {row.get('gone')} gone, flag {row.get('flag')}, {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
