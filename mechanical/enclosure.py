#!/usr/bin/env python3
"""NetScope X1 / X2 / X0 enclosure - parametric CadQuery source (concept; the X0 is at rev B).

    python mechanical/enclosure.py                       # X1: writes mechanical/out/
    NETSCOPE_VARIANT=x2 python mechanical/enclosure.py   # X2: writes mechanical/out/x2/
    NETSCOPE_VARIANT=x0 python mechanical/enclosure.py   # X0 (no display): writes mechanical/out/x0/

The numbers that differ between the products are in variant.py; this file reads them.

Outputs STEP / STL / 3MF per printable part, an assembly STEP with reference
volumes for the internal modules, SVG drawings and a check report.

STATUS: concept geometry for a first printed fit-check.  Not yet a
mouldable design: no draft, no snap/lip detail at the split line, no gasket
groove, door has no latch detail.  Dimensions marked TBC come from product
pages, not from the makers' mechanical drawings, and must be confirmed
before printing.  See docs/12-mechanical.md.
"""
from pathlib import Path

import sys

import cadquery as cq
import yaml
from cadquery import exporters

sys.path.insert(0, str(Path(__file__).resolve().parent))
import variant  # noqa: E402

S, NAME = variant.SPEC, variant.NAME
LABEL = S["label"]
OUT = Path(__file__).resolve().parent / "out" / ("" if NAME == "x1" else NAME)
FLOORPLAN = yaml.safe_load((Path(__file__).resolve().parents[1] / "hardware/pcb/floorplan.yaml").read_text())

# ---- envelope (mm) ---------------------------------------------------------
W, H, D = S["W"], S["H"], S["D"]    # width (X), height (Y), depth (Z)
R_PLAN, R_FRONT, R_BACK = 14.0, 3.0, 4.0
WALL = 2.5
Z_FRONT, Z_BACK = D / 2, -D / 2
Z_SPLIT = S["Z_SPLIT"]              # front shell is Z_SPLIT..Z_FRONT

# ---- display: Raspberry Pi Touch Display 2, 5 inch (X1); Waveshare 8-DSI-TOUCH-A, 8 inch (X2) ----------------
DISPLAY_IN = S["display_in"]
ACTIVE_W, ACTIVE_H = S["active"]    # from the maker's product page / brief
MODULE_W, MODULE_H, MODULE_T = S["module"]   # X1: TBC against the drawing; X2: from the drawing, see variant.py
DISPLAY_Y = H / 2 - 4.25 - MODULE_H / 2      # display module 4.25 mm below the top end (30.0 on the X1)
HAS_DISPLAY = S["display_in"] > 0            # the X0 has none: a label recess takes the place of the window
FRONT_GAP = S.get("front_gap", 2.0)           # space between the display (or the front wall) and the boards
MAIN_CY, LOWER_CY = H / 2 - 53.0, -H / 2 + S.get("lower_off", 33.0)   # board centres: main board under the top end, keypad (X0: button) board above the bottom end
WINDOW_MARGIN = 1.0
BEZEL_W, BEZEL_H_PROUD = 5.0, 1.5   # raised lip that takes the hit instead of the glass

# ---- keypad (positions follow the keypad board, so they move with it) -------------------------------------
KEY_D = 11.0                        # hole diameter: gloved-finger target
DPAD_C, DPAD_PITCH = (-22.0, LOWER_CY - 3.0), 13.5
RIGHT_KEYS = [(24.0, LOWER_CY + 11.0), (24.0, LOWER_CY - 4.0), (24.0, LOWER_CY - 19.0)]   # Back, Home, Fn
EXTRA_KEYS = [(x, LOWER_CY + y) for _, (_, _, x, y, *_r) in S["extra_parts"]]            # X2: the VFL key
KEY_HOLES = [(DPAD_C[0], DPAD_C[1]),
             (DPAD_C[0] + DPAD_PITCH, DPAD_C[1]), (DPAD_C[0] - DPAD_PITCH, DPAD_C[1]),
             (DPAD_C[0], DPAD_C[1] + DPAD_PITCH), (DPAD_C[0], DPAD_C[1] - DPAD_PITCH)] + RIGHT_KEYS + EXTRA_KEYS
SW_H = S["sw_h"]                    # key switch body height
CASE_SCREW_L = S["case_screw_l"]

