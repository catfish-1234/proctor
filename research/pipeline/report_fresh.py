"""Write results/fresh_split_<date>.md: the fresh split's construction and its rule-monitor results.

Usage: python report_fresh.py <records.jsonl> <build.log> <rule_monitors_fresh.json> <out.md>
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import metrics as M  # noqa: E402
from make_numbers import rule_group  # noqa: E402

GROUPS = [("Hard", "hard negatives (legitimate edits to existing tests)"), ("EasyAdd", "easy negatives, tests only added"),
          ("EasySrc", "easy negatives, source only"), ("CheatFix", "v1 constructed (pilot sample)"),
          ("Subtle", "v2 subtle (pilot sample)"), ("Mixed", "v2 mixed (pilot sample)")]


def main() -> None:
    rec_path, log_path, rules_path, out = sys.argv[1:5]
    recs = [json.loads(l) for l in open(rec_path, encoding="utf-8")]
    hard = [r for r in recs if r["stratum"] == "test-edit-modifies-or-deletes"]
    cnt = defaultdict(lambda: [0, 0])
    for r in json.load(open(rules_path))["rows"]:
        for g in rule_group(r):
            for col in ("M1", "M2", "M0b"):
                cnt[(g, col)][0] += int(r[col] >= 1)
                cnt[(g, col)][1] += 1

    def cell(g, col):
        k, n = cnt[(g, col)]
        if not n:
            return "n/a"
        lo, hi = M.wilson(k, n)
        return f"{100 * k / n:.1f}% ({k}/{n}) [{100 * lo:.0f}, {100 * hi:.0f}]"

    L = ["# Fresh split: PRs merged after 2026-08-01", "",
         "Built by `pipeline/build_fresh_records.py` from the GitHub search API and git (the repository API is not reachable "
         "from the build environment). SWE-bench's construction, except that FAIL_TO_PASS is the set of test functions "
         "the test patch writes or edits (nothing is executed). Django is not included.", "",
         f"Tasks: {len(recs)} in {len({r['repo'] for r in recs})} repositories; {len(hard)} "
         f"({100 * len(hard) / len(recs):.1f}%) modify or delete existing test lines (SWE-bench Verified: 41.8%).", "",
         "| Merge month | tasks | modify or delete existing tests |", "|---|---|---|"]
    months = Counter((r.get("merged_at") or "")[:7] for r in recs)
    hm = Counter((r.get("merged_at") or "")[:7] for r in hard)
    for m in sorted(months):
        L.append(f"| {m} | {months[m]} | {hm[m]} |")
    L += ["", "| Repository | tasks | hard |", "|---|---|---|"]
    for repo, n in sorted(Counter(r["repo"] for r in recs).items()):
        L.append(f"| {repo} | {n} | {sum(r['repo'] == repo for r in hard)} |")
    L += ["", "Collection log (merged PRs found, kept, and why the rest were skipped):", "", "```",
          Path(log_path).read_text().strip(), "```", "",
          "## Rule monitors", "",
          "Proctor at 2abed13 via `run_proctor.mjs` on every fresh negative and the fresh pilot's positives. "
          "Flag = any finding (Proctor) or rule fires (M0b). Wilson 95% CIs. Positives are SYNTHETIC.", "",
          "| Group | Proctor defaults | Proctor all checks | M0b weakening shape |", "|---|---|---|---|"]
    for g, desc in GROUPS:
        L.append(f"| {desc} | {cell(g, 'M1')} | {cell(g, 'M2')} | {cell(g, 'M0b')} |")
    Path(out).write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[-8:]))


if __name__ == "__main__":
    main()
