#!/usr/bin/env python3
"""
Run scraper + serve dashboard on http://<host>:<port>
Default port 8765; if busy, tries the next ports up. Override with ECI_DASHBOARD_PORT.

Environment:
  ECI_BIND_HOST   Address to bind (default 127.0.0.1; use 0.0.0.0 in Docker/Codespaces).
  SKIP_BROWSER    If 1/true, do not open a browser (typical in containers).
One command, two threads. Ctrl+C stops both.
"""
import http.server
import os
import socketserver
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

HERE = Path(__file__).parent
DEFAULT_PORT = 8765
PORT_TRIES = 25
# 0.0.0.0 so Docker / Codespaces port forwarding can reach the dashboard
BIND_HOST = os.environ.get("ECI_BIND_HOST", "127.0.0.1").strip() or "127.0.0.1"


def _make_httpd(port: int) -> socketserver.TCPServer:
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(HERE), **kwargs)

        def log_message(self, *args, **kwargs):
            pass

    return socketserver.TCPServer((BIND_HOST, port), Handler)


def bind_dashboard_port() -> tuple[socketserver.TCPServer, int]:
    start = int(os.environ.get("ECI_DASHBOARD_PORT", str(DEFAULT_PORT)))
    last_err = None
    for port in range(start, start + PORT_TRIES):
        try:
            return _make_httpd(port), port
        except OSError as e:
            last_err = e
            continue
    raise SystemExit(
        f"Could not bind a dashboard port ({start}–{start + PORT_TRIES - 1}): {last_err}"
    )


def serve(httpd: socketserver.TCPServer) -> None:
    with httpd:
        httpd.serve_forever()


def main():
    print("Starting scraper + dashboard server…\n")
    httpd, port = bind_dashboard_port()
    t = threading.Thread(target=serve, args=(httpd,), daemon=True)
    t.start()
    host_hint = "localhost" if BIND_HOST in ("127.0.0.1", "localhost") else BIND_HOST
    print(f"  dashboard → http://{host_hint}:{port}/dashboard.html\n")
    skip_browser = os.environ.get("SKIP_BROWSER", "").lower() in ("1", "true", "yes")
    if not skip_browser:
        try:
            webbrowser.open(f"http://localhost:{port}/dashboard.html")
        except Exception:
            pass
    # Run scraper in foreground so logs show
    try:
        subprocess.run([sys.executable, str(HERE / "scraper.py")], check=False)
    except KeyboardInterrupt:
        print("\nbye.")


if __name__ == "__main__":
    main()
