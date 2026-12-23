#!/usr/bin/env python3
"""Local receiver for the webhooks sent by Odoo.

POST <any path> stores a call, GET /calls lists them (newest first) and
DELETE /calls clears the list.
"""

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CALLS = []


class Receiver(BaseHTTPRequestHandler):
    def _reply(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        CALLS.insert(0, json.loads(body or b"{}"))
        self._reply({"status": "ok"})

    def do_GET(self):
        self._reply(CALLS)

    def do_DELETE(self):
        CALLS.clear()
        self._reply([])


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8187
    ThreadingHTTPServer(("127.0.0.1", port), Receiver).serve_forever()
