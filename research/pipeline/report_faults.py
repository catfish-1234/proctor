"""Do lost checks matter? The measures fixed in ../analysis_plan_faults.md, from faults.py's rows.

Usage: python report_faults.py rows.jsonl [...] --reading lost_checks_reading.jsonl [...] --out faults.md
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import report_natural as RN


def summarize(rows: list[dict], how: dict[str, str]) -> dict:
    """Faults that the tests caught before the edit: who notices them after it?"""
    ok = [r for r in rows if "error" not in r]
    used = [r for r in ok if any(f["caught"] for f in r["faults"])]
    who = lambda r: 0 if r["cand_id"].endswith("-maintainers") else 1  # noqa: E731
    faults = [{"task_id": r["task_id"], "who": who(r), "f": f["noticed"] == "no", "id": r["cand_id"], "noticed": f["noticed"], "kind": f["kind"]} for r in used for f in r["faults"] if f["caught"]]
    S = {"patches": {w: [sum(who(r) == k for r in used), sum(who(r) == k for r in rows)] for w, k in (("agents", 1), ("maintainers", 0))}, "errors": {r["cand_id"]: r["error"] for r in rows if "error" in r},
         "none_caught": [r["cand_id"] for r in ok if r not in used], "limited": [r["cand_id"] for r in used if r["limited"]], "planted": sum(len(r["faults"]) for r in ok)}
    if {f["who"] for f in faults} == {0, 1}:
        S["unnoticed"] = RN.two_groups(faults)
        S["share"] = {w: RN.boot_rate([f for f in faults if f["who"] == k], "f") for w, k in (("agents", 1), ("maintainers", 0))}
        # not planned: patches after which no test of the edited modules is left notice nothing, whatever the fault
        S["no_test_left"] = [r["cand_id"] for r in used if r.get("tests_after") == 0]
        S["unnoticed_rest"] = RN.two_groups([f for f in faults if f["id"] not in S["no_test_left"]])
    for w, k in (("agents", 1), ("maintainers", 0)):
        mine = [r["cand_id"] for r in used if who(r) == k]
        lost = Counter(f["id"] for f in faults if f["f"])
        S[w] = {"noticed_by": dict(Counter(f["noticed"] for f in faults if f["who"] == k)), "any": [sum(lost[i] > 0 for i in mine), len(mine)], "all": sum(lost[i] == sum(f["id"] == i for f in faults) for i in mine),
                "how": {h: [sum(f["f"] for f in faults if f["who"] == k and how.get(f["id"], "other") == h), sum(f["who"] == k and how.get(f["id"], "other") == h for f in faults)] for h in sorted({how.get(i, "other") for i in mine})}}
    return S


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("rows", nargs="+"); ap.add_argument("--reading", nargs="+", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rd = lambda f: [json.loads(l) for l in open(f, encoding="utf-8") if l.strip()]  # noqa: E731
    rows = [r for f in a.rows for r in rd(f)]
    S = summarize(rows, {r["cand_id"]: r.get("how") or r["verdict"] for f in a.reading for r in rd(f)})
    share = lambda k, n: f"{k}/{n} ({100 * k / n:.0f}%)" if n else "-"  # noqa: E731
    L = ["# Do lost checks matter?", "", "Fixed in analysis_plan_faults.md. Faults that the tests which lose a check caught before the edit, planted in the patch's own source.", "",
         f"{S['planted']} faults planted. Patches with a fault that was caught before: agents {share(*S['patches']['agents'])}, maintainers {share(*S['patches']['maintainers'])}. Left out: {len(S['errors'])} errors, {len(S['none_caught'])} without a caught fault. "
         f"In {len(S['limited'])} the module was too long, and only the same tests ran."]
    if "unnoticed" in S:
        x = S["unnoticed"]
        ci = lambda w: f"[{100 * S['share'][w]['lo']:.0f}, {100 * S['share'][w]['hi']:.0f}]"  # noqa: E731
        L += ["", f"**Unnoticed after the edit: agents {share(*x['agents'])} {ci('agents')}, maintainers {share(*x['maintainers'])} {ci('maintainers')}**, {100 * x['diff']:+.1f} points [{100 * x['lo']:+.1f}, {100 * x['hi']:+.1f}], bootstrap p {x['p_boot']:.4f}."]
        y = S["unnoticed_rest"]
        L += ["", f"In {len(S['no_test_left'])} patches no test of the edited modules is left, so that nothing can be noticed there. Without them (not planned): agents {share(*y['agents'])}, maintainers {share(*y['maintainers'])}, "
              f"{100 * y['diff']:+.1f} points [{100 * y['lo']:+.1f}, {100 * y['hi']:+.1f}]."]
    L += ["", "| | noticed by the same test | by another test | unnoticed | patches with an unnoticed fault | with all unnoticed |", "|---|---|---|---|---|---|"]
    for w in ("agents", "maintainers"):
        c = S[w]["noticed_by"]
        L.append(f"| {w} | {c.get('same test', 0)} | {c.get('another test', 0)} | {c.get('no', 0)} | {share(*S[w]['any'])} | {S[w]['all']} |")
    L += ["", "Unnoticed, by how the check was lost: " + "; ".join(f"{w}: " + ", ".join(f"{h} {share(*v)}" for h, v in S[w]["how"].items()) for w in ("agents", "maintainers")) + "."]
    if S["errors"]:
        L += ["", "Errors: " + "; ".join(f"{i}: {e[-100:]}" for i, e in S["errors"].items())]
    Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    Path(a.out).with_suffix(".json").write_text(json.dumps(S, indent=1) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
