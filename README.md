# NetScope

A line of handheld network diagnostic instruments for IT field technicians: **X1** (affordable, copper only), **X2** (high-end, everything, 8 inch screen) and **X0** (no screen, used from a phone; the "X2 lite"). One engine and one touch UI serve all three; see [docs/20](docs/20-product-line.md). Each does: cable wiremap and TDR, PoE analysis, wired network troubleshooting, Wi-Fi survey, one-button Auto Diagnose, and saved test reports.

**Status: v0.1.0, pre-hardware.** The diagnostic engine, touch UI, simulator and report export run today on a PC. The hardware is designed to block level with a checked block netlist, a BOM and an enclosure concept. **No schematic, PCB, coprocessor port or OS image exists, and nothing has been measured on hardware.** `docs/07-capability-matrix.md` states the status of every capability; read it literally.

## Try it (no hardware needed)

```
cd firmware
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m netscope serve                             # open http://127.0.0.1:8080/
python -m netscope scenarios                         # 17 simulated situations on the X1 (no fiber port); --profile x2 lists all 21
python -m netscope --scenario dns_fail run autodiag
pytest                                               # 478 tests (the phone-app ones need Node, Playwright and Chrome)
make -C coproc test                                  # coprocessor C core
```

![Simulator UI](docs/img/ui-simulator.png)

**Interactive demo:** `python demo/serve.py`, or open `demo/dist/netscope-x1-demo.html` (one offline file). The touch screen in a model of the housing, with working keys, a situation picker and a guided tour. All simulated data; see `demo/README.md`.

![Demo](demo/screenshots/00_montage.png)

**360 degree model, every port:** open `mechanical/viewer/netscope-x1-viewer.html` (one offline file: orbit, jump to a port, X-ray, explode), or watch `mechanical/renders/turntable_360.mp4`. Four openings on the X1 (Port A, microSD, Port B on the top end, USB-C on the bottom), none on the sides: the X1 has no SFP+ port. See `docs/12-mechanical.md`.

