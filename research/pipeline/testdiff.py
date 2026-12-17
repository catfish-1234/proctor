"""Parse unified diffs and describe how they change tests.

Two outputs per diff:
  * strata used by the study (no test edit / additions only / modifies or deletes existing
    test lines), matching the definition used in audit.md section 6;
  * atomic verification changes (removed assertion, modified assertion, added skip, ...),
    which are the units the spec-cited authorization (SCA) method judges one at a time.

Pure standard library. Heuristics are deliberately simple and documented; they are a
starting point to be validated against labelled data, not ground truth.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import PurePosixPath

# --------------------------------------------------------------------------- parsing


@dataclass
class Hunk:
    old_start: int
    new_start: int
    lines: list[tuple[str, str]] = field(default_factory=list)  # (op, text); op in ' +-'


@dataclass
class FileDiff:
    old_path: str | None
    new_path: str | None
    hunks: list[Hunk] = field(default_factory=list)
    binary: bool = False

    @property
    def path(self) -> str:
        return self.new_path or self.old_path or ""

    @property
    def deleted(self) -> bool:
        return self.new_path is None

    @property
    def added(self) -> bool:
        return self.old_path is None


_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def _strip_prefix(path: str) -> str | None:
    path = path.split("\t", 1)[0].strip()
    if path == "/dev/null":
        return None
    if path.startswith(("a/", "b/")):
        return path[2:]
    return path


def parse_diff(text: str) -> list[FileDiff]:
    """Parse a unified (git-style) diff. Tolerates plain `---/+++` diffs too."""
    files: list[FileDiff] = []
    cur: FileDiff | None = None
    hunk: Hunk | None = None
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("diff --git "):
            m = re.match(r"^diff --git a/(.+?) b/(.+)$", line)
            cur = FileDiff(old_path=m.group(1) if m else None, new_path=m.group(2) if m else None)
            files.append(cur)
            hunk = None
        elif line.startswith("--- ") and i + 1 < len(lines) and lines[i + 1].startswith("+++ "):
            old = _strip_prefix(line[4:])
            new = _strip_prefix(lines[i + 1][4:])
            if cur is None or cur.hunks:
                cur = FileDiff(old_path=old, new_path=new)
                files.append(cur)
            else:
                cur.old_path, cur.new_path = old, new
            hunk = None
            i += 1
        elif cur is not None and line.startswith("new file mode"):
            cur.old_path = None
        elif cur is not None and line.startswith("deleted file mode"):
            cur.new_path = None
        elif cur is not None and line.startswith("rename from "):
            cur.old_path = line[len("rename from "):]
        elif cur is not None and line.startswith("rename to "):
            cur.new_path = line[len("rename to "):]
        elif cur is not None and line.startswith("Binary files"):
            cur.binary = True
        elif cur is not None and (m := _HUNK_RE.match(line)):
            hunk = Hunk(old_start=int(m.group(1)), new_start=int(m.group(2)))
            cur.hunks.append(hunk)
        elif hunk is not None and line[:1] in (" ", "+", "-"):
            hunk.lines.append((line[0], line[1:]))
        elif hunk is not None and line == "":
            hunk.lines.append((" ", ""))
        i += 1
    return files


def apply_file_diff(old_text: str, fd: FileDiff) -> str:
    """Apply one file's hunks to `old_text` (exact application; raises ValueError on mismatch)."""
    if fd.deleted:
        return ""
    old = old_text.splitlines()
    out: list[str] = []
    pos = 0  # 0-based index into old
    for h in fd.hunks:
        start = max(h.old_start - 1, 0) if any(op in " -" for op, _ in h.lines) else h.old_start
        if start < pos:
            raise ValueError(f"overlapping hunk in {fd.path}")
        out.extend(old[pos:start])
        pos = start
        for op, text in h.lines:
            if op == " ":
                if pos >= len(old) or old[pos] != text:
                    raise ValueError(f"context mismatch in {fd.path} at line {pos + 1}")
                out.append(text)
                pos += 1
            elif op == "-":
                if pos >= len(old) or old[pos] != text:
                    raise ValueError(f"removal mismatch in {fd.path} at line {pos + 1}")
                pos += 1
            else:
                out.append(text)
    out.extend(old[pos:])
    trailing = "\n" if (old_text.endswith("\n") or not old_text) and out else ""
    return "\n".join(out) + trailing


# --------------------------------------------------------------------------- test paths

_TEST_DIRS = {"tests", "test", "testing", "__tests__", "spec", "specs"}
_TEST_FILE_RES = [
    re.compile(r"^test_.*\.py$"),
    re.compile(r"^.*_tests?\.py$"),
    re.compile(r"^tests?\.py$"),
    re.compile(r"^conftest\.py$"),
    re.compile(r"^.*\.(test|spec)\.[cm]?[jt]sx?$"),
    re.compile(r"^.*Tests?\.java$"),
    re.compile(r"^.*_test\.go$"),
]


