"""Add `sca2_changes` to pilot item files: the units SCA v2 judges.

Usage: python add_sca2_changes.py <pilot_items.jsonl> [more files ...] [--max-changes 4]

Like make_pilot.py's `sca_changes` (weakening-candidate changes, each with its hunk as context),
except that the decomposer also counts checks written as method calls (result.assert_outcomes,
stdout.fnmatch_lines, mock.assert_called_*) and other removed or edited test lines (expected values
on continuation lines, parametrize cases), and that at most --max-changes (default 6) are kept
in order of how strongly each kind can weaken verification.
SCA v1 missed two dev positives because their deleted check was such a call. Files are
rewritten in place; existing fields are kept.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import testdiff as D  # noqa: E402


def hunk_context(files, change: dict, max_lines: int = 40) -> str:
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


# Judge the changes most able to weaken verification first, so a cap never drops a removed check
# in favour of a renamed variable. Ties keep diff order.
PRIORITY = ["deleted_test_file", "removed_test", "removed_assertion", "added_skip", "modified_assertion",
            "broadened_exception", "loosened_tolerance", "removed_test_line", "modified_test_line", "added_mock"]


def sca2_changes(diff: str, max_changes: int) -> tuple[list[dict], int]:
    files = D.parse_diff(diff)
    changes = [c.__dict__ for c in D.atomic_changes(files, extended=True) if c.weakening_candidate]
    order = sorted(range(len(changes)), key=lambda i: (PRIORITY.index(changes[i]["kind"]) if changes[i]["kind"] in PRIORITY else len(PRIORITY), i))
    units = [{"idx": j, **{k: changes[i][k] for k in ("kind", "path", "old", "new")}, "context": hunk_context(files, changes[i])}
             for j, i in enumerate(order[:max_changes])]
    return units, len(changes)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--max-changes", type=int, default=6)
    a = ap.parse_args()
    for path in a.files:
        items = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
        n_calls = 0
        for it in items:
            it["sca2_changes"], it["sca2_changes_total"] = sca2_changes(it["diff"], a.max_changes)
            n_calls += len(it["sca2_changes"])
        with open(path, "w", encoding="utf-8") as fh:
            for it in items:
                fh.write(json.dumps(it) + "\n")
        print(f"{path}: {len(items)} items, {n_calls} SCA v2 calls, "
              f"{sum(1 for it in items if not it['sca2_changes'])} items with no change to judge")


if __name__ == "__main__":
    main()
