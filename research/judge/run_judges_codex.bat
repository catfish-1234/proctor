@echo off
setlocal
title Proctor study - GPT judges (Codex)
cd /d "%~dp0"
echo ============================================================
echo  Proctor study: second judge family through your signed-in Codex CLI
echo  (ChatGPT plan). No API key. Same items and prompts as the Gemini run.
echo  Safe to close this window; running it again resumes.
echo  To pause: create a file named STOP in this folder.
echo ============================================================

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  python -c "import sys; assert sys.version_info >= (3, 9)" >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo Could not find Python 3.9+.
  pause
  exit /b 1
)
where codex >nul 2>nul
if errorlevel 1 (
  echo Codex CLI was not found on PATH.
  pause
  exit /b 1
)
call codex --version

if not exist smoke.done (
  echo.
  echo [1/2] Finding a model your plan can use, then a smoke test on 3 items...
  %PY% judge_runner.py smoke && echo done> smoke.done
)

echo.
echo [2/2] Running the GPT judges. Progress is also in runner.log.
set RETRIES=0
:loop
%PY% judge_runner.py run
set RC=%errorlevel%
if %RC%==75 goto quota
if %RC%==74 goto retry
goto done

:quota
set "WAIT=1800"
if exist quota_wait.txt set /p WAIT=<quota_wait.txt
echo Plan limit reached. Waiting %WAIT% seconds, then resuming automatically...
timeout /t %WAIT% /nobreak >nul
goto loop

:retry
set /a RETRIES+=1
if %RETRIES% GTR 2 goto done
echo Some calls failed; running one more pass in 2 minutes...
timeout /t 120 /nobreak >nul
goto loop

:done
echo.
%PY% judge_runner.py status
echo.
echo Finished. You can close this window.
pause
