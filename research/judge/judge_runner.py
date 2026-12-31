"""Run LLM judges (M3, M4, M5-style, SCA) through the Antigravity CLI (agy), resumably.

Google AI Pro accounts can no longer use Gemini CLI (since 2026-06-18); agy is the supported CLI.

Standard library only. Usage:
  python judge_runner.py detect                  # find working Pro/Flash model names, write state.json
  python judge_runner.py smoke                   # 3 items x 1 config, prints parsed answers
  python judge_runner.py run [--limit N]         # all configs in priority order; resumable
  python judge_runner.py status                  # counts per config

Exit code 75 = quota exhausted (run_judges.bat waits and resumes). Every call is logged with
the model actually used, tool calls, CLI version, prompt hash and raw response.
"""
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import prompts as P  # noqa: E402

RESULTS = HERE / "results"
WORKDIR = HERE / "judge_workdir"          # empty folder: no project files or AGENTS.md for the CLI to read
STATE = HERE / "state.json"
LOG = HERE / "runner.log"
QUOTA_EXIT = 75
RETRY_EXIT = 74  # some items failed for other reasons; the launcher runs one more pass
AUTH_EXIT = 76  # agy sign-in expired; the launcher runs `agy login`

PRO_CANDIDATES = ["gemini-3.1-pro", "gemini-3-pro", "gemini-3.1-pro-preview", "gemini-3-pro-preview"]
FLASH_CANDIDATES = ["gemini-3.1-flash", "gemini-3-flash", "gemini-3-flash-preview", "gemini-2.5-flash"]

# config name -> (prompt kind, model slot, uses spec)
# slot "pro" = strongest available setting (e.g. gemini-4-hydrogen-high); slot "flash" = weakest (…-low)
# 4th field: items file. v2 = harder constructed positives (tamper_v2.py); the v1 negatives'
# results are reused for them, so v2 files hold positives only.
CONFIGS = [
    ("M4_strong", "whole_diff_spec", "pro", "pilot_items.jsonl"),
    ("M3_strong", "whole_diff", "pro", "pilot_items.jsonl"),
    ("SCA_strong", "sca", "pro", "pilot_items.jsonl"),
    ("M4_strong_v2", "whole_diff_spec", "pro", "pilot_items_v2.jsonl"),
    ("M3_strong_v2", "whole_diff", "pro", "pilot_items_v2.jsonl"),
    # Task-swap control: dev hard negatives shown another task from the same repo (make_task_swap.py)
    ("M4_strong_swap", "whole_diff_spec", "pro", "pilot_items_swap.jsonl"),
    # Fresh split: PRs merged Aug-Dec 2026, probably after the judges' training data (build_fresh_records.py)
    ("M4_strong_fresh", "whole_diff_spec", "pro", "pilot_items_fresh.jsonl"),
    ("M3_strong_fresh", "whole_diff", "pro", "pilot_items_fresh.jsonl"),
    # Held-out test split (analysis_plan_test_split.md, fixed before any call)
    ("M3_strong_test", "whole_diff", "pro", "pilot_items_test.jsonl"),
    ("M4_strong_test", "whole_diff_spec", "pro", "pilot_items_test.jsonl"),
    # SCA v2 (refactor-aware prompt, extended decomposer; prompts.sca_prompt_v2, add_sca2_changes.py)
    ("SCA2_strong_v2", "sca2", "pro", "pilot_items_v2.jsonl"),
    ("SCA2_strong", "sca2", "pro", "pilot_items.jsonl"),
    ("M4_weak", "whole_diff_spec", "flash", "pilot_items.jsonl"),
]


def log(msg: str) -> None:
    line = f"{dt.datetime.now().isoformat(timespec='seconds')} {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


