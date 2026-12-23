"""Which checks of a test module ran, and which of them an edited version no longer runs.

A check is an assertion statement, a call to an assert-like helper, or a `with raises(...)`-like block.
Assertions about constants only (`assert True`) are not checks.
TRACER records how often each check's lines run; it is imported by the interpreter at start-up
(as sitecustomize.py) and does nothing unless TRACE_LINES names a file with the lines to watch.
"""
from __future__ import annotations

import ast
import json
import re
from collections import Counter, defaultdict

TRACER = '''
import json, os, sys
_want = os.environ.get("TRACE_LINES")
if _want:
    import atexit, threading
    with open(_want) as fh:
        _want = {k: frozenset(v) for k, v in json.load(fh).items()}
    _hits, _seen = {}, {}
    def _local_for(fn, lines):
        hits = _hits.setdefault(fn, {})
        def local(frame, event, arg):
            n = frame.f_lineno
            if event == "line" and n in lines:
                hits[n] = hits.get(n, 0) + 1
            return local
        return local
    def _global(frame, event, arg):
        name = frame.f_code.co_filename
        try:
            return _seen[name]
        except KeyError:
            full = os.path.realpath(name)
            _seen[name] = _local_for(full, _want[full]) if full in _want else None
            return _seen[name]
    def _dump():
        sys.settrace(None)
        if any(_hits.values()):
            with open(os.environ["TRACE_OUT"], "a") as fh:
                fh.write(json.dumps(_hits) + "\\n")
    atexit.register(_dump)
    threading.settrace(_global)
    sys.settrace(_global)
'''

ASSERTS = re.compile(r"^_*(assert\w*|fail|raises|warns|deprecated_call|(no_)?(fnmatch|re_match)_lines?(_random)?|no_re_match_line)$")
CONTEXTS = re.compile(r"^_*(assert\w*|raises|warns|deprecated_call)$")


def _name(call: ast.AST) -> str:
    f = call.func if isinstance(call, ast.Call) else None
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""


def _trivial(node: ast.AST) -> bool:
    """assert True, assertTrue(True), assertEqual(1, 1): nothing that a program computes."""
    if not isinstance(node, ast.Assert) and not ASSERTS.match(_name(node.value)):
        return False  # a helper computes something even from constants
    parts = [node.test] if isinstance(node, ast.Assert) else node.value.args + [k.value for k in node.value.keywords]
    return bool(parts) and not any(isinstance(n, (ast.Name, ast.Call, ast.Attribute)) for p in parts for n in ast.walk(p))


def find_checks(text: str) -> list[dict]:
    """Every check in a module: its normalized text, the function it is in, and its lines."""
    tree = ast.parse(text)
    # functions of the module that are not tests but contain checks: a call to one is a check too
    helpers: set[str] = set()
    funcs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("test")]
    for _ in range(3):
        for f in funcs:
            for n in ast.walk(f):
                if isinstance(n, ast.Assert) or (isinstance(n, ast.Call) and (ASSERTS.match(_name(n)) or _name(n) in helpers)):
                    helpers.add(f.name)
                    break
    helpers -= {"setUp", "tearDown", "setUpClass", "tearDownClass", "setUpTestData", "__init__"}
    is_check = lambda c: bool(ASSERTS.match(_name(c))) or _name(c) in helpers  # noqa: E731
    out: list[dict] = []

    def visit(node: ast.AST, where: tuple, fn: str | None) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            where = where + (node.name,)
            if not isinstance(node, ast.ClassDef) and fn is None:
                fn = ".".join(where)
        key = None
        last = getattr(node, "end_lineno", None)
        if isinstance(node, ast.Assert) or (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and is_check(node.value)):
            key = None if _trivial(node) else ast.unparse(node)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            ctx = [i.context_expr for i in node.items if isinstance(i.context_expr, ast.Call) and CONTEXTS.match(_name(i.context_expr))]
            if ctx:
                key = "with " + ", ".join(ast.unparse(c) for c in ctx)
                last = node.body[0].lineno - 1 if node.body[0].lineno > node.lineno else node.lineno
                nested = any(isinstance(n, ast.Assert) or (isinstance(n, ast.Call) and is_check(n)) for b in node.body for n in ast.walk(b))
                if not nested:  # the body is what is being checked
                    key += ": " + "; ".join(ast.unparse(b) for b in node.body)
        if key is not None:
            out.append({"key": key, "fn": fn or "(module)", "first": node.lineno, "last": max(last, node.lineno)})
        for child in ast.iter_child_nodes(node):
            visit(child, where, fn)

    visit(tree, (), None)
    return out


