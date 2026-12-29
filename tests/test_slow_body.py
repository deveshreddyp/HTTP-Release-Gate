"""Exercise --timeout-ms while reading a real HTTP 200 response body."""
import json
import subprocess
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SlowBodyHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        # Send headers immediately so only reading the body requires a wait.
        time.sleep(0.6)
        try:
            self.wfile.write(b"ok")
        except (BrokenPipeError, ConnectionResetError):
            # The short-timeout client may already have closed the socket.
            pass

    def log_message(self, *args):
        pass


class SlowBodyTests(unittest.TestCase):
    def test_socket_timeout_applies_after_headers(self):
        with HTTPServer(("127.0.0.1", 0), SlowBodyHandler) as server:
            worker = threading.Thread(target=server.serve_forever, args=(0.05,))
            worker.start()
            try:
                for timeout_ms, code, decision, outcome in (
                    (3000, 0, "pass", "ok"),
                    (200, 1, "block", "transport_error"),
                ):
                    with self.subTest(timeout_ms=timeout_ms):
                        result = subprocess.run(
                            [sys.executable, "-m", "http_release_gate",
                             "--port", str(server.server_port), "--route", "/work",
                             "--samples", "1", "--timeout-ms", str(timeout_ms),
                             "--format", "json"],
                            cwd=ROOT, capture_output=True, text=True, timeout=8, check=False,
                        )
                        self.assertEqual(result.returncode, code, result.stderr or result.stdout)
                        report = json.loads(result.stdout)
                        self.assertEqual(report["decision"], decision)
                        self.assertEqual(report["outcomes"], {outcome: 1})
            finally:
                server.shutdown()
                worker.join()
