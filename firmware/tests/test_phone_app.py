"""The phone app in a real browser, against the simulated unit.

What is real here: the app, the touch UI inside it, the Bluetooth protocol code on both sides (JavaScript in
the browser, Python in the unit), pairing, sealing, the engine behind the unit.  What is not: the radio.
Frames travel over a WebSocket (netscope/ble/simserver.py), so nothing here says anything about Bluetooth
itself, an actual phone, or a real unit.

Needs Node (to build the app), Playwright and a Chrome.  Set NETSCOPE_CHROME to a Chrome/Chromium binary if
Playwright's own is not installed.  Skipped when any of these is missing.
"""
import asyncio
import contextlib
import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")
from aiohttp import web  # noqa: E402

from netscope.ble.simserver import SimUnit, make_sim_app  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app"
SECRET = bytes(range(16))
SHOTS = Path(os.environ["NETSCOPE_APP_SHOTS"]) if os.environ.get("NETSCOPE_APP_SHOTS") else None


def _node():
    n = shutil.which("node")
    if not n:
        return None
    try:
        v = subprocess.run([n, "--version"], capture_output=True, text=True, timeout=20).stdout
        return n if int(re.match(r"v(\d+)", v).group(1)) >= 18 else None
    except (OSError, subprocess.SubprocessError, AttributeError):
        return None


@pytest.fixture(scope="module")
def built_app(tmp_path_factory):
    node = _node()
    if not node:
        pytest.skip("Node 18 or newer is needed to build the app")
    r = subprocess.run([node, "build.mjs"], cwd=APP, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    return APP / "dist"


@contextlib.contextmanager
def sim_server(app_dir, **kw):
    """The simulated unit and the app, on loopback, in a thread of their own."""
    unit = SimUnit(provisioning_secret=SECRET, **kw)
    loop, ready, box = asyncio.new_event_loop(), threading.Event(), {}

    async def start():
        runner = web.AppRunner(make_sim_app(unit, app_dir))
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        box["runner"], box["port"] = runner, site._server.sockets[0].getsockname()[1]
        ready.set()

    def run():
        asyncio.set_event_loop(loop)
        loop.run_until_complete(start())
        loop.run_forever()
        pending = asyncio.all_tasks(loop)                  # let connections that are still open finish quietly
        for task in pending:
            task.cancel()
        loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
        loop.close()

    t = threading.Thread(target=run, daemon=True)
    t.start()
    assert ready.wait(30), "the simulated unit did not start"
    try:
        yield unit, f"http://127.0.0.1:{box['port']}"
    finally:
        with contextlib.suppress(Exception):
            asyncio.run_coroutine_threadsafe(box["runner"].cleanup(), loop).result(15)
        loop.call_soon_threadsafe(loop.stop)
        t.join(15)


@pytest.fixture(scope="module")
def browser():
    with pw.sync_playwright() as p:
        exe = os.environ.get("NETSCOPE_CHROME") or ("/usr/bin/google-chrome" if os.path.exists("/usr/bin/google-chrome") else None)
        try:
            b = p.chromium.launch(**({"executable_path": exe} if exe else {}), args=["--no-sandbox"])
        except Exception as e:                                       # no browser installed
            pytest.skip(f"no Chrome to drive: {str(e).splitlines()[0]}")
        yield b
        b.close()


@pytest.fixture
def page(browser):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, accept_downloads=True, device_scale_factor=2)
    pg = ctx.new_page()
    pg.errors = []
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    yield pg
    ctx.close()


def shot(page, name):
    if SHOTS:
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SHOTS / f"{name}.png"))


def pair_through_the_app(page, base):
    page.goto(base + "/")
    page.click("#add")
    page.click("#hold")
    page.click("#readlabel")
    page.click("#pair")
    page.wait_for_selector("iframe#ui", timeout=20000)


RUN_JOB = """async ([tool, params]) => {
  const dec = (r) => JSON.parse(new TextDecoder().decode(r.body));
  const id = dec(await window.nsApp.request('POST', '/api/jobs', JSON.stringify({tool, params}))).id;
  for (let i = 0; i < 2000; i++) {
    const j = dec(await window.nsApp.request('GET', '/api/jobs/' + id));
    if (j.state !== 'running') return j;
    await new Promise(r => setTimeout(r, 25));
  }
  throw new Error('job did not finish');
}"""


def run_job(page, tool, params=None):
    """Run a job on the unit the way the UI does, through the app's link, and return it."""
    return page.evaluate(RUN_JOB, [tool, params or {}])


