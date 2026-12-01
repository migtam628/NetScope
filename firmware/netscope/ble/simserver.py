"""A simulated NetScope unit for trying and testing the phone app without a radio.

    python -m netscope.ble.simserver            # then open the URL it prints

It serves the built phone app (app/dist, from `node app/build.mjs`) and a unit behind a WebSocket:

* the unit is the real `Peripheral` (handshake, sealing, pairing, bridge), exactly as it would run on the
  device, with the engine on the simulator HAL behind it;
* the only thing that is not real is the radio: frames travel over a WebSocket instead of Bluetooth.

So this exercises everything in the app and the protocol *except* Bluetooth itself (MTU negotiation,
pairing in the phone's operating system, range, dropouts).  The app says "simulated unit" wherever it is
connected to this.  Every measurement in it comes from the simulator.

The /sim/* endpoints stand in for what a person does to the real unit: reading the label and holding the
button for 6 seconds.  They have no authentication and are for loopback use only.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from aiohttp import WSCloseCode, WSMsgType, web

from ..api.server import make_app
from ..hal.sim import SimHal
from ..reports import store as rstore
from . import protocol as P
from .peripheral import Peripheral, SecretStore, http_engine

ROOT = Path(__file__).resolve().parents[3]
UI_DIR = ROOT / "firmware" / "ui"
APP_DIR = ROOT / "app" / "dist"
PAIRING_WINDOW_S = 120.0
LABEL_PREFIX = "NS1"


def label_payload(unit_id: str, secret: bytes) -> str:
    """What the QR code on the unit's label holds: `NS1:<unit id>:<32 hex characters>`."""
    return f"{LABEL_PREFIX}:{unit_id}:{secret.hex()}"


class SimUnit:
    """The state of the simulated unit: its secrets, the pairing window and the one connection slot."""

    def __init__(self, scenario="healthy", provisioning_secret: bytes | None = None, unit_id="NSX0-SIM01",
                 att_mtu=P.DEFAULT_ATT_MTU, reports_dir: str | None = None, clock=time.monotonic):
        self.scenario, self.unit_id, self.att_mtu, self.clock = scenario, unit_id, att_mtu, clock
        self.store = SecretStore(provisioning_secret or os.urandom(16))
        self.reports_dir = reports_dir or tempfile.mkdtemp(prefix="netscope-sim-")
        self.pairing_until = 0.0
        self.peripheral: Peripheral | None = None       # the connected phone's session, if any
        self.executor = ThreadPoolExecutor(max_workers=4)
        self.engine_url = ""
        self._runner = None

    @property
    def pairing(self) -> bool:
        return self.clock() < self.pairing_until

    def hold_button(self) -> None:
        self.pairing_until = self.clock() + PAIRING_WINDOW_S

    @property
    def label(self) -> str:
        return label_payload(self.unit_id, self.store.provisioning)

    async def start_engine(self) -> None:
        hal = SimHal(self.scenario)
        hal.model = "NetScope X0 (simulator)"
        app = make_app(hal, rstore.ReportStore(Path(self.reports_dir)), UI_DIR)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        self.engine_url = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"

    async def stop(self) -> None:
        if self._runner:
            await self._runner.cleanup()
        self.executor.shutdown(wait=False, cancel_futures=True)