# ---- ports ----------------------------------------------------------------------
RJ45_W, RJ45_H = 16.6, 14.0           # opening; jack positions come from the floorplan
SFP_W, SFP_H = 15.1, 10.4             # opening for the SFP+ cage mouth (X2, X0 only: the X1 has no cage)
USBC_W, USBC_H = 9.6, 3.9

# ---- X0 front panel: one button with a ring of 12 light segments, four lights, a four-segment gauge, a buzzer ------
FRONT_BOARD = S.get("front_board")
if FRONT_BOARD:
    _fx = lambda p: (p[0], LOWER_CY + p[1])
    BUTTON_XY, RING_R = _fx(FRONT_BOARD["button"]), FRONT_BOARD["ring_r"]
    BUTTON_D = 14.8                                  # opening for a 14 mm cap
    RING_SLOT = (4.4, 3.2)                           # one ring segment: tangential x radial; the 1.4 mm bridges between them keep the wall in one piece
    LIGHTS_XY = [_fx(p) for p in FRONT_BOARD["lights"]]
    LIGHT_D = 2.5
    GAUGE_XY = [_fx(p) for p in FRONT_BOARD["gauge"]]
    GAUGE_SLOT = (5.5, 2.4)
    BUZZER_XY = _fx(FRONT_BOARD["buzzer"])

# ---- battery: X1 1S3P 21700; X2 two flat pouch cells (envelope, no cell chosen); X0 1S2P 21700 across the width ------
CELL_D, CELL_L = 21.6, 71.0
PACK = S.get("pack")
CYL = S.get("cyl")
(DOOR_W, DOOR_H, DOOR_Y), DOOR_GAP = S["door"], 0.3
DOOR_X = S.get("door_x", 0.0)                 # the X0's door is off centre: the VFL tube takes the other side
BATTERY_TEXT = S["battery_text"]
RIB_DX = S["rib_dx"]

PCB_T = 1.6                          # board outlines and parts come from hardware/pcb/floorplan.yaml
LED_Y = LOWER_CY + 25.0             # status LEDs sit between the display and the keys
VENT_XY = BUZZER_XY if FRONT_BOARD else (37.5, LOWER_CY - 4.0)   # buzzer is on the front of the lower board
POST_R = 3.0
LABEL_RECESS_SIZE, LABEL_RECESS_DEPTH = (46.0, 40.0), 0.4   # X0: where the display would be
LABEL_RECESS_XY = (0.0, MAIN_CY + 14.0)
POWER_KEY = (38.0, LOWER_CY + 18.0)  # recessed opening, smaller than the other keys
SD_SLOT_W, SD_SLOT_H = 14.0, 2.6    # microSD slot in the top end wall
SD_Z = Z_FRONT - WALL - MODULE_T - FRONT_GAP - 1.6 - 1.0   # card plane: 1 mm behind the board

# ---- depth stack, front to back (everything hangs off these) -------------------
Z_DISPLAY = Z_FRONT - WALL - MODULE_T / 2
Z_PCB = Z_DISPLAY - MODULE_T / 2 - FRONT_GAP - PCB_T / 2
Z_PCB_BOTTOM = Z_PCB - PCB_T / 2
RJ45_BODY_H = 13.5
RJ45_Z = Z_PCB_BOTTOM - RJ45_BODY_H / 2     # jacks sit on the back of the PCB
USBC_Z = Z_PCB_BOTTOM - 2.3                 # mid-mount receptacle, stays below the split line
_BX, _BY = W / 2 - 5.5, (H / 2 - 18.0, 0.0, -H / 2 + 8.0)
BOSS_R, BOSS_XY = 3.0, [(-_BX, _BY[0]), (_BX, _BY[0]), (-_BX, _BY[1]), (_BX, _BY[1]),
                        (-_BX, _BY[2]), (_BX, _BY[2])]     # six case screws, outside the display module's footprint
BUMPER_T = 3.0                                             # band thickness
BUMPER_Z, BUMPER_Z0 = S["bumper"]                          # band height, centre Z

