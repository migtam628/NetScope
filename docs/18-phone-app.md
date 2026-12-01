# 18 - The phone app (concept)

**Status: a web app that has run in Chrome against a simulated unit. It has not run on a phone, over Bluetooth, or against a real NetScope.** This page says what it is, what has been checked, and what has not.

The app is how an X0 (no screen) is used, and it works with the X1 and X2 as well. It is the unit's own touch interface (`firmware/ui`) inside a shell that finds the unit, pairs with it and carries every request over the Bluetooth LE link of [docs/17](17-ble-protocol.md). Because the interface is copied at build time and not forked, a change to the touch screen reaches the phone on the next build, and everything the unit can do from its screen, including Speed Test, is in the app.

## What a technician sees

1. **Your units**: the list of units this phone has paired with.
2. **Add a unit**: read the QR code on the label (or type the code printed under it), hold the unit's button for 6 seconds so it opens its two-minute pairing window (the ring breathes blue), choose the unit in the phone's own Bluetooth chooser. The phone enrols and keeps its own secret; the label's secret is only used for that one step.
3. **Connect**: the same screens as the X1's touch screen (Auto Diagnose, Port Check, Cable Test, Fiber, Speed Test, Reports and the rest), at the phone's size.
4. **Reports**: PDF, CSV and JSON exports are saved through the phone's share sheet (native build) or downloaded (web).
5. **Unit menu**: the phones paired with this unit, removing this phone, forgetting the unit.

The unit also pushes events (a link going up or down) to the phone while connected.

## Speed Test

The speed test runs **on the unit**, over the unit's own network connection, and the phone only starts it and shows the result. It measures the unit's Ethernet path to the internet or to a LAN peer, not the phone's Wi-Fi or mobile data, and the Bluetooth link is not part of the measurement. Details and limits are in docs/13.

## What has been checked, and how

| Claim | Evidence | Not shown |
|---|---|---|
| The Bluetooth protocol works between the JavaScript phone and the Python unit | Shared vectors, and a JS phone against the real `Peripheral` frame by frame at MTUs 64, 185 and 517 (`test_ble_interop.py`) | Any radio |
| The app pairs, connects, runs tools, downloads a PDF report, survives a lost link, shows a revoked phone as such | 9 browser tests (`test_phone_app.py`): Chrome, the real app, the real unit code with the engine on the simulator hardware layer, WebSocket in place of the radio | A phone, Bluetooth, a real unit |
| The native wrapper makes the calls it should | `app/test/capacitor-transport.mjs` against a **fake** plugin; fails when write ordering, the MTU cap or the frame copy is broken | The real plugin's behaviour on Android or iOS |
| The Android and iOS projects can be generated and given Bluetooth permissions | `npx cap add`, `native/patch-platforms.mjs` (tested for idempotence), `npx cap sync`; run in CI on Linux | A Gradle build, an Xcode build, signing, an install |
| The measurements shown | They come from the simulator and are modelled | Everything about real networks |

## Not done

- **No build on a phone, ever.** Not an APK, not an IPA, not an install. iOS needs a Mac and an Apple developer account.
- **The native plugin's MTU on iOS** and on older Android versions is unverified. The protocol needs an ATT MTU of at least 64 and sizes its frames from what the plugin reports.
- **Secure storage is not written.** The unit's per-phone secret is held in `localStorage` (web) and would be in the native build too. A real build needs the operating system's keychain or keystore. The unit list says so while the secrets are kept this way.
- **Throughput is unmeasured.** How long a report takes to arrive is not known: nobody has timed one over the radio. BLE-2 in docs/09 measures it, and no figure is claimed before that.
- **Background and reconnect behaviour** (iOS especially) is unexamined (BLE-3 in docs/09), and the Web Bluetooth transport cannot reconnect without the browser's chooser.
- **Store listings, app id, signing identity, privacy text, icons**: none of it exists. `com.example.netscope` is a placeholder.
- **The security design of the link has had no independent review.**

## Files

`app/` (README there), `firmware/netscope/ble/` (the unit side and `simserver.py`), tests in `firmware/tests/test_phone_app.py`, `test_ble*.py`, and `app/test/`.
