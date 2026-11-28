import argparse
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

WEB_DIR = Path(__file__).parent.parent.parent / "web"
PORT = 8000

STATE = {"np": None}   # 웹 응답용 최근 조회 결과. targets.pc.app이 갱신한다.


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/now-playing":
            self._json(STATE["np"] or {})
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


def serve(port=PORT):
    HTTPServer(("", port), _Handler).serve_forever()


def main():
    from core.sources.registry import NAMES
    from targets.pc.app import run

    parser = argparse.ArgumentParser(prog="hub")
    parser.add_argument("--source", default="fake", choices=list(NAMES))
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    run({"source": args.source, "port": args.port, "verbose": args.verbose})


if __name__ == "__main__":
    main()
