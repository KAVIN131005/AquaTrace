@echo off
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 (
  python run_project.py
) else (
  py -3 run_project.py
)
if errorlevel 1 pause
