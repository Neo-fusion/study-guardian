"""Cross-platform active window title detection (Windows 10/11 primary)."""

from __future__ import annotations

import shutil
import subprocess
import sys


def get_active_window_title() -> str:
    """Return the title of the currently focused window, or empty string on failure."""
    if sys.platform == "win32":
        return _get_windows_foreground_title()
    if sys.platform == "darwin":
        return _get_macos_foreground_title()
    return _get_linux_foreground_title()


def _get_windows_foreground_title() -> str:
    try:
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value.strip()
    except Exception:
        return ""


def _get_macos_foreground_title() -> str:
    try:
        script = (
            'tell application "System Events" to get name of first application process '
            'whose frontmost is true'
        )
        res = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        return res.stdout.strip()
    except Exception:
        return ""


def _get_linux_foreground_title() -> str:
    if not shutil.which("xdotool"):
        return ""
    try:
        res = subprocess.run(
            ["xdotool", "getactivewindow", "getwindowname"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        return res.stdout.strip() if res.returncode == 0 else ""
    except Exception:
        return ""
