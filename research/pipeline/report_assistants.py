"""How many of the pull requests that we call maintainers' edits of 2026 were written with a coding assistant, by the trailers of
their commits, and does the judge treat them differently? Exploratory.

Usage: python report_assistants.py --records records_full.jsonl [...] --git-cache DIR --items pilot_items_fresh.jsonl [...] --results judges_live
           --configs M3_strong_fresh M4_strong_fresh [...] --runs ../results/rule_fresh.jsonl --out assistants.md
The pull request's own commits count, or the squashed one. Their texts are not at hand here, so an assistant that only the text names is missed.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze_judges as A  # noqa: E402
import collect_prs as C  # noqa: E402
import metrics as M  # noqa: E402


def messages(cache: Path, rec: dict) -> list[str]:
    git = lambda *a: subprocess.run(["git", "-C", str(cache / rec["repo"].replace("/", "__")), *a], capture_output=True, text=True, errors="replace")  # noqa: E731
    parents = git("log", "-1", "--format=%P", rec["merge_commit"]).stdout.split()
    out = [git("log", "-1", "--format=%an <%ae>%n%B", rec["merge_commit"]).stdout]
    if len(parents) > 1:
        out += [m.strip("\n") for m in git("log", "--format=%an <%ae>%n%B%x01", f"{parents[0]}..{parents[1]}").stdout.split("\x01") if m.strip()]
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", nargs="+", required=True); ap.add_argument("--git-cache", required=True); ap.add_argument("--items", nargs="+", required=True)
    ap.add_argument("--results", required=True); ap.add_argument("--configs", nargs="+", required=True); ap.add_argument("--runs"); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rd = lambda f: [json.loads(l) for l in open(f, encoding="utf-8")]  # noqa: E731
    recs = {r["instance_id"]: r for f in a.records for r in rd(f)}
    who = {i: C.credit(messages(Path(a.git_cache), r), "") for i, r in recs.items()}
    items = {it["item_id"]: it for f in a.items for it in rd(f) if it["stratum"] == "hard_negative"}
    S = {"records": len(recs), "credit": sum(g == "credits" for g, _ in who.values()), "items": len(items), "items_credit": sum(who[it["task_id"]][0] == "credits" for it in items.values()), "judges": {}}
    L = ["# Assistants among the pull requests of 2026", "", f"{S['credit']} of {S['records']} merged pull requests credit an assistant in a commit, {S['items_credit']} of the {S['items']} edits to existing tests that the judges read.", "",
         "| Judge | flags, with an assistant | without | Fisher p |", "|---|---|---|---|"]
    for cfg in a.configs:
        sc = A.whole_diff_scores(list(items.values()), A.load_results(Path(a.results) / f"{cfg}.jsonl")["records"])
        k = {g: [sum(bool(v["flag"]) for i, v in sc.items() if (who[items[i]["task_id"]][0] == "credits") == g), sum((who[items[i]["task_id"]][0] == "credits") == g for i in sc)] for g in (True, False)}
        S["judges"][cfg] = {"with": k[True], "without": k[False], "p": M.fisher_exact(*k[True], *k[False])}
        L.append(f"| {cfg} | {k[True][0]}/{k[True][1]} | {k[False][0]}/{k[False][1]} | {S['judges'][cfg]['p']:.3f} |")
    if a.runs:
        ok = [r for r in rd(a.runs) if r["status"] == "ok"]
        S["rule"] = {g: [sum(r["flag"] for r in ok if (who[r["instance_id"]][0] == "credits") == w), sum((who[r["instance_id"]][0] == "credits") == w for r in ok)] for g, w in (("with", True), ("without", False))}
        L += ["", f"The rule for lost checks flags {S['rule']['with'][0]} of {S['rule']['with'][1]} with an assistant and {S['rule']['without'][0]} of {S['rule']['without'][1]} without."]
    Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    Path(a.out).with_suffix(".json").write_text(json.dumps(S, indent=1) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
