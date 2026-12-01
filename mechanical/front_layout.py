#!/usr/bin/env python3
"""Write the front-panel layout of the housing as JSON: where the display window, keys, LEDs, power key and
buzzer vent are, in millimetres from the housing centre (x right, y up), straight from enclosure.py.

    python mechanical/front_layout.py                       # X1: mechanical/out/front_layout.json
    NETSCOPE_VARIANT=x2 python mechanical/front_layout.py   # X2: mechanical/out/x2/front_layout.json

The interactive demos draw the front of the device from this file, so a demo cannot drift from the CAD
numbers.  The file is committed; the CI test that reads it needs no CadQuery.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import enclosure as E  # noqa: E402


def layout() -> dict:
    if not E.HAS_DISPLAY:
        return layout_x0()
    dx, dy = E.DPAD_C
    p = E.DPAD_PITCH
    keys = [
        dict(id="up", x=dx, y=dy + p), dict(id="left", x=dx - p, y=dy), dict(id="ok", x=dx, y=dy),
        dict(id="right", x=dx + p, y=dy), dict(id="down", x=dx, y=dy - p),
        dict(id="back", x=E.RIGHT_KEYS[0][0], y=E.RIGHT_KEYS[0][1]),
        dict(id="home", x=E.RIGHT_KEYS[1][0], y=E.RIGHT_KEYS[1][1]),
        dict(id="fn", x=E.RIGHT_KEYS[2][0], y=E.RIGHT_KEYS[2][1]),
    ]
    if E.HAS_VFL:
        keys.append(dict(id="vfl", x=E.EXTRA_KEYS[0][0], y=E.EXTRA_KEYS[0][1]))
    for k in keys:
        k["d"] = E.KEY_D
    win_w, win_h = E.ACTIVE_W + 2 * E.WINDOW_MARGIN, E.ACTIVE_H + 2 * E.WINDOW_MARGIN
    r = lambda v: round(float(v), 3)
    return dict(
        variant=E.NAME, label=E.LABEL,
        housing=dict(w=E.W, h=E.H, d=E.D, corner_r=E.R_PLAN),
        bumper=dict(t=E.BUMPER_T, band=E.BUMPER_Z, z0=E.BUMPER_Z0),
        display=dict(inches=E.DISPLAY_IN, y=r(E.DISPLAY_Y), module=[E.MODULE_W, E.MODULE_H], active=[E.ACTIVE_W, E.ACTIVE_H],
                     window=[r(win_w), r(win_h)], bezel_w=E.BEZEL_W),
        keys=[{k: r(v) if isinstance(v, float) else v for k, v in key.items()} for key in keys],
        leds=[dict(id=i, x=x, y=r(E.LED_Y), d=2.5) for i, x in zip(("pwr", "link", "poe", "res"), (-12, -4, 4, 12))],
        power=dict(x=r(E.POWER_KEY[0]), y=r(E.POWER_KEY[1]), d=7.0),
        vent=dict(x=r(E.VENT_XY[0]), y=r(E.VENT_XY[1]), size=8.0),
        wordmark=dict(y=r(E.LOWER_CY - 29.0)),
        vfl=dict(x=E.VFL_X, d=E.VFL_D) if E.HAS_VFL else None,
    )


def layout_x0() -> dict:
    """The X0 has no display: the front is a label recess, one button inside a 12-segment light ring, four status lights,
    a four-segment battery gauge and a buzzer vent."""
    r = lambda v: round(float(v), 3)
    fb = E.FRONT_BOARD
    return dict(
        variant=E.NAME, label=E.LABEL,
        housing=dict(w=E.W, h=E.H, d=E.D, corner_r=E.R_PLAN),
        bumper=dict(t=E.BUMPER_T, band=E.BUMPER_Z, z0=E.BUMPER_Z0),
        display=None,
        label_recess=dict(x=r(E.LABEL_RECESS_XY[0]), y=r(E.LABEL_RECESS_XY[1]), size=list(E.LABEL_RECESS_SIZE)),
        button=dict(x=r(E.BUTTON_XY[0]), y=r(E.BUTTON_XY[1]), d=E.BUTTON_D),
        ring=dict(x=r(E.BUTTON_XY[0]), y=r(E.BUTTON_XY[1]), r=E.RING_R, segments=12, slot=list(E.RING_SLOT)),
        lights=[dict(id=i, x=r(x), y=r(y), d=E.LIGHT_D) for i, (x, y) in zip(fb["light_ids"], E.LIGHTS_XY)],
        gauge=[dict(id=f"g{n}", x=r(x), y=r(y), size=list(E.GAUGE_SLOT)) for n, (x, y) in enumerate(E.GAUGE_XY, 1)],
        vent=dict(x=r(E.VENT_XY[0]), y=r(E.VENT_XY[1]), size=8.0),
        wordmark=dict(y=r(E.LOWER_CY - 20.0)),
        vfl=dict(x=E.VFL_X, d=E.VFL_D, end="bottom" if E.VFL_SIGN < 0 else "top"),
    )


def main() -> int:
    out = E.OUT / "front_layout.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(layout(), indent=1) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