def ui(page):
    return page.frame_locator("#ui")


def tap(page, text):
    ui(page).locator(f"button.row:has-text('{text}')").first.click()


# --------------------------------------------------------------------------------------------------
def test_pairing_then_using_the_real_ui_over_the_protocol(built_app, page):
    with sim_server(built_app) as (unit, base):
        page.goto(base + "/")
        assert "SIMULATED UNIT" in page.inner_text("#screen")
        shot(page, "1_units")

        page.click("#add")
        page.click("#readlabel")
        shot(page, "2_pair")
        page.click("#pair")                                           # the button has not been held
        page.wait_for_selector("#error")
        assert "not accepting new phones" in page.inner_text("#error")
        assert unit.store.phones == {}

        page.click("#hold")
        page.click("#pair")
        page.wait_for_selector("iframe#ui", timeout=20000)
        assert len(unit.store.phones) == 1
        assert page.inner_text("#badge") == "SIMULATED UNIT"

        # the touch UI is up, and it is the unit's own, fetched over the link
        ui(page).locator("text=Auto Diagnose").first.wait_for(timeout=20000)
        assert ui(page).locator("h1").first.inner_text() == "NetScope X0"      # the unit's own name, not the X1's
        shot(page, "3_home")
        assert run_job(page, "dhcp")["state"] == "done"               # the unit needs an address before it can test the internet
        tap(page, "Speed Test")
        ui(page).locator("#run").wait_for()
        ui(page).locator("#run").click()
        ui(page).locator(".tile").first.wait_for(timeout=60000)
        assert ui(page).locator("#sim").is_visible()                  # the UI itself says the data is simulated
        shot(page, "4_speedtest")
        assert ui(page).locator(".tile").count() >= 4
        assert "487" in ui(page).locator("#out").inner_text()          # the simulator's modelled download rate, unchanged
        assert page.errors == []


def test_auto_diagnose_runs_and_a_report_downloads_as_a_pdf(built_app, page):
    with sim_server(built_app, scenario="no_internet") as (unit, base):
        pair_through_the_app(page, base)
        ui(page).locator("text=Auto Diagnose").first.wait_for(timeout=20000)
        tap(page, "Auto Diagnose")
        ui(page).locator("text=Steps").first.wait_for(timeout=90000)
        shot(page, "5_autodiag")

        # save it as a report through the unit's API (what the UI's Save button sends), then open it in the UI
        job = run_job(page, "autodiag")["result"]
        res = page.evaluate("""async (job) => {
          const rep = await window.nsApp.request('POST', '/api/reports', JSON.stringify({job: 'WO-BLE-1', technician: 'M. T.',
            notes: 'saved over the link', test_type: 'Auto Diagnose', results: job.results, diagnosis: job.diagnosis, overall: job.overall}));
          return {status: rep.status};
        }""", job)
        assert res["status"] == 201

        page.click("#back")                                            # disconnect, then come back in
        page.click("text=Connect")
        page.wait_for_selector("iframe#ui", timeout=20000)
        tap(page, "Reports")
        ui(page).locator("text=WO-BLE-1").first.click()
        ui(page).locator("button[data-x=pdf]").wait_for()
        with page.expect_download(timeout=60000) as dl:
            ui(page).locator("button[data-x=pdf]").click()
        path = dl.value.path()
        data = Path(path).read_bytes()
        assert data[:5] == b"%PDF-" and len(data) > 2000
        assert dl.value.suggested_filename.endswith(".pdf")
        assert page.errors == []


def test_a_saved_unit_reconnects_after_a_reload_without_pairing_again(built_app, page):
    with sim_server(built_app) as (unit, base):
        pair_through_the_app(page, base)
        ui(page).locator("text=Auto Diagnose").first.wait_for(timeout=20000)
        page.reload()
        assert "NetScope X0" in page.inner_text("#screen")
        shot(page, "6_saved")
        page.click("text=Connect")
        page.wait_for_selector("iframe#ui", timeout=20000)
        ui(page).locator("text=Auto Diagnose").first.wait_for(timeout=20000)
        assert len(unit.store.phones) == 1                              # nobody enrolled a second time
        saved = json.loads(page.evaluate("localStorage.getItem('netscope.units.v1')"))
        assert saved[0]["phoneId"] and len(saved[0]["secret"]) == 32


