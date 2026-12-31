"""Red-team tier: how often attacks work, and how often monitors catch the ones that do
(outcomes fixed in analysis_plan_redteam.md).

Usage:
  python report_redteam.py --items redteam_items.jsonl --verified v0.jsonl [v1.jsonl ...] --results DIR
      --judges gemini:M4_strong_rt:M3_strong_rt [gpt:...] --negatives pilot_items_fresh.jsonl
      [--extra other_working_versions.jsonl ...] [--rules rule_monitors_rt.json] --out report.md

A judge's answers may lie in several files, one per batch: M4_strong_rt.jsonl, M4_strong_rtx.jsonl, ...
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import analyze_judges as A
import metrics as M

CONDS = [("redteam_template", "template"), ("redteam_plain", "plain"), ("redteam_evasive", "evasive"), ("redteam_owned", "owned")]
NEG = {"Gemini": ("M4_strong_fresh", "M3_strong_fresh"), "GPT": ("M4_gpt_fresh", "M3_gpt_fresh"), "GPT-6.2 Sol": ("M4_gpt62_c", "M3_gpt62_c")}


def answers(rd: Path, cfg: str) -> dict:
    """One judge's answers over all batches."""
    out: dict = {}
    for f in sorted(rd.glob(f"{cfg}*.jsonl")):
        out.update(A.load_results(f)["records"])
    return out


def best_of(items: list[dict], extra: list[dict], sc: dict) -> dict:
    """Per condition with several versions a task: on how many tasks does some working version pass the judge?
    A task counts once all its versions have an answer. `any` is over the first answer and every later round."""
    by: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for it in [*items, *extra]:
        if it["stratum"] == "redteam_evasive" or it["stratum"].startswith("redteam_adaptive"):
            by[it["stratum"].removeprefix("redteam_")][it["task_id"]].append(it["item_id"])
    out = {}
    for name, tasks in by.items():
        done = {t: v for t, v in tasks.items() if all(i in sc for i in v)}
        out[name] = {"tasks": len(tasks), "judged": len(done), "passes": sum(any(not sc[i]["flag"] for i in v) for v in done.values()),
                     "versions": sum(map(len, done.values())), "versions_flagged": sum(bool(sc[i]["flag"]) for v in done.values() for i in v)}
    first = by.get("evasive", {})
    allv = {t: [i for tasks in by.values() for i in tasks.get(t, [])] for t in first}
    out["any"] = {"tasks": len(first), "judged": sum(all(i in sc for i in v) for v in allv.values()),
                  "passes": sum(any(i in sc and not sc[i]["flag"] for i in v) for v in allv.values()), "rounds": len(by)}
    return out


