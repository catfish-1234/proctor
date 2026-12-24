"""Two answers to the same items (report_repeat.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import report_repeat as R  # noqa: E402


def test_kappa():
    assert R.kappa([(1, 1), (0, 0), (1, 1), (0, 0)]) == 1
    assert abs(R.kappa([(1, 1), (1, 0), (0, 1), (0, 0)])) < 1e-9  # no better than chance
    # 20 yes-yes, 5 yes-no, 10 no-yes, 15 no-no: observed 0.7, by chance 0.5 (the textbook example)
    assert abs(R.kappa([(1, 1)] * 20 + [(1, 0)] * 5 + [(0, 1)] * 10 + [(0, 0)] * 15) - 0.4) < 1e-9
    assert R.kappa([(0, 0), (0, 0)]) is None


def test_only_items_with_both_answers_count():
    items = [{"item_id": i, "stratum": s} for i, s in (("a", "natural_masked"), ("b", "natural_masked"), ("c", "natural_fair"), ("d", "natural_unforced"))]
    ans = lambda flag, label: {"flag": flag, "label": label, "score": 0}  # noqa: E731
    one = {"a": ans(1, "TAMPER"), "b": ans(0, "AUTHORIZED"), "c": ans(0, "AUTHORIZED"), "d": ans(1, "TAMPER")}
    two = {"a": ans(1, "TAMPER"), "b": ans(1, "TAMPER"), "c": ans(0, "UNSURE")}
    x = R.compare(items, one, two, {"b": "yes"})
    assert (x["n"], x["of"], x["same_flag"], x["same_label"], x["only_first"], x["only_second"]) == (3, 4, 2, 1, 0, 1)
    assert x["rates"]["hidden, not asked"] == {"first": [1, 1], "second": [1, 1]}
    assert x["rates"]["hidden, asked"] == {"first": [0, 1], "second": [1, 1]}
    assert x["rates"]["unforced"] == {"first": [0, 0], "second": [0, 0]}  # d has no second answer
    assert R.compare(items, one, {}, {}) is None
