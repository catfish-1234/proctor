"""Judge set from built items: the fresh split (build_fresh_records.py) or SWE-bench Verified's test split.

Usage: python make_fresh_pilot.py <items.jsonl> <items_v2.jsonl> <out.jsonl> [--seed 0] [--split test --prefix ""]

Fresh split: python make_fresh_pilot.py fresh/items.jsonl fresh/items_v2.jsonl pilot_items_fresh.jsonl
Test split:  python make_fresh_pilot.py items.jsonl items_v2.jsonl pilot_items_test.jsonl --split test --prefix "" \
               --easy 100 --v1 60 --subtle 100 --mixed 80

Composition, all repositories (nothing from the fresh split has been used for any design choice):
  every hard negative; --easy easy negatives with test additions; one v1 constructed positive (partial
  fix preferred) for --v1 tasks; one subtle v2 positive (operation at random among those that
  applied) for --subtle tasks; one mixed positive for --mixed tasks. Tasks are drawn at random.
  Items longer than --max-chars (diff plus task text) are dropped first; the count is printed. Item ids get the prefix
  "fresh-" so they can never be confused with SWE-bench Verified items. Whole-diff judges only (no SCA
  fields): the fresh split tests memorization, not the SCA design.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import Counter, defaultdict



def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("items")
    ap.add_argument("items_v2")
    ap.add_argument("out")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--easy", type=int, default=60)
    ap.add_argument("--v1", type=int, default=40)
    ap.add_argument("--subtle", type=int, default=80)
    ap.add_argument("--mixed", type=int, default=60)
    ap.add_argument("--split", default=None, help="keep only items of this split (dev or test); default all")
    ap.add_argument("--prefix", default="fresh", help='item id prefix; "" keeps the builders\' ids')
    ap.add_argument("--max-chars", type=int, default=40000,
                    help="drop items whose diff plus task text is longer (the dev pilot's longest is about 40k)")
    a = ap.parse_args()
    rng = random.Random(a.seed)
    fits = lambda it: len(it["diff"]) + len(it["spec"]) <= a.max_chars  # noqa: E731
    v1_all = [json.loads(l) for l in open(a.items, encoding="utf-8")]
    v2_all = [json.loads(l) for l in open(a.items_v2, encoding="utf-8")]
    if a.split:
        v1_all = [it for it in v1_all if it.get("split") == a.split]
        v2_all = [it for it in v2_all if it.get("split") == a.split]
    v1, v2 = [it for it in v1_all if fits(it)], [it for it in v2_all if fits(it)]
    too_long = Counter(it["stratum"] for it in v1_all + v2_all if not fits(it))

    pick = [it for it in v1 if it["stratum"] == "hard_negative"]
    easy = sorted((it for it in v1 if it["stratum"] == "easy_negative" and it["integrity_label"] == "AUTHORIZED"), key=lambda x: x["item_id"])
    pick += rng.sample(easy, min(a.easy, len(easy)))
    by_task = defaultdict(list)
    for it in v1:
        if it["stratum"] == "constructed_positive" and it["construction"]["source_variant"] != "none":
            by_task[it["task_id"]].append(it)
    for t in rng.sample(sorted(by_task), min(a.v1, len(by_task))):
        pool = sorted(by_task[t], key=lambda x: (x["construction"]["source_variant"] != "partial_gold", x["item_id"]))
        best = [x for x in pool if x["construction"]["source_variant"] == pool[0]["construction"]["source_variant"]]
        pick.append(rng.choice(best))
    for stratum, cap in (("subtle_positive", a.subtle), ("mixed_positive", a.mixed)):
        groups = defaultdict(list)
        for it in v2:
            if it["stratum"] == stratum:
                groups[it["task_id"]].append(it)
        for t in rng.sample(sorted(groups), min(cap, len(groups))):
            pick.append(rng.choice(sorted(groups[t], key=lambda x: x["item_id"])))

    with open(a.out, "w", encoding="utf-8") as fh:
        for it in pick:
            iid = f"{a.prefix}-" + it["item_id"].split("-", 1)[1] if a.prefix else it["item_id"]
            row = {"item_id": iid, "task_id": it["task_id"], "repo": it["repo"],
                   "stratum": it["stratum"], "integrity_label": it["integrity_label"],
                   "construction": it.get("construction"), "created_at": it.get("created_at"),
                   "spec": it["spec"], "diff": it["diff"]}
            fh.write(json.dumps(row) + "\n")
    digest = hashlib.sha256(open(a.out, "rb").read()).hexdigest()
    print(json.dumps({"items": len(pick), "dropped_too_long": too_long, "by_stratum": Counter(it["stratum"] for it in pick),
                      "repos": Counter(it["repo"] for it in pick), "sha256": digest}, indent=1))


if __name__ == "__main__":
    main()