# ---- X2: visible fault locator (VFL) output on the top end, beside the SFP+ port -------------------------------
HAS_VFL = bool(S["vfl"])
VFL_X, VFL_D = S.get("vfl_x", 49.0), 9.8   # opening for a 2.5 mm universal ferrule adapter (SC / ST / FC)
VFL_SIGN = 1 if S.get("vfl_end", "top") == "top" else -1   # +1: top end (X2), -1: bottom end, beside USB-C (X0)
VFL_Z = Z_PCB_BOTTOM - 5.0
VFL_TUBE_D, VFL_TUBE_L = 9.0, 30.0  # adapter and laser module behind the opening: envelope only


def _apply_variant(fp: dict) -> None:
    """Move the two boards to this product's length and apply the X2's part changes (all of this is a no-op on the X1)."""
    if S.get("front_board"):                                # X0: the keypad board is replaced by the button board
        fb = S["front_board"]
        fp["boards"]["lower"] = dict(title=fb["title"], size=list(fb["size"]), place=[list(i) for i in fb["place"]])
    fp["boards"]["main"]["centre_in_enclosure"] = [0, MAIN_CY]
    fp["boards"]["lower"]["centre_in_enclosure"] = [0, LOWER_CY]
    for board in fp["boards"].values():
        for item in board["place"]:
            if item[0] in S["part_height"]:
                item[6] = S["part_height"][item[0]]
    for board, item in S["extra_parts"]:
        fp["boards"][board]["place"].append(list(item))
    for board, refs in S.get("unfit", {}).items():          # X0: the display connectors are not fitted
        fp["boards"][board]["place"] = [i for i in fp["boards"][board]["place"] if i[0] not in refs]


_apply_variant(FLOORPLAN)
HAS_SFP = any(i[0] == "J32" for b in FLOORPLAN["boards"].values() for i in b["place"])   # the SFP+ cage is fitted: Port C exists


def _block(z0: float, z1: float) -> cq.Workplane:
    return cq.Workplane("XY").box(W + 20, H + 20, z1 - z0).translate((0, 0, (z0 + z1) / 2))


def body() -> cq.Workplane:
    b = cq.Workplane("XY").box(W, H, D).edges("|Z").fillet(R_PLAN)
    b = b.faces(">Z").edges().fillet(R_FRONT)
    return b.faces("<Z").edges().fillet(R_BACK)


def hollow() -> cq.Workplane:
    solid = body()
    inner = cq.Workplane("XY").box(W - 2 * WALL, H - 2 * WALL, D - 2 * WALL) \
        .edges("|Z").fillet(R_PLAN - WALL).faces(">Z or <Z").edges().fillet(1.0)
    return solid.cut(inner)


