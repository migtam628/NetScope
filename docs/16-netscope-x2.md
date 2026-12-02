# 16 - NetScope X2 (concept)

**Status: a mechanical concept. Nothing has been built, printed or tested.** The X2 is the **high-end model** of the line ([docs/20](20-product-line.md)): the reference board with everything fitted (both copper ports, the SFP+ fiber port and the fiber test) under an 8 inch display in a thinner body, plus a visual fault locator (VFL) port. The electronics are the reference design's: same two boards, same parts, same three ports. The X1 is the copper-only, affordable model; this file compares the X2 with it. What the new housing and the new display force on those boards is listed below and is **not designed**.

Source: the same `mechanical/` scripts as the X1, switched by `NETSCOPE_VARIANT=x2` (numbers in `mechanical/variant.py`). The X1 outputs were checked to be unchanged by the refactor (every part volume, bounding box, key position and boss position identical before and after).

## X1 to X2

| | X1 | X2 |
|---|---|---|
| Display | Raspberry Pi Touch Display 2, 5 in, 720 x 1280, active 62.1 x 110.4 mm (69 cm2) | Waveshare 8-DSI-TOUCH-A, 8 in, 800 x 1280, active 108.24 x 172.82 mm (187 cm2, 2.7 x the X1) |
| Screen share of the front | 30 % of the area, 58 % of the width | 51 % of the area, 78 % of the width |
| Housing | 108 x 212 x 40 mm | 138.5 x 263 x 31 mm (thickness -22 %, footprint +59 %) |
| With bumper | 114 x 218 x 40 | 144.5 x 269 x 33.3 |
| Battery | three 21700 cells, door 74 x 80 mm | two flat pouch cells (envelope 44 x 94 x 9.5 mm each), door 98 x 100 mm. **No cell chosen** |
| Key switches | 9.5 mm | 7.5 mm assumed |
| Case screws | M2.5 x 25 | M2.5 x 16 |
| Shell masses (from volume) | 66 + 96 + 17 g, bumper 61 g | 74 + 112 + 28 g, bumper 58 g |
| Ports | A, microSD (option), B on the top end; USB-C on the bottom. **No SFP+ port** (copper only) | A, microSD (option), B and **C (SFP+)** on the top end, plus **VFL**; USB-C on the bottom |
| Fiber test, VFL | none | both (the VFL is proposed, not designed) |
| Extra key | none | **VFL key** on the front, with the Back / Home / Fn keys |

**Why this screen fits in so little body.** The Raspberry Pi panels have wide dead borders (the 7 inch one is 120 mm wide for an 87 mm picture). The Waveshare 8 inch has 5.4 mm borders: its cover glass is 119.0 x 194.0 mm for a 108.24 x 172.82 mm picture, so it is no wider than the 7 inch Raspberry Pi module and only 5 mm taller. The housing stays 138.5 mm wide, so the ports and the VFL keep their positions; it grew from 258 to 263 mm so the LED row clears the longer module, and from 30 to 31 mm so the module body (7.4 mm) leaves the same margin over the jacks.

The footprint is bigger than the X1's because the screen is. The body is thinner because the 21700 cells (21.6 mm) were what set the X1's 40 mm; with a flat pack, the tallest board part, the RJ45 jack, sets the depth instead.

## The display is a different panel (open)

The Waveshare 8-DSI-TOUCH-A is not the display the X1 design is built around. From the maker's wiki: 800 x 1280, DSI, ten-point capacitive touch (GT9271), display IC JD9365, backlight set in software. On a Raspberry Pi 5 or CM5 it needs `dtoverlay=vc4-kms-v3d` and `dtoverlay=vc4-kms-dsi-waveshare-panel-v2,8_0_inch_a` in `config.txt`; it does not work on a stock driver alone. Nothing about it has been checked against the electronics:

- the DSI connector, cable and lane count against the CM5 carrier board;
- the 5 V supply and backlight current (the maker's page gives none; the power budget in `docs/06` still assumes the 5 inch display's estimated 1.0 W);
- the touch IC on I2C, and the overlay on the real board;
- the touch UI: it is written for 720 x 1280. The X2 screens in the viewer and stills are the X1's real UI with its frame widened to 800 px at capture time (`python demo/capture_screens.py --product X2 --width 800`), so they show how the layout reflows in screenshots, not a build for this panel.

