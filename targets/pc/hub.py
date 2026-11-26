import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from core.engine import Engine

WEB_DIR = Path(__file__).parent.parent.parent / "web"
PORT = 8000

_state = {"np": None}


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/now-playing":
            self._json(_state["np"] or {})
        elif self.path in ("/", "/index.html"):
            self._file(WEB_DIR / "index.html", "text/html; charset=utf-8")
        elif self.path == "/app.js":
            self._file(WEB_DIR / "app.js", "application/javascript; charset=utf-8")
        else:
            self.send_response(404)
            self.end_headers()

    def _json(self, data):
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path, content_type):
        try:
            data = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except Exception:
            self.send_response(404)
            self.end_headers()

    def log_message(self, fmt, *args):
        pass


def _load_source(name):
    if name == "fake":
        from core.sources.fake import FakeSource
        return FakeSource(time.time)
    if name == "spotify":
        from core.sources.spotify import SpotifySource
        from targets.pc.adapters import http_get, http_post, store_read, store_write
        return SpotifySource(
            http={"get": http_get, "post": http_post},
            store_read=store_read,
            store_write=store_write,
        )
    raise ValueError(f"unknown source: {name}")


def main():
    parser = argparse.ArgumentParser(prog="hub")
    parser.add_argument("--source", default="fake", choices=["fake", "spotify"])
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    log = print if args.verbose else None
    source = _load_source(args.source)

    def on_change(np):
        _state["np"] = np
        label = f"{np.get('title', '')} — {np.get('artist', '')}" if np.get("title") else np.get("error") or ""
        print(f"[{np['state']}] {label}")

    engine = Engine(source, time.time, on_change, log=log)
    threading.Thread(target=engine.run, daemon=True).start()

    print(f"Hub running: http://localhost:{args.port}  (source={args.source})")
    HTTPServer(("", args.port), _Handler).serve_forever()


if __name__ == "__main__":
    main()