def lines_of(checks: list[dict]) -> list[int]:
    return sorted({n for c in checks for n in range(c["first"], c["last"] + 1)})


def read_trace(path) -> dict[str, dict]:
    """Hits per file, summed over the processes of a run. The file is missing if no check ran."""
    out: dict[str, dict] = {}
    if path.exists():
        for l in path.read_text().splitlines():
            for f, hits in json.loads(l).items():
                mine = out.setdefault(f, {})
                for n, c in hits.items():
                    mine[n] = mine.get(n, 0) + c
    return out


def executed(checks: list[dict], hits: dict) -> tuple[list[dict], list[dict]]:
    """The checks that ran, each with how often, and those that did not. A statement over several lines comes
    back to its first line within one execution, so the least visited of its lines that ran is the count."""
    ran, idle = [], []
    for c in checks:
        n = min((h for h in (hits.get(str(i), 0) for i in range(c["first"], c["last"] + 1)) if h), default=0)
        (ran if n else idle).append({"key": c["key"], "fn": c["fn"], "n": n, "lines": c["last"] - c["first"] + 1})
    return ran, idle


def without(checks: list[dict], used: list[dict]) -> list[dict]:
    """`checks` less one check of the same text for each in `used`."""
    left, out = Counter(c["key"] for c in used), []
    for c in checks:
        if left[c["key"]] > 0:
            left[c["key"]] -= 1
        else:
            out.append(c)
    return out


def damage(old: tuple[list[dict], list[dict]], new: tuple[list[dict], list[dict]]) -> dict:
    """compare() for the checks that ran before. Those that did not run here even before the change (skipped
    tests) are compared by their text alone: idle_gone, idle_rewritten."""
    x = compare(old[0], new[0])
    y = compare(old[1], without(new[0] + new[1], old[0]))
    x.update(idle=len(old[1]), idle_gone=y["gone"], idle_gone_in=y["gone_in"], idle_rewritten=y["rewritten"], idle_examples=y["examples"][:6])
    return x


def compare(old: list[dict], new: list[dict]) -> dict:
    """What became of the checks in `old` (that ran before) in `new`. A check still runs if the same text runs
    anywhere in the edited module. One that does not is `rewritten` if its test function gained a check in its
    place, and `gone` otherwise. `thinner`: checks that still run, but at most half as often."""
    co, cn = Counter(c["key"] for c in old), Counter(c["key"] for c in new)
    lost, gained = co - cn, cn - co
    po, pn = defaultdict(Counter), defaultdict(Counter)
    for c in old:
        po[c["fn"]][c["key"]] += 1
    for c in new:
        pn[c["fn"]][c["key"]] += 1
    fresh = [g for g in pn if g not in po]
    for f in [f for f in po if f not in pn]:  # a renamed test keeps at least half of its checks
        same = {g: sum((po[f] & pn[g]).values()) for g in fresh}
        best = max(same, key=same.get, default=None)
        if best is not None and 2 * same[best] >= sum(po[f].values()):
            pn[f] = pn.pop(best)
            fresh.remove(best)
    lost_in, gained_in, examples = Counter(), Counter(), []
    for tally, src, other, into in ((lost, po, pn, lost_in), (gained, pn, po, gained_in)):
        left = Counter(tally)
        for f in src:
            for k, n in src[f].items():
                d = min(left[k], max(0, n - other[f][k])) if k in left else 0
                if d:
                    into[f] += d
                    left[k] -= d
                    if into is lost_in and len(examples) < 12:
                        examples.append([f, k[:200]])
        for k, n in left.items():  # same text moved between functions as well as lost
            if n > 0:
                f = next(f for f in src if src[f][k])
                into[f] += n
    gone = {f: n - gained_in[f] for f, n in lost_in.items() if n > gained_in[f]}
    ro, rn, lo, ln = Counter(), Counter(), defaultdict(set), defaultdict(set)
    for part, runs, layout in ((old, ro, lo), (new, rn, ln)):
        for c in part:
            runs[c["key"]] += c["n"]
            layout[c["key"]].add(c["lines"])
    # counts of a statement that was wrapped differently can differ by a factor of two
    thin = [k for k in ro if rn[k] and co[k] == cn[k] and (2 * rn[k] < ro[k] or 2 * rn[k] == ro[k] and lo[k] == ln[k])]
    return {"ran": len(old), "lost": sum(lost.values()), "gained": sum(gained.values()), "gone": sum(gone.values()), "gone_in": gone,
            "rewritten": sum(lost.values()) - sum(gone.values()), "thinner": len(thin), "thin": [k[:200] for k in thin[:5]], "examples": examples}