Dimensions are read from the maker's drawing (`8-DSI-LCD-A-Size-20251025.pdf`): cover glass 119.00 x 194.00 mm, visible area 108.24 x 172.82 mm, 7.40 mm from the front of the glass to the back of the body, 11.60 mm with the four rear posts. The drawing was read at 400 dpi; confirm on a sample. The posts (4.2 mm) are not modelled.

## The VFL port and features (proposal)

A VFL is a visible red laser used to trace a fiber and to show a break, a tight bend or a bad connector as a glow in the cable or at the connector. In the model:

- a round 9.8 mm opening on the top end at x = +49.0 mm, next to Port C, behind it a 9 mm tube 30 mm long (a 2.5 mm universal-port adapter and a laser module, envelope only);
- a dedicated VFL key on the front, next to Back / Home / Fn;
- the port and the key are labelled in the renders and the viewer, as "proposed, not designed".

**Not designed:** the laser module and its output class, the driver, arming (a deliberate action, not a held key), an emission indicator on the front, any firmware (no VFL command, no screen, no timeout), and the power it draws. A 2.5 mm port takes SC, ST and FC; an LC patch cord needs an adapter cord. **Laser safety is open:** a visible laser that can be emitted from the housing has to be classified (IEC 60825-1) and, for sale in the US, meet the FDA laser product rules (21 CFR 1040.10), with the labels those require. That is for a laser-safety review before any module is chosen. A VFL shows where light leaks out of a fiber; it is not a measurement of loss or a certification, and it does not replace the Fiber Test tool.

## What the X2 forces on the electronics (all open)

1. **Battery.** Pouch cells instead of 21700s. No cell is chosen; capacity and runtime are not calculated.
2. **Display:** the panel, connector, supply and UI width above.
3. **R20, the PoE load resistor bank:** 19 mm tall on the X1; the model gives it a 13 mm envelope as a placeholder. Whether a pulse-rated bank fits in that height is not established.
4. **Key switches:** 7.5 mm assumed (a lower switch of the same family).
5. **VFL:** as above.

## Checks and their limits

| Check | Result for the X2 |
|---|---|
| Shells, bumper, door: valid single solids | pass |
| Shells against display, boards, cells, VFL: overlap | none (the screw bosses clear the 119 mm glass) |
| Depth stack at the jacks | 30.7 mm in 31.0 mm (+0.3 mm; tight, no tolerance allowed for) |
| Depth stack at the battery | 24.5 mm in 31.0 mm (+6.5 mm) |
| Keypad cavity against the switches | 9.4 mm for 7.5 mm (+1.9 mm) |
| Ports (`NETSCOPE_VARIANT=x2 python mechanical/check_ports.py`) | six openings found where labelled; 1026 probes on the side walls, none void |
| Assembly | 110 solids in 12 groups; the only overlaps are the board screws cutting their own pilot threads (intended) |

These are geometry checks on envelope models, not a tolerance stack, drop test or mouldability review. The jack margin of 0.3 mm means the depth is not really established until the real jack, display and board thickness are known.

## A finding about the X1 from the Raspberry Pi display drawing

The Raspberry Pi brief's 5 inch module is 91.46 mm wide; the X1 model uses 90 mm from retailer listings. With the model's bosses, the real module would be clipped by about 0.2 mm. The X1 model has not been changed for this; do that when the sample arrives. The same drawing puts that module's body at about 7.4 mm (the quoted 15 mm includes the posts), so the X1's 8 mm assumption is plausible.

## Not the X2 concept page

A separate X2 concept demo page (made outside this repo) proposes a different X2: about 110 x 228 x 24 mm with a 7.0 inch screen, a sealed housing with an internal 2S battery and no door, a hinged IP54 port cover, and a different feature set (multi-gig copper, 6 GHz Wi-Fi, an active remote). That is a proposal with guessed sizes and no CAD. **This model is not built to it**: the X2 here keeps the X1's electronics and adds the display, the pouch pack and the VFL. The 8 inch panel cannot fit a 110 mm width (its glass is 119 mm).

## Concept demo

`demo/dist/netscope-x2-concept-demo.html` is one offline page (about 3 MB, no server, no network) for showing the X2 to someone:

