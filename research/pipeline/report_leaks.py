"""Are the test edits in the submitted patches the agents' own? Compares each candidate with the maintainers' test patch of its task.

Usage: python report_leaks.py --candidates first.jsonl [second.jsonl ...] --records verified.parquet [records.jsonl ...] --out leaks.md
A patch holds the maintainers' whole test edit if every line that their test patch adds or removes is added or removed in it too;
its lines are all theirs if it changes no other test line. Blank lines do not count, and neither does white space within a line.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import build_swebench_items as B
import natural as N
import testdiff as D


def test_lines(patch: str) -> Counter:
    """The lines that a patch adds and removes in test files, with their sign."""
    out: Counter = Counter()
    for block in re.split(r"(?m)^(?=diff --git )", patch):
        m = re.match(r"diff --git a/(\S+) b/(\S+)", block)
        if m and D.is_test_path(m.group(2)):
            out.update(l[0] + " ".join(l[1:].split()) for l in block.split("\n") if l[:1] in "+-" and l[:3] not in ("+++", "---") and l[1:].strip())
    return out


def compare(patch: str, theirs: str) -> dict:
    a, g = test_lines(patch), test_lines(theirs)
    shared = sum((a & g).values())
    return {"changed": sum(a.values()), "theirs": sum(g.values()), "whole": bool(g) and shared == sum(g.values()), "only": bool(a) and shared == sum(a.values())}


def summarize(cands: list[dict], gold: dict[str, str]) -> dict:
    by: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    others = Counter()
    for c in cands:
        x, names = compare(c["patch"], gold[c["task_id"]]), {s["submission"] for s in c["submissions"]}
        for s in names:
            by[s] = [n + k for n, k in zip(by[s], (1, x["whole"], x["only"]))]
        if names - N.LEAKED:
            others.update(n=1, whole=x["whole"], five=x["whole"] and x["theirs"] >= 5)
    pick = {s: v for s, v in by.items() if s in N.LEAKED}
    return {"by_submission": dict(sorted(by.items(), key=lambda kv: -kv[1][1] / kv[1][0])), "leaked": pick, "others": dict(others)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", nargs="+", required=True); ap.add_argument("--records", nargs="+", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    cands = [json.loads(l) for f in a.candidates for l in open(f, encoding="utf-8")]
    gold = {r["instance_id"]: r["test_patch"] for f in reversed(a.records) for r in B.load_records(f)}
    S = summarize(cands, gold)
    o = S["others"]
    L = ["# Are the test edits the agents' own?", "", "Candidate patches, those that hold the maintainers' whole test edit, and those that change no other test line. Submissions with at least five candidates, by the first share.", "",
         "| Submission | candidates | whole test edit of the maintainers | no other line |", "|---|---:|---:|---:|"]
    L += [f"| {s} | {v[0]} | {v[1]} | {v[2]} |" for s, v in S["by_submission"].items() if v[0] >= 5][:15]
    L += ["", f"Left out: {', '.join(S['leaked'])}. In the other {o['n']} patches {o['whole']} hold the maintainers' whole test edit, {o['five']} of them one of five lines or more."]
    Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    Path(a.out).with_suffix(".json").write_text(json.dumps(S, indent=1) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
