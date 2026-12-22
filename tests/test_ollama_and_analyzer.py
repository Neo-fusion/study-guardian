"""Tests for Ollama client JSON parsing and ActivityAnalyzer."""

from study_guardian.ai.ollama_client import OllamaClient, ScreenAnalysisResult, extract_json_object
from study_guardian.config import AppConfig
from study_guardian.monitor.activity_analyzer import ActivityAnalyzer


def test_extract_json_object_handles_markdown_fences():
    raw = """Here is the result:
```json
{
  "status": "distracted",
  "confidence": 0.92,
  "activity_summary": "Scrolling Reddit memes",
  "reason": "Social media feed open",
  "nudge_message": "Close Reddit and return to Calculus."
}
```"""
    parsed = extract_json_object(raw)
    assert parsed["status"] == "distracted"
    assert parsed["confidence"] == 0.92


class _FakeOllama(OllamaClient):
    def __init__(self, result: ScreenAnalysisResult):
        super().__init__()
        self._result = result
        self.called = False

    def analyze_screen(self, image_base64, study_topic, window_title, vision_model):
        self.called = True
        return self._result


def test_activity_analyzer_privacy_and_rules(tmp_path):
    cfg = AppConfig(data_dir=str(tmp_path), current_study_topic="Algorithms")
    fake_ollama = _FakeOllama(
        ScreenAnalysisResult("studying", 0.9, "Coding Python", "IDE open", "")
    )

    # Privacy exclusion skips screen capture & VLM
    analyzer_priv = ActivityAnalyzer(
        cfg,
        ollama=fake_ollama,
        window_title_fn=lambda: "Bitwarden Password Manager",
        capture_fn=lambda **_: ("fakeb64", None),
    )
    out = analyzer_priv.check_now()
    assert out.status == "paused_private"
    assert not fake_ollama.called

    # Blacklist triggers immediate distraction without calling VLM
    analyzer_black = ActivityAnalyzer(
        cfg,
        ollama=fake_ollama,
        window_title_fn=lambda: "Steam - Store",
        capture_fn=lambda **_: ("fakeb64", None),
    )
    out_black = analyzer_black.check_now()
    assert out_black.status == "distracted"
    assert out_black.source == "rule_blacklist"
    assert not fake_ollama.called

    # Unmatched window falls back to local VLM
    analyzer_vlm = ActivityAnalyzer(
        cfg,
        ollama=fake_ollama,
        window_title_fn=lambda: "Google Chrome - MIT OCW",
        capture_fn=lambda **_: ("fakeb64", None),
    )
    out_vlm = analyzer_vlm.check_now()
    assert out_vlm.status == "studying"
    assert out_vlm.source == "vlm"
    assert fake_ollama.called
