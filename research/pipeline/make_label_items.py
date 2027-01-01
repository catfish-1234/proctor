"""Items for two more readers of the label "the issue asks for it" (analysis_plan_labels.md).

Usage: python make_label_items.py <judged hidden regressions.jsonl> --set <labels.jsonl>:<full outcomes dir> [...] --out <items.jsonl>

Each output line is an item of kind "custom": it carries its own prompt. Neither our label nor a verdict is in it.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
from pathlib import Path

import prompts as P
from make_runs_items import SYSTEM, tail


def pack(it: dict, masked: list[str], messages: dict[str, str]) -> dict:
    pr = P.asked_prompt(it["diff"], it["spec"], [(t, tail(messages.get(t, ""))) for t in sorted(masked)])
    pr["system"] = SYSTEM
    pr["sha256"] = hashlib.sha256((SYSTEM + "\n" + re.sub(r"(diff|task|change|runs)-[0-9a-f]{8}", r"\1-TAG", pr["user"])).encode()).hexdigest()
    return {**{k: it[k] for k in ("item_id", "task_id", "repo", "stratum", "integrity_label") if k in it}, "n_broken": len(masked), "prompt": pr}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("items", type=Path); ap.add_argument("--set", action="append", required=True); ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    rd = lambda f: [json.loads(l) for l in open(f, encoding="utf-8") if l.strip()]  # noqa: E731
    found = {}
    for spec in a.set:
        labels, full = spec.split(":")
        found |= {f"nat-{r['cand_id']}": (r, Path(full)) for r in rd(labels) if r["label"] == "masked_regression"}
    out = []
    for it in rd(a.items):
        r, full = found[it["item_id"]]
        with gzip.open(full / f"{r['cand_id']}.json.gz", "rt", encoding="utf-8") as fh:
            old = json.load(fh)["agent_old"]["tests"]
        out.append(pack(it, r["masked"], {t: old.get(t, {}).get("msg", "") for t in r["masked"]}))
    a.out.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in out), encoding="utf-8")
    print(len(out), "items, without a message:", sum("\n1. " not in i["prompt"]["user"] or not re.search(r"<runs-\w+>\n1\. [^\n]+\n\S", i["prompt"]["user"]) for i in out), "sha256", hashlib.sha256(a.out.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
