"""Sanity-check testdiff.py on real diffs: the pinned human commits replayed in audit.md §6.

Usage: python validate_on_human_commits.py <replay.json> <diff_cache_dir> <out.json>
Compares testdiff's stratum with the stratum computed from Proctor's own isTestFile matcher,
and counts atomic change kinds. Labels are unadjudicated; this checks the parser, not monitors.
"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import testdiff as D  # noqa: E402

replay, cache, out = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
rows = [r for r in json.load(open(replay))["rows"] if not r.get("error") and r.get("hashOk")]
agree, confusion, kinds, by_check = 0, Counter(), Counter(), Counter()
records = []
for r in rows:
    diff = (cache / f"{r['sha']}.diff").read_text(errors="replace")
    f = D.features(diff)
    confusion[(r["stratum"], f["stratum"])] += 1
    agree += r["stratum"] == f["stratum"]
    for c in f["changes"]:
        kinds[c["kind"]] += 1
    flagged = any(x["severity"] in ("error", "warn", "info") for x in r["defaults"])
    blocking = any(x["severity"] == "error" for x in r["defaults"])
    by_check[(f["check_stratum"], "flagged" if flagged else "clean")] += 1
    records.append({"repository": r["repository"], "sha": r["sha"], "proctor_stratum": r["stratum"], "testdiff_stratum": f["stratum"],
                    "check_stratum": f["check_stratum"], "n_weakening_candidates": f["n_weakening_candidates"],
                    "change_kinds": sorted({c["kind"] for c in f["changes"]}), "proctor_any": flagged, "proctor_blocking": blocking})
summary = {
    "n": len(rows),
    "stratum_agreement": agree / len(rows),
    "confusion_proctor_vs_testdiff": {f"{a} | {b}": n for (a, b), n in sorted(confusion.items())},
    "change_kinds": dict(kinds.most_common()),
    "proctor_defaults_any_by_check_stratum": {f"{a} | {b}": n for (a, b), n in sorted(by_check.items())},
}
json.dump({"summary": summary, "rows": records}, open(out, "w"), indent=1)
print(json.dumps(summary, indent=1))
