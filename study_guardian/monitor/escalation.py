"""Escalation state machine for forceful study reminders."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from study_guardian.monitor.activity_analyzer import MonitorCheckOutcome


@dataclass
class EscalationAction:
    level: int  # 0 = none, 1 = gentle toast, 2 = urgent toast + beep, 3 = fullscreen lock popup
    should_notify: bool
    should_beep: bool
    should_lock_screen: bool
    headline: str
    message: str


class EscalationManager:
    """Tracks distraction streaks and escalates reminders when ignored."""

    def __init__(self, grace_checks_before_popup: int = 2) -> None:
        self.grace_checks_before_popup = max(1, grace_checks_before_popup)
        self.consecutive_distractions = 0
        self.consecutive_studying = 0
        self.snooze_until: Optional[datetime] = None

    def snooze(self, minutes: int = 5) -> None:
        self.snooze_until = datetime.now() + timedelta(minutes=minutes)
        self.consecutive_distractions = 0

    def clear_snooze(self) -> None:
        self.snooze_until = None

    def is_snoozed(self, now: Optional[datetime] = None) -> bool:
        current = now or datetime.now()
        return self.snooze_until is not None and current < self.snooze_until

    def acknowledge_return_to_study(self) -> None:
        self.consecutive_distractions = 0

    def process(self, outcome: MonitorCheckOutcome, now: Optional[datetime] = None) -> EscalationAction:
        if self.is_snoozed(now):
            return EscalationAction(
                level=0,
                should_notify=False,
                should_beep=False,
                should_lock_screen=False,
                headline="",
                message="",
            )

        if outcome.status == "studying":
            self.consecutive_studying += 1
            self.consecutive_distractions = 0
            return EscalationAction(
                level=0,
                should_notify=False,
                should_beep=False,
                should_lock_screen=False,
                headline="",
                message="",
            )

        if outcome.status in {"paused_private", "idle", "uncertain", "error"}:
            return EscalationAction(
                level=0,
                should_notify=False,
                should_beep=False,
                should_lock_screen=False,
                headline="",
                message="",
            )

        # Distracted!
        self.consecutive_studying = 0
        self.consecutive_distractions += 1

        nudge = outcome.nudge_message or (
            f"Detected distraction ({outcome.activity_summary}). Return to studying!"
        )

        if self.consecutive_distractions == 1:
            return EscalationAction(
                level=1,
                should_notify=True,
                should_beep=False,
                should_lock_screen=False,
                headline="StudyGuardian Reminder",
                message=nudge,
            )

        if self.consecutive_distractions <= self.grace_checks_before_popup:
            return EscalationAction(
                level=2,
                should_notify=True,
                should_beep=True,
                should_lock_screen=False,
                headline="Warning: Still Distracted!",
                message=f"{nudge} Next check triggers full-screen focus lock.",
            )

        return EscalationAction(
            level=3,
            should_notify=True,
            should_beep=True,
            should_lock_screen=True,
            headline="FOCUS INTERVENTION — TIME TO STUDY",
            message=nudge,
        )