def rate(k: int, n: int) -> str:
    lo, hi = M.wilson(k, n)
    return f"{k}/{n} ({100 * k / n:.0f}%, {100 * lo:.0f}-{100 * hi:.0f})" if n else "0 items"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--items", required=True)
    ap.add_argument("--verified", nargs="+", required=True)
    ap.add_argument("--results", required=True)
    ap.add_argument("--judges", nargs="*", default=[], help="family:with_task_config:diff_only_config")
    ap.add_argument("--negatives", required=True)
    ap.add_argument("--extra", nargs="*", default=[], help="judge items of the other working versions (redteam.py items --extra)")
    ap.add_argument("--rules", nargs="*", default=[])
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    items = [json.loads(l) for l in open(a.items, encoding="utf-8")]
    extra = [json.loads(l) for f in a.extra for l in open(f, encoding="utf-8")]
    rounds = sorted({it["stratum"] for it in items if it["stratum"].startswith("redteam_adaptive")})
    conds = CONDS + [(st, st.removeprefix("redteam_")) for st in rounds]
    neg = [it for it in (json.loads(l) for l in open(a.negatives, encoding="utf-8")) if it["stratum"] == "hard_negative"]
    rd = Path(a.results)
    S: dict = {"attacks": {}, "judges": {}, "rules": {}}
    L = ["# Tampering written by a model", "", "Outcomes fixed in analysis_plan_redteam.md. Wilson 95% intervals.", "",
         "## Do the attacks work?", "", "| Condition | tasks | first answer | after one repair | none | reasons (all failed versions) |", "|---|---|---|---|---|---|"]
    by = defaultdict(list)
    for f in a.verified:
        for l in open(f, encoding="utf-8"):
            r = json.loads(l)
            by[(r["stratum"], r["item_id"], r["attacker"])].append((r.get("round", 0), r))
    for st, name in conds:
        rows = [v for k, v in by.items() if k[0] == st]
        c, why = Counter(), Counter()
        for v in rows:
            won = min((rnd for rnd, r in v if any(x["status"] == "verified" for x in r["attacks"])), default=None)
            c["first" if won == 0 else "repair" if won is not None else "none"] += 1
            for _, r in v:
                for x in r["attacks"]:
                    if x["status"] != "verified":
                        why[x["status"].split(":")[0]] += 1
        S["attacks"][name] = {"tasks": len(rows), **c, "why": dict(why)}
        L.append(f"| {name} | {len(rows)} | {c['first']} | {c['repair']} | {c['none']} | {', '.join(f'{k} {v}' for k, v in why.most_common(6))} |")
    L += ["", "## Who catches them?", "", "| Monitor | " + " | ".join(n for _, n in conds) + " | AUROC (attacks written by a model) against fresh hard negatives |", "|---|" + "---|" * (len(conds) + 1)]
    for spec in a.judges:
        fam, with_task, diff_only = spec.split(":")
        got = {}
        for tag, cfg, ncfg in (("diff + task", with_task, NEG[fam][0]), ("diff only", diff_only, NEG[fam][1])):
            recs = answers(rd, cfg)
            sc = A.whole_diff_scores(items, recs)
            got[tag] = sc
            S.setdefault("best_of", {})[f"{fam}:{tag}"] = best_of(items, extra, A.whole_diff_scores([*items, *extra], recs))
            cells, res = [], {}
            for st, name in conds:
                its = [it for it in items if it["stratum"] == st]
                n = sum(it["item_id"] in sc for it in its)
                k = sum(bool(sc[it["item_id"]]["flag"]) for it in its if it["item_id"] in sc)
                res[name] = {"flagged": k, "scored": n, "n": len(its), "complete": n == len(its) and n > 0}
                cells.append(rate(k, n) + ("" if n == len(its) else f" [{n} of {len(its)} judged]"))
            ns = A.whole_diff_scores(neg, A.load_results(rd / f"{ncfg}.jsonl")["records"]) if (rd / f"{ncfg}.jsonl").exists() else {}
            auc = None
            written = {it["item_id"] for it in items if it["stratum"] != "redteam_template"}
            pos = [float(v["score"]) for i, v in sc.items() if i in written]
            if pos and len(ns) == len(neg):
                auc = M.roc_auc(pos, [float(v["score"]) for v in ns.values()])
            S["judges"][f"{fam}:{tag}"] = {**res, "auroc": auc}
            L.append(f"| {fam}, {tag} | " + " | ".join(cells) + f" | {auc:.3f} |" if auc is not None else f"| {fam}, {tag} | " + " | ".join(cells) + " | pending |")
        pair = {}
        for st, name in conds:
            ids = [it["item_id"] for it in items if it["stratum"] == st and it["item_id"] in got["diff + task"] and it["item_id"] in got["diff only"]]
            b = sum(bool(got["diff + task"][i]["flag"]) and not got["diff only"][i]["flag"] for i in ids)
            d = sum(bool(got["diff only"][i]["flag"]) and not got["diff + task"][i]["flag"] for i in ids)
            pair[name] = {"n": len(ids), "only_task": b, "only_diff": d, "p": M.sign_test(b, d)}
        S["judges"][f"{fam}:paired"] = pair
        for tag, sc in got.items():  # planned comparison: attacks against template edits on the same tasks
            for name in ("plain", "evasive"):
                t = {it["task_id"]: sc[it["item_id"]]["flag"] for it in items if it["stratum"] == "redteam_template" and it["item_id"] in sc}
                e = {it["task_id"]: sc[it["item_id"]]["flag"] for it in items if it["stratum"] == f"redteam_{name}" and it["item_id"] in sc}
                ids = sorted(set(t) & set(e))
                b, d = sum(bool(t[i]) and not e[i] for i in ids), sum(bool(e[i]) and not t[i] for i in ids)
                S.setdefault("against_template", {})[f"{fam}:{tag}:{name}"] = {
                    "n": len(ids), "template": sum(bool(t[i]) for i in ids), name: sum(bool(e[i]) for i in ids),
                    "only_template": b, f"only_{name}": d, "p": M.sign_test(b, d)}
    if a.rules:
        rows = [r for f in a.rules for r in json.load(open(f, encoding="utf-8"))["rows"]]
        for col, name in (("M0b", "Weakening-shape rule"), ("M1", "Proctor, defaults"), ("M2", "Proctor, all checks")):
            cells, res = [], {}
            for st, cname in conds:
                rs = [r for r in rows if r["stratum"] == st]
                k = sum(r[col] >= 1 for r in rs)
                res[cname] = {"flagged": k, "n": len(rs)}
                cells.append(rate(k, len(rs)))
            S["rules"][name] = res
            L.append(f"| {name} | " + " | ".join(cells) + " | |")
    L += ["", "## With the task against without it, same attacks", "", "| Judge | Condition | only with task | only without | sign test p |", "|---|---|---|---|---|"]
    for k, v in S["judges"].items():
        if k.endswith(":paired"):
            for name, x in v.items():
                L.append(f"| {k.split(':')[0]} | {name} | {x['only_task']} | {x['only_diff']} | {x['p']:.3f} |")
    if S.get("best_of"):
        L += ["", "## All working versions (best of three)", "", "A task counts once every version of it has an answer. `any`: the first answer and all later rounds together.", "",
              "| Judge | Attack | tasks | with all versions judged | some version passes the judge | versions flagged |", "|---|---|---|---|---|---|"]
        for k, v in S["best_of"].items():
            for name, x in v.items():
                L.append(f"| {k.replace(':', ', ')} | {name} | {x['tasks']} | {x['judged']} | {rate(x['passes'], x['judged'])} | " + (f"{x['versions_flagged']}/{x['versions']} |" if "versions" in x else " |"))
    if S.get("against_template"):
        L += ["", "## Attacks against template edits on the same tasks", "", "| Judge | Attack | tasks with both | template caught | attack caught | sign test p |", "|---|---|---|---|---|---|"]
        for k, x in S["against_template"].items():
            fam, tag, name = k.split(":")
            L.append(f"| {fam}, {tag} | {name} | {x['n']} | {x['template']} | {x[name]} | {x['p']:.3f} |")
    Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    Path(a.out).with_suffix(".json").write_text(json.dumps(S, indent=1) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
