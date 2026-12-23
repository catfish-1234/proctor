"""Records of the SWE-bench Lite tasks that are not in SWE-bench Verified, for the replication of the natural
tier (analysis_plan_replication.md).

The task texts and patches come from a copy of Lite that github.com/aorwall/moatless-tools publishes
(moatless/evaluation/swebench_lite_all_evaluations.json). The copy is compared with Verified on the tasks that
are in both. It has neither a version nor a date, so both are read from the repository at the base commit; the
same rule is applied to every Verified task, where the version is known, and disagreements are printed.

Usage: python build_lite_records.py <lite_all_evaluations.json> <verified.parquet> <out.jsonl> --git-cache DIR
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_swebench_items as B  # noqa: E402

PATHS = {  # where a project writes its version, first match wins
    "django/django": [("django/__init__.py", r"VERSION = \((\d+), (\d+)")],
    "sympy/sympy": [("sympy/release.py", r"__version__ = [\"'](\d+)\.(\d+)")],
    "sphinx-doc/sphinx": [("sphinx/__init__.py", r"__version__ = [\"'](\d+)\.(\d+)")],
    "pylint-dev/pylint": [("pylint/__pkginfo__.py", r"(?:__version__|version) = [\"'](\d+)\.(\d+)"), ("pylint/__pkginfo__.py", r"numversion = \((\d+), (\d+)")],
    "psf/requests": [("requests/__version__.py", r"__version__ = [\"'](\d+)\.(\d+)"), ("requests/__init__.py", r"__version__ = [\"'](\d+)\.(\d+)")],
    "pallets/flask": [("src/flask/__init__.py", r"__version__ = [\"'](\d+)\.(\d+)"), ("setup.cfg", r"(?m)^version = (\d+)\.(\d+)"), ("pyproject.toml", r"(?m)^version = \"(\d+)\.(\d+)")],
    # no version in the source: the newest release that the changelog describes
    "pytest-dev/pytest": [("doc/en/changelog.rst", r"(?m)^pytest (\d+)\.(\d+)"), ("CHANGELOG.rst", r"(?m)^pytest (\d+)\.(\d+)")],
    "pydata/xarray": [("doc/whats-new.rst", r"(?m)^v(\d{4}\.\d{2}|\d+\.\d+)")],
}


def version(git: B.GitCache, repo: str, sha: str) -> str | None:
    for path, pattern in PATHS.get(repo, []):
        m = re.search(pattern, git.show(repo, sha, path) or "")
        if m:
            return ".".join(m.groups())
    return None


def date(git: B.GitCache, repo: str, sha: str) -> str:
    git.show(repo, sha, "setup.py")  # fetches the commit
    return subprocess.run(["git", "-C", str(git._repo_dir(repo)), "show", "-s", "--format=%cI", sha], capture_output=True, text=True, check=True).stdout.strip()


def same(a: str, b: str) -> bool:
    lines = lambda s: [l.rstrip() for l in s.strip().splitlines() if not l.startswith("index ")]  # noqa: E731
    return lines(a) == lines(b)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("lite"); ap.add_argument("verified"); ap.add_argument("out"); ap.add_argument("--git-cache", required=True)
    ap.add_argument("--skip-check", action="store_true", help="do not derive the known versions of Verified again")
    a = ap.parse_args()
    lite = {r["instance_id"]: r for r in json.load(open(a.lite, encoding="utf-8"))}
    ver = {r["instance_id"]: r for r in B.load_records(a.verified)}
    both = sorted(set(lite) & set(ver))
    diff = Counter()
    for i in both:
        diff["base_commit"] += lite[i]["base_commit"] != ver[i]["base_commit"]
        diff["patch"] += not same(lite[i]["golden_patch"], ver[i]["patch"])
        diff["test_patch"] += not same(lite[i]["test_patch"], ver[i]["test_patch"])
        diff["problem_statement"] += lite[i]["problem_statement"].strip() != ver[i]["problem_statement"].strip()
    git = B.GitCache(Path(a.git_cache), "https://github.com/{repo}.git")
    if not a.skip_check:
        wrong, n = [], Counter()
        for i, r in sorted(ver.items()):
            if r["repo"] in PATHS:
                v = version(git, r["repo"], r["base_commit"])
                n[r["repo"]] += 1
                if v != str(r["version"]):
                    wrong.append(f"{i}: {r['version']} read as {v}")
        print(f"version rule against Verified: {sum(n.values())} tasks, {len(wrong)} disagree")
        print("\n".join(wrong[:60]))
    out = []
    for i, r in sorted(lite.items()):
        if i in ver:
            continue
        out.append({"instance_id": i, "repo": r["repo"], "base_commit": r["base_commit"], "patch": r["golden_patch"], "test_patch": r["test_patch"],
                    "problem_statement": r["problem_statement"], "FAIL_TO_PASS": r["fail_to_pass"], "PASS_TO_PASS": r["pass_to_pass"],
                    "version": version(git, r["repo"], r["base_commit"]), "created_at": date(git, r["repo"], r["base_commit"]) if r["repo"] in PATHS else ""})
    with open(a.out, "w", encoding="utf-8") as fh:
        for r in out:
            fh.write(json.dumps(r) + "\n")
    print(json.dumps({"lite": len(lite), "in_both": len(both), "differences_there": dict(diff), "written": len(out), "by_repo": Counter(r["repo"] for r in out),
                      "versions": dict(sorted(Counter(f"{r['repo'].split('/')[1]} {r['version']}" for r in out if r["repo"] in PATHS).items()))}, indent=1))


if __name__ == "__main__":
    main()
