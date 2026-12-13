"""A small Hugging Face for the tests: a hub that asks for a token and a license, and a CDN that gives the files to
whoever holds a signed link (and refuses requests that carry the token, so a leak of it would show)."""

import hashlib
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

GOOD, NO_LICENSE = "hf_testgood", "hf_testnolicense"


class Hub:
    def __init__(self, rate=0, port=0):
        self.files = {}          # path -> bytes
        self.gated = set()
        self.rate = rate         # bytes a second and connection, 0: as fast as it goes
        self.links = 0           # signed links given
        self.link_life = 1e9     # requests a link is good for
        self.uses = {}
        self.leaks = []          # requests to the CDN that carried the token
        self.broken = False
        hub = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def answer(self, code, body=b"", headers=()):
                self.send_response(code)
                for k, v in headers:
                    self.send_header(k, v)
                if not any(k == "Content-Length" for k, _ in headers):
                    self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)

            def handle_any(self):
                host = self.headers.get("Host", "")
                path, _, query = self.path.partition("?")
                given = (self.headers.get("Authorization") or "").replace("Bearer ", "")
                if host.startswith("localhost"):
                    return self.cdn(path, query, given)
                if path == "/api/whoami-v2":
                    if given not in (GOOD, NO_LICENSE):
                        return self.answer(401)
                    return self.answer(200, json.dumps({"name": "tester"}).encode())
                data = hub.files.get(path)
                if data is None:
                    return self.answer(404)
                if path in hub.gated and given != GOOD:
                    return self.answer(403 if given == NO_LICENSE else 401)
                if len(data) < 1000:  # small files: the hub itself gives them
                    return self.answer(200, data)
                hub.links += 1
                return self.answer(302, b"", [
                    ("Location", f"http://localhost:{hub.port}{path}?signed={hub.links}"),
                    ("X-Linked-Size", str(len(data))), ("X-Linked-Etag", f'"{hashlib.sha256(data).hexdigest()}"')])

            def cdn(self, path, query, given):
                if given:
                    hub.leaks.append(path)
                    return self.answer(400)
                hub.uses[query] = hub.uses.get(query, 0) + 1
                if hub.broken or "signed=" not in query or hub.uses[query] > hub.link_life:
                    return self.answer(403)
                data = hub.files[path]
                start, end = 0, len(data) - 1
                wanted = self.headers.get("Range")
                if wanted:
                    a, _, b = wanted.split("=")[1].partition("-")
                    start, end = int(a), int(b) if b else end
                body = data[start:end + 1]
                self.send_response(206 if wanted else 200)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Accept-Ranges", "bytes")
                if wanted:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
                self.end_headers()
                if self.command == "HEAD":
                    return None
                step = 65536
                for i in range(0, len(body), step):
                    self.wfile.write(body[i:i + step])
                    if hub.rate:
                        time.sleep(step / hub.rate)
                return None

            def do_GET(self):
                try:
                    self.handle_any()
                except (ConnectionError, OSError):
                    pass

            do_HEAD = do_GET

        class Server(ThreadingHTTPServer):
            def handle_error(self, request, client_address):
                pass  # a stopped download closes its connections

        self.server = Server(("127.0.0.1", port), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def add(self, repo, name, size, gated=False):
        path = f"/{repo}/resolve/main/{name}"
        self.files[path] = os.urandom(size)
        if gated:
            self.gated.add(path)
        return path[1:]