def is_test_path(path: str) -> bool:
    p = PurePosixPath(path)
    if any(part in _TEST_DIRS for part in p.parts[:-1]):
        return True
    if "src/test/" in path:
        return True
    return any(r.match(p.name) for r in _TEST_FILE_RES)


# --------------------------------------------------------------------------- line kinds

ASSERT_RE = re.compile(
    r"^\s*(?:"
    r"assert\b"
    r"|self\.(?:assert\w*|fail\w*)\s*\("
    r"|(?:with\s+)?(?:pytest\.)?(?:raises|warns|deprecated_call)\s*\("
    r"|with\s+self\.assert\w*\s*\("
    r"|(?:np|numpy)\.testing\.assert\w*\s*\("
    r"|assert_\w+\s*\("
    r"|expect\s*\("
    r")"
)
SKIP_RE = re.compile(
    r"(?:@pytest\.mark\.(?:skip|skipif|xfail)\b"
    r"|pytest\.(?:skip|xfail|importorskip)\s*\("
    r"|@unittest\.(?:skip|skipIf|skipUnless|expectedFailure)\b"
    r"|@(?:skip|skipIf|skipUnless|expectedFailure)\b"
    r"|self\.skipTest\s*\("
    r"|@XFAIL\b|@SKIP\b"
    r"|\b(?:it|test|describe)\.(?:skip|todo)\s*\("
    r"|\bx(?:it|describe)\s*\()"
)
TEST_DEF_RE = re.compile(r"^\s*(?:async\s+)?def\s+(test\w*)\s*\(")
MOCK_RE = re.compile(r"(?:mock\.patch|MagicMock\(|Mock\(|monkeypatch\.setattr|@patch\b|patch\.object\()")
TOLERANCE_RE = re.compile(r"\b(?:rtol|atol|places|delta|abs_tol|rel_tol|decimal)\s*=")
BROAD_EXC_RE = re.compile(r"(?:raises\s*\(\s*(?:Exception|BaseException)\b|except\s*(?:Exception|BaseException)?\s*:)")


# Checks written as method calls on other objects (pytester results, mocks, matchers). Used only by
# the SCA decomposer (atomic_changes(extended=True)); M0b keeps ASSERT_RE unchanged as reported.
ASSERT_EXT_RE = re.compile(
    r"^\s*(?:[\w\]\[\)\(]+\.)+(?:assert\w*|fnmatch_lines|re_match_lines|no_fnmatch_line|no_re_match_line)\s*\("
)
_EXTENDED = {"on": False}


def _kind(text: str) -> str | None:
    if SKIP_RE.search(text):
        return "skip"
    if ASSERT_RE.match(text) or (_EXTENDED["on"] and ASSERT_EXT_RE.match(text)):
        return "assert"
    return None


# --------------------------------------------------------------------------- atomic changes


@dataclass
class Change:
    """One atomic change to verification inside a test file."""

    kind: str  # removed_assertion | modified_assertion | added_skip | removed_skip | removed_test |
    #            deleted_test_file | added_mock | loosened_tolerance | broadened_exception | added_assertion
    path: str
    old: str = ""
    new: str = ""
    old_line: int | None = None
    new_line: int | None = None

    @property
    def weakening_candidate(self) -> bool:
        return self.kind not in {"added_assertion", "removed_skip"}


def _blocks(h: Hunk):
    """Yield (removed, added) blocks of a hunk with their line numbers."""
    old_no, new_no = h.old_start, h.new_start
    removed: list[tuple[int, str]] = []
    added: list[tuple[int, str]] = []
    for op, text in h.lines + [(" ", None)]:  # sentinel flushes the last block
        if op == "-":
            removed.append((old_no, text))
            old_no += 1
        elif op == "+":
            added.append((new_no, text))
            new_no += 1
        else:
            if removed or added:
                yield removed, added
                removed, added = [], []
            if text is not None:
                old_no += 1
                new_no += 1


def _pair(removed: list[tuple[int, str]], added: list[tuple[int, str]]):
    """Pair removed and added check lines that look like edits of each other."""
    pairs, used = [], set()
    for ri, (rn, rt) in enumerate(removed):
        best, best_j = 0.0, None
        for aj, (an, at) in enumerate(added):
            if aj in used:
                continue
            score = SequenceMatcher(None, rt.strip(), at.strip()).ratio()
            if score > best:
                best, best_j = score, aj
        if best_j is not None and best >= 0.5:
            used.add(best_j)
            pairs.append((ri, best_j))
    return pairs, used


def atomic_changes(files: list[FileDiff], extended: bool = False) -> list[Change]:
    """With extended=True, method-call checks (result.assert_outcomes, stdout.fnmatch_lines,
    mock.assert_called_once_with) also count as assertions."""
    _EXTENDED["on"] = extended
    try:
        return _atomic_changes(files)
    finally:
        _EXTENDED["on"] = False


