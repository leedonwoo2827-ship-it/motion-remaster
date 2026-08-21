@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

REM Plain ASCII only in this file, on purpose. A Korean-locale cmd.exe parses
REM .bat files in the system codepage (CP949), not UTF-8. Same rule as run.bat.

echo == motion-remaster setup ==
echo.

echo [1/4] checking python

REM Find a python that actually RUNS, and is 3.10+. Two traps here:
REM   - the Microsoft Store app-execution-alias stub sits on PATH and answers
REM     "where python", then prints "Python was not found..." and fails.
REM   - a real install done without "Add python.exe to PATH" is invisible to
REM     PATH but perfectly usable, so look in the standard folders too.
REM :try below runs each candidate and accepts only one that reports 3.10+.
set "PYEXE="

for /f "delims=" %%p in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do call :try "%%p"
for /f "delims=" %%p in ('python -c "import sys;print(sys.executable)" 2^>nul') do call :try "%%p"
for /f "delims=" %%p in ('python3 -c "import sys;print(sys.executable)" 2^>nul') do call :try "%%p"

REM Nothing usable on PATH - sweep the standard install locations.
call :tryglob "%LOCALAPPDATA%\Programs\Python"
call :tryglob "%ProgramFiles%"
call :tryglob "%ProgramFiles(x86)%"
call :tryglob "C:"

if not defined PYEXE (
  echo.
  echo [ERROR] No working Python 3.10+ found.
  echo.
  echo   Tried: py -3, python, python3, and a scan of
  echo     %LOCALAPPDATA%\Programs\Python
  echo     %ProgramFiles%   and   C:\Python3x
  echo.
  echo   "where python" says:
  where python 2>nul || echo     ^(not on PATH at all^)
  echo.
  echo   If that path ends in WindowsApps, it is a Microsoft Store app
  echo   execution alias - a stub, not Python. Fix with either of these:
  echo.
  echo     a^) Install Python 3.10+ from https://www.python.org/downloads/
  echo        and TICK "Add python.exe to PATH" in the installer.
  echo     b^) Settings ^> Apps ^> Advanced app settings ^>
  echo        App execution aliases ^> turn OFF python.exe and python3.exe
  echo.
  goto :fail
)

echo        using Python !PYVER! at !PYEXE!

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

REM ---------------------------------------------------------------------
REM :tryglob <parent> - test every <parent>\Python3*\python.exe under it.
:tryglob
if defined PYEXE goto :eof
if "%~1"=="" goto :eof
for /f "delims=" %%d in ('dir /b /ad "%~1\Python3*" 2^>nul') do call :try "%~1\%%d\python.exe"
goto :eof

REM :try <path to python.exe> - accept only if it runs and reports 3.10+.
:try
if defined PYEXE goto :eof
if "%~1"=="" goto :eof
if not exist "%~1" goto :eof
set "TVER="
for /f "tokens=2" %%v in ('"%~1" -V 2^>^&1') do set "TVER=%%v"
if not defined TVER goto :eof
set "TMAJ=0"
set "TMIN=0"
for /f "tokens=1,2 delims=." %%a in ("!TVER!") do (
  set "TMAJ=%%a"
  set "TMIN=%%b"
)
set /a "TMAJ=TMAJ+0, TMIN=TMIN+0" >nul 2>&1
if !TMAJ! LSS 3 goto :eof
if !TMAJ! EQU 3 if !TMIN! LSS 10 (
  echo        [skip] Python !TVER! at %~1 is too old, need 3.10+
  goto :eof
)
set "PYEXE=%~1"
set "PYVER=!TVER!"
goto :eof

:fail
echo.
echo Setup did not finish. The message above says why.
pause
exit /b 1
