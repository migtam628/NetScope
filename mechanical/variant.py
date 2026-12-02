"""Product variants of the housing model, the three models of the line (docs/20-product-line.md):

    X1   copper only, 5 inch display: two RJ45 ports, no SFP+ cage, no VFL.  The affordable model.
    X2   the high-end model: 8 inch display, thinner body, SFP+ fiber port and VFL on top of everything the X1 has.
    X0   no display, used from a phone over Bluetooth; the X2's ports in a smaller body ("X2 lite").

    NETSCOPE_VARIANT=x2 python mechanical/enclosure.py     # default is x1

Everything in mechanical/ reads its numbers through enclosure.py, which reads them from here, so one set of
scripts builds any of the three.  The housing, boards and cells of the X1 are the earlier SFP+ reference design's;
what changed is that the SFP+ cage (J32) and its 10 Gb controller (U70) are not fitted, so the top end has no
Port C opening.  The board outline is the same: removing the cage does not shrink the board, a smaller copper-only
board would be a new layout (docs/20).

X2 STATUS: a mechanical concept derived from the X1 and one maker's drawing.  The electronics are the X1's:
same two boards, same parts, same ports.  What the X2 forces on them is listed in docs/16-netscope-x2.md and
in `X2_OPEN` below; none of it has been designed.
"""
from __future__ import annotations

import os

NAME = os.environ.get("NETSCOPE_VARIANT", "x1").strip().lower()

# ---- X1 (copper only): 5 inch Raspberry Pi Touch Display 2, three 21700 cells --------------------------------
X1 = dict(
    name="x1", label="NetScope X1",
    W=108.0, H=212.0, D=40.0, Z_SPLIT=6.0,
    display_in=5, active=(62.1, 110.4), module=(90.0, 143.5, 8.0),     # module: retailer figures, TBC
    battery="21700", battery_text="Battery door (3 x 21700)",
    door=(74.0, 80.0, -56.0), rib_dx=8.5,
    bumper=(30.0, -4.0),                          # band height, centre Z
    sw_h=9.5, case_screw_l=25.0,
    part_height={}, extra_parts=[], vfl=False,
    unfit={"main": ["U70", "J32"]},                 # copper only: no 10 Gb controller, no SFP+ cage, so no Port C opening
)

# ---- X2 (high-end, everything): 8 inch Waveshare 8-DSI-TOUCH-A (800 x 1280, DSI, 10-point touch), flat pouch pack, 31 mm deep ----
# Display figures are from the maker's drawing (8-DSI-LCD-A-Size-20251025.pdf): cover glass 119.00 x 194.00 mm,
# visible area 108.24 x 172.82 mm, 7.40 mm from the front of the glass to the back of the body, 11.60 mm with the
# four rear posts (4.2 mm; the posts themselves are not modelled).  Thin borders (5.4 mm at the sides) are why this
# panel gives a much bigger screen in about the same width as a 7 inch Raspberry Pi panel would need.
# H is 263 so that the LED row clears the module (194 mm tall) the way it does on the other sizes; D is 31 because
# the module body is 7.4 mm and the jack stack was only 0.3 mm inside 30 mm with a 6.4 mm module.
X2 = dict(
    name="x2", label="NetScope X2",
    W=138.5, H=263.0, D=31.0, Z_SPLIT=2.6,
    display_in=8, active=(108.24, 172.82), module=(119.0, 194.0, 7.4),
    battery="pouch", battery_text="Battery door (2 pouch cells)",
    pack=dict(n=2, w=44.0, l=94.0, t=9.5, gap=2.0),           # envelope only: no cell chosen
    door=(98.0, 100.0, -19.0), rib_dx=7.0,
    bumper=(23.0, -2.5),
    sw_h=7.5, case_screw_l=16.0,
    # X1 parts that do not fit 15 mm behind the boards.  R20 (six TO-220 load resistors standing on a fin, 19 mm)
    # is given a 13 mm envelope as a placeholder; whether a pulse-rated bank fits in that height is not established.
    # SW1 (key switches) is given a 7.5 mm body: a lower variant of the same switch family is assumed.
    part_height={"R20": 13.0, "SW1": 7.5},
    extra_parts=[("lower", ["SW1", "F", 39.0, -16.0, 6.2, 6.2, 7.5])],   # the dedicated VFL key
    vfl=True,
)

