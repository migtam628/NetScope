# 19 - NetScope X0 (concept)

**Status: a mechanical concept. Nothing has been built, printed or tested.** The X0 has no screen. It is the X1's electronics in a smaller housing, driven from a phone over Bluetooth LE ([docs/18](18-phone-app.md), [docs/17](17-ble-protocol.md)). The Bluetooth link and the app have run only against a simulator: no radio, no phone.

Source: the same `mechanical/` scripts as the X1 and X2, switched by `NETSCOPE_VARIANT=x0` (numbers in `mechanical/variant.py`). The X1 and X2 outputs were checked to be unchanged by the refactor (their STL files are byte-identical before and after).

## X1, X2 and X0

| | X1 | X2 | X0 |
|---|---|---|---|
| Display | 5 in touch | 8 in touch | none; a phone |
| Housing (mm) | 108 x 212 x 40 | 138.5 x 263 x 31 | **108 x 164 x 30** |
| Footprint | 229 cm2 | 364 cm2 | 177 cm2 |
| Envelope volume | 916 cm3 | 1129 cm3 | 531 cm3 (58 % of the X1) |
| With bumper | 114 x 218 x 42.3 | 144.5 x 269 x 33.3 | 114 x 170 x 30.8 |
| Battery | three 21700 cells | two flat pouch cells (placeholder) | two flat pouch cells, 28 x 46 x 9.5 mm each (placeholder) |
| Keys | D-pad and OK (5 keys), Back / Home / Fn, Power | the same + VFL | **Test, VFL, Power** |
| Indicators | four LEDs, buzzer, display | the same | four LEDs, buzzer |
| Top end | A, microSD (option), B, C (SFP+) | the same + VFL | A, microSD (option), B, C (SFP+) |
| Bottom end | USB-C | USB-C | USB-C + **VFL** |
| Front shell + rear shell + battery door (mass from volume at an assumed 1.15 g/cm3) | 66 + 96 + 17 g | 74 + 112 + 28 g | 62 + 68 + 8 g |
| Bumper | 61 g | 58 g | 35 g |

Every port the X1 and X2 have is still there. Two things are new on the housing: a 46 x 40 mm shallow recess on the front for the unit's label (name, serial and the QR code the app reads to pair), and the VFL on the bottom end.

## Using it: the phone, and the speed test

The app is the X0's display ([docs/18](18-phone-app.md)): the same screens as the X1's touch UI, carried over the Bluetooth LE link. **Speed Test** is in every variant, the X0 included ([docs/13](13-firmware.md)): internet (latency, jitter, download, upload) and a LAN half using iperf3. It runs on the unit, over the unit's own Ethernet, so it measures that path, not the phone's Wi-Fi or mobile data, and the Bluetooth link is not part of the measurement. The numbers in the app screenshots in `docs/img/app-*.png` come from the simulator and are modelled, not measured.

## How it gets smaller

- **No display module, no 54 mm between the boards.** On the X1 that space held the display and the cells. The two boards now sit end to end with a 6 mm gap: 164 mm = 9 (top wall and the jacks' overhang) + 88 (main board) + 6 + 56 (keypad / USB-C board) + 5.
- **Thinner.** 30 mm: front wall 2.5 + 8.0 over the boards (the key switches are 7.5 mm tall) + board 1.6 + jack stack + rear wall. The depth stack behind the main board comes to 29.3 mm, a 0.7 mm margin; the battery stack is 25.3 mm.
- **Not narrower.** The 88 mm boards and the six case screws beside them still need 108 mm. This is the main reason it is 531 cm3 and not smaller.

## Where things moved

- **Keys.** Test is at the X1's D-pad centre position, VFL at its Home position, Power where it was (recessed). The other six switch positions on the keypad board are not fitted. Test is also the key held for 3 s to open the pairing window ([docs/17](17-ble-protocol.md)). The X1 and X2 have no key by that name; if they are to pair the same way, one of their keys has to be given that job.
- **VFL.** On the X2 it is on the top end. On the X0 the top end's flat part is full from the first jack to the SFP+ cage and the corner radius takes the rest, so it moves to the bottom end, 30 mm from the centre, beside USB-C. Its 30 mm tube runs under the keypad board next to the battery pack.
- **Battery.** The pack sits behind the keypad board, offset 7 mm from the centre line away from the VFL tube; the interference check shows no overlap with the boards, the shell or the tube. That space holds two flat cells of 28 x 46 x 9.5 mm: small. **No cell is chosen and no capacity or runtime is calculated.** The 21700 cells would not fit in 30 mm.
- **Display connectors.** J1 (display cable) and J2 (display supply) on the main board are not fitted. The coprocessor, keys and LEDs are unchanged.

## Not established

- **The lower board is the X1's, unchanged,** with six of nine key positions not fitted. About 20 mm of its length would not be needed, and shortening it could take up to about 20 mm off the housing; that is not done, and no board was redesigned.
- **Depth.** With the boards at different heights (keys only need the deep gap on the keypad board) it could be about 26 mm. Not modelled: the model has one board plane.
- **Key switches** (7.5 mm) and **R20** (the PoE load resistor bank, 13 mm envelope) are the X2's placeholders.
- **The VFL is proposed, not designed.** Module, laser class, driver, arming and emission indicator are open, and laser safety classification and labelling have to be done (IEC 60825-1, FDA 21 CFR 1040.10).
- **Local indication is four LEDs and a buzzer, and what each LED means is not defined.** The app is the display. A technician with a flat phone or no phone has almost nothing to go on; that needs a decision before this is a product.
- **The flat-flex between the two boards** (the 22.5 mm sideways jog) is not modelled and not designed, as on the X1.
- **The case, key caps, gasket, label and bumper** are concept geometry with no draft and no sealing detail, as on the X1.
- **No power budget has been done for the X0.** docs/06 describes the X1 with its display.
- **Bluetooth and the app** have not run on a phone or a radio (docs/17, docs/18).

## Checks that were run

| Check | Result |
|---|---|
| `enclosure.py`: shell solids valid, no clash with the boards, pack or VFL envelope, depth stacks fit, key cavity fits | pass (`mechanical/out/x0/check_report.md`) |
| `assembly.py`: 93 solids, no clash between groups except the board screws cutting their own pilot holes | pass (`assembly_report.md`) |
| `check_ports.py`: each of the six labelled openings is empty inside and walled beside; no opening on either side wall (0 voids in 594 probes) | pass |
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
