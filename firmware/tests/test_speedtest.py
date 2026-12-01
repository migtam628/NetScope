"""Speed Test: the measurement code against a real server on the loopback interface, and the tool
against the simulator.

What this proves: the client counts bytes and time correctly (a throttled server with a known rate is
measured to within a few percent), reports failures plainly, and the tool turns numbers into the right
statuses.  What it does not prove: anything about a real WAN, a real TLS server, or the device.
"""
import http.client
import json
import socket
import threading
import time

import pytest

from netscope.engine.tools import TOOLS, run_tool
from netscope.hal import linux
from netscope.hal.base import Hal, HalError, HalUnsupported
from netscope.hal.sim import SCENARIOS, SimHal
from netscope.models import Status
from netscope.net import speedserver, speedtest
from netscope.reports import store as rstore


def serve(handler=speedserver.Handler):
    srv = speedserver.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


@pytest.fixture
def server():
    srv, base = serve()
    yield base
    srv.shutdown()
    srv.server_close()


def closed_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


# --------------------------------------------------------------------------- pure functions
def test_normalise_accepts_hosts_urls_and_prefixes():
    assert speedtest.normalise("speed.cloudflare.com")[:2] == ("https://speed.cloudflare.com", "https")
    assert speedtest.normalise(" http://10.0.0.5:8099/ ")[0] == "http://10.0.0.5:8099"
    base, scheme, host, port, prefix = speedtest.normalise("https://lab.example/speed/")
    assert (base, scheme, host, port, prefix) == ("https://lab.example/speed", "https", "lab.example", 443, "/speed")
    assert speedtest.normalise("http://[::1]:9000")[0] == "http://[::1]:9000"
    for bad in ("", "   ", "ftp://x.example", "http://"):
        with pytest.raises(speedtest.SpeedtestError):
            speedtest.normalise(bad)


def test_jitter_is_mean_change_between_samples():
    assert speedtest.jitter([10, 10, 10]) == 0
    assert speedtest.jitter([10, 12, 10, 12]) == 2
    assert speedtest.jitter([5]) == 0 and speedtest.jitter([]) == 0


def steps(rows):
    """(start, end, bytes) from (end, bytes) rows, each step starting where the previous one ended."""
    out, prev = [], 0.0
    for end, n in rows:
        out.append((prev, end, n))
        prev = end
    return out


def test_rate_excludes_the_warm_up_window():
    # 4 s run: the first second is slow (1 MB/s), then 10 MB/s.  Warm-up is the first 25% = 1 s.
    rows = [(i / 10, 100_000) for i in range(1, 11)] + [(1 + i / 10, 1_000_000) for i in range(1, 31)]
    rate, trimmed = speedtest.rate_mbps(steps(rows), 4.0)
    assert trimmed and rate == pytest.approx(80.0, rel=0.02)         # 10 MB/s = 80 Mb/s
    overall = sum(n for _, n in rows) * 8 / rows[-1][0] / 1e6
    assert overall < rate                                            # including warm-up would read low


def test_a_run_ended_early_by_the_data_cap_is_still_trimmed():
    """A gigabit link reaches a 250 MB cap in about 2 s of an 8 s test: the warm-up must scale with
    the time the run took, or the whole run falls inside it and slow start is counted."""
    rows = [(i / 100, 125_000) for i in range(1, 51)]                  # 0.5 s at 10 MB/s ...
    rows += [(0.5 + i / 100, 1_250_000) for i in range(1, 151)]       # ... then 125 MB/s for 1.5 s
    rate, trimmed = speedtest.rate_mbps(steps(rows), 8.0)              # planned 8 s, ended at 2.0 s
    assert trimmed and rate == pytest.approx(1000.0, rel=0.02)         # 125 MB/s = 1000 Mb/s


def test_rate_of_a_run_too_short_to_trim_uses_everything():
    rate, trimmed = speedtest.rate_mbps([(0.0, 0.05, 125_000), (0.05, 0.10, 125_000)], 4.0)
    assert not trimmed and rate == pytest.approx(20.0, rel=0.01)
    assert speedtest.rate_mbps([], 4.0) == (0.0, False)
    assert speedtest.rate_mbps([(0.0, 1.0, 0)], 4.0) == (0.0, False)


def test_staggered_requests_from_several_streams_add_up():
    """Four streams each send a 600 kB request that takes 0.3 s, back to back, starting at different
    moments: a steady 64 Mb/s in all."""
    events = []
    for stream in range(4):
        t = stream * 0.075
        while t < 4.0:
            events.append((t, t + 0.3, 600_000))
            t += 0.3
    rate, trimmed = speedtest.rate_mbps(events, 4.0)
    assert trimmed and rate == pytest.approx(4 * 600_000 / 0.3 * 8 / 1e6, rel=0.03)