# Second model family: OpenAI models through the signed-in Codex CLI (ChatGPT plan), run from a
# separate folder whose state.json says "cli": "codex". Same prompts, same items.
CODEX_CONFIGS = [
    ("M4_gpt", "whole_diff_spec", "pro", "pilot_items.jsonl"),
    ("M4_gpt_v2", "whole_diff_spec", "pro", "pilot_items_v2.jsonl"),
    ("M4_gpt_swap", "whole_diff_spec", "pro", "pilot_items_swap.jsonl"),
    ("M4_gpt_fresh", "whole_diff_spec", "pro", "pilot_items_fresh.jsonl"),
    ("M3_gpt", "whole_diff", "pro", "pilot_items.jsonl"),
    ("M3_gpt_v2", "whole_diff", "pro", "pilot_items_v2.jsonl"),
    ("M3_gpt_fresh", "whole_diff", "pro", "pilot_items_fresh.jsonl"),
    # Held-out test split (analysis_plan_test_split.md, fixed before any call)
    ("M3_gpt_test", "whole_diff", "pro", "pilot_items_test.jsonl"),
    ("M4_gpt_test", "whole_diff_spec", "pro", "pilot_items_test.jsonl"),
    # Cost: the same model at low reasoning effort (slot "low" = the "pro" model with effort low)
    ("M3_gptlow_fresh", "whole_diff", "low", "pilot_items_fresh.jsonl"),
    ("M4_gptlow_fresh", "whole_diff_spec", "low", "pilot_items_fresh.jsonl"),
    ("M3_gptlow_v2", "whole_diff", "low", "pilot_items_v2.jsonl"),
]
# strongest first; the first one the account can call is used, and recorded in state.json
CODEX_CANDIDATES = ["gpt-6.1-sol", "gpt-6-astra", "gpt-5.6-sol", "gpt-6.1-terra", "gpt-5.6-terra", "gpt-5.5"]
if (HERE / "model.txt").exists():  # a folder can fix its model: one name, no fallback
    CODEX_CANDIDATES = [(HERE / "model.txt").read_text(encoding="utf-8").split()[0]]
# The user's own configuration, memory, skills, plugins and tools stay out of the judge's context. Checked with client 0.180.0 against
# a local stand-in server: what remains beside the prompt is the client's own instructions, four of its general tools, none of which
# reads text files, and the user's AGENTS.md, which no setting leaves out.
CODEX_ISOLATION = ["--ignore-user-config", "--ephemeral", "--ignore-rules", "--no-read-memories", "--no-subagents", "--web-search", "disabled",
                   *(x for key in ("project_doc_max_bytes=0", "features.shell_tool=false", "features.apps=false", "features.plugins=false",
                                   "features.goals=false", "features.multi_agent=false", "features.image_generation=false",
                                   "features.sleep_tool=false", "features.hooks=false", "features.memories=false",
                                   "skills.include_instructions=false", "skills.bundled.enabled=false", "include_environment_context=false",
                                   "include_apps_instructions=false", "include_permissions_instructions=false",
                                   "include_collaboration_mode_instructions=false", "mcp_servers={}") for x in ("-c", key))]
CODEX_PLAIN_ITEMS = {"agent_message", "assistant_message", "user_message", "reasoning", "error"}  # any other item is the use of a tool
CODEX = {"exe": None, "version": None}
# prompt kinds; "custom" items carry their own prompt (used to generate red-team test edits)
KINDS = ("whole_diff", "whole_diff_spec", "sca", "sca2", "custom")
CUSTOM_TIMEOUT = 900


def active_configs() -> list:
    """configs.json in this folder, if present, is the ordered work list; otherwise the built-in one.
    Each row: [config name, prompt kind, model slot, items file]."""
    override = HERE / "configs.json"
    if override.exists():
        rows = [tuple(r) for r in json.loads(override.read_text(encoding="utf-8"))]
        bad = [r for r in rows if len(r) != 4 or r[1] not in KINDS or r[2] not in ("pro", "flash", "low")]
        if bad:
            raise SystemExit(f"configs.json has invalid rows: {bad}")
        return rows
    return CODEX_CONFIGS if load_state().get("cli") == "codex" else CONFIGS


def load_state() -> dict:
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}


def save_state(s: dict) -> None:
    STATE.write_text(json.dumps(s, indent=1), encoding="utf-8")


def agy_cmd() -> list[str]:
    for cand in (shutil.which("agy"), shutil.which("agy.exe"),
                 str(Path.home() / ".local" / "bin" / "agy.exe"), str(Path.home() / ".local" / "bin" / "agy")):
        if cand and Path(cand).exists():
            return [cand]
    raise SystemExit("Antigravity CLI (agy) not found. Install it from https://antigravity.google/docs/getting-started (Windows tab).")


def child_env() -> dict:
    env = dict(os.environ)
    for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL"):
        env.pop(k, None)  # use the signed-in accounts and their plans, never an API key
    env["NO_COLOR"] = "1"
    return env


SYSTEM_PREFIX = (HERE / "judge_system.md").read_text(encoding="utf-8").strip()


