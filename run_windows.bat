@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Running setup_windows.bat first...
    call setup_windows.bat
)

start "" /B cmd /c "ollama serve >nul 2>&1"
".venv\Scripts\python.exe" main.py
