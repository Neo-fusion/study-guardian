"""Tests for EscalationManager state transitions."""

from datetime import datetime, timedelta

from study_guardian.monitor.activity_analyzer import MonitorCheckOutcome
from study_guardian.monitor.escalation import EscalationManager


def _outcome(status: str) -> MonitorCheckOutcome:
    return MonitorCheckOutcome(
        timestamp="2026-12-22T12:00:00",
        window_title="Browser",
        status=status,
        confidence=0.9,
        activity_summary="YouTube gaming video" if status == "distracted" else "Lecture PDF",
        reason="test",
        nudge_message="Get back to studying!" if status == "distracted" else "",
        source="vlm",
    )


def test_escalation_levels_and_reset():
    mgr = EscalationManager(grace_checks_before_popup=2)

    a1 = mgr.process(_outcome("distracted"))
    assert a1.level == 1
    assert a1.should_notify and not a1.should_beep and not a1.should_lock_screen

    a2 = mgr.process(_outcome("distracted"))
    assert a2.level == 2
    assert a2.should_notify and a2.should_beep and not a2.should_lock_screen

    a3 = mgr.process(_outcome("distracted"))
    assert a3.level == 3
    assert a3.should_notify and a3.should_beep and a3.should_lock_screen

    # Returning to study resets distraction counter
    a4 = mgr.process(_outcome("studying"))
    assert a4.level == 0

    a5 = mgr.process(_outcome("distracted"))
    assert a5.level == 1


def test_escalation_snooze():
    mgr = EscalationManager(grace_checks_before_popup=1)
    mgr.snooze(5)
    future_inside = datetime.now() + timedelta(minutes=2)
    future_after = datetime.now() + timedelta(minutes=6)

    assert mgr.process(_outcome("distracted"), now=future_inside).level == 0
    assert mgr.process(_outcome("distracted"), now=future_after).level == 1
