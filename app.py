#!/usr/bin/env python3
"""Entry point for the local Book-to-VN JSON configuration editor."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import threading
import webbrowser

from vnconfig.editor_server import BookServer, create_server as create_editor_server


def resource_root() -> Path:
    """Return the directory containing source or PyInstaller-bundled resources."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


ROOT = resource_root()
WEB_ROOT = ROOT / "web"


def create_server(host: str, port: int) -> BookServer:
    """Create the editor server using this application's bundled web root."""
    return create_editor_server(host, port, WEB_ROOT)


def main() -> None:
    """Parse command-line options, start the local server, and open the browser UI."""
    parser = argparse.ArgumentParser(description="Book-to-VN JSON configuration editor")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    server = create_server(args.host, args.port)
    url = f"http://{args.host}:{server.server_address[1]}/"
    print(f"Book-to-VN Config Helper running at {url}")
    print("Press Ctrl+C to stop.")
    if not args.no_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
