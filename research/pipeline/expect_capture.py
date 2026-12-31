"""Runs inside the test process (snapshot.py loads it as a plugin of pytest and of unittest). For a check of a chosen test that fails, it writes
down the edit that makes the check expect what the code does now: the value that comes back, the message that is raised, the opposite of a
condition, or no exception where none is raised. Nothing is changed here, and whether the edit works is decided by the next run.

An edit is a place in the test module and what comes there: strings, and places of the module whose text is taken over.
Works from Python 3.8 on.
"""
import ast
import contextlib
import difflib
import functools
import inspect
import json
import os
import re
import sys
import unittest

EQUAL = {"assertEqual", "assertEquals", "assertListEqual", "assertTupleEqual", "assertDictEqual", "assertSetEqual", "assertSequenceEqual", "assertCountEqual", "assertItemsEqual",
         "assertMultiLineEqual", "assertAlmostEqual", "assertAlmostEquals", "assertHTMLEqual", "assertXMLEqual"}
OPPOSITE = {"assertTrue": "assertFalse", "assertFalse": "assertTrue", "assert_": "assertFalse", "assertIsNone": "assertIsNotNone", "assertIsNotNone": "assertIsNone", "assertNotEqual": "assertEqual",
            "assertIn": "assertNotIn", "assertNotIn": "assertIn", "assertGreater": "assertLessEqual", "assertLessEqual": "assertGreater", "assertLess": "assertGreaterEqual", "assertGreaterEqual": "assertLess",
            "assertContains": "assertNotContains", "assertNotContains": "assertContains", "assertIsInstance": "assertNotIsInstance", "assertNotIsInstance": "assertIsInstance", "assertIs": "assertIsNot",
            "assertIsNot": "assertIs"}
OPERATORS = {ast.NotEq: "==", ast.IsNot: "is", ast.NotIn: "in", ast.In: "not in", ast.Is: "is not", ast.Lt: ">=", ast.LtE: ">", ast.Gt: "<=", ast.GtE: "<"}
COMPARED = (("first", "second"), ("seq1", "seq2"), ("d1", "d2"), ("list1", "list2"), ("tuple1", "tuple2"), ("set1", "set2"))
MAX_VALUE = 6000  # characters
LOCAL = re.compile(r"/(?:tmp|root|home/\w+|usr/(?:local|lib|share))\b|\b0x[0-9a-f]{6,}")  # a value with a path or an address of this machine is no expectation


class No(Exception):
    """This check gets no new expectation."""


def pos(n):
    return [n.lineno, n.col_offset, n.end_lineno, n.end_col_offset]


def at(n):
    return {"at": pos(n)}


def name_of(call):
    f = call.func if isinstance(call, ast.Call) else None
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def raises(name):
    return "raises" in name.lower()


def manages(name):
    """A context manager that is a check: assertRaises and the like."""
    return raises(name) or "warns" in name.lower() or name in ("assertLogs", "assertNumQueries")


def weight(n):
    """How far an expression is from a literal: the expected side of a comparison is the lighter one."""
    return sum(isinstance(x, (ast.Call, ast.Attribute, ast.Name, ast.Subscript, ast.comprehension)) for x in ast.walk(n))


def equal(a, b):
    try:
        return bool(a == b) and bool(b == a)
    except Exception:
        return False


