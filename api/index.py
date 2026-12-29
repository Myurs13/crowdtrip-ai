"""Vercel Python Serverless Entrypoint for CrowdTrip AI.

Forwards incoming Vercel HTTP requests to the existing aiohttp application
without duplicating backend routes, middlewares, or security logic.
"""
from __future__ import annotations

import asyncio
import http.client
import sys
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aiohttp import web
from server.app import create_app

_lock = threading.Lock()
_port: int | None = None


def _ensure_local_server() -> int:
    global _port
    if _port is not None:
        return _port
    with _lock:
        if _port is not None:
            return _port
        ready = threading.Event()
        holder: dict[str, int] = {}

        def _run() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

            async def _start() -> None:
                app = create_app()
                runner = web.AppRunner(app, access_log=None)
                await runner.setup()
                site = web.TCPSite(runner, "127.0.0.1", 0)
                await site.start()
                sockets = site._server.sockets  # type: ignore[union-attr]
                holder["port"] = sockets[0].getsockname()[1]
                ready.set()

            loop.run_until_complete(_start())
            loop.run_forever()

        t = threading.Thread(target=_run, daemon=True)
        t.start()
        ready.wait(timeout=15)
        _port = holder["port"]
        return _port


class handler(BaseHTTPRequestHandler):
    def _resolve_target_path(self) -> str:
        parts = urlsplit(self.path)
        params = parse_qsl(parts.query, keep_blank_values=True)
        override = None
        kept: list[tuple[str, str]] = []
        for k, v in params:
            if k == "__path" and override is None:
                override = v
            else:
                kept.append((k, v))
        target = override if override else parts.path
        qs = urlencode(kept)
        return f"{target}?{qs}" if qs else target

    def _proxy(self, method: str) -> None:
        port = _ensure_local_server()
        target_path = self._resolve_target_path()
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length > 0 else None
        fwd_headers = {
            k: v for k, v in self.headers.items()
            if k.lower() not in ("host", "connection", "content-length")
        }
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=25)
        try:
            conn.request(method, target_path, body=body, headers=fwd_headers)
            resp = conn.getresponse()
            data = resp.read()
            self.send_response(resp.status)
            for k, v in resp.getheaders():
                if k.lower() in ("transfer-encoding", "connection", "content-length"):
                    continue
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        finally:
            conn.close()

    def do_GET(self) -> None:
        self._proxy("GET")

    def do_POST(self) -> None:
        self._proxy("POST")

    def do_PATCH(self) -> None:
        self._proxy("PATCH")

    def do_PUT(self) -> None:
        self._proxy("PUT")

    def do_DELETE(self) -> None:
        self._proxy("DELETE")

    def do_OPTIONS(self) -> None:
        self._proxy("OPTIONS")

    def log_message(self, format: str, *args) -> None:
        return