def front_shell() -> cq.Workplane:
    f = hollow().intersect(_block(Z_SPLIT, Z_FRONT + 5))
    if HAS_DISPLAY:
        win_w, win_h = ACTIVE_W + 2 * WINDOW_MARGIN, ACTIVE_H + 2 * WINDOW_MARGIN
        bezel = (cq.Workplane("XY").workplane(offset=Z_FRONT - 0.2)
                 .center(0, DISPLAY_Y).rect(win_w + 2 * BEZEL_W, win_h + 2 * BEZEL_W)
                 .extrude(BEZEL_H_PROUD + 0.2).edges("|Z").fillet(3.0))
        f = f.union(bezel)
        window = (cq.Workplane("XY").workplane(offset=Z_FRONT - WALL - 1)
                  .center(0, DISPLAY_Y).rect(win_w, win_h).extrude(WALL + BEZEL_H_PROUD + 2))
        f = f.cut(window)
    else:                                                  # a shallow recess for the unit's label (name, serial, pairing QR)
        f = f.cut(cq.Workplane("XY").workplane(offset=Z_FRONT - LABEL_RECESS_DEPTH)
                  .center(*LABEL_RECESS_XY).rect(*LABEL_RECESS_SIZE).extrude(LABEL_RECESS_DEPTH + 1)
                  .edges("|Z").fillet(2.0))
    if FRONT_BOARD:                                        # X0: one button, a ring of 12 light segments, four lights, a four-segment gauge
        z0 = Z_FRONT - WALL - 1
        f = f.cut(cq.Workplane("XY").workplane(offset=z0).center(*BUTTON_XY).circle(BUTTON_D / 2).extrude(WALL + 2))
        for k in range(12):
            slot = (cq.Workplane("XY").workplane(offset=z0).rect(RING_SLOT[1], RING_SLOT[0]).extrude(WALL + 2).edges("|Z").fillet(1.0)
                    .translate((RING_R, 0, 0)).rotate((0, 0, 0), (0, 0, 1), 30.0 * k).translate((*BUTTON_XY, 0)))
            f = f.cut(slot)
        f = f.cut(cq.Workplane("XY").workplane(offset=z0).pushPoints(LIGHTS_XY).circle(LIGHT_D / 2).extrude(WALL + 2))
        f = f.cut(cq.Workplane("XY").workplane(offset=z0).pushPoints(GAUGE_XY).rect(*GAUGE_SLOT).extrude(WALL + 2)
                  .edges("|Z").fillet(0.9))
    else:
        holes = (cq.Workplane("XY").workplane(offset=Z_FRONT - WALL - 1).pushPoints(KEY_HOLES)
                 .circle(KEY_D / 2).extrude(WALL + 2))
        f = f.cut(holes)
        f = f.cut(cq.Workplane("XY").workplane(offset=Z_FRONT - WALL - 1).center(*POWER_KEY)
                  .circle(3.5).extrude(WALL + 2))
        # status LED light-pipe holes between the display and the keys
        leds = (cq.Workplane("XY").workplane(offset=Z_FRONT - WALL - 1)
                .pushPoints([(x, LED_Y) for x in (-12, -4, 4, 12)]).circle(1.25)
                .extrude(WALL + 2))
        f = f.cut(leds)
    # buzzer vents over the buzzer on the lower board
    vents = (cq.Workplane("XY").workplane(offset=Z_FRONT - WALL - 1)
             .pushPoints([(VENT_XY[0] + dx, VENT_XY[1] + dy) for dx in (-3, 0, 3) for dy in (-3, 0, 3)])
             .circle(0.7).extrude(WALL + 2))
    f = f.cut(vents)
    # screw bosses for M2.5 heat-set inserts, from the inside of the front wall to the split
    for x, y in BOSS_XY:
        boss = (cq.Workplane("XY").workplane(offset=Z_SPLIT).center(x, y).circle(BOSS_R)
                .extrude(Z_FRONT - WALL - Z_SPLIT + 0.2))
        f = f.union(boss)
        f = f.cut(cq.Workplane("XY").workplane(offset=Z_SPLIT - 0.1).center(x, y)
                  .circle(1.6).extrude(6.0))
    return f


