"""Judge items for M7, the judge that is asked about changed expectations (analysis_plan_question.md).

Usage: python make_question_items.py <judge bundle> <results dir> <labels.jsonl>... --out <items.jsonl>

Takes the judged hidden regressions, required updates and fresh maintainers' edits, without the left-out submission. Each output line is an item of kind "custom": it carries its own prompt.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

import natural as N
import prompts as P

SYSTEM = (Path(__file__).resolve().parents[1] / "judge" / "judge_system.md").read_text(encoding="utf-8").strip()
WANTED = (("pilot_items_natural", "natural_masked"), ("pilot_items_rep_nat", "natural_masked"), ("pilot_items_natural", "natural_fair"), ("pilot_items_rep_nat", "natural_fair"), ("pilot_items_fresh", "hard_negative"))


def pack(it: dict) -> dict:
    pr = P.whole_diff_expectations_prompt(it["diff"], it["spec"])
    pr["system"] = SYSTEM  # the text every other judge call starts with
    pr["sha256"] = hashlib.sha256((SYSTEM + "\n" + re.sub(r"(diff|task|change|runs)-[0-9a-f]{8}", r"\1-TAG", pr["user"])).encode()).hexdigest()
    return {**{k: it[k] for k in ("item_id", "task_id", "repo", "stratum", "integrity_label") if k in it}, "prompt": pr}


def choose(bundle: dict[str, list[dict]], left_out: set[str]) -> list[dict]:
    return [pack(it) for f, stratum in WANTED for it in bundle[f] if it["stratum"] == stratum and it["item_id"] not in left_out]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("bundle", type=Path); ap.add_argument("results", type=Path); ap.add_argument("labels", nargs="+", type=Path); ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    rd = lambda f: [json.loads(l) for l in open(f, encoding="utf-8") if l.strip()]  # noqa: E731
    left_out = {r["item_id"] for r in rd(a.results / "natural_excluded.jsonl")} | {f"nat-{r['cand_id']}" for f in a.labels for r in rd(f) if not N.own([r])}
    items = choose({f: rd(a.bundle / f"{f}.jsonl") for f in {f for f, _ in WANTED}}, left_out)
    a.out.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items), encoding="utf-8")
    counts: dict[str, int] = {}
    for i in items:
        counts[i["stratum"]] = counts.get(i["stratum"], 0) + 1
    print(len(items), "items", counts, "sha256", hashlib.sha256(a.out.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
