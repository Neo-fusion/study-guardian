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

echo [4/4] Pulling lightweight student-friendly AI model (qwen3-vl:2b - only 1.9 GB, handles vision + notes + tests)...
ollama pull qwen3-vl:2b

echo.
echo Setup complete! Double-click run_windows.bat to start StudyGuardian.
echo (Optional: for 16GB+ GPU laptops, you can pull qwen3-vl:4b or qwen3-vl:8b and pick a preset in Settings.)
pause
