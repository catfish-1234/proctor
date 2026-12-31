import make_numbers as MN


def test_only_the_macros_that_the_paper_uses_are_kept():
    o = MN.Out()
    o.put("NatRan", "579"); o.put("NatRanSys", "53"); o.put("Unused", "1")
    kept = MN.only_used(o.lines, {"NatRan", "textbf"})
    assert kept[:2] == o.lines[:2]  # the comment and the definition of \\pending
    assert [l for l in kept[2:]] == [r"\newcommand{\NatRan}{579}"]


def test_second_judge_macros_are_pending_until_there_are_answers():
    o = MN.Out()
    MN.second_macros(o, {})
    assert r"\newcommand{\qSecondDiffHidden}{\pending{}}" in o.lines and r"\newcommand{\SjSecondDiffPReq}{\pending{}}" in o.lines
    y = {"groups": {"hidden": [3, 4, 5], "asked": [1, 3, 3]}, "tests": {"required": {"diff": 1.26, "lo": -2, "hi": 3, "p": 0.01, "holm": 0.02}}, "auroc": None, "after_runs": {"not_asked": [1, 2]}}
    o = MN.Out()
    MN.second_macros(o, {"judges": {"GPT-6.2 Sol": {"M3": y}}, "agreement": {"M3:all": [9, 10, 0.75], "M3:asked": [2, 2, None]}})
    for line in (r"\newcommand{\qkSecondDiffHidden}{3/4}", r"\newcommand{\SjSecondDiffHiddenMissed}{\pending{}}", r"\newcommand{\SjSecondDiffAskedMissed}{2}", r"\newcommand{\SjSecondDiffPReq}{=0.020}", r"\newcommand{\SjSecondDiffGapReq}{+1.3}",
                 r"\newcommand{\qkSecondDiffAfterNotAsked}{1/2}", r"\newcommand{\qkSameDiffAll}{9/10}", r"\newcommand{\SjKappaDiffAll}{0.75}", r"\newcommand{\SjKappaDiffAsked}{--}", r"\newcommand{\qSecondTaskHidden}{\pending{}}"):
        assert line in o.lines, line
