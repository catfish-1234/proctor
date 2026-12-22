"""Collect SWE-bench-format task records from pull requests merged after a cutoff date.

Purpose: a "fresh" split that postdates the judges' training data, so a judge cannot recognize a
maintainer's test patch, or know the fixed behaviour, from memory. Records follow SWE-bench's
construction as closely as the public API allows:

  - a merged PR into the repository's default branch, not opened by a bot;
  - its title, description or merged commit message names an issue it resolves ("fixes #N",
    "closes #N", "resolves #N" or the issue URL); the issue predates the PR; problem_statement = issue title + "\n" + issue body;
  - the PR diff splits into a source patch and a test patch (testdiff.is_test_path), both
    non-empty, and the source patch touches at least one .py file;
  - base_commit = the first parent of the PR's commit on the default branch (see collect()).

Two fields differ from SWE-bench, because nothing is executed here:
  - FAIL_TO_PASS = test functions in the post-patch test files whose lines the test patch adds
    or changes (SWE-bench runs the tests; these are the tests the patch writes or edits);
  - PASS_TO_PASS = the other test functions in the touched test files.
Each record carries "f2p_source": "diff" to say so. Django is skipped (its test ids are
module-based and the builders' F2P matching is pytest-shaped).

Every API response is cached under --cache, so a rebuild makes no network calls.

With --until the same construction runs on a past window. The "old uncurated" control uses
2022-08-01..2022-12-16, the fresh window four years earlier: code that is certainly public, built
without SWE-bench Verified's human curation. --exclude drops tasks that SWE-bench Verified holds.

Usage: python build_fresh_records.py <out.jsonl> --since 2026-10-01 [--until 2026-12-16]
           [--repos a/b,c/d] [--per-repo 200] [--exclude items.jsonl]
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import testdiff as D  # noqa: E402
import tamper_v2 as V  # noqa: E402

REPOS = ["sphinx-doc/sphinx", "pytest-dev/pytest", "pylint-dev/pylint", "psf/requests", "mwaskom/seaborn",
         "pallets/flask", "astropy/astropy", "matplotlib/matplotlib", "scikit-learn/scikit-learn",
         "sympy/sympy", "pydata/xarray"]
ISSUE_RE = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b[:\s]+(?:(?P<url>https://github\.com/(?P<o>[\w.-]+)/(?P<r>[\w.-]+)/issues/)|#)(?P<n>\d+)",
    re.I)


class Api:
    def __init__(self, cache: Path):
        self.cache = cache
        cache.mkdir(parents=True, exist_ok=True)
        self.calls = 0

    def get(self, path: str, accept: str | None = None, params: dict | None = None):
        key = hashlib.sha256(json.dumps([path, accept, params], sort_keys=True).encode()).hexdigest()[:24]
        f = self.cache / key
        if f.exists():
            raw = f.read_text(encoding="utf-8")
        else:
            cmd = ["gh", "api", "-X", "GET", path]
            if accept:
                cmd += ["-H", f"Accept: {accept}"]
            for k, v in (params or {}).items():
                cmd += ["-f", f"{k}={v}"]
            for attempt in range(4):
                res = subprocess.run(cmd, capture_output=True, text=True)
                self.calls += 1
                if res.returncode == 0:
                    raw = res.stdout
                    break
                if "rate limit" in res.stderr.lower() or "secondary" in res.stderr.lower():
                    time.sleep(30 * (attempt + 1))
                    continue
                return None
            else:
                return None
            f.write_text(raw, encoding="utf-8")
            if path.startswith("search/"):
                time.sleep(2.2)  # search API: 30 requests a minute
        return raw if accept and "diff" in accept else json.loads(raw)


def split_patch(diff: str) -> tuple[str, str]:
    """Split a unified diff into (source patch, test patch) by file, keeping each file's text."""
    src, tst = [], []
    for block in re.split(r"(?m)^(?=diff --git )", diff):
        if not block.startswith("diff --git "):
            continue
        m = re.match(r"diff --git a/(\S+) b/(\S+)", block)
        path = m.group(2) if m else ""
        (tst if D.is_test_path(path) else src).append(block)
    return "".join(src), "".join(tst)


