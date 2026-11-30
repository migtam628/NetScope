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
