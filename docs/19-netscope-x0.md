# 19 - NetScope X0 (concept, rev B)

**Status: a mechanical concept. Nothing has been built, printed or tested.** The X0 has no screen. It is the "X2 lite" of the line ([docs/20](20-product-line.md)): the main board with the SFP+ port and the VFL kept, in a smaller housing, driven from a phone over Bluetooth LE ([docs/18](18-phone-app.md), [docs/17](17-ble-protocol.md)). The Bluetooth link and the app have run only against a simulator: no radio, no phone. **Nothing on the front of the X0 has ever been lit**: the button, ring and lights below are a proposal for review.

Source: the same `mechanical/` scripts as the X1 and X2, switched by `NETSCOPE_VARIANT=x0` (numbers in `mechanical/variant.py`).

**Rev B** (this document) folds in four ideas from the separate "NetScope Lite" concept page: one button with a ring of light segments, four status lights, a four-segment battery gauge, and 21700 cells. Rev A had a three-key keypad board and a flat pouch pack of unchosen cells; rev B replaces both. Rev A was committed as 0e7aad6 and is in the git history.

## X1, X2 and X0

| | X1 | X2 | X0 rev B |
|---|---|---|---|
| Display | 5 in touch | 8 in touch | none; a phone |
| Housing (mm) | 108 x 212 x 40 | 138.5 x 263 x 31 | **108 x 158 x 34** |
| Footprint | 229 cm2 | 364 cm2 | 171 cm2 |
| Envelope volume | 916 cm3 | 1129 cm3 | 580 cm3 (63 % of the X1) |
| With bumper | 114 x 218 x 42.3 | 144.5 x 269 x 33.3 | 114 x 164 x 34.8 |
| Battery | three 21700 cells | two flat pouch cells (placeholder) | **two 21700 cells**, 1S2P |
| Runtime, typical day (estimate, docs/06 method) | 10.0 h (54 Wh) | not calculated | **7.8 h** (36 Wh) |
| Local controls | D-pad and OK (5 keys), Back / Home / Fn, Power | the same + VFL | **one button** |
| Local indication | four LEDs, buzzer, display | the same | **12-segment ring, four lights, four-segment gauge**, buzzer |
| Top end | A, microSD (option), B (**no SFP+, copper only**) | A, microSD (option), B, C (SFP+) + VFL | A, microSD (option), B, C (SFP+) |
| Bottom end | USB-C | USB-C | USB-C + **VFL** |
| Front shell + rear shell + battery door (mass from volume at an assumed 1.15 g/cm3) | 66 + 96 + 17 g | 74 + 112 + 28 g | 53 + 79 + 9 g |
| Bumper | 61 g | 58 g | 38 g |

Every port the X2 has is still there (the X1 has no SFP+ port, so it has fewer). On the housing, two things are new: a 46 x 40 mm shallow recess on the front for the unit's label (name, serial and the QR code the app reads to pair), and the VFL on the bottom end.

Against rev A (108 x 164 x 30 mm, 531 cm3): 6 mm shorter, 4 mm thicker, 9 % more volume. The extra depth is what two round 21700 cells need. The runtime in the table is the reason to accept it: rev A's pack was two flat cells of 28 x 46 x 9.5 mm and no capacity was calculated for it; two 21700 cells are the same cells the X1 uses.

## Using it: the phone, and the speed test

The app is the X0's display ([docs/18](18-phone-app.md)): the same screens as the X1's touch UI, carried over the Bluetooth LE link. **Speed Test** is in every variant, the X0 included ([docs/13](13-firmware.md)): internet (latency, jitter, download, upload) and a LAN half using iperf3. It runs on the unit, over the unit's own Ethernet, so it measures that path, not the phone's Wi-Fi or mobile data, and the Bluetooth link is not part of the measurement. The numbers in the app screenshots in `docs/img/app-*.png` come from the simulator and are modelled, not measured.

## The button, the ring and the lights (proposal)

Nothing here is implemented: no firmware reads the button or drives these lights. The coprocessor already reports keys and drives LEDs and the buzzer (`CMD_KEY`, `CMD_LED`, `CMD_BUZZ` in `firmware/netscope/hal/coproc.py`), but its LED command takes an index and one state byte ([docs/13](13-firmware.md)), which is not enough for a colour ring, and the hold timing below is not in it.

**Design rule: nothing means anything by colour alone.** Each state differs in motion or count as well as colour, so it can be read by someone who cannot tell green from red, in sunlight, or from the side. The four status lights are single-colour for that reason.

### Button