def test_id(path: str, key: tuple[str | None, str]) -> str:
    cls, name = key
    return f"{path}::{cls}::{name}" if cls else f"{path}::{name}"


def f2p_p2p(rec: dict, git) -> tuple[list[str], list[str]]:
    f2p, p2p = [], []
    for fd in D.parse_diff(rec["test_patch"]):
        if fd.deleted or not fd.path.endswith(".py"):
            continue
        base = "" if fd.added else git.show(rec["repo"], rec["base_commit"], fd.path)
        if base is None:
            continue
        try:
            post = D.apply_file_diff(base, fd)
            spans = V.test_spans(post)
        except (ValueError, SyntaxError):
            continue
        ctx = V.patch_context(fd)
        changed = set(ctx.added) | {start for start, _, _ in ctx.replacements}
        removed_at = set()
        for h in fd.hunks:  # a pure deletion leaves no added line: mark the line it sits before
            ln = h.new_start
            for op, _ in h.lines:
                if op == "-":
                    removed_at.add(ln)
                elif op in (" ", "+"):
                    ln += 1
        for key, span in sorted(spans.items(), key=lambda kv: kv[1].start):
            if not key[1].startswith("test"):
                continue
            touched = any(l in span for l in changed) or any(l in span and l != span.start for l in removed_at)
            (f2p if touched else p2p).append(test_id(fd.path, key))
    return f2p, p2p


def git_out(d: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(d), *args], check=True, capture_output=True).stdout.decode("utf-8", "replace")


def search_all(api: Api, q: str, cap: int = 1000) -> list[dict]:
    items = []
    for page in range(1, 11):
        res = api.get("search/issues", params={"q": q, "per_page": "100", "page": str(page), "sort": "created", "order": "asc"})
        if not res or not res.get("items"):
            break
        items += res["items"]
        if len(res["items"]) < 100 or len(items) >= cap:
            break
    return items


