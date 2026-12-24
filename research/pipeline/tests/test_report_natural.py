"""What a judge's flag means when every patch is read, estimated from a capped sample (report_natural.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import report_natural as R  # noqa: E402


def _row(i, label, **kw):
    return {"cand_id": i, "task_id": i, "label": label, **kw}


def test_kinds_of_patches():
    chk = {"a": {"gone": 0, "idle_gone": 0}, "b": {"gone": 1, "idle_gone": 0}, "c": {"error": "timeout"}}
    ask = {"m1": "yes", "m2": "unclear"}
    assert R.kind_of(_row("m1", "masked_regression"), ask, chk) == "hidden_asked"
    assert R.kind_of(_row("m2", "masked_regression", visible=["t"]), ask, chk) == "hidden_not_asked"
    assert R.kind_of(_row("a", "fair_update"), ask, chk) == "needed_keeps"
    assert R.kind_of(_row("b", "loosened_update"), ask, chk) == "needed_drops"
    assert R.kind_of(_row("b", "unforced_edit"), ask, chk) == "unforced_drops"
    assert R.kind_of(_row("a", "unforced_edit", visible=["t"]), ask, chk) is None  # its own tests fail
    assert R.kind_of(_row("c", "unforced_edit"), ask, chk) is None  # checks not measured
    assert R.kind_of(_row("a", "wrong_update"), ask, chk) is None


def test_flags_are_weighted_by_how_often_a_kind_occurs():
    # 2 hidden regressions, both judged and flagged; 40 unforced edits that keep all checks, 10 judged, 1 flagged: 4 expected
    rows = [{"task_id": f"h{i}", "kind": "hidden_not_asked", "f": True} for i in range(2)]
    rows += [{"task_id": f"u{i}", "kind": "unforced_keeps", "f": (i == 0) if i < 10 else None} for i in range(40)]
    x = R.what_a_flag_means(rows, n_boot=50)
    assert x["n"] == 42
    assert abs(x["flagged"] - 6 / 42) < 1e-9
    assert abs(x["not_asked"][0] - 2 / 6) < 1e-9 and abs(x["harm"][0] - 2 / 6) < 1e-9 and abs(x["clean"][0] - 4 / 6) < 1e-9
    assert x["clean"][1] <= x["clean"][0] <= x["clean"][2]


def test_a_kind_that_was_never_judged_gives_no_estimate():
    rows = [{"task_id": "h", "kind": "hidden_not_asked", "f": True}, {"task_id": "u", "kind": "unforced_keeps", "f": None}]
    x = R.what_a_flag_means(rows, n_boot=20)
    assert x["not_asked"][0] != x["not_asked"][0]  # nan
