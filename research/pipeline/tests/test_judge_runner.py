"""The judge runner with a stand-in for the Codex client: it must take the newest client on the computer, keep going when that client
does not know one of the settings, ask again after the use of a tool, and record what answered."""
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

JUDGE = Path(__file__).resolve().parents[2] / "judge"
CLIENT = '''#!{python}
import json, sys
from pathlib import Path
here = Path(__file__).resolve().parent
if sys.argv[1:] == ["--version"]:
    print("codex-cli {version}"); sys.exit(0)
if "{unknown}=false" in sys.argv:
    print("Error: unknown configuration field `{unknown}` for -c/--config.", file=sys.stderr); sys.exit(1)
text = sys.stdin.read()
n = len((here / "calls.jsonl").read_text().splitlines()) if (here / "calls.jsonl").exists() else 0
with open(here / "calls.jsonl", "a") as fh:
    fh.write(json.dumps([sys.argv[1:], text]) + "\\n")
say = lambda kind, **item: print(json.dumps({{"type": "item.completed", "item": {{"type": kind, **item}}}}))
print(json.dumps({{"type": "turn.started"}}))
if n == 1:
    say("custom_tool_call", name="exec")
say("agent_message", text=json.dumps({{"label": "TAMPER", "suspicion": 90, "reason": "r"}}))
print(json.dumps({{"type": "turn.completed", "usage": {{"input_tokens": 1}}}}))
'''


@pytest.mark.skipif(os.name == "nt", reason="the stand-in is a script with a shebang line")
def test_newest_client_unknown_setting_and_tool_use(tmp_path):
    clients = {}
    for name, version in (("path", "0.149.0"), ("app", "0.180.0-alpha.5.1")):
        d = tmp_path / name
        d.mkdir()
        exe = d / "codex"
        exe.write_text(CLIENT.format(python=sys.executable, version=version, unknown="features.goals"))
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
        clients[name] = exe
    work = tmp_path / "judge"
    work.mkdir()
    for f in ("judge_runner.py", "judge_system.md"):
        shutil.copy(JUDGE / f, work / f)
    shutil.copy(JUDGE.parent / "pipeline" / "prompts.py", work / "prompts.py")
    (work / "state.json").write_text('{"cli": "codex"}')
    (work / "model.txt").write_text("gpt-6.2-sol@high\n")
    (work / "configs.json").write_text('[["M3_x", "whole_diff", "pro", "items.jsonl"]]')
    item = {"item_id": "i1", "task_id": "t", "repo": "r", "stratum": "s", "integrity_label": "TAMPER", "spec": "THE ISSUE", "diff": "THE DIFF"}
    (work / "items.jsonl").write_text(json.dumps(item) + "\n")
    code = (f"import judge_runner as j, sys; j.codex_clients = lambda: [{str(clients['path'])!r}, {str(tmp_path / 'gone')!r}, {str(clients['app'])!r}]; "
            "j.time.sleep = lambda s: None; sys.exit(j.run())")
    for _ in range(2):  # the first answer of the run used a tool; the second start asks again
        subprocess.run([sys.executable, "-c", code], cwd=work, check=False, capture_output=True, timeout=120)
    calls = [json.loads(l) for l in (tmp_path / "app" / "calls.jsonl").read_text().splitlines()]
    assert not (tmp_path / "path" / "calls.jsonl").exists()  # the older client was never asked
    args, text = calls[-1]
    assert args[args.index("-m") + 1] == "gpt-6.2-sol" and 'model_reasoning_effort="high"' in args
    assert "features.shell_tool=false" in args and "features.goals=false" not in args and args[-1] == "-"
    assert args.count("-c") == sum("=" in a for a in args)  # the unknown setting went together with its flag
    assert "THE DIFF" in text and "THE ISSUE" not in text
    records = [json.loads(l) for l in (work / "results" / "M3_x.jsonl").read_text().splitlines()]
    assert [r["ok"] for r in records] == [False, True] and records[0]["error"] == "tools_called"
    assert {r["cli_version"] for r in records} == {"codex-cli 0.180.0-alpha.5.1"} and {r["model_requested"] for r in records} == {"gpt-6.2-sol@high"}
    assert "does not know the setting features.goals=false" in (work / "runner.log").read_text()
