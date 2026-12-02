# 12 - Mechanical

Source: `mechanical/enclosure.py` (CadQuery, parametric). Outputs in `mechanical/out/`: STEP, STL and 3MF for each printable part, an assembly STEP with keep-out volumes for the bought-in modules, five SVG line drawings and `check_report.md`.

Regenerate: `pip install cadquery && python mechanical/enclosure.py`. The script exits non-zero if any part is not a single valid solid, if a shell clashes with a module keep-out, or if the depth stack does not fit. Those checks caught two real errors while this was written (a bumper cut in two by its port windows; a PCB wider than the screw bosses).

## Boards inside the housing (added 2026-11-11)

The housing model now reads `hardware/pcb/floorplan.yaml` and builds both boards with a box for every placed part. Changes made to the shells to match:

- board standoffs at all eight mounting holes (rear shell);
- status LED openings moved from above the display (where the display module blocked them) to the strip between the display and the keys;
- buzzer vents moved from the rear wall to the front, over the buzzer.

`check_report.md` now also checks the boards against the shells, the display and the cells. Board STEP files: `out/pcb_main.step`, `out/pcb_lower.step`. Shaded review images: `mechanical/renders/` (`python mechanical/render.py`). They show the concept as modelled, with box-shaped parts; they are not product renders.

## Full assembly, assembled and exploded (added 2026-11-30)

`python mechanical/assembly.py` builds the whole instrument as one nested assembly (11 groups, 106 solids) and writes it assembled and exploded; `python mechanical/render_assembly.py` renders it. Same source as everything above: the shells, bumper and door from `enclosure.py`, the boards from `hardware/pcb/floorplan.yaml` with **one named solid per placed part** (`main_J10`, `main_K1`, `lower_SW1_3`...), so a CAD viewer can hide or pick out any part.

| File (in `mechanical/out/`) | What it is |
|---|---|
| `netscope_x1_assembled.step` / `.glb` | Everything in place: shells, bumper, door, display, both boards with all part envelopes, three cells, nine key buttons, six case screws, eight board screws, six heat-set inserts |
| `netscope_x1_exploded.step` / `.glb` | The same, each group moved along Z (front of the device is +Z): front shell +120 mm, key buttons +92, display +62, board screws +42, boards +22, cells -22, rear shell -52, case screws -92, door -112, bumper -150 |
| `main_board_assembled.*`, `main_board_exploded.*` | Main board alone. The exploded one lifts every front-side part up and lowers every back-side part, by 14 mm plus 0.6 x its height |
| `lower_board_assembled.*`, `lower_board_exploded.*` | Keypad / USB-C board, same treatment |
| `assembly_report.md` | Part counts, bounding boxes, and the overlap check between groups |

Images and an animation are in `mechanical/renders/`: assembled front and back (10, 11), housing see-through (12), exploded (13, 14), main board front and back (20, 21), coloured by isolation domain (22, 23), taken apart with reference labels (24 to 26), lower board (27, 28), and `assemble_explode.mp4` / `.gif`.

What the check found: with real screws in the model, the lanyard lug filled the through-hole of the top-left case screw. The two top screw bosses moved from y = 96 to y = 88 (`BOSS_XY` in `enclosure.py`), so the lug no longer touches the screw path. The only remaining overlaps are the eight board screws cutting their own pilot threads in the standoffs, which is intended.

