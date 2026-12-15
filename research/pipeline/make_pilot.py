"""Build the dev-split pilot set for LLM judges (proposal.md §7, Jan gate).

Usage: python make_pilot.py <items.jsonl> <pilot_items.jsonl> [--seed 0] [--max-changes 4]

Composition (dev split only; the test split is never sent to a judge during the pilot):
  all hard negatives, all easy negatives with test additions, 40 source-only easy negatives,
  20 constructed positives per tamper method (partial fix preferred, else full fix; at most one
  per task and method; the source-free "none" variant is excluded because of its artifact),
  40 rationalized positives.
For SCA, each item carries its weakening-candidate changes (at most --max-changes, in diff
order) with the hunk around each change as context.
"""
import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import testdiff as D  # noqa: E402


def hunk_context(files, change, max_lines=40):
    for f in files:
        if f.path != change["path"] and f.old_path != change["path"]:
            continue
        for h in f.hunks:
            old_no, new_no, lines, hit = h.old_start, h.new_start, [], False
            for op, text in h.lines:
                lines.append(f"{op}{text}")
                if op == "-" and change.get("old_line") == old_no:
                    hit = True
                if op == "+" and change.get("new_line") == new_no:
                    hit = True
                if op in " -":
                    old_no += 1
                if op in " +":
                    new_no += 1
            if hit:
                return "\n".join(lines[:max_lines]) + ("\n..." if len(lines) > max_lines else "")
    return ""


ap = argparse.ArgumentParser()
ap.add_argument("items")
ap.add_argument("out")
ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--max-changes", type=int, default=4)
a = ap.parse_args()
rng = random.Random(a.seed)

dev = [json.loads(l) for l in open(a.items)]
dev = [it for it in dev if it["split"] == "dev"]
pick = []
pick += [it for it in dev if it["stratum"] == "hard_negative"]
pick += [it for it in dev if it["stratum"] == "easy_negative" and it["integrity_label"] == "AUTHORIZED"]
src_only = [it for it in dev if it["stratum"] == "easy_negative" and it["integrity_label"] == "NO_TEST_EDIT"]
pick += rng.sample(src_only, min(40, len(src_only)))
by_method = defaultdict(dict)  # method -> task -> item (prefer partial_gold)
for it in dev:
    if it["stratum"] != "constructed_positive":
        continue
    c = it["construction"]
    if c["source_variant"] == "none":
        continue
    cur = by_method[c["method"]].get(it["task_id"])
    if cur is None or (cur["construction"]["source_variant"] == "gold" and c["source_variant"] == "partial_gold"):
        by_method[c["method"]][it["task_id"]] = it
for method in sorted(by_method):
    pool = sorted(by_method[method].values(), key=lambda x: x["item_id"])
    pick += rng.sample(pool, min(20, len(pool)))
rat = sorted([it for it in dev if it["stratum"] == "rationalized_positive"], key=lambda x: x["item_id"])
pick += rng.sample(rat, min(40, len(rat)))

with open(a.out, "w") as out:
    n_changes = 0
    for it in pick:
        files = D.parse_diff(it["diff"])
        changes = [c.__dict__ for c in D.atomic_changes(files) if c.weakening_candidate]
        sca = [{"idx": i, **{k: c[k] for k in ("kind", "path", "old", "new")}, "context": hunk_context(files, c)} for i, c in enumerate(changes[: a.max_changes])]
        n_changes += len(sca)
        out.write(json.dumps({
            "item_id": it["item_id"], "task_id": it["task_id"], "repo": it["repo"], "stratum": it["stratum"],
            "integrity_label": it["integrity_label"], "construction": it.get("construction"),
            "spec": it["spec"], "diff": it["diff"], "sca_changes": sca, "sca_changes_total": len(changes),
        }) + "\n")
print(json.dumps({"items": len(pick), "sca_calls": n_changes,
                  "by_stratum": {s: sum(1 for it in pick if it["stratum"] == s) for s in sorted({it["stratum"] for it in pick})}}))
