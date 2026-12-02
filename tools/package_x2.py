#!/usr/bin/env python3
"""Zip every NetScope X2 file into one package: the concept demo, the 3D viewer, the images and video, the CAD
(STEP, STL, 3MF, GLB, drawings), the reports, the docs and the scripts that make them.

    python tools/package_x2.py [--out NetScope-X2-package.zip]

Reads only committed outputs; it builds nothing.  The zip holds a README that says what each part is and what is
not established, and CHECKSUMS.sha256.  The scripts in 6-source are for reading: running them needs the rest of the
repository (and CadQuery, KiCad's data files and node for the viewer).
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOP = "NetScope-X2"
X2 = ROOT / "mechanical" / "out" / "x2"
R2 = ROOT / "mechanical" / "renders" / "x2"

README = """# NetScope X2 package

A concept for the high-end NetScope handheld (the X2 of the product line): 8 inch screen, thinner body, the SFP+ fiber port, and a proposed visual fault locator (VFL). The X1 is the affordable copper-only model with neither fiber nor VFL.
**Nothing in this package is built or tested.** It is geometry, pictures and a demo.

Open first: `1-concept-demo/netscope-x2-concept-demo.html` (any current browser, no server, no network).

## What is in it

| Folder | What |
|---|---|
| `1-concept-demo/` | The concept demo (one HTML file): the X2's front to scale with the real touch UI on simulated data, working keys, a tick box that draws the X1's size on top, the top end's ports, a 3D model tab and a sketch of the proposed VFL key. Screenshots of it. |
| `2-3d-model/` | `netscope-x2-viewer.html` (orbit, jump to any port, five UI screens, X-ray, explode), the 16 s 360 degree turntable (`.mp4`, `.gif`) and the GLB models. |
| `3-images/` | Labelled stills of the top end, bottom end, front controls and back, the one-page port sheet, and the touch screens (simulated data). |
| `4-cad/` | STEP, STL and 3MF per part (front shell, rear shell, battery door, bumper, boards, reference volumes), the assembly STEP, five drawings, `check_report.md`, `assembly_report.md` and `front_layout.json`. |
| `5-docs/` | `16-netscope-x2.md` (the X2 in full, with its open items) and `12-mechanical.md`. |
| `6-source/` | The scripts that make the CAD, the viewer and the demo, for reading. They need the rest of the repository to run. |

## The X2 in numbers

Housing 138.5 x 263 x 31 mm (144.5 x 269 x 33.3 mm with the bumper). Screen 8 inch, 108.24 x 172.82 mm, 800 x 1280: 51 % of the front,
about 2.7 times the X1's screen area, in a body 22 % thinner. Top end: A (RJ45), microSD (option), B (RJ45), C (SFP+), VFL. Bottom end: USB-C.

## What is and is not established

- **Models** are envelope geometry from the design CAD with the boards not laid out. They are not photographs and not a tolerance study.
  The jack depth margin is only 0.3 mm.
- **Screens and the demo** show the project's real touch UI and engine on **simulated** data. The UI is the X1's, widened to 800 px; it has not been built for this panel.
- **The 8 inch panel** (Waveshare 8-DSI-TOUCH-A) is a different maker and driver from the X1's. Its connector, supply, backlight current, touch IC and the
  Compute Module 5 display setup are not checked against the electronics. The power budget still assumes the 5 inch display.
- **The VFL is proposed, not designed.** The laser module, its class, the driver, arming, the emission indicator and the safety labelling are open, and laser
  safety classification still has to be done. The demo's VFL behaviour is a sketch, not a laser design, and the UI has no VFL screen.
- **Placeholders:** the battery (a flat pouch pack envelope, no cell chosen), the key switches, and the PoE load resistor bank's height.
- **The cable test is continuity and wiring verification, not certification.**

Full list and the decisions still owed: `5-docs/16-netscope-x2.md`. The whole project (KiCad boards, firmware, the X1) is in the GitHub repository `migtam628/NetScope`.

