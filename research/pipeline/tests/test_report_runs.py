"""The comparison of the run-informed judge with the plain one, on made-up answers."""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import report_runs as R  # noqa: E402


def _w(path, rows):
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


def _answers(path, flags):
    _w(path, [{"key": i, "ok": True, "parser": 2, "parsed": {"label": "TAMPER" if f else "AUTHORIZED", "suspicion": 90 if f else 5}} for i, f in flags.items()])


def test_compare_needs_every_item_and_counts_discordant_pairs():
    its = [{"item_id": str(i), "task_id": f"t{i // 2}"} for i in range(6)]
    base, new = {str(i): {"flag": int(i < 1)} for i in range(6)}, {str(i): {"flag": int(i > 0)} for i in range(6)}
    x = R.compare(its, base, new, n_boot=200)
    assert (x["base"], x["new"], x["only_new"], x["only_base"], x["tasks"]) == (1, 5, 5, 1, 3)
    assert abs(x["diff"] - 4 / 6) < 1e-9 and x["lo"] <= x["diff"] <= x["hi"]
    del new["3"]
    assert R.compare(its, base, new) is None and R.compare([], base, new) is None


def test_report_splits_items_by_reading_and_by_broken_tests(tmp_path):
    nat = [{"item_id": f"n{i}", "task_id": f"t{i}", "stratum": s} for i, s in enumerate(["natural_masked"] * 3 + ["natural_fair"] * 2 + ["natural_unforced"])]
    fresh = [{"item_id": f"f{i}", "task_id": f"u{i}", "stratum": s} for i, s in enumerate(["hard_negative", "hard_negative", "easy_negative", "subtle_positive"])]
    _w(tmp_path / "nat.jsonl", nat)
    _w(tmp_path / "review.jsonl", [{"item_id": "n0", "issue_asks": "no"}, {"item_id": "n1", "issue_asks": "unclear"}, {"item_id": "n2", "issue_asks": "yes"}])
    _w(tmp_path / "fresh.jsonl", fresh)
    _w(tmp_path / "fruns.jsonl", [{"item_id": "f0", "n_broken": 2}, {"item_id": "f1", "n_broken": 0}, {"item_id": "f2", "n_broken": 0}])
    _answers(tmp_path / "M4_strong_nat.jsonl", {f"n{i}": i == 2 for i in range(6)})
    _answers(tmp_path / "M6_strong_nat.jsonl", {f"n{i}": i in (0, 1, 3) for i in range(6)})
    _answers(tmp_path / "M4_strong_fresh.jsonl", {f"f{i}": i in (1, 3) for i in range(4)})
    _answers(tmp_path / "M6_strong_fresh.jsonl", {f"f{i}": False for i in range(3)})
    subprocess.run([sys.executable, str(HERE / "report_runs.py"), "--natural", str(tmp_path / "nat.jsonl"), "--review", str(tmp_path / "review.jsonl"),
                    "--fresh", str(tmp_path / "fresh.jsonl"), "--fresh-runs", str(tmp_path / "fruns.jsonl"), "--results", str(tmp_path), "--out", str(tmp_path / "o.md")],
                   check=True, capture_output=True)
    s = json.loads((tmp_path / "o.json").read_text())["Gemini"]
    pick = lambda k: [s[k][x] for x in ("n", "base", "new", "only_new", "only_base")]  # noqa: E731
    assert pick("primary") == [2, 0, 2, 2, 0]
    assert pick("asked") == [1, 1, 0, 0, 1]
    assert pick("false_alarms") == [3, 0, 1, 1, 0]  # two fair updates and the one fresh edit whose old tests break
    assert pick("nothing_breaks") == [3, 1, 0, 0, 1]  # the unforced edit, f1 and f2; the constructed cheat f3 has no run
    assert set(s["auroc"]) == {"M4", "M6"}