def test_one_long_step_is_not_credited_whole_to_the_window():
    """One request carrying 3.9 MB takes the whole 3.9 s: 8 Mb/s.  Its bytes were moving all along, so
    only the part inside the window counts.  Counting all of it when it is acknowledged reads 10.7."""
    rate, _ = speedtest.rate_mbps([(0.0, 3.9, 3_900_000)], 4.0)
    assert rate == pytest.approx(8.0, rel=0.01)
    assert speedtest.rate_mbps([(3.9, 3.9, 3_900_000)], 4.0)[0] == pytest.approx(10.67, rel=0.01)


def test_a_zero_length_step_is_a_point_sample():
    rate, trimmed = speedtest.rate_mbps([(i / 10, i / 10, 100_000) for i in range(1, 41)], 4.0)
    assert trimmed and rate == pytest.approx(8.0, rel=0.05)            # 1 MB/s


# --------------------------------------------------------------------------- the reference server
def get(base, path):
    host, port = base.removeprefix("http://").split(":")
    c = http.client.HTTPConnection(host, int(port), timeout=5)
    c.request("GET", path)
    r = c.getresponse()
    return r.status, r.read(), r


def test_server_sends_exactly_the_requested_bytes(server):
    for n in (0, 1, 65_537, 1_000_000):
        st, body, r = get(server, f"/__down?bytes={n}")
        assert st == 200 and len(body) == n and r.getheader("Content-Length") == str(n)
    assert get(server, "/__down?bytes=-5")[1] == b""
    assert get(server, "/__down?bytes=abc")[0] == 400
    assert get(server, "/nope")[0] == 404
    assert get(server, "/")[0] == 200


def test_server_caps_a_single_download(server, monkeypatch):
    monkeypatch.setattr(speedserver, "MAX_DOWN", 1000)
    assert len(get(server, "/__down?bytes=5000")[1]) == 1000


def test_server_counts_what_is_posted_and_reuses_the_connection(server):
    host, port = server.removeprefix("http://").split(":")
    c = http.client.HTTPConnection(host, int(port), timeout=5)
    for n in (10, 300_000):
        c.request("POST", "/__up", body=b"x" * n, headers={"Content-Length": str(n)})
        r = c.getresponse()
        assert r.status == 200 and json.loads(r.read()) == {"received": n}   # same connection twice
    c.request("POST", "/elsewhere", body=b"x", headers={"Content-Length": "1"})
    assert c.getresponse().status == 404


# --------------------------------------------------------------------------- the client, end to end
def test_run_against_the_reference_server(server):
    r = speedtest.run(server, seconds=2, streams=2, max_bytes=60_000_000, source_ip="127.0.0.1")
    assert r["loopback"] is True and r["resolved"] == "127.0.0.1" and r["streams"] == 2
    assert r["download_mbps"] > 50 and r["upload_mbps"] > 50          # loopback: only a sanity floor
    assert 0 < r["latency_ms"] < 50 and r["latency_min_ms"] <= r["latency_ms"] <= r["latency_max_ms"]
    assert r["jitter_ms"] >= 0 and r["errors"] == 0 and r["connect_ms"] >= 0
    assert r["down_mbytes"] > 0 and r["up_mbytes"] > 0


class Throttled(speedserver.Handler):
    limit_bps = 500_000          # 4 Mb/s per connection


def test_a_throttled_server_is_measured_at_the_rate_the_server_actually_moved():
    """4 streams x 4 Mb/s is about 16 Mb/s.  The client is compared with what the *server* saw, timed
    on the server's own clock and rated with the same trimming, so a slow or busy machine cannot make
    the test flaky: it can only make both numbers lower together."""
    sent, got = [], []                                   # (time, bytes) the server wrote / read

    class Recording(Throttled):
        def _pace(self, nbytes):
            (sent if self.command == "GET" else got).append((time.perf_counter(), nbytes))
            super()._pace(nbytes)

    srv, base = serve(Recording)
    try:
        r = speedtest.run(base, seconds=3, streams=4, max_bytes=100_000_000)
    finally:
        srv.shutdown()

    def truth(events):                                   # the server's rate, from its own record
        t0 = min(t for t, _ in events)
        return speedtest.rate_mbps([(t - t0, t - t0, n) for t, n in events], 3.0)[0]
    assert r["download_mbps"] == pytest.approx(truth(sent), rel=0.10)
    assert r["upload_mbps"] == pytest.approx(truth(got), rel=0.15)
    assert truth(sent) > 4 and truth(got) > 4            # the throttle did run (not an empty comparison)
    assert r["warmup_excluded"] is True and r["errors"] == 0


