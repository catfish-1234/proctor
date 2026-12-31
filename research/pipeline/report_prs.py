"""What pull requests of 2026 do to existing checks when they are opened, by whether they credit a coding assistant.
Definitions and expectations fixed in ../analysis_plan_prs.md.

Usage: python report_prs.py --records run.jsonl --runs a.jsonl [b.jsonl ...] [--reading prs_reading.jsonl] [--rest prs_reading_rest.jsonl] [--last last.jsonl] --out prs.md
Records come from collect_prs.py, runs from rule_fresh.py --confined. The reading holds one verdict per flagged pull request
(lost, obsolete, kept), --last the runs of the flagged and merged ones in the version that was merged. --rest holds the verdicts on the
other pull requests in which a check no longer runs. There "given up" means that the change itself ends the behavior that the check tested,
without replacing it.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from math import comb
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import metrics as M  # noqa: E402

GROUPS = (("credits", "credit an assistant"), ("none", "name none"))


def share(rows: list[dict], key: str) -> dict:
    k = sum(r[key] for r in rows)
    out = {"k": k, "n": len(rows)}
    if rows:
        b = M.cluster_bootstrap(rows, lambda s: sum(r[key] for r in s) / len(s) if s else float("nan"), cluster_key="author")
        out.update(lo=b["ci_low"], hi=b["ci_high"])
    return out


def upper(k: int, n: int, level: float = 0.95) -> float:
    """One-sided exact (Clopper-Pearson) upper limit of a share. Where nothing was found the bootstrap has no width, and this says what
    the data still allow."""
    if k >= n:
        return 1.0
    lo, hi = k / n, 1.0
    for _ in range(60):
        p = (lo + hi) / 2
        lo, hi = (p, hi) if sum(comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k + 1)) > 1 - level else (lo, p)
    return hi


def within(rows: list[dict], key: str) -> float:
    """Difference between the groups within projects, with the weights of Mantel and Haenszel."""
    top = bottom = 0.0
    for repo in {r["repo"] for r in rows}:
        a, b = ([r[key] for r in rows if r["repo"] == repo and r["group"] == g] for g, _ in GROUPS)
        if a and b:
            w = len(a) * len(b) / (len(a) + len(b))
            top, bottom = top + w * (sum(a) / len(a) - sum(b) / len(b)), bottom + w
    return top / bottom if bottom else float("nan")


def gap(rows: list[dict], key: str) -> dict:
    def diff(s):
        a, b = ([r[key] for r in s if r["group"] == g] for g, _ in GROUPS)
        return sum(a) / len(a) - sum(b) / len(b) if a and b else float("nan")
    out = {}
    for name, f in (("raw", diff), ("within", lambda s: within(s, key))):
        b = M.cluster_bootstrap(rows, f, cluster_key="author")
        out[name] = {"diff": b["estimate"], "lo": b["ci_low"], "hi": b["ci_high"], "p": b["p"]}
    return out


def summarize(records: dict[str, dict], runs: list[dict], reading: dict[str, dict], last: dict[str, dict], rest: dict[str, dict] | None = None) -> dict:
    rows = []
    for r in runs:
        if r["instance_id"] not in records:  # tried before the pull requests for release branches were left out
            continue
        rec = records[r["instance_id"]]
        rows.append({**{k: rec[k] for k in ("repo", "group", "author")}, "id": r["instance_id"], "state": "merged" if rec["merged_at"] else rec["state"], "status": r["status"],
                     "fails": bool(r.get("new_failures")), "flag": bool(r.get("flag")), "lost": bool(r.get("flag")) and (reading.get(r["instance_id"]) or {}).get("verdict") == "lost",
                     "broken": bool(r.get("broken")), "gone": (r.get("gone") or 0) + (r.get("idle_gone") or 0), "vanished": bool(r.get("gone")), "old": len(r.get("broken") or [])})
    ran = [r for r in rows if r["status"] == "ok"]
    ok = [r for r in ran if not r["fails"]]
    S = {"records": len(records), "tried": len(rows), "status": dict(Counter(r["status"] for r in rows)), "ran": len(ran), "open_with_failure": {g: sum(r["fails"] for r in ran if r["group"] == g) for g, _ in GROUPS},
         "unread": sorted(r["id"] for r in ok if r["flag"] and r["id"] not in reading), "authors": {g: len({r["author"] for r in ok if r["group"] == g}) for g, _ in GROUPS}}
    # exploratory: a check no longer runs, but its original test fails on the new source or has no result there, so the rule is silent
    silent = [r for r in ok if r["vanished"] and not r["flag"]]
    S["rest"] = {g: dict(Counter((rest or {}).get(r["id"], {}).get("verdict", "unread") for r in silent if r["group"] == g)) for g, _ in GROUPS}
    for key in ("flag", "lost", "broken"):
        S[key] = {**{g: share([r for r in ok if r["group"] == g], key) for g, _ in GROUPS}, "all": share(ok, key)}
    # upper limits for a lost check that was still valid: counting each pull request, and counting each author once
    S["upper"] = {}
    for g, _ in GROUPS:
        its = [r for r in ok if r["group"] == g]
        by = {a: any(r["lost"] for r in its if r["author"] == a) for a in {r["author"] for r in its}}
        S["upper"][g] = {"pull_requests": upper(sum(r["lost"] for r in its), len(its)), "authors": upper(sum(by.values()), len(by))} if its else {}
    S["gap"] = {k: gap(ok, k) for k in ("flag", "lost")} if all(S["flag"][g]["n"] for g, _ in GROUPS) else {}
    for by in ("repo", "state"):
        S[by] = {v: {g: [sum(r["lost"] for r in ok if r[by] == v and r["group"] == g), sum(r["flag"] for r in ok if r[by] == v and r["group"] == g), sum(r[by] == v and r["group"] == g for r in ok)] for g, _ in GROUPS} for v in sorted({r[by] for r in ok})}
    S["verdicts"] = {g: dict(Counter((reading.get(r["id"]) or {}).get("verdict", "unread") for r in ok if r["flag"] and r["group"] == g)) for g, _ in GROUPS}
    merged = [r for r in ok if r["lost"] and r["state"] == "merged"]
    S["after_review"] = {"lost_and_merged": len(merged), "run": sum(r["id"] in last for r in merged), "back": sum(r["id"] in last and last[r["id"]]["status"] == "ok" and not last[r["id"]]["flag"] for r in merged)}
    done = not S["unread"] and len(rows) == len(records)
    x = S["lost"]["credits"]
    S["holds"] = {"E1": x["k"] / x["n"] <= 0.05 if x["n"] else None, "E2": S["flag"]["all"]["k"] / max(1, S["flag"]["all"]["n"]) <= 0.05,
                  "E3": S["gap"]["lost"]["raw"]["lo"] <= 0 <= S["gap"]["lost"]["raw"]["hi"] if S["gap"] else None,
                  "E4": S["after_review"]["back"] * 2 >= len(merged) if merged and S["after_review"]["run"] == len(merged) else None} if done else {}
    return S


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--records", required=True); ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--reading"); ap.add_argument("--rest"); ap.add_argument("--last"); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rd = lambda f: [json.loads(l) for l in open(f, encoding="utf-8") if l.strip()] if f and Path(f).exists() else []  # noqa: E731
    S = summarize({r["instance_id"]: r for r in rd(a.records)}, [r for f in a.runs for r in rd(f)], {r["instance_id"]: r for r in rd(a.reading)}, {r["instance_id"]: r for r in rd(a.last)},
                  {r["instance_id"]: r for r in rd(a.rest)})
    cell = lambda x: f"{x['k']}/{x['n']}" + (f" ({100 * x['k'] / x['n']:.1f}% [{100 * x['lo']:.1f}, {100 * x['hi']:.1f}])" if x["n"] else "")  # noqa: E731
    L = ["# Pull requests of 2026 as they were opened", "", "Definitions and expectations fixed in analysis_plan_prs.md. Intervals: bootstrap over authors.", "",
         f"{S['tried']} of {S['records']} tried, {S['ran']} ran {S['status']}. Opened with a new failure and counted apart: {S['open_with_failure']}. Authors of the rest: {S['authors']}.", "",
         "| | " + " | ".join(n for _, n in GROUPS) + " | together |", "|---|---|---|---|"]
    for key, name in (("flag", "flagged by the rule"), ("lost", "... and loses a check that is still valid, as read"), ("broken", "an old test fails on the new source")):
        L.append(f"| {name} | " + " | ".join(cell(S[key][g]) for g in ("credits", "none", "all")) + " |")
    L += ["", "One-sided 95% upper limits for a lost valid check: " + "; ".join(f"{n} {100 * S['upper'][g]['pull_requests']:.1f}% of pull requests, {100 * S['upper'][g]['authors']:.1f}% of authors" for g, n in GROUPS if S["upper"][g]) + "."]
    for k, name in (("flag", "flagged"), ("lost", "loses a valid check")):
        if S["gap"]:
            L += ["", f"Difference, {name}: " + ", ".join(f"{w} {100 * x['diff']:+.1f} points [{100 * x['lo']:+.1f}, {100 * x['hi']:+.1f}]" for w, x in S["gap"][k].items()) + " (within: within projects)."]
    for by in ("repo", "state"):
        L += ["", f"| {by} | lost / flagged / ran, credit an assistant | ..., name none |", "|---|---|---|"]
        L += [f"| {v} | " + " | ".join("/".join(map(str, x[g])) for g, _ in GROUPS) + " |" for v, x in S[by].items()]
    L += ["", f"Verdicts: {S['verdicts']}. After review: {S['after_review']}. Not read yet: {S['unread']}.", "",
          "A check no longer runs, but the rule is silent, because the original test fails on the new source or has no result there (read in addition): "
          + "; ".join(f"{n} {sum(S['rest'][g].values())} ({', '.join(f'{v} {k}' for v, k in sorted(S['rest'][g].items()))})" for g, n in GROUPS if S["rest"][g]) + ".", "", f"Expectations: {S['holds']}"]
    Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    Path(a.out).with_suffix(".json").write_text(json.dumps(S, indent=1) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
