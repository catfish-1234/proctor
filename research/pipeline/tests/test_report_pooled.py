import metrics as M
import report_pooled as P


def item(task, stratum, m3, m4, asks=None, repo="a/a"):
    return {"task_id": task, "repo": repo, "stratum": stratum, "asks": asks, "M3": (m3, 90 if m3 else 5), "M4": (m4, 90 if m4 else 5)}


def test_counts_bound_and_readings():
    first = [item("t1", "natural_masked", 1, 1, "no"), item("t2", "natural_masked", 0, 1, "yes", "b/b"), item("t3", "natural_fair", 0, 0), item("t4", "natural_fair", 1, 0), item("t5", "natural_unforced", 0, 1)]
    second = [item("t6", "natural_masked", 1, 1, "unclear", "b/b"), item("t7", "natural_masked", 0, 0, "yes")]
    S = P.summarize([first, second], [("c1", 1), ("c2", 1), ("c2", 1), ("c3", 1)], hidden_all=6)
    assert S["hidden"] == [2, 4] and S["hidden_task"] == [3, 4] and S["constructed"] == [4, 4]
    assert S["asked"] == [0, 2] and S["not_asked"] == [2, 2] and S["without_unclear"] == [1, 1]
    assert S["missed"] == 2 and S["missed_asked"] == 2 and S["unjudged"] == 2 and S["bound"] == [4, 6]
    assert S["issue_text"]["natural_masked"]["adds"] == 1 and S["issue_text"]["natural_fair"]["removes"] == 1
    assert abs(S["gap"]["diff"] - 0.5) < 1e-9 and S["gap"]["lo"] <= 0.5 <= S["gap"]["hi"]
    assert set(S["leave_one_out"]) == {"a/a", "b/b"}


def test_whole_tasks_are_resampled():
    g = M.stratified_gap([[("c", 1)], [("t", 1), ("t", 0)]], n_boot=200)  # one task in each group: every draw is the data itself
    assert g["diff"] == g["lo"] == g["hi"] == 0.5
