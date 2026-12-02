"""The product line: one engine and UI, three models.  The X1 is copper only (no SFP+ port, no VFL); the X2 has
everything; the X0 has no screen and keeps the X2's ports.  What a model has decides which tools and situations it
offers, so nothing on the X1 refers to hardware that is not on it."""
import asyncio
import re
import tempfile
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from netscope import profiles
from netscope.api.server import make_app
from netscope.engine import autodiag
from netscope.engine.tools import TOOLS, run_tool, tools_for
from netscope.hal.sim import SCENARIOS, SimHal, scenarios_for
from netscope.models import Status
from netscope.reports import store as rstore

UI = Path(__file__).resolve().parents[1] / "ui"
FIBER_SCENARIOS = {k for k, v in SCENARIOS.items() if v.get("needs") == "fiber"}


def test_the_line_up():
    p = profiles.PROFILES
    assert set(p) == {"x1", "x2", "x0"} and profiles.DEFAULT_PROFILE == "x1"
    assert (p["x1"].fiber, p["x1"].vfl, p["x1"].screen) == (False, False, True)       # copper only
    assert (p["x2"].fiber, p["x2"].vfl, p["x2"].screen) == (True, True, True)         # everything
    assert (p["x0"].fiber, p["x0"].vfl, p["x0"].screen) == (True, True, False)        # the X2 without a screen
    assert profiles.get(None) is p["x1"] and profiles.get("X2") is p["x2"]
    with pytest.raises(KeyError):
        profiles.get("x3")


def test_fiber_scenarios_are_marked_and_filtered():
    assert FIBER_SCENARIOS == {"fiber_dirty", "fiber_no_light", "fiber_mismatch", "fiber_empty"}
    assert set(scenarios_for("x1")) == set(SCENARIOS) - FIBER_SCENARIOS
    assert set(scenarios_for("x2")) == set(scenarios_for("x0")) == set(SCENARIOS)


def test_only_the_fiber_tool_depends_on_hardware():
    assert [t.id for t in TOOLS.values() if t.requires] == ["fiber"]
    assert set(tools_for("x2")) == set(tools_for("x0")) == set(TOOLS)
    assert set(tools_for("x1")) == set(TOOLS) - {"fiber"}


def test_fiber_test_on_the_x1_says_it_does_not_apply():
    r = run_tool(SimHal("healthy", "x1"), "fiber")
    assert r.status == Status.NOT_TESTED and "no fiber port" in r.summary and "NetScope X1" in r.summary
    assert not r.measurements                                    # nothing is read from a port that is not there
    assert run_tool(SimHal("healthy", "x2"), "fiber").status == Status.PASS


def test_everything_else_runs_the_same_on_every_model():
    for tid in ("cable", "poe", "link", "dhcp", "speedtest", "wifi_scan"):
        a = run_tool(SimHal("healthy", "x1"), tid)
        b = run_tool(SimHal("healthy", "x2"), tid)
        assert (a.status, a.summary) == (b.status, b.summary), tid


def test_auto_diagnose_is_the_same_with_and_without_fiber():
    a, b = autodiag.run(SimHal("dns_fail", "x1")), autodiag.run(SimHal("dns_fail", "x2"))
    assert a["overall"] == b["overall"] and [r["test_id"] for r in a["results"]] == [r["test_id"] for r in b["results"]]
    assert "fiber" not in [r["test_id"] for r in a["results"]]


def test_device_info_names_the_model_and_its_features():
    for pid, fiber, vfl in (("x1", False, False), ("x2", True, True), ("x0", True, True)):
        d = SimHal("healthy", pid).device_info()
        assert d["profile"] == pid and d["features"] == {"fiber": fiber, "vfl": vfl}
        assert d["model"] == f"NetScope {pid.upper()} (simulator)"


def _api(profile, fn):
    async def go():
        c = TestClient(TestServer(make_app(SimHal("healthy", profile), rstore.ReportStore(tempfile.mkdtemp(prefix="netscope-prof-")), UI)))
        await c.start_server()
        try:
            return await fn(c)
        finally:
            await c.close()
    return asyncio.run(go())


def test_the_x1_api_offers_no_fiber():
    async def fn(c):
        ids = {t["id"] for t in await (await c.get("/api/tools")).json()}
        info = await (await c.get("/api/info")).json()
        sc = {s["id"] for s in (await (await c.get("/api/sim/scenarios")).json())["scenarios"]}
        job = await c.post("/api/jobs", json=dict(tool="fiber"))
        pick = await c.post("/api/sim/scenario", json=dict(id="fiber_dirty"))
        return ids, info, sc, job.status, pick.status
    ids, info, sc, job, pick = _api("x1", fn)
    assert "fiber" not in ids and "cable" in ids
    assert info["device"]["features"] == {"fiber": False, "vfl": False}
    assert not (sc & FIBER_SCENARIOS) and "healthy" in sc
    assert job == 400 and pick == 400


def test_the_x2_and_x0_apis_offer_fiber():
    async def fn(c):
        ids = {t["id"] for t in await (await c.get("/api/tools")).json()}
        sc = {s["id"] for s in (await (await c.get("/api/sim/scenarios")).json())["scenarios"]}
        pick = await c.post("/api/sim/scenario", json=dict(id="fiber_dirty"))
        return ids, sc, pick.status
    for pid in ("x2", "x0"):
        ids, sc, pick = _api(pid, fn)
        assert "fiber" in ids and FIBER_SCENARIOS <= sc and pick == 200, pid


def test_home_screen_draws_the_fiber_row_only_when_the_tool_exists():
    js = (UI / "app.js").read_text(encoding="utf-8")
    m = re.search(r"\$\{(state\.tools\.some\(t => t\.id === 'fiber'\)) \? row\('tool:fiber'", js)
    assert m, "the Fiber Test row must depend on the engine listing the fiber tool"
    assert js.count("row('tool:fiber'") == 1


def test_cli_scenarios_follow_the_profile(capsys):
    from netscope.__main__ import main
    assert main(["--profile", "x1", "scenarios"]) == 0
    assert "fiber_dirty" not in capsys.readouterr().out
    assert main(["--profile", "x2", "scenarios"]) == 0
    assert "fiber_dirty" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["--profile", "x1", "--scenario", "fiber_dirty", "run", "autodiag"])
