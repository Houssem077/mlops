"""Disposable lab-only sink. NEVER expose this HTTP service outside the isolated VM.

Simple /notify receiver and /events inspector. Memory only; no persistence.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Lock

_lock = Lock()
_records = []
_seen_keys = set()


class Handler(BaseHTTPRequestHandler):
    def _respond(self, code, data):
        payload = json.dumps(data).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        if self.path != "/notify":
            return self._respond(404, {"error": "not_found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > 32768:
                return self._respond(413, {"error": "invalid_size"})
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict) or body.get("event", {}).get("type") != "AIOPS_ADMIN_ALERT":
                return self._respond(400, {"error": "invalid_payload"})
        except (ValueError, TypeError, AttributeError):
            return self._respond(400, {"error": "invalid_json"})
        key = self.headers.get("X-Idempotency-Key", "")
        if not key:
            return self._respond(400, {"error": "missing_idempotency_key"})
        with _lock:
            duplicate = key in _seen_keys
            if not duplicate:
                _seen_keys.add(key)
                _records.append({"key": key, "event": body["event"], "text": body.get("text", "")})
        self._respond(202, {"accepted": True, "duplicate": duplicate})

    def do_GET(self):
        if self.path == "/health":
            return self._respond(200, True)
        if self.path == "/events":
            with _lock:
                data = {"count": len(_records), "events": list(_records[-10:])}
            return self._respond(200, data)
        return self._respond(404, {"error": "not_found"})


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8081), Handler).serve_forever()