X2_OPEN = [
    "Battery: the 21700 cells (21.6 mm) cannot go in a 31 mm body; a flat pouch pack is modelled instead. "
    "No cell chosen, capacity and runtime not calculated. The power budget (docs/06) assumes the 5 inch display's estimated 1.0 W; no current figure was found for the 8 inch panel (the maker's page gives none), so it is not redone.",
    "R20, the PoE load resistor bank: 19 mm tall on the X1, 13 mm envelope assumed here. Not designed.",
    "Key switches: 9.5 mm on the X1, 7.5 mm assumed (a lower switch of the same family).",
    "VFL: a visible-laser output on the top end. Module, class, driver, arming and emission indicator are not designed; "
    "laser safety classification and labelling still have to be done.",
    "Display: a different maker and driver from the X1 (Waveshare, not Raspberry Pi), 800 x 1280 instead of 720 x 1280: the DSI connector and cable, "
    "lane count, 5 V supply and backlight current, touch IC (GT9271 on I2C) and the CM5 display overlay are not designed or checked, "
    "and the touch UI has only been reflowed in screenshots. The four 4.2 mm rear posts are not modelled.",
]

# ---- X0: no display, driven from a phone over Bluetooth LE ---------------------------------------------------
# REV B.  The main board is the X1's 88 x 88 mm board, with J1 and J2 (the display connectors) not fitted.  The X1's
# keypad board is replaced by a small button board, 80 x 50 mm: one button with a 12-segment light ring around it,
# four status lights (Bluetooth, link, PoE, VFL), a four-segment battery gauge, the buzzer, USB-C and the two
# flat-flex connectors.  That board is NOT designed: its parts are envelopes, its flat-flex pin counts are the X1's.
# Battery: two 21700 cells (1S2P, about 36 Wh by docs/06's method) lie across the width behind that board, axis along
# X, inside a door in the back.  They are the same cells the X1 uses; the pack, holder, tabs and harness are not designed.
#   H 158 = 9 (top wall and the jacks' overhang) + 88 (main board) + 6 (gap) + 50 (button board) + 5.
#   D 34: front wall 2.5 + 4.0 over the boards + board 1.6 + 0.6 + cell 21.6 + 0.6 + door 2.5 = 33.4 against 34.
#   The extra depth over rev A (30) is what two round cells need.  It also lets R20 keep its real 19 mm height
#   (2.5 + 4.0 + 1.6 + 0.6 + 19 + 0.6 + 2.5 = 30.8).
# The VFL stays on the bottom end beside USB-C (x = 30); its 30 mm tube passes beside the cells, 2 mm from their end.
# Three board screws hold the button board: above the cells there is no room for a fourth.
def _x0_front_board() -> dict:
    """The button board's outline and part envelopes, with the front-panel openings that follow them (board coordinates, mm)."""
    import math
    button, ring_r = (-14.0, 0.0), 11.5
    lights = [(x, 15.0) for x in (8.0, 16.0, 24.0, 32.0)]
    gauge = [(x, 5.0) for x in (8.0, 16.0, 24.0, 32.0)]
    buzzer = (25.0, -12.0)
    place = [["SW2", "F", button[0], button[1], 6.2, 6.2, 3.5]]
    for k in range(12):                                            # the ring: 12 light segments around the button
        a = math.radians(30.0 * k)
        place.append(["LED2", "F", round(button[0] + ring_r * math.cos(a), 3), round(button[1] + ring_r * math.sin(a), 3), 1.6, 0.8, 0.6])
    place += [["LED1", "F", x, y, 1.6, 0.8, 0.6] for x, y in lights]
    place += [["LED3", "F", x, y, 1.6, 0.8, 0.6] for x, y in gauge]
    place += [["BZ1", "F", buzzer[0], buzzer[1], 9.0, 9.0, 3.0],
              ["J50", "F", -28.0, 21.0, 21.2, 8.0, 2.0, "extra", "over"],      # flat-flex to the main board, 4 mm below the top edge as on the X1
              ["J51", "F", 24.5, 21.0, 16.2, 8.0, 2.0, "extra", "over"],
              ["J20", "B", 0.0, -21.3, 9.0, 7.4, 3.3, "over"],                  # USB-C, 3.7 mm from the bottom edge as on the X1
              ["D30", "B", 0.0, -14.5, 1.7, 1.7, 0.6],
              ["H5", "F", -34.0, -22.0, 0, 0, 0, "hole"], ["H6", "F", 20.0, -22.0, 0, 0, 0, "hole"],
              ["H7", "F", 36.0, 19.0, 0, 0, 0, "hole"]]
    return dict(title="Button and light board: 80 x 50 mm", size=[80, 50], place=place,
                button=button, ring_r=ring_r, lights=lights, gauge=gauge, buzzer=buzzer,
                light_ids=["bt", "link", "poe", "vfl"])


