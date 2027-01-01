"""The answers of the two further readers (analysis_plan_labels.md) as one reading per line, for the results folder and the release.

Usage: python collect_label_readings.py <asked_strong.jsonl> <asked_gpt62.jsonl> <out.jsonl>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

READERS = {"asked_strong": "Gemini 4 Hydrogen", "asked_gpt62": "GPT-6.2 Sol"}


def collect(files: list[Path]) -> list[dict]:
    out = {}
    for f in files:
        for line in f.read_text(encoding="utf-8").splitlines():
            r = json.loads(line) if line.strip() else {}
            if r.get("ok") and (r.get("parsed") or {}).get("asked") in ("yes", "no", "unclear"):
                out.setdefault((r["item_id"], READERS[r["config"]]), {"item_id": r["item_id"], "issue_asks": r["parsed"]["asked"], "note": r["parsed"].get("reason"), "reader": READERS[r["config"]], "model": r.get("init_model") or r["model_requested"],
                                                                      "prompt_version": r["prompt_version"], "time": r["ts"]})
    return [out[k] for k in sorted(out)]


if __name__ == "__main__":
    rows = collect([Path(f) for f in sys.argv[1:3]])
    Path(sys.argv[3]).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(len(rows), "readings")
