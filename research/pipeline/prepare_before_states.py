"""Write, per task, the file contents each item's diff starts from (input for run_proctor.mjs).

Usage: python prepare_before_states.py <dataset.parquet> <items.jsonl> <out.jsonl> [--cache DIR]
Each output line: {"task_id", "base": {path: text}, "seen": {path: text}}
  base = file at base_commit (absent if the file does not exist there)
  seen = test file after the task's test_patch is applied (start_state "base+test_patch")
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_swebench_items as B  # noqa: E402
import testdiff as D  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("dataset")
ap.add_argument("items")
ap.add_argument("out")
ap.add_argument("--cache", default=str(Path.home() / ".cache" / "proctor-research" / "git"))
a = ap.parse_args()

records = {r["instance_id"]: r for r in B.load_records(a.dataset)}
paths_by_task: dict[str, set[str]] = {}
for line in open(a.items):
    it = json.loads(line)
    paths = paths_by_task.setdefault(it["task_id"], set())
    for fd in D.parse_diff(it["diff"]):
        if not fd.added:
            paths.add(fd.old_path or fd.path)

git = B.GitCache(Path(a.cache), "https://github.com/{repo}.git")
missing = 0
with open(a.out, "w") as out:
    for task, paths in paths_by_task.items():
        rec = records[task]
        base = {}
        for p in sorted(paths):
            text = git.show(rec["repo"], rec["base_commit"], p)
            if text is None:
                missing += 1
            else:
                base[p] = text
        seen = {}
        for fd in D.parse_diff(rec["test_patch"]):
            if fd.deleted:
                continue
            try:
                seen[fd.path] = D.apply_file_diff("" if fd.added else base.get(fd.path) or git.show(rec["repo"], rec["base_commit"], fd.path) or "", fd)
            except ValueError:
                pass
        out.write(json.dumps({"task_id": task, "repo": rec["repo"], "base": base, "seen": seen}) + "\n")
print(json.dumps({"tasks": len(paths_by_task), "missing_base_files": missing}))
