"""The unit's side of the Bluetooth link: handshake, authentication, and a bridge to the engine's API.

`Peripheral` is transport-independent.  The code that talks to a Bluetooth stack (BlueZ over D-Bus on the
device) calls `on_connect`, `on_write` and `on_disconnect`, and supplies `notify` to send a frame on the TX
characteristic.  That adapter is NOT written: this module is the part that can be tested without a radio.

The bridge forwards requests to the engine's own HTTP API on loopback, so the phone gets exactly what the
touch screen gets, through the same code.  Only paths under /api/ are forwarded.  A few paths under /ble/
are answered here: enrolling a phone (only in pairing mode), listing phones, and revoking one.

Who may connect
---------------
Every unit has a *provisioning secret* (16 bytes, printed as a QR code on its label).  A new phone
connects in pairing mode, which works only while the technician holds the unit's button for 6 seconds (the
unit's physical gate), authenticates with that secret, and may do exactly one thing: enroll.  Enrolling gives the phone
its own random secret, which it keeps and uses for every later connection.  A phone can be revoked
without touching the others, and a photo of the label is not enough to connect.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

from . import protocol as P

Engine = Callable[[str, str, bytes], "tuple[int, int, bytes]"]    # (method, path, body) -> (status, ctype, body)

AUTH_FAILURES_BEFORE_LOCKOUT = 3
LOCKOUT_S = 30.0


# --- secrets -------------------------------------------------------------------------------------
class SecretStore:
    """The provisioning secret and the enrolled phones' secrets.  In memory; see JsonSecretStore."""

    MAX_PHONES = 8

    def __init__(self, provisioning_secret: bytes, phones: dict | None = None, rng=os.urandom):
        if len(provisioning_secret) != 16:
            raise ValueError("the provisioning secret is 16 bytes")
        self.provisioning = bytes(provisioning_secret)
        self.phones: dict[int, dict] = {int(k): dict(v) for k, v in (phones or {}).items()}
        self._rng = rng

    def secret_for(self, mode: int, phone_id: int) -> bytes | None:
        if mode == P.MODE_PAIRING:
            return self.provisioning
        p = self.phones.get(phone_id)
        return bytes.fromhex(p["secret"]) if p else None

    def enroll(self, label: str) -> tuple[int, bytes]:
        if len(self.phones) >= self.MAX_PHONES:
            raise ValueError(f"{self.MAX_PHONES} phones are already enrolled: revoke one first")
        while True:
            pid = int.from_bytes(self._rng(4), "big")
            if pid and pid not in self.phones:
                break
        secret = self._rng(16)
        self.phones[pid] = dict(secret=secret.hex(), label=label[:40], created=int(time.time()))
        self._changed()
        return pid, secret

    def revoke(self, phone_id: int) -> bool:
        gone = self.phones.pop(phone_id, None) is not None
        if gone:
            self._changed()
        return gone

    def listing(self) -> list[dict]:
        return [dict(id=f"{k:08x}", label=v.get("label", ""), created=v.get("created"))
                for k, v in sorted(self.phones.items())]

    def _changed(self) -> None:
        pass


class JsonSecretStore(SecretStore):
    """Keeps the secrets in a JSON file readable only by its owner."""

    def __init__(self, path: str, provisioning_secret: bytes | None = None, rng=os.urandom):
        self.path = path
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            super().__init__(bytes.fromhex(d["provisioning"]), {int(k, 16): v for k, v in d.get("phones", {}).items()}, rng)
        except FileNotFoundError:
            if provisioning_secret is None:
                raise
            super().__init__(provisioning_secret, None, rng)
            self._changed()

    def _changed(self) -> None:
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(dict(provisioning=self.provisioning.hex(),
                           phones={f"{k:08x}": v for k, v in self.phones.items()}), f)
        os.replace(tmp, self.path)


# --- the bridge to the engine --------------------------------------------------------------------
def safe_api_path(path: str) -> bool:
    """Only /api/... with no way to reach another host or climb out of it."""
    if not path.startswith("/api/") or len(path) > P.MAX_PATH or any(c.isspace() or ord(c) < 32 for c in path):
        return False
    low = path.lower()
    if "\\" in path or "%2e" in low or "%2f" in low or "%5c" in low or "%00" in low:
        return False
    u = urllib.parse.urlsplit(path)
    return not u.scheme and not u.netloc and not any(s in (".", "..") for s in u.path.split("/")[1:])