def make_sim_app(unit: SimUnit, app_dir: Path = APP_DIR) -> web.Application:
    app = web.Application()

    async def on_start(_):
        await unit.start_engine()

    async def on_stop(_):
        await unit.stop()
    sockets: set = set()

    async def on_shutdown(_):                           # a phone still connected must not hold the server open
        for ws in list(sockets):
            await ws.close(code=WSCloseCode.GOING_AWAY, message=b"server shutdown")
    app.on_startup.append(on_start)
    app.on_shutdown.append(on_shutdown)
    app.on_cleanup.append(on_stop)

    def jr(data, status=200):
        return web.json_response(data, status=status)

    async def sim_info(_):
        return jr(dict(simulated=True, model="NetScope X0 (simulated)", unit_id=unit.unit_id,
                       pairing=unit.pairing, connected=unit.peripheral is not None,
                       scenario=unit.scenario, att_mtu=unit.att_mtu))

    async def sim_label(_):
        return jr(dict(payload=unit.label, unit_id=unit.unit_id))

    async def sim_hold(_):
        unit.hold_button()
        return jr(dict(pairing=True, seconds=PAIRING_WINDOW_S))

    async def sim_event(req):
        body = await req.json()
        p = unit.peripheral
        sent = bool(p and p.send_event(str(body.get("topic", "note")), json.dumps(body.get("data", {})).encode()))
        return jr(dict(sent=sent))

    async def ble(req):
        for _ in range(40):                              # a phone that just hung up may not have been noticed yet
            if unit.peripheral is None:
                break
            await asyncio.sleep(0.05)
        else:
            return web.Response(status=409, text="the unit already has a phone connected")
        ws = web.WebSocketResponse(max_msg_size=4096)
        await ws.prepare(req)
        sockets.add(ws)
        loop, out = asyncio.get_running_loop(), asyncio.Queue()
        closing = asyncio.Event()

        def notify(frame: bytes):                       # any thread: the executor sends replies
            loop.call_soon_threadsafe(out.put_nowait, frame)

        def hang_up():
            loop.call_soon_threadsafe(closing.set)

        per = Peripheral(unit.store, http_engine(unit.engine_url), notify, unit_id=unit.unit_id,
                         model="NetScope X0 (simulated)", fw="sim", pairing_mode=lambda: unit.pairing,
                         disconnect=hang_up, executor=unit.executor, att_mtu=unit.att_mtu)
        unit.peripheral = per

        async def sender():
            while True:
                frame = await out.get()
                await ws.send_bytes(frame)
                if closing.is_set() and out.empty():
                    return

        send_task = asyncio.create_task(sender())
        try:
            async for msg in ws:
                if msg.type == WSMsgType.BINARY:
                    per.on_write(bytes(msg.data))
                    if closing.is_set():                # the unit hung up after an error: let the ERROR frame out
                        await asyncio.sleep(0.05)
                        break
                elif msg.type in (WSMsgType.CLOSE, WSMsgType.ERROR):
                    break
        finally:
            sockets.discard(ws)
            per.on_disconnect()
            unit.peripheral = None
            send_task.cancel()
            await ws.close()
        return ws

    app.add_routes([web.get("/sim/info", sim_info), web.get("/sim/label", sim_label),
                    web.post("/sim/button-hold", sim_hold), web.post("/sim/event", sim_event),
                    web.get("/ble", ble)])
    async def index(_):
        raise web.HTTPFound("/index.html")

    if app_dir.is_dir():
        app.router.add_get("/", index)
        app.router.add_static("/", app_dir, show_index=False)
    return app


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Simulated NetScope X0 for the phone app (no Bluetooth)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8095)
    ap.add_argument("--scenario", default="healthy")
    ap.add_argument("--app", default=str(APP_DIR), help="the built phone app (node app/build.mjs)")
    ap.add_argument("--secret", help="provisioning secret, 32 hex characters (default: random)")
    a = ap.parse_args(argv)
    app_dir = Path(a.app)
    if not app_dir.is_dir():
        raise SystemExit(f"no built app at {app_dir}: run  node app/build.mjs  first")
    unit = SimUnit(a.scenario, bytes.fromhex(a.secret) if a.secret else None)
    print(f"Simulated NetScope X0 (no Bluetooth: frames go over a WebSocket)\n"
          f"  open   http://{a.host}:{a.port}/\n  label  {unit.label}\n"
          f"  To pair: click 'Hold button 6 s' in the app's simulator panel, then enter the label code.")
    web.run_app(make_sim_app(unit, app_dir), host=a.host, port=a.port, print=None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