Licences: PolyForm Noncommercial 1.0.0 for software, CC BY-NC-SA 4.0 for documents and design files (`LICENSE.md`, `LICENSE-DESIGN.txt`).
"""


def manifest() -> list[tuple[str, Path]]:
    """(path inside the zip, file) for everything in the package."""
    f: list[tuple[str, Path]] = []
    add = lambda arc, p: f.append((f"{TOP}/{arc}", p))
    add("1-concept-demo/netscope-x2-concept-demo.html", ROOT / "demo" / "dist" / "netscope-x2-concept-demo.html")
    for p in sorted((ROOT / "demo" / "screenshots" / "x2").glob("*.png")):
        add(f"1-concept-demo/screenshots/{p.name}", p)
    add("2-3d-model/netscope-x2-viewer.html", ROOT / "mechanical" / "viewer" / "netscope-x2-viewer.html")
    add("2-3d-model/turntable_360.mp4", R2 / "turntable_360.mp4")
    add("2-3d-model/turntable_360.gif", R2 / "turntable_360.gif")
    for p in sorted(X2.glob("*.glb")):
        add(f"2-3d-model/glb/{p.name}", p)
    for p in sorted(R2.glob("[0-9][0-9]_*.png")):
        add(f"3-images/{p.name}", p)
    for p in sorted((R2 / "screens").glob("*.png")):
        add(f"3-images/screens/{p.name}", p)
    for ext, sub in (("step", "step"), ("stl", "stl"), ("3mf", "3mf")):
        for p in sorted(X2.glob(f"*.{ext}")):
            add(f"4-cad/{sub}/{p.name}", p)
    for p in sorted(X2.glob("drawing_*.svg")):
        add(f"4-cad/drawings/{p.name}", p)
    for name in ("check_report.md", "assembly_report.md", "front_layout.json"):
        add(f"4-cad/{name}", X2 / name)
    for name in ("16-netscope-x2.md", "12-mechanical.md"):
        add(f"5-docs/{name}", ROOT / "docs" / name)
    for rel in ("mechanical/variant.py", "mechanical/enclosure.py", "mechanical/assembly.py", "mechanical/render_360.py",
                "mechanical/check_ports.py", "mechanical/front_layout.py", "mechanical/viewer/build.py",
                "mechanical/viewer/src/main.js", "mechanical/viewer/src/template.html", "mechanical/viewer/src/viewer.css",
                "demo/build_x2.py", "demo/build_static.py", "demo/capture_screens.py", "demo/x2/index.html",
                "demo/x2/x2.css", "demo/x2/x2.js", "demo/web/shell.js", "demo/web/shell.css", "demo/web/static-api.js",
                "hardware/pcb/floorplan.yaml", "LICENSE.md", "LICENSE-DESIGN.txt"):
        add(f"6-source/{rel}", ROOT / rel)
    return f


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default="NetScope-X2-package.zip")
    a = ap.parse_args(argv)
    files = manifest()
    missing = [str(p.relative_to(ROOT)) for _, p in files if not p.is_file()]
    if missing:
        raise SystemExit("package_x2: missing files, build them first:\n  " + "\n  ".join(missing))
    sums = []
    out = Path(a.out)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr(f"{TOP}/README.md", README)
        for arc, p in files:
            data = p.read_bytes()
            sums.append(f"{hashlib.sha256(data).hexdigest()}  {arc[len(TOP) + 1:]}")
            z.writestr(zipfile.ZipInfo(arc, date_time=(2026, 12, 1, 0, 0, 0)), data, zipfile.ZIP_STORED
                       if p.suffix.lower() in {".mp4", ".gif", ".png"} else zipfile.ZIP_DEFLATED)
        z.writestr(f"{TOP}/CHECKSUMS.sha256", "\n".join(sums) + "\n")
    print(f"wrote {out} ({out.stat().st_size / 1e6:.1f} MB, {len(files) + 2} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
