"""A small speed-test server for the NetScope Speed Test.

Run it on any machine on the network you want to test (a laptop, a Raspberry Pi, a server):

    python -m netscope.net.speedserver --host 0.0.0.0 --port 8099

then enter  http://<that machine>:8099  as the server in the NetScope Speed Test.  It speaks the
same two endpoints as Cloudflare's public test, so the NetScope client works with either:

    GET  /__down?bytes=N   N bytes of incompressible data (N is capped at 1 GiB per request)
    POST /__up             the body is read and discarded

It binds to 127.0.0.1 unless you pass --host.  It has no authentication and will send or accept
as much data as a client asks for, so run it only on a network you control.
"""
from __future__ import annotations

import argparse
import os
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_DOWN = 1 << 30
BLOCK = 64 * 1024
_NOISE = os.urandom(BLOCK)  # random so that compression or WAN optimisation cannot shrink it


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"   # keep-alive: the client reuses one connection per stream
    server_version = "NetScopeSpeed/1"
    quiet = True
    limit_bps: float | None = None   # per-connection ceiling in bytes/s (tests, link emulation)

    def handle(self):
        try:
            super().handle()
        except (ConnectionError, TimeoutError):   # the client went away mid-request: nothing to report
            self.close_connection = True

    _due = 0.0
    BURST_S = 0.1    # how far behind schedule a connection may be and still catch up

    def _pace(self, nbytes: int) -> None:
        """Hold this connection to `limit_bps`.  Each block gets an absolute due time, so a sleep that
        overshoots (a busy machine, a coarse timer) is made up on the next block and the average rate
        stays at the limit.  Catching up is limited to BURST_S: after a longer pause there is no burst."""
        if self.limit_bps:
            now = time.perf_counter()
            self._due = max(self._due, now - self.BURST_S) + nbytes / self.limit_bps
            if self._due > now:
                time.sleep(self._due - now)

    def log_message(self, fmt, *args):  # noqa: A003
        if not self.quiet:
            super().log_message(fmt, *args)

    def _send(self, code: int, body: bytes = b"", ctype: str = "text/plain") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if body and self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        u = urllib.parse.urlsplit(self.path)
        if u.path == "/__down":
            try:
                n = int(urllib.parse.parse_qs(u.query).get("bytes", ["0"])[0])
            except ValueError:
                return self._send(400, b"bytes must be an integer")
            n = max(0, min(n, MAX_DOWN))
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(n))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            left = n
            try:
                while left > 0:
                    k = min(left, BLOCK)
                    self.wfile.write(_NOISE[:k])
                    self._pace(k)
                    left -= k
            except (BrokenPipeError, ConnectionResetError):   # the client stopped reading: normal
                self.close_connection = True
            return None
        if u.path in ("/", ""):
            return self._send(200, b"NetScope speed-test server\n")
        return self._send(404, b"not found")

    do_HEAD = do_GET  # noqa: N815

    def do_POST(self):  # noqa: N802
        try:
            left = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self.close_connection = True
            return self._send(411, b"Content-Length required")
        if urllib.parse.urlsplit(self.path).path != "/__up":
            # Read the body so the next request on this connection starts where it should.
            if left > BLOCK:
                self.close_connection = True
            else:
                self.rfile.read(left)
            return self._send(404, b"not found")
        got = 0
        try:
            while left > 0:
                chunk = self.rfile.read(min(left, BLOCK))
                if not chunk:
                    break
                left -= len(chunk)
                got += len(chunk)
                self._pace(len(chunk))
        except (ConnectionResetError, TimeoutError):
            self.close_connection = True
            return None
        return self._send(200, f'{{"received":{got}}}'.encode(), "application/json")


def make_server(host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    return srv


def start_in_thread(host: str = "127.0.0.1", port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    """For tests and tools: a running server and its base URL."""
    srv = make_server(host, port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://{srv.server_address[0]}:{srv.server_address[1]}"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--host", default="127.0.0.1", help="address to listen on (default 127.0.0.1)")
    ap.add_argument("--port", type=int, default=8099)
    ap.add_argument("--limit-mbps", type=float, default=0,
                    help="cap each connection at this rate, to emulate a slower link (default: off)")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()
    Handler.quiet = not a.verbose
    Handler.limit_bps = a.limit_mbps * 125_000 if a.limit_mbps else None
    srv = make_server(a.host, a.port)
    print(f"NetScope speed-test server on http://{a.host}:{a.port}  (Ctrl-C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
