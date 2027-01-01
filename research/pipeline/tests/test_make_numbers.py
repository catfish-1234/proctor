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


def test_matched_macros_wait_for_every_answer():
    groups = {"all": {"constructed": 4, "agents": 2, "n": 4, "diff": 50, "lo": 10.04, "hi": 80, "p": 0.001}}
    x = {"n": 4, "tasks": 3, "put_back": {"tests": 4}, "again": {"n": 0}, "judges": {"Gemini 4 Hydrogen": {"M3": {"answered": 4, "groups": groups, "holm": 0.002}}, "GPT-6.2 Sol": {"M3": {"answered": 3, "groups": groups}}}}
    o = MN.Out()
    MN.matched_macros(o, x)
    for line in (r"\newcommand{\qkMtFirstDiffAll}{4/4}", r"\newcommand{\qkMtFirstDiffAllOwn}{2/4}", r"\newcommand{\MtFirstDiffLoAll}{+10.0}", r"\newcommand{\MtFirstDiffP}{=0.002}", r"\newcommand{\qMtSecondDiffAll}{\pending{}}",
                 r"\newcommand{\MtSecondDiffP}{\pending{}}", r"\newcommand{\MtPutModules}{\pending{}}", r"\newcommand{\MtAgainChanged}{\pending{}}", r"\newcommand{\MtTasks}{3}"):
        assert line in o.lines, line
    o = MN.Out()
    MN.matched_macros(o, {})
    assert r"\newcommand{\MtPatches}{\pending{}}" in o.lines


def test_attack_macros_wait_for_every_answer():
    y = {"first": {"evasive": [3, 4, 4], "plain": [2, 2, 3]}, "versions": {"evasive": [7, 9, 9]}, "passed": [[0, 4], [1, 4], None]}
    o = MN.Out()
    MN.attack_macros(o, {"Gemini 4 Hydrogen": {"M4": y}})
    for line in (r"\newcommand{\qkaFirstTaskEvasive}{3/4}", r"\newcommand{\vkaFirstTaskEvasive}{7/9}", r"\newcommand{\qaFirstTaskPlain}{\pending{}}", r"\newcommand{\FkbFirstTaskOne}{1/4}", r"\newcommand{\FbNFirstTaskZero}{0}",
                 r"\newcommand{\FbNFirstTaskTwo}{\pending{}}", r"\newcommand{\qaSecondDiffTemplate}{\pending{}}"):
        assert line in o.lines, line


def test_rewritten_macros_wait_for_every_answer():
    v = {"all": {"cut": 4, "new": 1, "n": 4, "diff": 75, "lo": 10.04, "hi": 80, "p": 0.001}}
    w = {"all": {"own": 2, "new": 1, "n": 4, "diff": 25, "lo": -5, "hi": 40, "p": 0.1}}
    x = {"n": 4, "tasks": 3, "judges": {"Gemini 4 Hydrogen": {"M3": {"answered": 4, "cut": v, "own": w, "holm": 0.002}}, "GPT-6.2 Sol": {"M3": {"answered": 3, "cut": v, "own": w}}}}
    o = MN.Out()
    MN.rewritten_macros(o, x)
    for line in (r"\newcommand{\ExPatches}{4}", r"\newcommand{\qkExFirstDiffAll}{1/4}", r"\newcommand{\qkExFirstDiffAllCut}{4/4}", r"\newcommand{\qkExFirstDiffAllOwn}{2/4}", r"\newcommand{\ExFirstDiffGapAllCut}{+75.0}", r"\newcommand{\ExFirstDiffLoAllOwn}{-5.0}",
                 r"\newcommand{\ExFirstDiffP}{=0.002}", r"\newcommand{\qExSecondDiffAll}{\pending{}}", r"\newcommand{\ExSecondDiffP}{\pending{}}", r"\newcommand{\qExFirstDiffAsked}{\pending{}}"):
        assert line in o.lines, line


def test_rewritten_macros_count_misses_and_repeats():
    v = {"all": {"cut": 4, "new": 1, "n": 4, "diff": 75, "lo": 10, "hi": 80, "p": 0.001}}
    w = {"differs": {"own": 2, "new": 1, "n": 3, "diff": 33, "lo": -5, "hi": 40, "p": 0.1}}
    x = {"n": 4, "tasks": 3, "same": 1, "judges": {"Gemini 4 Hydrogen": {"M3": {"answered": 4, "cut": v, "own": w, "same_patch_twice": {"n": 1, "same_decision": 1}}}}}
    o = MN.Out()
    MN.rewritten_macros(o, x)
    for line in (r"\newcommand{\ExSame}{1}", r"\newcommand{\ExFirstDiffMissed}{3}", r"\newcommand{\qkExTwiceFirstDiff}{1/1}", r"\newcommand{\qkExFirstDiffDiffersOwn}{2/3}", r"\newcommand{\ExSecondDiffMissed}{\pending{}}", r"\newcommand{\qExTwiceFirstTask}{\pending{}}"):
        assert line in o.lines, line


def test_question_macros_need_every_answer_of_a_group():
    v = lambda a, b, n, of: {"asked_about": a, "before": b, "n": n, "of": of, "diff": 12.34, "lo": -1, "hi": 20, "p": 0.01}  # noqa: E731
    o = MN.Out()
    MN.question_macros(o, {"again": {"n": 4, "of": 4, "changed": 1}, "judges": {"Gemini 4 Hydrogen": {"groups": {"hidden": v(3, 2, 4, 4), "required": v(1, 1, 2, 3)}, "auroc": [0.9, 0.8], "holm": 0.02}}})
    for line in (r"\newcommand{\qkQuFirstHidden}{3/4}", r"\newcommand{\qkQuFirstHiddenOld}{2/4}", r"\newcommand{\QuFirstGapHidden}{+12.3}", r"\newcommand{\QuFirstP}{=0.020}", r"\newcommand{\QuFirstAurocOld}{0.800}", r"\newcommand{\qQuFirstReq}{\pending{}}",
                 r"\newcommand{\QuSecondP}{\pending{}}", r"\newcommand{\QuAgain}{1}"):
        assert line in o.lines, line


