@echo off
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 goto use_python
if "%~1"=="" (py -3 -X utf8 scripts\windows-stack.py up --build) else (py -3 -X utf8 scripts\windows-stack.py %*)
exit /b %errorlevel%
:use_python
where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.11.8 or newer is required. Install Python, then reopen this terminal.
  exit /b 1
)
if "%~1"=="" (python -X utf8 scripts\windows-stack.py up --build) else (python -X utf8 scripts\windows-stack.py %*)
exit /b %errorlevel%
