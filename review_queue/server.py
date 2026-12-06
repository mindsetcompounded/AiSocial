"""Small local web server for the review queue (Python standard library only)."""

from __future__ import annotations

import json
import mimetypes
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .store import InvalidInput, NotFound, Store

STATIC = Path(__file__).parent / "static"
ROUTE = re.compile(r"^/api/videos/([^/]+)(?:/(approve|reject|reopen))?$")
MEDIA = re.compile(r"^/media/([^/]+)$")
MAX_BODY = 1_000_000


def make_handler(store: Store):
    class Handler(BaseHTTPRequestHandler):
        server_version = "ReviewQueue/0.1"

        def log_message(self, fmt, *args):  # quieter console
            pass

        # -- helpers -------------------------------------------------------
        def _json(self, data, status=HTTPStatus.OK):
            body = json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _error(self, status, msg):
            self._json({"error": msg}, status)

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                raise InvalidInput("Request too large")
            if not n:
                return {}
            data = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(data, dict):
                raise InvalidInput("Expected a JSON object")
            return data

        # -- GET -----------------------------------------------------------
        def do_GET(self):
            url = urlparse(self.path)
            try:
                if url.path in ("/", "/index.html"):
                    return self._file(STATIC / "index.html")
                if url.path == "/api/videos":
                    status = parse_qs(url.query).get("status", ["pending"])[0]
                    return self._json({"items": store.list(status), "counts": store.counts()})
                m = ROUTE.match(url.path)
                if m and not m.group(2):
                    return self._json(store.get(m.group(1)))
                m = MEDIA.match(url.path)
                if m:
                    p = store.video_path(m.group(1))
                    if not p:
                        raise NotFound(m.group(1))
                    return self._file(p)
                self._error(HTTPStatus.NOT_FOUND, "Not found")
            except NotFound:
                self._error(HTTPStatus.NOT_FOUND, "Video not found")

        def _file(self, path: Path):
            size = path.stat().st_size
            ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            start, end = 0, size - 1
            rng = self.headers.get("Range")
            m = re.match(r"bytes=(\d*)-(\d*)$", rng or "")
            if m and (m.group(1) or m.group(2)):
                if m.group(1):
                    start = int(m.group(1))
                    end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
                else:
                    start = max(size - int(m.group(2)), 0)
                if start > end:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
                self.send_response(HTTPStatus.PARTIAL_CONTENT)
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            else:
                self.send_response(HTTPStatus.OK)
            length = end - start + 1 if size else 0
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            self.end_headers()
            with path.open("rb") as f:
                f.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = f.read(min(65536, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)

        # -- POST ----------------------------------------------------------
        def do_POST(self):
            m = ROUTE.match(urlparse(self.path).path)
            if not m:
                return self._error(HTTPStatus.NOT_FOUND, "Not found")
            vid, action = m.groups()
            try:
                body = self._body()
                note = str(body.get("note", ""))
                reviewer = str(body.get("reviewer", ""))
                if action == "approve":
                    item = store.approve(vid, note, reviewer, edits=body.get("edits"))
                elif action == "reject":
                    item = store.reject(vid, note, reviewer)
                elif action == "reopen":
                    item = store.reopen(vid, reviewer)
                else:
                    item = store.update(vid, body.get("edits", {}))
                self._json(item)
            except NotFound:
                self._error(HTTPStatus.NOT_FOUND, "Video not found")
            except (InvalidInput, json.JSONDecodeError) as e:
                self._error(HTTPStatus.BAD_REQUEST, str(e))

    return Handler


def serve(store: Store, host: str = "127.0.0.1", port: int = 8765):
    httpd = ThreadingHTTPServer((host, port), make_handler(store))
    print(f"Review queue running at http://{host}:{port}  (Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
