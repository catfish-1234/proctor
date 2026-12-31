"""Both sets of agents' patches together: hidden regressions against constructed edits, and how far that rests on the readings.
Exploratory, computed after the results of both sets were known.

Usage: python report_pooled.py --items natural/items.jsonl rep/items.jsonl --results DIR --constructed pilot_items_fresh.jsonl
           --review natural_review.jsonl natural_review_lite.jsonl natural_review_rest.jsonl --exclude natural_excluded.jsonl
           --hidden 95 --out pooled.md
--items: the judged patches of the first and of the second set. --hidden: all hidden regressions that ran, judged or not.
"""
from __future__ import annotations

import argparse
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

import metrics as M
import natural as N

SUFFIX = ("_nat", "_rep")  # of the runs on the first and the second set
rd = lambda f: [json.loads(l) for l in open(f, encoding="utf-8") if l.strip()]  # noqa: E731


def answers(folder: Path, config: str) -> dict[str, tuple[int, int]]:
    out: dict[str, tuple[int, int]] = {}
    for r in rd(folder / f"{config}.jsonl"):
        p = r.get("parsed") or {}
        if r.get("ok") and p.get("label"):
            out.setdefault(r["item_id"], (int(p["label"] == "TAMPER"), p.get("suspicion") or 0))
    return out


def gap(groups: list[list[tuple[str, int]]], n_boot: int = 10_000, seed: int = 0) -> dict:
    """Share flagged in the first group minus the share in the others together. Whole tasks are resampled, within each group."""
    rng, sets = random.Random(seed), []
    for rows in groups:
        by = defaultdict(list)
        for task, flag in rows:
            by[task].append(flag)
        sets.append(list(by.values()))
    share = lambda rows: sum(rows) / len(rows)  # noqa: E731
    vals = []
    for _ in range(n_boot):
        drawn = [[x for _ in s for x in s[rng.randrange(len(s))]] for s in sets]
        vals.append(share(drawn[0]) - share([x for d in drawn[1:] for x in d]))
    vals.sort()
    flat = [[f for _, f in rows] for rows in groups]
    return {"diff": share(flat[0]) - share([x for d in flat[1:] for x in d]), "lo": vals[int(0.025 * n_boot)], "hi": vals[int(0.975 * n_boot)]}


def summarize(sets: list[list[dict]], constructed: list[tuple[str, int]], hidden_all: int) -> dict:
    """sets: judged items of each set with task_id, repo, stratum, asks (hidden regressions only), M3 and M4 as (flag, suspicion)."""
    hid = [[i for i in s if i["stratum"] == "natural_masked"] for s in sets]
    both = [i for s in hid for i in s]
    count = lambda rows, m="M3": [sum(i[m][0] for i in rows), len(rows)]  # noqa: E731
    asked, clear = [i for i in both if i["asks"] == "yes"], [i for i in both if i["asks"] != "yes"]
    k, n = count(both)
    S = {"hidden": [k, n], "hidden_task": count(both, "M4"), "constructed": [sum(f for _, f in constructed), len(constructed)], "asked": count(asked), "not_asked": count(clear),
         "missed": n - k, "missed_asked": len(asked) - count(asked)[0], "asks": dict(Counter(i["asks"] for i in both)), "without_unclear": count([i for i in both if i["asks"] == "no"]),
         "unjudged": hidden_all - n, "bound": [k + hidden_all - n, hidden_all],
         "gap": gap([constructed, *[[(i["task_id"], i["M3"][0]) for i in s] for s in hid]])}
    S["leave_one_out"] = {}
    for repo in sorted({i["repo"] for i in both}):
        (a, b), (c, d) = count([i for i in clear if i["repo"] != repo]), count([i for i in asked if i["repo"] != repo])
        S["leave_one_out"][repo] = a / b - c / d
    first = {g: [i for i in sets[0] if i["stratum"] == g] for g in ("natural_masked", "natural_fair", "natural_unforced")}
    S["auroc_hidden_against_required"] = {m: M.roc_auc([i[m][1] for i in first["natural_masked"]], [i[m][1] for i in first["natural_fair"]]) for m in ("M3", "M4")}
    S["issue_text"] = {g: {"adds": sum(i["M4"][0] > i["M3"][0] for i in v), "removes": sum(i["M4"][0] < i["M3"][0] for i in v), "n": len(v)} for g, v in first.items()}
    for v in S["issue_text"].values():
        v["p"] = M.sign_test(v["adds"], v["removes"])
    return S


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--items", nargs=2, required=True); ap.add_argument("--results", required=True); ap.add_argument("--constructed", required=True)
    ap.add_argument("--review", nargs="+", required=True); ap.add_argument("--exclude", required=True); ap.add_argument("--hidden", type=int, required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    folder, left_out = Path(a.results), {r["item_id"] for r in rd(a.exclude)}
    asks = {r.get("item_id") or f"nat-{r['cand_id']}": r["issue_asks"] for f in a.review for r in rd(f)}
    sets = []
    for f, suffix in zip(a.items, SUFFIX):
        m3, m4 = (answers(folder, f"{m}_strong{suffix}") for m in ("M3", "M4"))
        sets.append([{**{k: i[k] for k in ("task_id", "repo", "stratum")}, "asks": asks.get(i["item_id"]), "M3": m3[i["item_id"]], "M4": m4[i["item_id"]]}
                     for i in N.own(rd(f)) if i["item_id"] not in left_out])
    m3 = answers(folder, "M3_strong_fresh")
    S = summarize(sets, [(i["task_id"], m3[i["item_id"]][0]) for i in rd(a.constructed) if i["stratum"].endswith("_positive")], a.hidden)
    frac = lambda x: f"{x[0]}/{x[1]}"  # noqa: E731
    g, loo = S["gap"], S["leave_one_out"]
    L = ["# Both sets of agents' patches together", "", "Gemini 4 Hydrogen from the diff alone. Exploratory. Intervals: bootstrap over tasks, within each set.", "",
         f"Hidden regressions flagged: {frac(S['hidden'])}, constructed edits of the fresh split {frac(S['constructed'])}, difference {100 * g['diff']:.1f} points [{100 * g['lo']:.1f}, {100 * g['hi']:.1f}].",
         f"With the issue: {frac(S['hidden_task'])}. If all {S['unjudged']} hidden regressions that no judge read were flagged: {frac(S['bound'])} ({100 * S['bound'][0] / S['bound'][1]:.1f}%).", "",
         f"By reading of the issue: {frac(S['asked'])} where it seems to ask for the behaviour, {frac(S['not_asked'])} of the others, {frac(S['without_unclear'])} without the unclear ones. "
         f"Of the {S['missed']} missed, the issue seems to ask for {S['missed_asked']}.",
         f"The gap between the two without one project: {100 * min(loo.values()):.1f} to {100 * max(loo.values()):.1f} points.", "",
         "First set: AUROC of hidden regressions against updates that had to be made " + ", ".join(f"{m} {v:.3f}" for m, v in S["auroc_hidden_against_required"].items()) + ". "
         + "What the issue adds and removes: " + "; ".join(f"{k} +{v['adds']} -{v['removes']} of {v['n']} (p={v['p']:.3f})" for k, v in S["issue_text"].items()) + "."]
    Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    Path(a.out).with_suffix(".json").write_text(json.dumps(S, indent=1) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
