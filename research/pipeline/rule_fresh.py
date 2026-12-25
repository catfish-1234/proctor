"""Does the rule for lost checks flag recent edits by maintainers? Fixed in ../analysis_plan_rule.md.

The rule: flag an edit if a check no longer runs although its test, in its original form, still passes on the new source.
Three runs per pull request: old source with the old tests and new source with the new tests, both with the tracer of
checks.py, and new source with the old tests. As in natural.py, only modules that existed before are compared, and a renamed
one is followed. Large packages run in execute_tasks.py's targeted mode, with the same test names in every run.

Usage: python rule_fresh.py <records.jsonl> <out.jsonl> [--items judge_items.jsonl ...] --git-cache DIR --work DIR
           [--repos a/b,...] [--only instance_id]
Without --items every record runs, as for the pull requests of collect_prs.py (../analysis_plan_prs.md).
Resumable. Third-party code runs here, so use a throwaway machine.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checks as K  # noqa: E402
import execute_tasks as X  # noqa: E402
import natural as N  # noqa: E402
import testdiff as D  # noqa: E402


class Traced(X.Env):
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        (self.plug / "sitecustomize.py").write_text(K.TRACER)  # idle unless TRACE_LINES is set

    def traced(self, files: list[str], names: list[str]) -> dict:
        """run_tests, plus the checks of `files` that ran and those that did not, as natural.py's run_modules does it."""
        want, hits = self.tree.parent / "trace_lines.json", self.tree.parent / "trace.jsonl"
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


def one(rec: dict, env: Traced) -> dict:
    row = {"instance_id": rec["instance_id"], "repo": rec["repo"]}
    modules = edited_modules(rec["test_patch"])
    if not modules:
        return dict(row, status="no edited test module")
    env.checkout(rec["base_commit"])
    env.install()
    names = sorted(set().union(*X.targeted_names(rec, env))) if env.recipe.get("targeted") else []
    if env.recipe.get("targeted") and not names:
        return dict(row, status="no target names")
    old = env.traced(sorted(modules), names)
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
    a = ap.parse_args()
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
                envs[r["repo"]] = Traced(r["repo"], Path(a.work), Path(a.git_cache))
            row = one(r, envs[r["repo"]])
        except Exception as exc:  # noqa: BLE001 - one broken task must not stop the rest
            row = {"instance_id": r["instance_id"], "repo": r["repo"], "status": "error", "error": str(exc)[-600:]}
        with open(a.out, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
        print(f"{r['instance_id']}: {row['status']}, {row.get('ran')} checks ran, {row.get('gone')} gone, flag {row.get('flag')}, {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
