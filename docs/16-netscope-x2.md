# 16 - NetScope X2 (concept)

**Status: a mechanical concept. Nothing has been built, printed or tested.** The X2 is the X1 with a 7 inch display, a thinner body and a visual fault locator (VFL) port. The electronics are the X1's: same two boards, same parts, same three ports, same firmware and touch UI. What the new housing forces on those boards is listed below and is **not designed**.

Source: the same `mechanical/` scripts as the X1, switched by `NETSCOPE_VARIANT=x2` (numbers in `mechanical/variant.py`). The X1 outputs were checked to be unchanged by the refactor (every part volume, bounding box, key position and boss position identical before and after).

## X1 to X2

| | X1 | X2 |
|---|---|---|
| Display | 5 in, active 62.1 x 110.4 mm | 7 in, active 86.94 x 154.56 mm (1.96 x the area; same 720 x 1280 driver, so the UI is unchanged) |
| Housing | 108 x 212 x 40 mm | 138.5 x 258 x 30 mm (thickness -25 %, footprint +56 %) |
| With bumper | 114 x 218 x 40 | 144.5 x 264 x 32.3 |
| Battery | three 21700 cells, door 74 x 80 mm | two flat pouch cells (envelope 44 x 94 x 9.5 mm each), door 98 x 100 mm. **No cell chosen** |
| Key switches | 9.5 mm | 7.5 mm assumed |
| Case screws | M2.5 x 25 | M2.5 x 16 |
| Shell masses (from volume) | 66 + 96 + 17 g, bumper 61 g | 86 + 109 + 28 g, bumper 57 g |
| Ports | A, microSD (option), B, C on the top end; USB-C on the bottom | the same, plus **VFL** on the top end |
| Extra key | none | **VFL key** on the front, with the Back / Home / Fn keys |

The footprint grows because the display does. The body gets thinner because the 21700 cells (21.6 mm) were what set the X1's 40 mm; with a flat pack, the tallest board part, the RJ45 jack, sets the depth instead.

## The VFL port and features (proposal)

A VFL is a visible red laser used to trace a fiber and to show a break, a tight bend or a bad connector as a glow in the cable or at the connector. In the model:

- a round 9.8 mm opening on the top end at x = +49.0 mm, next to Port C, behind it a 9 mm tube 30 mm long (a 2.5 mm universal-port adapter and a laser module, envelope only);
- a dedicated VFL key on the front, next to Back / Home / Fn;
- the port and the key are labelled in the renders and the viewer, as "proposed, not designed".

**Not designed:** the laser module and its output class, the driver, arming (a deliberate action, not a held key), an emission indicator on the front, any firmware (no VFL command, no screen, no timeout), and the power it draws. A 2.5 mm port takes SC, ST and FC; an LC patch cord needs an adapter cord. **Laser safety is open:** a visible laser that can be emitted from the housing has to be classified (IEC 60825-1) and, for sale in the US, meet the FDA laser product rules (21 CFR 1040.10), with the labels those require. That is for a laser-safety review before any module is chosen. A VFL shows where light leaks out of a fiber; it is not a measurement of loss or a certification, and it does not replace the Fiber Test tool.

## What the X2 forces on the electronics (all open)

1. **Battery.** Pouch cells instead of 21700s. No cell is chosen; capacity and runtime are not calculated. The power budget (`docs/06`) assumes the 5 inch display's estimated 1.0 W; the maker's brief gives no current figure for either size, so it is not redone.
2. **R20, the PoE load resistor bank:** 19 mm tall on the X1; the model gives it a 13 mm envelope as a placeholder. Whether a pulse-rated bank fits in that height is not established.
3. **Key switches:** 7.5 mm assumed (a lower switch of the same family).
4. **VFL:** as above.
5. **Display posts:** the four mounting posts (8.5 mm) on the back of the display are not modelled.

## Checks and their limits

| Check | Result for the X2 |
|---|---|
| Shells, bumper, door: valid single solids | pass |
| Shells against display, boards, cells, VFL: overlap | none |
| Depth stack at the jacks | 29.7 mm in 30.0 mm (+0.3 mm; tight, no tolerance allowed for) |
| Depth stack at the battery | 23.5 mm in 30.0 mm (+6.5 mm) |
| Keypad cavity against the switches | 8.4 mm for 7.5 mm (+0.9 mm) |
| Ports (`NETSCOPE_VARIANT=x2 python mechanical/check_ports.py`) | six openings found where labelled; 1008 probes on the side walls, none void |
| Assembly | 110 solids in 12 groups; the only overlaps are the board screws cutting their own pilot threads (intended) |

These are geometry checks on envelope models, not a tolerance stack, drop test or mouldability review. The jack margin of 0.3 mm means the depth is not really established until the real jack, display and board thickness are known.

**The 7 inch display's thickness comes from one drawing.** The maker's brief (RP-009106) gives 120.24 x 189.32 mm and an overall depth of 14.92 mm that includes the 8.5 mm posts; the model uses the 6.4 mm left over. Confirm on a sample before cutting anything.

## A finding about the X1 from the same drawing

The brief's 5 inch module is 91.46 mm wide; the X1 model uses 90 mm from retailer listings. With the model's bosses, the real module would be clipped by about 0.2 mm. The X1 model has not been changed for this; do that when the sample arrives. The same drawing puts the 5 inch module's body at about 7.4 mm (the quoted 15 mm includes the posts), so the X1's 8 mm assumption is plausible.

## Screens

The X2 screens in the viewer and the stills are the X1's real touch UI on simulated data, with the home heading rewritten to "NetScope X2" at capture time (`python demo/capture_screens.py --product X2`). There is no X2 firmware change and **no VFL screen**: the display shows the interface the X1 has.

## Files

| File | What it is |
|---|---|
| `mechanical/out/x2/` | STEP, STL and 3MF per part, the assembly assembled and exploded (STEP, GLB), five drawings, `check_report.md`, `assembly_report.md` |
| `mechanical/renders/x2/turntable_360.mp4` / `.gif` | 16 s orbit, all four sides and underneath; port labels while the end faces the camera |
| `mechanical/renders/x2/40` to `45` | Top end, top end from above, bottom end, front controls (with the VFL key), back, and the one-page port sheet |
| `mechanical/viewer/netscope-x2-viewer.html` | One offline file, about 6 MB: orbit, jump to any port, five UI screens, X-ray, explode |

Regenerate (X2): `NETSCOPE_VARIANT=x2 python mechanical/enclosure.py`, `... assembly.py`, `... render_360.py`, `... render_360.py --video`, `... check_ports.py`, `... viewer/build.py`, and `python demo/capture_screens.py --product X2`. Tests: `firmware/tests/test_viewer_build.py` covers both viewers.

## Decisions for the owner

- **Display size.** 7 inch is what was asked for; the maker lists this display in 5 and 7 inch only.
- **VFL.** Keep, move or drop the proposal; choose a module only after the laser-safety route is decided.
- **Battery.** Choose a pouch pack, or accept a thicker body for round cells, before the X2 goes any further.