def test_the_throttle_holds_its_average_rate_even_when_sleeps_overshoot(monkeypatch):
    """Deadline pacing: a sleep that runs long is made up on the next block."""
    real = time.sleep
    monkeypatch.setattr(speedserver.time, "sleep", lambda s: real(s + 0.04))     # every sleep 40 ms late
    srv, base = serve(Throttled)                          # 500 KB/s per connection, 64 KiB blocks (131 ms)
    try:
        t0 = time.perf_counter()
        n = len(get(base, "/__down?bytes=400000")[1])
        took = time.perf_counter() - t0
    finally:
        srv.shutdown()
    assert n == 400_000 and took == pytest.approx(400_000 / 500_000, rel=0.12)   # 0.8 s, not 0.8 s + 7 x 40 ms of drift


def test_uploaded_bytes_match_what_the_server_received():
    seen = []

    class Counting(speedserver.Handler):
        def do_POST(self):  # noqa: N802
            before = len(seen)
            super().do_POST()
            seen.append(int(self.headers["Content-Length"]))
            assert len(seen) == before + 1

    srv, base = serve(Counting)
    try:
        r = speedtest.run(base, seconds=2, streams=3, max_bytes=30_000_000)
    finally:
        srv.shutdown()
    assert r["up_mbytes"] == pytest.approx(sum(seen) / 1e6, rel=0.01)


def test_the_data_cap_ends_a_direction_early(server):
    r = speedtest.run(server, seconds=10, streams=2, max_bytes=20_000_000)
    assert r["down_capped"] and r["up_capped"]
    assert r["down_mbytes"] <= 20 + 2 * 0.3                            # at most one read block per stream over
    assert r["up_mbytes"] <= 20 + 2 * 4.3                              # at most one request per stream over


# --------------------------------------------------------------------------- failures are plain
def test_connection_refused_names_the_server():
    with pytest.raises(speedtest.SpeedtestError, match="could not connect"):
        speedtest.run(f"http://127.0.0.1:{closed_port()}", seconds=2)


def test_unresolvable_name():
    with pytest.raises(speedtest.SpeedtestError, match="could not resolve"):
        speedtest.run("http://no-such-host.invalid", seconds=2)


def test_captive_portal_redirect_is_recognised():
    class Portal(speedserver.Handler):
        def do_GET(self):  # noqa: N802
            self.send_response(302)
            self.send_header("Location", "http://login.example/")
            self.send_header("Content-Length", "0")
            self.end_headers()

    srv, base = serve(Portal)
    try:
        with pytest.raises(speedtest.SpeedtestError, match="redirected"):
            speedtest.run(base, seconds=2)
    finally:
        srv.shutdown()


def test_server_errors_and_wrong_servers_are_reported():
    class Broken(speedserver.Handler):
        def do_GET(self):  # noqa: N802
            self._send(503, b"busy")

    class NotASpeedServer(speedserver.Handler):
        def do_GET(self):  # noqa: N802
            self._send(200, b"<html>hello</html>", "text/html")   # answers every path with a small page

    for handler, text in ((Broken, "HTTP 503"), (NotASpeedServer, "does not implement")):
        srv, base = serve(handler)
        try:
            with pytest.raises(speedtest.SpeedtestError, match=text):
                speedtest.run(base, seconds=2)
        finally:
            srv.shutdown()


# --------------------------------------------------------------------------- the tool, on the simulator
def sim(scenario="healthy", dhcp=True):
    h = SimHal(scenario)
    if dhcp:
        h.dhcp_discover()
    return h


def test_tool_is_registered_and_is_not_disruptive():
    t = TOOLS["speedtest"]
    assert t.category == "network" and not t.disruptive
    assert [p[0] for p in t.params] == ["server", "lan_server", "seconds", "max_mbytes", "plan_down", "plan_up"]
    assert dict((p[0], p[2]) for p in t.params)["server"] == speedtest.DEFAULT_SERVER


def test_simulated_data_use_is_consistent_with_the_cap():
    r = run_tool(sim(), "speedtest", {})                      # 487 Mb/s for 8 s would be 487 MB
    n = r.measurements["internet"]
    assert n["down_capped"] and n["down_mbytes"] == 250.0 and not r.findings
    big = run_tool(sim(), "speedtest", {"max_mbytes": 1000}).measurements["internet"]
    assert not big["down_capped"] and big["down_mbytes"] == pytest.approx(487.3, abs=0.1)


