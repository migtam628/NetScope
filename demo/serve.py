#!/usr/bin/env python3
"""NetScope X1 interactive demo, live mode.

Runs the project's own HTTP API, the real diagnostic engine and the simulator
HAL, and serves the device-shell page around the real touch UI.

    python demo/serve.py                  # then open http://127.0.0.1:8090/demo/
    python demo/serve.py --scenario open_pair --port 9000

Everything it shows is simulated.  Reports saved from the demo go to a
temporary directory unless --reports is given, so nothing lands in ~/.netscope.
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "firmware"))

from aiohttp import web  # noqa: E402

from netscope import __version__  # noqa: E402
from netscope.api.server import make_app  # noqa: E402
from netscope.hal.sim import SimHal, scenarios_for  # noqa: E402
from netscope.reports.store import ReportStore  # noqa: E402

WEB = Path(__file__).resolve().parent / "web"
UI = ROOT / "firmware" / "ui"


def make_demo_app(scenario: str = "healthy", reports: Path | str | None = None, profile: str = "x1") -> web.Application:
    if scenario not in scenarios_for(profile):
        raise SystemExit(f"unknown scenario '{scenario}' for the {profile.upper()} (try: {', '.join(scenarios_for(profile))})")
    store = ReportStore(reports or tempfile.mkdtemp(prefix="netscope-demo-"))
    app = make_app(SimHal(scenario, profile), store, UI)

    async def shell(_):
        return web.FileResponse(WEB / "index.html", headers={"Cache-Control": "no-store"})

    async def to_shell(_):
        raise web.HTTPFound("/demo/")

    app.add_routes([web.get("/demo/", shell), web.get("/demo", to_shell),
                    web.static("/demo", WEB, show_index=False)])
    return app


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8090)
    p.add_argument("--scenario", default="healthy", help="starting situation (see: python -m netscope scenarios)")
    p.add_argument("--reports", default=None, help="where saved reports go (default: a temporary directory)")
    p.add_argument("--profile", choices=["x1", "x2", "x0"], default="x1", help="which model to simulate (default x1: copper only)")
    a = p.parse_args(argv)
    app = make_demo_app(a.scenario, a.reports, a.profile)
    print(f"NetScope {a.profile.upper()} {__version__} interactive demo (simulated data)")
    print(f"  device + controls:  http://{a.host}:{a.port}/demo/")
    print(f"  plain touch screen: http://{a.host}:{a.port}/")
    web.run_app(app, host=a.host, port=a.port, print=None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
