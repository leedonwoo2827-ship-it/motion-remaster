@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo [ERROR] Not set up yet. Run setup.bat first.
  echo.
  pause
  exit /b 1
)

REM Plain ASCII only in this file, on purpose. A Korean-locale cmd.exe parses
REM .bat files in the system codepage (CP949), not UTF-8, and that has
REM corrupted lines before in the sibling 260812 project's run.bat/lan-run.bat.
REM This file matches that fix: no non-ASCII bytes anywhere in it.

reg add "HKCU\Console\motion-remaster" /v QuickEdit /t REG_DWORD /d 0 /f >nul 2>&1

if "%MR_CONSOLE%"=="1" goto serve
set "MR_CONSOLE=1"
start "motion-remaster" cmd /k ""%~f0""
exit /b

:serve
set "PORT=8818"
if not "%MOTION_PORT%"=="" set "PORT=%MOTION_PORT%"

echo motion-remaster work folder  ^> http://localhost:%PORT%
echo.
echo   Same network (LAN):
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /C:"IPv4"') do (
  set "ip=%%a"
  echo     http://!ip: =!:%PORT%
)
echo.
echo   Drag a slide PDF and narration audio onto the page to start a new job.
echo   Past jobs live under output\ and stay browsable from the same page.
echo.
echo Press Ctrl+C to stop.
echo.

set "MOTION_PORT=%PORT%"
start "" "http://localhost:%PORT%"
".venv\Scripts\python.exe" "scripts\server.py"

echo.
echo Server stopped (exit code %ERRORLEVEL%).
pause