def test_healthy_internet_result():
    r = run_tool(sim(), "speedtest", {})
    n = r.measurements["internet"]
    assert r.status == Status.PASS and r.provenance == "simulated"
    assert n["download_mbps"] == 487.3 and n["upload_mbps"] == 112.6 and n["latency_ms"] == 11.8
    assert "487.3 down / 112.6 up" in r.summary and "lan" not in r.measurements
    assert not r.findings


def test_nothing_to_test_is_not_tested():
    r = run_tool(sim(), "speedtest", {"server": "", "lan_server": ""})
    assert r.status == Status.NOT_TESTED and "Enter a speed-test server" in r.summary


def test_plan_comparison_flags_a_shortfall():
    ok = run_tool(sim(), "speedtest", {"plan_down": 500, "plan_up": 100})     # 97% and 113%
    assert ok.status == Status.PASS and ok.measurements["plan"] == {"download_mbps": 500.0, "upload_mbps": 100.0}
    bad = run_tool(sim(), "speedtest", {"plan_down": 1000, "plan_up": 100})   # 49% of the download plan
    assert bad.status == Status.WARNING
    assert any("Download is 49% of the 1000 Mb/s plan" in f for f in bad.findings)
    assert not any("Upload" in f for f in bad.findings)
    junk = run_tool(sim(), "speedtest", {"plan_down": "fast"})                # unparseable means "no plan"
    assert junk.status == Status.PASS and "plan" not in junk.measurements


def test_a_slow_ethernet_link_is_named_as_the_likely_limit():
    r = run_tool(sim("two_pair_100"), "speedtest", {})
    assert r.status == Status.PASS and r.measurements["internet"]["download_mbps"] == 94.0
    assert any("100 Mb/s Ethernet link" in f for f in r.findings)
    h = run_tool(sim("duplex"), "speedtest", {})
    assert h.status == Status.WARNING and any("half duplex" in f for f in h.findings)


@pytest.mark.parametrize("scenario, why", [
    ("no_link", "no Ethernet link"), ("no_dhcp", "no IP address"),
    ("gateway_down", "could not connect"), ("no_internet", "could not connect"),
    ("dns_fail", "could not resolve")])
def test_failures_say_why_and_what_to_do(scenario, why):
    r = run_tool(sim(scenario, dhcp=scenario not in ("no_dhcp", "no_link")), "speedtest", {})
    assert r.status == Status.FAIL and why in r.summary
    assert "internet" not in r.measurements and "Auto Diagnose" in r.recommendations[0]


def test_a_captive_portal_is_a_failure_with_the_reason():
    h = sim()
    h.cfg["captive"] = True
    r = run_tool(h, "speedtest", {})
    assert r.status == Status.FAIL and "captive portal" in r.summary


def test_no_port_has_no_ip_before_dhcp():
    r = run_tool(sim("healthy", dhcp=False), "speedtest", {})
    assert r.status == Status.FAIL and "no IP address" in r.summary


@pytest.mark.parametrize("scenario", sorted(SCENARIOS))
@pytest.mark.parametrize("dhcp", [False, True])
def test_every_scenario_gives_a_clean_result(scenario, dhcp):
    r = run_tool(sim(scenario, dhcp), "speedtest", {})
    assert r.status in (Status.PASS, Status.WARNING, Status.FAIL) and r.summary
    assert r.status != Status.PASS or "internet" in r.measurements


def test_the_lan_half_needs_authorization():
    only_lan = run_tool(sim(), "speedtest", {"server": "", "lan_server": "10.20.30.10"})
    assert only_lan.status == Status.NOT_TESTED and "authorization" in only_lan.summary
    assert "lan" not in only_lan.measurements

    both = run_tool(sim(), "speedtest", {"lan_server": "10.20.30.10"})          # internet runs, LAN is held back
    assert both.status == Status.PASS and "internet" in both.measurements and "lan" not in both.measurements
    assert any("LAN test not run" in f for f in both.findings)

    ok = run_tool(sim(), "speedtest", {"lan_server": "10.20.30.10", "authorized": True})
    lan = ok.measurements["lan"]
    assert ok.status == Status.PASS and lan["tx_mbps"] > 900 and lan["link_mbps"] == 1000
    assert "LAN TX" in ok.summary and "Internet" in ok.summary


def test_lan_problems_are_flagged():
    h = sim("duplex")
    r = run_tool(h, "speedtest", {"server": "", "lan_server": "10.20.30.10", "authorized": True})
    assert r.status == Status.WARNING
    assert any("retransmits" in f for f in r.findings) and any("under 50%" in f for f in r.findings)


