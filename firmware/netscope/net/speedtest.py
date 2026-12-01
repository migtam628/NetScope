"""Internet speed test: HTTP download, upload, latency and jitter against a server the technician chooses.

Wire protocol (the same one Cloudflare's public test uses, and the one `netscope.net.speedserver`
implements, so a technician can run their own server on a trusted LAN host):

    GET  <base>/__down?bytes=N   ->  N bytes of body
    POST <base>/__up             ->  body is read and discarded

What the numbers are
--------------------
TCP goodput over HTTP, from this device to that server, on whichever route the operating system
picks.  Several parallel streams run for a fixed time; the first quarter of the run is thrown away
(TCP slow start, connection set-up) and the rate is the bytes that arrived after that, divided by
the time they took.  Latency is the time for an empty request on a warm connection, and jitter is
the mean change between consecutive samples.

What they are not
-----------------
* Not a certification or a standards-based test (RFC 6349, ITU-T Y.1564).
* Not loaded latency (bufferbloat): latency is measured while the link is idle.
* Not a 10 Gb/s instrument: a Python HTTP client is limited by the CPU well below that.  Use iperf3
  (the LAN half of the tool) for multi-gigabit links.
* Only as good as the server and the path to it.  Pointing it at a server on this device or on the
  same LAN measures that, not the internet; the result says so (`loopback`).

Timing uses time.perf_counter(): time.monotonic() ticks at about 15 ms on Windows, which reads a
sub-millisecond LAN latency as zero.

STATUS: the code is exercised against `netscope.net.speedserver` on the loopback interface in the
unit tests.  It has not been run across a real WAN or on the device.
"""
from __future__ import annotations

import http.client
import ipaddress
import os
import socket
import ssl
import statistics
import threading
import time
import urllib.parse

DEFAULT_SERVER = "https://speed.cloudflare.com"
DOWN_CHUNK = 10_000_000          # bytes asked for per download request
READ_BLOCK = 256 * 1024
UP_MIN, UP_MAX, UP_START = 64 * 1024, 4 * 1024 * 1024, 256 * 1024
UP_TARGET_S = 0.3                # aim each upload request at about this duration
WARMUP_FRACTION = 0.25
LATENCY_SAMPLES = 10


class SpeedtestError(Exception):
    """The test could not be run or completed."""


def normalise(server: str) -> tuple[str, str, str, int, str]:
    """-> (base url, scheme, host, port, path prefix).  A bare host name means HTTPS."""
    s = (server or "").strip()
    if not s:
        raise SpeedtestError("no speed-test server given")
    if "://" not in s:
        s = "https://" + s
    u = urllib.parse.urlsplit(s)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise SpeedtestError(f"'{server}' is not an http(s) address")
    port = u.port or (443 if u.scheme == "https" else 80)
    prefix = u.path.rstrip("/")
    netloc = u.hostname if ":" not in u.hostname else f"[{u.hostname}]"
    if u.port:
        netloc += f":{u.port}"
    return f"{u.scheme}://{netloc}{prefix}", u.scheme, u.hostname, port, prefix


class _Target:
    def __init__(self, server: str, source_ip: str | None, timeout: float):
        self.base, self.scheme, self.host, self.port, self.prefix = normalise(server)
        self.source_ip, self.timeout = source_ip, timeout
        self.ctx = ssl.create_default_context() if self.scheme == "https" else None

    def resolve(self) -> tuple[str, float]:
        t0 = time.perf_counter()
        try:
            infos = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        except socket.gaierror as e:
            raise SpeedtestError(f"could not resolve {self.host}: {e.strerror or e}") from None
        return infos[0][4][0], (time.perf_counter() - t0) * 1000

    def connect(self) -> http.client.HTTPConnection:
        """A new connection.  It connects by host name, so SNI and certificate checks are correct;
        `resolve()` is only for the DNS timing and the loopback check."""
        src = (self.source_ip, 0) if self.source_ip else None
        if self.scheme == "https":
            return http.client.HTTPSConnection(self.host, self.port, timeout=self.timeout,
                                               context=self.ctx, source_address=src)
        return http.client.HTTPConnection(self.host, self.port, timeout=self.timeout, source_address=src)

    def path(self, tail: str) -> str:
        return f"{self.prefix}/{tail}"

    def headers(self, extra: dict | None = None) -> dict:
        h = {"Host": self.host if self.port in (80, 443) else f"{self.host}:{self.port}",
             "User-Agent": "NetScope-speedtest", "Connection": "keep-alive", "Accept-Encoding": "identity"}
        h.update(extra or {})
        return h


