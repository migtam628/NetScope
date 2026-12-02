# 13 - Firmware and software

## Models (profiles)

One engine, one touch UI and one API serve all three models of the line ([docs/20](20-product-line.md)). `netscope/profiles.py` says which optional hardware a model has: the **X1** is copper only (no SFP+ port, no VFL), the **X2** has everything, the **X0** has no screen and keeps the X2's ports. A tool can declare `requires="fiber"`; the engine then lists it, accepts it as a job and runs it only on a model that has the port. Elsewhere it returns NOT_TESTED with the reason. The simulator offers only the situations a model can show, and the touch UI draws a menu row only for tools the engine lists. Choose a model with `--profile x1|x2|x0` (default `x1`) on `python -m netscope` and `demo/serve.py`. The VFL has no firmware: nothing drives it yet.

## Run it now (no hardware)

```
cd firmware
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m netscope serve                           # open http://127.0.0.1:8080/
python -m netscope scenarios                       # list simulated faults
python -m netscope --scenario dns_fail run autodiag
pytest                                             # engine + API tests
make -C coproc test                                # coprocessor C core (needs a C compiler)
```

Works on Linux, macOS and Windows (the simulator has no OS-specific code). The banner "Simulated data" is shown whenever the simulator HAL is active, and reports carry the same mark.

Keyboard in the simulator = keypad on the device: arrows, Enter, Escape (Back), F1 (Home), F2 (context key). Double-click a text field to try the on-screen keyboard.

### Interactive demo (device shell around the same UI)

```
python demo/serve.py                  # http://127.0.0.1:8090/demo/  (real engine, simulator HAL)
python demo/build_static.py           # one offline HTML file: demo/dist/netscope-x1-demo.html
```

The page shows the touch screen inside a model of the housing with working keys and LEDs, a picker for the simulated situation and a one-minute guided tour. Everything on it is simulated data. See `demo/README.md`.

## Running against a real network from a Linux PC

```
sudo python -m netscope --hal linux --iface eth0 serve
```

Results are labelled provenance `host`. Wiremap, PoE and battery report "not available" because there is no measurement front end. TDR works only if the PC's NIC driver supports `ethtool --cable-test`. This path is the quickest way to exercise the HOST-IO code and is step 1 of the dev-kit spike.

## Layout

| Path | Contents |
|---|---|
| `firmware/netscope/hal/` | `base.py` interface, `sim.py` simulator (21 scenarios), `linux.py` real backend, `coproc.py` serial protocol |
| `firmware/netscope/cable/` | RT-1 model, cable model, wiremap analyser |
| `firmware/netscope/net/` | PoE tables; DHCP, DNS, LLDP, CDP, ethtool and iw parsers; `speedtest.py` (internet speed-test client) and `speedserver.py` (a server for it) |
| `firmware/netscope/engine/` | Tools, Auto Diagnose, rules assistant, optional cloud AI |
| `firmware/netscope/reports/` | Report store, CSV and PDF export |
| `firmware/netscope/api/` | HTTP API |
| `firmware/ui/` | Touch UI (plain HTML/CSS/JS, no build step) |
| `firmware/coproc/` | Coprocessor C core + host tests |
| `firmware/os/` | Device OS integration (units and notes; image not built) |

## HTTP API (127.0.0.1 only on the device)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/info` | Version, provenance, device, battery |
| GET | `/api/tools` | Tool list with parameters and the `disruptive` flag |
| POST | `/api/jobs` `{tool, params}` | Start a tool or `autodiag`; returns `{id}` |
| GET | `/api/jobs/{id}` | Progress and result |
| POST | `/api/assistant` | Local diagnosis; `cloud: true` adds cloud analysis if configured |
| GET/POST | `/api/reports` | List / save |
| GET | `/api/reports/{id}/export.{json,csv,pdf}` | Export |
| GET/POST | `/api/sim/scenarios`, `/api/sim/scenario` | Simulator only |

One measurement runs at a time (single worker), because there is one test port.

## Speed Test (every variant)

One tool, `speedtest`, in the shared engine, so the X1 and X2 touch screens and the X0 phone app all have it. It has two halves.