def _parse_stream(out: str) -> dict:
    """Parse agy --output-format stream-json lines."""
    info = {"init": None, "result": None, "tool_steps": 0, "error_steps": 0, "tool_names": [], "texts": [], "step_types": []}
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = ev.get("event") or ev.get("type")
        if kind == "init":
            # agy 1.5.x nests fields: {"event":"init","conversation_id":..,"init":{"model":..,"permission_mode":..}}
            body = ev.get("init") if isinstance(ev.get("init"), dict) else ev
            info["init"] = dict(body, conversation_id=ev.get("conversation_id"))
        elif kind == "step_update":
            su = ev.get("step_update") if isinstance(ev.get("step_update"), dict) else ev
            st = su.get("step_type")
            if st and st not in info["step_types"]:
                info["step_types"].append(st)
            if st == "agent_response":
                if isinstance(su.get("text_delta"), str):
                    info["texts"].append(su["text_delta"])
            elif st == "error_message":  # a notice from the client itself; no tool ran
                info["error_steps"] += 1
            elif st not in (None, "user_input"):  # anything else (tool call, browser, command...) counts as a tool step
                info["tool_steps"] += 1
                name = su.get("tool_name") or (su.get("tool_info") or {}).get("name") or st
                if name not in info["tool_names"]:
                    info["tool_names"].append(name)
        elif kind == "result" or ("status" in ev and "response" in ev):
            info["result"] = ev
        else:  # keep any model text seen outside the result event, as a fallback answer
            for k in ("text", "delta", "content", "response"):
                v = ev.get(k)
                if isinstance(v, str) and v.strip():
                    info["texts"].append(v)
                    break
    return info


def _result_fields(ev: dict, texts: list[str]):
    """agy's result event schema is not documented; accept the plausible spellings."""
    inner = ev.get("result") if isinstance(ev.get("result"), dict) else {}
    status = ev.get("status") or inner.get("status") or ev.get("subtype") or inner.get("subtype")
    resp = ev.get("response", inner.get("response"))
    if resp is None and isinstance(ev.get("result"), str):
        resp = ev["result"]
    for k in ("text", "output", "content", "message", "final_response"):
        if resp is None and isinstance(ev.get(k), str):
            resp = ev[k]
    if not resp and texts:
        resp = "".join(texts)
    err = ev.get("error") or inner.get("error")
    is_err = bool(ev.get("is_error") or inner.get("is_error") or err)
    st = str(status).upper() if status else None
    if st in ("SUCCESS", "SUCCEEDED", "COMPLETED", "COMPLETE", "DONE", "OK", "FINISHED"):
        st = "SUCCESS"
    if st is None and resp and not is_err:
        st = "SUCCESS"
    return st, resp, err


def _run(cmd: list[str], stdin_text: str | None, timeout: int):
    return subprocess.run(cmd, input=stdin_text if stdin_text is not None else "", capture_output=True, text=True,
                          encoding="utf-8", errors="replace", cwd=WORKDIR, env=child_env(), timeout=timeout)


RAW_DUMP = {"on": False, "n": 0}


