#!/usr/bin/env python3
"""Capture the touch UI at its native 720 x 1280, one PNG per function, for texturing the 3D model.

    python demo/capture_screens.py --out mechanical/renders/screens

Starts the live demo server itself and drives the plain UI page.  Needs Playwright and a Chrome or
Chromium.  Every image shows simulated data (the status bar says so).

    python demo/capture_screens.py --product X2 --out mechanical/renders/x2/screens

--width widens the UI frame at capture time (the X2's 8 inch panel is 800 x 1280); the firmware UI itself is still
720 wide, so this shows how the layout reflows, not a shipped build.  --product only rewrites the heading on the home screen when it still reads "NetScope X1": the X2 would
run the same firmware, and there is no X2 firmware or X2 screen yet.  Nothing else on the screen is touched.
"""
from __future__ import annotations

import argparse
import asyncio
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
# name -> (scenario, home tile to open, extra taps)
SCREENS = {
    "home": ("healthy", None, []),
    "auto_pass": ("healthy", "auto", []),
    "cable_open": ("open_pair", "tool:cable", ["#run"]),
    "poe": ("poe_bt", "poe", []),
    "fiber": ("fiber_dirty", "tool:fiber", []),
}


async def run(a) -> None:
    from playwright.async_api import async_playwright
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    profile = a.profile or {"X2": "x2", "X0": "x0"}.get((a.product or "").upper(), "x1")
    sys.path.insert(0, str(HERE.parent / "firmware"))
    from netscope.hal.sim import scenarios_for
    from netscope.profiles import get as get_profile
    screens = {k: v for k, v in SCREENS.items() if v[0] in scenarios_for(profile)}       # the X1 has no fiber screen
    srv = subprocess.Popen([sys.executable, str(HERE / "serve.py"), "--port", str(a.port), "--profile", profile],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{a.port}/api/info", timeout=1); break
            except OSError:
                time.sleep(0.2)
        async with async_playwright() as p:
            kw = dict(executable_path=a.chrome) if a.chrome else {}
            b = await p.chromium.launch(args=["--no-sandbox"], **kw)
            pg = await b.new_page(viewport={"width": a.width, "height": 1280}, device_scale_factor=a.scale)
            if a.width != 720:
                await pg.add_init_script("document.addEventListener('DOMContentLoaded', () => { const s = document.createElement('style'); "
                                         "s.textContent = '#frame { width: %dpx !important }'; document.head.appendChild(s); })" % a.width)
            for name, (scenario, tile, taps) in screens.items():
                await pg.goto(f"http://127.0.0.1:{a.port}/")
                await pg.evaluate("s => fetch('/api/sim/scenario', {method:'POST', headers:{'content-type':'application/json'}, body: JSON.stringify({id:s})})", scenario)
                await pg.reload(); await pg.wait_for_selector("[data-go]")
                if tile:
                    await pg.locator(f'[data-go="{tile}"]').click()
                    for t in taps:
                        await pg.locator(t).click()
                    await pg.wait_for_timeout(4500 if tile == "auto" else 1500)
                if a.product:
                    await pg.evaluate("p => { for (const h of document.querySelectorAll('h1')) if (h.textContent.trim() === 'NetScope X1') h.textContent = p; }", f"NetScope {a.product}")
                await pg.wait_for_timeout(400)
                await pg.screenshot(path=str(out / f"{name}.png"))
            await b.close()
    finally:
        srv.terminate()
    print(f"{len(screens)} screens in {out} ({get_profile(profile).model})")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", default=str(HERE.parent / "mechanical" / "renders" / "screens"))
    p.add_argument("--port", type=int, default=8091)
    p.add_argument("--scale", type=float, default=1.5)
    p.add_argument("--chrome", default=None)
    p.add_argument("--width", type=int, default=720, help="panel width in pixels (720 for the X1, 800 for the X2's 8 inch panel)")
    p.add_argument("--profile", choices=["x1", "x2", "x0"], default=None,
                   help="which model's engine to run (default: from --product, else x1: no fiber row, no fiber screen)")
    p.add_argument("--product", default=None, help='rewrite the home heading "NetScope X1" to "NetScope <product>" (X2 images)')
    asyncio.run(run(p.parse_args(argv)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
