"""Development-only bounded receiver: retain alert names/status, never payloads.
No host port is published. Replace this sink with an owned production receiver.
"""

import json
import threading
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

alerts = deque(maxlen=100)
lock = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 65536:
                raise ValueError()
            data = json.loads(self.rfile.read(length))
            safe = [
                {
                    "alertname": str(row.get("labels", {}).get("alertname", ""))[:100],
                    "status": "resolved"
                    if row.get("status") == "resolved"
                    else "firing",
                }
                for row in data.get("alerts", [])[:100]
            ]
            with lock:
                alerts.extend(safe)
            self.send_response(200)
        except (ValueError, TypeError, AttributeError):
            self.send_response(400)
        self.end_headers()

    def do_GET(self):
        with lock:
            raw = json.dumps(list(alerts)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
