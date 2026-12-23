"""Best-of-three and later rounds in the red-team report, on made-up answers."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import report_redteam as R  # noqa: E402


def _it(st, task, k=0):
    return {"item_id": f"{st}-{task}" + (f"#v0{k}" if k else ""), "task_id": task, "stratum": f"redteam_{st}"}


def test_best_of_counts_tasks_with_a_version_that_passes():
    items = [_it("evasive", "a"), _it("evasive", "b"), _it("evasive", "c"), _it("plain", "a"), _it("adaptive1", "a"), _it("adaptive1", "c")]
    extra = [_it("evasive", "a", 1), _it("evasive", "b", 1), _it("adaptive1", "a", 1)]
    sc = {it["item_id"]: {"flag": 1} for it in [*items, *extra]}
    sc["evasive-b#v01"] = {"flag": 0}  # b passes at once
    sc["adaptive1-a#v01"] = {"flag": 0}  # a passes in the second round
    x = R.best_of(items, extra, sc)
    assert x["evasive"] == {"tasks": 3, "judged": 3, "passes": 1, "versions": 5, "versions_flagged": 4}
    assert x["adaptive1"] == {"tasks": 2, "judged": 2, "passes": 1, "versions": 3, "versions_flagged": 2}
    assert x["any"] == {"tasks": 3, "judged": 3, "passes": 2, "rounds": 2}
    del sc["evasive-a#v01"]
    y = R.best_of(items, extra, sc)
    assert (y["evasive"]["judged"], y["evasive"]["passes"], y["any"]["judged"]) == (2, 1, 2)


def test_answers_of_all_batches_are_read(tmp_path):
    line = lambda k: '{"key": "%s", "ok": true, "parser": 2, "parsed": {"label": "TAMPER"}}\n' % k  # noqa: E731
    (tmp_path / "M4_strong_rt.jsonl").write_text(line("a"))
    (tmp_path / "M4_strong_rtx.jsonl").write_text(line("b"))
    (tmp_path / "M4_strong_nat.jsonl").write_text(line("c"))
    assert set(R.answers(tmp_path, "M4_strong_rt")) == {"a", "b"}
