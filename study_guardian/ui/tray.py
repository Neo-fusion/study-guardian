"""System tray icon controller so StudyGuardian can keep running in the background."""

from __future__ import annotations

import threading
from typing import Callable, Optional

from PIL import Image, ImageDraw


def _create_tray_image() -> Image.Image:
    img = Image.new("RGBA", (64, 64), (15, 23, 42, 255))
    draw = ImageDraw.Draw(img)
    # Draw shield outline
    draw.polygon(
        [(32, 6), (56, 16), (52, 42), (32, 58), (12, 42), (8, 16)],
        fill=(37, 99, 235, 255),
        outline=(147, 197, 253, 255),
    )
    # Inner checkmark / book bar
    draw.rectangle((22, 24, 42, 40), fill=(255, 255, 255, 255))
    draw.line((32, 24, 32, 40), fill=(37, 99, 235, 255), width=2)
    return img


class TrayController:
    """Manages an optional pystray system tray icon."""

    def __init__(
        self,
        on_show: Callable[[], None],
        on_toggle_monitor: Callable[[], None],
        on_quit: Callable[[], None],
    ) -> None:
        self.on_show = on_show
        self.on_toggle_monitor = on_toggle_monitor
        self.on_quit = on_quit
        self._icon: Optional[object] = None

    def start(self) -> None:
        try:
            import pystray
        except Exception:
            return

        def _show(_icon, _item):
            self.on_show()

        def _toggle(_icon, _item):
            self.on_toggle_monitor()

        def _quit(_icon, _item):
            self.stop()
            self.on_quit()

        menu = pystray.Menu(
            pystray.MenuItem("Open StudyGuardian", _show, default=True),
            pystray.MenuItem("Start / Pause Monitor", _toggle),
            pystray.MenuItem("Quit", _quit),
        )
        try:
            self._icon = pystray.Icon("StudyGuardian", _create_tray_image(), "StudyGuardian", menu)

            def _run_safe() -> None:
                try:
                    if self._icon is not None:
                        self._icon.run()
                except Exception:
                    pass

            threading.Thread(target=_run_safe, daemon=True).start()
        except Exception:
            self._icon = None

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None
