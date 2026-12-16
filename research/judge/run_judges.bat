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
set RETRIES=0
:loop
%PY% judge_runner.py run
set RC=%errorlevel%
if %RC%==75 goto quota
if %RC%==76 goto relogin
if %RC%==74 goto retry
goto done

:quota
set "WAIT=1800"
if exist quota_wait.txt set /p WAIT=<quota_wait.txt
echo Plan quota reached. Waiting %WAIT% seconds, then resuming automatically...
timeout /t %WAIT% /nobreak >nul
goto loop

:relogin
echo.
echo ================= SIGN-IN EXPIRED =================
echo  Antigravity needs you to sign in again. A browser tab will open.
echo  Sign in with the Google account that has AI Pro; the judges then resume.
echo ===================================================
call agy login
if errorlevel 1 (
  echo Sign-in did not finish. Press any key to try again.
  pause
)
goto loop

:retry
set /a RETRIES+=1
if %RETRIES% GTR 2 goto done
echo Some calls failed; running one more pass in 2 minutes...
timeout /t 120 /nobreak >nul
goto loop

:done
%PY% judge_runner.py status
echo.
echo Finished. You can close this window.
pause
