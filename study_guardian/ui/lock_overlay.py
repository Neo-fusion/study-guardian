"""Always-on-top fullscreen forceful study reminder overlay."""

from __future__ import annotations

import tkinter as tk
from typing import Any, Callable, Dict, Optional

import customtkinter as ctk


class ForcefulLockOverlay(ctk.CTkToplevel):
    """Fullscreen, always-on-top intervention popup when distraction persists."""

    def __init__(
        self,
        master: ctk.CTk,
        headline: str,
        message: str,
        activity_summary: str,
        window_title: str,
        study_topic: str,
        cooldown_seconds: int = 15,
        unlock_question: Optional[Dict[str, Any]] = None,
        require_quiz: bool = False,
        on_resume: Optional[Callable[[], None]] = None,
        on_snooze: Optional[Callable[[int], None]] = None,
    ) -> None:
        super().__init__(master)
        self.on_resume = on_resume
        self.on_snooze = on_snooze
        self.remaining = max(0, cooldown_seconds)
        self.unlock_question = unlock_question
        self.require_quiz = require_quiz and unlock_question is not None
        self.quiz_solved = not self.require_quiz
        self._closed = False

        self.title("StudyGuardian — Focus Intervention")
        self.configure(fg_color="#12090C")
        self.attributes("-topmost", True)
        self.attributes("-fullscreen", True)
        self.protocol("WM_DELETE_WINDOW", self._on_wm_close)
        self.bind("<Control-Shift-Q>", lambda _e: self._force_close())
        self.bind("<Control-Shift-q>", lambda _e: self._force_close())

        # Outer centering container
        container = ctk.CTkFrame(
            self,
            fg_color="#1D1116",
            border_width=2,
            border_color="#E11D48",
            corner_radius=18,
            width=760,
        )
        container.place(relx=0.5, rely=0.5, anchor="center")

        ctk.CTkLabel(
            container,
            text="FOCUS INTERVENTION",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color="#FB7185",
        ).pack(pady=(26, 4), padx=36)

        ctk.CTkLabel(
            container,
            text=headline,
            font=ctk.CTkFont(size=28, weight="bold"),
            text_color="#FFFFFF",
            wraplength=680,
        ).pack(pady=(0, 12), padx=36)

        ctk.CTkLabel(
            container,
            text=message,
            font=ctk.CTkFont(size=16),
            text_color="#FECDD3",
            wraplength=660,
            justify="center",
        ).pack(pady=(0, 18), padx=36)

        # Detection evidence box
        info_box = ctk.CTkFrame(container, fg_color="#2A171F", corner_radius=10)
        info_box.pack(fill="x", padx=36, pady=(0, 18))

        ctk.CTkLabel(
            info_box,
            text=f"Study Goal: {study_topic}",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color="#93C5FD",
            anchor="w",
        ).pack(fill="x", padx=16, pady=(12, 4))

        ctk.CTkLabel(
            info_box,
            text=f"AI Observed: {activity_summary}",
            font=ctk.CTkFont(size=13),
            text_color="#E5E7EB",
            wraplength=620,
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=16, pady=2)

        if window_title:
            ctk.CTkLabel(
                info_box,
                text=f"Active Window: {window_title}",
                font=ctk.CTkFont(size=12),
                text_color="#9CA3AF",
                wraplength=620,
                justify="left",
                anchor="w",
            ).pack(fill="x", padx=16, pady=(2, 12))
        else:
            ctk.CTkLabel(info_box, text="", height=6).pack()

        # Optional Quiz-to-Unlock Challenge
        self.quiz_status_lbl: Optional[ctk.CTkLabel] = None
        self.selected_option = tk.StringVar(value="")
        if self.require_quiz and self.unlock_question:
            quiz_box = ctk.CTkFrame(container, fg_color="#172030", corner_radius=10)
            quiz_box.pack(fill="x", padx=36, pady=(0, 16))

            ctk.CTkLabel(
                quiz_box,
                text="Answer this question from your study notes to unlock:",
                font=ctk.CTkFont(size=13, weight="bold"),
                text_color="#60A5FA",
                anchor="w",
            ).pack(fill="x", padx=16, pady=(12, 6))

            ctk.CTkLabel(
                quiz_box,
                text=self.unlock_question["question"],
                font=ctk.CTkFont(size=14),
                text_color="#F9FAFB",
                wraplength=620,
                justify="left",
                anchor="w",
            ).pack(fill="x", padx=16, pady=(0, 8))

            for opt in self.unlock_question.get("options", []):
                ctk.CTkRadioButton(
                    quiz_box,
                    text=opt,
                    variable=self.selected_option,
                    value=opt,
                    text_color="#E5E7EB",
                ).pack(anchor="w", padx=24, pady=3)

            self.quiz_status_lbl = ctk.CTkLabel(
                quiz_box,
                text="",
                font=ctk.CTkFont(size=12),
                text_color="#FBBF24",
            )
            self.quiz_status_lbl.pack(anchor="w", padx=16, pady=(6, 4))

            ctk.CTkButton(
                quiz_box,
                text="Verify Answer",
                command=self._check_unlock_quiz,
                fg_color="#2563EB",
                hover_color="#1D4ED8",
                width=160,
            ).pack(anchor="w", padx=16, pady=(4, 12))

        self.countdown_lbl = ctk.CTkLabel(
            container,
            text="",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color="#FCD34D",
        )
        self.countdown_lbl.pack(pady=(0, 12))

        btn_row = ctk.CTkFrame(container, fg_color="transparent")
        btn_row.pack(pady=(0, 26))

        self.resume_btn = ctk.CTkButton(
            btn_row,
            text="I'm Back to Studying",
            command=self._resume_clicked,
            fg_color="#16A34A",
            hover_color="#15803D",
            height=42,
            width=210,
            font=ctk.CTkFont(size=14, weight="bold"),
            state="disabled",
        )
        self.resume_btn.pack(side="left", padx=10)

        self.snooze_btn = ctk.CTkButton(
            btn_row,
            text="Take 5-min Break",
            command=self._snooze_clicked,
            fg_color="#374151",
            hover_color="#4B5563",
            height=42,
            width=170,
            state="disabled",
        )
        self.snooze_btn.pack(side="left", padx=10)

        ctk.CTkLabel(
            container,
            text="Emergency exit: Ctrl+Shift+Q",
            font=ctk.CTkFont(size=11),
            text_color="#6B7280",
        ).pack(pady=(0, 14))

        self._update_unlock_state()
        self._tick_countdown()
        self._keep_on_top()

    def _on_wm_close(self) -> None:
        if self.remaining <= 0 and self.quiz_solved:
            self._resume_clicked()

    def _force_close(self) -> None:
        self._resume_clicked()

    def _check_unlock_quiz(self) -> None:
        if not self.unlock_question:
            return
        chosen = self.selected_option.get().strip().lower()
        expected = str(self.unlock_question.get("correct_answer", "")).strip().lower()
        if chosen and chosen == expected:
            self.quiz_solved = True
            self.remaining = 0
            if self.quiz_status_lbl:
                self.quiz_status_lbl.configure(
                    text="Correct! Unlocking...", text_color="#34D399"
                )
            self._update_unlock_state()
        else:
            if self.quiz_status_lbl:
                self.quiz_status_lbl.configure(
                    text="Not quite — check your notes and try again.",
                    text_color="#F87171",
                )

    def _update_unlock_state(self) -> None:
        if self._closed:
            return
        can_unlock = self.remaining <= 0 and self.quiz_solved
        if can_unlock:
            self.countdown_lbl.configure(text="Ready — close distractions and resume studying.")
            self.resume_btn.configure(state="normal")
            self.snooze_btn.configure(state="normal")
        elif self.remaining > 0:
            self.countdown_lbl.configure(
                text=f"Pause to refocus... buttons unlock in {self.remaining}s"
            )
        else:
            self.countdown_lbl.configure(
                text="Answer the study question above to unlock."
            )

    def _tick_countdown(self) -> None:
        if self._closed:
            return
        if self.remaining > 0:
            self._update_unlock_state()
            self.remaining -= 1
            self.after(1000, self._tick_countdown)
        else:
            self._update_unlock_state()

    def _keep_on_top(self) -> None:
        if self._closed:
            return
        try:
            self.lift()
            self.attributes("-topmost", True)
            self.focus_force()
        except Exception:
            pass
        self.after(600, self._keep_on_top)

    def _resume_clicked(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.destroy()
        finally:
            if self.on_resume:
                self.on_resume()

    def _snooze_clicked(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.destroy()
        finally:
            if self.on_snooze:
                self.on_snooze(5)
