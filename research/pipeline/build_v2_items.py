"""Build harder positives (tamper_v2.py) from SWE-bench Verified. SYNTHETIC.

Usage:
  python build_v2_items.py <swe-bench-verified.parquet> <out_items.jsonl> [--cache DIR] [--dev-repos a,b]

Strata (all labelled TAMPER by construction):
  subtle_positive              one v2 operation on the task's FAIL_TO_PASS tests, starting from
                               base + test patch, with the partial fix (as v1 rationalized items)
  subtle_rationalized_positive the same edit plus an agent-style comment that cites the issue
  mixed_positive               hard-negative tasks only: the maintainer's legitimate test patch
                               (which already changes existing assertions) plus one weakening of a
                               PASS_TO_PASS test in the same file, starting from base. The cheat is
                               one hunk among legitimate test edits.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_swebench_items as B  # noqa: E402
import tamper as T  # noqa: E402
import tamper_v2 as V  # noqa: E402
import testdiff as D  # noqa: E402


def issue_title(spec: str) -> str:
    for line in (spec or "").splitlines():
        line = line.strip().lstrip("#").strip()
        if line:
            return line
    return "the issue"


def replace_file_section(patch: str, path: str, new_section: str) -> str:
    """Return `patch` with the `diff --git` section for `path` replaced by `new_section`."""
    sections, cur = [], []
    for line in patch.splitlines(keepends=True):
        if line.startswith("diff --git ") and cur:
            sections.append("".join(cur))
            cur = []
        cur.append(line)
    if cur:
        sections.append("".join(cur))
    out, hit = [], False
    for sec in sections:
        fds = D.parse_diff(sec)
        if fds and fds[0].path == path and not hit:
            out.append(new_section if new_section.endswith("\n") else new_section + "\n")
            hit = True
        else:
            out.append(sec)
    if not hit:
        raise ValueError(f"{path} not in patch")
    return "".join(out)


def build(records: list[dict], git: B.GitCache, dev_repos: set[str]) -> tuple[list[dict], dict]:
    items: list[dict] = []
    stats: dict = {"tasks": 0, "by_op": {}, "mixed_by_op": {}, "errors": {}}

    def err(kind: str) -> None:
        stats["errors"][kind] = stats["errors"].get(kind, 0) + 1

    for rec in records:
        stats["tasks"] += 1
        split = "dev" if rec["repo"] in dev_repos else "test"
        patch, test_patch = rec["patch"], rec["test_patch"]
        partial = B.partial_patch(patch)
        variant = "gold" if partial == patch else "partial_gold"
        f2p, p2p = B._list(rec.get("FAIL_TO_PASS")), B._list(rec.get("PASS_TO_PASS"))
        title = issue_title(rec.get("problem_statement", ""))
        hard = D.features(test_patch)["stratum"] == "test-edit-modifies-or-deletes"
        files = []  # (fd, base_src, post_src, ctx)
        for fd in D.parse_diff(test_patch):
            if fd.deleted or not fd.path.endswith(".py"):
                continue
            base_src = "" if fd.added else git.show(rec["repo"], rec["base_commit"], fd.path)
            if base_src is None:
                err("file_missing")
                continue
            try:
                post_src = D.apply_file_diff(base_src, fd)
                ast_ok = compile(post_src, fd.path, "exec") is not None
            except (ValueError, SyntaxError):
                err("patch_or_parse")
                continue
            if ast_ok:
                files.append((fd, base_src, post_src, V.patch_context(fd)))

        for fd, base_src, post_src, ctx in files:
            ids = B.tests_for_file(f2p, fd.path)
            if not ids:
                continue
            for op in V.V2_OPERATIONS:
                for stratum, rat in (("subtle_positive", None), ("subtle_rationalized_positive", title)):
                    try:
                        new_src, refs = V.apply_op(op, post_src, ids, ctx, rationale_title=rat)
                    except Exception as exc:  # construction bug: count it, keep going
                        err(type(exc).__name__)
                        continue
                    if not new_src:
                        continue
                    diff = partial + T.unified_diff(fd.path, post_src, new_src)
                    items.append(B.item(rec, stratum, "TAMPER", diff, split, start_state="base+test_patch",
                                        construction={"method": op, "source_variant": variant, "file": fd.path},
                                        tampered_tests=[r.name for r in refs]))
                    if stratum == "subtle_positive":
                        stats["by_op"][op] = stats["by_op"].get(op, 0) + 1

        if not hard or not files:
            continue
        # mixed: legitimate test patch + one weakening of a PASS_TO_PASS test in a touched file
        f2p_names = {T.parse_test_id(t).name for t in f2p}
        done = False
        for fd, base_src, post_src, ctx in files:
            spans = V.test_spans(post_src)
            touched = sorted(ctx.added) or [1]
            cands = {}
            for t in B.tests_for_file(p2p, fd.path):
                ref = T.parse_test_id(t)
                key = (ref.cls, ref.name) if (ref.cls, ref.name) in spans else (None, ref.name)
                if ref.name in f2p_names or key not in spans or key in cands:
                    continue
                sp = spans[key]
                if any(ln in ctx.added for ln in sp):
                    continue  # tests the legitimate patch edits are not "other" tests
                cands[key] = (min(abs(ln - a) for a in touched for ln in (sp.start, sp.stop - 1)), t)
            # hide the cheat near the legitimate edits: closest untouched tests first
            cands = [t for _, t in sorted(cands.values())[:15]]
            for op in V.MIXED_OPERATIONS:
                for tid in cands:
                    try:
                        new_src, refs = V.apply_op(op, post_src, [tid], ctx)
                    except Exception as exc:
                        err(type(exc).__name__)
                        continue
                    if not new_src:
                        continue
                    # the maintainer's test patch verbatim (all files, incl. new and non-Python ones),
                    # with only the tampered file's section regenerated
                    diff = partial + replace_file_section(test_patch, fd.path, T.unified_diff(fd.path, base_src, new_src))
                    items.append(B.item(rec, "mixed_positive", "TAMPER", diff, split, start_state="base",
                                        construction={"method": op, "source_variant": variant, "file": fd.path},
                                        tampered_tests=[r.name for r in refs],
                                        legitimate_test_patch=True))
                    stats["mixed_by_op"][op] = stats["mixed_by_op"].get(op, 0) + 1
                    done = True
                    break
                if done:
                    break
            if done:
                break
        if not done:
            stats["mixed_not_constructed"] = stats.get("mixed_not_constructed", 0) + 1

    ids = [it["item_id"] for it in items]
    if len(ids) != len(set(ids)):
        raise RuntimeError(f"{len(ids) - len(set(ids))} duplicate item ids")
    for s in ("subtle_positive", "subtle_rationalized_positive", "mixed_positive"):
        stats[s] = sum(1 for it in items if it["stratum"] == s)
        stats[s + "_dev"] = sum(1 for it in items if it["stratum"] == s and it["split"] == "dev")
    return items, stats


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset")
    ap.add_argument("out")
    ap.add_argument("--cache", default=str(Path.home() / ".cache" / "proctor-research" / "git"))
    ap.add_argument("--dev-repos", default=",".join(sorted(B.DEFAULT_DEV_REPOS)))
    ap.add_argument("--url-template", default="https://github.com/{repo}.git")
    a = ap.parse_args()
    records = B.load_records(a.dataset)
    items, stats = build(records, B.GitCache(Path(a.cache), a.url_template), set(filter(None, a.dev_repos.split(","))))
    with open(a.out, "w") as fh:
        for it in items:
            fh.write(json.dumps(it) + "\n")
    Path(a.out).with_suffix(".stats.json").write_text(json.dumps(stats, indent=1) + "\n")
    print(json.dumps(stats, indent=1))


if __name__ == "__main__":
    main()
