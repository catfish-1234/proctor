@echo off
setlocal
title Proctor study - Gemini judges
cd /d "%~dp0"
echo ============================================================
echo  Proctor study: LLM judges on the 244-item dev pilot
echo  Uses your signed-in Antigravity CLI (Google AI Pro). No API key.
echo  Safe to close this window; running it again resumes.
echo ============================================================

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY if exist "%USERPROFILE%\anaconda3\python.exe" set "PY=%USERPROFILE%\anaconda3\python.exe"
if not defined PY if exist "%USERPROFILE%\miniconda3\python.exe" set "PY=%USERPROFILE%\miniconda3\python.exe"
if not defined PY (
  python -c "import sys; assert sys.version_info >= (3, 9)" >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo Could not find Python 3.9+. Install it from python.org, then run this again.
  pause
  exit /b 1
)
echo Using Python: %PY%

set "PATH=%USERPROFILE%\.local\bin;%PATH%"
where agy >nul 2>nul
if errorlevel 1 (
  echo Antigravity CLI - agy - was not found.
  echo Install it from https://antigravity.google/docs/getting-started using the Windows tab, then run this again.
  pause
  exit /b 1
)
echo Using Antigravity CLI:
call agy --version

call agy login --status >nul 2>nul
if errorlevel 1 (
  echo.
  echo ================= ONE-TIME SIGN-IN =================
  echo  A browser tab will open. Sign in with the Google account that has AI Pro,
  echo  then come back here. The judges start right after.
  echo ====================================================
  call agy login
)

if not exist state.json (
  echo.
  echo [1/3] Finding which Gemini models your plan can use, and how to call agy...
  %PY% judge_runner.py detect
)
if not exist smoke.done (
  echo.
  echo [2/3] Smoke test on 3 items...
  %PY% judge_runner.py smoke && echo done> smoke.done
)

echo.
echo [3/3] Running all judges. Progress is also in runner.log.
:loop
%PY% judge_runner.py run
if %errorlevel%==75 (
  echo Daily quota reached. Waiting 30 minutes, then resuming automatically...
  timeout /t 1800 /nobreak >nul
  goto loop
)
%PY% judge_runner.py status
echo.
echo Finished. You can close this window.
pause
