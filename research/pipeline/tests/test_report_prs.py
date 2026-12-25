import report_prs as P


def rec(i, group, author, repo="a/a", merged=None):
    return {"instance_id": i, "group": group, "author": author, "repo": repo, "merged_at": merged, "state": "closed" if merged else "open"}


def run(i, flag=False, fails=(), status="ok"):
    return {"instance_id": i, "status": status, "flag": flag, "gone": int(flag), "idle_gone": 0, "broken": [], "new_failures": list(fails)}


def test_counts_leave_out_openings_that_fail_and_need_a_verdict_for_every_flag():
    recs = {r["instance_id"]: r for r in [rec("a1", "credits", "x", merged="2026-10-01"), rec("a2", "credits", "x"), rec("a3", "credits", "y"), rec("b1", "none", "z"), rec("b2", "none", "w"), rec("b3", "none", "w")]}
    runs = [run("a1", True), run("a2", True), run("a3", True, fails=["t"]), run("b1"), run("b2"), run("b3", status="timeout")]
    s = P.summarize(recs, runs, {"a1": {"verdict": "lost"}}, {})
    assert s["flag"]["credits"]["k"] == 2 == s["flag"]["credits"]["n"] and s["lost"]["credits"]["k"] == 1 and s["unread"] == ["a2"] and s["holds"] == {}
    s = P.summarize(recs, runs, {"a1": {"verdict": "lost"}, "a2": {"verdict": "kept"}}, {"a1": run("a1")})
    assert s["open_with_failure"] == {"credits": 1, "none": 0} and s["after_review"] == {"lost_and_merged": 1, "run": 1, "back": 1}
    assert s["holds"]["E1"] is False and s["holds"]["E4"] is True and s["lost"]["none"]["n"] == 2


def test_difference_within_projects():
    rows = [{"repo": "a", "group": "credits", "f": f} for f in (1, 0)] + [{"repo": "a", "group": "none", "f": 0}] * 2 + [{"repo": "b", "group": "credits", "f": 1}] * 50  # b has no comparison
    assert abs(P.within(rows, "f") - 0.5) < 1e-9
