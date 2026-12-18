"""The notification-area icon (22.6). Uses `pystray` when it is installed; without it the app still
works, it just has no icon (and says so). The menu only does things the screens can already do."""

from __future__ import annotations

import contextlib
import threading
from collections.abc import Callable


def available() -> bool:
    try:
        import pystray  # noqa: F401
        from PIL import Image  # noqa: F401

        return True
    except Exception:  # noqa: BLE001
        return False


def _image(paused: bool = False):
    from PIL import Image, ImageDraw

    im = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((4, 4, 60, 60), radius=14, fill=(40, 70, 200, 255))
    d.ellipse((20, 20, 44, 44), outline=(255, 255, 255, 255), width=5)
    if paused:
        d.rectangle((26, 26, 30, 38), fill=(255, 255, 255, 255))
        d.rectangle((34, 26, 38, 38), fill=(255, 255, 255, 255))
    return im


class Tray:
    """`start()` runs the icon on its own thread; `stop()` removes it."""

    def __init__(self, *, open_ui: Callable[[], None], toggle_pause: Callable[[], None],
                 is_paused: Callable[[], bool], check_updates: Callable[[], None], quit_app: Callable[[], None],
                 version: str):
        self.open_ui, self.toggle_pause, self.is_paused = open_ui, toggle_pause, is_paused
        self.check_updates, self.quit_app, self.version = check_updates, quit_app, version
        self._icon = None
        self._thread: threading.Thread | None = None

    def menu_labels(self) -> list[str]:
        return ["Open EventLens", "Resume uploads" if self.is_paused() else "Pause uploads", "Check for updates",
                f"Version {self.version}", "Quit"]

    def start(self) -> bool:
        if not available():
            return False
        import pystray

        def pause_item(_icon=None):
            self.toggle_pause()
            if self._icon is not None:
                self._icon.icon = _image(self.is_paused())
                self._icon.update_menu()

        menu = pystray.Menu(
            pystray.MenuItem("Open EventLens", lambda *_: self.open_ui(), default=True),
            pystray.MenuItem(lambda _i: "Resume uploads" if self.is_paused() else "Pause uploads", lambda *_: pause_item()),
            pystray.MenuItem("Check for updates", lambda *_: self.check_updates()),
            pystray.MenuItem(f"Version {self.version}", None, enabled=False),
            pystray.MenuItem("Quit", lambda *_: self.quit_app()),
        )
        self._icon = pystray.Icon("EventLens", _image(self.is_paused()), "EventLens", menu)
        self._thread = threading.Thread(target=self._icon.run, name="tray", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        if self._icon is not None:
            with contextlib.suppress(Exception):
                self._icon.stop()
            self._icon = None