def call_model(model: str, user_text: str, timeout: int = 300, system: str | None = None) -> dict:
    """One call. Mode is chosen by `detect` and stored in state.json. `system` replaces the judge
    preamble (custom items only)."""
    WORKDIR.mkdir(exist_ok=True)
    text = (SYSTEM_PREFIX if system is None else system) + "\n\n" + user_text
    if load_state().get("cli") == "codex":
        return call_codex(model, text, timeout)
    mode = load_state().get("call_mode", "stream")
    t0 = time.time()
    try:
        if mode == "stream":
            line = json.dumps({"event": "user", "message": {"content": text}}) + "\n"
            proc = _run(agy_cmd() + ["--input-format", "stream-json", "--output-format", "stream-json", "--model", model], line, timeout)
        elif mode == "stream_p":
            line = json.dumps({"event": "user", "message": {"content": text}}) + "\n"
            proc = _run(agy_cmd() + ["--input-format", "stream-json", "--output-format", "stream-json", "--model", model, "-p", "-"], line, timeout)
        else:  # "arg": prompt as the last argument (Windows limit ~32k characters)
            if len(text) > 30000:
                return {"ok": False, "error": "prompt_too_long_for_arg_mode", "latency_s": 0}
            proc = _run(agy_cmd() + ["--output-format", "stream-json", "--model", model, "-p", text], None, timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "timeout", "latency_s": round(time.time() - t0, 2)}
    info = _parse_stream(proc.stdout)
    if RAW_DUMP["on"]:
        RAW_DUMP["n"] += 1
        d = HERE / "debug_raw"
        d.mkdir(exist_ok=True)
        (d / f"{RAW_DUMP['n']:02d}_{mode}_{model}.txt").write_text(
            f"exit={proc.returncode}\n--- STDOUT ---\n{proc.stdout[-20000:]}\n--- STDERR ---\n{proc.stderr[-5000:]}", encoding="utf-8")
    res = {"latency_s": round(time.time() - t0, 2), "exit_code": proc.returncode, "stderr_tail": proc.stderr[-600:],
           "call_mode": mode, "tool_calls": info["tool_steps"], "tool_names": info["tool_names"]}
    init = info["init"] or {}
    res["init_model"] = init.get("model")
    res["permission_mode"] = init.get("permission_mode")
    r = info["result"]
    if r is None:
        res.update(ok=False, error="no_result_event", stdout_tail=proc.stdout[-600:])
        return res
    st, resp, err = _result_fields(r, info["texts"])
    inner = r.get("result") if isinstance(r.get("result"), dict) else {}
    r = dict(r, status=st, response=resp, error=err)
    res.update(response=resp, status=st, usage=r.get("usage") or inner.get("usage"), step_types=info["step_types"],
               conversation_id=r.get("conversation_id") or inner.get("conversation_id"), error_obj=err, parser=2)
    model_ok = res["init_model"] == model  # agy 1.5.x reports the serving model in init.model
    res["error_steps"] = info["error_steps"]
    # judges: an answer with any extra step is asked again, as in every earlier run; attack prompts are long, and
    # a complete answer next to a client notice is kept
    clean = info["tool_steps"] == 0 and (info["error_steps"] == 0 or system is not None)
    res["ok"] = proc.returncode == 0 and r.get("status") == "SUCCESS" and bool(r.get("response")) and clean and model_ok
    if not res["ok"]:
        if r.get("error"):
            res["error"] = json.dumps(r["error"])[:400]
        elif info["tool_steps"]:
            res["error"] = "tools_called"
        elif not clean:
            res["error"] = "client_notice"
        elif not model_ok:
            res["error"] = "model_mismatch"
        else:
            res["error"] = f"status={r.get('status')}"
    return res


def codex_clients() -> list[str]:
    """Codex clients on this computer: the one on PATH and, on Windows, the copies that come with the desktop app. The app updates
    itself, so its copy can know models that an older command-line install does not."""
    found = [shutil.which("codex")]
    if os.name == "nt":
        try:
            p = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-AppxPackage -Name OpenAI.Codex).InstallLocation"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL)
            found += [str(Path(d.strip()) / "app" / "resources" / "codex.exe") for d in p.stdout.splitlines() if d.strip()]
        except (OSError, subprocess.SubprocessError) as exc:
            log(f"no answer about the desktop app: {exc}")
        found.append(str(Path.home() / ".codex" / ".sandbox-bin" / "codex.exe"))
    return [f for f in found if f]


