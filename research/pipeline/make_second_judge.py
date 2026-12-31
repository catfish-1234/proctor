"""Item files for a second judge on the patches that agents submitted (../analysis_plan_second_judge.md).

Usage: python make_second_judge.py <judge bundle dir> <data dir> <results dir> <out dir>

Takes the items that Gemini read, without those that the paper leaves out, and writes them in three files, in random order, so
that a run that stops early is a random sample of its file:
  a  hidden regressions of both sets, and the constructed edits of the fresh split
  b  updates that agents had to make in both sets, and maintainers' edits to existing tests on the same tasks
  c  unforced edits of both sets, and the maintainers' edits of the fresh split
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
from collections import Counter
from pathlib import Path

import natural as N

rd = lambda f: [json.loads(l) for l in open(f, encoding="utf-8") if l.strip()]  # noqa: E731


def main() -> None:
    bundle, data, results, out = map(Path, sys.argv[1:5])
    out.mkdir(parents=True, exist_ok=True)
    left_out = {r["item_id"] for r in rd(results / "natural_excluded.jsonl")}
    left_out |= {f"nat-{r['cand_id']}" for folder in ("natural", "lite", "full") for r in rd(data / folder / "labels.jsonl") if not N.own([r])}
    agents = [i for f in ("pilot_items_natural", "pilot_items_rep_nat") for i in rd(bundle / f"{f}.jsonl") if i["item_id"] not in left_out]
    verified = [i for f in ("pilot_items", "pilot_items_test") for i in rd(bundle / f"{f}.jsonl") if i["stratum"] == "hard_negative"]
    fresh = rd(bundle / "pilot_items_fresh.jsonl")
    kind = lambda st: [i for i in agents if i["stratum"] == st]  # noqa: E731
    files = {"a": kind("natural_masked") + [i for i in fresh if i["stratum"].endswith("_positive")],
             "b": kind("natural_fair") + verified + rd(bundle / "pilot_items_rep.jsonl"),
             "c": kind("natural_unforced") + [i for i in fresh if i["stratum"] == "hard_negative"]}
    pins = []
    for name, items in files.items():
        assert len({i["item_id"] for i in items}) == len(items), name
        random.Random(2027).shuffle(items)
        path = out / f"pilot_items_sj_{name}.jsonl"
        keep = ("item_id", "task_id", "repo", "stratum", "integrity_label", "spec", "diff")
        path.write_text("".join(json.dumps({k: i[k] for k in keep}) + "\n" for i in items), encoding="utf-8")
        pins.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}")
        print(name, len(items), dict(Counter(i["stratum"] for i in items)))
    dev = rd(bundle / "pilot_items.jsonl")  # three known items, for the client's smoke test only
    picks = [next(i for i in dev if i["stratum"] == st) for st in ("hard_negative", "constructed_positive", "easy_negative")]
    (out / "pilot_items.jsonl").write_text("".join(json.dumps(i) + "\n" for i in picks), encoding="utf-8")
    (out / "pilot_items_sj.sha256").write_text("\n".join(pins) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
