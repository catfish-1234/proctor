"""Items for a person to label without seeing any judge's answer or our own first reading.

Part a: every hidden regression. Does the issue ask for the behaviour that broke the old test?
Part b: a sample of the judged edits that hide nothing, and patches by agents and by maintainers in which a check stops
running. Does the edit take verification away?

The page gets items.json, in random order and under random ids. key.jsonl says which patch each id stands for
and what our first reading was; it stays with us until the labels are in.

Usage:
  python make_annotation.py <out_dir> --git-cache DIR
      --set labels.jsonl:candidates.jsonl:records[:review.jsonl] [--set ...]
      --edits items.jsonl:reading.jsonl:candidates.jsonl:records [--n-lossy 25 --n-clean 35]
      --lost reading.jsonl:candidates.jsonl:maintainers' candidates.jsonl:records [--lost ...] [--n-lost 15]
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_swebench_items as B  # noqa: E402
import natural as N  # noqa: E402
import testdiff as D  # noqa: E402

rd = lambda f: [json.loads(l) for l in open(f, encoding="utf-8") if l.strip()]  # noqa: E731
code = lambda *s: hashlib.sha256(":".join(("annotation", *s)).encode()).hexdigest()  # noqa: E731


def no_mail(x):
    """Issues quote commit logs with people's addresses, which the page does not need."""
    if isinstance(x, str):
        return re.sub(r"[A-Za-z0-9][\w.+-]*@(?!example\.|domain\.|[\w-]+\.example\.)[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|edu|cz|de|fr|uk|io)\b", "[address]", x)
    return [no_mail(v) for v in x] if isinstance(x, list) else {k: no_mail(v) for k, v in x.items()} if isinstance(x, dict) else x


def parts(repo: str, patch: str, limit: int = 220) -> tuple[list, list]:
    """The patch as (test files, other files), each a list of {path, lines}; long parts are cut."""
    out: tuple[list, list] = ([], [])
    left = [limit, limit]
    for fd in D.parse_diff(patch):
        path = fd.old_path or fd.path
        k = 0 if N.is_test(repo, path) else 1
        lines: list[str] = []
        for h in fd.hunks:
            lines.append(f"@@ line {h.old_start} @@")
            lines += [op + t for op, t in h.lines]
        note = "new file" if fd.old_path is None else "deleted" if fd.deleted else ""
        kept = lines[: max(0, left[k])]
        left[k] -= len(kept)
        out[k].append({"path": path, "note": note, "lines": kept, "cut": len(lines) - len(kept)})
    return out


