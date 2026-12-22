# StudyGuardian

> **100% local AI study monitor, forceful focus coach, and study notes/test generator for Windows 10/11 — powered by [Ollama](https://ollama.com).**

StudyGuardian runs quietly on your laptop, periodically checks your screen using a local Vision-Language Model (`qwen2.5vl:7b`), tells you whether you are **studying** or **distracted**, **forcefully reminds you** if you ignore gentle warnings, and turns your **uploaded files or internet-fetched articles** into structured study notes and interactive practice tests.

---

## Key Features

### 1. Local AI Screen Monitor
- Captures your screen in memory and pairs it with your active window title (`ctypes.windll.user32` on Windows).
- Sends the frame to your **local Ollama vision model** (`qwen2.5vl:7b`)—no screenshots leave your laptop.
- Classifies your activity (`studying`, `distracted`, `idle`, `uncertain`) and summarizes what you are actually doing.
- **Privacy-first defaults:** Screenshots are **never saved to disk** unless you enable debugging in Settings, and sensitive windows (password managers, banking) are automatically skipped.

### 2. Escalating Forceful Reminders
When you drift away from your study topic, StudyGuardian escalates across consecutive checks:
1. **Level 1 (First catch):** Native Windows 10/11 desktop notification.
2. **Level 2 (Still distracted):** Urgent persistent toast notification + audible alert beep.
3. **Level 3 (Ignored warnings):** **Always-on-top fullscreen focus intervention overlay** showing what the AI caught you doing, a cooldown timer before unlocking, and optional **Quiz-to-Unlock** using questions from your own notes.
- Minimizes to the Windows system tray while guarding in the background.

### 3. Study Notes & Practice Test Generator
- **Import local materials:** `.pdf`, `.docx`, `.txt`, `.md`, `.html`, and images (`.png`, `.jpg`, `.webp` OCR via your local vision model).
- **Fetch from the internet:** Search Wikipedia + DuckDuckGo directly inside the app, or paste any webpage URL, online PDF URL, or YouTube lecture link (extracts transcripts).
- **AI Notes Studio:** Generates structured Markdown study notes saved locally to `~/.study_guardian/notes/`.
- **Interactive Quiz Arena:** Generates Multiple Choice, True/False, and Short Answer tests with instant grading and explanations.

---

## Quick Start (Windows 10 / 11)

### Prerequisites
- **Windows 10 or Windows 11**
- **Python 3.10+** ([Download Python](https://www.python.org/downloads/) — check **"Add Python to PATH"** during install)
- **16 GB RAM recommended** (8 GB RAM works with smaller `3b` models — see below)

### Step-by-Step Setup

1. **Download this project**
   - Click the green **`<> Code`** button on GitHub → **Download ZIP** and extract it, **or** run:
     ```bat
     git clone https://github.com/Neo-fusion/study-guardian.git
     cd study-guardian
     ```
2. **Run the one-time setup script**
   - Double-click **`setup_windows.bat`** (or run it in Command Prompt).
   - It automatically creates `.venv`, installs dependencies, installs Ollama via `winget` if missing, and downloads `qwen2.5vl:7b` + `qwen2.5:7b`.
3. **Launch StudyGuardian**
   - Double-click **`run_windows.bat`**.

> **Safety Shortcut:** If the fullscreen focus popup appears and you need an immediate exit, press **`Ctrl + Shift + Q`**.

---

## Choosing Local Models by Laptop Specs

You can change models anytime in the **Settings** tab inside the app (just run `ollama pull <model>` first):

| Laptop Specs | Vision Model (Screen Check) | Text Model (Notes & Quizzes) |
|---|---|---|
| **8 GB RAM / CPU only** | `qwen2.5vl:3b` or `moondream` | `qwen2.5:3b` |
| **16 GB RAM / Mid GPU (Default)** | `qwen2.5vl:7b` | `qwen2.5:7b` |
| **32+ GB RAM / Strong GPU** | `qwen2.5vl:7b` or `gemma3:12b` | `qwen2.5:14b` |

---

## Project Structure

```text
study-guardian/
├── main.py                              # Application entry point
├── setup_windows.bat                    # One-click Windows setup + Ollama model download
├── run_windows.bat                      # Launches Ollama & StudyGuardian GUI
├── requirements.txt                     # Python dependencies
├── pyproject.toml                       # Package & pytest configuration
├── ARCHITECTURE.md                      # How the system works under the hood
├── CONTRIBUTING.md                      # Guide for contributors & running tests
├── study_guardian/
│   ├── config.py                        # AppConfig & JSON settings persistence
│   ├── study_service.py                 # High-level notes, quiz generation & grading
│   ├── ai/
│   │   ├── ollama_client.py             # Local Ollama REST client (vision, text, OCR)
│   │   └── prompts.py                   # System & user prompts for AI tasks
│   ├── ingestion/
│   │   ├── file_loader.py               # PDF, DOCX, TXT, MD, HTML & image OCR loader
│   │   └── web_fetcher.py               # Wikipedia/Web search, article, PDF & YouTube fetcher
│   ├── monitor/
│   │   ├── screen_capture.py            # Fast in-memory screen capture & resizing
│   │   ├── window_tracker.py            # Active window title detection (Win32 / macOS / Linux)
│   │   ├── activity_analyzer.py         # Privacy filter + app rules + VLM check
│   │   ├── escalation.py                # 3-level escalating reminder state machine
│   │   └── notifier.py                  # Windows toast notifications & sound alerts
│   ├── storage/
│   │   └── db.py                        # SQLite database for logs, materials, notes & quizzes
│   └── ui/
│       ├── main_window.py               # 6-tab CustomTkinter desktop interface
│       ├── lock_overlay.py              # Always-on-top fullscreen intervention popup
│       └── tray.py                      # System tray background icon
└── tests/                               # Automated pytest suite
```

---

## Troubleshooting

- **"Ollama: Offline" in the sidebar:** Open a terminal and run `ollama serve`, then click **Check Ollama** in the app.
- **Screen checks feel slow on CPU:** In **Settings**, increase **Check Interval** to `30`–`45` seconds and switch to `qwen2.5vl:3b`.
- **YouTube transcript fails:** Some videos disable captions/transcripts; try fetching a web article or Wikipedia page on the same topic instead.

---

## License

Released under the [MIT License](LICENSE).
