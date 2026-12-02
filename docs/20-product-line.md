# 20 - The product line: X1, X2, X0

Decided 2026-12-02 (Miguel): the X1 becomes the affordable model and is copper only; the X2 becomes the high-end model with everything; the X0 stays as it is and is, in effect, an "X2 lite".

**Status: a design-data and firmware change. Nothing has been built, printed or tested.** The housing, parts list and software below describe what the X1 is *meant* to be. No board for any model exists.

## The three models

| | **X1** | **X2** | **X0** |
|---|---|---|---|
| Role | the affordable model | the high-end model | "X2 lite": no screen, used from a phone |
| Copper ports (A test port, B uplink) | yes | yes | yes |
| microSD slot | option | option | option |
| **SFP+ fiber port (Port C)** | **no** | yes | yes |
| **Fiber test** (module, light level, link) | **no** | yes | yes |
| **VFL** (visual fault locator) | **no** | yes (proposed) | yes (proposed) |
| Display | 5 in touch, 720 x 1280 | 8 in touch, 800 x 1280 | none: a phone over Bluetooth |
| Housing (mm) | 108 x 212 x 40 | 138.5 x 263 x 31 | 108 x 158 x 34 |
| Battery | three 21700 (54 Wh) | two flat pouch cells, none chosen | two 21700 (36 Wh) |
| Typical runtime (estimate, docs/06) | 10.0 h | not calculated | 7.8 h (docs/19) |
| Priced | yes, below | no | no |
| Where it is described | this file, docs/12 | docs/16 | docs/19 |

Everything else is the same on all three: cable wiremap and TDR, PoE analysis, network tests, speed test, Wi-Fi analyzer, device discovery, Auto Diagnose, test reports. That is one engine and one touch UI (`firmware/`), with a profile that says which optional hardware a model has.

What this replaces: until this change the X1 *was* the full reference design (SFP+ port included) and the X2 and X0 were variants of it. The X2 already had everything, so nothing about the X2 or the X0 changed. Only the X1 lost things: the SFP+ cage, its 10 Gb controller and the fiber test.

## How it is built, and where it is written down

The main board is **one design** for all three models: `hardware/netlist/netscope-x1.yaml`, `hardware/pcb/floorplan.yaml` and the KiCad project describe the superset. The X1 does not have its own board layout. It is that board with two parts left off (unpopulated, "DNP"): U70, the AQC100 10 Gb controller, and J32, the SFP+ cage. The X0 is the same board with the display connectors (J1, J2) left off.

| What | File | Says |
|---|---|---|
| Parts and BOM per model | `hardware/variants.yaml` | which refs are not fitted, which BOM lines are dropped, which nets are left unused |
| Housing per model | `mechanical/variant.py` | the X1's `unfit` list is the same two parts, so its top end has no Port C opening |
| Firmware per model | `firmware/netscope/profiles.py` | `fiber` and `vfl` per model; the engine, API, simulator and UI follow it |
| Price per model | `tools/cost_rollup.py` | generates `docs/14-bom-and-cost.md` from the BOM and `variants.yaml` |

These four have to agree, and `tools/check_netlist.py` and `firmware/tests/test_product_line.py` fail if they do not (a half-fitted port, a BOM line left on for a part that is not fitted, a net left dangling, a model flag that disagrees with its parts).

### What the firmware does on a model without a feature

- The engine lists only the tools the model can run (`GET /api/tools`). The X1 has no `fiber` tool. Asking for it anyway (`POST /api/jobs`) is refused, and running it from code returns NOT_TESTED with "the NetScope X1 has no fiber port: this test does not apply to it". Nothing is read from a port that is not there.
- The touch UI draws the Fiber Test row only if the engine lists the tool.
- The simulator offers only the situations the model can show: the four `fiber_*` situations exist on the X2 and X0 and not on the X1. `python -m netscope --profile x1 scenarios` lists 17, `--profile x2` lists 21.
- Auto Diagnose is the same on every model. It never tested fiber, so it has nothing to skip.
- `python -m netscope --profile x1|x2|x0 ...` and `demo/serve.py --profile ...` choose the model; the default is x1. The phone app's simulated unit is an X0.
- The **VFL has no firmware at all**: it is a proposed output and nothing in the engine drives it. The `vfl` flag exists so that a later VFL control appears on the models that have the laser and nowhere else.

### What the housing does

The X1's top end has Port A, the microSD slot and Port B, and nothing else. `mechanical/check_ports.py` now also probes the whole width of both end walls and fails on any opening that is not a labelled port, so a leftover Port C cut-out cannot hide. The X1's board outline, housing size, display and cells are unchanged: removing the cage frees room inside, but a smaller housing would need a new board, and none is designed.

## What the X1 costs

From `docs/14` (planning estimates, not quotes):

| | 1 | 10 | 100 | 1,000 |
|---|---:|---:|---:|---:|
| Reference build, every BOM line (the SFP+ board, 5 inch screen) | $746 | $632 | $453 | $342 |
| **X1**, reference without the 10 Gb controller and the SFP+ cage | **$716** | **$602** | **$425** | **$315** |
| Difference | -$29.50 | -$29.50 | -$28.20 | -$27.40 |

**Read this honestly.** Leaving off the cage, the controller, the VFL and the fiber test makes the X1 about $28 to $30 cheaper per unit, 4 % at one unit and 8 % at a thousand. That is the BOM lines the BOM contains; it is a floor, because the controller's own support parts (core rails, clock, boot flash, the cage's power switch) are not separate lines in the BOM. The VFL has no line at all, because no laser module is chosen, so dropping it saves nothing that can be counted yet. The three biggest lines (SMT assembly $135, the compute module $98, the housing $85) are $318 of the $746 at one unit, and none of them changes.

By far the biggest lever on the X1's price is volume, not features: the same X1 is $716 at one unit and $315 at a thousand, almost all of it in assembly, the board and the housing.

### What would make the X1 cheaper still (none of this is done)

| Option | What it would save | What it would cost the X1 |
|---|---|---|
| Two cells instead of three (the BOM lists a 1S2P pack as the alternative) | one cell and its share of the pack; **not priced**, the BOM has no 1S2P figure | typical runtime 6.7 h instead of 10.0 h: under the 8 h target (docs/06) |
| A board without the cage and controller area | a smaller outline might cut board cost and the housing; **not sized, not priced** | a new layout and a new housing, so the X1 would stop sharing a board with the X2 and X0 |
| A different compute module | the BOM names a 4 GB / 32 GB module and a Lite module that uses a microSD card as alternates; **no price is entered for either** | the Lite module needs a card for storage |

Prices are left out wherever the BOM has no figure; a number would be a guess.

## What is not established

- **Nothing is built or measured.** Not one board, housing, cell or release of this firmware has run on an X1, X2 or X0.
- **The X1 is not a separate board.** Whether a copper-only board should exist is a decision, not a result.
- **The saving is the BOM's, and small.** No quote exists for any line.
- **X2 and X0 are not priced** (display panel, pouch pack, button board and VFL are not in the BOM).
- **The phone app is specified for the X0 only.** Whether the X1 and X2 also expose the Bluetooth link is not decided.
- **The fiber port decision is still open**, now for the X2 and X0 only: the Marvell AQC100 (small quantities were not obtainable, R-14) or an M.2 slot with a ready-made 10 Gb SFP+ card. The X1 no longer waits on it.
- **The compute module's design files** are still needed before the schematic and board can be finished for any model.