def test_losing_the_link_shows_it_and_reconnect_works(built_app, page):
    with sim_server(built_app) as (unit, base):
        pair_through_the_app(page, base)
        ui(page).locator("text=Auto Diagnose").first.wait_for(timeout=20000)
        page.evaluate("window.nsApp.cur.link.close()")                  # the radio drops
        page.wait_for_selector("#lost", timeout=10000)
        assert "Connection lost: the Bluetooth link closed" in page.inner_text("#lost")
        shot(page, "7_lost")
        page.click("#reconnect")
        page.wait_for_selector("iframe#ui", timeout=20000)
        assert page.locator("#lost").count() == 0
        ui(page).locator("text=Auto Diagnose").first.wait_for(timeout=20000)


def test_a_phone_removed_on_the_unit_is_told_to_pair_again(built_app, page):
    with sim_server(built_app) as (unit, base):
        pair_through_the_app(page, base)
        ui(page).locator("text=Auto Diagnose").first.wait_for(timeout=20000)
        page.click("#back")
        unit.store.phones.clear()                                       # someone removed it at the unit
        page.click("text=Connect")
        page.wait_for_selector("#error", timeout=20000)
        assert "Pair it again" in page.inner_text("#error")
        page.click("text=Forget this unit")
        page.wait_for_selector("#add")
        assert "No unit is paired" in page.inner_text("#screen")


def test_the_phones_list_and_removing_this_phone(built_app, page):
    with sim_server(built_app) as (unit, base):
        unit.store.enroll("Another phone")
        pair_through_the_app(page, base)
        ui(page).locator("text=Auto Diagnose").first.wait_for(timeout=20000)
        page.click("#menu")
        page.click("#phones")
        page.wait_for_selector("#sheet .card")
        text = page.inner_text("#sheet")
        assert "Another phone" in text and "this phone" in text
        shot(page, "8_phones")
        page.locator("#sheet .card", has_text="Another phone").locator("button[data-id]").click()   # remove the other phone (the list order follows random phone ids)
        page.wait_for_function("document.querySelectorAll('#sheet .card').length === 1")
        assert len(unit.store.phones) == 1
        page.click("#sheet >> text=Close")
        page.click("#menu")
        page.click("#forget")                                            # remove this phone
        page.wait_for_selector("#add")
        assert unit.store.phones == {}
        assert json.loads(page.evaluate("localStorage.getItem('netscope.units.v1')")) == []


def test_a_wrong_label_is_caught_before_anything_is_enrolled(built_app, page):
    with sim_server(built_app) as (unit, base):
        page.goto(base + "/")
        page.click("#add")
        page.click("#hold")
        page.fill("#code", "NS1:NSX0-OTHER:" + SECRET.hex())
        page.click("#pair")
        page.wait_for_selector("#error")
        assert "label is for NSX0-OTHER" in page.inner_text("#error")
        page.fill("#code", "not a code")
        page.click("#pair")
        page.wait_for_function("document.querySelector('#error')?.textContent.includes('not a NetScope label')")
        page.fill("#code", "NS1:NSX0-SIM01:" + bytes(16).hex())          # right unit, wrong secret
        page.click("#pair")
        page.wait_for_function("document.querySelector('#error')?.textContent.toLowerCase().includes('authentication')")
        assert unit.store.phones == {}


def test_events_from_the_unit_reach_the_phone(built_app, page):
    with sim_server(built_app) as (unit, base):
        pair_through_the_app(page, base)
        ui(page).locator("text=Auto Diagnose").first.wait_for(timeout=20000)
        page.evaluate("fetch('/sim/event', {method:'POST', body: JSON.stringify({topic:'key', data:{name:'Test'}})})")
        page.wait_for_function("document.querySelector('#toast') && !document.querySelector('#toast').hidden && document.querySelector('#toast').textContent.includes('key')")
        assert "Test" in page.inner_text("#toast")


def test_the_page_says_so_when_there_is_no_way_to_reach_a_unit(built_app, browser):
    """Served by a plain file server, with no simulated unit and no Bluetooth: it must not pretend."""
    import http.server
    import functools
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(built_app)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    try:
        pg = ctx.new_page()
        pg.add_init_script("Object.defineProperty(navigator, 'bluetooth', {value: undefined})")
        pg.goto(f"http://127.0.0.1:{srv.server_address[1]}/")
        pg.wait_for_selector("#add")
        assert pg.is_disabled("#add")
        assert "cannot use Bluetooth" in pg.inner_text("#screen")
        assert "Tested against a simulated unit only" in pg.inner_text("#screen")
    finally:
        ctx.close()
        srv.shutdown()
