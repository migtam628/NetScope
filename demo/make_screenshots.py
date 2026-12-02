#!/usr/bin/env python3
"""Capture images of the demo: the device with its screen on, one per function.

    python demo/make_screenshots.py                    # uses demo/dist/netscope-x1-demo.html
    python demo/make_screenshots.py --video            # also records the guided tour
    python demo/make_screenshots.py --url http://127.0.0.1:8090/demo/

Needs Playwright with a Chromium or Chrome (pip install playwright; the system
Chrome is used if --chrome is given).  Every image shows simulated data and the
screen says so in its status bar.
"""
from __future__ import annotations

import argparse
import asyncio
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
VIEW_W, VIEW_H = 720, 1360


async def settle(pg, ms=700):
    await pg.wait_for_timeout(ms)


async def shots(pg, out: Path) -> list[tuple[str, str]]:
    """Returns (file stem, caption) in the order they were taken."""
    fr = pg.frame_locator("#screen")
    made: list[tuple[str, str]] = []

    async def take(stem: str, caption: str, ms=700):
        await settle(pg, ms)
        await pg.locator("#device").screenshot(path=str(out / f"{stem}.png"))
        made.append((stem, caption))

    async def scenario(sid, fn=None):
        await pg.evaluate("([s, f]) => nsDemo.applyScenario(s, f)", [sid, fn])

    async def tile(go):
        await pg.evaluate("() => nsDemo.press('F1')"); await settle(pg, 250)
        await fr.locator(f'[data-go="{go}"]').click()

    await scenario("healthy", None)
    await take("01_home", "Home: every function one tap (or one key) away")

    await scenario("dns_fail", None)
    await tile("auto"); await settle(pg, 1900)
    await take("02_auto_diagnose_running", "Auto Diagnose, part way through the chain", 0)
    await pg.wait_for_function("document.querySelector('#last .chip')", timeout=20000)
    await take("03_auto_diagnose_dns_fault", "...and it stops at the cause: a DNS fault", 900)

    await scenario("healthy", "auto")
    await take("04_auto_diagnose_pass", "Healthy link: every step passes", 900)

    await scenario("open_pair", "cable")
    await take("05_cable_open_pair", "Cable Test: wiremap shows the open pair and where it is")
    await scenario("short", "cable")
    await take("06_cable_short", "Cable Test: a short between conductors")
    await scenario("reversed", "cable")
    await take("07_cable_reversed", "Cable Test: a reversed pair")

    await scenario("poe_bt", "poe")
    await take("08_poe_analyzer", "PoE Analyzer: source type, class and voltage")
    await scenario("poe_sag", "poe")
    await fr.locator("#load").click(); await fr.locator("#m-yes").click()
    await pg.wait_for_function("document.querySelector('#last')?.innerText.includes('PoE')", timeout=15000)
    await take("09_poe_load_test", "PoE load test: voltage under load", 1200)

    # (no 10: the fiber test was here.  The X1 is copper only and has no Fiber Test; the X2 demo has its own screens.)

    await scenario("healthy", None)
    await tile("network"); await settle(pg, 400)
    await fr.locator('[data-go="tool:dhcp"]').click()          # a lease first, as a technician would: ping needs a gateway
    await pg.wait_for_function("document.querySelector('#last')?.innerText.includes('DHCP')", timeout=15000)
    await pg.evaluate("() => nsDemo.press('Escape')"); await settle(pg, 400)
    await fr.locator('[data-go="tool:ping"]').click(); await fr.locator("#run").click()
    await pg.wait_for_function("document.querySelector('#last')?.innerText.includes('Ping')", timeout=15000)
    await take("11_network_ping", "Network Diagnostics: ping the gateway", 1000)

    await scenario("healthy", "wifi")
    await take("12_wifi_analyzer", "Wi-Fi Analyzer: networks and channels", 1000)
    await scenario("healthy", "disc")
    await take("13_device_discovery", "Device Discovery: switch port, VLAN, neighbours", 1000)

    await scenario("open_pair", "cable")
    await pg.evaluate("() => nsDemo.saveReport()"); await settle(pg, 900)
    await take("14_report_saved", "Reports: saved with a work-order number, ready to export", 600)

    await scenario("healthy", "settings")
    await take("15_settings", "Settings: device, battery, and the simulator's situation list", 900)
    return made


