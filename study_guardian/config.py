"""Configuration management for StudyGuardian."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List


DEFAULT_DATA_DIR = Path.home() / ".study_guardian"


MODEL_PRESETS = {
    "Student Saver (8GB+ RAM — 1.9 GB)": ("qwen3-vl:2b", "qwen3-vl:2b"),
    "Balanced (16GB RAM — 3.3 GB)": ("qwen3-vl:4b", "qwen3-vl:4b"),
    "High Accuracy (Dedicated GPU — 6.2 GB)": ("qwen3-vl:8b", "qwen3-vl:8b"),
}


@dataclass
class AppConfig:
    ollama_url: str = "http://localhost:11434"
    vision_model: str = "qwen3-vl:2b"
    text_model: str = "qwen3-vl:2b"
    check_interval_seconds: int = 30
    grace_checks_before_popup: int = 2
    popup_cooldown_seconds: int = 15
    require_quiz_to_unlock: bool = False
    play_sound_alerts: bool = True
    save_screenshots: bool = False
    hybrid_rules_enabled: bool = True
    low_ram_mode: bool = True
    skip_unchanged_screens: bool = True
    vision_num_ctx: int = 2048
    text_num_ctx: int = 4096
    keep_alive: str = "20s"
    max_image_width: int = 960
    request_timeout_seconds: int = 90
    current_study_topic: str = "General Studying"
    data_dir: str = str(DEFAULT_DATA_DIR)
    excluded_apps: List[str] = field(
        default_factory=lambda: [
            "1password",
            "bitwarden",
            "keepass",
            "lastpass",
            "password",
            "bank",
            "windows security",
        ]
    )
    study_apps_whitelist: List[str] = field(
        default_factory=lambda: [
            "anki",
            "obsidian",
            "notion",
            "sumatrapdf",
            "adobe acrobat",
            "onenote",
            "khan academy",
            "coursera",
            "studyguardian",
        ]
    )
    distraction_apps_blacklist: List[str] = field(
        default_factory=lambda: [
            "steam",
            "epic games",
            "valorant",
            "league of legends",
            "minecraft",
            "roblox",
            "netflix",
            "twitch",
            "tiktok",
            "instagram",
        ]
    )

    @property
    def data_path(self) -> Path:
        path = Path(self.data_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def db_path(self) -> Path:
        return self.data_path / "study_guardian.db"

    @property
    def materials_dir(self) -> Path:
        path = self.data_path / "materials"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def notes_dir(self) -> Path:
        path = self.data_path / "notes"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def screenshots_dir(self) -> Path:
        path = self.data_path / "screenshots"
        path.mkdir(parents=True, exist_ok=True)
        return path


def get_config_path(data_dir: Path | str | None = None) -> Path:
    base = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
    base.mkdir(parents=True, exist_ok=True)
    return base / "config.json"


def load_config(config_path: Path | str | None = None) -> AppConfig:
    path = Path(config_path) if config_path else get_config_path()
    if not path.exists():
        cfg = AppConfig(data_dir=str(path.parent))
        save_config(cfg, path)
        return cfg

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        defaults = asdict(AppConfig())
        merged = {**defaults, **{k: v for k, v in raw.items() if k in defaults}}
        return AppConfig(**merged)
    except (json.JSONDecodeError, TypeError, OSError):
        return AppConfig(data_dir=str(path.parent))


def save_config(config: AppConfig, config_path: Path | str | None = None) -> Path:
    path = Path(config_path) if config_path else get_config_path(config.data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(config), indent=2), encoding="utf-8")
    return path