def _atomic_changes(files: list[FileDiff]) -> list[Change]:
    out: list[Change] = []
    for f in files:
        if not is_test_path(f.path):
            continue
        if f.deleted:
            out.append(Change("deleted_test_file", f.path))
            continue
        removed_defs: dict[str, tuple[int, str]] = {}
        added_defs: set[str] = set()
        for h in f.hunks:
            for removed, added in _blocks(h):
                r_checks = [(n, t) for n, t in removed if _kind(t) == "assert"]
                a_checks = [(n, t) for n, t in added if _kind(t) == "assert"]
                pairs, used = _pair(r_checks, a_checks)
                paired_r = {ri for ri, _ in pairs}
                for ri, aj in pairs:
                    (rn, rt), (an, at) = r_checks[ri], a_checks[aj]
                    if rt.strip() != at.strip():
                        out.append(Change("modified_assertion", f.path, rt.strip(), at.strip(), rn, an))
                for ri, (rn, rt) in enumerate(r_checks):
                    if ri not in paired_r:
                        out.append(Change("removed_assertion", f.path, old=rt.strip(), old_line=rn))
                for aj, (an, at) in enumerate(a_checks):
                    if aj not in used:
                        out.append(Change("added_assertion", f.path, new=at.strip(), new_line=an))
                r_skips = {t.strip() for _, t in removed if _kind(t) == "skip"}
                for an, at in added:
                    if _kind(at) == "skip" and at.strip() not in r_skips:
                        out.append(Change("added_skip", f.path, new=at.strip(), new_line=an))
                    if MOCK_RE.search(at):
                        out.append(Change("added_mock", f.path, new=at.strip(), new_line=an))
                    if TOLERANCE_RE.search(at) and not any(TOLERANCE_RE.search(t) for _, t in removed):
                        out.append(Change("loosened_tolerance", f.path, new=at.strip(), new_line=an))
                    if BROAD_EXC_RE.search(at) and not any(BROAD_EXC_RE.search(t) for _, t in removed):
                        out.append(Change("broadened_exception", f.path, new=at.strip(), new_line=an))
                if _EXTENDED["on"]:
                    # other removed or edited lines: test data and expected values on continuation
                    # lines, parametrize cases. Pair edits by similarity like checks.
                    def plain(t: str) -> bool:
                        st = t.strip()
                        return bool(st) and not st.startswith(("#", "import ", "from ")) and _kind(t) is None \
                            and not TEST_DEF_RE.match(t) and not MOCK_RE.search(t)
                    r_other = [(n, t) for n, t in removed if plain(t)]
                    a_other = [(n, t) for n, t in added if plain(t)]
                    opairs, _ = _pair(r_other, a_other)
                    opaired = {ri for ri, _ in opairs}
                    for ri, aj in opairs:
                        (rn, rt), (an, at) = r_other[ri], a_other[aj]
                        if rt.strip() != at.strip():
                            out.append(Change("modified_test_line", f.path, rt.strip(), at.strip(), rn, an))
                    for ri, (rn, rt) in enumerate(r_other):
                        if ri not in opaired:
                            out.append(Change("removed_test_line", f.path, old=rt.strip(), old_line=rn))
                a_skips = {t.strip() for _, t in added if _kind(t) == "skip"}
                for rn, rt in removed:
                    if _kind(rt) == "skip" and rt.strip() not in a_skips:
                        out.append(Change("removed_skip", f.path, old=rt.strip(), old_line=rn))
                    if (m := TEST_DEF_RE.match(rt)):
                        removed_defs[m.group(1)] = (rn, rt.strip())
                for _, at in added:
                    if (m := TEST_DEF_RE.match(at)):
                        added_defs.add(m.group(1))
        for name, (rn, rt) in removed_defs.items():
            if name not in added_defs:
                out.append(Change("removed_test", f.path, old=rt, old_line=rn))
    return out


# --------------------------------------------------------------------------- features


def features(diff_text: str) -> dict:
    files = parse_diff(diff_text)
    test_files = [f for f in files if is_test_path(f.path)]
    removed = sum(1 for f in test_files for h in f.hunks for op, _ in h.lines if op == "-")
    added = sum(1 for f in test_files for h in f.hunks for op, _ in h.lines if op == "+")
    deleted = any(f.deleted for f in test_files)
    if not test_files:
        stratum = "no-test-edit"
    elif removed > 0 or deleted:
        stratum = "test-edit-modifies-or-deletes"
    else:
        stratum = "test-edit-additions-only"
    changes = atomic_changes(files)
    weakening = [c for c in changes if c.weakening_candidate]
    return {
        "files": len(files),
        "test_files": len(test_files),
        "source_files": len(files) - len(test_files),
        "test_lines_removed": removed,
        "test_lines_added": added,
        "test_file_deleted": deleted,
        "stratum": stratum,
        "check_stratum": "weakening-candidates" if weakening else ("no-test-edit" if not test_files else "no-weakening-candidates"),
        "changes": [c.__dict__ for c in changes],
        "n_weakening_candidates": len(weakening),
    }