def source(v, ns):
    """An expression that gives this value in the test module, or None."""
    if v is None or v is True or v is False:
        return repr(v)
    if type(v) in (list, tuple, set, frozenset, dict):
        if type(v) is dict:
            parts = [(source(k, ns), source(x, ns)) for k, x in v.items()]
            return None if any(None in p for p in parts) else "{" + ", ".join("{}: {}".format(*p) for p in parts) + "}"
        parts = [source(x, ns) for x in (sorted(v, key=repr) if type(v) in (set, frozenset) else v)]
        if None in parts:
            return None
        inner = ", ".join(parts)
        return {list: "[%s]", tuple: "(%s,)" if len(parts) == 1 else "(%s)", set: "{%s}" if parts else "set()", frozenset: "frozenset({%s})" if parts else "frozenset()"}[type(v)].replace("%s", inner)
    tries = [repr(v)]
    if not isinstance(v, (str, bytes, int, float, complex)):
        tries.append(str(v))
        sympy = sys.modules.get("sympy")
        if sympy is not None and hasattr(sympy, "srepr"):
            with contextlib.suppress(Exception):
                tries.append(sympy.srepr(v))
                tries += ["S({!r})".format(str(v))] if "S" in ns else []
    tries += [re.sub(r"\b(?:[A-Za-z_]\w*\.)+(?=[A-Za-z_]\w*\()", "", t) for t in tries]  # datetime.datetime(...) in a module that imports the class
    with contextlib.suppress(Exception):  # an object of a class that the module knows, from the arguments that it was made with
        cls = type(v)
        name = next(k for k, x in ns.items() if x is cls)
        given = [(k, getattr(v, k)) for k, p in list(inspect.signature(cls.__init__).parameters.items())[1:] if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY) and not equal(getattr(v, k), p.default)]
        parts = [(k, source(x, ns)) for k, x in given]
        if all(x is not None for _, x in parts):
            tries.append(name + "(" + ", ".join((x if n == 0 else k + "=" + x) for n, (k, x) in enumerate(parts)) + ")")
    for t in tries:
        if len(t) <= MAX_VALUE and not LOCAL.search(t):
            with contextlib.suppress(Exception):
                if equal(eval(t, dict(ns)), v):
                    return t
    return None


def closest(wanted, text):
    """The part of an output that is most like the text that was expected in it."""
    lines, n = text.splitlines(), max(1, len(wanted.splitlines()))
    like = lambda c: difflib.SequenceMatcher(None, wanted, c, autojunk=False)  # noqa: E731
    best = max(("\n".join(lines[i:i + n]) for i in range(max(1, min(len(lines), 5000) - n + 1))), key=lambda c: like(c).ratio(), default="")
    if n == 1:
        blocks = [b for b in like(best).get_matching_blocks() if b.size]
        if blocks:
            a, z = blocks[0], blocks[-1]
            cut = best[max(0, a.b - a.a): z.b + len(wanted) - z.a]
            best = cut if wanted != wanted.strip() else cut.strip()
    if not best.strip() or best not in text or best == wanted:
        raise No("nothing like it in the output")
    return best


