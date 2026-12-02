#!/usr/bin/env python3
"""Zip every NetScope X1 file into one package: the 3D viewer, the images and video, the touch-screen pictures, the CAD
(STEP, STL, 3MF, GLB, drawings), the reports, the hardware data (variants, netlist, BOM, floorplan), the docs and the
scripts that make them.

    python tools/package_x1.py [--out NetScope-X1-package.zip]

Reads only committed outputs; it builds nothing.  The zip holds a README that says what each part is and what is
not established, and CHECKSUMS.sha256.  The scripts in 7-source are for reading: running them needs the rest of the
repository (and CadQuery for the CAD).
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOP = "NetScope-X1"
OUT = ROOT / "mechanical" / "out"
RENDERS = ROOT / "mechanical" / "renders"

README = """# NetScope X1 package

The **affordable, copper-only** model of the NetScope line: a handheld for IT field technicians with a 5 inch touch screen, two RJ45 ports
(a test port and an uplink), an optional microSD slot and USB-C. It has **no SFP+ fiber port, no fiber test and no visual fault locator**: those
are the X2's (high-end) and the X0's (no screen, "X2 lite"). **Nothing in this package is built or tested.** It is geometry, pictures, a simulator,
design data and the firmware's tests.

Open first: `1-3d-model/netscope-x1-viewer.html` (any current browser, no server, no network), or `2-demo/netscope-x1-demo.html` (the touch UI on simulated data).

## What is in it

| Folder | What |
|---|---|
| `1-3d-model/` | `netscope-x1-viewer.html` (orbit, jump to any port, X-ray, explode), the 16 s 360 degree turntable (`.mp4`, `.gif`) and the GLB models. |
| `2-demo/` | `netscope-x1-demo.html`: the touch UI in a model of the housing with working keys, a situation picker (17 situations: the four fiber ones are not on the X1) and a guided tour. All simulated. |
| `3-images/` | Labelled stills of the top end (three openings), bottom end, front controls and back, the one-page port sheet, assembled and exploded views, and `screens/` (the touch UI on the display). |
| `4-cad/` | STEP, STL and 3MF per part (front shell, rear shell, battery door, bumper, boards, reference volumes), the assembly STEP, drawings, `check_report.md`, `assembly_report.md`, `front_layout.json`. |
| `5-hardware/` | `variants.yaml` (what each model of the line fits), the block netlist, the BOM and the floorplan. The X1 is the shared main board with U70 (10 Gb controller) and J32 (SFP+ cage) not fitted. |
| `6-docs/` | `20-product-line.md` (the line-up, how it is built, what the X1 costs and does not save), `14-bom-and-cost.md`, `06-power-budget.md`, `12-mechanical.md`, `07-capability-matrix.md`, `02-architecture.md`, `13-firmware.md`. |
| `7-source/` | The scripts that make the CAD and the viewer, and the firmware's product profiles, for reading. They need the rest of the repository to run. |

## The X1 in numbers

Housing 108 x 212 x 40 mm (114 x 218 x 40 mm with the bumper). Screen 5 inch, 720 x 1280. Top end: A (RJ45), microSD (option), B (RJ45). Bottom end: USB-C.
Battery: three 21700 cells, about 54 Wh, which docs/06's method turns into about 10 h on its typical day: an estimate, not a measurement.