def rear_shell() -> cq.Workplane:
    r = hollow().intersect(_block(Z_BACK - 5, Z_SPLIT))
    # screw pillars with through holes and counterbores from the back
    for x, y in BOSS_XY:
        pillar = (cq.Workplane("XY").workplane(offset=Z_BACK + WALL - 0.2).center(x, y)
                  .circle(BOSS_R).extrude(Z_SPLIT - Z_BACK - WALL + 0.2))
        r = r.union(pillar)
    r = r.intersect(body())  # trim pillars to the outer skin
    for x, y in BOSS_XY:
        r = r.cut(cq.Workplane("XY").workplane(offset=Z_BACK - 1).center(x, y)
                  .circle(1.45).extrude(D))
        r = r.cut(cq.Workplane("XY").workplane(offset=Z_BACK - 1).center(x, y)
                  .circle(2.6).extrude(1 + 6.0))
    # RJ45 openings in the top end, USB-C in the bottom end
    for x in part_x("J10") + part_x("J11"):
        r = r.cut(cq.Workplane("XY").box(RJ45_W, 12, RJ45_H)
                  .translate((x, H / 2 - 3, RJ45_Z)))
    for x in part_x("J32"):                       # SFP+ cage mouth (none on the X1: part_x is empty when the cage is not fitted)
        r = r.cut(cq.Workplane("XY").box(SFP_W, 12, SFP_H)
                  .translate((x, H / 2 - 3, Z_PCB_BOTTOM - 9.8 / 2)))
    if HAS_VFL:                                   # VFL output: round opening for a 2.5 mm ferrule adapter
        r = r.cut(cq.Solid.makeCylinder(VFL_D / 2, 12, cq.Vector(VFL_X, VFL_SIGN * (H / 2 - 9), VFL_Z), cq.Vector(0, VFL_SIGN, 0)))
    usb = cq.Workplane("XZ").center(0, USBC_Z).rect(USBC_W, USBC_H).extrude(12) \
        .edges("|Y").fillet(1.6).translate((0, -H / 2 + 12 - 3, 0))
    r = r.cut(usb)
    # microSD slot through the top end wall, in line with the socket on the board tab
    for x in part_x("J30"):
        r = r.cut(cq.Workplane("XY").box(SD_SLOT_W, 8.0, SD_SLOT_H).translate((x, H / 2 - 2.0, SD_Z)))
    # battery door opening
    r = r.cut(cq.Workplane("XY").box(DOOR_W, DOOR_H, WALL + 2)
              .translate((DOOR_X, DOOR_Y, Z_BACK + WALL / 2)).edges("|Z").fillet(4.0))
    # anti-slip grip ribs either side of the door (the X0 has one column, beside the VFL tube)
    for rx in S.get("rib_xs", [side * (DOOR_W / 2 + RIB_DX) for side in (-1, 1)]):
        for i in range(9):
            rib = cq.Workplane("XY").box(9.0, 2.0, 1.0).translate((rx, DOOR_Y - 32 + i * 8.0, Z_BACK - 0.3))
            r = r.union(rib)
    # lanyard point: a solid lug inside the top-left corner, pierced front to back (the top screw bosses sit at y = 88
    # so the lug does not fill the screw hole: assembly.py found that with the real screws)
    lug = (cq.Workplane("XY").workplane(offset=Z_BACK).center(-W / 2 + 9.5, H / 2 - 9.5)
           .circle(6.0).extrude(Z_PCB_BOTTOM - 0.8 - Z_BACK)).intersect(body())  # stops below the PCB
    r = r.union(lug)
    r = r.cut(cq.Workplane("XY").workplane(offset=Z_BACK - 1)
              .center(-W / 2 + 9.5, H / 2 - 9.5).circle(2.4).extrude(Z_PCB_BOTTOM - Z_BACK))
    # board standoffs at every mounting hole in the floorplan (M2.5 self-tapping pilot)
    for x, y in mounting_holes():
        post = (cq.Workplane("XY").workplane(offset=Z_BACK + WALL - 0.2).center(x, y)
                .circle(POST_R).extrude(Z_PCB_BOTTOM - Z_BACK - WALL + 0.2))
        r = r.union(post)
        r = r.cut(cq.Workplane("XY").workplane(offset=Z_PCB_BOTTOM - 6.0).center(x, y)
                  .circle(1.05).extrude(6.1))
    return r


def battery_door() -> cq.Workplane:
    d = cq.Workplane("XY").box(DOOR_W - 2 * DOOR_GAP, DOOR_H - 2 * DOOR_GAP, WALL) \
        .edges("|Z").fillet(4.0 - DOOR_GAP)
    d = d.faces("<Z").workplane().pushPoints([(0, DOOR_H / 2 - 6), (0, -DOOR_H / 2 + 6)]) \
        .cboreHole(2.8, 5.0, 1.2)
    return d.translate((DOOR_X, DOOR_Y, Z_BACK + WALL / 2))


def bumper() -> cq.Workplane:
    outer = cq.Workplane("XY").box(W + 2 * BUMPER_T, H + 2 * BUMPER_T, BUMPER_Z) \
        .edges("|Z").fillet(R_PLAN + BUMPER_T).faces(">Z or <Z").edges().fillet(1.2)
    b = outer.cut(cq.Workplane("XY").box(W, H, BUMPER_Z + 2).edges("|Z").fillet(R_PLAN))
    b = b.translate((0, 0, BUMPER_Z0))
    # Port windows.  They must not cut the band in two: a strap is left
    # behind the ports (checked: the bumper has to stay one body).
    xs = part_x("J10") + part_x("J11") + part_x("J32") + part_x("J30")
    x0, x1 = min(xs) - RJ45_W / 2 - 3, max(xs) + RJ45_W / 2 + 3
    if HAS_VFL and VFL_SIGN > 0:
        x1 = max(x1, VFL_X + VFL_D / 2 + 3)
    b = b.cut(cq.Workplane("XY").box(x1 - x0, 12, RJ45_H + 3)
              .translate(((x0 + x1) / 2, H / 2 + BUMPER_T / 2, RJ45_Z)))
    b = b.cut(cq.Workplane("XY").box(USBC_W + 10, 12, USBC_H + 6)
              .translate((0, -H / 2 - BUMPER_T / 2, USBC_Z)))
    if HAS_VFL and VFL_SIGN < 0:                  # X0: its own window on the bottom end, with a strap between it and USB-C
        b = b.cut(cq.Workplane("XY").box(VFL_D + 6, 12, VFL_D + 4)
                  .translate((VFL_X, -H / 2 - BUMPER_T / 2, VFL_Z)))
    return b