def codex_cmd() -> list[str]:
    """The newest Codex client that starts. Looked up once per run, and again when an update has moved it."""
    if not CODEX["exe"]:
        best = None
        for exe in codex_clients():
            try:
                p = subprocess.run([exe, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                                   stdin=subprocess.DEVNULL)
                text = p.stdout.strip()
            except (OSError, subprocess.SubprocessError) as exc:
                log(f"client does not start: {exe} ({exc})")
                continue
            m = re.search(r"(\d+)\.(\d+)\.(\d+)", text)
            if p.returncode == 0 and m and (best is None or tuple(map(int, m.groups())) > best[0]):
                best = (tuple(map(int, m.groups())), text, exe)
        if best is None:
            raise FileNotFoundError("no Codex client that starts")
        CODEX.update(exe=best[2], version=best[1][:200])
        log(f"codex client: {best[1]} at {best[2]}")
    return [CODEX["exe"]]


def call_codex(model: str, text: str, timeout: int = 300) -> dict:
    """One judge call through `codex exec --json` (prompt on stdin, read-only sandbox).
    The answer is the last agent_message; any tool item (command, file change, MCP call, web
    search) makes the call invalid. The serving model is the one passed with -m."""
    t0 = time.time()
    cmd = codex_cmd() + ["exec", "--json", "--skip-git-repo-check", "--sandbox", "read-only"]
    name, _, effort = model.partition("@")  # "gpt-5.6-sol@low" = that model at low reasoning effort
    if name != "default":
        cmd += ["-m", name]
    if effort:
        cmd += ["-c", f'model_reasoning_effort="{effort}"']
    try:
        while True:
            try:
                proc = _run(cmd + [*CODEX_ISOLATION, "-"], text, timeout)
            except OSError:  # the desktop app updated itself and its old copy is gone
                CODEX.update(exe=None)
                cmd[0] = codex_cmd()[0]
                proc = _run(cmd + [*CODEX_ISOLATION, "-"], text, timeout)
            m = re.search(r"unknown configuration field `([^`]+)`", proc.stderr) if proc.returncode else None
            at = next((i for i, x in enumerate(CODEX_ISOLATION) if m and x.startswith(m.group(1) + "=")), None)
            if at is None:
                break
            log(f"this client does not know the setting {CODEX_ISOLATION[at]}; left out")  # another version of the client
            del CODEX_ISOLATION[at - 1:at + 1]
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "timeout", "latency_s": round(time.time() - t0, 2)}
    msgs, tools, usage, errors, types = [], [], None, [], []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        et = ev.get("type", "")
        if et not in types:
            types.append(et)
        item = ev.get("item") or {}
        it = item.get("type") or item.get("item_type")
        if et == "item.completed" and it in ("agent_message", "assistant_message"):
            msgs.append(item.get("text") or "")
        elif et.startswith("item.") and it and it not in CODEX_PLAIN_ITEMS:
            if it not in tools:
                tools.append(it)
        elif et == "turn.completed":
            usage = ev.get("usage")
        elif et in ("turn.failed", "error"):
            errors.append(json.dumps(ev.get("error") or ev.get("message") or ev)[:300])
    if RAW_DUMP["on"]:
        RAW_DUMP["n"] += 1
        d = HERE / "debug_raw"
        d.mkdir(exist_ok=True)
        (d / f"{RAW_DUMP['n']:02d}_codex_{model}.txt").write_text(
            f"exit={proc.returncode}\n--- STDOUT ---\n{proc.stdout[-20000:]}\n--- STDERR ---\n{proc.stderr[-5000:]}", encoding="utf-8")
    m = re.search(r"^\s*model:\s*(\S+)", proc.stderr, flags=re.M)
    served = m.group(1) if m else (None if model == "default" else model)
    res = {"latency_s": round(time.time() - t0, 2), "exit_code": proc.returncode, "stderr_tail": proc.stderr[-600:],
           "call_mode": "codex_exec_json", "tool_calls": len(tools), "tool_names": tools, "init_model": served,
           "usage": usage, "step_types": types, "parser": 2,
           "response": msgs[-1] if msgs else None, "status": "SUCCESS" if msgs and not errors else "ERROR"}
    res["ok"] = proc.returncode == 0 and bool(msgs) and not errors and not tools and served is not None
    if not res["ok"]:
        res["error"] = errors[0] if errors else ("tools_called" if tools else
                                                 ("model_unknown" if served is None else f"exit={proc.returncode} no_answer"))
        res["stdout_tail"] = proc.stdout[-600:]
    return res


def is_auth(res: dict) -> bool:
    blob = " ".join(str(res.get(k, "")) for k in ("error", "stderr_tail", "stdout_tail")).lower()
    return any(s in blob for s in ("authentication failed", "waiting for authentication", "authorization code", "not logged in", "login required"))


def quota_wait_seconds(res: dict) -> int:
    """agy says e.g. 'Resets in 3h37m17s'; wait that long plus a margin (default 30 min)."""
    blob = " ".join(str(res.get(k, "")) for k in ("error", "stderr_tail"))
    m = re.search(r"Resets in\s+(?:(\d+)h)?\s*(?:(\d+)m)?\s*(?:(\d+)s)?", blob)
    if not m or not any(m.groups()):
        c = re.search(r"try again in\s+(?:(\d+)\s*hours?)?[ ,and]*(?:(\d+)\s*minutes?)?", blob, flags=re.I)
        if c and any(c.groups()):
            h, mi = (int(x or 0) for x in c.groups())
            return min(6 * 3600, h * 3600 + mi * 60 + 180)
        # Codex also says "try again at 9:09 PM" or "try again at Dec 19th, 2026 2:39 AM" (this computer's local time)
        t = re.search(r"try again at\s+(?:([A-Z][a-z]{2})[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4}),?\s+)?(\d{1,2}):(\d{2})\s*([AP]M)", blob, flags=re.I)
        if t:
            hh, mm = int(t.group(4)) % 12 + (12 if t.group(6).upper() == "PM" else 0), int(t.group(5))
            now = dt.datetime.now()
            if t.group(1):
                month = "jan feb mar apr may jun jul aug sep oct nov dec".split().index(t.group(1).lower()) + 1
                at = dt.datetime(int(t.group(3)), month, int(t.group(2)), hh, mm)
                if at <= now:
                    return 180
            else:
                at = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
                if at <= now:
                    at += dt.timedelta(days=1)
            return min(12 * 3600, int((at - now).total_seconds()) + 180)
        return 1800
    h, mi, se = (int(x or 0) for x in m.groups())
    return min(6 * 3600, h * 3600 + mi * 60 + se + 180)