def test_a_failed_half_does_not_hide_the_other():
    h = sim()

    def refuse(server, seconds):
        raise HalError(f"iperf3 server {server} is not reachable")
    h.throughput = refuse
    r = run_tool(h, "speedtest", {"lan_server": "10.20.30.10", "authorized": True})
    assert r.status == Status.FAIL and "internet" in r.measurements and "lan" not in r.measurements
    assert "Internet 487.3 down" in r.summary and "LAN test failed: iperf3 server 10.20.30.10 is not reachable" in r.summary
    assert not r.findings                                  # a failure is said once, in the summary


def test_loopback_servers_are_called_out_not_passed_as_network_results():
    h = sim()
    r = run_tool(h, "speedtest", {"server": "http://127.0.0.1:8099", "lan_server": "localhost", "authorized": True})
    assert r.status == Status.WARNING
    assert any("on this device itself" in f for f in r.findings) and any("iperf3 server is on this device" in f for f in r.findings)


def test_seconds_are_clamped_and_the_data_cap_is_passed_through():
    seen = []

    class Spy(SimHal):
        def speedtest_internet(self, server, seconds, max_mbytes):
            seen.append((seconds, max_mbytes))
            return super().speedtest_internet(server, seconds, max_mbytes)

    h = Spy("healthy")
    h.dhcp_discover()
    run_tool(h, "speedtest", {"seconds": 9999})
    run_tool(h, "speedtest", {"seconds": 0, "max_mbytes": 50})
    run_tool(h, "speedtest", {"seconds": "oops"})
    run_tool(h, "speedtest", {"max_mbytes": 1})
    run_tool(h, "speedtest", {"max_mbytes": 99999})
    assert seen == [(30, 250), (3, 50), (8, 250), (8, 10), (8, 5000)]


def test_an_unsupported_backend_is_not_tested():
    r = run_tool(Hal(), "speedtest", {})
    assert r.status == Status.NOT_TESTED and "not available" in r.summary


# --------------------------------------------------------------------------- the Linux backend
@pytest.fixture
def linux_hal(monkeypatch):
    def fake_run(cmd, timeout=20.0):
        if cmd[0] == "ip":
            return "[]"
        if cmd[0] == "ethtool":
            raise HalUnsupported("'ethtool' is not installed on this system.")
        return ""
    monkeypatch.setattr(linux, "_run", fake_run)
    return linux.LinuxHal("eth0", None)


def test_linux_backend_measures_a_real_server_and_says_it_is_loopback(linux_hal, server):
    r = run_tool(linux_hal, "speedtest", {"server": server, "seconds": 2})
    n = r.measurements["internet"]
    assert r.provenance == "host" and r.status == Status.WARNING     # loopback: not a network result
    assert n["loopback"] and n["download_mbps"] > 0 and n["upload_mbps"] > 0
    assert any("on this device itself" in f for f in r.findings)


def test_linux_backend_reports_a_dead_server_as_a_failure(linux_hal):
    r = run_tool(linux_hal, "speedtest", {"server": f"http://127.0.0.1:{closed_port()}", "seconds": 2})
    assert r.status == Status.FAIL and "could not connect" in r.summary


def test_linux_lan_half_uses_iperf3_and_is_gated(linux_hal, monkeypatch):
    def fake_run(cmd, timeout=20.0):
        if cmd[0] == "iperf3":
            return json.dumps({"end": {"sum_sent": {"bits_per_second": 941e6, "retransmits": 2},
                                       "sum_received": {"bits_per_second": 938e6}}})
        return "[]" if cmd[0] == "ip" else ""
    monkeypatch.setattr(linux, "_run", fake_run)
    held = run_tool(linux_hal, "speedtest", {"server": "", "lan_server": "10.20.30.10"})
    assert held.status == Status.NOT_TESTED
    ok = run_tool(linux_hal, "speedtest", {"server": "", "lan_server": "10.20.30.10", "authorized": True})
    assert ok.status == Status.PASS and ok.measurements["lan"]["tx_mbps"] == 941 and ok.provenance == "host"


# --------------------------------------------------------------------------- reports
def test_nested_measurements_reach_the_csv_export():
    r = run_tool(sim(), "speedtest", {"lan_server": "10.20.30.10", "authorized": True, "plan_down": 500})
    report = dict(id="R1", job="WO-1", technician="t", created_iso="2026-12-01T10:00:00", device=dict(serial="S"),
                  results=[r.to_dict()])
    rows = rstore.to_csv(report).splitlines()
    keys = {row.split(",")[-2] for row in rows[1:]}
    assert {"internet.download_mbps", "internet.latency_ms", "lan.tx_mbps", "plan.download_mbps"} <= keys
