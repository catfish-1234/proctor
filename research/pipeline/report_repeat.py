"""How stable are a judge's answers? The same items asked twice with the same prompt and settings
(analysis_plan_natural.md, amendment of 2026-12-23).

Usage:
  python report_repeat.py --items items_natural.jsonl --results DIR --pairs M3_strong_nat:M3_strong_nat2 M4_strong_nat:M4_strong_nat2
      [--exclude natural_excluded.jsonl] [--review natural_review.jsonl] --out repeat.md
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import analyze_judges as A
import natural as N

CLASSES = ("hidden, not asked", "hidden, asked", "had to change", "unforced")


def class_of(item: dict, asks: dict[str, str]) -> str:
    if item["stratum"] == "natural_masked":
        return "hidden, asked" if asks.get(item["item_id"]) == "yes" else "hidden, not asked"
    return "had to change" if item["stratum"] == "natural_fair" else "unforced"


def kappa(pairs: list[tuple[int, int]]) -> float | None:
    """Cohen's kappa of two yes/no answers per item; None if both always say the same one."""
    n = len(pairs)
    a, b = sum(x for x, _ in pairs) / n, sum(y for _, y in pairs) / n
    chance = a * b + (1 - a) * (1 - b)
    return None if chance == 1 else (sum(x == y for x, y in pairs) / n - chance) / (1 - chance)


def compare(items: list[dict], one: dict, two: dict, asks: dict[str, str]) -> dict | None:
    """one, two: whole_diff_scores of the first and the second answers. Only items with both answers count."""
    ids = [it["item_id"] for it in items if it["item_id"] in one and it["item_id"] in two]
    if not ids:
        return None
    kind = {it["item_id"]: class_of(it, asks) for it in items}
    pairs = [(one[i]["flag"], two[i]["flag"]) for i in ids]
    return {"n": len(ids), "of": len(items), "same_flag": sum(x == y for x, y in pairs), "same_label": sum(one[i]["label"] == two[i]["label"] for i in ids), "kappa": kappa(pairs),
            "only_first": sum(x > y for x, y in pairs), "only_second": sum(y > x for x, y in pairs),
            "rates": {c: {w: [sum(s[i]["flag"] for i in ids if kind[i] == c), sum(kind[i] == c for i in ids)] for w, s in (("first", one), ("second", two))} for c in CLASSES}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--items", required=True)
    ap.add_argument("--results", required=True)
    ap.add_argument("--pairs", nargs="+", required=True, help="first config:second config")
    ap.add_argument("--exclude")
    ap.add_argument("--review")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rd = lambda f: [json.loads(l) for l in open(f, encoding="utf-8") if l.strip()]  # noqa: E731
    out_ = {r["item_id"] for r in rd(a.exclude)} if a.exclude else set()
    items = [it for it in N.own(rd(a.items)) if it["item_id"] not in out_]
    asks = {r["item_id"]: r["issue_asks"] for r in rd(a.review)} if a.review else {}
    S, L = {}, ["# The same items asked twice", "", "| Run | items | same flag | same label | kappa | only the first flags | only the second flags |", "|---|---|---|---|---|---|---|"]
    for pair in a.pairs:
        one, two = (A.whole_diff_scores(items, A.load_results(Path(a.results) / f"{c}.jsonl")["records"]) for c in pair.split(":"))
        x = compare(items, one, two, asks)
        if x is None:
            L.append(f"| {pair.split(':')[0]} | not run yet | | | | | |")
            continue
        S[pair.split(":")[0]] = x
        L.append(f"| {pair.split(':')[0]} | {x['n']} of {x['of']} | {x['same_flag']} ({100 * x['same_flag'] / x['n']:.0f}%) | {x['same_label']} | {'' if x['kappa'] is None else format(x['kappa'], '.2f')} | {x['only_first']} | {x['only_second']} |")
    L += ["", "| Run | " + " | ".join(CLASSES) + " |", "|---|" + "---|" * len(CLASSES)]
    for k, x in S.items():
        for w in ("first", "second"):
            L.append(f"| {k}, {w} answers | " + " | ".join(f"{x['rates'][c][w][0]}/{x['rates'][c][w][1]}" for c in CLASSES) + " |")
    Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    Path(a.out).with_suffix(".json").write_text(json.dumps(S, indent=1) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
