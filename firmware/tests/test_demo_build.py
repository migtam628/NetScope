"""The interactive demo (demo/): its offline copy is built from the real engine's output,
so these tests guard that the build still covers every scenario and tool, and that the
offline API shim hands back exactly what the engine produced."""
import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from netscope.engine.tools import tools_for
from netscope.hal.sim import scenarios_for

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "demo"


def _load_builder():
    spec = importlib.util.spec_from_file_location("ns_demo_build", DEMO / "build_static.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def builder():
    return _load_builder()


@pytest.fixture(scope="module")
def snap(builder):
    return builder.snapshot()


def test_snapshot_covers_every_scenario_and_tool(snap):
    """The X1 copy: every situation and tool of a copper-only model, and nothing about fiber."""
    assert snap["profile"] == "x1"
    assert set(snap["runs"]) == set(scenarios_for("x1"))
    assert not any(k.startswith("fiber") for k in snap["runs"])
    assert "fiber" not in {t["id"] for t in snap["tools"]}
    for sid, run in snap["runs"].items():
        assert set(run["tools"]) == set(tools_for("x1")), sid
        assert run["autodiag"]["results"], sid
        assert run["info"]["provenance"] == "simulated"
        for tid, variants in run["tools"].items():
            assert len({v["key"] for v in variants if v["default"]}) == 1, (sid, tid)
            assert all("result" in v or "error" in v for v in variants), (sid, tid)


def test_ping_gateway_depends_on_a_lease_as_in_the_simulator(snap):
    """Before DHCP the port has no gateway; after it, the same ping works.  The offline copy must keep both."""
    ping = snap["runs"]["healthy"]["tools"]["ping"]
    default = [v for v in ping if v["default"]]
    assert {v["net"] for v in default} == {False, True}
    before = next(v for v in default if v["net"] is False)["result"]["results"][0]
    after = next(v for v in default if v["net"] is True)["result"]["results"][0]
    assert before["status"] == "NOT_TESTED" and after["status"] == "PASS"
    assert any(v["sets_net"] for v in snap["runs"]["healthy"]["tools"]["dhcp"])
    assert snap["runs"]["healthy"]["autodiag_sets_net"] is True
    assert snap["runs"]["no_dhcp"]["autodiag_sets_net"] is False


def test_no_tool_run_errors_in_any_scenario(snap):
    errors = [(sid, tid, v["error"]) for sid, run in snap["runs"].items()
              for tid, vs in run["tools"].items() for v in vs if "error" in v]
    assert errors == []


def test_every_snapshot_result_is_labelled_simulated(snap):
    for sid, run in snap["runs"].items():
        assert run["autodiag"]["provenance"] == ["simulated"], sid
        for r in run["autodiag"]["results"]:
            assert r["provenance"] == "simulated", (sid, r["test_id"])


def test_param_keys_match_what_the_ui_sends(builder):
    """The UI sends form values as strings; JavaScript's String(1.0) is '1'."""
    assert builder.js_str(1.0) == "1" and builder.js_str(0.5) == "0.5" and builder.js_str("") == ""
    assert builder.canon({"b": 2, "a": "x", "authorized": True}) == '[["a","x"],["b","2"]]'
    cable = next(t for t in tools_for("x1").values() if t.id == "cable")
    keys = [builder.canon(v["params"]) for v in builder.variants_for(cable)]
    assert '[["length_scale","1"]]' in keys


def test_build_writes_one_self_contained_file(builder, tmp_path):
    out = builder.build(tmp_path / "demo.html")
    page = out.read_text(encoding="utf-8")
    assert "srcdoc=" in page and "window.NS_STATIC=true" in page and "__NS_SNAP__" in page
    assert "__nsExport" in page                       # report export patched for the offline copy
    assert 'href="/ui/' not in page and 'src="/ui/' not in page      # nothing fetched from a server
    assert out.stat().st_size < 4 * 1024 * 1024


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_offline_shim_replays_exactly_what_the_engine_produced(snap, tmp_path):
    f = tmp_path / "snap.json"
    f.write_text(json.dumps(snap), encoding="utf-8")
    p = subprocess.run(["node", str(Path(__file__).with_name("demo_shim_harness.js")),
                        str(DEMO / "web" / "static-api.js"), str(f)],
                       capture_output=True, text=True, timeout=180)
    out = json.loads(p.stdout.strip().splitlines()[-1])
    assert "crash" not in out, out.get("crash")
    assert out["bad"] == []
    assert out["fallbacks"] == 0                       # every recorded parameter set matched by key
    assert out["checked"] >= len(scenarios_for("x1")) * len(tools_for("x1"))
    assert out["report"]["loaded"] and out["report"]["deleted"] and out["report"]["listed"] == 1


def test_live_demo_app_serves_shell_ui_and_api(tmp_path):
    import asyncio

    from aiohttp.test_utils import TestClient, TestServer

    spec = importlib.util.spec_from_file_location("ns_demo_serve", DEMO / "serve.py")
    serve = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(serve)

    async def go():
        c = TestClient(TestServer(serve.make_demo_app("open_pair", tmp_path)))
        await c.start_server()
        try:
            shell = await c.get("/demo/")
            assert shell.status == 200 and "NetScope X1" in await shell.text()
            assert (await c.get("/demo/shell.js")).status == 200
            assert (await c.get("/")).status == 200                     # the real touch UI
            sc = await (await c.get("/api/sim/scenarios")).json()
            assert sc["current"] == "open_pair"
            r = await c.post("/api/jobs", json={"tool": "autodiag"})
            assert r.status == 200
        finally:
            await c.close()

    asyncio.run(go())


def test_committed_offline_copy_is_current(builder):
    """Edit the UI, the engine, the simulator or the demo without rebuilding and this fails."""
    page = (DEMO / "dist" / "netscope-x1-demo.html").read_text(encoding="utf-8")
    m = re.search(r'window\.NS_INPUTS="([0-9a-f]{64})"', page)
    assert m, "demo/dist/netscope-x1-demo.html has no input fingerprint: run python demo/build_static.py"
    assert m.group(1) == builder.inputs_hash(), \
        "demo/dist/netscope-x1-demo.html is out of date: run python demo/build_static.py and commit it"
