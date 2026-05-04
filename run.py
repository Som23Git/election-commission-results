#!/usr/bin/env python3
"""
Run scraper + serve dashboard on http://<host>:<port>
Default port 8765; if busy, tries the next ports up. Override with ECI_DASHBOARD_PORT.

Environment:
  ECI_BIND_HOST          Address to bind (default 127.0.0.1; use 0.0.0.0 in Docker/Codespaces).
  SKIP_BROWSER           If 1/true, do not open a browser (typical in containers).
  ECI_WATCHER_TTL_SEC    Presence timeout for live viewer count (default 45).
One command, two threads. Ctrl+C stops both.
"""
import http.server
import json
import os
import re
import socketserver
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path

HERE = Path(__file__).parent
DEFAULT_PORT = 8765
PORT_TRIES = 25
# 0.0.0.0 so Docker / Codespaces port forwarding can reach the dashboard
BIND_HOST = os.environ.get("ECI_BIND_HOST", "127.0.0.1").strip() or "127.0.0.1"

_WATCH_TTL = float(os.environ.get("ECI_WATCHER_TTL_SEC", "45"))
_WATCHERS: dict[str, float] = {}
_WATCHERS_LOCK = threading.Lock()
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-5][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$")


def _watchers_prune_and_count(now: float) -> int:
    with _WATCHERS_LOCK:
        stale = [k for k, t in _WATCHERS.items() if now - t > _WATCH_TTL]
        for k in stale:
            del _WATCHERS[k]
        return len(_WATCHERS)


def _watchers_touch(client_id: str) -> int:
    """Register a dashboard tab (UUID) and return how many are still within TTL."""
    now = time.monotonic()
    cid = (client_id or "").strip()
    if not _UUID_RE.match(cid):
        return _watchers_prune_and_count(now)
    cid = cid.lower()
    with _WATCHERS_LOCK:
        stale = [k for k, t in _WATCHERS.items() if now - t > _WATCH_TTL]
        for k in stale:
            del _WATCHERS[k]
        _WATCHERS[cid] = now
        if len(_WATCHERS) > 5000:
            for k, _ in sorted(_WATCHERS.items(), key=lambda kv: kv[1])[:2000]:
                del _WATCHERS[k]
        return len(_WATCHERS)


def _make_httpd(port: int) -> socketserver.TCPServer:
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(HERE), **kwargs)

        def log_message(self, *args, **kwargs):
            pass

        def _send_json(self, code: int, payload: dict) -> None:
            body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            if path == "/api/watchers":
                n = _watchers_prune_and_count(time.monotonic())
                self._send_json(
                    200,
                    {
                        "watchers": n,
                        "ttl_sec": int(_WATCH_TTL),
                    },
                )
                return
            if path == "/api/ping":
                qs = urllib.parse.parse_qs(parsed.query)
                raw_id = (qs.get("id") or [""])[0]
                n = _watchers_touch(raw_id)
                self._send_json(200, {"ok": True, "watchers": n})
                return
            super().do_GET()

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