| Action | What it does |
|---|---|
| Press | Shows the charge on the gauge for 3 s. If the VFL is waiting for confirmation, confirms it. If the VFL is on, switches it off |
| Double press | Runs Auto Diagnose; the result appears on the ring and in the app |
| Hold 3 s | Switches the unit on (if off) or off (if on). The ring fills clockwise while the button is held |
| Hold 6 s (unit on) | Opens the pairing window for 2 minutes ([docs/17](17-ble-protocol.md)) |
| Hold 15 s | Forced restart. Needs the coprocessor to be able to cut the compute module's supply: not designed |

The hold times are proposals. **Any press stops the VFL**, whatever else is going on.

A unit that is off cannot be woken from the phone: standby has the compute module off and the coprocessor alone alive ([docs/06](06-power-budget.md)), so only the button or USB power starts it. A phone connects to a unit that is on.

### Ring (12 segments, colour)

| State | Ring | Notes |
|---|---|---|
| Off | dark | |
| Button held | segments fill clockwise, one per 250 ms | all 12 lit at 3 s: power; at 6 s the ring turns blue: pairing |
| Booting | white segment chases round | the full Linux boot is unmeasured (target under 20 s, [docs/06](06-power-budget.md)) |
| Ready | one dim white segment at the top, a slow pulse | |
| Pairing window open | whole ring breathes blue; one segment goes out every 10 s | the window closes when the last one is out |
| Test or speed test running | one white segment orbits | |
| Result: pass | all green, steady for 2 s, then fades | |
| Result: warning | all amber, steady for 2 s | for example a cable test that found a fault the unit considers marginal |
| Result: fail | all red, three flashes | |
| VFL waiting for confirmation | red, slow breathing | press the button to confirm, or any other press to cancel; times out after 10 s |
| VFL on | red, steady | any press stops it |
| Hazard | red, two flashes then a pause, repeating | the coprocessor refused a measurement because of unsafe voltage on the cable (`ERRORS[3]` in `coproc.py`); the PoE light blinks fast as well |
| Charging (USB connected) | amber, slow breathing; green steady when full | |
| Fault | amber with the top segment red | self-test failed or the coprocessor stopped answering |

### Status lights (four, single colour)

| Light | Off | Slow blink | Fast blink | Steady |
|---|---|---|---|---|
| BT | radio off | advertising: waiting for a phone | pairing window open | a phone is connected |
| LINK | no link on A or B | | traffic is being measured | link up |
| PoE | none | | unsafe voltage on the cable | a PoE source is present and being measured |
| VFL | off | armed: waiting for the button | | laser on |

### Gauge (four segments)

A press lights it for 3 s: four segments is above 75 %, three above 50 %, two above 25 %, one below. One segment flashing means the unit will shut down soon. While charging, the top lit segment blinks. The percentages and the shut-down point are not set, and **no fuel gauge is chosen**: the thresholds are only as good as the part that will measure them.

### Buzzer

One short tone acknowledges a press; a rising pair means pass, three short tones fail, and a hazard sounds a continuous alarm. The app can mute everything except the hazard alarm. The buzzer is the one thing that works with the unit in a pocket or a ceiling.

### Laser safety

The VFL is armed from the phone, needs a press on the button to confirm, and any press stops it. That rule is a proposal. It is **not** a safety analysis: the laser's class, its driver and a hardware limit on emission time are not designed, and classification and labelling (IEC 60825-1, FDA 21 CFR 1040.10) still have to be done.

## What changed from rev A

