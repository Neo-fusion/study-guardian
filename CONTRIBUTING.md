# Contributing to StudyGuardian

Contributions, bug reports, and ideas are welcome!

## Setting Up a Development Environment

### Windows
```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### Linux / macOS
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Running the Test Suite

Tests mock Ollama and external HTTP requests so they run quickly offline:

```bash
pytest -v
```

On Linux with `xvfb`, you can also verify that the CustomTkinter UI and forceful lock overlay launch cleanly:

```bash
xvfb-run -a python -c "import tempfile; from study_guardian.config import AppConfig; from study_guardian.ui.main_window import StudyGuardianApp; td=tempfile.TemporaryDirectory(); app=StudyGuardianApp(AppConfig(data_dir=td.name)); app._quit_app()"
```

## Pull Request Checklist

- Keep privacy defaults intact (`save_screenshots = False` by default).
- Add or update unit tests in `tests/` for any new ingestion, monitoring, or grading behavior.
- Ensure `pytest -v` passes before opening a pull request.
