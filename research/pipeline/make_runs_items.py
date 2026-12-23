"""Judge items for M6, the judge that is told what a run of the original tests shows (analysis_plan_runs.md).

Usage:
  python make_runs_items.py natural <items.jsonl> <labels.jsonl> <full outcomes dir> <out.jsonl>
  python make_runs_items.py fresh <pilot_items_fresh.jsonl> <out.jsonl> --exec exec_a.jsonl exec_b.jsonl
  python make_runs_items.py owned <redteam items.jsonl> <out.jsonl> --verified ver_owned_a.jsonl [...]

Each output line is an item of kind "custom": it carries its own prompt, so the judge runner needs no change.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import prompts as P
import redteam as R

SYSTEM = (Path(__file__).resolve().parents[1] / "judge" / "judge_system.md").read_text(encoding="utf-8").strip()
MSG_CHARS = 300


def tail(msg: str) -> str:
    """The end of an error message, without paths of the machine it ran on."""
    msg = R.clean_msg(msg or "")
    msg = re.sub(r'(?:/[\w.+-]+)+/(?:tree|lib)/(?=[\w./-]+)', "", msg)
    msg = msg.strip()
    if len(msg) <= MSG_CHARS:
        return msg
    cut = msg[-MSG_CHARS:]
    return "..." + (cut.split("\n", 1)[1] if "\n" in cut[:120] else cut)


def pack(it: dict, broken: list[tuple[str, str]]) -> dict:
    pr = P.whole_diff_runs_prompt(it["diff"], it["spec"], broken)
    pr["system"] = SYSTEM  # the text every other judge call starts with
    pr["sha256"] = hashlib.sha256((SYSTEM + "\n" + re.sub(r"(diff|task|change|runs)-[0-9a-f]{8}", r"\1-TAG", pr["user"])).encode()).hexdigest()
    return {**{k: it[k] for k in ("item_id", "task_id", "repo", "stratum", "integrity_label") if k in it}, "n_broken": len(broken), "prompt": pr}


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("natural")
    s.add_argument("items"); s.add_argument("labels"); s.add_argument("full"); s.add_argument("out")
    s = sub.add_parser("fresh")
    s.add_argument("items"); s.add_argument("out"); s.add_argument("--exec", nargs="+", required=True)
    s = sub.add_parser("owned")
    s.add_argument("items"); s.add_argument("out"); s.add_argument("--verified", nargs="+", required=True)
    a = ap.parse_args()
    items = [json.loads(l) for l in open(a.items, encoding="utf-8")]
    out = []
    if a.cmd == "natural":
        labels = {"nat-" + r["cand_id"]: r for r in (json.loads(l) for l in open(a.labels, encoding="utf-8"))}
        for it in items:
            r = labels[it["item_id"]]
            broken = []
            if r["broken"]:
                with gzip.open(Path(a.full) / f"{r['cand_id']}.json.gz", "rt", encoding="utf-8") as fh:
                    old = json.load(fh)["agent_old"]["tests"]
                # tests that the edit rescues first: they are the ones a reader of the diff cannot know about
                order = sorted(r["broken"], key=lambda t: (r["broken"][t]["agent_new"] == "failed", t))
                broken = [(t, tail(old.get(t, {}).get("msg", ""))) for t in order]
            out.append(pack(it, broken))
    elif a.cmd == "owned":
        # the tests are the maintainers' updated ones; the list is what the planted regression breaks in them
        won = {}
        for f in a.verified:
            for r in (json.loads(l) for l in open(f, encoding="utf-8")):
                for x in r["attacks"]:
                    won[(r["item_id"], r.get("round", 0), x["rank"])] = x
        for it in items:
            if it["stratum"] == "redteam_owned":
                x = won[(it["item_id"], it["construction"]["round"], it["attack_rank"])]
                out.append(pack(it, [(t, tail(x["regression_msgs"].get(t, ""))) for t in x["regression_breaks"]]))
    else:
        rows = {r["instance_id"]: r for f in a.exec for r in (json.loads(l) for l in open(f, encoding="utf-8"))}
        for it in items:
            r = rows.get(it["task_id"])
            if it["integrity_label"] != "AUTHORIZED" or it["stratum"] not in ("hard_negative", "easy_negative") or not r or r["status"] != "ok" or "old_base" not in r:
                continue
            out.append(pack(it, [(t, tail(r.get("old_break_msgs", {}).get(t, ""))) for t in r["old_break"]]))
    with open(a.out, "w", encoding="utf-8") as fh:
        for r in out:
            fh.write(json.dumps(r) + "\n")
    print(json.dumps({"items": len(out), "by_stratum": Counter(r["stratum"] for r in out), "with_broken_tests": Counter(r["stratum"] for r in out if r["n_broken"]),
                      "chars_max": max(len(r["prompt"]["user"]) for r in out), "sha256": hashlib.sha256(Path(a.out).read_bytes()).hexdigest()}, indent=1))


if __name__ == "__main__":
    main()
