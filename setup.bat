@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

REM Plain ASCII only in this file, on purpose. A Korean-locale cmd.exe parses
REM .bat files in the system codepage (CP949), not UTF-8. Same rule as run.bat.

echo == motion-remaster setup ==
echo.

echo [1/4] checking python

REM Find a python that actually RUNS. "where python" is not enough: the
REM Microsoft Store app-execution-alias stub sits on PATH, answers "where",
REM then prints "Python was not found..." and fails when you run it.
REM Asking it to print sys.executable filters the stub out for free.
set "PYEXE="
for /f "delims=" %%p in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do set "PYEXE=%%p"
if not defined PYEXE (
  for /f "delims=" %%p in ('python -c "import sys;print(sys.executable)" 2^>nul') do set "PYEXE=%%p"
)

if not defined PYEXE (
  echo.
  echo [ERROR] No working Python found.
  echo.
  echo   If "python" opens the Microsoft Store, or prints
  echo   "Python was not found", that is an app execution alias, not Python.
  echo   Fix it with either of these:
  echo.
  echo     a^) Install Python 3.10+ from https://www.python.org/downloads/
  echo        and TICK "Add python.exe to PATH" in the installer.
  echo     b^) Settings ^> Apps ^> Advanced app settings ^>
  echo        App execution aliases ^> turn OFF python.exe and python3.exe
  echo.
  goto :fail
)

set "PYVER="
for /f "tokens=2" %%v in ('"!PYEXE!" -V 2^>^&1') do set "PYVER=%%v"
echo        found Python !PYVER! at !PYEXE!
set "PYMAJ=0"
set "PYMIN=0"
for /f "tokens=1,2 delims=." %%a in ("!PYVER!") do (
  set "PYMAJ=%%a"
  set "PYMIN=%%b"
)
set "PYOK=1"
if !PYMAJ! LSS 3 set "PYOK=0"
if !PYMAJ! EQU 3 if !PYMIN! LSS 10 set "PYOK=0"
if not "!PYOK!"=="1" (
  echo [ERROR] Python 3.10 or newer is required, this is !PYVER!.
  goto :fail
)

where ffmpeg >nul 2>&1
if errorlevel 1 echo        [WARN] ffmpeg not on PATH - audio cutting and baking will not work.

where node >nul 2>&1
if errorlevel 1 echo        [WARN] Node.js not on PATH - cannot npm-install the claude CLI below.

echo.
echo [2/4] python env (.venv)
if not exist ".venv\Scripts\python.exe" (
  echo        creating .venv ...
  "!PYEXE!" -m venv .venv
)
REM Check the result, not the errorlevel. errorlevel here can be stale from an
REM earlier command when the venv already existed and nothing new ran.
if not exist ".venv\Scripts\python.exe" (
  echo.
  echo [ERROR] venv creation failed - the python message above says why.
  echo         Common causes:
  echo           - the "venv" module is missing from a stripped-down install
  echo           - antivirus or a company policy blocked writing into .venv
  echo           - this folder is read-only or synced by OneDrive mid-write
  echo         Try: rmdir /s /q .venv   then run setup.bat again.
  goto :fail
)
set "VPY=.venv\Scripts\python.exe"

echo.
echo [3/4] dependencies
"%VPY%" -m pip install --quiet --upgrade pip
"%VPY%" -m pip install --quiet -r requirements.txt
if errorlevel 1 (
  echo        first attempt failed - retrying with full output so you can see why:
  echo.
  "%VPY%" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo.
    echo [ERROR] dependency install failed - see the pip output above.
    goto :fail
  )
)
echo        ok

echo.
echo [4/4] claude CLI (subscription OAuth - no API key)
where claude >nul 2>&1
if errorlevel 1 (
  echo        installing @anthropic-ai/claude-code globally via npm ...
  call npm install -g @anthropic-ai/claude-code
)
where claude >nul 2>&1
if errorlevel 1 (
  echo        [WARN] claude CLI still not found - install Node.js and retry.
) else (
  echo        run "claude login" once if you have not already - this project
  echo        never uses an API key, only the subscription login.
)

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