Cost (docs/14, planning estimates, not quotes): $716 / $602 / $425 / $315 per unit at 1 / 10 / 100 / 1,000 units, against $746 / $632 / $453 / $342 for
the reference build that fits everything. **That is about $29 less at one unit, 4 %.** It is a floor (the controller's support parts are not BOM lines),
and it is small because the assembly, the compute module and the housing make up most of the cost and do not change.

## What is and is not established

- **The X1 is not its own board.** It is the shared main board with two parts left off. A smaller copper-only board would be a new layout; none is designed.
- **Nothing is built or measured:** no board, housing, cell, or run of this firmware on hardware. Runtimes and prices are arithmetic on estimates.
- **The screen** in the viewer and the demo is the real touch UI on **simulated** data.
- **The VFL and the fiber port are not on this model** and nothing in its viewer, demo or docs offers them.
- **The cable test is continuity and wiring verification, not certification.**

Decisions still owed: the fiber-port part for the X2 and X0 (it no longer holds up the X1), and the compute module's design files for all three.
The whole project (KiCad boards, firmware, the X2 and X0) is in the GitHub repository `migtam628/NetScope`.

Licences: PolyForm Noncommercial 1.0.0 for software, CC BY-NC-SA 4.0 for documents and design files (`LICENSE.md`, `LICENSE-DESIGN.txt`).
"""


def manifest() -> list[tuple[str, Path]]:
    """(path inside the zip, file) for everything in the package."""
    f: list[tuple[str, Path]] = []
    add = lambda arc, p: f.append((f"{TOP}/{arc}", p))
    add("1-3d-model/netscope-x1-viewer.html", ROOT / "mechanical" / "viewer" / "netscope-x1-viewer.html")
    add("1-3d-model/turntable_360.mp4", RENDERS / "turntable_360.mp4")
    add("1-3d-model/turntable_360.gif", RENDERS / "turntable_360.gif")
    for p in sorted(OUT.glob("*.glb")):
        add(f"1-3d-model/glb/{p.name}", p)
    add("2-demo/netscope-x1-demo.html", ROOT / "demo" / "dist" / "netscope-x1-demo.html")
    for p in sorted(RENDERS.glob("[0-9][0-9]_*.png")):
        add(f"3-images/{p.name}", p)
    for p in sorted((RENDERS / "screens").glob("*.png")):
        add(f"3-images/screens/{p.name}", p)
    for ext, sub in (("step", "step"), ("stl", "stl"), ("3mf", "3mf")):
        for p in sorted(OUT.glob(f"*.{ext}")):
            add(f"4-cad/{sub}/{p.name}", p)
    for p in sorted(OUT.glob("drawing_*.svg")):
        add(f"4-cad/drawings/{p.name}", p)
    for name in ("check_report.md", "assembly_report.md", "front_layout.json"):
        add(f"4-cad/{name}", OUT / name)
    for rel in ("hardware/variants.yaml", "hardware/netlist/netscope-x1.yaml", "hardware/bom/bom.csv", "hardware/pcb/floorplan.yaml"):
        add(f"5-hardware/{Path(rel).name}", ROOT / rel)
    for name in ("20-product-line.md", "14-bom-and-cost.md", "06-power-budget.md", "12-mechanical.md",
                 "07-capability-matrix.md", "02-architecture.md", "13-firmware.md"):
        add(f"6-docs/{name}", ROOT / "docs" / name)
    source = ["mechanical/variant.py", "mechanical/enclosure.py", "mechanical/assembly.py", "mechanical/render_360.py",
              "mechanical/check_ports.py", "mechanical/front_layout.py", "mechanical/viewer/build.py",
              "firmware/netscope/profiles.py", "tools/check_netlist.py", "tools/cost_rollup.py", "tools/power_budget.py",
              "LICENSE.md", "LICENSE-DESIGN.txt"]
    for rel in source:
        add(f"7-source/{rel}", ROOT / rel)
    return f


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default="NetScope-X1-package.zip")
    a = ap.parse_args(argv)
    files = manifest()
    missing = [str(p.relative_to(ROOT)) for _, p in files if not p.is_file()]
    if missing:
        raise SystemExit("package_x1: missing files, build them first:\n  " + "\n  ".join(missing))
    sums = []
    out = Path(a.out)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr(f"{TOP}/README.md", README)
        for arc, p in files:
            data = p.read_bytes()
            sums.append(f"{hashlib.sha256(data).hexdigest()}  {arc[len(TOP) + 1:]}")
            z.writestr(zipfile.ZipInfo(arc, date_time=(2026, 12, 2, 0, 0, 0)), data, zipfile.ZIP_STORED
                       if p.suffix.lower() in {".mp4", ".gif", ".png"} else zipfile.ZIP_DEFLATED)
        z.writestr(f"{TOP}/CHECKSUMS.sha256", "\n".join(sums) + "\n")
    print(f"wrote {out} ({out.stat().st_size / 1e6:.1f} MB, {len(files) + 2} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
