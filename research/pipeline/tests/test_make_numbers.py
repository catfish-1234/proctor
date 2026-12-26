import make_numbers as MN


def test_only_the_macros_that_the_paper_uses_are_kept():
    o = MN.Out()
    o.put("NatRan", "579"); o.put("NatRanSys", "53"); o.put("Unused", "1")
    kept = MN.only_used(o.lines, {"NatRan", "textbf"})
    assert kept[:2] == o.lines[:2]  # the comment and the definition of \\pending
    assert [l for l in kept[2:]] == [r"\newcommand{\NatRan}{579}"]