def _check(resp: http.client.HTTPResponse) -> None:
    if 300 <= resp.status < 400:
        raise SpeedtestError(f"the server redirected the request (HTTP {resp.status}): "
                             f"a captive portal or the wrong address")
    if resp.status != 200:
        raise SpeedtestError(f"the server answered HTTP {resp.status}")


def _latency(t: _Target, samples: int) -> tuple[list[float], float]:
    """Empty requests on one warm connection.  Returns (ms per request, connect ms)."""
    c = t.connect()
    t0 = time.perf_counter()
    try:
        c.connect()
    except (OSError, ssl.SSLError) as e:
        raise SpeedtestError(f"could not connect to {t.host}:{t.port}: {e}") from None
    connect_ms = (time.perf_counter() - t0) * 1000
    out: list[float] = []
    try:
        for i in range(samples + 1):
            t1 = time.perf_counter()
            try:
                c.request("GET", t.path("__down?bytes=0"), headers=t.headers())
                r = c.getresponse()
                _check(r)
                r.read()
            except (OSError, http.client.HTTPException) as e:
                raise SpeedtestError(f"latency probe failed: {e}") from None
            if i:  # the first request pays for any lazy set-up on the server: not counted
                out.append((time.perf_counter() - t1) * 1000)
    finally:
        c.close()
    return out, connect_ms


def jitter(ms: list[float]) -> float:
    """Mean absolute difference between consecutive samples."""
    return statistics.fmean(abs(b - a) for a, b in zip(ms, ms[1:])) if len(ms) > 1 else 0.0


def _share(start: float, end: float, lo: float, hi: float) -> float:
    """The fraction of a transfer step that falls inside [lo, hi], assuming it ran at a steady rate."""
    if end <= start:                                   # a point sample
        return 1.0 if lo <= start <= hi else 0.0
    return max(0.0, min(end, hi) - max(start, lo)) / (end - start)


def rate_mbps(events: list[tuple[float, float, int]], seconds: float) -> tuple[float, bool]:
    """Goodput in Mb/s from (start, end, bytes) steps, in seconds since the phase began.
    -> (rate, warm-up excluded).

    Each step is spread evenly over the time it took, and only the part inside the measuring window
    counts.  That matters for upload: a request is only known to have arrived when it is acknowledged,
    and on a slow link one request is a good fraction of the window.  Counting it whole at its
    acknowledgement (as a point) reads high by about one request per stream; spreading it does not.

    The window runs from 25% of the time the run actually took to its end (the planned time, or when
    the last step finished if that was sooner, as when a fast link hits the data cap)."""
    events = [e for e in events if e[2] > 0]
    if not events:
        return 0.0, False
    last = max(e[1] for e in events)
    end = min(seconds, last)
    lo = end * WARMUP_FRACTION
    if end - lo >= 0.25:
        moved = sum(n * _share(s, e, lo, end) for s, e, n in events)
        return moved * 8 / (end - lo) / 1e6, True
    return sum(n for _, _, n in events) * 8 / max(last, 1e-6) / 1e6, False     # too short to trim


class _Phase:
    """Shared state for the worker threads of one direction."""

    def __init__(self, seconds: float, max_bytes: int):
        self.t0 = time.perf_counter()
        self.deadline = self.t0 + seconds
        self.max_bytes, self.total = max_bytes, 0
        self.events: list[tuple[float, float, int]] = []
        self.errors: list[str] = []
        self.lock = threading.Lock()

    @property
    def done(self) -> bool:
        return time.perf_counter() >= self.deadline or self.total >= self.max_bytes

    def add(self, started: float, n: int) -> None:
        """`n` bytes moved between `started` (a perf_counter time) and now."""
        now = time.perf_counter()
        with self.lock:
            self.events.append((started - self.t0, now - self.t0, n))
            self.total += n

    def fail(self, msg: str) -> None:
        with self.lock:
            self.errors.append(msg)


