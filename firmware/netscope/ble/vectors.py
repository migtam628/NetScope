"""Test vectors for the Bluetooth link: the bytes both implementations must agree on.

`python -m netscope.ble.vectors` rewrites vectors.json.  Python's tests check that the committed file is
what `build()` produces, and the JavaScript port (app/www/ble/protocol.js) is checked against the same
file by app/test/ble-vectors.mjs, so a change to the wire format cannot reach one side only.

Compressed bodies are kept apart in "compressed_samples": different zlib builds compress the same bytes
differently, so those are checked by decompressing, not by comparing bytes.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from . import protocol as P

PATH = Path(__file__).with_name("vectors.json")

SECRET = bytes(range(16))
NONCE_C = bytes(range(0x10, 0x20))
NONCE_D = bytes(range(0x20, 0x30))


def _req(rid, method, path, body=b""):
    return P.Request(rid, method, path, body)


def messages() -> list[tuple[str, object]]:
    rows = [{"port": "A", "state": "up", "speed": 1000}, {"port": "B", "state": "down", "speed": 0}]
    return [
        ("request_get", _req(1, "GET", "/api/info")),
        ("request_post_json", _req(2, "POST", "/api/jobs", b'{"tool":"speedtest","params":{"seconds":8}}')),
        ("request_delete", _req(3, "DELETE", "/api/reports/ab12")),
        ("request_unicode_path", _req(65535, "GET", "/api/reports/ñandú")),
        ("response_json", P.Response(1, 200, P.CT_JSON, json.dumps({"ok": True}).encode())),
        ("response_404", P.Response(7, 404, P.CT_JSON, b'{"error":"no such job"}')),
        ("response_csv", P.Response(9, 200, P.CT_CSV, b"job,test,status\r\nWO-1,Cable Test,PASS\r\n")),
        ("response_pdf_stub", P.Response(10, 200, P.CT_PDF, b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")),
        ("response_empty", P.Response(11, 204, P.CT_TEXT, b"")),
        ("event_link", P.Event("link", json.dumps(rows[0]).encode())),
        ("event_unicode_topic", P.Event("batería", b"{}")),
    ]


def _fields(m) -> dict:
    if isinstance(m, P.Request):
        return dict(type="req", req_id=m.req_id, method=m.method, path=m.path, body=m.body.hex())
    if isinstance(m, P.Response):
        return dict(type="res", req_id=m.req_id, status=m.status, ctype=m.ctype, body=m.body.hex())
    return dict(type="evt", topic=m.topic, body=m.body.hex())


def _encode(m, compress=False) -> bytes:
    return (P.encode_request if isinstance(m, P.Request) else
            P.encode_response if isinstance(m, P.Response) else P.encode_event)(m, compress)


def build() -> dict:
    """Everything except compressed bytes.  Deterministic."""
    c2d, d2c = P.derive_keys(SECRET, NONCE_C, NONCE_D)
    central = P.Session(SECRET, NONCE_C, NONCE_D, "central")
    unit = P.Session(SECRET, NONCE_C, NONCE_D, "peripheral")

    msgs = messages()
    encoded = [(n, m, _encode(m)) for n, m in msgs]

    sealed = []
    for name, m, plain in encoded:
        if isinstance(m, P.Request):
            sealed.append(dict(dir="c2d", name=name, plain=plain.hex(), sealed=central.seal(plain).hex()))
        else:
            sealed.append(dict(dir="d2c", name=name, plain=plain.hex(), sealed=unit.seal(plain).hex()))

    hello = P.Hello(1, P.CAP_DEFLATE, P.MODE_PAIRING, 0xDEADBEEF, 517, NONCE_C)
    ack = P.HelloAck(1, P.CAP_DEFLATE, 185, NONCE_D)
    control = [
        dict(name="hello", type="hello", version=1, caps=1, mode=1, phone_id=0xDEADBEEF, max_mtu=517,
             nonce=NONCE_C.hex(), hex=P.encode_hello(hello).hex()),
        dict(name="hello_ack", type="hello_ack", version=1, caps=1, mtu=185, nonce=NONCE_D.hex(),
             hex=P.encode_hello_ack(ack).hex()),
        dict(name="error_busy", type="error", code=P.ERR_BUSY, detail="later",
             hex=P.encode_error(P.ERR_BUSY, "later").hex()),
    ]

    long_sealed = bytes((i * 13 + 5) % 256 for i in range(400))
    fragments = [dict(mtu=mtu, sealed=long_sealed.hex(), frames=[f.hex() for f in P.fragment(long_sealed, mtu)])
                 for mtu in (64, 185, 517)]

    return dict(
        format="netscope-ble-vectors", protocol_version=P.VERSION,
        secret=SECRET.hex(), nonce_c=NONCE_C.hex(), nonce_d=NONCE_D.hex(),
        keys=dict(c2d=c2d.hex(), d2c=d2c.hex()),
        control=control,
        fragments=fragments,
        messages=[dict(name=n, hex=p.hex(), fields=_fields(m)) for n, m, p in encoded],
        sealed=sealed,
    )


def compressed_samples() -> list[dict]:
    """Messages whose bodies Python compressed.  The JS side must decode them to the same fields."""
    body = json.dumps([{"port": f"P{i}", "state": "up", "speed": 1000} for i in range(120)]).encode()
    out = []
    for m in (P.Response(21, 200, P.CT_JSON, body), _req(22, "POST", "/api/echo", body * 2),
              P.Event("report", body)):
        packed = _encode(m, True)
        assert packed[-len(m.body):] != m.body                      # it really was compressed
        out.append(dict(hex=packed.hex(), fields=_fields(m), plain_hex=_encode(m).hex()))
    return out


def render() -> str:
    d = build()
    d["compressed_samples"] = compressed_samples()
    return json.dumps(d, indent=1) + "\n"


def main() -> int:
    PATH.write_text(render(), encoding="utf-8", newline="\n")
    print(f"wrote {PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
