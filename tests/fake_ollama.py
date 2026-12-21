"""A stand-in for Ollama: lists two models and records unload requests (keep_alive 0) in the file named by argv[2]."""
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

PORT, LOG = int(sys.argv[1]), sys.argv[2]


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, body):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # /api/tags and /api/ps both list these two
        self.reply(json.dumps({"models": [{"name": "qwen3.5:9b"}, {"name": "qwen3.5:4b"}]}).encode())

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        with open(LOG, "a") as f:
            f.write(self.path + " " + body.decode() + "\n")
        self.reply(b"{}")


HTTPServer(("127.0.0.1", PORT), H).serve_forever()