| Half | What it does | Asks first? |
|---|---|---|
| Internet | HTTP latency (10 empty requests on a warm connection; median, range, jitter), then download and upload over 4 parallel streams for the chosen number of seconds each. | No: it moves a bounded amount of data (default 250 MB each way) |
| LAN | iperf3 to a server you name, send and receive, with TCP retransmits (the same code as the Throughput tool). | Yes: it fills the link, so it only runs when the caller sets `authorized` (the screen's confirm box) |

Parameters: `server` (default `https://speed.cloudflare.com`), `lan_server` (empty = skip the LAN half), `seconds` (3 to 30, default 8), `max_mbytes` per direction (10 to 5000, default 250; raise it for gigabit links, since a fast link reaches the limit early and the run is then shorter), `plan_down` / `plan_up` in Mb/s (0 = ignore). With a plan entered, a result under 80% of it is a WARNING.

**What the rate is.** TCP goodput over HTTP from the device to that server, on the route the operating system picks. The first quarter of the run is discarded (slow start), and the rate is the bytes after that over the time they took. Further findings: jitter above 30 ms, latency above 150 ms, request errors, a half-duplex link, and "close to the Ethernet link speed" (the link, not the internet connection, may be the limit). Those thresholds are rules of thumb, not standards (constants at the top of the tool in `engine/tools.py`).

**What it is not.** Not a certification (RFC 6349, ITU-T Y.1564). Not a loaded-latency (bufferbloat) test. Not an instrument for 10 Gb/s: a Python HTTP client runs out of CPU well before that; use iperf3 for fast links (the fiber port's own ceiling is described in docs/02). A server on this device or an `127.x` iperf3 address is reported as loopback, because that measures the device, not the network.

**The default server is not ours.** `speed.cloudflare.com` is Cloudflare's public speed-test service; Cloudflare says a test there can use up to 200 MB. Read their terms before using it in volume or on a schedule. For repeatable site work, run your own on a machine on the network under test:

```
python -m netscope.net.speedserver --host 0.0.0.0 --port 8099     # then enter http://<that machine>:8099
python -m netscope.net.speedserver --limit-mbps 20                # optionally cap each connection, to emulate a slower link
```

It speaks the same two endpoints (`GET /__down?bytes=N`, `POST /__up`), binds to 127.0.0.1 unless told otherwise, and has no authentication: run it only on a network you control.

**State of the code.** The measurement code is tested on the loopback interface against `speedserver`, including a server throttled to a known rate (the client reads it within a few percent) and every failure path (refused, unresolvable, redirected by a captive portal, an error status, a server that is not a speed-test server). The simulator's numbers are a model (a 487/113 Mb/s service behind the Ethernet link), not measurements. It has not been run across a real WAN, against a real TLS server, or on the device, and the LAN half has only canned iperf3 output behind it. Verification test NET-14 in docs/09 covers that.

## Coprocessor protocol

Frame: `0x7E | LEN | CMD | SEQ | payload | CRC16-CCITT`, 115200 8N1.

| Cmd | Name | Request | Response |
|---|---|---|---|
| 0x01 | PING | - | version |
| 0x10 | VSCAN | - | alt A mV (i32), alt B mV (i32), flags |
| 0x11 | WIREMAP | - | 56 x u32 ohms, `0xFFFFFFFF` = open |
| 0x12 | XTALK | - | 6 x i16 centi-dB |
| 0x13 | RELAY | mode | - |
| 0x20 | POE_STATUS | - | mV, kind, class, flags |
| 0x21 | POE_LOAD | mW, ms | mV, mA, no-load mV, held |
| 0x30 | BATTERY | - | %, mV, mA, 0.1 C, health, cycles, flags, minutes |
| 0x40 | KEY | (unsolicited) | key code, state |
| 0x7F | ERROR | - | code |

Both sides are tested against the same vectors.

Payloads are little-endian. Exact layouts (as implemented in `coproc/dispatch.c` and `hal/coproc.py`):

| Reply | Layout |
|---|---|
| PING | major u8, minor u8, patch u8 |
| VSCAN | alt A mV i32, alt B mV i32, flags u8 (bit0 pulsing) |
| WIREMAP | 56 x u32 ohms, order a=1..8, b=1..8, a != b |
| XTALK | 6 x i16 centi-dB: 1-2/3-6, 1-2/4-5, 1-2/7-8, 3-6/4-5, 3-6/7-8, 4-5/7-8 |
| POE_STATUS | mV i32, kind u8 (0 none, 1 IEEE, 2 passive), class u8 (0xFF none), flags u8 (bit0 four-pair, bit1 denied, bit2 alt B) |
| POE_LOAD | request: mW u32, ms u16. Reply: mV i32, mA i32, no-load mV i32, held u8 |
| BATTERY | % u8, mV u16, mA i16, 0.1 C i16, health u8, cycles u16, flags u8 (bit0 charging), minutes u16 (0xFFFF unknown) |
| LED | request: index u8, state u8 |
| BUZZ | request: Hz u16, ms u16 |

Interlocks enforced by the dispatcher: the relay enters TEST only when every pin is under 12 V; WIREMAP and XTALK need the relay in TEST; a refused scan forces the relay back to LINK; POE_LOAD needs the relay in LINK; the relay never moves while a load is applied.

## Device OS (planned, not built)

- **Base**: Raspberry Pi OS Lite (64-bit) for bring-up, moving to a Buildroot or Yocto image for production (read-only root, smaller, reproducible).
- **Device tree overlay**: Touch Display 2; LAN7801 with the KSZ9131 on its MDIO bus; UART to the coprocessor.
- **Services**: `netscope.service` (engine), `netscope-kiosk.service` (cog on the DSI panel), `netscope-keys.service` (coprocessor key events to `uinput`), systemd-networkd for the test port, wpa_supplicant for Wi-Fi. Example units are in `firmware/os/`.
- **Engine privileges**: dedicated user with `CAP_NET_RAW` and `CAP_NET_ADMIN`, not root.
- **Updates**: RAUC with A/B root partitions, signed bundles, automatic rollback if the engine does not report healthy after boot. Bundles install from USB storage or over HTTPS. The coprocessor is updated by the engine over its ROM bootloader (the SoM controls BOOT0 and reset), with the image and CRC carried inside the same bundle so the two never get out of step.
- **USB transfer**: USB-C in device mode exposing a read-only mass-storage view of an export partition (simplest and works on every OS).
- **Wireless sync**: HTTPS push of report JSON/PDF to an endpoint the owner configures (self-hosted is the intended default), authenticated with a per-device token, retried from a local queue. Not written.
- **Time**: SoM RTC kept alive from the always-on rail; reports use local time with offset.

## Flashing (planned)

SoM: hold `nRPIBOOT`, connect USB-C, run `rpiboot`, write the image with the standard imager. Coprocessor: SWD on the bench; in the field through the engine as above. None of this has been done for NetScope.

## Versioning and releases

`VERSION` is the single source. Tag `vX.Y.Z` to trigger `.github/workflows/release.yml`, which runs the tests and attaches the Python wheel/sdist and a source archive to a GitHub release. Until a device image exists, a "firmware release" is the engine package. Keep `CHANGELOG.md` current.

## Cloud AI

Off by default. Set `NETSCOPE_AI_URL`, `NETSCOPE_AI_KEY`, `NETSCOPE_AI_MODEL` to enable an "Ask AI" button on the Auto Diagnose result. The device asks before sending; IP host parts, MAC addresses and site names are masked unless `NETSCOPE_AI_REDACT=0`. The local rules diagnosis is always shown and never replaced. The HTTP call has not been exercised against a live endpoint.

## Known state of the HAL files (v0.1.0)

`hal/base.py`, `hal/sim.py`, `hal/linux.py`, `hal/coproc.py`, `models.py` and the CLI were rewritten on 2026-11-11 (see `CHANGELOG.md`). The simulator and protocol code are covered by the test suite. `hal/linux.py` imports and constructs but has not been run against a network: its first run on a Linux PC is its first test.
