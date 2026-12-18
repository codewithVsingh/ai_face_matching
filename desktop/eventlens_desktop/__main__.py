"""Run:  python -m eventlens_desktop            (background uploader + the page in your browser)
        python -m eventlens_desktop --no-ui     (watch and upload only)
        python -m eventlens_desktop --cull DIR  (analyse a folder and print a summary; nothing is changed)
        python -m eventlens_desktop --background (start quietly with an icon in the notification area)

The installed program starts the same way (it is the same code in a package).
"""

from __future__ import annotations

import argparse
import json
import logging
import logging.handlers
import socket
import sys
import threading
import time
import webbrowser

from eventlens_desktop import instance, paths, store

log = logging.getLogger("eventlens")
CHECK_EVERY = 24 * 3600


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _setup_logging() -> None:
    """A rotating log in the app's own folder. The installed program has no console, so this is where
    its messages go. Never a token, a signed link or a photo name's content beyond the file name."""
    logs = paths.home() / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(logs / "desktop.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.getLogger().addHandler(h)
    logging.getLogger().setLevel(logging.INFO)
    if sys.stdout is None:  # a windowed program has no console
        sys.stdout = sys.stderr = open(logs / "console.log", "a", encoding="utf-8")  # noqa: SIM115


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="eventlens_desktop")
    ap.add_argument("--no-ui", action="store_true", help="watch folders and upload; open no page")
    ap.add_argument("--no-browser", action="store_true", help="print the link instead of opening it")
    ap.add_argument("--background", action="store_true", help="start quietly: icon only, no page opens")
    ap.add_argument("--port", type=int, default=0, help="local port (default: a free one)")
    ap.add_argument("--cull", metavar="FOLDER", help="analyse FOLDER, print a summary, change nothing")
    ap.add_argument("--version", action="store_true")
    args = ap.parse_args(argv)
    if args.version:
        print(paths.VERSION)
        return 0
    _setup_logging()
    store.init()

    if args.cull:
        from eventlens_desktop.culling import decide, runner

        sid = runner.create_set(args.cull)
        runner.run(sid)
        items = store.rows("SELECT * FROM cull_item WHERE set_id = ?", (sid,))
        ok = [i for i in items if not i["error"]]
        v = decide.decide(ok, store.get_setting("cull_prefs", {}))
        print(json.dumps(decide.summarise(ok, v), indent=2))
        return 0

    if not instance.acquire():
        link = instance.running_link()
        if link and not args.background:
            webbrowser.open(link)
        print("EventLens desktop is already running." + (" Its page was opened." if link and not args.background else ""))
        return 0

    from eventlens_desktop.engine import Engine

    engine = Engine()
    engine.start()
    if args.no_ui:
        print(f"EventLens desktop {paths.VERSION}: watching folders. Press Ctrl+C to stop.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            engine.stop()
        return 0

    import uvicorn

    from eventlens_desktop import tray as tray_mod
    from eventlens_desktop.server import Runtime, build_app

    port = args.port or _free_port()
    rt = Runtime(engine, port)
    link = f"http://127.0.0.1:{port}/?k={rt.secret}"
    instance.publish(port, rt.secret)
    print(f"EventLens desktop {paths.VERSION}\nOpen this link (it only works on this computer):\n  {link}")
    log.info("started version %s on port %s", paths.VERSION, port)

    server = uvicorn.Server(uvicorn.Config(build_app(rt), host="127.0.0.1", port=port, log_level="warning"))
    rt.quit = lambda: setattr(server, "should_exit", True)

    def toggle_pause() -> None:
        engine.set_paused(not engine.paused)

    icon = tray_mod.Tray(
        open_ui=lambda: webbrowser.open(link), toggle_pause=toggle_pause, is_paused=lambda: engine.paused,
        check_updates=lambda: (rt.check_update(), webbrowser.open(link) if rt.update else None), quit_app=rt.quit,
        version=paths.VERSION,
    )
    rt.tray_running = icon.start()
    if not rt.tray_running and args.background:
        log.warning("no notification-area icon available; the page can still be opened from the link in the log")

    def updates() -> None:
        # once a day while linked; a found update only shows in the page and the icon menu, nothing installs by itself
        while not server.should_exit:
            if store.get_setting("server"):
                rt.check_update()
            for _ in range(CHECK_EVERY):
                if server.should_exit:
                    return
                time.sleep(1)

    threading.Thread(target=updates, name="update-check", daemon=True).start()
    if not (args.no_browser or args.background):
        webbrowser.open(link)
    try:
        server.run()
    finally:
        icon.stop()
        engine.stop()
        instance.forget()
        instance.release()
    return 0


if __name__ == "__main__":
    sys.exit(main())