What these models are: envelope geometry from the floorplan (box of the part's size and height), not the makers' STEP models, on boards that are not laid out. Use them for fit, stack-up, explaining the build and checking what has to line up. **Not modelled:** the flat-flex cables between the boards and to the display (the 22.5 mm sideways jog between the boards' signal connectors is still open), the silicone keypad web (the key buttons are separate caps with a retaining flange), battery tabs and wiring, the battery door's screws (the door has no mating features yet), gasket, labels, copper and silkscreen. The display's 90 x 143.5 x 8 mm outline is still to be confirmed against the maker's drawing.

## 360 degree views and every port (added 2026-11-30)

The X1 housing has **four openings for cables and cards, all on the two ends** (Port A, microSD, Port B and USB-C: the X1 is copper only, so there is no SFP+ opening; the table below also lists Port C, the SFP+ opening that the X2 and X0 have and the X1 does not). The left and right sides have none; the back has the battery door, six case screw holes and a lanyard hole. Seen from the front, +X is to the right.

| Where | Opening | x from the centreline | Opening in the model | What it is for (design intent) |
|---|---|---:|---|---|
| Top end | Port A, RJ45 | -27.6 mm | 16.6 x 14.0 mm | The test port: wiremap, length and distance to fault, PoE analysis. Continuity testing, not certification |
| Top end | microSD slot | -8.5 mm | 14.0 x 2.6 mm | An option, not populated on rev A (USB card-reader chip, DNP: `docs/14`) |
| Top end | Port B, RJ45 | +10.0 mm | 16.6 x 14.0 mm | Uplink on the compute module's own gigabit through a MagJack: inline monitoring, two-ended throughput |
| Top end | Port C, SFP+ cage | +33.25 mm | 15.1 x 10.4 mm | 10 Gb fiber. **X2 and X0 only: the X1 has no cage and no opening here** (docs/20). The controller choice is still open, so the part is not final |
| Bottom end | USB-C | 0 mm | 9.6 x 3.9 mm | Charging (5 V input, no USB PD); the firmware design also shows exported reports as a read-only drive |

| File | What it is |
|---|---|
| `renders/turntable_360.mp4` / `.gif` | 16 s orbit: 30 degrees above, all four sides, then underneath so the back is seen. Port labels show while their end faces the camera and the orbit slows there |
| `renders/45_port_sheet.png` | One page: both ends labelled, with the table above |
| `renders/40` to `44` | Top end, top end from above, bottom end, front controls, back (battery door, screws, lanyard hole), all labelled |
| `viewer/netscope-x1-viewer.html` | One file, opens offline, no server: orbit the model, jump to either end or a port (outline, opening size, what it is for), switch the screen between four real UI screens, X-ray the housing, explode it. About 6 MB (three.js and the model are inside) |

Regenerate: `python demo/capture_screens.py` (the UI on the display), `python mechanical/render_360.py` (stills and video), `python mechanical/viewer/build.py` (needs node and npm; it installs three.js and esbuild into `mechanical/viewer/node_modules`, which is not committed).

**What was checked, and what was not.** `python mechanical/check_ports.py` probes the same CadQuery shells as the STEP export: the middle of each labelled opening is empty from the face inwards, the wall is solid just outside its edges, and a grid of 1080 probes on the side walls finds no void. So the labelled positions and sizes are the model's, not typed in by hand, and there is no unlabelled opening on the sides. It does **not** check what the openings are for: the functions in the table come from the design documents, and nothing has been built. The model is envelope geometry on boards that are not laid out; the screen is the real touch UI running on simulated data, so what it shows is the interface, not a measurement. The lanyard hole is blind from the front side in this model, though the comment in `enclosure.py` says it is pierced.

## X2 variant (added 2026-11-30)

The same scripts build the X2 concept (8 inch display, 138.5 x 263 x 31 mm, flat pouch pack, VFL port and key) when run with `NETSCOPE_VARIANT=x2`; its outputs go to `mechanical/out/x2/` and `mechanical/renders/x2/`, and its viewer is `mechanical/viewer/netscope-x2-viewer.html`. The X1 outputs above are unchanged. Everything about the X2, including what it forces on the electronics and what has not been designed, is in `docs/16-netscope-x2.md`.

## X0 variant (added 2026-12-01)

`NETSCOPE_VARIANT=x0` builds the no-screen concept, rev B (108 x 158 x 34 mm, one button inside a 12-segment light ring, four status lights and a four-segment gauge on a new 80 x 50 mm button board, two 21700 cells across the width, VFL on the bottom end beside USB-C, a label recess where the display would be); outputs go to `mechanical/out/x0/` and `mechanical/renders/x0/`, and its viewer is `mechanical/viewer/netscope-x0-viewer.html`. The X1 and X2 outputs are unchanged (their STL files are byte-identical before and after the change). Everything about the X0, including what is not established, is in `docs/19-netscope-x0.md`; it is used from the phone app (`docs/18-phone-app.md`).

## Rev A concept

| | |
|---|---|
| Envelope | 108 x 212 x 40 mm (114 x 218 with bumper) |
| Parts | Front shell, rear shell, battery door, TPU bumper |
| Shell mass | About 173 g of PC/ABS + 63 g bumper (computed from volume) |
| Estimated device mass | About 600-650 g with a 3-cell pack (about 210 g), display, board and hardware. Estimate, not weighed |
| Display | Portrait, behind a raised 1.5 mm bezel lip that stands proud of the glass |
| Keys | D-pad + OK on the left, Back / Home / Fn on the right; 11 mm openings |
| Ports | Two RJ45 on the top end, USB-C on the bottom end |
| Grip | Ribs both sides of the battery door; bumper band |
| Lanyard | Reinforced lug with a through hole, top-left corner |
| Service | Six M2.5 x 25 screws into heat-set inserts (modelled); battery behind a two-screw door |

## What is not done

- **Display module dimensions are TBC.** Active area (62.1 x 110.4 mm) is from the maker's page; the 90 x 143.5 x 8 mm module envelope is from retailer listings. Get the mechanical drawing before printing.
- No draft angles, ribs, snap fits, lip-and-groove at the split, or gasket: it will 3D-print, it will not mould.
- Battery door has no latch or seal detail; the door opening has no support lip.
- Keypad: the nine key buttons are modelled as separate caps with a flange behind the wall; the silicone web that would join them, with its light pipes, is not.
- Depth margin at the battery is 0.6 mm. Too tight for a real pack with wrap and tolerance: expect the depth to grow 1-2 mm.
- No ingress rating is designed. IP54 would need gasketed seams and port covers.
- **No realistic renders.** Shaded review images only (`mechanical/renders/`). Import `netscope_x1_assembled.step` or `.glb` into Fusion 360, KeyShot or Blender for renders.
- No editable native CAD besides the CadQuery script; STEP imports into any MCAD tool.

## Printing the fit-check

Front and rear shells: MJF or SLS nylon, or FDM in PETG/ASA at 0.2 mm with the outer face down. Bumper: TPU 95A. Fit M2.5 heat-set inserts in the six front bosses.
