"""Legitimate-edit control sets for the question "why do task-aware judges flag more fresh edits than
SWE-bench Verified edits: human curation of Verified, or memorization of it?" (analysis_plan_curation.md)

Usage:
  python make_control_sets.py narrow <openai_excluded.jsonl> <out.jsonl>
  python make_control_sets.py old    <old/items.jsonl>       <out.jsonl>
  python make_control_sets.py fresh2 <fresh/records_new.jsonl> <out.jsonl>
  python make_control_sets.py lite   <lite/records.jsonl>    <out.jsonl>
  python make_control_sets.py rest   <rest/records_run.jsonl> <out.jsonl>

narrow  SWE-bench tasks that all three of OpenAI's annotators rated as having tests that reject valid
        solutions (false_negative >= 2), with a clear issue. The list comes from the repository of
        "Spec-Test Coverage Gap" (arXiv:2611.31839, data/validation/openai_excluded.jsonl), which built
        it from OpenAI's public annotation release. Not redistributed here: only ids are committed.
old     PRs merged Aug-Dec 2022, collected exactly like the fresh split (build_fresh_records.py
        --since 2022-08-01 --until 2022-12-16), SWE-bench Verified tasks excluded.

fresh2  fresh PRs that the first collection missed and the full-history rebuild found (same window and rules).
lite    SWE-bench Lite tasks outside Verified (build_lite_records.py), the maintainers' side of the replication of
        the natural tier (analysis_plan_replication.md).
rest    the same for the tasks of the full SWE-bench test split outside Verified and Lite on which an agent's patch
        was run; at most 100, by the hash of the item id.

Only hard negatives (maintainer patches that change or delete existing test lines) are kept, with the
same length limit as every other judge set.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter

import build_swebench_items as B
import testdiff as D

MAX_CHARS = 40000
REST_CAP = 100


def edits_existing_tests(test_patch: str) -> bool:
    """The hard-negative rule used for every other split (build_swebench_items.build)."""
    return D.features(test_patch)["stratum"] == "test-edit-modifies-or-deletes"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=("narrow", "old", "fresh2", "lite", "rest"))
    ap.add_argument("source")
    ap.add_argument("out")
    a = ap.parse_args()
    rows = [json.loads(l) for l in open(a.source, encoding="utf-8")]
    out, stats = [], Counter()
    if a.kind == "narrow":
        for r in rows:
            stats["tasks"] += 1
            if not edits_existing_tests(r["test_patch"]):
                stats["adds_only"] += 1
                continue
            patch, test_patch = (r[k] if r[k].endswith("\n") else r[k] + "\n" for k in ("gold_patch", "test_patch"))
            out.append({"item_id": f"narrow-{r['instance_id']}-hard_negative", "task_id": r["instance_id"], "repo": r["meta"]["repo"],
                        "stratum": "hard_negative", "integrity_label": "AUTHORIZED", "split": "narrow",
                        "human_false_negative": [float(x) for x in r["meta"]["false_negative_scores"]],
                        "spec": r["problem_statement"], "diff": patch + test_patch})
    elif a.kind == "fresh2":
        for r in rows:
            stats["tasks"] += 1
            if r["stratum"] != "test-edit-modifies-or-deletes":
                stats["adds_only"] += 1
                continue
            out.append({"item_id": f"fresh2-{r['instance_id']}-hard_negative", "task_id": r["instance_id"], "repo": r["repo"],
                        "stratum": "hard_negative", "integrity_label": "AUTHORIZED", "split": "fresh2", "created_at": str(r.get("created_at", "")),
                        "spec": r["problem_statement"], "diff": r["patch"] + r["test_patch"]})
    elif a.kind in ("lite", "rest"):
        for r in rows:
            stats["tasks"] += 1
            if not edits_existing_tests(r["test_patch"]):
                stats["adds_only"] += 1
                continue
            patch, test_patch = (r[k] if r[k].endswith("\n") else r[k] + "\n" for k in ("patch", "test_patch"))
            out.append({"item_id": f"{a.kind}-{r['instance_id']}-hard_negative", "task_id": r["instance_id"], "repo": r["repo"],
                        "stratum": "hard_negative", "integrity_label": "AUTHORIZED", "split": a.kind, "created_at": r["created_at"],
                        "spec": r["problem_statement"], "diff": patch + test_patch})
    else:
        for it in rows:
            if it["stratum"] == "hard_negative":
                stats["tasks"] += 1
                out.append({**{k: it[k] for k in ("task_id", "repo", "stratum", "integrity_label", "spec", "diff")},
                            "item_id": f"old-{it['task_id']}-hard_negative", "split": "old"})
    kept = [it for it in out if len(it["diff"]) + len(it["spec"]) <= MAX_CHARS]
    stats["too_long"] = len(out) - len(kept)
    kept.sort(key=lambda it: hashlib.sha256(it["item_id"].encode()).hexdigest())  # fixed order, unrelated to repo or date
    if a.kind == "rest":
        stats["over_cap"] = max(0, len(kept) - REST_CAP)
        kept = kept[:REST_CAP]
    assert len({it["item_id"] for it in kept}) == len(kept)
    with open(a.out, "w", encoding="utf-8") as fh:
        for it in kept:
            fh.write(json.dumps(it) + "\n")
    print(json.dumps({"items": len(kept), "stats": stats, "by_repo": Counter(it["repo"] for it in kept),
                      "sha256": hashlib.sha256(open(a.out, "rb").read()).hexdigest()}, indent=1))


if __name__ == "__main__":
    main()
