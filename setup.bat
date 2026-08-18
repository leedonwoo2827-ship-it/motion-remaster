@echo off
setlocal
cd /d "%~dp0"

echo == motion-remaster setup ==
echo.

where python >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python 3.10+ is required and was not found on PATH.
  goto :fail
)

where ffmpeg >nul 2>&1
if errorlevel 1 echo [WARN] ffmpeg not on PATH - audio cutting and baking will not work.

where node >nul 2>&1
if errorlevel 1 echo [WARN] Node.js not on PATH - cannot npm-install the claude CLI below.

echo [1/3] python env (.venv)
if not exist ".venv\Scripts\python.exe" python -m venv .venv
if errorlevel 1 (echo [ERROR] venv creation failed. & goto :fail)
".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt
if errorlevel 1 (echo [ERROR] dependency install failed. & goto :fail)

echo [2/3] claude CLI (subscription OAuth - no API key)
where claude >nul 2>&1
if errorlevel 1 (
  echo        installing @anthropic-ai/claude-code globally via npm ...
  call npm install -g @anthropic-ai/claude-code
)
where claude >nul 2>&1
if errorlevel 1 (
  echo        [WARN] claude CLI still not found - install Node.js and retry.
  goto :claude_done
)
echo        run "claude login" once if you have not already - this project
echo        never uses an API key, only the subscription login.
:claude_done

echo [3/3] done
echo.
echo Setup complete.
echo   1. Put your narration audio and slide PDF in the _context folder.
echo   2. See the docs folder for the full step-by-step guide.
echo   3. Start with run.bat to browse the work folder in a browser.
echo.
pause
exit /b 0

:fail
echo.
echo Setup did not finish. The message above says why.
pause
exit /b 1
