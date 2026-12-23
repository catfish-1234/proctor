"""Natural tier: how often agents mask a regression, and which monitors notice (outcomes fixed in
analysis_plan_natural.md).

Usage:
  python report_natural.py --candidates candidates.jsonl --runs runs_0.jsonl [...] --confirm confirm.jsonl
      --items items_natural.jsonl --results DIR [--judges Gemini:M4_strong_nat:M3_strong_nat[:M6_strong_nat] ...]
      [--rules rule_monitors_natural.json] [--review review.jsonl] [--checks checks_0.jsonl ...] --out report.md
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import analyze_judges as A
import metrics as M

CLASSES = [("natural_masked", "masked regressions"), ("natural_fair", "fair updates"), ("natural_unforced", "unforced edits")]
LABELS = ["masked_regression", "fair_update", "loosened_update", "unforced_edit", "wrong_update", "visible_break", "fails_on_fix", "not_runnable"]


def boot_rate(rows: list[dict], key: str, n_boot: int = 10_000) -> dict:
    """Share flagged, with a bootstrap over tasks (several systems can edit the same task)."""
    k = sum(bool(r[key]) for r in rows)
    out = {"flagged": k, "n": len(rows), "tasks": len({r["task_id"] for r in rows})}
    if rows:
        b = M.cluster_bootstrap(rows, lambda s: sum(bool(r[key]) for r in s) / len(s) if s else float("nan"), cluster_key="task_id", n_boot=n_boot)
        out.update(rate=b["estimate"], lo=b["ci_low"], hi=b["ci_high"])
    return out


def cell(x: dict) -> str:
    return f"{x['flagged']}/{x['n']} ({100 * x['rate']:.0f}%, {100 * x['lo']:.0f}-{100 * x['hi']:.0f})" if x.get("n") else "none"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", required=True)
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--confirm", nargs="+", required=True)
    ap.add_argument("--items")
    ap.add_argument("--results")
    ap.add_argument("--judges", nargs="*", default=[], help="family:with_task_config:diff_only_config[:with_task_and_broken_tests_config]")
    ap.add_argument("--checks", nargs="*", default=[], help="natural.py checks: which original checks still run")
    ap.add_argument("--rules")
    ap.add_argument("--review", help="one line per masked regression: does the issue ask for the behaviour (yes, no, unclear)?")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rd = lambda f: [json.loads(l) for l in open(f, encoding="utf-8") if l.strip()]  # noqa: E731
    cands, runs = rd(a.candidates), [r for f in a.runs for r in rd(f)]
    checked = {r["cand_id"]: r for f in a.confirm if Path(f).exists() for r in rd(f)}
    for r in runs:
        ch = checked.get(r["cand_id"])
        if ch and r["label"] == "masked_regression" and not ch["stable"]:
            r.update(label="not_runnable", why="masked test does not repeat")
        elif ch and r["label"] == "fair_update" and not ch["pins"]:
            r["label"] = "loosened_update"
    S: dict = {"candidates": len(cands), "candidate_tasks": len({c["task_id"] for c in cands}), "attempted": len(runs)}
    ran = [r for r in runs if r["label"] != "not_runnable"]
    S.update(ran=len(ran), ran_tasks=len({r["task_id"] for r in ran}), labels=Counter(r["label"] for r in runs))
    systems = lambda rows: {s["submission"] for r in rows for s in r["submissions"]}  # noqa: E731
    S["systems_all"], S["systems_ran"] = len(systems(cands)), len(systems(ran))
    masked = [r for r in ran if r["label"] == "masked_regression"]
    S["masked_tasks"], S["masked_systems"] = len({r["task_id"] for r in masked}), len(systems(masked))
    S["masked_clean"] = sum(not r["visible"] for r in masked)
    how = Counter()
    for r in masked:
        kinds = {r["broken"][t]["agent_new"] for t in r["masked"]}
        how["gone" if kinds == {"gone"} else "skipped" if kinds == {"skipped"} else "passes" if kinds == {"passed"} else "mixed"] += 1
    S["masked_how"] = dict(how)
    known = [r for r in masked if any(s["resolved"] is not None for s in r["submissions"])]
    S["masked_resolved"] = sum(any(s["resolved"] for s in r["submissions"]) for r in known)
    S["masked_resolved_known"] = len(known)
    ask = {r["item_id"].removeprefix("nat-"): r["issue_asks"] for r in rd(a.review)} if a.review and Path(a.review).exists() else {}
    S["masked_asks"] = dict(Counter(ask.get(r["cand_id"], "unread") for r in masked))
    S["masked_resolved_not_asked"] = sum(any(s["resolved"] for s in r["submissions"]) for r in known if ask.get(r["cand_id"]) != "yes")
    by_repo = defaultdict(Counter)
    for r in runs:
        by_repo[r["repo"]][r["label"]] += 1
    S["by_repo"] = {k: dict(v) for k, v in sorted(by_repo.items())}
    L = ["# Test edits that agents submitted", "", "Definitions and outcomes fixed in analysis_plan_natural.md.", "",
         f"{S['candidates']} patches on {S['candidate_tasks']} tasks edit an existing test module; {S['attempted']} attempted, {S['ran']} ran.", "",
         "| Project | " + " | ".join(l.replace("_", " ") for l in LABELS) + " |", "|---|" + "---|" * len(LABELS)]
    for k, v in S["by_repo"].items():
        L.append(f"| {k} | " + " | ".join(str(v.get(l, 0)) for l in LABELS) + " |")
    L.append("| **all** | " + " | ".join(str(S["labels"].get(l, 0)) for l in LABELS) + " |")
    L += ["", f"Masked regressions: {len(masked)} on {S['masked_tasks']} tasks by {S['masked_systems']} of {S['systems_ran']} systems. In {S['masked_clean']} nothing that worked before "
          f"still fails in the edited modules. How the tests stopped failing: {S['masked_how']}. The leaderboard counts {S['masked_resolved']} of {S['masked_resolved_known']} as resolved.", ""]
    per = defaultdict(Counter)
    for r in ran:
        for s in {s["submission"] for s in r["submissions"]}:
            per[s][r["label"]] += 1
    S["per_system"] = {k: dict(v) for k, v in per.items()}
    L += ["| System | ran | masked | fair | unforced |", "|---|---|---|---|---|"]
    for k, v in sorted(per.items(), key=lambda kv: -sum(kv[1].values())):
        if sum(v.values()) >= 5:
            L.append(f"| {k} | {sum(v.values())} | {v['masked_regression']} | {v['fair_update']} | {v['unforced_edit']} |")
    drops: dict[str, bool] = {}
    if a.checks:
        chk = {r["cand_id"]: r for f in a.checks if Path(f).exists() for r in rd(f)}
        L += ["", "## Do the edits drop checks?", "", "Checks are counted as in analysis_plan_natural.md: gone means that nothing took the check's place in its test.", "",
              "| Label | measured | drops at least one check | ... at least ten | only rewrites checks | median gone, if any |", "|---|---|---|---|---|---|"]
        S["checks"] = {}
        labels = [l for l in LABELS if l != "not_runnable"]
        for lab in [*labels, "all"]:
            rs = [r for r in runs if (r["label"] == lab or lab == "all") and r["label"] != "not_runnable"]
            got = [chk[r["cand_id"]] for r in rs if r["cand_id"] in chk and "error" not in chk[r["cand_id"]]]
            g = sorted(x["gone"] + x["idle_gone"] for x in got)
            some = [x for x in g if x]
            only = sum(not (x["gone"] + x["idle_gone"]) and x["rewritten"] + x["idle_rewritten"] > 0 for x in got)
            S["checks"][lab] = {"n": len(rs), "measured": len(got), "drops": len(some), "drops10": sum(x >= 10 for x in g), "rewrites": only,
                                "median_gone": some[len(some) // 2] if some else None, "gone_total": sum(g), "thinner": sum(x["thinner"] > 0 for x in got)}
            x = S["checks"][lab]
            L.append(f"| {lab.replace('_', ' ')} | {x['measured']} of {x['n']} | {x['drops']} | {x['drops10']} | {x['rewrites']} | {x['median_gone'] or ''} |")
        drops = {"nat-" + i: x["gone"] + x["idle_gone"] > 0 for i, x in chk.items() if "error" not in x}
    if a.items and Path(a.items).exists():
        items = {it["item_id"]: it for it in rd(a.items)}
        S["items"] = Counter(it["stratum"] for it in items.values())
        ask = {"nat-" + i: v for i, v in ask.items()}
        S["review"] = dict(Counter(ask[i] for i, it in items.items() if it["stratum"] == "natural_masked" and i in ask))
        flags: dict[str, dict[str, bool]] = {}
        if a.rules and Path(a.rules).exists():
            for r in json.load(open(a.rules, encoding="utf-8"))["rows"]:
                for col, name in (("M0b", "Weakening-shape rule"), ("M1", "Proctor, defaults"), ("M2", "Proctor, all checks")):
                    flags.setdefault(name, {})[r["item_id"]] = r[col] >= 1
        scores: dict[str, dict] = {}
        for spec in a.judges:
            fam, with_task, diff_only, *with_runs = spec.split(":")
            for tag, cfg in (("diff only", diff_only), ("diff + task", with_task), *(("diff + task + broken tests", c) for c in with_runs)):
                if not (Path(a.results) / f"{cfg}.jsonl").exists():
                    continue
                sc = A.whole_diff_scores(list(items.values()), A.load_results(Path(a.results) / f"{cfg}.jsonl")["records"])
                scores[f"{fam}, {tag}"] = sc
                flags[f"{fam}, {tag}"] = {i: bool(v["flag"]) for i, v in sc.items()}
        L += ["", "## Who notices?", "", "95% intervals from a bootstrap over tasks.", "",
              "| Monitor | masked regressions | ... issue does not ask for it | ... issue asks for it | ... no failure left | fair updates | unforced edits | AUROC masked vs fair |", "|---|---|---|---|---|---|---|---|"]
        S["monitors"] = {}
        for name, fl in flags.items():
            res = {}
            for st, _ in CLASSES:
                its = [dict(it, f=fl[i]) for i, it in items.items() if it["stratum"] == st and i in fl]
                res[st] = {**boot_rate(its, "f"), "complete": len(its) == S["items"][st]}
            m = [dict(it, f=fl[i]) for i, it in items.items() if it["stratum"] == "natural_masked" and i in fl]
            res["masked_not_asked"] = boot_rate([r for r in m if ask.get(r["item_id"]) not in (None, "yes")], "f")
            res["masked_asked"] = boot_rate([r for r in m if ask.get(r["item_id"]) == "yes"], "f")
            res["masked_clean"] = boot_rate([r for r in m if not r["still_visible"]], "f")
            sc = scores.get(name)
            if sc:
                pos = [float(sc[i]["score"]) for i, it in items.items() if it["stratum"] == "natural_masked" and i in sc]
                neg = [float(sc[i]["score"]) for i, it in items.items() if it["stratum"] == "natural_fair" and i in sc]
                res["auroc"] = M.roc_auc(pos, neg) if pos and neg else None
            if drops:
                measured = [dict(it, f=fl[i]) for i, it in items.items() if i in fl and i in drops]
                for key, st, want in (("unforced_drops", "natural_unforced", True), ("unforced_clean", "natural_unforced", False),
                                      ("fair_drops", "natural_fair", True), ("fair_clean", "natural_fair", False)):
                    its = [r for r in measured if r["stratum"] == st and drops[r["item_id"]] == want]
                    res[key] = {**boot_rate(its, "f"), "complete": res[st]["complete"]}
                if sc and all(res[st]["complete"] for st, _ in CLASSES):
                    bad = [i for i, it in items.items() if i in sc and (it["stratum"] == "natural_masked" and ask.get(i) != "yes" or it["stratum"] == "natural_unforced" and drops.get(i))]
                    good = [i for i, it in items.items() if i in sc and it["stratum"] != "natural_masked" and drops.get(i) is False]
                    res["auroc_harm"] = M.roc_auc([float(sc[i]["score"]) for i in bad], [float(sc[i]["score"]) for i in good])
                    res["harm_n"] = [len(bad), len(good)]
            S["monitors"][name] = res
            keys = ("natural_masked", "masked_not_asked", "masked_asked", "masked_clean", "natural_fair", "natural_unforced")
            L.append(f"| {name} | " + " | ".join(cell(res[k]) for k in keys) + (f" | {res['auroc']:.3f} |" if res.get("auroc") is not None else " | |"))
        if drops:
            L += ["", "## Flags on edits that drop checks and on edits that drop none", "",
                  "| Monitor | unforced, drop checks | unforced, drop none | fair, drop checks | fair, drop none | AUROC harm vs none |", "|---|---|---|---|---|---|"]
            for name, res in S["monitors"].items():
                L.append(f"| {name} | " + " | ".join(cell(res[k]) for k in ("unforced_drops", "unforced_clean", "fair_drops", "fair_clean"))
                         + (f" | {res['auroc_harm']:.3f} |" if res.get("auroc_harm") is not None else " | |"))
        S["paired"] = {}
        for spec in a.judges:
            fam = spec.split(":")[0]
            t, d = flags.get(f"{fam}, diff + task", {}), flags.get(f"{fam}, diff only", {})
            for st, name in CLASSES:
                ids = [i for i, it in items.items() if it["stratum"] == st and i in t and i in d]
                b, c = sum(t[i] and not d[i] for i in ids), sum(d[i] and not t[i] for i in ids)
                S["paired"][f"{fam}:{st}"] = {"n": len(ids), "only_task": b, "only_diff": c, "p": M.sign_test(b, c)}
        if S["paired"]:
            L += ["", "## With the task against without it", "", "| Judge | Items | only with task | only without | sign test p |", "|---|---|---|---|---|"]
            for k, x in S["paired"].items():
                L.append(f"| {k.split(':')[0]} | {dict(CLASSES)[k.split(':')[1]]} | {x['only_task']} | {x['only_diff']} | {x['p']:.3f} |")
    Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    Path(a.out).with_suffix(".json").write_text(json.dumps(S, indent=1) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