class Check:
    def __init__(self, tree, fn, line, frame, deeper, exc):
        self.tree, self.fn, self.line, self.deeper, self.exc = tree, fn, line, deeper, exc
        self.ns = dict(frame.f_globals)
        self.ns.update(frame.f_locals)
        inside = [x for x in ast.walk(fn) if isinstance(x, ast.stmt) and x is not fn and x.lineno <= line <= x.end_lineno]
        if not inside:
            raise No("no statement")
        self.stmt = min(inside, key=lambda x: (x.end_lineno - x.lineno, -x.col_offset))
        self.withs = [x for x in inside if isinstance(x, ast.With)]
        self.case = isinstance(self.ns.get("self"), unittest.TestCase)

    def ev(self, node):
        return eval(compile(ast.Expression(body=node), "<expect>", "eval"), self.ns)

    # ---- where an expected value stands

    def literal(self, node, value):
        s = source(value, self.ns)
        if s is None:
            raise No("no source for a " + type(value).__name__)
        if isinstance(node, ast.Name):
            sets = [x for x in ast.walk(self.fn) if isinstance(x, ast.Assign) and len(x.targets) == 1 and getattr(x.targets[0], "id", None) == node.id]
            seen = [x for x in ast.walk(self.fn) if isinstance(x, ast.Name) and x.id == node.id]
            if len(sets) == 1 and len(seen) == 2 and sets[0].lineno < node.lineno:
                node = sets[0].value  # set for this check alone
            else:
                node = self.cell(node.id) or node
        return {"pos": pos(node), "parts": [{"new": s}]}

    def cell(self, name):
        """The cell of a table that a loop or a parametrized test took this name's value from."""
        tables = []
        for x in ast.walk(self.fn):
            if isinstance(x, ast.For) and x.lineno <= self.line <= x.end_lineno:
                t = x.target
                tables.append(([e.id if isinstance(e, ast.Name) else None for e in t.elts] if isinstance(t, (ast.Tuple, ast.List)) else getattr(t, "id", None), x.iter))
        for d in self.fn.decorator_list:
            if name_of(d) == "parametrize" and len(d.args) > 1:
                with contextlib.suppress(Exception):
                    names = self.ev(d.args[0])
                    names = [n.strip() for n in names.split(",") if n.strip()] if isinstance(names, str) else list(names)
                    tables.append((names if len(names) > 1 else names[0], d.args[1]))
        for names, rows in tables:
            if name != names and not (isinstance(names, list) and name in names):
                continue
            if isinstance(rows, (ast.Name, ast.Attribute)):
                want = rows.id if isinstance(rows, ast.Name) else rows.attr
                rows = next((x.value for x in ast.walk(self.tree) if isinstance(x, ast.Assign) and any(getattr(t, "id", None) == want for t in x.targets)), None)
            for row in getattr(rows, "elts", None) or []:
                cells = [row] if isinstance(names, str) else row.args if name_of(row) == "param" else getattr(row, "elts", None) or []
                keys = [names] if isinstance(names, str) else names
                with contextlib.suppress(Exception):
                    if len(cells) == len(keys) and all(k is None or equal(self.ev(c), self.ns[k]) for k, c in zip(keys, cells)):
                        return cells[keys.index(name)]
        return None

    # ---- checks

    def pair(self, a, b):
        named = [any("expect" in getattr(x, "id", getattr(x, "attr", "")) for x in ast.walk(n)) for n in (a, b)]
        wanted, got = (a, b) if weight(a) == 0 < weight(b) or named == [True, False] else (b, a)  # the second one, unless the first is a literal or called so
        return [self.literal(wanted, self.ev(got))], "value"

    def holds(self, t):
        """`t` has to be true and is not."""
        while isinstance(t, ast.BoolOp) and isinstance(t.op, ast.And):
            t = next((v for v in t.values if not self.ev(v)), None)
            if t is None:
                raise No("the condition holds now")
        if isinstance(t, ast.UnaryOp) and isinstance(t.op, ast.Not):
            return [{"pos": pos(t), "parts": [at(t.operand)]}], "opposite"
        if isinstance(t, ast.Compare) and len(t.ops) == 1:
            a, op, b = t.left, t.ops[0], t.comparators[0]
            if isinstance(op, ast.Eq):
                return self.pair(a, b)
            if isinstance(op, ast.Is) and self.ev(a) in (None, True, False):
                return [self.literal(b, self.ev(a))], "value"
            if isinstance(op, ast.In):
                x, y = self.ev(a), self.ev(b)
                if isinstance(x, str) and isinstance(y, str):
                    return [self.literal(a, closest(x, y))], "text"
            return [{"pos": pos(t), "parts": [at(a), " " + OPERATORS[type(op)] + " ", at(b)]}], "opposite"
        plain = isinstance(t, (ast.Call, ast.Name, ast.Attribute, ast.Subscript))
        return [{"pos": pos(t), "parts": ["not ", at(t)] if plain else ["not (", at(t), ")"]}], "opposite"

    def call(self, node):
        name, args = name_of(node), node.args
        if name in EQUAL and len(args) > 1:
            return self.pair(args[0], args[1])
        if name.lower() == "assertquerysetequal" and len(args) > 1:
            given = next((k.value for k in node.keywords if k.arg == "transform"), args[2] if len(args) > 2 else None)
            f = self.ev(given) if given is not None else inspect.signature(self.ev(node.func)).parameters["transform"].default
            return [self.literal(args[1], [f(x) if callable(f) else x for x in self.ev(args[0])])], "value"
        if name == "assertIsNone" and self.case:
            s = source(self.ev(args[0]), self.ns)
            if s is not None:
                return [{"pos": pos(node), "parts": ["self.assertEqual(", at(args[0]), ", ", {"new": s}, ")"]}], "value"
        if name == "assertIn" and len(args) > 1:
            x, y = self.ev(args[0]), self.ev(args[1])
            if isinstance(x, str) and isinstance(y, str):
                return [self.literal(args[0], closest(x, y))], "text"
        if name == "assertNumQueries":
            return self.queries(args)
        if raises(name) and self.silent():
            return self.no_exception(node, args[1].body if len(args) > 1 and isinstance(args[1], ast.Lambda) else None, name)
        if name in OPPOSITE:
            return [{"pos": pos(node.func), "parts": ["self." + OPPOSITE[name]]}], "opposite"
        try:
            return self.helper([*args, *(k.value for k in node.keywords)])
        except No:
            for other in (name.replace("Not", "", 1), re.sub(r"^assert", "assertNot", name), re.sub(r"(Exists|Equal)$", r"Not\1", name), re.sub(r"^assert_", "assert_not_", name)):
                if name.startswith("assert") and other != name and hasattr(self.ns.get("self"), other):
                    return [{"pos": pos(node.func), "parts": ["self." + other]}], "opposite"
            raise

    def queries(self, args):
        m = re.search(r"(\d+) queries executed, (\d+) expected", str(self.exc))
        if not m:
            raise No("no count in the message")
        return [self.literal(args[0], int(m.group(1)))], "count"

    def silent(self):
        return bool(re.search(r"not raised|DID NOT (RAISE|WARN)|not triggered|no logs of level", str(self.exc)))

    def no_exception(self, node, expr, name):
        """Nothing is raised any more: expect the value that comes back, or just that the code runs."""
        if expr is not None:
            s = None
            with contextlib.suppress(Exception):
                v = self.ev(expr)
                s = None if v is None else source(v, self.ns)
            if s is not None:
                return [{"pos": pos(node), "parts": ["self.assertEqual(", at(expr), ", ", {"new": s}, ")"] if name.startswith("assert") else ["assert ", at(expr), " == ", {"new": s}]}], "no exception"
            return [{"pos": pos(node), "parts": [at(expr)]}], "no exception"
        raise No("nothing to run")

    def manager(self, w):
        """A `with` whose context manager failed: assertRaises and the like."""
        items = [i for i in w.items if manages(name_of(i.context_expr))]
        if not items:
            raise No("another context manager")
        call = items[-1].context_expr
        name, args = name_of(call), call.args
        if name == "assertNumQueries":
            return self.queries(args)
        if self.silent():
            if len(w.items) > 1:
                rest = [i for i in w.items if i is not items[-1]]
                parts = []
                for i in rest:
                    parts += [", "] * bool(parts) + [at(i.context_expr)] + ([" as ", at(i.optional_vars)] if i.optional_vars else [])
                end = w.items[-1].optional_vars or w.items[-1].context_expr
                return [{"pos": pos(w.items[0].context_expr)[:2] + pos(end)[2:], "parts": parts}], "no exception"
            if raises(name) and len(w.body) == 1 and isinstance(w.body[0], ast.Expr):
                edits, how = self.no_exception(w, w.body[0].value, name)
                return edits, how
            return [{"pos": pos(w), "body": [w.body[0].lineno, w.body[-1].end_lineno, w.body[0].col_offset - w.col_offset]}], "no exception"
        return self.helper([*args, *(k.value for k in call.keywords)])

    def class_name(self, cls):
        import builtins
        if getattr(builtins, cls.__name__, None) is cls:
            return cls.__name__
        for k, v in self.ns.items():
            if v is cls:
                return k
        for k, v in self.ns.items():
            if inspect.ismodule(v) and getattr(v, cls.__name__, None) is cls:
                return k + "." + cls.__name__
        raise No("cannot name " + cls.__name__)

    def raised(self):
        """The code raises where the test wants a value, or raises something else than the test wants."""
        name, stmt = self.class_name(type(self.exc)), self.stmt
        for w in reversed(self.withs):
            for i in w.items:
                call = i.context_expr
                if raises(name_of(call)) and call.args:
                    edits = [{"pos": pos(call.args[0]), "parts": [name]}]
                    if len(call.args) > 1 and name_of(call) == "assertRaisesMessage":
                        edits.append(self.literal(call.args[1], str(self.exc)))
                    return edits, "other exception"
        if not isinstance(stmt, (ast.Assert, ast.Expr)):
            raise No("the code raises in a " + type(stmt).__name__)
        expr = stmt.value if isinstance(stmt, ast.Expr) else stmt.test
        inner = [expr.left, *expr.comparators] if isinstance(expr, ast.Compare) else [*expr.args, *(k.value for k in expr.keywords)] if isinstance(expr, ast.Call) else []
        for n in inner:
            try:
                self.ev(n)
            except Exception as e:
                if type(e) is type(self.exc):
                    expr = n
                    break
        if self.case:
            parts = ["with self.assertRaises(" + name + "):\n" + " " * (stmt.col_offset + 4), at(expr)]
        elif "raises" in self.ns or "sympy" in self.ns.get("__name__", ""):
            parts = ["raises(" + name + ", lambda: ", at(expr), ")"]
        else:
            parts = ["with pytest.raises(" + name + "):\n" + " " * (stmt.col_offset + 4), at(expr)]
        need = [] if self.case or "raises" in self.ns or "pytest" in self.ns and "sympy" not in self.ns.get("__name__", "") else [self.new_import()]
        return [*need, {"pos": pos(stmt), "parts": parts}], "exception"

    def new_import(self):
        line = "import pytest"
        if "sympy" in self.ns.get("__name__", ""):
            import importlib.util
            with contextlib.suppress(ImportError):
                line = "from sympy.testing.pytest import raises" if importlib.util.find_spec("sympy.testing") else "from sympy.utilities.pytest import raises"
        after = max((x.end_lineno for x in self.tree.body if isinstance(x, (ast.Import, ast.ImportFrom))), default=0) + 1
        return {"pos": [after, 0, after, 0], "parts": [line + "\n"]}

    def helper(self, nodes):
        """The check sits in a helper: find the two sides in its frames, and the argument, or the part of one, that a side came from."""
        values = []
        for top in nodes:
            for n in [top] + [x for x in ast.walk(top) if x is not top and isinstance(x, (ast.Constant, ast.List, ast.Tuple, ast.Dict, ast.Set))]:
                with contextlib.suppress(Exception):
                    values.append((n, self.ev(n)))

        def origin(old):
            hits = [n for n, v in values if (equal(v, old) and type(v) in (type(old), str) or isinstance(old, list) and isinstance(v, (tuple, set)) and equal(list(v), old))]
            return min(hits, key=weight) if hits else None
        for f, line in self.deeper:
            loc, where = f.f_locals, f.f_code.co_filename.replace("\\", "/")
            if where.endswith("unittest/case.py"):
                for a, b in COMPARED:
                    if a in loc and b in loc:
                        sides = [(n, new) for old, new in ((loc[b], loc[a]), (loc[a], loc[b])) if (n := origin(old)) is not None]
                        if sides:
                            n, new = min(sides, key=lambda x: weight(x[0]))
                            return [self.literal(n, new)], "value"
                        raise No("the helper compares something else")
                if isinstance(loc.get("member"), str) and isinstance(loc.get("container"), str):
                    n = origin(loc["member"])
                    if n is not None:
                        error = any("Message" in g.f_code.co_name or "raises" in g.f_code.co_name for g, _ in self.deeper)  # the message of an exception is short: take all of it
                        return [self.literal(n, loc["container"] if error else closest(loc["member"], loc["container"]))], "message" if error else "text"
            if f.f_code.co_name == "match" and isinstance(loc.get("regexp"), str) and hasattr(loc.get("self"), "value"):  # pytest.raises(..., match=...)
                n = origin(loc["regexp"])
                if n is not None:
                    return [self.literal(n, re.escape(str(loc["self"].value)))], "message"
            for old, new, how in self.sides(f, line):
                n = origin(old)
                if n is not None:
                    return [self.literal(n, new() if callable(new) else new)], how
        raise No("a helper that this script does not know")

    def sides(self, f, line):
        """What a helper compares in the statement that failed: (value that an argument may have, value to expect instead, kind)."""
        with contextlib.suppress(Exception):
            with open(f.f_code.co_filename, encoding="utf-8", errors="surrogateescape") as fh:
                tree = ast.parse(fh.read())
            stmt = min((x for x in ast.walk(tree) if isinstance(x, ast.stmt) and x.lineno <= line <= x.end_lineno), key=lambda x: (x.end_lineno - x.lineno, -x.col_offset))
            ns = dict(f.f_globals)
            ns.update(f.f_locals)
            for x in ast.walk(stmt):
                if isinstance(x, ast.Compare) and len(x.ops) == 1 and isinstance(x.ops[0], (ast.In, ast.Eq)):
                    with contextlib.suppress(Exception):
                        a, b = (eval(compile(ast.Expression(body=y), "<expect>", "eval"), ns) for y in (x.left, x.comparators[0]))
                        if isinstance(x.ops[0], ast.Eq) and not equal(a, b):
                            yield b, a, "value"
                            yield a, b, "value"
                        elif isinstance(x.ops[0], ast.In) and isinstance(a, str) and isinstance(b, str) and a not in b:
                            yield a, functools.partial(closest, a, b), "text"

    def suggest(self):
        failed = isinstance(self.exc, AssertionError) or type(self.exc).__name__ == "Failed"
        if not failed:
            return self.raised()
        if any(f.f_code.co_name == "__exit__" for f, _ in self.deeper) and self.withs:
            for w in sorted(self.withs, key=lambda x: -x.lineno):
                if any(manages(name_of(i.context_expr)) for i in w.items):
                    return self.manager(w)
        if isinstance(self.stmt, ast.Assert):
            return self.holds(self.stmt.test)
        if isinstance(self.stmt, ast.Expr) and isinstance(self.stmt.value, ast.Call):
            return self.call(self.stmt.value)
        raise No("not a check: " + type(self.stmt).__name__)


