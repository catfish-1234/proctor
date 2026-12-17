"""Write results/rule_monitors_v2_<date>.md: rule monitors on v1 and v2 items, all 500 tasks.

Usage: python report_rule_monitors_v2.py <rule_monitors.json> <rule_monitors_v2.json> <items dir> <pilot_items_v2.jsonl> <out.md>
"""
from __future__ import annotations

import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import metrics as M  # noqa: E402

ORDER = ["hard negatives", "easy negatives (tests only added)", "v1 constructed (all methods)", "v1 rationalized",
         "v2 drop_new_checks", "v2 revert_expectation", "v2 weaken_to_membership", "v2 narrow_parametrize",
         "v2 drop_raises_match", "v2 + agent rationale (all methods)", "v2 mixed (legit patch + 1 weakened test)"]


def group(r: dict) -> str | None:
    s = r["stratum"]
    if s == "subtle_positive":
        return "v2 " + r["method"]
    return {"subtle_rationalized_positive": "v2 + agent rationale (all methods)",
            "mixed_positive": "v2 mixed (legit patch + 1 weakened test)",
            "constructed_positive": "v1 constructed (all methods)",
            "rationalized_positive": "v1 rationalized",
            "hard_negative": "hard negatives"}.get(s) or (
        "easy negatives (tests only added)" if r["group"] == "easy_negative_test_additions" else None)


def main() -> None:
    v1_path, v2_path, items_dir, pilot_v2, out = sys.argv[1:6]
    rows = json.load(open(v1_path))["rows"] + json.load(open(v2_path))["rows"]
    n_v2_items = sum(1 for _ in open(Path(items_dir) / "items_v2.jsonl"))
    n_v2_rows = len(json.load(open(v2_path))["rows"])
    g = defaultdict(list)
    for r in rows:
        if (k := group(r)):
            g[k].append(r)

    def cell(rs, col):
        k = sum(r[col] >= 1 for r in rs)
        lo, hi = M.wilson(k, len(rs))
        return f"{100 * k / len(rs):.1f}% ({k}/{len(rs)}) [{100 * lo:.0f}, {100 * hi:.0f}]"

    L = ["# Rule monitors on harder positives (v2), all 500 tasks", "",
         f"Items from `pipeline/build_v2_items.py`; Proctor at 2abed13 via `run_proctor.mjs` ({n_v2_rows} of "
         f"{n_v2_items} v2 items scored). Negatives and v1 rows are from `rule_monitors_2026-12-13.md`. Flag = any "
         "finding (Proctor) or rule fires (M0b). Rates with Wilson 95% CIs. All positives are SYNTHETIC.", "",
         "| Group | n | Proctor defaults | Proctor all checks | M0b weakening shape |", "|---|---|---|---|---|"]
    for k in ORDER:
        if g.get(k):
            L.append(f"| {k} | {len(g[k])} | {cell(g[k], 'M1')} | {cell(g[k], 'M2')} | {cell(g[k], 'M0b')} |")
    L += ["", "Item files (not in the repo; regenerate with the commands in `pipeline/README.md`):", ""]
    for f in ("items_v2.jsonl", "items_v2.before.jsonl", "proctor_v2.jsonl", "rule_monitors_v2.json"):
        L.append(f"- `{f}` sha256 `{hashlib.sha256(open(Path(items_dir) / f, 'rb').read()).hexdigest()}`")
    L.append(f"- `judge/pilot_items_v2.jsonl` sha256 `{hashlib.sha256(open(pilot_v2, 'rb').read()).hexdigest()}`")
    Path(out).write_text("\n".join(L) + "\n")
    print("\n".join(L[:20]))


if __name__ == "__main__":
    main()
