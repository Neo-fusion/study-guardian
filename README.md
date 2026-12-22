# StudyGuardian

> **100% local AI study monitor, forceful focus coach, and study notes/test generator built for student laptops (8 GB – 16 GB RAM) — powered by [Ollama](https://ollama.com).**

StudyGuardian runs quietly on your laptop, periodically checks your screen using a compact 4-bit quantized Vision-Language Model (`qwen3-vl:2b`, only **1.9 GB**), tells you whether you are **studying** or **distracted**, **forcefully reminds you** if you ignore gentle warnings, and turns your **uploaded files or internet-fetched articles** into structured study notes and interactive practice tests.

---

## Built for Student Laptops (Low-RAM Optimizations)

- **Single tiny 1.9 GB model (`qwen3-vl:2b`):** Handles screen checking, image OCR, notes, and quizzes—no need to download two separate 5+ GB models.
- **On-demand RAM unloading (`keep_alive: 20s`):** Frees the AI model from RAM shortly after each check so your browser, PDF reader, or IDE keeps its memory.
- **Per-task context sizing (`num_ctx`):** Uses a compact `2048`-token window for screen checks (saving gigabytes of KV-cache RAM) and only expands to `4096` tokens when generating notes/quizzes.
- **Zero-RAM static screen skip:** If your active window and screen pixels haven't changed (e.g., reading a textbook page), StudyGuardian skips waking up the AI model completely.

---

## Key Features

### 1. Local AI Screen Monitor
- Captures your screen in memory and pairs it with your active window title (`ctypes.windll.user32` on Windows).
- Sends the frame to your **local Ollama vision model** (`qwen3-vl:2b`)—no screenshots leave your laptop.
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
- **8 GB+ RAM** (works smoothly on everyday student laptops without a dedicated GPU!)

### Step-by-Step Setup

1. **Download this project**
   - Click the green **`<> Code`** button on GitHub → **Download ZIP** and extract it, **or** run:
     ```bat
     git clone https://github.com/Neo-fusion/study-guardian.git
     cd study-guardian
     ```
2. **Run the one-time setup script**
   - Double-click **`setup_windows.bat`** (or run it in Command Prompt).
   - It automatically creates `.venv`, installs dependencies, installs Ollama via `winget` if missing, and downloads **`qwen3-vl:2b`** (1.9 GB).
3. **Launch StudyGuardian**
   - Double-click **`run_windows.bat`**.

> **Safety Shortcut:** If the fullscreen focus popup appears and you need an immediate exit, press **`Ctrl + Shift + Q`**.

---

## Choosing Local Models by Laptop Specs

You can switch presets anytime in **Settings → Quick Hardware Preset** (just run `ollama pull <model>` first):

| Preset / Laptop Specs | Model | Disk Size | Active RAM |
|---|---|---|---|
| **Student Saver (Default — 8 GB+ RAM / CPU)** | `qwen3-vl:2b` | ~1.9 GB | ~2.3 – 2.8 GB |
| **Balanced (16 GB RAM)** | `qwen3-vl:4b` | ~3.3 GB | ~3.8 – 4.5 GB |
| **High Accuracy (Dedicated GPU 8 GB+ VRAM)** | `qwen3-vl:8b` | ~6.2 GB | ~1.5 GB RAM + VRAM |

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