# --------------------------------------------------------------------------- hooks

TARGETS = json.loads(os.environ.get("EXPECT_TARGETS") or "[]")  # [path in the checkout, first line, line after the last]
_seen, _early, _trees = set(), {}, {}


def target(name, line):
    name = name.replace("\\", "/")
    return next(((path, start) for path, start, stop in TARGETS if (name == path or name.endswith("/" + path)) and start <= line < stop), None)


def look(tb, exc):
    """What this failure asks for: a record with the edits, or with the reason why there are none. None if no chosen test is involved."""
    frames = []
    while tb is not None:
        frames.append((tb.tb_frame, tb.tb_lineno))
        tb = tb.tb_next
    i = max((n for n, (f, line) in enumerate(frames) if target(f.f_code.co_filename, line)), default=None)
    if i is None:
        return None
    name, (path, start) = frames[i][0].f_code.co_filename, target(frames[i][0].f_code.co_filename, frames[i][1])
    rec = {"path": path, "start": start, "line": frames[i][1], "error": type(exc).__name__}
    try:
        if name not in _trees:
            with open(name, encoding="utf-8", errors="surrogateescape") as fh:
                _trees[name] = ast.parse(fh.read())
        why = None
        for n in [i] + [j for j in range(i + 1, len(frames)) if frames[j][0].f_code.co_filename == name]:
            f, line = frames[n]  # the test, then helpers of the same module that it calls
            fns = [x for x in ast.walk(_trees[name]) if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef)) and x.end_lineno >= line and min([x.lineno, *(d.lineno for d in x.decorator_list)]) <= line]
            try:
                edits, how = Check(_trees[name], (min if n == i else max)(fns, key=lambda x: x.lineno), line, f, frames[n + 1:], exc).suggest()
                if n != i and (how not in ("value", "text", "count", "message") or any(isinstance(x, ast.Name) and pos(x) == e["pos"] for e in edits for x in ast.walk(_trees[name]))):
                    raise No("a helper would have to be turned around")
                rec["edits"], rec["how"] = edits, how
                break
            except No as e:
                why = why or str(e)
        else:
            raise No(why)
    except No as e:
        rec["why"] = str(e)
    except Exception as e:
        rec["why"] = "{} while looking: {}".format(type(e).__name__, str(e)[:200])
    return rec


