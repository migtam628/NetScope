# 17 - Bluetooth LE link protocol (version 1)

How a NetScope unit and the phone app talk over Bluetooth LE. It exists so the screenless **X0** can be driven from a phone, and it also lets an X1 or X2 with a radio be driven the same way.

**Status: designed, implemented in Python and JavaScript, tested in memory. Not tested over a radio, not reviewed by anyone else.**

| What | State |
|---|---|
| Wire format, crypto, pairing, bridge to the engine | Written (`firmware/netscope/ble/`, `app/www/ble/`) and tested in memory: 155 unit tests, shared test vectors, and a live conversation between the JavaScript phone code and the Python unit |
| The GATT service on a real radio (BlueZ on the CM5, or the module's firmware) | **Not written.** Only specified below |
| Web Bluetooth, Android and iOS BLE plugins | **Not tested on any phone** |
| Throughput, range, reconnect behaviour | **Not measured.** Needs hardware (see the verification plan, BLE-1 to BLE-6) |
| Security | A design by its author. **Needs an independent review before anyone relies on it** |

## Why there is a layer of its own

Bluetooth LE can already encrypt a link, but a unit with no screen and no keyboard can only do "Just Works" pairing, which does not defend against someone in the middle. So this protocol does not depend on the radio's pairing. It authenticates and encrypts every message itself, with a secret that is **not** exchanged over the air. The radio's own encryption, if the phone's operating system turns it on, is an extra layer and nothing more.

The messages are deliberately the same ones the touch screen sends to the engine's HTTP API (`GET /api/info`, `POST /api/jobs`, and so on). The phone app is the same user interface as the X1's, with its `fetch()` calls going over Bluetooth instead of HTTP. Nothing in the engine knows or cares which one is asking.

## Layers

```
 phone app (the touch UI)      fetch('/api/jobs', ...)
        |                              ^
   REQ / RES / EVT messages            |         what to say
        |                              |
   sealed (AES-256-GCM)                |         who may say it
        |                              |
   fragments, at most ATT_MTU - 3      |         how it fits in a radio packet
        |                              |
   GATT: RX write / TX notify          |         Bluetooth LE
```

## GATT

One primary service. The 128-bit identifiers are custom (`4e53` is "NS"), not assigned by the Bluetooth SIG.

| Name | UUID | Properties | Use |
|---|---|---|---|
| Service | `4e530001-6d0a-4b0f-9d27-7c3d5a9e1b00` | | advertised |
| RX | `4e530002-...` | write, write without response | phone to unit |
| TX | `4e530003-...` | notify | unit to phone |
| INFO | `4e530004-...` | read | identity, no secret needed |

* The unit advertises the service UUID and the local name `NetScope-XXXX` (the last four characters of its serial number).
* INFO is JSON, for example `{"p":1,"model":"NetScope X0","id":"NSX0-0001","fw":"0.1.0","pairing":false}`. `p` is the protocol version, `pairing` says whether the unit is currently accepting new phones. It says nothing that a person holding the unit could not read off its label.
* The phone must ask for an ATT MTU of at least **64** (every current Android and iOS device negotiates 185 or more). With less, the unit refuses the connection. The unit accepts **one phone at a time**.
* Write without response is used for RX, so the phone must not send faster than the radio drains (the transport layer paces it).

## Frames

Each write or notification carries one frame, at most `ATT_MTU - 3` bytes. The first byte is `kind << 4 | low`.

**Control frames (kind 0, not encrypted):**

| low | Name | Bytes after the first |
|---|---|---|
| 1 | HELLO (phone to unit) | `version u8, caps u8, mode u8, phone_id u32, max_mtu u16, nonce_c [16]` |
| 2 | HELLO_ACK (unit to phone) | `version u8, caps u8, mtu u16, nonce_d [16]` |
| 3 | ERROR (unit to phone) | `code u8, text` (at most 40 bytes of UTF-8) |

* `caps` bit 0 = "I can decompress": the other side may compress bodies it sends me.
* `mode` 0 = normal, 1 = pairing.
* `mtu` in HELLO_ACK is the smaller of the phone's `max_mtu` and what the unit's radio negotiated. Both sides cut their frames to it.
* All integers are big-endian.

**Data frames (kind 1):** `byte0 = 0x10 | flags`, then `seq u16`, then payload. `flags`: START = 1, END = 2. A message of one frame has both. The sequence number starts at 0 for each message and must rise by one; a gap, a repeat, or a frame without a start ends the connection with `ERR_LOST`. A message that grows past 1 MiB ends it with `ERR_TOO_LARGE`.

Everything a data frame carries is the **sealed** message below, cut into pieces.

## Handshake and keys

```
phone                                         unit
  | HELLO(version, caps, mode, phone_id, nonce_c) |
  |---------------------------------------------->|   unit picks the secret (below), makes nonce_d
  |        HELLO_ACK(version, caps, mtu, nonce_d) |
  |<----------------------------------------------|
  |  both derive the two keys; nothing is proven yet
  | sealed REQ ---------------------------------->|   the first message that opens proves the phone
  |<----------------------------------- sealed RES|   the first reply that opens proves the unit
```

* The **secret** (16 bytes) is the phone's own enrolled secret in normal mode, or the unit's *provisioning secret* in pairing mode.
* `key_c2d = HKDF-SHA256(secret, salt = nonce_c || nonce_d, info = "netscope-ble-v1 c2d", 32 bytes)` and the same with `"... d2c"` for `key_d2c`. (RFC 5869. Checked against its published test vectors.)
* **A unit does not say whether a `phone_id` is enrolled.** For an unknown phone it answers HELLO normally, with a random secret, and the phone fails at its first message. So an eavesdropper cannot probe which ids exist.
* No secret crosses the air: HELLO and HELLO_ACK carry only nonces and public settings.

## Sealing

Every message (not every fragment) is sealed with AES-256-GCM:

```
sealed = counter (8 bytes) || ciphertext || tag (16 bytes)
nonce  = direction (1 byte: 0 phone-to-unit, 1 unit-to-phone) || 000000 || counter (8 bytes)
aad    = "NS1" || direction || counter
```

* Each direction has its own key and its own counter, starting at 0.
* The receiver accepts a message only if its counter is **higher than the last one it accepted**. A replayed, repeated or reordered message is refused.
* A message that fails to open ends the connection. Three failures in a row, across connections, lock the unit out of new connections for 30 seconds (`ERR_BUSY`).
* A new connection means new nonces, so new keys; counters restart safely.

## Messages (inside the seal)

| Type | Layout |
|---|---|
| REQ = 1 | `1, req_id u16, method u8 (1 GET, 2 POST, 3 DELETE), flags u8, path_len u16, path (UTF-8), body` |
| RES = 2 | `2, req_id u16, status u16, ctype u8, flags u8, body` |
| EVT = 3 | `3, topic_len u8, topic (UTF-8), flags u8, body` |

* `ctype`: 0 JSON, 1 CSV, 2 PDF, 3 binary, 4 plain text. `flags` bit 0 = the body is compressed.
* Compression is zlib (RFC 1950), which is what `CompressionStream("deflate")` in a browser produces. It is used for bodies of 200 bytes or more, only if it makes them smaller, and only if the other side said it can decompress. Decompression stops at 1 MiB, so a small message cannot expand into a large one.
* `req_id` is chosen by the phone (1 to 65535, wrapping). Several requests can be in flight; replies may come back in any order.
* EVT is for things the unit says on its own (a key pressed, a link coming up, a job finishing). They go only to an authenticated phone in normal mode.

## Pairing a new phone

1. The technician **holds the unit's button for 6 seconds** (the unit has to be on; a 3 second hold would switch it off). The light ring breathes blue and the BT light blinks fast for **2 minutes**, and INFO reports `"pairing": true`. This is the physical gate: nobody can add a phone without touching the unit.
2. The app scans the QR code on the unit's label. It holds the *provisioning secret* (16 bytes) and the unit id.
3. The app connects in **pairing mode** using that secret. A pairing connection may do **one thing**, `POST /ble/enroll {"label": "..."}`. Everything else answers 403.
4. The unit makes a random 16-byte secret and a random non-zero 32-bit `phone_id`, stores them, and returns them in the reply. The app keeps them in the phone's secure storage (Keychain on iOS, Keystore on Android).
5. Every later connection is a **normal** connection with that `phone_id` and secret. The label secret no longer opens anything in normal mode, so a photo of the label is not enough to connect.

Eight phones at most. `GET /ble/phones` lists them (label and date, never secrets). `DELETE /ble/phones/<id>` removes one, effective immediately. A lost phone is revoked from another enrolled phone, or from the unit.

If the label is lost or leaked, the provisioning secret can be regenerated at the unit (a service function, not designed yet). The secrets are kept in a file only the engine's user can read; on a production unit they belong in the compute module's secure storage, which is not designed.

## What the bridge allows

The unit forwards a request to the engine's own HTTP API on 127.0.0.1 only if its path starts with `/api/` and does not contain whitespace, control characters, `..`, `.` segments, backslashes, or percent-encoded dots, slashes or NULs. Anything else is `403`. So an enrolled phone can do **exactly what the touch screen can do**, including the actions that need the on-screen "I am authorised" confirmation, and nothing the engine's API does not already offer. Bluetooth makes the engine reachable from a phone; it does not make it reachable from anywhere else.

## Errors

| Code | Meaning | When |
|---|---|---|
| 1 | unsupported protocol version | HELLO with another version |
| 2 | authentication failed | a message did not open, or was replayed |
| 3 | busy | locked out after repeated failures |
| 4 | protocol error | malformed frame or message, MTU below 64, data before HELLO |
| 5 | message too large | over 1 MiB sealed, or a decompression bomb |
| 6 | a fragment was lost | gap, repeat or orphan fragment |
| 7 | not in pairing mode | pairing HELLO while the window is closed |
| 8 | request not allowed | reserved |

On any error the unit sends an ERROR frame, then hangs up. The phone reconnects.

## What this protects against, and what it does not

**Does:** reading or changing traffic by someone in range (every message is authenticated and encrypted); replaying a recording; a stranger with a photo of the label (needs the button held on the unit to enrol); a lost phone (revoke it); guessing (128-bit secrets, lock-out after 3 failures); a fake unit (it cannot make a message the phone will accept without the secret).

**Does not:**
* **Forward secrecy.** The keys come from long-lived secrets. If a phone's secret leaks, an eavesdropper who recorded earlier sessions can read them.
* **Hide that a unit is there.** The advertisement and INFO are public. Traffic volume and timing are visible.
* **Stop jamming**, or a denial of service by someone holding the single connection slot.
* **Protect a phone that is itself compromised.**
* **Replace review.** It uses standard parts (HKDF, AES-GCM) in an arrangement of its own. That arrangement has been written and tested by one author. Before this is trusted with a customer network, have a cryptographer read it.

## Throughput

**Not measured.** A report PDF is on the order of 100 kB and the touch UI's JSON replies are small; the protocol compresses and fragments to fit. Real throughput depends on the phone, the connection interval, the 2M PHY and data-length extension, and has to be measured on hardware. Verification items BLE-1 to BLE-6 in `09-verification-plan.md` are for exactly that.

## The unit's side on real hardware (specification only)

`netscope/ble/peripheral.py` is transport-independent. A small adapter has to:

1. Register the GATT service and characteristics above (BlueZ over D-Bus on the CM5, via `bluez-peripheral` or a direct D-Bus binding; or the firmware of a BLE module).
2. Advertise the service UUID with the name `NetScope-XXXX`; allow one connection.
3. On a write to RX call `Peripheral.on_write(data)`. Pass the ATT MTU to `Peripheral(att_mtu=...)` after it is negotiated, and call `on_connect` / `on_disconnect` with the link's events.
4. Give `Peripheral` a `notify` function that sends one frame on TX, and an `executor` so slow requests do not block the radio thread.
5. Provide `pairing_mode()` (true for 2 minutes after the button is held for 6 seconds), the unit id and a `JsonSecretStore` in a private location.

None of that is written or tested. On a phone, the app has the matching three jobs: scan for the service, negotiate the MTU, and give `Central.feed()` every notification.

## Tests

* `firmware/tests/test_ble.py` - 155 tests: framing, sealing (every single-bit flip), replay, compression and decompression bombs, pairing, enrolment limits, revocation, lock-out, forged replies, the bridge's path filter, and the real engine API (simulator) driven over the link end to end (job, report, CSV, PDF, speed test).
* `firmware/tests/test_ble_vectors.py` and `app/test/ble-vectors.mjs` - one set of bytes (`vectors.json`, written by `python -m netscope.ble.vectors`) that both implementations must produce and read.
* `firmware/tests/test_ble_interop.py` - the JavaScript phone code under Node against the Python unit, frame by frame over pipes, at ATT MTUs 64, 185 and 517.

All of these prove the **protocol** and its two implementations. None of them is a radio.
