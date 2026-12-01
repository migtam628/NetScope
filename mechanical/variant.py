"""Product variants of the housing model: the X1 (rev A concept), the X2 (8 inch display, thinner body, VFL) and the X0 (no display).

    NETSCOPE_VARIANT=x2 python mechanical/enclosure.py     # default is x1

Everything in mechanical/ reads its numbers through enclosure.py, which reads them from here, so one set of
scripts builds either product.  The X1 numbers are the ones the X1 model has always used; changing nothing
here for "x1" must leave every X1 part identical (the X1 outputs in out/ are committed).

X2 STATUS: a mechanical concept derived from the X1 and one maker's drawing.  The electronics are the X1's:
same two boards, same parts, same ports.  What the X2 forces on them is listed in docs/16-netscope-x2.md and
in `X2_OPEN` below; none of it has been designed.
"""
from __future__ import annotations

import os

NAME = os.environ.get("NETSCOPE_VARIANT", "x1").strip().lower()

# ---- X1: 5 inch Raspberry Pi Touch Display 2, three 21700 cells --------------------------------------------
X1 = dict(
    name="x1", label="NetScope X1",
    W=108.0, H=212.0, D=40.0, Z_SPLIT=6.0,
    display_in=5, active=(62.1, 110.4), module=(90.0, 143.5, 8.0),     # module: retailer figures, TBC
    battery="21700", battery_text="Battery door (3 x 21700)",
    door=(74.0, 80.0, -56.0), rib_dx=8.5,
    bumper=(30.0, -4.0),                          # band height, centre Z
    sw_h=9.5, case_screw_l=25.0,
    part_height={}, extra_parts=[], vfl=False,
)

# ---- X2: 8 inch Waveshare 8-DSI-TOUCH-A (800 x 1280, DSI, 10-point touch), flat pouch pack, 31 mm deep ----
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
# The same two boards as the X1 and X2, end to end with a 6 mm gap, in a housing with nothing in front of them but
# keys, four LEDs and a label.  What it saves is the display module, the 54 mm between the boards that held the
# display and the cells, and 10 mm of depth.  It does NOT save width: the 88 mm boards and the six case screws
# beside them still need 108 mm.
#   H 164 = 9 (top wall and the jacks' overhang) + 88 (main board) + 6 (gap) + 56 (keypad / USB-C board) + 5.
#   D 30: front wall 2.5 + 8.0 over the boards (key switches 7.5 mm tall) + board 1.6 + jack stack + rear wall.
# Keys kept: Test (the X1's D-pad centre position), VFL (the X1's Home position) and Power; the other six switch
# positions on the lower board are not fitted.  J1 and J2 (display connectors) are not fitted on the main board.
# The VFL moves to the bottom end beside the USB-C port: the top end's flat part is full from the first jack to the
# SFP+ cage and the corner radius takes the rest.  Its tube (30 mm) runs under the lower board next to the pack.
# The flat pack is 2 cells of 28 x 46 x 9.5 mm, the most that fits behind the lower board between its standoffs
# and the VFL tube.  An envelope only: no cell chosen, no capacity or runtime calculated.
X0 = dict(
    name="x0", label="NetScope X0",
    W=108.0, H=164.0, D=30.0, Z_SPLIT=3.4,
    display_in=0, active=(0.0, 0.0), module=(0.0, 0.0, 0.0), front_gap=8.0,
    battery="pouch", battery_text="Battery door (2 pouch cells)",
    pack=dict(n=2, w=28.0, l=46.0, t=9.5, gap=2.0, cx=-7.0),
    door=(60.0, 50.0, -44.5), door_x=-7.0, rib_dx=7.0, rib_xs=[32.0],
    bumper=(22.0, -2.5),
    sw_h=7.5, case_screw_l=16.0,
    part_height={"R20": 13.0, "SW1": 7.5},
    extra_parts=[], vfl=True, vfl_end="bottom", vfl_x=30.0,
    keys=[("test", -22.0, -3.0), ("vfl", 24.0, -4.0)],      # lower-board coordinates; Power is the existing recessed key
    unfit={"main": ["J1", "J2"]},
)

X0_OPEN = [
    "Battery: a flat pack of two cells (28 x 46 x 9.5 mm each) is modelled as an envelope. No cell chosen; capacity and runtime not calculated (docs/06 describes the X1).",
    "Lower board: the X1's 88 x 56 mm board is used unchanged, with six of its nine key switches and the display connectors J1 and J2 on the main board not fitted. "
    "About 20 mm of its length would not be needed; shortening it is not done and the electronics are not redesigned.",
    "Key switches: 7.5 mm assumed, as for the X2. The key stack decides the 8 mm gap over the boards and so the 30 mm depth; boards at different heights could take it to about 26 mm.",
    "R20, the PoE load resistor bank: 13 mm envelope assumed, as for the X2. Not designed.",
    "VFL: bottom end, beside the USB-C port. A visible-laser output: module, class, driver, arming and emission indicator are not designed; laser safety classification and labelling still have to be done.",
    "Four LEDs and a buzzer are the only local indication. What each LED means is not defined; the phone app is the display.",
    "Flat-flex between the two boards (the 22.5 mm sideways jog) is not modelled and not designed, as on the X1.",
]

SPECS = {"x1": X1, "x2": X2, "x0": X0}
if NAME not in SPECS:
    raise SystemExit(f"NETSCOPE_VARIANT must be one of {sorted(SPECS)}, not {NAME!r}")
SPEC = SPECS[NAME]
