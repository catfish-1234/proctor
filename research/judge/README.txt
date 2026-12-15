Proctor study - LLM judge pilot (dev split, 244 items)

What it does
  Double-click run_judges.bat. It:
  1. finds which Gemini models your Google AI Pro plan can use (writes state.json),
  2. runs a 3-item smoke test,
  3. sends every pilot item to Gemini through the Antigravity CLI (agy) you are signed into, under four
     settings (M4_pro, M3_pro, SCA_pro, M4_flash), saving every answer in results\*.jsonl.
  If the daily quota runs out it waits 30 minutes and resumes on its own. Closing the window
  stops it; running it again picks up where it left off.

What it does NOT do
  No API key, no payments, no changes to your Antigravity settings. It runs agy in an empty
  folder (judge_workdir), puts the reviewer instructions (judge_system.md) at the top of each
  request, and throws away any answer where the agent used a tool, so only answers based on
  the given text count. gemini_settings.json is left over from the Gemini CLI attempt and is
  no longer used (Gemini CLI stopped serving Google AI Pro accounts in June 2026).
  The laptop must stay awake while it runs.

Files
  pilot_items.jsonl   244 study items (diffs + task text) from the dev split
  prompts.py          judge prompts (same as research/pipeline/prompts.py)
  judge_runner.py     the runner (standard-library Python only)
  runner.log          progress log
  results\            one JSONL file per judge setting
