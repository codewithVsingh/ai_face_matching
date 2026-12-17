"""Run:  python -m eventlens_desktop            (background uploader + the page in your browser)
        python -m eventlens_desktop --no-ui     (watch and upload only)
        python -m eventlens_desktop --cull DIR  (analyse a folder and print a summary; nothing is changed)
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
import time
import webbrowser

from eventlens_desktop import paths, store


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="eventlens_desktop")
    ap.add_argument("--no-ui", action="store_true", help="watch folders and upload; open no page")
    ap.add_argument("--no-browser", action="store_true", help="print the link instead of opening it")
    ap.add_argument("--port", type=int, default=0, help="local port (default: a free one)")
    ap.add_argument("--cull", metavar="FOLDER", help="analyse FOLDER, print a summary, change nothing")
    args = ap.parse_args(argv)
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

    from eventlens_desktop.server import Runtime, build_app

    port = args.port or _free_port()
    rt = Runtime(engine, port)
    link = f"http://127.0.0.1:{port}/?k={rt.secret}"
    print(f"EventLens desktop {paths.VERSION}\nOpen this link (it only works on this computer):\n  {link}")
    if not args.no_browser:
        webbrowser.open(link)
    try:
        uvicorn.run(build_app(rt), host="127.0.0.1", port=port, log_level="warning")
    finally:
        engine.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