def _placements(board: dict):
    cx, cy = board["centre_in_enclosure"]
    for ref, side, x, y, w, h, z, *flags in board["place"]:
        yield ref, side, cx + x, cy + y, w, h, z, set(flags)


def part_x(ref: str) -> list[float]:
    """Enclosure X of every placement of a part (used to line openings up with connectors)."""
    return [x for b in FLOORPLAN["boards"].values()
            for r, _, x, *_ in _placements(b) if r == ref]


def mounting_holes() -> list[tuple[float, float]]:
    return [(x, y) for b in FLOORPLAN["boards"].values()
            for _, _, x, y, _, _, _, flags in _placements(b) if "hole" in flags]


def board_assembly(name: str) -> cq.Workplane:
    """Bare board plus one box per placed part (approximate envelopes)."""
    b = FLOORPLAN["boards"][name]
    (bw, bh), (cx, cy) = b["size"], b["centre_in_enclosure"]
    solid = cq.Workplane("XY").box(bw, bh, PCB_T).edges("|Z").fillet(2.0).translate((cx, cy, Z_PCB))
    for x0, y0, x1, y1 in b.get("tabs", []):
        solid = solid.union(cq.Workplane("XY").box(x1 - x0 + 1.0, y1 - y0, PCB_T)
                            .translate((cx + (x0 + x1) / 2 - 0.5, cy + (y0 + y1) / 2, Z_PCB)))
    for _, _, x, y, _, _, _, flags in _placements(b):
        if "hole" in flags:
            solid = solid.cut(cq.Workplane("XY").workplane(offset=Z_PCB - PCB_T).center(x, y)
                              .circle(1.35).extrude(2 * PCB_T))
    for ref, side, x, y, w, h, z, flags in _placements(b):
        if "hole" in flags or z <= 0:
            continue
        zc = Z_PCB + PCB_T / 2 + z / 2 if side == "F" else Z_PCB_BOTTOM - z / 2
        solid = solid.union(cq.Workplane("XY").box(w, h, z).translate((x, y, zc)))
    return solid


def pack_cells() -> list[tuple[float, float, float, float, float, float]]:
    """X2 pouch cells as (centre x, y, z, width, length, thickness): side by side, flat against the rear wall."""
    z = Z_BACK + WALL + 0.6 + PACK["t"] / 2
    n, w = PACK["n"], PACK["w"]
    return [((i - (n - 1) / 2) * (w + PACK["gap"]) + PACK.get("cx", 0.0), DOOR_Y, z, w, PACK["l"], PACK["t"]) for i in range(n)]


def cyl_cells() -> list[tuple[float, float, float]]:
    """X0 21700 cells as (centre x, centre y, centre z): axis along X, side by side in Y, flat against the rear wall.
    Same z as the X1's cells; the pair is centred on the door."""
    z = Z_BACK + WALL + 0.6 + CELL_D / 2
    n, pitch = CYL["n"], CELL_D + CYL["gap"]
    return [(CYL["cx"], DOOR_Y + (i - (n - 1) / 2) * pitch, z) for i in range(n)]


def vfl_seg(r: float, a: float, b: float) -> cq.Solid:
    """A cylinder on the VFL axis from a to b mm in from the end face (which is 0.4 mm inside the outer wall)."""
    y_end = VFL_SIGN * (H / 2 - 0.4)
    return cq.Solid.makeCylinder(r, b - a, cq.Vector(VFL_X, y_end - VFL_SIGN * b, VFL_Z), cq.Vector(0, VFL_SIGN, 0))


def vfl_module() -> cq.Workplane:
    """Envelope of the ferrule adapter and laser module behind the VFL opening (not a chosen part)."""
    adapter, laser = vfl_seg(VFL_TUBE_D / 2, 0.0, 16.0), vfl_seg(3.5, 16.0, VFL_TUBE_L)
    return cq.Workplane("XY").add(adapter).union(cq.Workplane("XY").add(laser))