- **The keypad board is gone.** The X1's 88 x 56 mm keypad / USB-C board is replaced by a new 80 x 50 mm button board: one switch, the 12 ring LEDs, four status LEDs, four gauge LEDs, the buzzer, USB-C and the two flat-flex connectors. **That board is not designed.** Its parts are envelopes, and its flat-flex pin counts are the X1's (not reduced). Six of the X1's nine key switches and rev A's Test, VFL and Power keys no longer exist.
- **Height 158 = 9 (top wall and the jacks' overhang) + 88 (main board) + 6 + 50 (button board) + 5.**
- **The cells lie across the width,** axis along X, side by side, behind the button board. That keeps the body short: along the length, a layout estimate (not modelled) put the body about 18 mm longer. The pair is 71 x 43.8 mm in plan and 21.6 mm deep. Depth stack at the battery: 2.5 + 4.0 + 1.6 + 0.6 + 21.6 + 0.6 + 2.5 = 33.4 mm against 34.0 (+0.6 mm).
- **R20 keeps its real height.** Rev A shrank the PoE load resistor bank to a 13 mm envelope. With 34 mm of depth the real 19 mm part fits on paper: 30.8 mm against 34.0 (+3.2 mm). The part is still not designed.
- **The pairing gesture changed.** The Test key is gone, so pairing is now a 6 s hold of the button ([docs/17](17-ble-protocol.md), the phone app and its tests were updated). Everything else in the protocol is unchanged.
- **VFL.** Still on the bottom end, 30 mm from the centre, beside USB-C. Its 30 mm tube passes 2 mm from the end of the cells.
- **The button board is held by three screws,** not four: there is no room for a fourth above the cells, and one corner would be the VFL tube.
- **Display connectors.** J1 (display cable) and J2 (display supply) on the main board are not fitted.
- **A check was wrong, and is fixed.** `enclosure.py` called the RJ45 jack the tallest part behind the main board; R20 (19 mm) is taller. The X1 still fits (36.8 mm against 40.0, +3.2 mm) and its check report was regenerated; X1 and X2 STL files are byte-identical to before.

## Battery runtime

Computed with the method of [docs/06](06-power-budget.md), which reproduces that file's X1 figures exactly, with the display's 1.0 W (active) and 0.4 W (idle) taken out:

| Profile | Average from the battery | Two cells, 36 Wh |
|---|---:|---:|
| Typical field day (35 % testing) | 4.17 W | 7.8 h |
| Heavy (70 % testing) | 5.39 W | 6.0 h |
| Continuous testing | 6.44 W | 5.0 h |

On the typical profile that is just short of the 8 h target. **This is arithmetic on estimates, not a measurement.** The 36 Wh assumes two cells of 5 Ah at 3.6 V, and usable capacity is taken as 90 %. No cell is chosen. The model does not include a Bluetooth radio running all the time, the ring at full brightness (20 LEDs on the front board), or the unmeasured standby draw of a coprocessor that now also times the button. A three-cell pack would give about 11.7 h on the typical profile, but would not fit this body.

## Not established

- **The button board** is a concept: parts are envelopes, flat-flex pin counts are the X1's, and the light drivers, ring colour handling and the power-button circuit are not drawn.
- **The battery pack** is the real cells and nothing more: holder, tabs, protection, fuel gauge, the harness to the connector on the main board (BT1) and the door latch are not designed. The cells reach 1.9 mm into the 6 mm gap between the boards, which leaves less room for the flat-flex than on the X1.
- **Button, ring and lights:** positions and openings are modelled and the light guides are envelopes. No firmware drives them, no light was lit, and the ring has not been seen in sunlight. Button sealing against water and dust is not designed.
- **Bluetooth:** which chip carries the radio (a separate microcontroller, or the compute module's own) is not chosen. Bluetooth and the app have not run on a phone or a radio ([docs/17](17-ble-protocol.md), [docs/18](18-phone-app.md)).
- **Forced restart** (15 s hold) needs hardware that can cut the compute module's supply; not checked.
- **The VFL is proposed, not designed.** Module, laser class, driver, arming and emission indicator are open (see Laser safety).
- **The flat-flex between the two boards** (the 22.5 mm sideways jog, and the turn from the back of the main board to the front of the button board) is not modelled and not designed.
- **Depth.** The boards share one plane. With them at different heights the jack stack could shrink, but the battery stack sets the 34 mm.
- **The case, button cap, gasket, label and bumper** are concept geometry with no draft and no sealing detail, as on the X1.
- **The Lite page's own figures were not used** where they conflicted with this repository: the main board is 88 mm wide and with its case screws needs 108 mm, the microSD option is kept, the Speed Test is kept, and the Bluetooth timings are those in docs/17, not the page's.

## Checks that were run

| Check | Result |
|---|---|
| `enclosure.py`: shell solids valid, no clash with the boards, cells or VFL envelope, depth stacks fit, button cavity fits | pass (`mechanical/out/x0/check_report.md`) |
| `assembly.py`: 105 solids, no clash between groups except the board screws cutting their own pilot holes | pass (`assembly_report.md`) |
| `check_ports.py`: each of the six labelled openings is empty inside and walled beside; no opening on either side wall (0 voids in 620 probes) | pass |
| Viewer in headless Chrome (software GL): loads with no console errors, lists the six ports, hides the screen selector | passed (run by hand; not part of CI). `firmware/tests/test_x0.py` and `test_viewer_build.py` check the committed file's contents |

These are geometry checks on envelope models: not a tolerance analysis, not a drop test, not a fit check against real parts.

## Files

| | |
|---|---|
| `mechanical/out/x0/` | STEP, STL and 3MF per part, assembly STEP and GLB (assembled and exploded), five drawings, `check_report.md`, `assembly_report.md`, `front_layout.json` |
| `mechanical/renders/x0/` | Labelled stills of both ends, the front controls and the back, the one-page port sheet, a 16 s turntable |
| `mechanical/viewer/netscope-x0-viewer.html` | One offline file: orbit, jump to a port, X-ray, explode |
| `docs/img/app-*.png` | The phone app on a simulated unit (screens from the browser tests) |
| `tools/package_x0.py` | Zips all of the above with a README and checksums |
