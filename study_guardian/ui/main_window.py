"""Main CustomTkinter desktop application for StudyGuardian."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any, Dict, List, Optional

import customtkinter as ctk

from study_guardian.ai.ollama_client import OllamaClient
from study_guardian.config import MODEL_PRESETS, AppConfig, load_config, save_config
from study_guardian.ingestion.web_fetcher import WebSearchResult
from study_guardian.monitor.activity_analyzer import ActivityAnalyzer, MonitorCheckOutcome
from study_guardian.monitor.escalation import EscalationAction, EscalationManager
from study_guardian.monitor.notifier import play_alert_sound, send_desktop_notification
from study_guardian.storage.db import StudyDatabase
from study_guardian.study_service import StudyService
from study_guardian.ui.lock_overlay import ForcefulLockOverlay
from study_guardian.ui.tray import TrayController


class StudyGuardianApp(ctk.CTk):
    """Main desktop GUI window."""

    def __init__(self, config: Optional[AppConfig] = None) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.config_data = config or load_config()
        self.db = StudyDatabase(self.config_data.db_path)
        self.ollama = OllamaClient(
            base_url=self.config_data.ollama_url,
            timeout=self.config_data.request_timeout_seconds,
        )
        self.analyzer = ActivityAnalyzer(self.config_data, ollama=self.ollama)
        self.escalation = EscalationManager(
            grace_checks_before_popup=self.config_data.grace_checks_before_popup
        )
        self.study_service = StudyService(self.config_data, self.db, ollama=self.ollama)

        self.monitoring = False
        self._monitor_stop_event = threading.Event()
        self._monitor_thread: Optional[threading.Thread] = None
        self._active_overlay: Optional[ForcefulLockOverlay] = None
        self._search_results: List[WebSearchResult] = []
        self._current_quiz: Optional[Dict[str, Any]] = None
        self._quiz_answer_vars: Dict[int, tk.StringVar] = {}

        self.title("StudyGuardian — Local AI Study Monitor & Tutor")
        self.geometry("1180x760")
        self.minsize(980, 640)
        self.protocol("WM_DELETE_WINDOW", self._on_close_window)

        self.tray = TrayController(
            on_show=lambda: self.after(0, self._restore_from_tray),
            on_toggle_monitor=lambda: self.after(0, self.toggle_monitoring),
            on_quit=lambda: self.after(0, self._quit_app),
        )
        self.tray.start()

        self._build_layout()
        self._refresh_ollama_status()
        self._refresh_dashboard_stats()
        self._refresh_materials_lists()
        self._refresh_notes_list()
        self._refresh_quizzes_list()
        self._refresh_activity_log()

    # ------------------------------------------------------------------
    # Layout & Navigation
    # ------------------------------------------------------------------

    def _build_layout(self) -> None:
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Sidebar
        sidebar = ctk.CTkFrame(self, width=220, corner_radius=0, fg_color="#111827")
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_rowconfigure(8, weight=1)

        ctk.CTkLabel(
            sidebar,
            text="StudyGuardian",
            font=ctk.CTkFont(size=22, weight="bold"),
            text_color="#60A5FA",
        ).grid(row=0, column=0, padx=20, pady=(24, 4), sticky="w")

        ctk.CTkLabel(
            sidebar,
            text="Local AI Study Coach",
            font=ctk.CTkFont(size=12),
            text_color="#9CA3AF",
        ).grid(row=1, column=0, padx=20, pady=(0, 20), sticky="w")

        self.nav_buttons: Dict[str, ctk.CTkButton] = {}
        tabs = [
            ("dashboard", "Dashboard"),
            ("materials", "Materials & Web"),
            ("notes", "Notes Studio"),
            ("quiz", "Quiz Arena"),
            ("logs", "Activity Log"),
            ("settings", "Settings"),
        ]
        for idx, (key, label) in enumerate(tabs, start=2):
            btn = ctk.CTkButton(
                sidebar,
                text=label,
                anchor="w",
                height=38,
                fg_color="transparent",
                hover_color="#1F2937",
                command=lambda k=key: self._show_tab(k),
            )
            btn.grid(row=idx, column=0, padx=14, pady=4, sticky="ew")
            self.nav_buttons[key] = btn

        # Ollama status card at bottom of sidebar
        status_card = ctk.CTkFrame(sidebar, fg_color="#1F2937", corner_radius=10)
        status_card.grid(row=9, column=0, padx=14, pady=14, sticky="ew")

        self.ollama_status_lbl = ctk.CTkLabel(
            status_card,
            text="Ollama: Checking...",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#FBBF24",
            anchor="w",
        )
        self.ollama_status_lbl.pack(fill="x", padx=12, pady=(10, 4))

        self.guard_badge_lbl = ctk.CTkLabel(
            status_card,
            text="Guard: Idle",
            font=ctk.CTkFont(size=12),
            text_color="#9CA3AF",
            anchor="w",
        )
        self.guard_badge_lbl.pack(fill="x", padx=12, pady=(0, 8))

        ctk.CTkButton(
            status_card,
            text="Check Ollama",
            height=28,
            fg_color="#374151",
            hover_color="#4B5563",
            command=self._refresh_ollama_status,
        ).pack(fill="x", padx=12, pady=(0, 10))

        # Main Content Container
        self.content_area = ctk.CTkFrame(self, fg_color="#0B1120", corner_radius=0)
        self.content_area.grid(row=0, column=1, sticky="nsew")
        self.content_area.grid_rowconfigure(0, weight=1)
        self.content_area.grid_columnconfigure(0, weight=1)

        self.frames: Dict[str, ctk.CTkFrame] = {
            "dashboard": self._build_dashboard_tab(),
            "materials": self._build_materials_tab(),
            "notes": self._build_notes_tab(),
            "quiz": self._build_quiz_tab(),
            "logs": self._build_logs_tab(),
            "settings": self._build_settings_tab(),
        }
        self._show_tab("dashboard")

    def _show_tab(self, name: str) -> None:
        for key, frame in self.frames.items():
            if key == name:
                frame.grid(row=0, column=0, sticky="nsew", padx=22, pady=20)
                self.nav_buttons[key].configure(fg_color="#1D4ED8")
            else:
                frame.grid_forget()
                self.nav_buttons[key].configure(fg_color="transparent")

    # ------------------------------------------------------------------
    # Tab 1: Dashboard
    # ------------------------------------------------------------------

    def _build_dashboard_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.content_area, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            frame,
            text="Focus Monitor Dashboard",
            font=ctk.CTkFont(size=24, weight="bold"),
        ).grid(row=0, column=0, sticky="w", pady=(0, 14))

        # Study Topic & Controls Card
        ctrl_card = ctk.CTkFrame(frame, fg_color="#111827", corner_radius=12)
        ctrl_card.grid(row=1, column=0, sticky="ew", pady=(0, 16))
        ctrl_card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            ctrl_card,
            text="What are you studying right now?",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).grid(row=0, column=0, columnspan=3, padx=18, pady=(16, 6), sticky="w")

        self.topic_entry = ctk.CTkEntry(
            ctrl_card,
            placeholder_text="e.g., Operating Systems - Virtual Memory, Organic Chemistry",
            height=40,
        )
        self.topic_entry.insert(0, self.config_data.current_study_topic)
        self.topic_entry.grid(row=1, column=0, padx=(18, 10), pady=(0, 16), sticky="ew")

        self.toggle_guard_btn = ctk.CTkButton(
            ctrl_card,
            text="Start Study Guard",
            height=40,
            width=170,
            fg_color="#16A34A",
            hover_color="#15803D",
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self.toggle_monitoring,
        )
        self.toggle_guard_btn.grid(row=1, column=1, padx=6, pady=(0, 16))

        ctk.CTkButton(
            ctrl_card,
            text="Check Screen Now",
            height=40,
            width=150,
            fg_color="#2563EB",
            hover_color="#1D4ED8",
            command=self._check_once_async,
        ).grid(row=1, column=2, padx=(6, 18), pady=(0, 16))

        # Stats Row
        stats_row = ctk.CTkFrame(frame, fg_color="transparent")
        stats_row.grid(row=2, column=0, sticky="ew", pady=(0, 16))
        for i in range(4):
            stats_row.grid_columnconfigure(i, weight=1)

        self.stat_focus_val = self._make_stat_card(stats_row, 0, "Focus Score Today", "100%")
        self.stat_studying_val = self._make_stat_card(stats_row, 1, "Studying Checks", "0")
        self.stat_distracted_val = self._make_stat_card(stats_row, 2, "Distracted Checks", "0")
        self.stat_lockouts_val = self._make_stat_card(stats_row, 3, "Forceful Popups", "0")

        # Live AI Observation Card
        obs_card = ctk.CTkFrame(frame, fg_color="#111827", corner_radius=12)
        obs_card.grid(row=3, column=0, sticky="nsew", pady=(0, 16))
        frame.grid_rowconfigure(3, weight=1)
        obs_card.grid_columnconfigure(0, weight=1)

        header_row = ctk.CTkFrame(obs_card, fg_color="transparent")
        header_row.grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 8))
        header_row.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header_row,
            text="Latest Screen Inspection",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).grid(row=0, column=0, sticky="w")

        self.live_status_badge = ctk.CTkLabel(
            header_row,
            text="IDLE",
            fg_color="#374151",
            corner_radius=8,
            padx=12,
            pady=4,
            font=ctk.CTkFont(size=12, weight="bold"),
        )
        self.live_status_badge.grid(row=0, column=1, sticky="e")

        self.obs_summary_lbl = ctk.CTkLabel(
            obs_card,
            text="Click 'Start Study Guard' or 'Check Screen Now' to let your local AI inspect your screen.",
            font=ctk.CTkFont(size=15),
            wraplength=760,
            justify="left",
            anchor="w",
        )
        self.obs_summary_lbl.grid(row=1, column=0, padx=18, pady=(4, 6), sticky="w")

        self.obs_detail_lbl = ctk.CTkLabel(
            obs_card,
            text="",
            font=ctk.CTkFont(size=13),
            text_color="#9CA3AF",
            wraplength=760,
            justify="left",
            anchor="w",
        )
        self.obs_detail_lbl.grid(row=2, column=0, padx=18, pady=(0, 16), sticky="w")

        footer_actions = ctk.CTkFrame(obs_card, fg_color="transparent")
        footer_actions.grid(row=3, column=0, padx=18, pady=(0, 16), sticky="w")

        ctk.CTkButton(
            footer_actions,
            text="Preview Forceful Popup",
            fg_color="#DC2626",
            hover_color="#B91C1C",
            command=self._preview_lock_popup,
        ).pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            footer_actions,
            text="Snooze 5 min",
            fg_color="#374151",
            hover_color="#4B5563",
            command=lambda: self._snooze_guard(5),
        ).pack(side="left")

        return frame

    def _make_stat_card(self, parent: ctk.CTkFrame, col: int, label: str, initial: str) -> ctk.CTkLabel:
        card = ctk.CTkFrame(parent, fg_color="#111827", corner_radius=12)
        card.grid(row=0, column=col, padx=6, sticky="ew")
        ctk.CTkLabel(card, text=label, font=ctk.CTkFont(size=12), text_color="#9CA3AF").pack(
            padx=14, pady=(12, 2), anchor="w"
        )
        val_lbl = ctk.CTkLabel(card, text=initial, font=ctk.CTkFont(size=24, weight="bold"))
        val_lbl.pack(padx=14, pady=(0, 12), anchor="w")
        return val_lbl

    # ------------------------------------------------------------------
    # Tab 2: Materials & Web Fetcher
    # ------------------------------------------------------------------

    def _build_materials_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.content_area, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(3, weight=1)

        ctk.CTkLabel(
            frame,
            text="Study Materials & Internet Fetcher",
            font=ctk.CTkFont(size=24, weight="bold"),
        ).grid(row=0, column=0, sticky="w", pady=(0, 12))

        # Top Action Row (Upload File / Fetch URL / Paste Text)
        top_card = ctk.CTkFrame(frame, fg_color="#111827", corner_radius=12)
        top_card.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        top_card.grid_columnconfigure(1, weight=1)

        ctk.CTkButton(
            top_card,
            text="Upload File (PDF / DOCX / TXT / Image)",
            height=38,
            command=self._upload_local_file,
        ).grid(row=0, column=0, padx=14, pady=12, sticky="w")

        self.url_entry = ctk.CTkEntry(
            top_card,
            placeholder_text="Paste webpage, online PDF, or YouTube lecture URL...",
            height=38,
        )
        self.url_entry.grid(row=0, column=1, padx=8, pady=12, sticky="ew")

        ctk.CTkButton(
            top_card,
            text="Fetch URL",
            height=38,
            width=110,
            command=self._fetch_url_async,
        ).grid(row=0, column=2, padx=(4, 14), pady=12)

        # Internet Search Row
        search_card = ctk.CTkFrame(frame, fg_color="#111827", corner_radius=12)
        search_card.grid(row=2, column=0, sticky="ew", pady=(0, 12))
        search_card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            search_card,
            text="Search Internet for Study Material (Wikipedia + Web)",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).grid(row=0, column=0, columnspan=2, padx=14, pady=(12, 6), sticky="w")

        self.web_query_entry = ctk.CTkEntry(
            search_card,
            placeholder_text="e.g., Dijkstra shortest path algorithm, Cellular respiration",
            height=36,
        )
        self.web_query_entry.grid(row=1, column=0, padx=(14, 8), pady=(0, 10), sticky="ew")

        ctk.CTkButton(
            search_card,
            text="Search Web",
            height=36,
            width=120,
            command=self._search_web_async,
        ).grid(row=1, column=1, padx=(4, 14), pady=(0, 10))

        self.search_results_box = ctk.CTkScrollableFrame(search_card, height=130, fg_color="#0F172A")
        self.search_results_box.grid(row=2, column=0, columnspan=2, padx=14, pady=(0, 12), sticky="ew")

        # Saved Materials Library
        lib_card = ctk.CTkFrame(frame, fg_color="#111827", corner_radius=12)
        lib_card.grid(row=3, column=0, sticky="nsew")
        lib_card.grid_columnconfigure(0, weight=1)
        lib_card.grid_rowconfigure(1, weight=1)

        lib_hdr = ctk.CTkFrame(lib_card, fg_color="transparent")
        lib_hdr.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 6))
        lib_hdr.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            lib_hdr,
            text="Saved Study Library",
            font=ctk.CTkFont(size=15, weight="bold"),
        ).grid(row=0, column=0, sticky="w")

        self.mat_status_lbl = ctk.CTkLabel(lib_hdr, text="", text_color="#93C5FD", font=ctk.CTkFont(size=12))
        self.mat_status_lbl.grid(row=0, column=1, sticky="e")

        self.materials_scroll = ctk.CTkScrollableFrame(lib_card, fg_color="#0F172A")
        self.materials_scroll.grid(row=1, column=0, padx=14, pady=(0, 14), sticky="nsew")

        return frame

    # ------------------------------------------------------------------
    # Tab 3: Notes Studio
    # ------------------------------------------------------------------

    def _build_notes_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.content_area, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(2, weight=1)

        ctk.CTkLabel(
            frame,
            text="AI Notes Studio",
            font=ctk.CTkFont(size=24, weight="bold"),
        ).grid(row=0, column=0, sticky="w", pady=(0, 12))

        gen_bar = ctk.CTkFrame(frame, fg_color="#111827", corner_radius=12)
        gen_bar.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        gen_bar.grid_columnconfigure(1, weight=1)

        self.notes_mat_var = tk.StringVar(value="Select material...")
        self.notes_mat_menu = ctk.CTkOptionMenu(gen_bar, variable=self.notes_mat_var, values=["No materials yet"], width=260)
        self.notes_mat_menu.grid(row=0, column=0, padx=14, pady=12)

        self.notes_hint_entry = ctk.CTkEntry(
            gen_bar,
            placeholder_text="Optional focus hint (e.g., exam formulas, key dates)...",
        )
        self.notes_hint_entry.grid(row=0, column=1, padx=8, pady=12, sticky="ew")

        self.gen_notes_btn = ctk.CTkButton(
            gen_bar,
            text="Generate Study Notes",
            fg_color="#2563EB",
            hover_color="#1D4ED8",
            command=self._generate_notes_async,
        )
        self.gen_notes_btn.grid(row=0, column=2, padx=(6, 14), pady=12)

        body = ctk.CTkFrame(frame, fg_color="transparent")
        body.grid(row=2, column=0, sticky="nsew")
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=3)
        body.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(body, fg_color="#111827", corner_radius=12)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left.grid_rowconfigure(1, weight=1)
        left.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(left, text="Saved Notes", font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, padx=12, pady=10, sticky="w"
        )
        self.notes_list_scroll = ctk.CTkScrollableFrame(left, fg_color="#0F172A")
        self.notes_list_scroll.grid(row=1, column=0, padx=10, pady=(0, 10), sticky="nsew")

        right = ctk.CTkFrame(body, fg_color="#111827", corner_radius=12)
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)

        note_hdr = ctk.CTkFrame(right, fg_color="transparent")
        note_hdr.grid(row=0, column=0, sticky="ew", padx=12, pady=10)
        note_hdr.grid_columnconfigure(0, weight=1)

        self.notes_status_lbl = ctk.CTkLabel(note_hdr, text="Select or generate notes.", text_color="#9CA3AF")
        self.notes_status_lbl.grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            note_hdr, text="Open Notes Folder", width=140, fg_color="#374151", command=self._open_notes_folder
        ).grid(row=0, column=1, sticky="e")

        self.notes_textbox = ctk.CTkTextbox(right, font=ctk.CTkFont(size=14), wrap="word")
        self.notes_textbox.grid(row=1, column=0, padx=12, pady=(0, 12), sticky="nsew")

        return frame

    # ------------------------------------------------------------------
    # Tab 4: Quiz Arena
    # ------------------------------------------------------------------

    def _build_quiz_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.content_area, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(2, weight=1)

        ctk.CTkLabel(
            frame,
            text="Practice Test & Quiz Arena",
            font=ctk.CTkFont(size=24, weight="bold"),
        ).grid(row=0, column=0, sticky="w", pady=(0, 12))

        gen_bar = ctk.CTkFrame(frame, fg_color="#111827", corner_radius=12)
        gen_bar.grid(row=1, column=0, sticky="ew", pady=(0, 12))

        self.quiz_mat_var = tk.StringVar(value="Select material...")
        self.quiz_mat_menu = ctk.CTkOptionMenu(gen_bar, variable=self.quiz_mat_var, values=["No materials yet"], width=230)
        self.quiz_mat_menu.pack(side="left", padx=12, pady=12)

        self.quiz_count_var = tk.StringVar(value="5")
        ctk.CTkOptionMenu(gen_bar, variable=self.quiz_count_var, values=["5", "8", "12"], width=80).pack(
            side="left", padx=6, pady=12
        )

        self.quiz_diff_var = tk.StringVar(value="medium")
        ctk.CTkOptionMenu(gen_bar, variable=self.quiz_diff_var, values=["easy", "medium", "hard"], width=110).pack(
            side="left", padx=6, pady=12
        )

        self.gen_quiz_btn = ctk.CTkButton(
            gen_bar,
            text="Generate Test",
            fg_color="#2563EB",
            hover_color="#1D4ED8",
            command=self._generate_quiz_async,
        )
        self.gen_quiz_btn.pack(side="left", padx=10, pady=12)

        self.quiz_status_lbl = ctk.CTkLabel(gen_bar, text="", text_color="#93C5FD")
        self.quiz_status_lbl.pack(side="left", padx=8)

        body = ctk.CTkFrame(frame, fg_color="transparent")
        body.grid(row=2, column=0, sticky="nsew")
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=3)
        body.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(body, fg_color="#111827", corner_radius=12)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left.grid_rowconfigure(1, weight=1)
        left.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(left, text="Saved Tests", font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=0, column=0, padx=12, pady=10, sticky="w"
        )
        self.quiz_list_scroll = ctk.CTkScrollableFrame(left, fg_color="#0F172A")
        self.quiz_list_scroll.grid(row=1, column=0, padx=10, pady=(0, 10), sticky="nsew")

        right = ctk.CTkFrame(body, fg_color="#111827", corner_radius=12)
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)

        self.quiz_title_lbl = ctk.CTkLabel(
            right, text="Generate or select a test to begin.", font=ctk.CTkFont(size=15, weight="bold")
        )
        self.quiz_title_lbl.grid(row=0, column=0, padx=14, pady=10, sticky="w")

        self.quiz_player_scroll = ctk.CTkScrollableFrame(right, fg_color="#0F172A")
        self.quiz_player_scroll.grid(row=1, column=0, padx=12, pady=(0, 10), sticky="nsew")

        self.submit_quiz_btn = ctk.CTkButton(
            right,
            text="Submit & Grade Test",
            fg_color="#16A34A",
            hover_color="#15803D",
            state="disabled",
            command=self._submit_quiz,
        )
        self.submit_quiz_btn.grid(row=2, column=0, padx=14, pady=(0, 12), sticky="e")

        return frame

    # ------------------------------------------------------------------
    # Tab 5: Activity Log
    # ------------------------------------------------------------------

    def _build_logs_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.content_area, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)

        hdr = ctk.CTkFrame(frame, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        hdr.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(hdr, text="Screen Activity Log", font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, sticky="w"
        )
        ctk.CTkButton(hdr, text="Refresh", width=100, command=self._refresh_activity_log).grid(
            row=0, column=1, sticky="e"
        )

        self.logs_scroll = ctk.CTkScrollableFrame(frame, fg_color="#111827")
        self.logs_scroll.grid(row=1, column=0, sticky="nsew")

        return frame

    # ------------------------------------------------------------------
    # Tab 6: Settings
    # ------------------------------------------------------------------

    def _build_settings_tab(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.content_area, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(frame, text="Settings", font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, sticky="w", pady=(0, 12)
        )

        scroll = ctk.CTkScrollableFrame(frame, fg_color="#111827")
        scroll.grid(row=1, column=0, sticky="nsew")
        scroll.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(scroll, text="Quick Hardware Preset", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, padx=16, pady=8, sticky="w"
        )
        self.set_preset_var = tk.StringVar(value=list(MODEL_PRESETS.keys())[0])
        ctk.CTkOptionMenu(
            scroll,
            variable=self.set_preset_var,
            values=list(MODEL_PRESETS.keys()),
            command=self._apply_model_preset,
        ).grid(row=0, column=1, padx=16, pady=8, sticky="ew")

        self.set_ollama_url = self._add_setting_entry(scroll, 1, "Ollama URL", self.config_data.ollama_url)
        self.set_vision_model = self._add_setting_entry(scroll, 2, "Vision Model", self.config_data.vision_model)
        self.set_text_model = self._add_setting_entry(scroll, 3, "Text Model", self.config_data.text_model)
        self.set_interval = self._add_setting_entry(
            scroll, 4, "Check Interval (seconds)", str(self.config_data.check_interval_seconds)
        )
        self.set_grace = self._add_setting_entry(
            scroll, 5, "Grace Checks Before Fullscreen Popup", str(self.config_data.grace_checks_before_popup)
        )
        self.set_cooldown = self._add_setting_entry(
            scroll, 6, "Popup Cooldown (seconds)", str(self.config_data.popup_cooldown_seconds)
        )
        self.set_keep_alive = self._add_setting_entry(
            scroll, 7, "Model Idle Unload (e.g., 20s or 0 for instant free)", self.config_data.keep_alive
        )
        self.set_excluded = self._add_setting_entry(
            scroll, 8, "Privacy Excluded Apps (comma-separated)", ", ".join(self.config_data.excluded_apps)
        )
        self.set_whitelist = self._add_setting_entry(
            scroll, 9, "Study Apps Whitelist (comma-separated)", ", ".join(self.config_data.study_apps_whitelist)
        )
        self.set_blacklist = self._add_setting_entry(
            scroll, 10, "Distraction Apps Blacklist (comma-separated)", ", ".join(self.config_data.distraction_apps_blacklist)
        )

        self.set_low_ram_var = tk.BooleanVar(value=self.config_data.low_ram_mode)
        ctk.CTkCheckBox(
            scroll,
            text="Low-RAM Student Mode (shrinks context window & unloads idle model RAM quickly)",
            variable=self.set_low_ram_var,
        ).grid(row=11, column=0, columnspan=2, padx=16, pady=8, sticky="w")

        self.set_skip_unchanged_var = tk.BooleanVar(value=self.config_data.skip_unchanged_screens)
        ctk.CTkCheckBox(
            scroll,
            text="Skip AI check when active window & screen pixels haven't changed (saves RAM & CPU)",
            variable=self.set_skip_unchanged_var,
        ).grid(row=12, column=0, columnspan=2, padx=16, pady=8, sticky="w")

        self.set_sound_var = tk.BooleanVar(value=self.config_data.play_sound_alerts)
        ctk.CTkCheckBox(scroll, text="Play sound alerts on distraction escalation", variable=self.set_sound_var).grid(
            row=13, column=0, columnspan=2, padx=16, pady=8, sticky="w"
        )

        self.set_quiz_unlock_var = tk.BooleanVar(value=self.config_data.require_quiz_to_unlock)
        ctk.CTkCheckBox(
            scroll,
            text="Require answering a study quiz question to dismiss fullscreen popup (when quizzes exist)",
            variable=self.set_quiz_unlock_var,
        ).grid(row=14, column=0, columnspan=2, padx=16, pady=8, sticky="w")

        self.set_hybrid_var = tk.BooleanVar(value=self.config_data.hybrid_rules_enabled)
        ctk.CTkCheckBox(
            scroll,
            text="Enable fast app whitelist/blacklist rules before Vision AI check",
            variable=self.set_hybrid_var,
        ).grid(row=15, column=0, columnspan=2, padx=16, pady=8, sticky="w")

        self.set_save_shots_var = tk.BooleanVar(value=self.config_data.save_screenshots)
        ctk.CTkCheckBox(
            scroll,
            text="Save captured screenshots locally for debugging (disabled by default for privacy)",
            variable=self.set_save_shots_var,
        ).grid(row=16, column=0, columnspan=2, padx=16, pady=8, sticky="w")

        ctk.CTkButton(
            scroll,
            text="Save Settings",
            fg_color="#16A34A",
            hover_color="#15803D",
            height=40,
            command=self._save_settings,
        ).grid(row=17, column=0, padx=16, pady=18, sticky="w")

        return frame

    def _apply_model_preset(self, preset_name: str) -> None:
        pair = MODEL_PRESETS.get(preset_name)
        if not pair:
            return
        v_model, t_model = pair
        self.set_vision_model.delete(0, "end")
        self.set_vision_model.insert(0, v_model)
        self.set_text_model.delete(0, "end")
        self.set_text_model.insert(0, t_model)

    def _add_setting_entry(self, parent: ctk.CTkScrollableFrame, row: int, label: str, value: str) -> ctk.CTkEntry:
        ctk.CTkLabel(parent, text=label, font=ctk.CTkFont(size=13)).grid(
            row=row, column=0, padx=16, pady=8, sticky="w"
        )
        entry = ctk.CTkEntry(parent)
        entry.insert(0, value)
        entry.grid(row=row, column=1, padx=16, pady=8, sticky="ew")
        return entry

    # ------------------------------------------------------------------
    # Monitoring & Escalation Actions
    # ------------------------------------------------------------------

    def toggle_monitoring(self) -> None:
        if self.monitoring:
            self.stop_monitoring()
        else:
            self.start_monitoring()

    def start_monitoring(self) -> None:
        topic = self.topic_entry.get().strip() or "General Studying"
        self.config_data.current_study_topic = topic
        save_config(self.config_data)

        self.monitoring = True
        self._monitor_stop_event.clear()
        self.toggle_guard_btn.configure(text="Stop Study Guard", fg_color="#DC2626", hover_color="#B91C1C")
        self.guard_badge_lbl.configure(text="Guard: Active", text_color="#34D399")

        self._monitor_thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self._monitor_thread.start()

    def stop_monitoring(self) -> None:
        self.monitoring = False
        self._monitor_stop_event.set()
        self.toggle_guard_btn.configure(text="Start Study Guard", fg_color="#16A34A", hover_color="#15803D")
        self.guard_badge_lbl.configure(text="Guard: Idle", text_color="#9CA3AF")

    def _monitor_loop(self) -> None:
        while not self._monitor_stop_event.is_set():
            self._run_single_check()
            interval = max(5, int(self.config_data.check_interval_seconds))
            if self._monitor_stop_event.wait(timeout=interval):
                break

    def _check_once_async(self) -> None:
        self.config_data.current_study_topic = self.topic_entry.get().strip() or "General Studying"
        threading.Thread(target=self._run_single_check, daemon=True).start()

    def _run_single_check(self) -> None:
        outcome = self.analyzer.check_now()
        action = self.escalation.process(outcome)
        self.db.log_activity(
            timestamp=outcome.timestamp,
            study_topic=self.config_data.current_study_topic,
            window_title=outcome.window_title,
            status=outcome.status,
            confidence=outcome.confidence,
            activity_summary=outcome.activity_summary,
            reason=outcome.reason,
            source=outcome.source,
            escalation_level=action.level,
        )
        self.after(0, lambda o=outcome, a=action: self._handle_check_ui(o, a))

    def _handle_check_ui(self, outcome: MonitorCheckOutcome, action: EscalationAction) -> None:
        color_map = {
            "studying": "#16A34A",
            "distracted": "#DC2626",
            "idle": "#6B7280",
            "uncertain": "#D97706",
            "paused_private": "#2563EB",
            "error": "#991B1B",
        }
        self.live_status_badge.configure(
            text=outcome.status.upper(),
            fg_color=color_map.get(outcome.status, "#374151"),
        )
        self.obs_summary_lbl.configure(text=outcome.activity_summary)
        detail = f"Window: {outcome.window_title or 'Unknown'}  |  Reason: {outcome.reason}  |  Source: {outcome.source}"
        self.obs_detail_lbl.configure(text=detail)

        self._refresh_dashboard_stats()
        self._refresh_activity_log()

        if action.should_notify:
            send_desktop_notification(action.headline, action.message, urgent=action.level >= 2)
        if action.should_beep and self.config_data.play_sound_alerts:
            play_alert_sound(urgent=action.level >= 3)
        if action.should_lock_screen:
            self._show_lock_overlay(
                headline=action.headline,
                message=action.message,
                activity_summary=outcome.activity_summary,
                window_title=outcome.window_title,
            )

    def _show_lock_overlay(
        self, headline: str, message: str, activity_summary: str, window_title: str
    ) -> None:
        if self._active_overlay is not None and not self._active_overlay._closed:
            return
        unlock_q = (
            self.db.get_random_unlock_question()
            if self.config_data.require_quiz_to_unlock
            else None
        )
        self._active_overlay = ForcefulLockOverlay(
            master=self,
            headline=headline,
            message=message,
            activity_summary=activity_summary,
            window_title=window_title,
            study_topic=self.config_data.current_study_topic,
            cooldown_seconds=self.config_data.popup_cooldown_seconds,
            unlock_question=unlock_q,
            require_quiz=self.config_data.require_quiz_to_unlock,
            on_resume=self._on_overlay_resume,
            on_snooze=self._snooze_guard,
        )

    def _on_overlay_resume(self) -> None:
        self._active_overlay = None
        self.escalation.acknowledge_return_to_study()

    def _snooze_guard(self, minutes: int) -> None:
        self._active_overlay = None
        self.escalation.snooze(minutes)
        self.obs_detail_lbl.configure(text=f"Guard snoozed for {minutes} minutes.")

    def _preview_lock_popup(self) -> None:
        self._show_lock_overlay(
            headline="FOCUS INTERVENTION — PREVIEW",
            message="This is how StudyGuardian forcefully reminds you if you ignore earlier notifications.",
            activity_summary="Previewing forceful study lock screen",
            window_title="StudyGuardian Preview",
        )

    # ------------------------------------------------------------------
    # Materials, Web Search, Notes & Quiz Handlers
    # ------------------------------------------------------------------

    def _upload_local_file(self) -> None:
        path = filedialog.askopenfilename(
            title="Select Study Material",
            filetypes=[
                ("Study files", "*.pdf *.docx *.txt *.md *.html *.png *.jpg *.jpeg *.webp"),
                ("All files", "*.*"),
            ],
        )
        if not path:
            return
        self.mat_status_lbl.configure(text="Importing file...")

        def _worker():
            try:
                self.study_service.import_local_file(path)
                self.after(0, lambda: self._on_material_added("Imported local file."))
            except Exception as exc:
                self.after(0, lambda e=exc: self._show_error("Import Failed", str(e)))

        threading.Thread(target=_worker, daemon=True).start()

    def _fetch_url_async(self) -> None:
        url = self.url_entry.get().strip()
        if not url:
            return
        self.mat_status_lbl.configure(text="Fetching URL...")

        def _worker():
            try:
                self.study_service.import_url(url)
                self.after(0, lambda: self._on_material_added("Fetched and saved URL material."))
            except Exception as exc:
                self.after(0, lambda e=exc: self._show_error("Fetch Failed", str(e)))

        threading.Thread(target=_worker, daemon=True).start()

    def _search_web_async(self) -> None:
        query = self.web_query_entry.get().strip()
        if not query:
            return
        self.mat_status_lbl.configure(text=f"Searching for '{query}'...")

        def _worker():
            try:
                results = self.study_service.search_internet(query, max_results=6)
                self.after(0, lambda r=results: self._render_search_results(r))
            except Exception as exc:
                self.after(0, lambda e=exc: self._show_error("Search Failed", str(e)))

        threading.Thread(target=_worker, daemon=True).start()

    def _render_search_results(self, results: List[WebSearchResult]) -> None:
        self._search_results = results
        for w in self.search_results_box.winfo_children():
            w.destroy()

        if not results:
            self.mat_status_lbl.configure(text="No internet results found.")
            ctk.CTkLabel(self.search_results_box, text="No results found.").pack(padx=10, pady=8)
            return

        self.mat_status_lbl.configure(text=f"Found {len(results)} internet sources.")
        for item in results:
            row = ctk.CTkFrame(self.search_results_box, fg_color="#1E293B", corner_radius=8)
            row.pack(fill="x", padx=6, pady=4)
            row.grid_columnconfigure(0, weight=1)

            ctk.CTkLabel(
                row,
                text=f"[{item.source.upper()}] {item.title}",
                font=ctk.CTkFont(size=13, weight="bold"),
                anchor="w",
            ).grid(row=0, column=0, padx=10, pady=(6, 0), sticky="w")

            ctk.CTkLabel(
                row,
                text=item.snippet[:140] + ("..." if len(item.snippet) > 140 else ""),
                font=ctk.CTkFont(size=11),
                text_color="#9CA3AF",
                anchor="w",
            ).grid(row=1, column=0, padx=10, pady=(0, 6), sticky="w")

            ctk.CTkButton(
                row,
                text="Fetch & Save",
                width=105,
                height=30,
                command=lambda u=item.url: self._fetch_specific_url(u),
            ).grid(row=0, column=1, rowspan=2, padx=10, pady=6)

    def _fetch_specific_url(self, url: str) -> None:
        self.url_entry.delete(0, "end")
        self.url_entry.insert(0, url)
        self._fetch_url_async()

    def _on_material_added(self, status_msg: str) -> None:
        self.mat_status_lbl.configure(text=status_msg)
        self._refresh_materials_lists()

    def _generate_notes_async(self) -> None:
        mat_id = self._parse_selected_id(self.notes_mat_var.get())
        if mat_id is None:
            messagebox.showinfo("Select Material", "Please upload or fetch a study material first.")
            return
        hint = self.notes_hint_entry.get().strip()
        self.gen_notes_btn.configure(state="disabled")
        self.notes_status_lbl.configure(text="Generating study notes with local AI...")

        def _worker():
            try:
                note = self.study_service.generate_notes(mat_id, focus_hint=hint)
                self.after(0, lambda n=note: self._on_notes_ready(n))
            except Exception as exc:
                self.after(0, lambda e=exc: self._on_notes_error(str(e)))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_notes_ready(self, note: Dict[str, Any]) -> None:
        self.gen_notes_btn.configure(state="normal")
        self.notes_status_lbl.configure(text=f"Saved: {note['title']}")
        self._display_note_text(note["markdown_content"])
        self._refresh_notes_list()

    def _on_notes_error(self, err: str) -> None:
        self.gen_notes_btn.configure(state="normal")
        self.notes_status_lbl.configure(text="Failed to generate notes.")
        self._show_error("Notes Generation Failed", err)

    def _display_note_text(self, text: str) -> None:
        self.notes_textbox.delete("1.0", "end")
        self.notes_textbox.insert("1.0", text)

    def _generate_quiz_async(self) -> None:
        mat_id = self._parse_selected_id(self.quiz_mat_var.get())
        if mat_id is None:
            messagebox.showinfo("Select Material", "Please upload or fetch a study material first.")
            return
        count = int(self.quiz_count_var.get())
        diff = self.quiz_diff_var.get()
        self.gen_quiz_btn.configure(state="disabled")
        self.quiz_status_lbl.configure(text="Generating test with local AI...")

        def _worker():
            try:
                quiz = self.study_service.generate_quiz(mat_id, num_questions=count, difficulty=diff)
                self.after(0, lambda q=quiz: self._on_quiz_ready(q))
            except Exception as exc:
                self.after(0, lambda e=exc: self._on_quiz_error(str(e)))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_quiz_ready(self, quiz: Dict[str, Any]) -> None:
        self.gen_quiz_btn.configure(state="normal")
        self.quiz_status_lbl.configure(text=f"Ready ({len(quiz['questions'])} Qs)")
        self._refresh_quizzes_list()
        self._load_quiz_player(quiz)

    def _on_quiz_error(self, err: str) -> None:
        self.gen_quiz_btn.configure(state="normal")
        self.quiz_status_lbl.configure(text="Generation failed.")
        self._show_error("Test Generation Failed", err)

    def _load_quiz_player(self, quiz: Dict[str, Any]) -> None:
        self._current_quiz = quiz
        self._quiz_answer_vars.clear()
        self.quiz_title_lbl.configure(
            text=f"{quiz['title']} ({quiz['difficulty'].title()} — {len(quiz['questions'])} questions)"
        )
        for w in self.quiz_player_scroll.winfo_children():
            w.destroy()

        for q in quiz["questions"]:
            qid = int(q["id"])
            card = ctk.CTkFrame(self.quiz_player_scroll, fg_color="#1E293B", corner_radius=10)
            card.pack(fill="x", padx=8, pady=6)

            ctk.CTkLabel(
                card,
                text=f"Q{qid}. {q['question']}",
                font=ctk.CTkFont(size=14, weight="bold"),
                wraplength=580,
                justify="left",
                anchor="w",
            ).pack(fill="x", padx=14, pady=(10, 6))

            var = tk.StringVar(value="")
            self._quiz_answer_vars[qid] = var

            if q["type"] in {"mcq", "true_false"} and q.get("options"):
                for opt in q["options"]:
                    ctk.CTkRadioButton(card, text=opt, variable=var, value=opt).pack(
                        anchor="w", padx=22, pady=3
                    )
                ctk.CTkLabel(card, text="", height=4).pack()
            else:
                entry = ctk.CTkEntry(card, textvariable=var, placeholder_text="Type your answer...")
                entry.pack(fill="x", padx=16, pady=(4, 12))

        self.submit_quiz_btn.configure(state="normal")

    def _submit_quiz(self) -> None:
        if not self._current_quiz:
            return
        answers = {qid: var.get() for qid, var in self._quiz_answer_vars.items()}
        graded = self.study_service.grade_quiz(self._current_quiz["id"], answers)

        for w in self.quiz_player_scroll.winfo_children():
            w.destroy()

        banner_color = "#14532D" if graded["percent"] >= 70 else "#7F1D1D"
        banner = ctk.CTkFrame(self.quiz_player_scroll, fg_color=banner_color, corner_radius=10)
        banner.pack(fill="x", padx=8, pady=8)
        ctk.CTkLabel(
            banner,
            text=f"Score: {graded['score']} / {graded['total']} ({graded['percent']}%)",
            font=ctk.CTkFont(size=18, weight="bold"),
        ).pack(padx=14, pady=12, anchor="w")

        for item in graded["results"]:
            card = ctk.CTkFrame(self.quiz_player_scroll, fg_color="#1E293B", corner_radius=10)
            card.pack(fill="x", padx=8, pady=6)
            badge = "CORRECT" if item["is_correct"] else "INCORRECT"
            color = "#34D399" if item["is_correct"] else "#F87171"

            ctk.CTkLabel(
                card,
                text=f"Q{item['id']} [{badge}]: {item['question']}",
                text_color=color,
                font=ctk.CTkFont(size=13, weight="bold"),
                wraplength=580,
                justify="left",
                anchor="w",
            ).pack(fill="x", padx=12, pady=(10, 4))

            ctk.CTkLabel(
                card,
                text=f"Your answer: {item['given_answer'] or '(blank)'}  |  Expected: {item['correct_answer']}",
                font=ctk.CTkFont(size=12),
                wraplength=580,
                justify="left",
                anchor="w",
            ).pack(fill="x", padx=12, pady=2)

            if item.get("explanation"):
                ctk.CTkLabel(
                    card,
                    text=f"Explanation: {item['explanation']}",
                    font=ctk.CTkFont(size=12),
                    text_color="#9CA3AF",
                    wraplength=580,
                    justify="left",
                    anchor="w",
                ).pack(fill="x", padx=12, pady=(2, 10))

        self.submit_quiz_btn.configure(state="disabled")

    # ------------------------------------------------------------------
    # Refresh & Settings Helpers
    # ------------------------------------------------------------------

    def _refresh_ollama_status(self) -> None:
        def _worker():
            running = self.ollama.is_server_running()
            models = self.ollama.list_models() if running else []
            self.after(0, lambda: self._update_ollama_badge(running, models))

        threading.Thread(target=_worker, daemon=True).start()

    def _update_ollama_badge(self, running: bool, models: List[str]) -> None:
        if running:
            has_v = self.config_data.vision_model in models or any(
                m.startswith(self.config_data.vision_model.split(":")[0]) for m in models
            )
            if has_v:
                self.ollama_status_lbl.configure(text="Ollama: Connected", text_color="#34D399")
            else:
                self.ollama_status_lbl.configure(
                    text=f"Ollama Up (pull {self.config_data.vision_model})",
                    text_color="#FBBF24",
                )
        else:
            self.ollama_status_lbl.configure(text="Ollama: Offline", text_color="#F87171")

    def _refresh_dashboard_stats(self) -> None:
        stats = self.db.get_today_stats()
        self.stat_focus_val.configure(text=f"{stats['focus_percent']}%")
        self.stat_studying_val.configure(text=str(stats["studying_checks"]))
        self.stat_distracted_val.configure(text=str(stats["distracted_checks"]))
        self.stat_lockouts_val.configure(text=str(stats["lockout_count"]))

    def _refresh_materials_lists(self) -> None:
        mats = self.db.list_materials()
        for w in self.materials_scroll.winfo_children():
            w.destroy()

        if not mats:
            ctk.CTkLabel(
                self.materials_scroll,
                text="No study materials saved yet. Upload a PDF/file or search the internet above.",
                text_color="#9CA3AF",
            ).pack(padx=12, pady=16)
            self.notes_mat_menu.configure(values=["No materials yet"])
            self.quiz_mat_menu.configure(values=["No materials yet"])
            return

        labels = [f"{m['id']}: {m['title'][:45]}" for m in mats]
        self.notes_mat_menu.configure(values=labels)
        self.quiz_mat_menu.configure(values=labels)
        if self._parse_selected_id(self.notes_mat_var.get()) is None:
            self.notes_mat_var.set(labels[0])
        if self._parse_selected_id(self.quiz_mat_var.get()) is None:
            self.quiz_mat_var.set(labels[0])

        for m in mats:
            row = ctk.CTkFrame(self.materials_scroll, fg_color="#1E293B", corner_radius=8)
            row.pack(fill="x", padx=6, pady=4)
            row.grid_columnconfigure(0, weight=1)

            ctk.CTkLabel(
                row,
                text=f"{m['title']}  [{m['source_type'].upper()}]",
                font=ctk.CTkFont(size=13, weight="bold"),
                anchor="w",
            ).grid(row=0, column=0, padx=12, pady=(8, 2), sticky="w")

            ctk.CTkLabel(
                row,
                text=f"{m['char_count']:,} chars  |  {m['source_ref'][:70]}",
                font=ctk.CTkFont(size=11),
                text_color="#9CA3AF",
                anchor="w",
            ).grid(row=1, column=0, padx=12, pady=(0, 8), sticky="w")

            ctk.CTkButton(
                row,
                text="Delete",
                width=75,
                height=28,
                fg_color="#7F1D1D",
                hover_color="#991B1B",
                command=lambda mid=m["id"]: self._delete_material(mid),
            ).grid(row=0, column=1, rowspan=2, padx=12)

    def _delete_material(self, material_id: int) -> None:
        self.db.delete_material(material_id)
        self._refresh_materials_lists()
        self._refresh_notes_list()
        self._refresh_quizzes_list()

    def _refresh_notes_list(self) -> None:
        for w in self.notes_list_scroll.winfo_children():
            w.destroy()
        notes = self.db.list_notes()
        if not notes:
            ctk.CTkLabel(self.notes_list_scroll, text="No notes yet.", text_color="#9CA3AF").pack(
                padx=10, pady=12
            )
            return
        for n in notes:
            ctk.CTkButton(
                self.notes_list_scroll,
                text=n["title"],
                anchor="w",
                fg_color="#1E293B",
                hover_color="#334155",
                command=lambda md=n["markdown_content"], t=n["title"]: (
                    self._display_note_text(md),
                    self.notes_status_lbl.configure(text=t),
                ),
            ).pack(fill="x", padx=6, pady=4)

    def _refresh_quizzes_list(self) -> None:
        for w in self.quiz_list_scroll.winfo_children():
            w.destroy()
        quizzes = self.db.list_quizzes()
        if not quizzes:
            ctk.CTkLabel(self.quiz_list_scroll, text="No tests yet.", text_color="#9CA3AF").pack(
                padx=10, pady=12
            )
            return
        for q in quizzes:
            ctk.CTkButton(
                self.quiz_list_scroll,
                text=f"{q['title']} ({len(q['questions'])} Qs)",
                anchor="w",
                fg_color="#1E293B",
                hover_color="#334155",
                command=lambda quiz=q: self._load_quiz_player(quiz),
            ).pack(fill="x", padx=6, pady=4)

    def _refresh_activity_log(self) -> None:
        for w in self.logs_scroll.winfo_children():
            w.destroy()
        logs = self.db.get_recent_activity(limit=40)
        if not logs:
            ctk.CTkLabel(self.logs_scroll, text="No screen checks recorded yet.", text_color="#9CA3AF").pack(
                padx=12, pady=14
            )
            return
        for item in logs:
            row = ctk.CTkFrame(self.logs_scroll, fg_color="#1E293B", corner_radius=8)
            row.pack(fill="x", padx=8, pady=4)
            txt = (
                f"[{item['timestamp']}]  {item['status'].upper()} (Esc L{item['escalation_level']})  —  "
                f"{item['activity_summary']}  |  Window: {item['window_title'] or 'Unknown'}"
            )
            ctk.CTkLabel(row, text=txt, anchor="w", wraplength=820, justify="left").pack(
                fill="x", padx=12, pady=8
            )

    def _save_settings(self) -> None:
        try:
            self.config_data.ollama_url = self.set_ollama_url.get().strip() or "http://localhost:11434"
            self.config_data.vision_model = self.set_vision_model.get().strip() or "qwen3-vl:2b"
            self.config_data.text_model = self.set_text_model.get().strip() or "qwen3-vl:2b"
            self.config_data.check_interval_seconds = max(5, int(self.set_interval.get().strip()))
            self.config_data.grace_checks_before_popup = max(1, int(self.set_grace.get().strip()))
            self.config_data.popup_cooldown_seconds = max(3, int(self.set_cooldown.get().strip()))
            self.config_data.keep_alive = self.set_keep_alive.get().strip() or "20s"
            self.config_data.excluded_apps = [
                x.strip() for x in self.set_excluded.get().split(",") if x.strip()
            ]
            self.config_data.study_apps_whitelist = [
                x.strip() for x in self.set_whitelist.get().split(",") if x.strip()
            ]
            self.config_data.distraction_apps_blacklist = [
                x.strip() for x in self.set_blacklist.get().split(",") if x.strip()
            ]
            self.config_data.low_ram_mode = bool(self.set_low_ram_var.get())
            self.config_data.skip_unchanged_screens = bool(self.set_skip_unchanged_var.get())
            self.config_data.play_sound_alerts = bool(self.set_sound_var.get())
            self.config_data.require_quiz_to_unlock = bool(self.set_quiz_unlock_var.get())
            self.config_data.hybrid_rules_enabled = bool(self.set_hybrid_var.get())
            self.config_data.save_screenshots = bool(self.set_save_shots_var.get())
            save_config(self.config_data)

            self.ollama.base_url = self.config_data.ollama_url
            self.escalation.grace_checks_before_popup = self.config_data.grace_checks_before_popup
            self._refresh_ollama_status()
            messagebox.showinfo("Saved", "Settings saved successfully.")
        except ValueError as exc:
            messagebox.showerror("Invalid Input", f"Please enter valid numbers: {exc}")

    def _open_notes_folder(self) -> None:
        folder = str(self.config_data.notes_dir)
        if sys.platform == "win32":
            os.startfile(folder)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])

    @staticmethod
    def _parse_selected_id(label: str) -> Optional[int]:
        if ":" not in label:
            return None
        try:
            return int(label.split(":", 1)[0].strip())
        except ValueError:
            return None

    def _show_error(self, title: str, message: str) -> None:
        self.mat_status_lbl.configure(text="Error occurred.")
        messagebox.showerror(title, message)

    def _on_close_window(self) -> None:
        if self.monitoring:
            self.withdraw()
            send_desktop_notification(
                "StudyGuardian Running in Tray",
                "Monitoring continues in the background. Right-click the tray icon to open or quit.",
            )
        else:
            self._quit_app()

    def _restore_from_tray(self) -> None:
        self.deiconify()
        self.lift()
        self.focus_force()

    def _quit_app(self) -> None:
        self.stop_monitoring()
        self.tray.stop()
        self.destroy()


def run_gui() -> None:
    app = StudyGuardianApp()
    app.mainloop()
