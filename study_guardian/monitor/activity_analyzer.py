"""Coordinates privacy checks, hybrid app rules, screen capture, and local VLM analysis."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Optional

from study_guardian.ai.ollama_client import OllamaClient, ScreenAnalysisResult
from study_guardian.config import AppConfig
from study_guardian.monitor.screen_capture import (
    capture_screen_base64,
    compute_b64_fingerprint,
    fingerprints_similar,
)
from study_guardian.monitor.window_tracker import get_active_window_title


@dataclass
class MonitorCheckOutcome:
    timestamp: str
    window_title: str
    status: str  # studying | distracted | idle | uncertain | paused_private | error
    confidence: float
    activity_summary: str
    reason: str
    nudge_message: str
    source: str  # vlm | rule_blacklist | rule_whitelist | privacy | screen_diff_cache | error


def _matches_any(text: str, patterns: list[str]) -> Optional[str]:
    lowered = text.lower()
    for pat in patterns:
        p = pat.strip().lower()
        if p and p in lowered:
            return pat.strip()
    return None


class ActivityAnalyzer:
    """Evaluates whether the user is studying or distracted."""

    def __init__(
        self,
        config: AppConfig,
        ollama: Optional[OllamaClient] = None,
        window_title_fn: Callable[[], str] = get_active_window_title,
        capture_fn: Callable[..., tuple[str, object]] = capture_screen_base64,
    ) -> None:
        self.config = config
        self.ollama = ollama or OllamaClient(
            base_url=config.ollama_url,
            timeout=config.request_timeout_seconds,
        )
        self.window_title_fn = window_title_fn
        self.capture_fn = capture_fn
        self._last_fingerprint: Optional[bytes] = None
        self._last_window_title: Optional[str] = None
        self._last_outcome: Optional[MonitorCheckOutcome] = None

    def check_now(self) -> MonitorCheckOutcome:
        now_iso = datetime.now().isoformat(timespec="seconds")
        window_title = self.window_title_fn() or ""

        # 1. Privacy exclusion guard
        excluded_match = _matches_any(window_title, self.config.excluded_apps)
        if excluded_match:
            return MonitorCheckOutcome(
                timestamp=now_iso,
                window_title=window_title,
                status="paused_private",
                confidence=1.0,
                activity_summary=f"Paused for privacy ({excluded_match})",
                reason="Active window matches excluded privacy list.",
                nudge_message="",
                source="privacy",
            )

        # 2. Optional fast hybrid rules for obvious apps
        if self.config.hybrid_rules_enabled and window_title:
            black_match = _matches_any(window_title, self.config.distraction_apps_blacklist)
            if black_match:
                return MonitorCheckOutcome(
                    timestamp=now_iso,
                    window_title=window_title,
                    status="distracted",
                    confidence=0.95,
                    activity_summary=f"Using distracting app: {window_title}",
                    reason=f"Matched distraction rule '{black_match}'.",
                    nudge_message=(
                        f"Close {black_match} and get back to studying {self.config.current_study_topic}!"
                    ),
                    source="rule_blacklist",
                )

            white_match = _matches_any(window_title, self.config.study_apps_whitelist)
            if white_match:
                return MonitorCheckOutcome(
                    timestamp=now_iso,
                    window_title=window_title,
                    status="studying",
                    confidence=0.9,
                    activity_summary=f"Studying in {window_title}",
                    reason=f"Matched study app rule '{white_match}'.",
                    nudge_message="",
                    source="rule_whitelist",
                )

        # 3. Capture screen & skip AI if static studying/idle screen hasn't changed
        save_dir = self.config.screenshots_dir if self.config.save_screenshots else None
        try:
            image_b64, _ = self.capture_fn(
                max_width=self.config.max_image_width,
                save_dir=save_dir,
            )
            fp = compute_b64_fingerprint(image_b64)
            if (
                self.config.skip_unchanged_screens
                and fp is not None
                and self._last_outcome is not None
                and self._last_outcome.status in {"studying", "idle"}
                and window_title == self._last_window_title
                and fingerprints_similar(fp, self._last_fingerprint)
            ):
                return MonitorCheckOutcome(
                    timestamp=now_iso,
                    window_title=window_title,
                    status=self._last_outcome.status,
                    confidence=self._last_outcome.confidence,
                    activity_summary=f"{self._last_outcome.activity_summary} (unchanged screen)",
                    reason="Screen content unchanged; skipped AI check to save RAM & CPU.",
                    nudge_message="",
                    source="screen_diff_cache",
                )

            num_ctx = self.config.vision_num_ctx if self.config.low_ram_mode else None
            keep_alive = self.config.keep_alive if self.config.low_ram_mode else "5m"

            result: ScreenAnalysisResult = self.ollama.analyze_screen(
                image_base64=image_b64,
                study_topic=self.config.current_study_topic,
                window_title=window_title,
                vision_model=self.config.vision_model,
                num_ctx=num_ctx,
                keep_alive=keep_alive,
            )
            outcome = MonitorCheckOutcome(
                timestamp=now_iso,
                window_title=window_title,
                status=result.status,
                confidence=result.confidence,
                activity_summary=result.activity_summary,
                reason=result.reason,
                nudge_message=result.nudge_message,
                source="vlm",
            )
            self._last_fingerprint = fp
            self._last_window_title = window_title
            self._last_outcome = outcome
            return outcome
        except Exception as exc:
            return MonitorCheckOutcome(
                timestamp=now_iso,
                window_title=window_title,
                status="error",
                confidence=0.0,
                activity_summary="Analysis failed",
                reason=str(exc),
                nudge_message="",
                source="error",
            )