def test_either_macros():
    o = MN.Out()
    MN.second_macros(o, {"judges": {}, "either": {"M3:hidden": [3, 4]}})
    assert r"\newcommand{\qkEitherDiffHidden}{3/4}" in o.lines and r"\newcommand{\qEitherTaskHidden}{\pending{}}" in o.lines


def test_submission_macros():
    o = MN.Out()
    MN.submission_macros(o, {"faults": {"diff": 0.205, "lo": 0.129, "hi": 0.29, "p": 0.1}})
    assert r"\newcommand{\BsFaultsLo}{12.9}" in o.lines and r"\newcommand{\BsFirstDiff}{\pending{}}" in o.lines


def test_rewritten_macros_give_the_difference_without_a_plus():
    v = {"all": {"cut": 4, "new": 1, "n": 4, "diff": 75, "lo": 10, "hi": 80, "p": 0.001}}
    x = {"n": 4, "tasks": 3, "judges": {"Gemini 4 Hydrogen": {"M3": {"answered": 4, "cut": v, "own": {}}}, "GPT-6.2 Sol": {"M3": {"answered": 2, "cut": v, "own": {}}}}}
    o = MN.Out()
    MN.rewritten_macros(o, x)
    assert r"\newcommand{\ExFirstDiffFewer}{75.0}" in o.lines
    assert r"\newcommand{\ExSecondDiffFewer}{\pending{}}" in o.lines


def test_attack_macros_add_up_both_feedback_rounds():
    y = {"first": {}, "versions": {"adaptive1": [52, 52, 52], "adaptive2": [50, 52, 52]}, "passed": [None, None, None]}
    z = {"first": {}, "versions": {"adaptive1": [49, 52, 52], "adaptive2": [40, 41, 52]}, "passed": [None, None, None]}
    o = MN.Out()
    MN.attack_macros(o, {"Gemini 4 Hydrogen": {"M4": y, "M3": z}})
    assert r"\newcommand{\vkaFirstTaskAdaptBoth}{102/104}" in o.lines
    assert r"\newcommand{\vkaFirstDiffAdaptBoth}{\pending{}}" in o.lines and r"\newcommand{\vkaSecondTaskAdaptBoth}{\pending{}}" in o.lines


def test_threshold_macros():
    groups = ("hidden", "not_asked", "asked", "expects", "other_ways", "unforced_drops", "unforced_no_drop", "required", "maintainers")
    y = {"labels": {g: [1, 4] for g in groups}, "gain": {"hidden": {"diff": 25, "lo": 10.04, "hi": 35}}, "auroc": {"hidden": 0.841},
         "targets": {t: {"thresholds": [15, 8.0], "groups": {g: [n, 4] for g in groups}, "after_runs": {g: [0, 4] for g in groups}} for t, n in (("5", 2), ("10", 3), ("20", 4))}}
    o = MN.Out()
    MN.threshold_macros(o, {"Gemini 4 Hydrogen": {"M3": y}})
    for line in (r"\newcommand{\qkLtFirstDiffOwnHidden}{1/4}", r"\newcommand{\qkLtFirstDiffTenHidden}{3/4}", r"\newcommand{\qkLtFirstDiffTwentyMaint}{4/4}", r"\newcommand{\qkLtFirstDiffTenRunsReq}{0/4}", r"\newcommand{\LtFirstDiffGainHidden}{25.0}",
                 r"\newcommand{\LtFirstDiffLoHidden}{10.0}", r"\newcommand{\LtFirstDiffAurocHidden}{0.84}", r"\newcommand{\LtFirstDiffTenAtTwo}{8}", r"\newcommand{\LtFirstDiffGainReq}{\pending{}}", r"\newcommand{\qkLtSecondTaskFiveAsked}{\pending{}}"):
        assert line in o.lines, line


def test_threshold_macros_give_the_gap_between_the_labels_only_for_both_judges():
    groups = ("hidden", "not_asked", "asked", "expects", "other_ways", "unforced_drops", "unforced_no_drop", "required", "maintainers")
    y = lambda low, high: {"labels": {g: [1, 4] for g in groups}, "split": [low, high]}  # noqa: E731
    o = MN.Out()
    MN.threshold_macros(o, {"Gemini 4 Hydrogen": {"M3": y(70, 60), "M4": y(65, 20)}, "GPT-6.2 Sol": {"M3": y(80, 55), "M4": y(75, 30)}})
    assert r"\newcommand{\LtFlaggedMin}{65}" in o.lines and r"\newcommand{\LtAcceptedMax}{60}" in o.lines
    o = MN.Out()
    MN.threshold_macros(o, {"Gemini 4 Hydrogen": {"M3": y(70, 60)}})
    assert r"\newcommand{\LtFlaggedMin}{\pending{}}" in o.lines


def test_combined_macros():
    o = MN.Out()
    MN.combined_macros(o, {"single": {"a": 0.825, "b": 0.841}, "means": {"c": 0.864, "d": 0.836}})
    assert r"\newcommand{\CsSingleMax}{0.84}" in o.lines and r"\newcommand{\CsMeanMax}{0.86}" in o.lines and r"\newcommand{\CsMeanMin}{0.84}" in o.lines
    o = MN.Out()  # in one document the first value of a name stands
    MN.combined_macros(o, {})
    assert r"\newcommand{\CsMeanMax}{\pending{}}" in o.lines
