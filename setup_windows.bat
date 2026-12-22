@echo off
setlocal enabledelayedexpansion

echo ============================================
echo   StudyGuardian - Windows 10/11 Setup
echo ============================================

python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python 3.10+ is required. Install it from https://www.python.org/downloads/
    pause
    exit /b 1
)

if not exist ".venv" (
    echo [1/4] Creating Python virtual environment...
    python -m venv .venv
)

echo [2/4] Installing Python dependencies...
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt

where ollama >nul 2>&1
if errorlevel 1 (
    echo [3/4] Ollama not found. Attempting install via winget...
    winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements
    if errorlevel 1 (
        echo [WARN] Please install Ollama manually from https://ollama.com/download/windows
        pause
        exit /b 1
    )
) else (
    echo [3/4] Ollama is already installed.
)

echo [4/4] Pulling local AI models (16GB RAM recommended: qwen2.5vl:7b + qwen2.5:7b)...
ollama pull qwen2.5vl:7b
ollama pull qwen2.5:7b

echo.
echo Setup complete! Double-click run_windows.bat to start StudyGuardian.
pause