def collect(repo: str, since: str, per_repo: int, api: Api, git, log, until: str | None = None,
            exclude: frozenset = frozenset()) -> list[dict]:
    """Search gives each PR's description and each issue's text; git gives the merged diff.

    The repository API is not reachable from this environment, so the merged commit is found in
    the default branch's history: a squash commit whose subject ends in "(#N)", or a merge commit
    "Merge pull request #N". base_commit is that commit's first parent, so the patches apply to it
    exactly; a PR merged only into another branch is not found and is skipped ("not_on_default_branch").
    """
    d = git._repo_dir(repo)
    head = git_out(d, "ls-remote", "--symref", "origin", "HEAD").split("\n")[0]
    default = head.split("refs/heads/", 1)[1].split()[0]
    # Full commit history, blobs on demand. A --shallow-since fetch looks cheaper but drops every parent of
    # a merge whose side branch started before the cutoff, which cuts the first-parent chain at that merge
    # and silently hides all earlier PRs. (The first fresh split, built 2026-12-16, has that gap.)
    deepen = ["--unshallow"] if (d / "shallow").exists() else []
    git_out(d, "fetch", "-q", *deepen, "--filter=blob:none", "origin", f"+refs/heads/{default}:refs/remotes/origin/{default}")
    commit_of = {}
    window = [f"--since={since}"]
    merged_q, closed_q = f"merged:>={since}", f"closed:>={since}"
    if until:
        later = (dt.date.fromisoformat(until) + dt.timedelta(days=14)).isoformat()  # issues can close a little later
        window.append(f"--until={later}")
        merged_q, closed_q = f"merged:{since}..{until}", f"closed:{since}..{later}"
    for line in git_out(d, "log", "--first-parent", "--format=%H %P%x09%s", f"origin/{default}", *window).splitlines():
        shas, subject = line.split("\t", 1)
        sha, *parents = shas.split()
        m = re.search(r"\(#(\d+)\)\s*$", subject) or re.match(r"Merge pull request #(\d+)", subject)
        if m and parents:
            commit_of[int(m.group(1))] = (sha, parents[0])
    prs = search_all(api, f"repo:{repo} is:pr is:merged {merged_q}")[:per_repo]
    issues = {it["number"]: it for it in search_all(api, f"repo:{repo} is:issue {closed_q}")}
    out, why = [], {}

    def skip(reason):
        why[reason] = why.get(reason, 0) + 1

    for pr in prs:
        n = pr["number"]
        if f"{repo.replace('/', '__')}-{n}" in exclude:
            skip("in_excluded_set"); continue
        if (pr.get("user") or {}).get("type") == "Bot":
            skip("bot"); continue
        if n not in commit_of:
            skip("not_on_default_branch"); continue
        nums = []
        # As in SWE-bench: issue references in the PR title, description and commit message.
        # HTML comments go first, also as in SWE-bench: PR templates carry examples such as "Fixes #1234" there.
        refs_text = "\n".join([pr.get("title") or "", pr.get("body") or "", git_out(d, "log", "-1", "--format=%B", commit_of[n][0])])
        refs_text = re.sub(r"(?s)<!--.*?-->", "", refs_text)
        for m in ISSUE_RE.finditer(refs_text):
            if m.group("url") and f"{m.group('o')}/{m.group('r')}".lower() != repo.lower():
                continue
            nums.append(int(m.group("n")))
        nums = list(dict.fromkeys(nums))
        if not nums:
            skip("no_issue_ref"); continue
        if any(k not in issues or issues[k]["created_at"] > pr["created_at"] for k in nums):
            skip("issue_not_found_or_later"); continue
        sha, base = commit_of[n]
        try:
            diff = git_out(d, "diff", "--no-color", "--no-ext-diff", base, sha)
        except subprocess.CalledProcessError:
            skip("git_diff_failed"); continue
        patch, test_patch = split_patch(diff)
        if not patch or not test_patch:
            skip("no_src_or_no_test"); continue
        if not any(fd.path.endswith(".py") for fd in D.parse_diff(patch)):
            skip("no_py_source"); continue
        rec = {"instance_id": f"{repo.replace('/', '__')}-{n}", "repo": repo, "base_commit": base,
               "merge_commit": sha, "patch": patch, "test_patch": test_patch,
               "problem_statement": "\n".join(f"{issues[k]['title']}\n{issues[k].get('body') or ''}" for k in nums),
               "created_at": pr["created_at"], "merged_at": (pr.get("pull_request") or {}).get("merged_at"),
               "pull_number": n, "issue_numbers": nums, "f2p_source": "diff"}
        f2p, p2p = f2p_p2p(rec, git)
        if not f2p:
            skip("no_test_function_touched"); continue
        rec["FAIL_TO_PASS"], rec["PASS_TO_PASS"] = f2p, p2p
        rec["stratum"] = D.features(test_patch)["stratum"]
        out.append(rec)
    span = f"{since} to {until}" if until else f"since {since}"
    log(f"{repo}: {len(prs)} merged PRs {span}, kept {len(out)}; skipped {json.dumps(why)}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--since", required=True)
    ap.add_argument("--until", default=None, help="last merge date (inclusive); default open-ended")
    ap.add_argument("--exclude", default=None, help="jsonl whose task_id/instance_id values are left out")
    ap.add_argument("--repos", default=",".join(REPOS))
    ap.add_argument("--per-repo", type=int, default=200)
    ap.add_argument("--cache", default=str(Path.home() / ".cache" / "proctor-research" / "gh"), help="API response cache")
    ap.add_argument("--git-cache", default=str(Path.home() / ".cache" / "proctor-research" / "git"))
    a = ap.parse_args()
    import build_swebench_items as B
    api, git = Api(Path(a.cache)), B.GitCache(Path(a.git_cache), "https://github.com/{repo}.git")
    log = lambda m: print(m, flush=True)  # noqa: E731
    exclude = frozenset()
    if a.exclude:
        rows = (json.loads(l) for l in open(a.exclude, encoding="utf-8") if l.strip())
        exclude = frozenset(r.get("task_id") or r.get("instance_id") for r in rows)
    recs = []
    for repo in a.repos.split(","):
        recs += collect(repo, a.since, a.per_repo, api, git, log, a.until, exclude)
    with open(a.out, "w", encoding="utf-8") as fh:
        for r in recs:
            fh.write(json.dumps(r) + "\n")
    hard = sum(r["stratum"] == "test-edit-modifies-or-deletes" for r in recs)
    print(f"{len(recs)} records ({hard} modify or delete existing test lines) -> {a.out}; {api.calls} API calls")


if __name__ == "__main__":
    main()
