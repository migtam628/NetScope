#!/usr/bin/env python3
"""Zip every NetScope X0 file into one package: the 3D viewer, the images and video, the phone-app screens, the CAD
(STEP, STL, 3MF, GLB, drawings), the reports, the docs and the scripts that make them.

    python tools/package_x0.py [--out NetScope-X0-package.zip]

Reads only committed outputs; it builds nothing.  The zip holds a README that says what each part is and what is
not established, and CHECKSUMS.sha256.  The scripts in 5-source are for reading: running them needs the rest of the
repository (and CadQuery, KiCad's data files and node for the viewer and the app).
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOP = "NetScope-X0"
X0 = ROOT / "mechanical" / "out" / "x0"
R0 = ROOT / "mechanical" / "renders" / "x0"

README = """# NetScope X0 package

A concept for a NetScope handheld with **no screen**: the X1's electronics and every one of its ports in a smaller housing, used from an
Android or iOS phone over Bluetooth LE. **Nothing in this package is built or tested.** It is geometry, pictures, a simulator and an app that has
only run against that simulator.

Open first: `1-3d-model/netscope-x0-viewer.html` (any current browser, no server, no network).

## What is in it

| Folder | What |
|---|---|
| `1-3d-model/` | `netscope-x0-viewer.html` (orbit, jump to any port, X-ray, explode), the 16 s 360 degree turntable (`.mp4`, `.gif`) and the GLB models. |
| `2-images/` | Labelled stills of the top end, bottom end, front controls and back and the one-page port sheet; `app/` holds screens of the phone app on a simulated unit. |
| `3-cad/` | STEP, STL and 3MF per part (front shell, rear shell, battery door, bumper, boards, reference volumes), the assembly STEP, five drawings, `check_report.md`, `assembly_report.md` and `front_layout.json`. |
| `4-docs/` | `19-netscope-x0.md` (the X0 in full, with its open items), `18-phone-app.md`, `17-ble-protocol.md`, `13-firmware.md` (Speed Test) and `12-mechanical.md`. |
| `5-source/` | The scripts that make the CAD and the viewer, the phone app's source and the Bluetooth link's Python side, for reading. They need the rest of the repository to run. |

## The X0 in numbers

Housing 108 x 164 x 30 mm (114 x 170 x 30.8 mm with the bumper): 58 % of the X1's envelope volume (531 cm3 against 916 cm3), the same width.
Top end: A (RJ45), microSD (option), B (RJ45), C (SFP+). Bottom end: USB-C and the VFL. Front: a label recess (name, serial and the QR code the app
scans to pair), four LEDs, Test, VFL and Power keys, a buzzer vent.

## What is and is not established

- **Models** are envelope geometry from the design CAD with the boards not laid out. They are not photographs and not a tolerance study.
  The depth margin over the RJ45 jack is 0.7 mm and over the key switches 0.5 mm.
- **The housing is not narrower than the X1** because the 88 mm boards and the case screws beside them still need 108 mm.
- **The boards are the X1's, unchanged,** with the display connectors and six of nine key switches not fitted. Nothing was redesigned.
- **The battery** is a flat two-cell envelope; no cell is chosen and no runtime is calculated.
- **The VFL is proposed, not designed** (module, laser class, driver, arming, emission indicator, laser safety).
- **Local indication is four LEDs and a buzzer**; what each LED means is not defined.
- **The Bluetooth link and the app have never touched a radio or a phone.** The link ran in memory and against the Python simulator; no Android or iOS build, no signing, no secure storage (secrets sit in the browser's local storage, and the app says so), throughput unmeasured, and the security design has had no independent review.
- **Speed Test** (internet and LAN) runs on the unit's own Ethernet. In this package its numbers are simulated; it has not run across a real network or on the device.
- **The cable test is continuity and wiring verification, not certification.**

Full list and the decisions still owed: `4-docs/19-netscope-x0.md`. The whole project (KiCad boards, firmware, the X1 and X2) is in the GitHub repository `migtam628/NetScope`.

Licences: PolyForm Noncommercial 1.0.0 for software, CC BY-NC-SA 4.0 for documents and design files (`LICENSE.md`, `LICENSE-DESIGN.txt`).
"""


def manifest() -> list[tuple[str, Path]]:
    """(path inside the zip, file) for everything in the package."""
    f: list[tuple[str, Path]] = []
    add = lambda arc, p: f.append((f"{TOP}/{arc}", p))
    add("1-3d-model/netscope-x0-viewer.html", ROOT / "mechanical" / "viewer" / "netscope-x0-viewer.html")
    add("1-3d-model/turntable_360.mp4", R0 / "turntable_360.mp4")
    add("1-3d-model/turntable_360.gif", R0 / "turntable_360.gif")
    for p in sorted(X0.glob("*.glb")):
        add(f"1-3d-model/glb/{p.name}", p)
    for p in sorted(R0.glob("[0-9][0-9]_*.png")):
        add(f"2-images/{p.name}", p)
    for p in sorted((ROOT / "docs" / "img").glob("app-*.png")):
        add(f"2-images/app/{p.name}", p)
    for ext, sub in (("step", "step"), ("stl", "stl"), ("3mf", "3mf")):
        for p in sorted(X0.glob(f"*.{ext}")):
            add(f"3-cad/{sub}/{p.name}", p)
    for p in sorted(X0.glob("drawing_*.svg")):
        add(f"3-cad/drawings/{p.name}", p)
    for name in ("check_report.md", "assembly_report.md", "front_layout.json"):
        add(f"3-cad/{name}", X0 / name)
    for name in ("19-netscope-x0.md", "18-phone-app.md", "17-ble-protocol.md", "13-firmware.md", "12-mechanical.md"):
        add(f"4-docs/{name}", ROOT / "docs" / name)
    source = ["mechanical/variant.py", "mechanical/enclosure.py", "mechanical/assembly.py", "mechanical/render_360.py",
              "mechanical/check_ports.py", "mechanical/front_layout.py", "mechanical/viewer/build.py",
              "mechanical/viewer/src/main.js", "mechanical/viewer/src/template.html", "mechanical/viewer/src/viewer.css",
              "hardware/pcb/floorplan.yaml", "LICENSE.md", "LICENSE-DESIGN.txt",
              "app/README.md", "app/package.json", "app/capacitor.config.json", "app/build.mjs",
              "app/native/capacitor-entry.js", "app/native/patch-platforms.mjs"]
    source += [str(p.relative_to(ROOT)) for pat in ("*.js", "*.css", "*.html", "ble/*.js", "transports/*.js")
               for p in sorted((ROOT / "app" / "www").glob(pat))]
    source += [f"firmware/netscope/ble/{n}" for n in ("__init__.py", "protocol.py", "central.py", "peripheral.py", "simserver.py")]
    for rel in source:
        add(f"5-source/{rel}", ROOT / rel)
    return f


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default="NetScope-X0-package.zip")
    a = ap.parse_args(argv)
    files = manifest()
    missing = [str(p.relative_to(ROOT)) for _, p in files if not p.is_file()]
    if missing:
        raise SystemExit("package_x0: missing files, build them first:\n  " + "\n  ".join(missing))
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
