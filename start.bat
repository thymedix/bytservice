@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
py -3.12 -V >nul 2>&1
if not errorlevel 1 (
    py -3.12 start.py
    goto finish
)
py -3 -V >nul 2>&1
if not errorlevel 1 (
    py -3 start.py
    goto finish
)
python start.py
:finish
if errorlevel 1 pause
