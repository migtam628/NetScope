#!/usr/bin/env python3
"""Check that the ports the 360 renders and the viewer label are the openings the housing really has.

    python mechanical/check_ports.py                      # X1
    NETSCOPE_VARIANT=x2 python mechanical/check_ports.py  # X2

Uses the same CadQuery shells as the STEP export and probes them with point-in-solid tests:
  * the centre of each labelled opening is empty, from the face inwards (the opening is real);
  * just outside each opening's edge the wall is solid (the opening is no bigger than the label says);
  * the left and right side walls have no openings at all (a dense grid of probes, all solid);
Exit code 1 on any failure, so it can gate a render run.
"""
from __future__ import annotations

import sys
from pathlib import Path

import cadquery as cq

sys.path.insert(0, str(Path(__file__).resolve().parent))
import enclosure as E  # noqa: E402
import render_360 as R3  # noqa: E402


def main() -> int:
    front, rear = E.front_shell().val(), E.rear_shell().val()
    inside = lambda x, y, z: front.isInside(cq.Vector(x, y, z)) or rear.isInside(cq.Vector(x, y, z))
    fails, rows = [], []

    for p in R3.ports():
        s = 1 if p["face"] == "top" else -1
        y_face = s * E.H / 2
        deep = [inside(p["x"], y_face - s * d, p["z"]) for d in (0.5, 2.0, 4.0)]
        edge_x = [inside(p["x"] + sx * (p["w"] / 2 + 1.0), y_face - s * 1.0, p["z"]) for sx in (-1, 1)]
        edge_z = [inside(p["x"], y_face - s * 1.0, p["z"] + sz * (p["h"] / 2 + 1.0)) for sz in (-1, 1)]
        ok = (not any(deep)) and all(edge_x) and all(edge_z)
        rows.append(f"{p['key']:>3}  x={p['x']:+7.2f} z={p['z']:+5.2f}  {p['w']:.1f}x{p['h']:.1f}  empty inside={not any(deep)}  walls beside={all(edge_x) and all(edge_z)}")
        if not ok:
            fails.append(f"port {p['key']}: opening does not match the model")

    # side walls: probe 1.2 mm inside each side face, along the straight part of the wall
    voids = 0
    for sx in (-1, 1):
        x = sx * (E.W / 2 - 1.2)
        y_max, z_max = int(E.H / 2 - 18), int(E.D / 2 - 3)      # 88 and 17 on the X1: the straight part of the wall
        for yi in range(-y_max, y_max + 1, 4):
            for zi in range(-z_max, z_max + 1, 3):
                if not inside(x, float(yi), float(zi)):
                    voids += 1
    n_probes = 2 * len(range(-y_max, y_max + 1, 4)) * len(range(-z_max, z_max + 1, 3))
    rows.append(f"side walls: {voids} void probes of {n_probes} (expect 0)")
    if voids:
        fails.append(f"{voids} void probes on the side walls: there is an opening that is not labelled")

    # end walls: probe the whole width of the top and bottom ends at the heights the ports use.  Any void that is not
    # inside a labelled opening (with a 1 mm margin) is an opening nobody labelled.  On the copper-only X1 this is what
    # proves the old Port C cut-out is gone, not just left out of the list.
    stray = []
    for face in ("top", "bottom"):
        s_ = 1 if face == "top" else -1
        mine = [p for p in R3.ports() if p["face"] == face]
        zs = sorted({round(z, 1) for z in [E.Z_PCB_BOTTOM - 9.8 / 2, E.RJ45_Z, E.USBC_Z, E.VFL_Z, E.SD_Z]})
        for xi in range(int(-E.W / 2 + 12), int(E.W / 2 - 12) + 1, 2):
            for z in zs:
                if inside(float(xi), s_ * (E.H / 2 - 1.0), z):
                    continue
                if not any(abs(xi - p["x"]) <= p["w"] / 2 + 1.0 and abs(z - p["z"]) <= p["h"] / 2 + 1.0 for p in mine):
                    stray.append((face, xi, z))
    rows.append(f"end walls: {len(stray)} void probes outside every labelled opening (expect 0)")
    if stray:
        fails.append(f"{len(stray)} void probes on the end walls outside any labelled opening, e.g. {stray[0]}")
    if not E.HAS_SFP and any(p["key"] == "C" for p in R3.ports()):
        fails.append("Port C is listed but the SFP+ cage is not fitted")

    print("\n".join(rows))
    print("FAIL: " + "; ".join(fails) if fails else "OK: labelled openings match the housing; no side ports; no unlabelled end-wall openings")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