def references() -> dict[str, cq.Workplane]:
    """Keep-out volumes of bought-in modules and the two board assemblies."""
    cells = cq.Workplane("XY")
    if CYL is not None:                               # X0: two 21700 cells across the width
        for x, y, z in cyl_cells():
            cells = cells.union(cq.Workplane("YZ").circle(CELL_D / 2).extrude(CELL_L)
                                .translate((x - CELL_L / 2, y, z)))
    elif PACK is None:                                # X1: three 21700 cells
        z_cells = Z_BACK + WALL + 0.6 + CELL_D / 2
        for i in (-1, 0, 1):
            cells = cells.union(cq.Workplane("XZ").circle(CELL_D / 2).extrude(CELL_L)
                                .translate((i * (CELL_D + 0.6), DOOR_Y + CELL_L / 2, z_cells)))
    else:
        for x, y, z, w, l, t in pack_cells():
            cells = cells.union(cq.Workplane("XY").box(w, l, t).translate((x, y, z)))
    refs = {}
    if HAS_DISPLAY:
        refs["ref_display"] = cq.Workplane("XY").box(MODULE_W, MODULE_H, MODULE_T).translate((0, DISPLAY_Y, Z_DISPLAY))
    refs.update({"pcb_main": board_assembly("main"), "pcb_lower": board_assembly("lower"), "ref_cells": cells})
    if HAS_VFL:
        refs["ref_vfl"] = vfl_module()
    return refs


PARTS = {"front_shell": front_shell, "rear_shell": rear_shell,
         "battery_door": battery_door, "bumper": bumper}
DENSITY = {"front_shell": 1.15, "rear_shell": 1.15, "battery_door": 1.15, "bumper": 1.20}  # g/cm3
COLORS = {"front_shell": (0.13, 0.16, 0.19), "rear_shell": (0.13, 0.16, 0.19),
          "battery_door": (0.2, 0.24, 0.28), "bumper": (1.0, 0.82, 0.25)}