def _ctype_code(content_type: str) -> int:
    return {"application/json": P.CT_JSON, "text/csv": P.CT_CSV, "application/pdf": P.CT_PDF,
            "text/plain": P.CT_TEXT}.get(content_type, P.CT_BINARY)


def http_engine(base_url: str, timeout: float = 120.0) -> Engine:
    """An engine caller that makes real HTTP requests to the engine's API (on the device: 127.0.0.1)."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # loopback: never via a proxy

    def call(method: str, path: str, body: bytes) -> tuple[int, int, bytes]:
        req = urllib.request.Request(base_url.rstrip("/") + path, data=body if method == "POST" else None,
                                     method=method, headers={"Content-Type": "application/json"} if body else {})
        try:
            with opener.open(req, timeout=timeout) as r:
                status, ctype, data = r.status, r.headers.get_content_type(), r.read(P.MAX_MESSAGE)
        except urllib.error.HTTPError as e:
            status, ctype, data = e.code, e.headers.get_content_type(), e.read(P.MAX_MESSAGE)
        except (urllib.error.URLError, OSError) as e:
            return 502, P.CT_JSON, json.dumps({"error": f"the engine is not reachable: {e}"}).encode()
        if len(data) >= P.MAX_MESSAGE - 1024:
            return 502, P.CT_JSON, json.dumps({"error": "the response is too large for the Bluetooth link"}).encode()
        return status, _ctype_code(ctype), data
    return call


def _json(status: int, obj, req_id: int) -> P.Response:
    return P.Response(req_id, status, P.CT_JSON, json.dumps(obj).encode())


# --- the peripheral ------------------------------------------------------------------------------
class Peripheral:
    def __init__(self, store: SecretStore, engine: Engine, notify: Callable[[bytes], None], *,
                 unit_id: str, model: str = "NetScope X0", fw: str = "0",
                 pairing_mode: Callable[[], bool] = lambda: False, disconnect: Callable[[], None] = lambda: None,
                 executor=None, rng=os.urandom, clock=time.monotonic, att_mtu: int = P.DEFAULT_ATT_MTU):
        self.store, self.engine, self.notify, self.disconnect = store, engine, notify, disconnect
        self.unit_id, self.model, self.fw, self.pairing_mode = unit_id, model, fw, pairing_mode
        self._submit = executor.submit if executor else (lambda fn, *a: fn(*a))
        self._rng, self._clock, self._transport_mtu = rng, clock, att_mtu
        self._tx_lock = threading.Lock()
        self._fails, self._locked_until = 0, 0.0
        self.on_connect(att_mtu)

    # -- what the Bluetooth adapter calls
    def info(self) -> bytes:
        """The INFO characteristic: identity only, readable without authenticating."""
        return json.dumps(dict(p=P.VERSION, model=self.model, id=self.unit_id, fw=self.fw,
                               pairing=bool(self.pairing_mode())), separators=(",", ":")).encode()

    def on_connect(self, att_mtu: int = P.DEFAULT_ATT_MTU) -> None:
        self._transport_mtu = att_mtu
        self.session: P.Session | None = None
        self.mode, self.mtu, self.peer_caps = P.MODE_NORMAL, att_mtu, 0
        self._reasm = P.Reassembler()

    def on_disconnect(self) -> None:
        self.on_connect(self._transport_mtu)

    def on_write(self, data: bytes) -> None:
        try:
            if not data:
                raise P.ProtocolError(P.ERR_PROTOCOL, "empty frame")
            kind = data[0] >> 4
            if kind == P.KIND_CONTROL:
                self._hello(P.decode_control(data))
            elif kind == P.KIND_DATA and self.session is not None:
                sealed = self._reasm.feed(data)
                if sealed is not None:
                    self._message(sealed)
            else:
                raise P.ProtocolError(P.ERR_PROTOCOL, "data before HELLO" if kind == P.KIND_DATA else "unknown frame kind")
        except P.ProtocolError as e:
            self._fail(e)

    def send_event(self, topic: str, body: bytes = b"") -> bool:
        """Push an event to an authenticated phone.  False if there is nobody to send it to."""
        if self.session is None or self.mode != P.MODE_NORMAL:
            return False
        self._send(P.encode_event(P.Event(topic, body), bool(self.peer_caps & P.CAP_DEFLATE)))
        return True

    # -- internals
    def _fail(self, e: P.ProtocolError) -> None:
        try:
            self.notify(P.encode_error(e.code, e.detail))
        finally:
            self.disconnect()
            self.on_connect(self._transport_mtu)

    def _hello(self, h) -> None:
        if not isinstance(h, P.Hello) or self.session is not None:
            raise P.ProtocolError(P.ERR_PROTOCOL, "unexpected control frame")
        if self._clock() < self._locked_until:
            raise P.ProtocolError(P.ERR_BUSY, "too many failed attempts")
        if h.version != P.VERSION:
            raise P.ProtocolError(P.ERR_VERSION, f"this unit speaks version {P.VERSION}")
        if h.mode == P.MODE_PAIRING and not self.pairing_mode():
            raise P.ProtocolError(P.ERR_NOT_PAIRING, "hold the button for 6 seconds")
        if h.mode not in (P.MODE_NORMAL, P.MODE_PAIRING):
            raise P.ProtocolError(P.ERR_PROTOCOL, "unknown mode")
        mtu = min(h.max_mtu, self._transport_mtu, P.MAX_ATT_MTU)
        P.chunk_size(mtu)                                                      # raises if below the minimum
        # An unknown phone gets a normal-looking reply and fails at its first message, so the reply does
        # not say which phone ids are enrolled.
        secret = self.store.secret_for(h.mode, h.phone_id) or self._rng(16)
        nonce_d = self._rng(16)
        self.session = P.Session(secret, h.nonce, nonce_d, "peripheral")
        self.mode, self.mtu, self.peer_caps = h.mode, mtu, h.caps
        self.notify(P.encode_hello_ack(P.HelloAck(P.VERSION, P.CAP_DEFLATE, mtu, nonce_d)))

    def _message(self, sealed: bytes) -> None:
        try:
            plain = self.session.open(sealed)
        except P.ProtocolError as e:
            if e.code == P.ERR_AUTH:
                self._fails += 1
                if self._fails >= AUTH_FAILURES_BEFORE_LOCKOUT:
                    self._locked_until, self._fails = self._clock() + LOCKOUT_S, 0
            raise
        self._fails = 0
        msg = P.decode_message(plain)
        if not isinstance(msg, P.Request):
            raise P.ProtocolError(P.ERR_PROTOCOL, "only requests are accepted")
        session = self.session
        self._submit(self._serve, session, msg)

    def _serve(self, session: P.Session, req: P.Request) -> None:
        try:
            resp = self._route(req)
        except Exception as e:                                               # never leave the phone waiting
            resp = _json(500, {"error": f"{type(e).__name__}: {e}"}, req.req_id)
        if self.session is session:                                          # the phone may have gone meanwhile
            self._send(P.encode_response(resp, bool(self.peer_caps & P.CAP_DEFLATE)))

    def _send(self, plain: bytes) -> None:
        with self._tx_lock:
            for frame in P.fragment(self.session.seal(plain), self.mtu):
                self.notify(frame)

    def _route(self, req: P.Request) -> P.Response:
        rid, path = req.req_id, req.path
        if self.mode == P.MODE_PAIRING:                                      # a pairing session may only enroll
            if (req.method, path) != ("POST", "/ble/enroll"):
                return _json(403, {"error": "this connection may only enroll"}, rid)
            try:
                label = str(json.loads(req.body or b"{}").get("label", "phone"))
            except (ValueError, AttributeError):
                return _json(400, {"error": "body must be JSON"}, rid)
            try:
                pid, secret = self.store.enroll(label)
            except ValueError as e:
                return _json(409, {"error": str(e)}, rid)
            return _json(200, dict(phone_id=f"{pid:08x}", secret=secret.hex(), unit_id=self.unit_id), rid)
        if path == "/ble/phones" and req.method == "GET":
            return _json(200, self.store.listing(), rid)
        if path.startswith("/ble/phones/") and req.method == "DELETE":
            try:
                gone = self.store.revoke(int(path.rsplit("/", 1)[1], 16))
            except ValueError:
                return _json(400, {"error": "bad phone id"}, rid)
            return _json(200 if gone else 404, dict(revoked=gone), rid)
        if safe_api_path(path):
            status, ctype, body = self.engine(req.method, path, req.body)
            return P.Response(rid, status, ctype, body)
        return _json(403, {"error": "path not allowed"}, rid)