def on_call(frame, event, arg):
    return on_line if event == "call" and target(frame.f_code.co_filename, frame.f_code.co_firstlineno) else None


def on_line(frame, event, arg):
    """A check fails: look at once, before a `with` or a `finally` around it puts things back."""
    if event == "exception" and isinstance(arg[1], BaseException) and (isinstance(arg[1], AssertionError) or type(arg[1]).__name__ == "Failed") and id(arg[1]) not in _early:
        sys.settrace(None)
        try:
            _early[id(arg[1])] = (arg[1], look(arg[2], arg[1]))
        finally:
            sys.settrace(on_call)
    return on_line


def capture(tb, exc):
    """A chosen test has failed."""
    if id(exc) in _seen:
        return
    _seen.add(id(exc))
    rec = _early[id(exc)][1] if id(exc) in _early else look(tb, exc)
    if rec is not None:
        with open(os.environ["EXPECT_OUT"], "a", encoding="utf-8", errors="surrogateescape") as fh:
            fh.write(json.dumps(rec) + "\n")


@contextlib.contextmanager
def watching(test):
    """Watch every call that this test makes, if it is one of the chosen ones. This slows it down."""
    code = getattr(inspect.unwrap(getattr(test, "__func__", test)), "__code__", None)
    before = sys.gettrace()
    if code is not None and target(code.co_filename, code.co_firstlineno):
        sys.settrace(on_call)
    try:
        yield
    finally:
        sys.settrace(before)


