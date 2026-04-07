#!/usr/bin/env python3
"""Start a stub HTTP server (accepts POST /v1/traces) and run generator.py metrics.

Usage (with httpx installed, e.g. from ``api/`` venv)::

    cd api && uv run python ../Docs/load-testing/record_local_baseline.py
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", 0))
        if length:
            self.rfile.read(length)
        if self.path.rstrip("/").endswith("/v1/traces"):
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def log_message(self, format: str, *args: object) -> None:  # noqa: A003
        return


def _load_generator():
    gen_path = Path(__file__).resolve().parent / "generator.py"
    spec = importlib.util.spec_from_file_location("pt_load_gen", gen_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def main() -> None:
    mod = _load_generator()
    port = 19876
    server = HTTPServer(("127.0.0.1", port), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    time.sleep(0.2)
    try:
        out = asyncio.run(mod.generate_load(f"http://127.0.0.1:{port}", 50, 3, "langgraph"))
        print(json.dumps(out, indent=2))
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