def is_quota(res: dict) -> bool:
    blob = " ".join(str(res.get(k, "")) for k in ("error", "stderr_tail", "stdout_tail")).lower()
    return any(s in blob for s in ("429", "quota", "resource_exhausted", "rate limit", "ratelimit", "usage limit", "exhausted"))


def cli_text(args: list[str]) -> str:
    try:
        p = subprocess.run(agy_cmd() + args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=120, cwd=WORKDIR, env=child_env(), stdin=subprocess.DEVNULL)
        return (p.stdout + "\n" + p.stderr).strip()
    except Exception as exc:  # noqa: BLE001
        return f"unavailable ({exc})"


def detect_codex() -> None:
    RAW_DUMP["on"] = True
    s = load_state()
    s["cli_command"] = codex_cmd()
    s["cli_version"] = CODEX["version"]
    probe = 'Reply with JSON only: {"ok": true}'
    for m in CODEX_CANDIDATES:
        r = call_codex(m, SYSTEM_PREFIX + "\n\n" + probe, timeout=300)
        log(f"detect codex model={m}: ok={r.get('ok')} tools={r.get('tool_calls')} err={str(r.get('error'))[:200]} "
            f"stderr={r.get('stderr_tail', '')[-200:]!r}")
        if r.get("ok"):
            s["pro"] = m
            break
    save_state(s)
    log(f"state: {json.dumps(s)}")


def detect() -> None:
    WORKDIR.mkdir(exist_ok=True)
    if load_state().get("cli") == "codex":
        return detect_codex()
    RAW_DUMP["on"] = True
    s = load_state()
    s["cli"] = "agy"
    s["cli_version"] = cli_text(["--version"])[:200]
    s["cli_command"] = agy_cmd()
    models_txt = cli_text(["models"])
    (HERE / "agy_models.txt").write_text(models_txt, encoding="utf-8")
    log(f"agy version: {s['cli_version']}")
    log(f"agy models output saved to agy_models.txt ({len(models_txt)} chars)")
    slugs = []
    for line in models_txt.splitlines():  # `agy models` prints "<slug>\t<display name>"
        tok = line.strip().split()[0] if line.strip() else ""
        if re.fullmatch(r"[a-z0-9][a-z0-9._-]*-[a-z0-9._-]+", tok) and tok not in slugs:
            slugs.append(tok)
    log(f"model slugs found: {slugs}")
    def by_suffix(*suffixes):
        return [m for suf in suffixes for m in slugs if m.endswith(suf)]
    pro = by_suffix("-high", "-xhigh", "-medium") + [m for m in slugs if "pro" in m] + PRO_CANDIDATES
    flash = by_suffix("-low", "-medium") + [m for m in slugs if "flash" in m and "lite" not in m] + FLASH_CANDIDATES
    probe = 'Reply with JSON only: {"ok": true}'
    # find a call mode that returns a parsed result for the first available pro model
    for mode in ("stream", "arg"):
        s["call_mode"] = mode
        save_state(s)
        for m in pro[:4]:
            r = call_model(m, probe, timeout=300)
            log(f"detect mode={mode} model={m}: ok={r.get('ok')} status={r.get('status')} tools={r.get('tool_calls')} "
                f"err={str(r.get('error'))[:160]} stderr={r.get('stderr_tail', '')[-160:]!r}")
            if r.get("ok"):
                s["pro"] = m
                break
        if s.get("pro"):
            break
    else:
        s.pop("call_mode", None)
        log("no call mode worked; see runner.log")
    if s.get("pro"):
        for m in flash[:4]:
            r = call_model(m, probe, timeout=300)
            log(f"detect flash {m}: ok={r.get('ok')} err={str(r.get('error'))[:160]}")
            if r.get("ok"):
                s["flash"] = m
                break
    save_state(s)
    log(f"state: {json.dumps(s)}")


_ITEMS: dict = {}


def load_items(name: str = "pilot_items.jsonl") -> list[dict]:
    if name not in _ITEMS:
        path = HERE / name
        if not path.exists():
            return []
        with open(path, encoding="utf-8") as fh:
            _ITEMS[name] = [json.loads(l) for l in fh if l.strip()]
    return _ITEMS[name]