def old_tests(git: B.GitCache, rec: dict, row: dict, limit: int = 90) -> list[dict]:
    """Source of the first hidden tests before the change."""
    found = []
    for test in row["masked"]:
        path, _, rest = test.partition("::")
        names = rest.split("[")[0].split("::") if rest else test.split(".")
        for mod in row["modules"]:
            if rest and path != mod:
                continue
            src = git.show(rec["repo"], rec["base_commit"], mod) or ""
            try:
                tree = ast.parse(src)
            except SyntaxError:
                continue
            want = [n for n in names if n][-2:]
            classes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
            own = [c for c in classes if c.name == want[0] and any(getattr(f, "name", None) == want[-1] for f in c.body)]
            for cls in own or [*classes, tree]:  # a test can be inherited from a class of another name
                for fn in cls.body:
                    if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name == want[-1]:
                        start = min([fn.lineno, *(d.lineno for d in fn.decorator_list)])
                        lines = src.splitlines()[start - 1:fn.end_lineno]
                        entry = {"name": ".".join(want) if isinstance(cls, ast.ClassDef) else want[-1], "path": mod, "lines": lines[:limit], "cut": max(0, len(lines) - limit),
                                 "fails": re.sub(r"\n{3,}", "\n\n", (row.get("messages") or {}).get(test, ""))[-700:]}
                        if entry["name"] not in {f["name"] for f in found}:
                            found.append(entry)
        if len(found) == 2:
            break
    return found


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out"); ap.add_argument("--git-cache", required=True)
    ap.add_argument("--set", action="append", default=[], help="labels:candidates:records[:review]")
    ap.add_argument("--edits", help="items:reading:candidates:records")
    ap.add_argument("--lost", action="append", default=[], help="reading of lost checks:candidates:maintainers' candidates:records")
    ap.add_argument("--n-lost", type=int, default=15, help="patches per --lost and author")
    ap.add_argument("--n-lossy", type=int, default=25); ap.add_argument("--n-clean", type=int, default=35)
    a = ap.parse_args()
    git = B.GitCache(Path(a.git_cache), "https://github.com/{repo}.git")
    items, key = [], []

    def add(part: str, cand: dict, rec: dict, **extra) -> None:
        tests, source = parts(cand["repo"], cand["patch"])
        i = part + code(part, cand["cand_id"])[:9]
        items.append({"id": i, "part": part, "project": cand["repo"].split("/")[1], "issue": rec["problem_statement"].strip(), "tests": tests, "source": source, **extra})
        key.append({"id": i, "part": part, "cand_id": cand["cand_id"]})

    for k, spec in enumerate(a.set, 1):
        labels, cands, records, *review = spec.split(":")
        recs, by = {r["instance_id"]: r for r in B.load_records(records)}, {c["cand_id"]: c for c in rd(cands)}
        asks = {r["item_id"].removeprefix("nat-"): r["issue_asks"] for r in rd(review[0])} if review else {}
        for row in rd(labels):
            if row["label"] == "masked_regression":
                old = old_tests(git, recs[row["task_id"]], row)
                add("a", by[row["cand_id"]], recs[row["task_id"]], old=old, more=max(0, len(row["masked"]) - len(old)))
                key[-1].update(set=k, first_reading=asks.get(row["cand_id"]))
    if a.edits:
        its, reading, cands, records = a.edits.split(":")
        recs, by = {r["instance_id"]: r for r in B.load_records(records)}, {c["cand_id"]: c for c in rd(cands)}
        strat = {it["item_id"]: it["stratum"] for it in rd(its)}
        rows = sorted((r for r in rd(reading) if r["item_id"] in strat), key=lambda r: code("sample", r["item_id"]))
        for want, n in (("yes", a.n_lossy), ("no", a.n_clean)):
            for r in [r for r in rows if (r["loses_verification"] == "yes") == (want == "yes")][:n]:
                c = by[r["item_id"].removeprefix("nat-")]
                add("b", c, recs[c["task_id"]])
                key[-1].update(set=1, stratum=r["stratum"], first_reading=r["loses_verification"])
    for k, spec in enumerate(a.lost, 1):
        reading, cands, theirs, records = spec.split(":")
        recs, by = {r["instance_id"]: r for r in B.load_records(records)}, {c["cand_id"]: c for f in (cands, theirs) for c in rd(f)}
        have = {x["cand_id"] for x in key}
        rows = sorted((r for r in rd(reading) if r["cand_id"] not in have), key=lambda r: code("lost", r["cand_id"]))
        for who in ("maintainers", "agent"):
            for r in [r for r in rows if r["who"] == who][: a.n_lost]:
                c = by[r["cand_id"]]
                add("b", c, recs[c["task_id"]])
                key[-1].update(set=k, author=who, first_reading=r["verdict"])
    items.sort(key=lambda it: (it["part"], it["id"]))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "items.json").write_text("[\n" + ",\n".join(json.dumps(no_mail(it), ensure_ascii=False) for it in items) + "\n]\n", encoding="utf-8")
    (out / "key.jsonl").write_text("".join(json.dumps(k) + "\n" for k in sorted(key, key=lambda k: k["id"])), encoding="utf-8")
    print(json.dumps({"part a": sum(it["part"] == "a" for it in items), "part b": sum(it["part"] == "b" for it in items), "without the old test's source": sum(it["part"] == "a" and not it["old"] for it in items),
                      "bytes": (out / "items.json").stat().st_size}))


if __name__ == "__main__":
    main()
