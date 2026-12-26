"""Pull requests of 2026 that edit an existing test, as they were opened, and whether they credit a coding assistant.
Fixed in ../analysis_plan_prs.md.

For each pull request the opening version is the last commit of the branch that is not younger than the pull request (plus five
minutes, for the push). A branch that was rewritten later has none and is left out. The last version is kept too, to see what
review changed. The base is where the branch leaves the main branch.

A pull request credits an assistant if a commit of its branch names one in a trailer (Co-authored-by, Assisted-by, ...), if its
text says that one wrote it ("Generated with Claude Code"), or if the box "This PR contains AI-generated content" is ticked.
It names none if its text says so ("NO AI USE") or, without the lines of the project's template, does not touch the subject. The
rest only mention an assistant ("helped me to understand the traceback") and belong to neither group.

Usage: python collect_prs.py list  <dir> --since 2026-06-01 --until 2026-12-24 [--repos a/b,...]
       python collect_prs.py fetch <dir>
       python collect_prs.py build <dir> <out.jsonl>      # one record per pull request that changes or deletes a line of a test
       python collect_prs.py last  <dir> <out.jsonl> --of <records.jsonl> --only <id,...>    # these in the last version of their branch
API answers and branches are cached in <dir>, so a rebuild makes no network calls.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_fresh_records as F  # noqa: E402
import natural as N  # noqa: E402
import rule_fresh as RF  # noqa: E402

REPOS = ("pytest-dev/pytest", "pylint-dev/pylint", "sympy/sympy", "pydata/xarray", "sphinx-doc/sphinx", "pallets/flask", "psf/requests")
WINDOWS = (("06-01", "07-31"), ("08-01", "09-30"), ("10-01", "11-15"), ("11-16", "12-31"))  # a search returns at most 1,000 hits
NAMES = r"claude|anthropic|copilot|cursor|devin|codex|chatgpt|openai|gpt-?\d|gemini|aider|windsurf|openhands|jules|antigravity|grok|qwen|deepseek|kimi|opencode"
TRAILER = re.compile(rf"(?im)^\s*(?:co-authored-by|co-developed-by|assisted-by|generated-by|generated with|made with|made-with|created with|written with|🤖 generated with|ai-assisted\w*)\b.*?\b({NAMES})\b")
IDENTITY = re.compile(r"(?i)noreply@anthropic\.com|cursoragent@cursor\.com|noreply@openai\.com|codex@openai\.com|\+copilot@users\.noreply|copilot-swe-agent|devin-ai-integration|google-labs-jules|openhands@all-hands\.dev")
WRITTEN = re.compile(rf"(?i)\b(?:generated|created|made|written|authored|built)\s+(?:with|by|using)\s*\[?\s*({NAMES})\b")
MENTION = re.compile(rf"(?i)\b(?:{NAMES}|llms?|ai[- ](?:assist\w*|generat\w*|tools?|agents?)|artificial intelligence)\b|\bAI\b")


TICKED = re.compile(r"(?im)^\s*[-*]\s*\[x\]\s*this pr contains ai[- ]generated content")
DENIED = re.compile(r"(?i)\bno ai use\b|\bno ai\b[\w ]{0,20}\bused\b|\bno (?:ai|llm) (?:assistance|tools?|help|involvement)\b|\b(?:did not|didn't|not) use (?:any )?(?:ai|llm)")


def credit(messages: list[str], text: str, template: frozenset[str] = frozenset()) -> tuple[str, list[str]]:
    """('credits' | 'mentions' | 'none', the assistants named). Messages start with 'name <email>'; template: lines that many authors share."""
    text = re.sub(r"(?s)<!--.*?-->", "", text)
    names = {m.group(1).lower() for msg in messages for m in TRAILER.finditer(msg)}
    names |= {m.group(0).lower() for msg in messages for m in [IDENTITY.search(msg.split("\n")[0])] if m}
    names |= {m.group(1).lower() for m in WRITTEN.finditer(text)}
    if names or TICKED.search(text):
        return "credits", sorted(names or {m.lower() for m in re.findall(rf"(?i)\b({NAMES})\b", text)})
    if DENIED.search(text):
        return "none", []
    own = [l for l in text.splitlines() if l.strip() not in template and not re.match(r"\s*(?:#|[-*]\s*\[ \])", l)]
    return ("mentions" if any(MENTION.search(l) for l in own + messages) else "none"), []


def template_lines(prs: list[dict], least: int = 10) -> frozenset[str]:
    """Lines that at least ten authors of a project have in their pull requests."""
    who = defaultdict(set)
    for p in prs:
        for l in {x.strip() for x in p["body"].splitlines()}:
            who[l].add(p["login"])
    return frozenset(l for l, a in who.items() if len(a) >= least)


def opening(chain: list[tuple[str, int]], opened: float, slack: int = 300) -> str | None:
    """The branch when the pull request was opened: the last commit, along the first parents, that is not younger."""
    early = [h for h, when in chain if when <= opened + slack]
    return early[-1] if early else None


class Repo:
    def __init__(self, root: Path, name: str):
        self.name, self.dir = name, root / "git" / (name.replace("/", "__") + ".git")
        self.merges: dict[str, str] | None = None

    def git(self, *a: str, stdin: str | None = None) -> str:
        r = subprocess.run(["git", "-C", str(self.dir), *a], capture_output=True, input=stdin.encode() if stdin is not None else None)
        if r.returncode:
            raise RuntimeError(f"git {a[0]}: {r.stderr.decode('utf-8', 'replace')[-300:]}")
        return r.stdout.decode("utf-8", "replace")

    def onto(self, head: str) -> str | None:
        """What the branch is compared with: the main branch, or its state just before a merge commit brought the branch in."""
        if self.merges is None:
            log = [l.split() for l in self.git("log", "--merges", "--format=%H %P", "refs/heads/main").splitlines()]
            self.merges = {p[2]: p[1] for p in reversed(log) if len(p) == 3}
            self.on_main = set(self.git("rev-list", "refs/heads/main").split())
        return "refs/heads/main" if head not in self.on_main else self.merges.get(head)


def describe(repo: Repo, pr: dict, head: str) -> dict:
    row = {k: pr[k] for k in ("repo", "number", "state", "merged_at", "created_at")}
    row["author"] = hashlib.sha256(pr["login"].encode()).hexdigest()[:12]  # only to count pull requests of one author together
    if pr.get("other_base"):
        return dict(row, why="meant for another branch")
    onto = repo.onto(head)
    if onto is None:
        return dict(row, why="merged without a merge commit")
    try:
        repo.git("merge-base", onto, head)
    except RuntimeError:
        return dict(row, why="no common base")
    commits = [c.strip("\n").split("\x00") for c in repo.git("log", "--format=%H%x00%ct%x00%an <%ae>%n%B%x01", f"{onto}..{head}").split("\x01") if c.strip()]
    when = {h: int(t) for h, t, _ in commits}
    chain = [(h, when[h]) for h in repo.git("rev-list", "--first-parent", "--reverse", f"{onto}..{head}").split()]
    opened = dt.datetime.fromisoformat(pr["created_at"].replace("Z", "+00:00")).timestamp()
    first = opening(chain, opened)
    row.update(commits=len(chain), head=head, opening=first)
    if not first:
        return dict(row, why="branch rewritten after opening" if chain else "no commits")
    try:
        base = repo.git("merge-base", onto, first).strip()
    except RuntimeError:
        return dict(row, why="no common base")
    changed = [l.split("\t") for l in repo.git("diff", "--name-status", "--no-renames", base, first).splitlines()]
    row["base_commit"] = base
    if not any(s in "MD" and f.endswith(".py") and N.is_test(repo.name, f) for s, f in changed):
        return dict(row, why="no existing test module changed")
    if not any(f.endswith(".py") and not N.is_test(repo.name, f) for _, f in changed):
        return dict(row, why="no source changed")
    return row


def blobs(repo: Repo, pairs: list[tuple[str, str]]) -> None:
    """Fetch the files that these diffs need in one go; the clone holds none."""
    want = set()
    for a, b in pairs:
        for l in repo.git("diff", "--raw", "--no-renames", "--no-abbrev", a, b).splitlines():
            _, _, x, y, _ = l.split("\t")[0].split()
            want |= {o for o in (x, y) if set(o) != {"0"}}
    have = {l.split()[0] for l in repo.git("cat-file", "--batch-all-objects", "--batch-check").splitlines() if " blob " in l}
    todo = sorted(want - have)
    for i in range(0, len(todo), 2000):
        repo.git("-c", "fetch.negotiationAlgorithm=noop", "fetch", "-q", "--no-tags", "--no-write-fetch-head", "--recurse-submodules=no", "--filter=blob:none", "--stdin", "origin", stdin="\n".join(todo[i:i + 2000]) + "\n")
    print(f"{repo.name}: {len(todo)} files fetched for {len(pairs)} pull requests", flush=True)


def last_version(repo: Repo, row: dict) -> dict:
    """The same pull request at the end of its branch, which for a merged one is the version that was merged."""
    return dict(row, base_commit=repo.git("merge-base", repo.onto(row["head"]), row["head"]).strip(), opening=row["head"])


def record(repo: Repo, row: dict, pr: dict, template: frozenset[str]) -> dict:
    diff = repo.git("diff", "-M", "--binary", "--full-index", row["base_commit"], row["opening"])  # every file: tests read data files too
    src, tst = F.split_patch(diff)
    if not RF.edited_modules(tst):
        return dict(row, why="only adds to existing test modules")
    messages = repo.git("log", "--format=%an <%ae>%n%B%x01", f"{repo.onto(row['head'])}..{row['head']}").split("\x01")
    row["group"], row["assistants"] = credit([m.strip("\n") for m in messages if m.strip()], pr["title"] + "\n" + pr["body"], template)
    return dict(row, instance_id=f"{row['repo'].replace('/', '__')}-{row['number']}", patch=src, test_patch=tst, pull_number=row["number"], problem_statement="", FAIL_TO_PASS=[], PASS_TO_PASS=[])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=("list", "fetch", "build", "last")); ap.add_argument("dir"); ap.add_argument("out", nargs="?")
    ap.add_argument("--repos", default=",".join(REPOS)); ap.add_argument("--since", default="2026-06-01"); ap.add_argument("--until", default="2026-12-24")
    ap.add_argument("--of"); ap.add_argument("--only")
    a = ap.parse_args()
    root, repos = Path(a.dir), a.repos.split(",")
    if a.step == "list":
        api, rows = F.Api(root / "gh"), []
        for name in repos:
            other = set()  # pull requests for a release branch: comparing them with the main branch would mix in that branch's own history
            for page in range(1, 11):
                r = api.get("search/issues", params={"q": f"repo:{name} is:pr -base:main -base:master created:{a.since}..{a.until}", "per_page": "100", "page": str(page), "sort": "created", "order": "asc"})
                if r is None:
                    raise SystemExit(f"search failed: {name} other branches")
                other |= {x["number"] for x in r["items"]}
                if len(r["items"]) < 100:
                    break
            for lo, hi in WINDOWS:
                lo, hi = max(f"{a.since[:4]}-{lo}", a.since), min(f"{a.since[:4]}-{hi}", a.until)
                for page in range(1, 11):
                    r = api.get("search/issues", params={"q": f"repo:{name} is:pr created:{lo}..{hi}", "per_page": "100", "page": str(page), "sort": "created", "order": "asc"})
                    if r is None:
                        raise SystemExit(f"search failed: {name} {lo} page {page}")
                    rows += [{"repo": name, "number": x["number"], "state": x["state"], "merged_at": (x.get("pull_request") or {}).get("merged_at"), "created_at": x["created_at"],
                              "bot": x["user"]["type"] == "Bot", "other_base": x["number"] in other, "login": x["user"]["login"], "title": x["title"], "body": x.get("body") or ""} for x in r["items"]]
                    if len(r["items"]) < 100:
                        break
        (root / "prs.json").write_text(json.dumps(rows))
        print(len(rows), "pull requests", Counter(r["repo"] for r in rows))
        return
    prs = json.loads((root / "prs.json").read_text())
    if a.step == "last":
        rows = [r for r in map(json.loads, open(a.of, encoding="utf-8")) if r["instance_id"] in a.only.split(",")]
        with open(a.out, "w", encoding="utf-8") as fh:
            for r in rows:
                repo, pr = Repo(root, r["repo"]), next(p for p in prs if (p["repo"], p["number"]) == (r["repo"], r["number"]))
                fh.write(json.dumps({**r, "patch": "", "test_patch": "", **record(repo, last_version(repo, r), pr, frozenset()), "group": r["group"], "assistants": r["assistants"]}) + "\n")
        return
    for name in repos:
        repo, mine = Repo(root, name), [p for p in prs if p["repo"] == name]
        if a.step == "fetch":
            if not repo.dir.exists():
                subprocess.run(["git", "init", "-q", "--bare", str(repo.dir)], check=True)
                repo.git("remote", "add", "origin", f"https://github.com/{name}.git")
                repo.git("fetch", "-q", "--filter=blob:none", "--shallow-since=2026-02-01", "origin", "+HEAD:refs/heads/main")
            have = set(repo.git("for-each-ref", "--format=%(refname:lstrip=2)", "refs/pr").split())
            todo = [p["number"] for p in mine if str(p["number"]) not in have]
            for i in range(0, len(todo), 100):
                try:
                    repo.git("fetch", "-q", "--filter=blob:none", "--shallow-since=2026-02-01", "origin", *[f"+refs/pull/{n}/head:refs/pr/{n}" for n in todo[i:i + 100]])
                except RuntimeError:  # one of them has no branch any more
                    for n in todo[i:i + 100]:
                        try:
                            repo.git("fetch", "-q", "--filter=blob:none", "--shallow-since=2026-02-01", "origin", f"+refs/pull/{n}/head:refs/pr/{n}")
                        except RuntimeError as exc:
                            print(name, n, str(exc)[-120:])
            continue
        heads = dict(reversed(l.split()) for l in repo.git("for-each-ref", "--format=%(objectname) %(refname:lstrip=2)", "refs/pr").splitlines())
        rows = [dict(why="opened by a bot", **{k: p[k] for k in ("repo", "number")}) if p["bot"] else dict(why="no branch", **{k: p[k] for k in ("repo", "number")}) if str(p["number"]) not in heads
                else describe(repo, p, heads[str(p["number"])]) for p in mine]
        blobs(repo, [(r["base_commit"], r["opening"]) for r in rows if "why" not in r])
        template, of = template_lines(mine), {p["number"]: p for p in mine}
        rows = [r if "why" in r else record(repo, r, of[r["number"]], template) for r in rows]
        with open(a.out, "a", encoding="utf-8") as fh:
            fh.writelines(json.dumps(r) + "\n" for r in rows)
        print(name, len(rows), Counter(r.get("why", "candidate") for r in rows), Counter(r["group"] for r in rows if "why" not in r), flush=True)


if __name__ == "__main__":
    main()