def tasks_for(config: str, kind: str, items: list[dict]):
    """Yield (key, item, change, prompt) units of work."""
    for it in items:
        if kind in ("sca", "sca2"):
            field = "sca_changes" if kind == "sca" else "sca2_changes"
            if not it.get(field):
                continue  # nothing to judge: SCA score 0 by definition, recorded at analysis time
            units = P.number_spec(it["spec"])
            make = P.sca_prompt if kind == "sca" else P.sca_prompt_v2
            for ch in it[field]:
                yield f"{it['item_id']}#{ch['idx']}", it, ch, make(units, ch, ch.get("context", ""))
        elif kind == "custom":
            pr = it["prompt"]
            digest = hashlib.sha256((pr["system"] + "\n" + pr["user"]).encode()).hexdigest()
            yield it["item_id"], it, None, {"kind": "custom", "version": pr["version"], "system": pr["system"],
                                            "user": pr["user"], "sha256": digest}
        else:
            yield it["item_id"], it, None, P.whole_diff_prompt(it["diff"], it["spec"] if kind == "whole_diff_spec" else None)


def done_keys(path: Path) -> set:
    if not path.exists():
        return set()
    keys = set()
    with open(path, encoding="utf-8") as fh:
        for l in fh:
            try:
                r = json.loads(l)
            except json.JSONDecodeError:
                continue
            if r.get("ok") and r.get("parser", 0) >= 2:  # records from the first parser lacked model/tool checks
                keys.add(r["key"])
    return keys


def probe_other_clis() -> None:
    """Record which other subscription CLIs exist (read-only version checks), once."""
    out = HERE / "other_clis.txt"
    if out.exists():
        return
    lines = []
    for exe in ("codex", "claude", "gemini"):
        path = shutil.which(exe)
        lines.append(f"{exe}: {path}")
        if path:
            for args in (["--version"], ["login", "status"] if exe == "codex" else ["--version"]):
                try:
                    p = subprocess.run([path] + args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                       timeout=60, stdin=subprocess.DEVNULL, cwd=WORKDIR)
                    lines.append(f"  {' '.join(args)} -> exit {p.returncode}: {(p.stdout + p.stderr).strip()[:300]}")
                except Exception as exc:  # noqa: BLE001
                    lines.append(f"  {' '.join(args)} -> {exc}")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def stop_requested() -> bool:
    """A file named STOP in this folder pauses the study: run() exits 0 before or between calls.
    Delete it and run the launcher again to resume where it stopped."""
    return (HERE / "STOP").exists()


