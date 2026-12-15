"""A local stand-in for the AI provider, for browser walkthroughs and manual runs.

    python tests/fake_groq.py [port]      (default 8099)

Start the API with AFM_AI_BASE_URL=http://127.0.0.1:8099/v1 and any non-empty AFM_GROQ_API_KEY value
(for example "local-fake"): no request then leaves the machine and the real key is never involved.
"""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        system = (body.get("messages") or [{}])[0].get("content", "")
        if "album names" in system:
            content = {
                "albums": ["Getting Ready", "Ceremony", "Portraits", "Reception", "Highlights"]
            }
        else:
            content = {
                "description": "A relaxed day of celebration with family and friends, "
                "captured in photographs worth keeping."
            }
        out = json.dumps(
            {
                "choices": [{"message": {"content": json.dumps(content)}}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 60},
            }
        ).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *args):  # quiet
        pass


if __name__ == "__main__":
    HTTPServer(
        ("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 8099), Handler
    ).serve_forever()
