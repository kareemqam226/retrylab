"""A deliberately unreliable HTTP server that records when each request arrived."""
import random
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Recorder:
    def __init__(self):
        self.lock = threading.Lock()
        self.times = []
        self.count = 0
        self.failures = 0

    def hit(self):
        with self.lock:
            self.count += 1
            self.times.append(time.monotonic())
            return self.count

    def fail(self):
        with self.lock:
            self.failures += 1


def make_server(failure_rate=0.3, seed=None, port=0):
    rng = random.Random(seed)
    rec = Recorder()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            if self.path == "/stats":
                with rec.lock:
                    times = list(rec.times)
                    count, failures = rec.count - 1, rec.failures
                body = ("%d %d %s" % (count, failures, ",".join("%.6f" % t for t in times))).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            rec.hit()
            if rng.random() < failure_rate:
                rec.fail()
                body = b"busy"
                self.send_response(503)
            else:
                body = b"ok"
                self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.daemon_threads = True
    return httpd, rec
