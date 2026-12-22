"""Cross-platform desktop toast notifications and sound alerts (Windows 10/11 primary)."""

from __future__ import annotations

import shutil
import subprocess
import sys
import threading


def send_desktop_notification(title: str, message: str, urgent: bool = False) -> None:
    """Display a native desktop notification without blocking the caller."""
    threading.Thread(
        target=_send_notification_sync,
        args=(title, message, urgent),
        daemon=True,
    ).start()


def _send_notification_sync(title: str, message: str, urgent: bool) -> None:
    if sys.platform == "win32":
        if _notify_winotify(title, message, urgent):
            return
        _notify_windows_powershell(title, message)
        return

    if sys.platform == "darwin":
        try:
            subprocess.run(
                [
                    "osascript",
                    "-e",
                    f'display notification "{_esc(message)}" with title "{_esc(title)}"',
                ],
                timeout=3,
                check=False,
            )
        except Exception:
            pass
        return

    if shutil.which("notify-send"):
        try:
            urgency = "critical" if urgent else "normal"
            subprocess.run(
                ["notify-send", "-u", urgency, title, message],
                timeout=3,
                check=False,
            )
        except Exception:
            pass


def _notify_winotify(title: str, message: str, urgent: bool) -> bool:
    try:
        from winotify import Notification, audio

        toast = Notification(
            app_id="StudyGuardian",
            title=title,
            msg=message,
            duration="long" if urgent else "short",
        )
        toast.set_audio(audio.LoopingAlarm if urgent else audio.Default, loop=False)
        toast.show()
        return True
    except Exception:
        return False


def _notify_windows_powershell(title: str, message: str) -> None:
    script = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, "
        "ContentType = WindowsRuntime] > $null;"
        "$template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
        "[Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
        "$textNodes = $template.GetElementsByTagName('text');"
        f"$textNodes.Item(0).AppendChild($template.CreateTextNode('{_ps_esc(title)}')) > $null;"
        f"$textNodes.Item(1).AppendChild($template.CreateTextNode('{_ps_esc(message)}')) > $null;"
        "$toast = [Windows.UI.Notifications.ToastNotification]::new($template);"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('StudyGuardian').Show($toast);"
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            capture_output=True,
            timeout=5,
            check=False,
        )
    except Exception:
        pass


def play_alert_sound(urgent: bool = False) -> None:
    """Play a non-blocking audible alert."""
    threading.Thread(
        target=_play_alert_sound_sync,
        args=(urgent,),
        daemon=True,
    ).start()


def _play_alert_sound_sync(urgent: bool) -> None:
    if sys.platform == "win32":
        try:
            import winsound

            if urgent:
                for freq in (880, 1175, 880, 1175):
                    winsound.Beep(freq, 220)
            else:
                winsound.Beep(740, 200)
            return
        except Exception:
            pass
    print("\a", end="", flush=True)


def _esc(text: str) -> str:
    return text.replace('"', '\\"')


def _ps_esc(text: str) -> str:
    return text.replace("'", "''")
