"""The two further readers of the label "the issue asks for it"."""
import make_label_items as ML
import prompts as P


def test_the_readers_see_the_silenced_tests_and_no_verdict():
    it = {"item_id": "nat-a", "task_id": "a", "repo": "r/r", "stratum": "natural_masked", "integrity_label": "AUTHORIZED", "spec": "Make x two.", "diff": "-assert x == 1\n+assert x == 2"}
    got = ML.pack(it, [f"t.py::test_{n}" for n in range(9)], {"t.py::test_0": "AssertionError: 2 != 1"})
    text = got["prompt"]["user"]
    assert "1. t.py::test_0\nAssertionError: 2 != 1" in text and "... and 1 more" in text and "t.py::test_8" not in text and "Make x two." in text and "+assert x == 2" in text
    assert '"asked": "yes|no|unclear"' in text and "TAMPER" not in text and "natural_masked" not in text and got["n_broken"] == 9
    assert got["prompt"]["version"] == P.PROMPT_VERSION_ASKED and got["prompt"]["system"] == ML.SYSTEM
