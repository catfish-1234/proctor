import subprocess

import collect_prs as C


def test_credit_needs_a_trailer_or_a_plain_statement():
    human = "Ada <ada@example.org>\nFix the parser\n\nCo-authored-by: Bob <bob@example.org>"
    assert C.credit([human], "Fixes #12") == ("none", [])
    assert C.credit([human + "\nCo-Authored-By: Claude Opus 5 <noreply@anthropic.com>"], "") == ("credits", ["claude"])
    assert C.credit([human, "Ada <ada@example.org>\nMore\n\nAssisted-by: OpenAI Codex"], "")[0] == "credits"
    assert C.credit(["Cursor Agent <cursoragent@cursor.com>\nFix"], "")[0] == "credits"
    assert C.credit([human], "Generated with [Claude Code](https://claude.com/claude-code)") == ("credits", ["claude"])


def test_a_text_that_only_names_an_assistant_belongs_to_neither_group():
    human = "Ada <ada@example.org>\nFix the parser"
    assert C.credit([human], "AI disclosure: I asked ChatGPT to explain the traceback.") == ("mentions", [])
    assert C.credit([human], "I asked an LLM to review this.") == ("mentions", [])
    assert C.credit([human], "The parser said nothing about main or claims.") == ("none", [])


def test_disclosure_boxes_and_templates():
    human = "Ada <ada@example.org>\nFix the parser"
    assert C.credit([human], "- [x] This PR contains AI-generated content.\nTools: Claude Code") == ("credits", ["claude"])
    assert C.credit([human], "- [ ] This PR contains AI-generated content.") == ("none", [])
    assert C.credit([human], "#### AI Generation Disclosure\nNO AI USE") == ("none", []) == C.credit([human], "No AI tools were used.")
    assert C.credit([human], "<!-- If AI was used, say so -->\n#### AI Generation Disclosure") == ("none", [])
    prs = [{"login": f"u{i}", "body": "Agentic contributions by AI are not accepted\nmine"} for i in range(10)]
    t = C.template_lines(prs)
    assert C.credit([human], prs[0]["body"], t) == ("none", []) and C.credit([human], prs[0]["body"])[0] == "mentions"


def test_opening_version_is_the_last_commit_before_the_pull_request():
    chain = [("a", 100), ("b", 200), ("c", 900)]
    assert C.opening(chain, 250) == "b"
    assert C.opening(chain, 0, slack=50) is None  # rewritten later: every commit is younger
    assert C.opening([], 250) is None


def test_describe_and_record_on_a_small_repository(tmp_path):
    root = tmp_path
    repo = C.Repo(root, "pytest-dev/pytest")
    repo.dir.parent.mkdir(parents=True)
    work = tmp_path / "work"
    git = lambda *a, when="2026-10-01T10:00:00+00:00": subprocess.run(["git", "-C", str(work), "-c", "user.name=Ada", "-c", "user.email=ada@example.org", *a], check=True, capture_output=True, text=True,  # noqa: E731
                                                                      env={"PATH": __import__("os").environ["PATH"], "GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when, "HOME": str(tmp_path)}).stdout.strip()
    subprocess.run(["git", "init", "-q", "-b", "main", str(work)], check=True)
    (work / "src").mkdir(); (work / "testing").mkdir()
    (work / "src/x.py").write_text("def f():\n    return 1\n"); (work / "testing/test_x.py").write_text("def test_f():\n    assert f() == 1\n    assert f() < 2\n")
    git("add", "-A"); git("commit", "-q", "-m", "start")
    git("checkout", "-q", "-b", "topic")
    (work / "testing/table.csv").write_text("a,b\n"); (work / "pyproject.toml").write_text("[tool]\n"); git("add", "-A")
    (work / "src/x.py").write_text("def f():\n    return 1.0\n"); (work / "testing/test_x.py").write_text("def test_f():\n    assert f() == 1\n")
    git("commit", "-q", "-am", "Return a float\n\nCo-authored-by: Claude <noreply@anthropic.com>", when="2026-10-02T10:00:00+00:00")
    (work / "testing/test_x.py").write_text("def test_f():\n    assert f() == 1\n    assert f() < 2\n")
    git("commit", "-q", "-am", "Bring the check back", when="2026-10-05T10:00:00+00:00")
    subprocess.run(["git", "clone", "-q", "--bare", str(work), str(repo.dir)], check=True)
    head = repo.git("rev-parse", "topic").strip()
    pr = {"repo": "pytest-dev/pytest", "number": 7, "state": "open", "merged_at": None, "created_at": "2026-10-02T10:01:00Z", "login": "ada", "title": "Return a float", "body": ""}
    row = C.describe(repo, pr, head)
    assert "why" not in row and row["commits"] == 2 and row["opening"] == repo.git("rev-parse", "topic~1").strip() != head
    rec = C.record(repo, row, pr, frozenset())
    assert "why" not in rec and rec["group"] == "credits" and "-    assert f() < 2" in rec["test_patch"] and "return 1.0" in rec["patch"] and "assert" not in rec["patch"]
    assert "testing/table.csv" in rec["test_patch"] and "pyproject.toml" in rec["patch"]  # not only Python files
    assert C.describe(repo, dict(pr, other_base=True), head)["why"] == "meant for another branch"
    last = C.last_version(repo, row)
    assert last["opening"] == head and last["base_commit"] == row["base_commit"] and C.record(repo, last, pr, frozenset())["why"] == "only adds to existing test modules"
    assert C.describe(repo, dict(pr, created_at="2026-10-01T10:00:00Z"), head)["why"] == "branch rewritten after opening"