def _download_worker(t: _Target, ph: _Phase) -> None:
    try:
        c = t.connect()
        while not ph.done:
            c.request("GET", t.path(f"__down?bytes={DOWN_CHUNK}"), headers=t.headers())
            r = c.getresponse()
            _check(r)
            declared = r.getheader("Content-Length")
            if declared is not None and int(declared) != DOWN_CHUNK:
                raise SpeedtestError("the server does not implement /__down?bytes=N")
            since = time.perf_counter()          # data flows from here; the wait for headers is not "moving"
            while True:
                if ph.done:
                    c.close()          # abandon the rest of this response
                    return
                data = r.read1(READ_BLOCK)   # what has arrived, not a full block: finer timing
                if not data:
                    break
                ph.add(since, len(data))
                since = time.perf_counter()
        c.close()
    except (OSError, http.client.HTTPException, SpeedtestError, ValueError) as e:
        ph.fail(str(e) or type(e).__name__)


def _upload_worker(t: _Target, ph: _Phase, pool: bytes) -> None:
    try:
        c = t.connect()
        size = UP_START
        while not ph.done:
            body = pool[:size]
            t1 = time.perf_counter()
            c.request("POST", t.path("__up"), body=body,
                      headers=t.headers({"Content-Type": "application/octet-stream",
                                         "Content-Length": str(len(body))}))
            r = c.getresponse()
            _check(r)
            r.read()
            took = max(time.perf_counter() - t1, 1e-3)
            ph.add(t1, len(body))      # known to have arrived when acknowledged; spread over the request
            size = int(min(UP_MAX, max(UP_MIN, size * (0.5 + 0.5 * UP_TARGET_S / took))))
        c.close()
    except (OSError, http.client.HTTPException, SpeedtestError, ValueError) as e:
        ph.fail(str(e) or type(e).__name__)


def _direction(worker, t: _Target, seconds: float, streams: int, max_bytes: int, *extra) -> dict:
    ph = _Phase(seconds, max_bytes)
    threads = [threading.Thread(target=worker, args=(t, ph, *extra), daemon=True) for _ in range(streams)]
    for th in threads:
        th.start()
    for th in threads:
        th.join(seconds + t.timeout + 5)
    if not ph.events:
        raise SpeedtestError(ph.errors[0] if ph.errors else "no data was transferred")
    rate, trimmed = rate_mbps(ph.events, seconds)
    return dict(mbps=rate, mbytes=ph.total / 1e6, capped=ph.total >= max_bytes,
                errors=len(ph.errors), trimmed=trimmed)


def run(server: str, seconds: float = 8, streams: int = 4, max_bytes: int = 250_000_000,
        source_ip: str | None = None, timeout: float = 10.0) -> dict:
    """Measure latency, jitter, download and upload against `server`.  Raises SpeedtestError."""
    seconds = min(max(float(seconds), 2.0), 30.0)
    t = _Target(server, source_ip, timeout)
    addr, dns_ms = t.resolve()
    lat, connect_ms = _latency(t, LATENCY_SAMPLES)
    down = _direction(_download_worker, t, seconds, streams, max_bytes)
    up = _direction(_upload_worker, t, seconds, streams, max_bytes, os.urandom(UP_MAX))
    ip = ipaddress.ip_address(addr.split("%")[0])
    return dict(server=t.base, resolved=addr, loopback=ip.is_loopback, seconds=seconds, streams=streams,
                dns_ms=round(dns_ms, 1), connect_ms=round(connect_ms, 1),
                latency_ms=round(statistics.median(lat), 1), latency_min_ms=round(min(lat), 1),
                latency_max_ms=round(max(lat), 1), jitter_ms=round(jitter(lat), 1),
                download_mbps=round(down["mbps"], 1), down_mbytes=round(down["mbytes"], 1),
                down_capped=down["capped"], upload_mbps=round(up["mbps"], 1),
                up_mbytes=round(up["mbytes"], 1), up_capped=up["capped"],
                errors=down["errors"] + up["errors"],
                warmup_excluded=down["trimmed"] and up["trimmed"])
