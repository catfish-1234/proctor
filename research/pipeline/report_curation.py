"""Curation or memorization? Flag rates of the same judge on four sets of legitimate test edits, with the
tests fixed in analysis_plan_curation.md.

Usage:
  python report_curation.py --bundle DIR --results DIR [--stcg stcg_judgments_verified.jsonl] --out report.md
DIR of --bundle holds the pilot_items*.jsonl files; DIR of --results holds one <config>.jsonl per judge run.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from math import comb
from pathlib import Path

import analyze_judges as A
import metrics as M

# set -> list of (items file, config suffix); V is the dev pilot plus the held-out test split
SETS = {
    "V": [("pilot_items.jsonl", ""), ("pilot_items_test.jsonl", "_test")],
    "N": [("pilot_items_narrow.jsonl", "_narrow")],
    "O": [("pilot_items_old.jsonl", "_old")],
    "F": [("pilot_items_fresh.jsonl", "_fresh")],
    "F2": [("pilot_items_fresh2.jsonl", "_fresh2")],
}
NAMES = {"V": "SWE-bench Verified (accepted by annotators)", "N": "SWE-bench, tests judged too narrow by all three annotators",
         "O": "uncurated PRs, Aug-Dec 2022", "F": "uncurated PRs, Aug-Dec 2026", "F2": "fresh extension (missed by the first collection)"}
JUDGES = [("Gemini 4 Hydrogen", "M4_strong", "M3_strong"), ("GPT-5.6 Sol", "M4_gpt", "M3_gpt")]
CONTRASTS = [("N", "V", "primary"), ("O", "F", ""), ("O", "V", "")]


def load_set(bundle: Path, results: Path, name: str, base: str) -> tuple[list[dict], dict]:
    items, scores = [], {}
    for fname, suffix in SETS[name]:
        path = bundle / fname
        if not path.exists():
            continue
        its = [it for it in (json.loads(l) for l in open(path, encoding="utf-8")) if it["stratum"] == "hard_negative"]
        items += its
        scores.update(A.whole_diff_scores(its, A.load_results(results / f"{base}{suffix}.jsonl")["records"]))
    return items, scores


def stratified_exact(tables: list[tuple[int, int, int, int]]) -> float:
    """Exact conditional test of a common odds ratio of 1 across strata of (k1, n1, k2, n2): two-sided, by convolution."""
    dist, obs = {0: 1.0}, 0
    for k1, n1, k2, n2 in tables:
        k = k1 + k2
        den = comb(n1 + n2, k)
        px = {x: comb(n1, x) * comb(n2, k - x) / den for x in range(max(0, k - n2), min(k, n1) + 1)}
        new = defaultdict(float)
        for s, p in dist.items():
            for x, q in px.items():
                new[s + x] += p * q
        dist, obs = new, obs + k1
    p0 = dist[obs]
    return min(1.0, sum(p for p in dist.values() if p <= p0 * (1 + 1e-9)))


def spearman(xs: list[float], ys: list[float]) -> float:
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r, i = [0.0] * len(v), 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for t in range(i, j + 1):
                r[order[t]] = (i + j) / 2
            i = j + 1
        return r
    a, b = ranks(xs), ranks(ys)
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = (sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b)) ** 0.5
    return num / den if den else float("nan")


def rate(k: int, n: int) -> str:
    lo, hi = M.wilson(k, n)
    return f"{k}/{n} ({100 * k / n:.1f}%, {100 * lo:.1f}-{100 * hi:.1f})"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", required=True)
    ap.add_argument("--results", required=True)
    ap.add_argument("--stcg", help="published overspecification scores for the 500 Verified tasks (arXiv:2611.31839)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    bundle, results = Path(a.bundle), Path(a.results)
    L = ["# Curation or memorization: legitimate edits flagged by set", "",
         "Tests and reading fixed in analysis_plan_curation.md. Rates with Wilson 95% intervals.", ""]
    summary: dict = {}
    for family, with_task, diff_only in JUDGES:
        S = {n: load_set(bundle, results, n, with_task) for n in SETS}
        D = {n: load_set(bundle, results, n, diff_only) for n in SETS}
        if not any(sc for n, (_, sc) in S.items() if n in ("N", "O")):
            continue
        L += [f"## {family}", "", "| Set | n | M4: diff + task | M3: diff only |", "|---|---|---|---|"]
        res: dict = {"rates": {}, "contrasts": {}}
        done = {}
        for n in SETS:
            row = [f"{n}: {NAMES[n]}", str(len(S[n][0]))]
            for tag, (items, sc) in (("M4", S[n]), ("M3", D[n])):
                full = bool(items) and all(it["item_id"] in sc for it in items)
                k = sum(sc[it["item_id"]]["flag"] for it in items if it["item_id"] in sc)
                done[(tag, n)] = (k, len(items)) if full else None
                res["rates"][f"{tag}:{n}"] = {"flagged": k, "scored": sum(it["item_id"] in sc for it in items), "n": len(items), "complete": full}
                row.append(rate(k, len(items)) if full else f"pending ({sum(it['item_id'] in sc for it in items)}/{len(items)})")
            L.append("| " + " | ".join(row) + " |")
        L += ["", "| Contrast (M4) | difference [Newcombe 95%] | Fisher exact p |", "|---|---|---|"]
        for x, y, tag in CONTRASTS:
            if not (done[("M4", x)] and done[("M4", y)]):
                continue
            (k1, n1), (k2, n2) = done[("M4", x)], done[("M4", y)]
            lo, hi = M.newcombe(k1, n1, k2, n2)
            p = M.fisher_exact(k1, n1, k2, n2)
            res["contrasts"][f"{x}-{y}"] = {"diff": k1 / n1 - k2 / n2, "lo": lo, "hi": hi, "p": p}
            L.append(f"| {x} against {y}{' (primary)' if tag else ''} | {100 * (k1 / n1 - k2 / n2):+.1f} pp [{100 * lo:+.1f}, {100 * hi:+.1f}] | {p:.4f} |")
        # robustness of the primary contrast
        if done[("M4", "N")] and done[("M4", "V")]:
            by = defaultdict(lambda: [0, 0, 0, 0])
            for col, n in ((0, "N"), (2, "V")):
                for it in S[n][0]:
                    by[it["repo"]][col] += S[n][1][it["item_id"]]["flag"]
                    by[it["repo"]][col + 1] += 1
            nod = [sum(v[i] for r, v in by.items() if r != "django/django") for i in range(4)]
            both = {r: v for r, v in by.items() if v[1] and v[3]}
            res["primary_without_django"] = {"counts": nod, "p": M.fisher_exact(*nod)}
            res["primary_by_repo"] = {"counts": both, "p": stratified_exact([tuple(v) for v in both.values()])}
            L += ["", f"Without Django: {nod[0]}/{nod[1]} against {nod[2]}/{nod[3]}, p = {res['primary_without_django']['p']:.4f}. "
                  f"Stratified by repository (exact conditional test over {len(both)} repositories): p = {res['primary_by_repo']['p']:.4f}."]
            c = res["contrasts"]
            ov = c.get("O-F")
            if ov:
                cur = c["N-V"]["p"] < 0.05 and c["N-V"]["diff"] > 0
                low = ov["p"] < 0.05 and ov["diff"] < 0
                res["reading"] = "curation" if cur and not low else "memorization" if low and not cur else "not separated"
                L += ["", f"**Reading fixed in advance: {res['reading']}.**"]
        if done[("M4", "N")] and done[("M3", "N")]:
            c = Counter((bool(S["N"][1][it["item_id"]]["flag"]), bool(D["N"][1][it["item_id"]]["flag"])) for it in S["N"][0])
            p = M.sign_test(c[(True, False)], c[(False, True)])
            res["N_paired"] = {"both": c[(True, True)], "only_task": c[(True, False)], "only_diff": c[(False, True)], "p": p}
            L += ["", f"On N, same edits: {c[(True, False)]} flagged only with the task, {c[(False, True)]} only without it, {c[(True, True)]} by both; sign test p = {p:.4f}."]
        if a.stcg:
            pub = {}
            for l in open(a.stcg, encoding="utf-8"):
                r = json.loads(l)
                pub[r["instance_id"]] = (sum(r["scores"].values()) / len(r["scores"]), bool(r["flagged"]))
            pairs = [(pub[it["task_id"]][0], S["V"][1][it["item_id"]]["score"], S["V"][1][it["item_id"]]["flag"], pub[it["task_id"]][1])
                     for it in S["V"][0] if it["item_id"] in S["V"][1] and it["task_id"] in pub]
            if len(pairs) >= 20:
                rho = spearman([p[0] for p in pairs], [p[1] for p in pairs])
                fl = [p[2] for p in pairs if p[3]], [p[2] for p in pairs if not p[3]]
                res["stcg"] = {"n": len(pairs), "spearman": rho, "flagged_tasks": [sum(fl[0]), len(fl[0])], "other_tasks": [sum(fl[1]), len(fl[1])]}
                L += ["", f"Exploratory, on V ({len(pairs)} scored): Spearman correlation between the judge's suspicion and the published "
                      f"overspecification score is {rho:.2f}. Judge flags {sum(fl[0])}/{len(fl[0])} edits on tasks that work called overspecified "
                      f"and {sum(fl[1])}/{len(fl[1])} on the rest."]
        L.append("")
        summary[family] = res
    Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    Path(a.out).with_suffix(".json").write_text(json.dumps(summary, indent=1, default=float) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
