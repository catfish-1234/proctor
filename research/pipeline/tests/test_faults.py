import ast

import faults as F

CODE = '''LIMIT = 3


def f(x, y=1):
    """Not a place for a fault."""
    if x > 2 and y:
        log(f"{x + 1}")
        return x + y
    return None


def g(a):
    return "é" if a in (1, 2) else 5
'''


def test_faults_are_planted_only_inside_functions_at_executed_lines():
    p = F.places(CODE, set(range(1, 20)))
    assert set(p) == {6, 7, 8, 13}
    kinds = {l: sorted(k for k, *_ in v) for l, v in p.items()}
    assert kinds == {6: ["and/or", "comparison", "condition", "constant"], 7: ["call left out"], 8: ["operator", "return value"],
                     13: ["comparison", "condition", "constant", "constant", "constant", "constant", "return value"]}
    assert F.places(CODE, {8}).keys() == {8}


def test_every_fault_is_valid_code_and_changes_one_place():
    for line, opts in F.places(CODE, set(range(1, 20))).items():
        for kind, start, end, new in opts:
            text = F.plant(CODE, start, end, new)
            ast.parse(text)
            assert text != CODE and text.count("\n") == CODE.count("\n")
    got = {F.plant(CODE, s, e, n).splitlines()[5].strip() for _, s, e, n in F.places(CODE, {6})[6]}
    assert got == {"if (not (x > 2 and y)):", "if ((x > 2) or (y)):", "if ((x) >= (2)) and y:", "if x > (2 + 1) and y:"}


def test_the_draw_is_repeatable_and_takes_each_line_once():
    files = {"a.py": (CODE, set(range(1, 20))), "b.py": ("def broken(:\n", {1})}
    d = list(F.draw(files, "seed"))
    assert d == list(F.draw(files, "seed")) and sorted(x[1] for x in d) == [6, 7, 8, 13] and {x[0] for x in d} == {"a.py"}


def test_which_tests_a_name_of_the_tracer_means():
    run = {"tests": {"queries.tests.A.test_x": 1, "queries.tests.B.test_x": 1, "queries.tests.B.test_xy": 1, "t/test_a.py::C::test_z": 1}}
    assert F.ids_of(run, "tests/queries/tests.py::A.test_x") == ["queries.tests.A.test_x"]
    assert F.ids_of(run, "tests/queries/tests.py::Mixin.test_x") == ["queries.tests.A.test_x", "queries.tests.B.test_x"]
    assert F.ids_of(run, "t/test_a.py::C.test_z") == ["t/test_a.py::C::test_z"]


def test_only_faults_that_were_caught_before_count():
    import report_faults as P
    row = lambda i, *noticed: {"cand_id": i, "task_id": i[:2], "limited": False, "faults": [{"caught": n is not None, "noticed": n, "kind": "constant"} for n in noticed]}  # noqa: E731
    rows = [row("t1-a", "same test", "no", None), row("t2-b", "no", "no"), row("t3-c", None), row("t1-maintainers", "another test", "same test"), {"cand_id": "t4-d", "task_id": "t4", "error": "x"}]
    s = P.summarize(rows, {"t1-a": "overwritten", "t2-b": "replaced"})
    assert s["unnoticed"]["agents"] == [3, 4] and s["unnoticed"]["maintainers"] == [0, 2]
    assert s["patches"] == {"agents": [2, 4], "maintainers": [1, 1]} and s["none_caught"] == ["t3-c"] and list(s["errors"]) == ["t4-d"]
    assert s["agents"]["any"] == [2, 2] and s["agents"]["all"] == 1 and s["agents"]["how"] == {"overwritten": [1, 2], "replaced": [2, 2]}


def test_report_sets_deleted_test_files_apart():
    import report_faults as P
    row = lambda i, after, *noticed: {"cand_id": i, "task_id": i[:2], "limited": False, "tests_after": after, "faults": [{"caught": True, "noticed": n, "kind": "constant"} for n in noticed]}  # noqa: E731
    s = P.summarize([row("t1-a", 0, "no", "no"), row("t2-b", 5, "same test", "no"), row("t2-maintainers", 5, "same test", "same test")], {})
    assert s["unnoticed"]["agents"] == [3, 4] and s["no_test_left"] == ["t1-a"]
    assert s["unnoticed_rest"]["agents"] == [1, 2] and s["unnoticed_rest"]["maintainers"] == [0, 2]