**X2 concept (the high-end model: 8 inch display, thinner body, SFP+ port and VFL):** `demo/dist/netscope-x2-concept-demo.html` (open it: the device, a 3D tab, the top end, the proposed VFL), `mechanical/viewer/netscope-x2-viewer.html`, `mechanical/renders/x2/`. A mechanical concept on the reference board (the X1's board with the SFP+ port fitted); nothing built, the VFL not designed. See `docs/16-netscope-x2.md`.

**X0 concept, rev B (no screen, used from a phone; the "X2 lite", it keeps the SFP+ port and the VFL):** `mechanical/viewer/netscope-x0-viewer.html`, `mechanical/renders/x0/`, `mechanical/out/x0/`, `docs/19-netscope-x0.md`. The X1's main board and every port in a 108 x 158 x 34 mm housing (63 % of the X1's envelope volume, the same width), with one button inside a ring of 12 light segments, four status lights, a four-segment battery gauge, a label recess for pairing, and two 21700 cells (about 36 Wh; docs/06's method gives about 7.8 h on its typical day: an estimate, not a measurement). `python tools/package_x0.py` zips it all. A mechanical concept: nothing built, the button board not designed, the lights never lit, the VFL not designed, never used with a phone.

**Phone app (concept):** `app/` and `docs/18-phone-app.md`; the Bluetooth link it uses is `docs/17-ble-protocol.md`. Run it against a simulated unit with `python -m netscope.ble.simserver` (after `node app/build.mjs`). Not run on a phone or over a radio.

![Ports](mechanical/renders/45_port_sheet.png)

Pick a scenario under Settings in the UI. Everything the simulator produces is labelled "Simulated data" on screen and in JSON, CSV and PDF exports.

## Architecture in brief

| Block | Choice |
|---|---|
| Processor | Raspberry Pi Compute Module 5 (Linux, on-module Wi-Fi/Bluetooth) |
| Safety / real-time | STM32G0B1 coprocessor: power, relays, wiremap front end, isolated PoE bus |
| Test port | LAN7801 + KSZ9131 PHY (TDR through `ethtool --cable-test`) |
| Fiber port (X2 and X0 only) | 10 Gb SFP+ (Marvell AQC100 on the single PCIe lane); links at 10 Gb, throughput about 3.5-6 Gb/s. **The X1 does not fit it.** |
| Wiremap | DC front end switched in by relays + RT-1 passive remote terminator |
| PoE | TPS2372-4 PD interface on an isolated island, INA228, switched load |
| UI | 5 inch 720x1280 touch panel + keypad on the X1 (8 inch on the X2, none on the X0); HTML UI in a kiosk browser over a local API |
| Battery | X1: 1S3P 21700 pack, USB-C charging, about 10 h typical by calculation (docs/06) |

Why each was chosen, and what was rejected, is in `docs/02-architecture.md`.

## The three models

| | X1 | X2 | X0 |
|---|---|---|---|
| Role | affordable | high-end | "X2 lite", phone-driven |
| Copper ports A and B | yes | yes | yes |
| SFP+ fiber port, fiber test | **no** | yes | yes |
| VFL (proposed) | **no** | yes | yes |
| Screen | 5 in | 8 in | none |
| Priced (BOM estimate, 1 unit) | $716 | not priced | not priced |

The X1 is the same main board as the others with the 10 Gb controller and the SFP+ cage left off, about $29 less at one unit (4 %); that is a small saving and `docs/20` says why. Nothing in any model is built.

## Repository map

| Path | Contents |
|---|---|
| `docs/` | 01 requirements and feasibility ... 20 the product line (X1, X2, X0) |
| `firmware/netscope/` | Engine: HAL, cable analysis, parsers, tools, Auto Diagnose, rules assistant, reports, API |
| `firmware/ui/` | Touch UI |
| `firmware/coproc/` | Coprocessor C core with host tests |
| `firmware/tests/` | Engine, parser, wiremap and API tests |
| `hardware/netlist/` | Block-level netlist (YAML) checked by `tools/check_netlist.py`; `hardware/variants.yaml` says which parts each model fits |
| `hardware/bom/` | BOM with part-number status (known / candidate / tbd) |
| `hardware/schematic/` | Block schematics (PDF) of the main board and the bench kit, generated from the netlists |
| `hardware/spike/` | Bench-kit netlist |
| `hardware/pcb/` | Two-board floorplan (placement, not routed) with checks |
| `hardware/kicad/` | KiCad 9 projects. Lower (keypad / USB-C) board: real schematic, routed, rule-checked, Gerbers. Main board: block level only (ERC clean, matches the netlist, outline with placement guides); see its README for what blocks real capture |
| `hardware/remote-terminator/` | RT-1 remote terminator: KiCad schematic and routed two-layer board (rev A, rule-checked, not fabricated), Gerbers, BOM |
| `demo/` | Interactive demo: device shell around the real touch UI, live server and one-file offline build, screenshots and a tour video |
| `app/` | Phone app (concept): the touch UI in a shell that pairs with a unit and talks to it over Bluetooth LE; Capacitor wrapper for Android and iOS, not built or tested on a phone. See `docs/18-phone-app.md` |
| `mechanical/` | Parametric enclosure and full assembly, assembled and exploded (CadQuery): STEP, GLB, STL, 3MF, drawings, shaded images, assemble/explode animation, 360 degree turntable and labelled port views, one-file 3D viewer |
| `tools/` | Netlist check, schematic renderer, KiCad generators and checkers (main board, RT-1), cost roll-up, power budget |

## What is and is not claimed

- Cable testing is continuity, wiremap and TDR **verification**. It is not TIA/ISO certification and the product must never be described that way.
- Cost and runtime figures are calculated estimates. Distributor prices were not checked line by line; 14 of 52 BOM lines are still "tbd".
- `firmware/netscope/hal/linux.py` (the real-network backend) has not been run against a network or a board.

## Next step

The dev-kit spike: `docs/15-dev-kit-spike.md` has the kit list, procedures and pass criteria. Budget $700-$900 and one to two weeks; it retires most of the technical risk before any schematic is drawn.

## License

Non-commercial only. Software is under PolyForm Noncommercial 1.0.0 (`LICENSE.md`); documents and hardware design files are under CC BY-NC-SA 4.0 (`LICENSE-DESIGN.txt`). See `NOTICE.md`. Commercial use needs written permission from the copyright holder.
