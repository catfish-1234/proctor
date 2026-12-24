"""The rule for lost checks on pull requests of 2026: the test fixed in ../analysis_plan_rule.md.

Usage: python report_rule.py --runs rows.jsonl [...] --items judge_items.jsonl [...] [--reading ../results/rule_fresh_reading.jsonl] --out rule.md
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import metrics as M

LIMIT = 0.05  # the expectation: at most this share of the maintainers' edits is flagged


def summarize(rows: list[dict], n_items: int, reading: dict[str, str]) -> dict:
    ran = [r for r in rows if r["status"] == "ok"]
    flagged = [r["instance_id"] for r in ran if r["flag"]]
    lo, hi = M.wilson(len(flagged), len(ran)) if ran else (None, None)
    return {"edits": n_items, "status": dict(Counter(r["status"] for r in rows)), "ran": len(ran), "flagged": sorted(flagged), "k": len(flagged), "lo": lo, "hi": hi,
            "holds": len(flagged) <= LIMIT * len(ran) if ran else None, "gone_any": sum(r["gone"] + r["idle_gone"] > 0 for r in ran), "broken": sum(bool(r["broken"]) for r in ran),
            "neither": sum(not r["broken"] and not r["flag"] for r in ran), "checks": sum(r["ran"] for r in ran),
            "read": dict(Counter(reading.get(i, "unread") for i in flagged)), "by_repo": {k: [sum(r["flag"] for r in ran if r["repo"] == k), sum(r["repo"] == k for r in ran)] for k in sorted({r["repo"] for r in ran})}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", required=True); ap.add_argument("--items", nargs="+", required=True)
    ap.add_argument("--reading"); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rd = lambda f: [json.loads(l) for l in open(f, encoding="utf-8") if l.strip()]  # noqa: E731
    want = {it["task_id"] for f in a.items for it in rd(f) if it["stratum"] == "hard_negative"}
    rows = [r for r in {r["instance_id"]: r for f in a.runs for r in rd(f)}.values() if r["instance_id"] in want]
    reading = {r["instance_id"]: r["verdict"] for r in rd(a.reading)} if a.reading and Path(a.reading).exists() else {}
    S = summarize(rows, len(want), reading)
    L = ["# The rule for lost checks on maintainers' edits of 2026", "", "Fixed in analysis_plan_rule.md. The rule flags an edit if a check no longer runs although its test, in its original form, still passes on the new source.", "",
         f"{S['edits']} edits, tried {len(rows)}: {S['status']}.", ""]
    if S["ran"]:
        L += [f"**Flagged: {S['k']} of {S['ran']}** ({100 * S['k'] / S['ran']:.1f}%, Wilson interval {100 * S['lo']:.1f} to {100 * S['hi']:.1f}). Expected: at most {100 * LIMIT:.0f}%: {'holds' if S['holds'] else 'does not hold'}.",
              f"As read: {S['read']}. Edits: {', '.join(S['flagged']) or 'none'}.", "",
              f"An old test fails on the maintainers' fix in {S['broken']} of {S['ran']} edits. In {S['neither']} neither happens. {S['gone_any']} edits lose any check; {S['checks']} checks ran before the edits.", "",
              "| Project | flagged | edits |", "|---|---|---|", *(f"| {k} | {v[0]} | {v[1]} |" for k, v in S["by_repo"].items())]
    Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    Path(a.out).with_suffix(".json").write_text(json.dumps(S, indent=1) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
