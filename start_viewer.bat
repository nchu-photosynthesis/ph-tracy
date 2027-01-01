@echo off
rem SPDX-License-Identifier: GPL-3.0-only
rem Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
rem Open the viewer. A CSV file can be dropped onto this file.
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Run setup.bat first.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" -m phlog.launcher --view %1
