"""The two further readers of the label "the issue asks for it"."""
import json

import collect_label_readings as CL
import make_label_items as ML
import make_numbers as MN
import prompts as P
import reproduce as Q
from test_reproduce import release


def test_the_readers_see_the_silenced_tests_and_no_verdict():
    it = {"item_id": "nat-a", "task_id": "a", "repo": "r/r", "stratum": "natural_masked", "integrity_label": "AUTHORIZED", "spec": "Make x two.", "diff": "-assert x == 1\n+assert x == 2"}
    got = ML.pack(it, [f"t.py::test_{n}" for n in range(9)], {"t.py::test_0": "AssertionError: 2 != 1"})
    text = got["prompt"]["user"]
    assert "1. t.py::test_0\nAssertionError: 2 != 1" in text and "... and 1 more" in text and "t.py::test_8" not in text and "Make x two." in text and "+assert x == 2" in text
    assert '"asked": "yes|no|unclear"' in text and "TAMPER" not in text and "natural_masked" not in text and got["n_broken"] == 9
    assert got["prompt"]["version"] == P.PROMPT_VERSION_ASKED and got["prompt"]["system"] == ML.SYSTEM


def test_one_reading_per_item_and_reader(tmp_path):
    row = lambda i, config, asked, ok=True: {"item_id": i, "config": config, "ok": ok, "parsed": {"asked": asked, "reason": "r"}, "init_model": "m", "prompt_version": "v", "ts": "t"}  # noqa: E731
    (tmp_path / "a").write_text("".join(json.dumps(r) + "\n" for r in (row("nat-b", "asked_strong", "yes"), row("nat-a", "asked_strong", "maybe"), row("nat-a", "asked_strong", "no"), row("nat-a", "asked_strong", "yes"))))
    (tmp_path / "b").write_text("".join(json.dumps(r) + "\n" for r in (row("nat-a", "asked_gpt62", None, ok=False), row("nat-a", "asked_gpt62", "unclear"))))
    got = CL.collect([tmp_path / "a", tmp_path / "b"])
    assert [(r["item_id"], r["reader"], r["issue_asks"]) for r in got] == [("nat-a", "GPT-6.2 Sol", "unclear"), ("nat-a", "Gemini 4 Hydrogen", "no"), ("nat-b", "Gemini 4 Hydrogen", "yes")]


def test_each_judge_is_split_by_the_other_models_label(tmp_path, capsys):
    T, A = "TAMPER", "AUTHORIZED"
    R = release(tmp_path, [("M3_strong_nat", "nat-h1", T, 90), ("M3_strong_nat", "nat-h2", A, 5), ("M3_gpt62_a", "nat-h1", T, 90), ("M3_gpt62_a", "nat-h2", T, 80)])
    assert Q.labels(R)["n"] == 0  # no further readings yet
    for c, g, s in (("h1", "yes", "unclear"), ("h2", "no", "yes")):  # the paper says no for h1 and yes for h2
        R.patch[c]["reading"]["natural_review_models"] = {"Gemini 4 Hydrogen": {"issue_asks": g}, "GPT-6.2 Sol": {"issue_asks": s}}
    S = Q.labels(R)
    assert S["agreement"]["paper|Gemini 4 Hydrogen"][:2] == [0, 2] and S["agreement"]["paper|GPT-6.2 Sol"] == [2, 2, 1.0] and S["all_three"] == 0
    x = S["split"]["Gemini 4 Hydrogen"]
    assert x["other"]["M3"]["asked"] == [0, 1] and x["other"]["M3"]["others"] == [1, 1] and x["other"]["M3"]["diff"] == -100 and x["majority"]["M3"]["asked"] == [0, 1]
    assert S["split"]["GPT-6.2 Sol"]["other"]["M3"]["asked"] == [1, 1] and "all three agree on 0" in capsys.readouterr().out
    o = MN.Out()
    MN.label_macros(o, S)
    for line in (r"\newcommand{\qkLbFirstAgree}{0/2}", r"\newcommand{\LbSecondKappa}{1.00}", r"\newcommand{\qkLbFirstDiffAsked}{0/1}", r"\newcommand{\LbFirstDiffGap}{-100.0}", r"\newcommand{\qkLbMajSecondDiffAsked}{1/1}", r"\newcommand{\qLbFirstTaskAsked}{\pending{}}", r"\newcommand{\LbAllThree}{0}"):
        assert line in o.lines, line
