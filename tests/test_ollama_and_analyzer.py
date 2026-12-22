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
        self.calls = 0
        self.last_num_ctx = None
        self.last_keep_alive = None

    def analyze_screen(
        self,
        image_base64,
        study_topic,
        window_title,
        vision_model,
        num_ctx=2048,
        keep_alive=None,
    ):
        self.calls += 1
        self.last_num_ctx = num_ctx
        self.last_keep_alive = keep_alive
        return self._result

    @property
    def called(self) -> bool:
        return self.calls > 0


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

    # Unmatched window falls back to local VLM with low-RAM context/keep_alive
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
    assert fake_ollama.last_num_ctx == cfg.vision_num_ctx
    assert fake_ollama.last_keep_alive == cfg.keep_alive


def test_screen_diff_cache_skips_redundant_vlm_calls(tmp_path):
    from PIL import Image
    from study_guardian.monitor.screen_capture import encode_image_for_vlm

    img_b64 = encode_image_for_vlm(Image.new("RGB", (64, 64), color=(15, 30, 60)))
    cfg = AppConfig(data_dir=str(tmp_path), low_ram_mode=True, skip_unchanged_screens=True)
    fake_ollama = _FakeOllama(
        ScreenAnalysisResult("studying", 0.92, "Reading lecture PDF", "Textbook visible", "")
    )
    analyzer = ActivityAnalyzer(
        cfg,
        ollama=fake_ollama,
        window_title_fn=lambda: "Chrome - Lecture Notes",
        capture_fn=lambda **_: (img_b64, None),
    )

    first = analyzer.check_now()
    assert first.source == "vlm"
    assert fake_ollama.calls == 1

    second = analyzer.check_now()
    assert second.source == "screen_diff_cache"
    assert second.status == "studying"
    assert fake_ollama.calls == 1

