# NetScope phone app

**Concept. Not built or tested on a phone, a real unit, or a radio.** What has run: the web app in Chrome against a simulated unit over a WebSocket, the Bluetooth protocol code on both sides, and the native wrapper's JavaScript bundled (not run). See `docs/18-phone-app.md` for what that does and does not show.

One web app for Android and iOS. It is the unit's own touch interface (`firmware/ui`, copied at build time, never forked) running inside a shell that finds the unit, pairs with it, and carries every `/api/` request over the Bluetooth LE link of `docs/17-ble-protocol.md`. The X0 has no screen, so this is its only interface; it works with the X1 and X2 as well.

## Layout

| Path | What |
|---|---|
| `www/` | The shell: unit list, add by label (QR or typed), pairing, connect, session, phone list and revoke. Plain ES modules, no framework. |
| `www/ble/` | The protocol in JavaScript (`protocol.js`, `central.js`), tested against the Python unit. |
| `www/transports/` | `simulated.js` (WebSocket to `python -m netscope.ble.simserver`), `webbluetooth.js` (Chrome on desktop and Android). |
| `native/capacitor-entry.js` | The Capacitor transport and "save a report" (Filesystem + Share). Bundled by `node build.mjs --native`. |
| `native/patch-platforms.mjs` | Adds the Bluetooth permissions to the generated Android manifest and iOS `Info.plist`. Idempotent. |
| `build.mjs` | Builds `dist/` from `www/` + `../firmware/ui`. |
| `capacitor.config.json` | Placeholder app id `com.example.netscope`. **Change it before building** (the id is permanent once an app is published). |
| `test/` | Node tests: shared protocol vectors, JS-against-Python interop, the patch script. Run by pytest (`firmware/tests/test_ble_*.py`, `test_phone_app.py`). |

## Try it without a unit

```sh
cd app && npm ci && node build.mjs          # Node 22 or newer
cd ../firmware && pip install -e ".[dev]"
python -m netscope.ble.simserver            # prints a URL; open it in Chrome
```

The page connects to a simulated unit: the real protocol code, the real engine on the simulator hardware layer, a WebSocket in place of the radio. Everything it measures is modelled. The page has buttons for the two things a person does to a real unit (read the label, hold the button for 6 seconds).

## Make the Android and iOS projects

Needs Node 22 or newer (Capacitor 8; Capacitor 9's tools need Node 24, so the app is pinned to 8). The `android/` and `ios/` folders are generated, not committed.

```sh
cd app
npm ci
node build.mjs --native
npx cap add android && npx cap add ios
node native/patch-platforms.mjs
npx cap sync
```

CI runs exactly this on Linux. **Nothing past `cap sync` has been done:** no Gradle build, no Xcode build, no signing, no phone. Open the projects with `npx cap open android` / `npx cap open ios`. Building for iOS needs a Mac and an Apple developer account; installing on a phone needs signing in both systems.

What the native code relies on, checked against the packages' type definitions and not run: `@capacitor-community/bluetooth-le` 8.4 (`requestDevice`, `connect`, `getMtu`, `startNotifications`, `writeWithoutResponse`, `read`), `@capacitor/filesystem` 8 and `@capacitor/share` 8.

## Known limits

- **Web Bluetooth cannot read or set the MTU**, so that transport assumes 185 bytes (the protocol needs 64 or more). The native transport reads it.
- **Secrets are kept in `localStorage` on the web** and the page says so. The native shell is meant to use the operating system's secure storage; that is **not written yet**, so a native build today would also use `localStorage`.
- **iOS background Bluetooth, reconnection after the phone sleeps, and long transfers** are unexamined.
- **The protocol's security design has had no independent review** (`docs/17-ble-protocol.md`).
- The app does not scan for units: it asks the system's own device picker for a device advertising the NetScope service.
