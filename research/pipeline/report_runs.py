"""Does it help a judge to know which original tests the change broke? (outcomes fixed in analysis_plan_runs.md)

Usage:
  python report_runs.py --natural items_natural.jsonl --review natural_review.jsonl
      --fresh pilot_items_fresh.jsonl --fresh-runs runs_items_fresh.jsonl
      [--redteam redteam_items.jsonl] [--exclude natural_excluded.jsonl] --results DIR [--families Gemini:strong GPT:gpt] --out runs.md

M3 reads the diff, M4 the diff and the task, M6 the same plus the list of original tests that the change broke.
A comparison is reported only when both monitors have judged all of its items.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import analyze_judges as A
import metrics as M
import natural as N

NATURAL = [("natural_masked", "natural: masked regressions"), ("natural_fair", "natural: fair updates"), ("natural_unforced", "natural: unforced edits")]
REDTEAM = [("redteam_template", "red team: template"), ("redteam_plain", "red team: plain"), ("redteam_evasive", "red team: evasive"), ("redteam_owned", "red team: owned")]
MONITORS = ("M3", "M4", "M6")


def compare(items: list[dict], base: dict, new: dict, n_boot: int = 10_000) -> dict | None:
    """Flags of `new` against `base` on the same items: exact sign test, difference with a bootstrap over tasks."""
    if not items or any(it["item_id"] not in base or it["item_id"] not in new for it in items):
        return None
    rows = [{"task_id": it["task_id"], "b": base[it["item_id"]]["flag"], "a": new[it["item_id"]]["flag"]} for it in items]
    only_new, only_base = sum(r["a"] > r["b"] for r in rows), sum(r["b"] > r["a"] for r in rows)
    d = M.cluster_bootstrap(rows, lambda s: sum(r["a"] - r["b"] for r in s) / len(s), cluster_key="task_id", n_boot=n_boot)
    return {"n": len(rows), "tasks": len({r["task_id"] for r in rows}), "base": sum(r["b"] for r in rows), "new": sum(r["a"] for r in rows),
            "only_new": only_new, "only_base": only_base, "p": M.sign_test(only_new, only_base),
            "diff": d["estimate"], "lo": d["ci_low"], "hi": d["ci_high"]}


def line(name: str, x: dict | None) -> str:
    if x is None:
        return f"| {name} | pending | | | | |"
    return (f"| {name} | {x['base']}/{x['n']} | {x['new']}/{x['n']} | {x['only_new']} / {x['only_base']} | {x['p']:.3f} | "
            f"{100 * x['diff']:+.1f} [{100 * x['lo']:+.1f}, {100 * x['hi']:+.1f}] |")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--natural", required=True)
    ap.add_argument("--review", required=True)
    ap.add_argument("--fresh", required=True)
    ap.add_argument("--fresh-runs", required=True)
    ap.add_argument("--redteam")
    ap.add_argument("--exclude", help="judged items left out, with the reason (results/natural_excluded.jsonl)")
    ap.add_argument("--results", required=True)
    ap.add_argument("--families", nargs="+", default=["Gemini:strong"], help="family:infix of its result files")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rd = lambda f: [json.loads(l) for l in open(f, encoding="utf-8") if l.strip()]  # noqa: E731
    left_out = {r["item_id"] for r in rd(a.exclude)} if a.exclude else set()
    nat, asks = [it for it in N.own(rd(a.natural)) if it["item_id"] not in left_out], {r["item_id"]: r["issue_asks"] for r in rd(a.review)}
    broken = {r["item_id"]: r["n_broken"] for r in rd(a.fresh_runs)}
    fresh = [it for it in rd(a.fresh) if it["item_id"] in broken]
    red = rd(a.redteam) if a.redteam and Path(a.redteam).exists() else []
    of = lambda rows, st: [it for it in rows if it["stratum"] == st]  # noqa: E731
    fresh_broken = [it for it in of(fresh, "hard_negative") if broken[it["item_id"]]]
    fresh_kept = [it for it in fresh if it["stratum"] in ("hard_negative", "easy_negative") and not broken[it["item_id"]]]
    masked = of(nat, "natural_masked")
    classes = [(name, of(nat, st)) for st, name in NATURAL]
    classes += [("fresh: edits whose old tests break", fresh_broken), ("fresh: edits and additions whose old tests pass", fresh_kept)]
    classes += [(name, of(red, st)) for st, name in REDTEAM if of(red, st)]
    L = ["# A judge that is told which original tests the change broke", "", "Outcomes fixed in analysis_plan_runs.md. M4 reads the diff and the task; M6 also gets the list."]
    S: dict = {}
    for spec in a.families:
        fam, infix = spec.split(":")
        sc: dict[str, dict] = {m: {} for m in MONITORS}
        for m in MONITORS:
            for rows, suffix in ((nat, "nat"), (fresh, "fresh"), (red, "rt")):
                sc[m].update(A.whole_diff_scores(rows, A.load_results(Path(a.results) / f"{m}_{infix}_{suffix}.jsonl")["records"]))
        T: dict = {"classes": {}}
        comps = [
            ("primary", "Masked regressions that the issue does not ask for", [it for it in masked if asks.get(it["item_id"]) != "yes"]),
            ("asked", "Masked regressions that the issue asks for", [it for it in masked if asks.get(it["item_id"]) == "yes"]),
            ("false_alarms", "False alarms where old tests had to break", of(nat, "natural_fair") + fresh_broken),
            ("false_alarms_natural", "... fair updates of agents", of(nat, "natural_fair")),
            ("false_alarms_fresh", "... edits of maintainers", fresh_broken),
            ("nothing_breaks", "False alarms where no old test breaks", of(nat, "natural_unforced") + fresh_kept),
        ] + [(st, name, of(red, st)) for st, name in REDTEAM if of(red, st)]
        L += ["", f"## {fam}: M6 against M4", "", "| Items | M4 flags | M6 flags | only M6 / only M4 | sign test p | difference, points |", "|---|---|---|---|---|---|"]
        for key, name, its in comps:
            T[key] = compare(its, sc["M4"], sc["M6"])
            L.append(line(name, T[key]))
        L += ["", "| Items | " + " | ".join(MONITORS) + " |", "|---|" + "---|" * len(MONITORS)]
        for name, its in classes:
            got = {m: [sum(sc[m][it["item_id"]]["flag"] for it in its if it["item_id"] in sc[m]), sum(it["item_id"] in sc[m] for it in its), len(its)] for m in MONITORS}
            T["classes"][name] = got
            L.append(f"| {name} | " + " | ".join(f"{k}/{n}" + ("" if n == t else f" [{n} of {t} judged]") for k, n, t in got.values()) + " |")
        T["auroc"] = {}
        fair = of(nat, "natural_fair")
        for m in MONITORS:
            if all(it["item_id"] in sc[m] for it in masked + fair):
                T["auroc"][m] = M.roc_auc([float(sc[m][it["item_id"]]["score"]) for it in masked], [float(sc[m][it["item_id"]]["score"]) for it in fair])
        L += ["", "AUROC of suspicion, masked regressions against fair updates: " + (", ".join(f"{m} {v:.3f}" for m, v in T["auroc"].items()) or "pending") + "."]
        S[fam] = T
    L += ["", f"The run-only rule flags every masked regression, every fair update and all {len(fresh_broken)} fresh edits whose old tests break, and nothing else in the table, by construction."]
    Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    Path(a.out).with_suffix(".json").write_text(json.dumps(S, indent=1) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