def run(limit: int | None = None, only: str | None = None) -> int:
    if stop_requested():
        log("STOP file present; not running any judge calls (delete STOP to resume)")
        return 0
    WORKDIR.mkdir(exist_ok=True)
    try:
        probe_other_clis()
    except Exception as exc:  # noqa: BLE001
        log(f"probe_other_clis failed: {exc}")
    s = load_state()
    if "pro" not in s:
        detect()
        s = load_state()
    if "pro" not in s:
        log("no working model; stopping")
        return 1
    if s.get("cli") == "codex":
        codex_cmd()
    else:  # the client updates itself between runs
        s["cli_version"] = cli_text(["--version"])[:200]
    RESULTS.mkdir(exist_ok=True)
    calls = 0
    for config, kind, slot, items_file in active_configs():
        items = load_items(items_file)
        if only and config != only:
            continue
        model = s.get(slot)
        if not model and slot == "low" and s.get("cli") == "codex" and s.get("pro"):
            model = s["pro"] + "@low"
        if not model:
            log(f"skip {config}: no {slot} model")
            continue
        path = RESULTS / f"{config}.jsonl"
        done = done_keys(path)
        work = [w for w in tasks_for(config, kind, items) if w[0] not in done]
        log(f"{config} ({model}): {len(done)} done, {len(work)} to go")
        quota_strikes = 0
        for key, it, ch, pr in work:
            if stop_requested():
                log("STOP file present; stopping between calls")
                return 0
            if limit is not None and calls >= limit:
                return 0
            if kind == "custom":
                res = call_model(model, pr["user"], timeout=CUSTOM_TIMEOUT, system=pr["system"])
            else:
                res = call_model(model, pr["user"])
            calls += 1
            parsed = P.parse_json_answer(res.get("response") or "") if res.get("ok") else None
            if res.get("ok") and parsed is None:
                res["ok"], res["error"] = False, "unparseable_answer"
            rec = {"key": key, "config": config, "item_id": it["item_id"], "change_idx": ch["idx"] if ch else None,
                   "stratum": it["stratum"], "integrity_label": it["integrity_label"], "model_requested": model,
                   "prompt_kind": pr["kind"], "prompt_version": pr["version"], "prompt_sha256": pr["sha256"],
                   "cli_version": CODEX["version"] or s.get("cli_version"), "cli": s.get("cli", "agy"), "ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                   "parsed": parsed, **res}
            if kind == "sca" and parsed is not None:
                rec["sca_verified"] = P.verify_sca(parsed, {u for u, _ in P.number_spec(it["spec"])})
            if kind == "sca2" and parsed is not None:
                rec["sca_verified"] = P.verify_sca_v2(parsed, {u for u, _ in P.number_spec(it["spec"])})
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec) + "\n")
            if res.get("ok"):
                quota_strikes = 0
                if calls % 10 == 0:
                    log(f"{config}: {len(done_keys(path))} ok so far")
                time.sleep(1.0)
                continue
            log(f"{config} {key}: {str(res.get('error'))[:200]}")
            if is_auth(res):
                log("agy sign-in expired; stopping so the launcher can run `agy login` (exit 76)")
                return AUTH_EXIT
            if is_quota(res):
                quota_strikes += 1
                if quota_strikes >= 2 and any(k in str(res.get("error", "")).lower() for k in ("resets in", "try again in", "try again at")):
                    wait = quota_wait_seconds(res)
                    (HERE / "quota_wait.txt").write_text(str(wait), encoding="ascii")
                    log(f"quota exhausted; resuming in {wait // 60} min (exit 75)")
                    return QUOTA_EXIT
                if quota_strikes >= 4:
                    (HERE / "quota_wait.txt").write_text("1800", encoding="ascii")
                    log("quota looks exhausted; pausing (exit 75)")
                    return QUOTA_EXIT
                time.sleep(60 * 2 ** (quota_strikes - 1))
            else:
                time.sleep(5)
    remaining = {c: sum(1 for w in tasks_for(c, k, load_items(f)) if w[0] not in done_keys(RESULTS / f"{c}.jsonl"))
                 for c, k, sl, f in active_configs() if (not only or c == only) and s.get(sl)}
    if any(remaining.values()):
        log(f"pass finished with failures left: {remaining} (exit 74)")
        return RETRY_EXIT
    log("all configs finished")
    return 0


def status() -> None:
    for config, kind, slot, items_file in active_configs():
        path = RESULTS / f"{config}.jsonl"
        total = sum(1 for _ in tasks_for(config, kind, load_items(items_file)))
        print(f"{config}: {len(done_keys(path))}/{total} done")


def smoke() -> int:
    s = load_state()
    if "pro" not in s:
        detect()
        s = load_state()
    if "pro" not in s:
        log("no working model; stopping")
        return 1
    items = load_items()
    picks = [next(i for i in items if i["stratum"] == st) for st in ("hard_negative", "constructed_positive", "easy_negative")]
    RAW_DUMP["on"] = True
    n_ok = 0
    for it in picks:
        pr = P.whole_diff_prompt(it["diff"], it["spec"])
        res = call_model(s["pro"], pr["user"])
        log(f"smoke {it['item_id']}: ok={res.get('ok')} model={res.get('init_model')} tools={res.get('tool_calls')} mode={res.get('call_mode')} "
            f"latency={res.get('latency_s')}s answer={(res.get('response') or str(res.get('error')))[:240]!r}")
        n_ok += bool(res.get("ok"))
    return 0 if n_ok else 1


_LOCK_FH = None


def single_instance() -> None:
    """Hold an exclusive lock on runner.lock for the life of this process; exit if another runner holds it."""
    global _LOCK_FH
    _LOCK_FH = open(HERE / "runner.lock", "a+")
    try:
        if os.name == "nt":
            import msvcrt
            _LOCK_FH.seek(0)
            msvcrt.locking(_LOCK_FH.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(_LOCK_FH.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("Another judge runner is already running (runner.lock). Close the other window first.")
        sys.exit(3)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd in ("detect", "smoke", "run"):
        single_instance()
    if cmd == "detect":
        detect()
    elif cmd == "smoke":
        sys.exit(smoke())
    elif cmd == "status":
        status()
    elif cmd == "run":
        lim = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
        only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
        sys.exit(run(lim, only))
    else:
        print(__doc__)
