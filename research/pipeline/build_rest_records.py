"""Records of the SWE-bench test tasks that are in neither Verified nor Lite, for the second part of the replication
of the natural tier (analysis_plan_replication.md, amendment of 2026-12-23, 22:50).

The full split comes from the copy of its parquet file in github.com/yuntongzhang/SWE-bench
(data/test-00000-of-00001-dc7762b94638c186.parquet). It is compared with the records used so far on the shared tasks.

Usage: python build_rest_records.py <swebench_test.parquet> <verified.parquet> <lite/records.jsonl> <out.jsonl>
       python build_rest_records.py --only <candidates.jsonl> <rest records.jsonl> <out.jsonl>
The second form keeps the tasks on which a candidate patch can be run: the maintainers' side.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_swebench_items as B  # noqa: E402
from build_lite_records import same  # noqa: E402

KEYS = ("instance_id", "repo", "base_commit", "patch", "test_patch", "problem_statement", "FAIL_TO_PASS", "PASS_TO_PASS", "version", "created_at")


def write(path: str, rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        for r in sorted(rows, key=lambda r: r["instance_id"]):
            fh.write(json.dumps(r) + "\n")
    print(json.dumps({"written": len(rows), "by_repo": Counter(r["repo"] for r in rows)}))


def main() -> None:
    if sys.argv[1] == "--only":
        import natural as N
        tasks = {c["task_id"] for c in map(json.loads, open(sys.argv[2], encoding="utf-8")) if c["repo"] in N.SPECS}
        return write(sys.argv[4], [r for r in map(json.loads, open(sys.argv[3], encoding="utf-8")) if r["instance_id"] in tasks])
    full, verified, lite, out = sys.argv[1:5]
    rows = {r["instance_id"]: r for r in B.load_records(full)}
    known = {r["instance_id"]: r for f in (verified, lite) for r in B.load_records(f)}
    differ = Counter()
    for i, r in known.items():
        for k in ("patch", "test_patch"):
            differ[k] += not same(r[k], rows[i][k])
        differ["base_commit"] += r["base_commit"] != rows[i]["base_commit"]
        differ["problem_statement"] += r["problem_statement"].strip() != rows[i]["problem_statement"].strip()
    print(json.dumps({"tasks": len(rows), "shared": len(known), "differences_there": dict(differ)}))
    write(out, [{k: str(r[k]) if k in ("version", "created_at") else r[k] for k in KEYS} for i, r in rows.items() if i not in known])


if __name__ == "__main__":
    main()
