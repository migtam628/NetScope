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

    print("\n".join(rows))
    print("FAIL: " + "; ".join(fails) if fails else "OK: labelled openings match the housing; no side ports")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
