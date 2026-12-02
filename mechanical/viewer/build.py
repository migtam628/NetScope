#!/usr/bin/env python3
"""Build the single-file 3D viewer: mechanical/viewer/netscope-x1-viewer.html (X2: netscope-x2-viewer.html)

    python mechanical/viewer/build.py [--glb mechanical/out/netscope_x1_assembled.glb]
    NETSCOPE_VARIANT=x2 python mechanical/viewer/build.py

Needs node and npm (it installs three.js and esbuild into mechanical/viewer/node_modules, which is not
committed) and the venv Python (CadQuery, for the CAD positions).  The HTML carries the GLB as base64 plus the
screen captures, so it opens from a file with no server and no network.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MECH = HERE.parent
sys.path.insert(0, str(MECH))
import assembly as A  # noqa: E402
import render_360 as R3  # noqa: E402
from PIL import Image  # noqa: E402

E = A.E
SUB = "" if E.NAME == "x1" else E.NAME


def spec_line() -> str:
    """The size readout under the title: the camera auto-fits, so without it the X1 and X2 look alike."""
    if not E.HAS_DISPLAY:
        return f"{E.W:g} &times; {E.H:g} &times; {E.D:g} mm &middot; no screen: used from a phone"
    share = E.ACTIVE_W * E.ACTIVE_H / (E.W * E.H)
    return (f"{E.W:g} &times; {E.H:g} &times; {E.D:g} mm &middot; {E.DISPLAY_IN} in screen, "
            f"{E.ACTIVE_W:g} &times; {E.ACTIVE_H:g} mm, {share:.0%} of the front")
OUT = HERE / f"netscope-{E.NAME}-viewer.html"

PORT_TEXT = {
    "A": ("Port A", "Port A: RJ45 test port", "RJ45, top end",
          "Cable test (wiremap, length, distance to fault from TDR) and PoE analysis. This is continuity testing, not certification.",
          "design intent"),
    "SD": ("microSD", "microSD slot", "optional, top end",
           "Optional card slot, with a USB card-reader chip on the spare USB port. Not populated on rev A.",
           "option, not on rev A"),
    "B": ("Port B", "Port B: RJ45 uplink", "RJ45, top end",
          "The compute module's own gigabit port through a MagJack: uplink, inline monitoring and two-ended throughput.",
          "design intent"),
    "C": ("Port C", "Port C: SFP+ cage", "10 Gb fiber, top end",
          "SFP+ cage for the fiber test: module readout, light level and link. The 10 Gb controller choice is still open, so that part is not final.",
          "controller undecided"),
    "USB": ("USB-C", "USB-C", "charging and data, bottom end",
            "Charging input (5 V, up to about 3 A, no USB PD). The firmware design also shows exported reports as a read-only drive.",
            "design intent"),
}
PORT_TEXT["VFL"] = ("VFL", "VFL port: visual fault locator", f"visible laser, {'top' if E.VFL_SIGN > 0 else 'bottom'} end",
                    "A visible red laser for tracing a fiber and showing a break, tight bend or bad connector as a glow. "
                    "2.5 mm universal port (SC, ST, FC; an LC cord needs an adapter). Proposed, not designed: the laser module and its "
                    "class, driver, arming and emission indicator are open, and laser safety classification and labelling still have to be done.",
                    "proposed, not designed")
VARIANT_NOTE = {"x1": " The X1 is the copper-only model of the line: two RJ45 ports, no SFP+ cage, no VFL. The fiber hardware of the earlier "
                      "reference design is simply not fitted, so the board outline and housing are unchanged. See docs/20.",
                "x2": " The X2 is the high-end model, a concept derived from the X1 with the SFP+ port added back: its battery, key switches and one resistor bank are placeholders, "
                      "its 8 inch panel (a different maker from the X1's) is not checked against the electronics, the VFL is proposed, "
                      "and the screen shows the X1's UI widened to 800 px (there is no VFL screen yet). See docs/16.",
                "x0": " The X0 is a concept derived from the X1 and X2 electronics, with no display: it is used from a phone over Bluetooth LE, "
                      "which has not been tested on any phone. Its button board is a new board that has not been designed (the parts shown are envelopes), "
                      "the battery pack around its two 21700 cells is not designed, the VFL is proposed (bottom end, beside USB-C), "
                      "and nothing has ever been lit: the ring and light patterns are a proposal. See docs/19."}

SCREEN_LIST = [
    ("home", "Home", "Home screen. Simulated data."),
    ("auto_pass", "Auto Diagnose, pass", "Auto Diagnose on a healthy simulated network."),
    ("cable_open", "Cable test, open pair", "Cable test against a simulated cable with an open pair."),
    ("poe", "PoE analyzer, 802.3bt", "PoE analyzer against a simulated 802.3bt Type 4 source."),
    ("fiber", "Fiber, dirty connector", "Fiber test against a simulated module with a dirty connector."),
]


def jpeg_b64(png: Path) -> str:
    im = Image.open(png).convert("RGB").resize((540, 960), Image.LANCZOS)
    b = io.BytesIO(); im.save(b, "JPEG", quality=86, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


def config() -> dict:
    ports = []
    for p in R3.ports():
        short, title, sub, detail, status = PORT_TEXT[p["key"]]
        ports.append(dict(key=p["key"], short=short, title=title, sub=sub, detail=detail, status=status, face=p["face"],
                          x=p["x"], z=p["z"], w=p["w"], h=p["h"], row=p["row"], dx=p["dx"], shape=p.get("shape", "rect")))
    feats = []
    for f in R3.features():
        feats.append(dict(text=f["text"], short=f["short"], at=list(f["at"]), face=f["face"], node=f["node"], dy=f.get("vdy", 0)))
    shots = []
    if E.HAS_DISPLAY:
        disp = next(i for i in A.all_items() if i.name == "display_active_area").shape.BoundingBox()
        for sid, label, note in SCREEN_LIST:
            if sid == "fiber" and not E.HAS_SFP:                       # the X1 has no fiber port, so no fiber screen
                continue
            shots.append(dict(id=sid, label=label, note=note + " Not a measurement.", src=jpeg_b64(MECH / "renders" / SUB / "screens" / f"{sid}.png")))
        shots.append(dict(id="off", label="Off", note="", src=""))
        screen = dict(x0=disp.xmin, x1=disp.xmax, y0=disp.ymin, y1=disp.ymax, z=disp.zmax)
    else:
        screen = None
    return dict(name=E.NAME, label=E.LABEL, ports=ports, features=feats, explode=A.EXPLODE, order=A.GROUP_ORDER, dims=dict(W=E.W, H=E.H, D=E.D),
                screen=screen, screens=shots)


def bundle() -> str:
    if not (HERE / "node_modules" / "three").exists():
        subprocess.run(["npm", "install", "--no-audit", "--no-fund", "--silent"], cwd=HERE, check=True)
    exe = HERE / "node_modules" / ".bin" / "esbuild"
    r = subprocess.run([str(exe), "src/main.js", "--bundle", "--minify", "--format=iife", "--target=es2020", "--legal-comments=none"],
                       cwd=HERE, check=True, capture_output=True, text=True)
    return r.stdout.replace("</script", "<\\/script")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--glb", default=str(MECH / "out" / SUB / f"netscope_{E.NAME}_assembled.glb"))
    a = ap.parse_args(argv)
    glb = Path(a.glb).read_bytes()
    html = (HERE / "src" / "template.html").read_text(encoding="utf-8")
    html = (html.replace("{{CSS}}", (HERE / "src" / "viewer.css").read_text(encoding="utf-8"))
                .replace("{{LABEL}}", E.LABEL)
                .replace("{{SPEC}}", spec_line())
                .replace("{{SCREEN_NOTE}}", " The screen is the real touch UI running on simulated data." if E.HAS_DISPLAY else "")
                .replace("{{VARIANT_NOTE}}", VARIANT_NOTE[E.NAME])
                .replace("{{GLB_SHA}}", hashlib.sha256(glb).hexdigest())
                .replace("{{CFG}}", json.dumps(config(), separators=(",", ":")).replace("</", "<\\/"))
                .replace("{{GLB}}", base64.b64encode(glb).decode())
                .replace("{{JS}}", bundle()))
    OUT.write_text(html, encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size / 1024:.0f} KiB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
