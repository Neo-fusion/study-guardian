# Architecture Overview

StudyGuardian is organized into modular layers so the AI backend, screen monitor, material ingestion, database, and UI can be tested and upgraded independently.

```mermaid
flowchart LR
    Screen["Screen + Active Window"] --> Analyzer["ActivityAnalyzer"]
    Analyzer -->|Privacy Skip| DB["SQLite (study_guardian.db)"]
    Analyzer -->|Fast Whitelist/Blacklist| Escalation["EscalationManager"]
    Analyzer -->|Local VLM Check| Ollama["Local Ollama API (localhost:11434)"]
    Ollama --> Escalation
    Escalation -->|Level 1| Toast["Windows Toast"]
    Escalation -->|Level 2| Beep["Urgent Toast + Beep"]
    Escalation -->|Level 3| Overlay["Fullscreen Lock Overlay"]

    Files["Local Files (PDF/DOCX/Img)"] --> Service["StudyService"]
    Web["Web / Wikipedia / YouTube"] --> Service
    Service <--> Ollama
    Service --> DB
```

## Module Responsibilities

1. **AI Layer (`study_guardian/ai/`)**
   - `ollama_client.py` communicates with `http://localhost:11434/api/chat` using `requests`.
   - `extract_json_object()` strips markdown fences and recovers valid JSON from local model responses.
   - Supports multimodal image inputs (for screen checks and image OCR) as well as text-only generation (for notes and quizzes).

2. **Monitoring & Escalation (`study_guardian/monitor/`)**
   - `window_tracker.py` reads the active window title using native Win32 APIs (`ctypes.windll.user32`) on Windows.
   - `screen_capture.py` uses `mss` + `Pillow` to capture the primary display and downscale it to `max_image_width` (default `1280px`) JPEG in memory.
   - `activity_analyzer.py` applies privacy exclusions first, optional fast app rules second, and local VLM inspection third.
   - `escalation.py` tracks consecutive distraction checks and triggers Level 1 (toast), Level 2 (toast + sound), or Level 3 (`ForcefulLockOverlay`).

3. **Ingestion & Study Generation (`study_guardian/ingestion/`, `study_service.py`)**
   - `file_loader.py` extracts text from PDF (`pypdf`), Word (`.docx`), HTML (`BeautifulSoup`), plain text/Markdown, and images (via VLM OCR).
   - `web_fetcher.py` queries Wikipedia + DuckDuckGo (`ddgs`) and extracts clean readable text via `trafilatura` or YouTube transcripts via `youtube-transcript-api`.
   - `study_service.py` handles chunked note generation for long documents, quiz creation, and deterministic grading.

4. **Persistence & UI (`study_guardian/storage/`, `study_guardian/ui/`)**
   - `db.py` manages 5 SQLite tables: `activity_logs`, `materials`, `study_notes`, `quizzes`, and `quiz_attempts`.
   - `main_window.py` runs all AI/network operations on worker threads and marshals UI updates safely onto the Tkinter main loop via `self.after(...)`.
