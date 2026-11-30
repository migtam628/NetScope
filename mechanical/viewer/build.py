#!/usr/bin/env python3
"""Build the single-file 3D viewer: mechanical/viewer/netscope-x1-viewer.html

    python mechanical/viewer/build.py [--glb mechanical/out/netscope_x1_assembled.glb]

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
OUT = HERE / "netscope-x1-viewer.html"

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
FEAT_SHORT = {"Touch display, 5 in": "Display", "Status LEDs x4": "LEDs", "D-pad and OK": "D-pad", "Power key": "Power",
              "Back  Home  Fn": "Back / Home / Fn", "Buzzer vent": "Buzzer", "Battery door (3 x 21700)": "Battery door",
              "Case screws M2.5 x6": "Case screws", "Lanyard hole": "Lanyard hole"}
FEAT_NODE = {"Battery door (3 x 21700)": "battery_door", "Case screws M2.5 x6": "case_screws", "Lanyard hole": "rear_shell"}

SCREENS = [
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
                          x=p["x"], z=p["z"], w=p["w"], h=p["h"], row=p["row"], dx=p["dx"]))
    feats = []
    for f in R3.features():
        feats.append(dict(text=f["text"], short=FEAT_SHORT[f["text"]], at=list(f["at"]), face=f["face"],
                          node=FEAT_NODE.get(f["text"], "front_shell" if f["face"] == "front" else "rear_shell")))
    disp = next(i for i in A.all_items() if i.name == "display_active_area").shape.BoundingBox()
    shots = []
    for sid, label, note in SCREENS:
        shots.append(dict(id=sid, label=label, note=note + " Not a measurement.", src=jpeg_b64(MECH / "renders" / "screens" / f"{sid}.png")))
    shots.append(dict(id="off", label="Off", note="", src=""))
    return dict(ports=ports, features=feats, explode=A.EXPLODE, order=A.GROUP_ORDER, dims=dict(W=E.W, H=E.H, D=E.D),
                screen=dict(x0=disp.xmin, x1=disp.xmax, y0=disp.ymin, y1=disp.ymax, z=disp.zmax), screens=shots)


def bundle() -> str:
    if not (HERE / "node_modules" / "three").exists():
        subprocess.run(["npm", "install", "--no-audit", "--no-fund", "--silent"], cwd=HERE, check=True)
    exe = HERE / "node_modules" / ".bin" / "esbuild"
    r = subprocess.run([str(exe), "src/main.js", "--bundle", "--minify", "--format=iife", "--target=es2020", "--legal-comments=none"],
                       cwd=HERE, check=True, capture_output=True, text=True)
    return r.stdout.replace("</script", "<\\/script")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--glb", default=str(MECH / "out" / "netscope_x1_assembled.glb"))
    a = ap.parse_args(argv)
    glb = Path(a.glb).read_bytes()
    html = (HERE / "src" / "template.html").read_text(encoding="utf-8")
    html = (html.replace("{{CSS}}", (HERE / "src" / "viewer.css").read_text(encoding="utf-8"))
                .replace("{{GLB_SHA}}", hashlib.sha256(glb).hexdigest())
                .replace("{{CFG}}", json.dumps(config(), separators=(",", ":")).replace("</", "<\\/"))
                .replace("{{GLB}}", base64.b64encode(glb).decode())
                .replace("{{JS}}", bundle()))
    OUT.write_text(html, encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size / 1024:.0f} KiB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