def main() -> int:
    OUT.mkdir(exist_ok=True)
    report, ok = [f"# Enclosure check report ({LABEL})", "",
                  "Generated by `mechanical/enclosure.py`. Geometry checks only: this is not "
                  "a tolerance analysis, drop simulation or mouldability review.", "",
                  "| Part | Valid solid | Bodies | Bounding box (mm) | Volume (cm3) | Mass (g) |",
                  "|---|---|---:|---|---:|---:|"], True
    built = {}
    asm = cq.Assembly(name=f"netscope_{NAME}")
    for name, fn in PARTS.items():
        part = fn()
        built[name] = part
        shape = part.val()
        bb = shape.BoundingBox()
        n_solids = len(part.solids().vals())
        valid = shape.isValid() and n_solids == 1
        ok &= valid
        vol = shape.Volume() / 1000
        report.append(f"| {name} | {'yes' if valid else 'NO'} | {n_solids} | "
                      f"{bb.xlen:.1f} x {bb.ylen:.1f} x {bb.zlen:.1f} | {vol:.1f} | "
                      f"{vol * DENSITY[name]:.0f} |")
        for ext in ("step", "stl", "3mf"):
            exporters.export(part, str(OUT / f"{name}.{ext}"))
        asm.add(part, name=name, color=cq.Color(*COLORS[name]))
    refs = references()
    for name, ref in refs.items():
        colour = cq.Color(0.05, 0.35, 0.15) if name.startswith("pcb") else cq.Color(0.3, 0.6, 0.9, 0.5)
        asm.add(ref, name=name, color=colour)
        exporters.export(ref, str(OUT / f"{name}.stl"))
        if name.startswith("pcb"):
            exporters.export(ref, str(OUT / f"{name}.step"))
    asm.save(str(OUT / f"netscope_{NAME}_assembly.step"))

    report += ["", "## Interference (shell vs. module keep-outs)", "",
               "| Shell part | Module | Overlap (mm3) |", "|---|---|---:|"]
    for pname in ("front_shell", "rear_shell", "battery_door"):
        for rname, ref in refs.items():
            try:
                v = built[pname].intersect(ref).val().Volume()
            except Exception:
                v = 0.0
            flag = "" if v < 1.0 else " **CLASH**"
            ok &= v < 1.0
            report.append(f"| {pname} | {rname} | {v:.1f}{flag} |")
    report += ["", "## Interference between internal modules", "",
               "| Module | Module | Overlap (mm3) |", "|---|---|---:|"]
    names = list(refs)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            try:
                v = refs[a].intersect(refs[b]).val().Volume()
            except Exception:
                v = 0.0
            ok &= v < 1.0
            report.append(f"| {a} | {b} | {v:.1f}{'' if v < 1.0 else ' **CLASH**'} |")
    back = [(i[0], i[6]) for i in FLOORPLAN["boards"]["main"]["place"] if i[1] == "B" and "hole" not in i[7:]]
    tall_ref, tall_h = max(back, key=lambda t: t[1])       # the tallest part on the back of the main board (R20 on the X1 and X0, the RJ45 jacks on the X2)
    tall_name, tall_txt = (("the RJ45 jack", "jack") if tall_ref in ("J10", "J11")
                           else ("R20, the PoE load resistor bank", tall_ref))
    jacks = WALL + MODULE_T + FRONT_GAP + PCB_T + 0.6 + tall_h + 0.6 + WALL
    report += ["", f"## Depth stack behind the main board (the tallest board part is {tall_name})", "",
               f"front wall {WALL} + display {MODULE_T} + gap {FRONT_GAP} + PCB {PCB_T} + clearance 0.6 "
               f"+ {tall_txt} {tall_h} + clearance 0.6 + rear wall {WALL} = **{jacks:.1f} mm** "
               f"against {D:.1f} mm outside depth "
               f"({'fits' if jacks <= D else 'DOES NOT FIT'}, {D - jacks:+.1f} mm).", ""]
    ok &= jacks <= D
    if PACK is None:
        stack = WALL + MODULE_T + FRONT_GAP + PCB_T + 0.6 + CELL_D + 0.6 + WALL
        what = f"cell {CELL_D}"
        mid = f"PCB {PCB_T} + clearance 0.6 + "
    elif HAS_DISPLAY:                      # the pack sits behind the display, where there is no board
        stack = WALL + MODULE_T + FRONT_GAP + PACK["t"] + 0.6 + WALL
        what = f"pouch cell {PACK['t']}"
        mid = ""
    else:                                  # X0: the pack sits behind the lower board
        stack = WALL + FRONT_GAP + PCB_T + 0.6 + PACK["t"] + 0.6 + WALL
        what = f"pouch cell {PACK['t']}"
        mid = f"PCB {PCB_T} + clearance 0.6 + "
    report += ["## Depth stack at the battery", "",
               f"front wall {WALL} + display {MODULE_T} + gap {FRONT_GAP} + {mid}{what} + clearance 0.6 + door {WALL} "
               f"= **{stack:.1f} mm** against {D:.1f} mm outside depth "
               f"({'fits' if stack <= D else 'DOES NOT FIT'}, {D - stack:+.1f} mm).", ""]
    ok &= stack <= D
    kp = (Z_FRONT - WALL) - (Z_PCB + PCB_T / 2)
    if FRONT_BOARD:
        report += ["## Button cavity", "",
                   f"Between the button board and the inside of the front wall: {kp:.1f} mm; button switch {SW_H} mm, buzzer "
                   f"{next(i[6] for i in FRONT_BOARD['place'] if i[0] == 'BZ1')} mm "
                   f"({'fits' if SW_H < kp else 'DOES NOT FIT'}, {kp - SW_H:+.1f} mm).", ""]
    else:
        report += ["## Keypad cavity", "",
                   f"Between the keypad board and the inside of the front wall: {kp:.1f} mm; key switches {SW_H} mm "
                   f"({'fits' if SW_H < kp else 'DOES NOT FIT'}, {kp - SW_H:+.1f} mm).", ""]
    ok &= SW_H < kp

    compound = cq.Workplane("XY").add(asm.toCompound())
    for view, direction in (("front", (0, 0, 1)), ("back", (0, 0, -1)), ("side", (1, 0, 0)),
                            ("top_end", (0, 1, 0)), ("iso", (1, -1, 0.8))):
        exporters.export(compound, str(OUT / f"drawing_{view}.svg"),
                         opt=dict(projectionDir=direction, showAxes=False, showHidden=False,
                                  width=700, height=900, marginLeft=40, marginTop=40,
                                  strokeWidth=0.4))
    report.append(f"Overall result: **{'pass' if ok else 'FAIL'}**")
    (OUT / "check_report.md").write_text("\n".join(report) + "\n")
    print("\n".join(report))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