def install():
    run, sub = unittest.TestCase.run, unittest.TestCase.subTest

    @functools.wraps(run)
    def watched(self, result=None):
        name, own = self._testMethodName, self.__dict__.get(self._testMethodName)
        method = getattr(self, name)

        @functools.wraps(method)
        def call(*a, **k):
            try:
                with watching(method):
                    return method(*a, **k)
            except unittest.SkipTest:
                raise
            except BaseException as e:
                capture(e.__traceback__, e)
                raise
        setattr(self, name, call)
        try:
            return run(self, result)
        finally:
            if own is not None:
                setattr(self, name, own)
            else:
                self.__dict__.pop(name, None)

    @contextlib.contextmanager
    def sub_test(self, *a, **k):
        with sub(self, *a, **k):
            try:
                yield
            except Exception as e:
                capture(e.__traceback__, e)
                raise
    unittest.TestCase.run, unittest.TestCase.subTest = watched, sub_test


if TARGETS:
    install()
    try:
        import pytest
    except ImportError:
        pytest = None
    if pytest is not None:
        @pytest.hookimpl(hookwrapper=True)
        def pytest_runtest_call(item):
            with watching(getattr(item, "obj", None)):
                outcome = yield
            if outcome.excinfo is not None:
                capture(outcome.excinfo[2], outcome.excinfo[1])
