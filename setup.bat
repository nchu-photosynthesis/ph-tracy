@echo off
rem SPDX-License-Identifier: GPL-3.0-only
rem Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
rem Create .venv and install the packages (run once). For Windows.
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 -m venv .venv
) else (
  python -m venv .venv
)
if not exist ".venv\Scripts\python.exe" (
  echo Python 3 was not found. Install Python 3.10 or later from python.org.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
echo.
echo Done. Start the logger with start_logger.bat
pause