def montage(out: Path, made: list[tuple[str, str]], pick: list[str]) -> Path:
    """A contact sheet of selected screens with captions and an unmissable 'simulated' line."""
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 22)
        small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 17)
        big = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 34)
    except OSError:
        font = small = big = ImageFont.load_default()
    cap = dict(made)
    tiles = [Image.open(out / f"{s}.png").convert("RGB") for s in pick]
    cols = 4 if len(tiles) > 4 else len(tiles)
    rows = -(-len(tiles) // cols)
    tw = 380
    th = round(tiles[0].height * tw / tiles[0].width)
    pad, head, foot = 36, 120, 90
    cell_h = th + foot
    sheet = Image.new("RGB", (pad + cols * (tw + pad), head + rows * cell_h + 50), (7, 11, 16))
    d = ImageDraw.Draw(sheet)
    d.text((pad, 28), "NetScope X1: interactive demo", font=big, fill=(232, 240, 245))
    d.text((pad, 76), "SIMULATED DATA. The interface and engine are real; every measurement is simulated.",
           font=small, fill=(255, 210, 63))
    for i, (stem, im) in enumerate(zip(pick, tiles)):
        x, y = pad + (i % cols) * (tw + pad), head + (i // cols) * cell_h
        sheet.paste(im.resize((tw, th), Image.LANCZOS), (x, y))
        words, line, lines = cap[stem].split(), "", []
        for w in words:
            if d.textlength(line + " " + w, font=small) > tw:
                lines.append(line); line = w
            else:
                line = (line + " " + w).strip()
        lines.append(line)
        for j, ln in enumerate(lines[:3]):
            d.text((x, y + th + 10 + j * 24), ln, font=small, fill=(180, 197, 210))
    path = out / "00_montage.png"
    sheet.save(path)
    return path


def squeeze(path: Path) -> None:
    """Lossless recompression only.  Palette quantising was tried and rejected: it turns the small
    blue and brown pair colours on the wiremap grey, and those colours carry meaning."""
    Image.open(path).convert("RGB").save(path, optimize=True, compress_level=9)


async def run(a) -> None:
    from playwright.async_api import async_playwright
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        kw = dict(executable_path=a.chrome) if a.chrome else {}
        b = await p.chromium.launch(args=["--no-sandbox"], **kw)
        pg = await b.new_page(viewport={"width": VIEW_W, "height": VIEW_H}, device_scale_factor=a.scale)
        await pg.goto(a.url + ("&" if "?" in a.url else "?") + "bare=1")
        await pg.wait_for_function("window.nsDemo && document.querySelectorAll('#scenarios .sc').length >= 0")
        await pg.evaluate("() => nsDemo.screenReady()")
        made = await shots(pg, out)
        await b.close()
        if a.video:
            tmp = out / "_video"; shutil.rmtree(tmp, ignore_errors=True)
            ctx = await (await p.chromium.launch(args=["--no-sandbox"], **kw)).new_context(
                viewport={"width": VIEW_W, "height": VIEW_H}, record_video_dir=str(tmp),
                record_video_size={"width": VIEW_W, "height": VIEW_H})
            vp = await ctx.new_page()
            await vp.goto(a.url + ("&" if "?" in a.url else "?") + "bare=1&tour=1")
            await vp.wait_for_function("window.nsDemo")
            await vp.wait_for_timeout(1000)
            await vp.wait_for_function("document.getElementById('stop').hidden === false", timeout=60000)   # tour started
            await vp.wait_for_function("document.getElementById('stop').hidden === true", timeout=300000)    # tour finished
            await vp.wait_for_timeout(1500)
            await ctx.close()
            webm = next(tmp.glob("*.webm"))
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(webm), "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "28", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out / "tour.mp4")], check=True)
            shutil.rmtree(tmp, ignore_errors=True)
    pick = ["01_home", "04_auto_diagnose_pass", "03_auto_diagnose_dns_fault", "05_cable_open_pair",
            "08_poe_analyzer", "09_poe_load_test", "12_wifi_analyzer", "14_report_saved"]
    montage(out, made, pick)
    for stem, _ in made:
        squeeze(out / f"{stem}.png")
    print(f"{len(made)} screens + montage in {out}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--url", default=(HERE / "dist" / "netscope-x1-demo.html").as_uri())
    p.add_argument("--out", default=str(HERE / "screenshots"))
    p.add_argument("--chrome", default=None, help="path to a Chrome/Chromium executable")
    p.add_argument("--scale", type=float, default=1.5, help="device pixel ratio: 1.5 is about 0.4 MB a screen, 2 is sharper and about 0.75 MB")
    p.add_argument("--video", action="store_true", help="also record the guided tour as tour.mp4")
    asyncio.run(run(p.parse_args(argv)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