X0 = dict(
    name="x0", label="NetScope X0",
    W=108.0, H=158.0, D=34.0, Z_SPLIT=9.5,
    display_in=0, active=(0.0, 0.0), module=(0.0, 0.0, 0.0), front_gap=4.0,
    battery="21700", battery_text="Battery door (2 x 21700)",
    cyl=dict(n=2, gap=0.6, cx=-12.0),                      # two 21700 cells, axis along X, side by side in Y
    door=(73.0, 46.0, -44.0), door_x=-12.0, rib_dx=7.0, rib_xs=[32.0],
    bumper=(24.0, -1.5),
    sw_h=3.5, case_screw_l=25.0,
    part_height={},                                        # R20 keeps its real 19 mm: the body is deep enough
    extra_parts=[], vfl=True, vfl_end="bottom", vfl_x=30.0,
    lower_off=30.0,                                        # centre of the button board above the bottom end
    front_board=_x0_front_board(),
    unfit={"main": ["J1", "J2"]},
)

X0_OPEN = [
    "Button board: a new 80 x 50 mm board that replaces the X1's keypad board. Not designed: its parts (one tactile switch, 12 ring LEDs, 4 status LEDs, 4 gauge LEDs, buzzer, USB-C, two flat-flex connectors) are envelopes, "
    "the flat-flex pin counts are the X1's (not reduced), and the light drivers, the ring's colour handling and the power-button circuit are not drawn.",
    "Battery: two 21700 cells (1S2P) lie across the width, axis along X. The cells are real, the pack is not: holder, tabs, protection, fuel gauge, harness to BT1 and the door latch are not designed. "
    "Runtime is calculated with docs/06's method, not measured.",
    "Light ring, status lights and gauge: positions and openings are modelled; the light guides are envelopes. What each pattern means is set out in docs/19, but no firmware drives it and no light was ever lit.",
    "Button: one tactile switch (3.5 mm assumed) with a cap, doing press, double press and holds of 3, 6 and 15 s. Water and dust sealing of the cap are not designed. The 6 s pairing hold replaces the earlier Test-key hold in docs/17.",
    "Bluetooth: which chip carries the always-on radio (a separate microcontroller, or the CM5's own Bluetooth) is not chosen. The unit powers off by holding the button, so it can only be woken by the button or by USB power.",
    "Button board mounting: three M2.5 screws, because the cells take the fourth corner. Rigid enough with two flat-flex cables attached is not checked.",
    "R20, the PoE load resistor bank, keeps its real 19 mm height; it fits in this depth on paper (3.2 mm spare). The part itself is not designed.",
    "VFL: bottom end, beside the USB-C port. A visible-laser output: module, class, driver, arming and emission indicator are not designed; laser safety classification and labelling still have to be done. "
    "It is armed from the phone and needs a press on the button to confirm; any press stops it. That rule is a proposal, not a safety analysis.",
    "Flat-flex between the two boards (the 22.5 mm sideways jog, and the turn from the back of the main board to the front of the button board) is not modelled and not designed. "
    "The cells reach 1.9 mm into the 6 mm gap between the boards, which leaves less room for it than on the X1.",
]

SPECS = {"x1": X1, "x2": X2, "x0": X0}
if NAME not in SPECS:
    raise SystemExit(f"NETSCOPE_VARIANT must be one of {sorted(SPECS)}, not {NAME!r}")
SPEC = SPECS[NAME]