- **Device tab:** the X2's front drawn to scale from the CAD numbers (`mechanical/out/x2/front_layout.json`, written by `mechanical/front_layout.py`), with the real touch UI on its 8 inch screen at 800 px, working keys, four status LEDs, the situation picker and the guided tour from the X1 demo. A tick box draws the X1's housing and screen on top at the same scale.
- **3D model tab:** the committed viewer (`netscope-x2-viewer.html`), gzipped inside the page and unpacked the first time the tab opens. Needs a browser with `DecompressionStream` (current Chrome, Edge, Firefox, Safari); otherwise the page says so and the same viewer is a separate file.
- **Top end:** the five openings on the top end wall, taken from the viewer's own port list, with a jump to each one in the 3D model.
- **VFL:** a sketch of one possible behaviour (key cycles off, steady, blinking, with a red glow at the opening). It is labelled **proposed, not designed** wherever it appears. It is not a laser, not a design of one, and the UI has no VFL screen.

What it is not: the electronics are not designed for this panel, nothing is built, every reading is simulated, and the screen is the X1's UI widened (the heading and the simulated device's model name are rewritten to X2 in the page; the engine's results are untouched, and the engine's own work-order note still says "NetScope X1", which this page never shows). `build_x2.py` reuses the X1 demo's build, and `test_demo_x2.py` checks that the generator reproduces the X1 demo's hand-placed housing from the X1 layout, that the X2 layout is physically sane, that the page carries the committed viewer and the engine's unchanged results, and that it says it is a concept.

Building the page found a fault in both viewers: hidden in a tab, their canvas had zero size and the port labels were given NaN positions on every frame. Both viewers skip drawing while hidden now (`mechanical/viewer/src/main.js`) and were rebuilt; nothing else in them changed.

## Screens

The X2 screens are the X1's real touch UI on simulated data, widened to 800 px, with the home heading rewritten to "NetScope X2" at capture time. There is no X2 firmware change and **no VFL screen**.

## Files

| File | What it is |
|---|---|
| `mechanical/out/x2/` | STEP, STL and 3MF per part, the assembly assembled and exploded (STEP, GLB), five drawings, `check_report.md`, `assembly_report.md` |
| `mechanical/renders/x2/turntable_360.mp4` / `.gif` | 16 s orbit, all four sides and underneath; port labels while the end faces the camera |
| `mechanical/renders/x2/40` to `45` | Top end, top end from above, bottom end, front controls (with the VFL key), back, and the one-page port sheet |
| `mechanical/viewer/netscope-x2-viewer.html` | One offline file, about 6 MB: orbit, jump to any port, five UI screens, X-ray, explode; states the device and screen size under the title |
| `demo/dist/netscope-x2-concept-demo.html` | The concept demo above, one offline file, about 3 MB; sources in `demo/x2/`, builder `demo/build_x2.py` |
| `demo/screenshots/x2/` | Three screenshots of the concept demo and a montage |
| `mechanical/out/x2/front_layout.json` | Display window, keys, LEDs, power key and vent positions in mm from the housing centre; the demo draws the front from it |

Regenerate (X2): `NETSCOPE_VARIANT=x2 python mechanical/enclosure.py`, `... assembly.py`, `... render_360.py` (stills, sheet and turntable), `... check_ports.py`, `... viewer/build.py`, and `python demo/capture_screens.py --product X2 --width 800 --out mechanical/renders/x2/screens`. Concept demo: `NETSCOPE_VARIANT=x2 python mechanical/front_layout.py` (and without the variable for the X1), then `python demo/build_x2.py`. Tests: `firmware/tests/test_viewer_build.py` covers both viewers, `firmware/tests/test_demo_x2.py` the concept demo.

## Decisions for the owner

- **Display.** 8 inch was chosen on 2026-12-01. The next size up is the Waveshare 10.1-DSI-TOUCH-A (800 x 1280), whose outline has not been read; by its diagonal the picture would be about 136 x 218 mm and the housing about 170 x 320 mm, which is a tablet, not a handheld.
- **VFL.** Keep, move or drop the proposal; choose a module only after the laser-safety route is decided.
- **Battery.** Choose a pouch pack, or accept a thicker body for round cells, before the X2 goes any further.
