"""NetScope Bluetooth LE link protocol, version 1: the reference implementation.

This is the single definition of the bytes that cross the air between a NetScope unit (the peripheral)
and the phone app (the central).  `app/www/ble/protocol.js` is a port of it, and
`firmware/netscope/ble/vectors.json` holds test vectors that both must reproduce.  The prose
specification is docs/17-ble-protocol.md.

Layers, bottom to top
---------------------
GATT   One service, three characteristics: RX (central writes), TX (peripheral notifies), INFO (read).
Frames Each GATT write or notification carries one frame, at most ATT_MTU - 3 bytes.  A *message* is
       split into frames and put back together on the other side.
Crypto After a plaintext HELLO exchange (two 16-byte nonces) both sides derive two AES-256-GCM keys
       from a shared 16-byte secret.  Every message is sealed; fragments are pieces of the sealed bytes.
Message  REQ / RES: the same method, path and JSON the touch screen sends to the engine's HTTP API,
       and its status and body coming back.  EVT: unsolicited, peripheral to central.

What this does not do
---------------------
* It is not a Bluetooth security layer: pairing and bonding belong to the operating system.  This is
  an application-level layer on top, so that a man in the middle of an unauthenticated ("Just Works")
  pairing still cannot read or change anything.
* No forward secrecy: the keys come from a long-lived secret, so a recorded session is exposed if that
  secret later leaks.
* It has been reviewed by nobody but its author.  Do not ship it without an independent review.
"""
from __future__ import annotations

import hashlib
import hmac
import struct
import zlib
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

VERSION = 1

# --- GATT ----------------------------------------------------------------------------------------
# Custom 128-bit UUIDs (not Bluetooth SIG assigned numbers).  "4e53" is "NS".
SERVICE_UUID = "4e530001-6d0a-4b0f-9d27-7c3d5a9e1b00"
RX_UUID = "4e530002-6d0a-4b0f-9d27-7c3d5a9e1b00"      # central -> peripheral: write, write without response
TX_UUID = "4e530003-6d0a-4b0f-9d27-7c3d5a9e1b00"      # peripheral -> central: notify
INFO_UUID = "4e530004-6d0a-4b0f-9d27-7c3d5a9e1b00"    # read, no authentication: identity only

# --- framing -------------------------------------------------------------------------------------
MIN_ATT_MTU = 64            # a central that cannot negotiate this much cannot use the protocol
DEFAULT_ATT_MTU = 185       # what iOS and most Android devices end up with
MAX_ATT_MTU = 517
FRAME_HEADER = 3            # kind/flags byte + 16-bit fragment number
MAX_MESSAGE = 1 << 20       # sealed message size limit (1 MiB)
MAX_PATH = 1024

KIND_CONTROL, KIND_DATA = 0, 1
CTRL_HELLO, CTRL_HELLO_ACK, CTRL_ERROR = 1, 2, 3
FLAG_START, FLAG_END = 1, 2

# capability bits, in HELLO and HELLO_ACK
CAP_DEFLATE = 1             # "I can decompress bodies": the sender may compress what it sends me

# HELLO modes
MODE_NORMAL, MODE_PAIRING = 0, 1

# ERROR codes
ERR_VERSION, ERR_AUTH, ERR_BUSY, ERR_PROTOCOL, ERR_TOO_LARGE, ERR_LOST, ERR_NOT_PAIRING, ERR_FORBIDDEN = range(1, 9)
ERR_NAMES = {ERR_VERSION: "unsupported protocol version", ERR_AUTH: "authentication failed",
             ERR_BUSY: "busy, try again later", ERR_PROTOCOL: "protocol error",
             ERR_TOO_LARGE: "message too large", ERR_LOST: "a fragment was lost",
             ERR_NOT_PAIRING: "unit is not in pairing mode", ERR_FORBIDDEN: "request not allowed"}

# --- messages ------------------------------------------------------------------------------------
MSG_REQ, MSG_RES, MSG_EVT = 1, 2, 3
METHODS = {"GET": 1, "POST": 2, "DELETE": 3}
METHOD_NAMES = {v: k for k, v in METHODS.items()}
CT_JSON, CT_CSV, CT_PDF, CT_BINARY, CT_TEXT = range(5)
CONTENT_TYPES = {CT_JSON: "application/json", CT_CSV: "text/csv", CT_PDF: "application/pdf",
                 CT_BINARY: "application/octet-stream", CT_TEXT: "text/plain"}
MSG_FLAG_DEFLATE = 1
COMPRESS_MIN = 200          # bodies shorter than this are never compressed


class ProtocolError(Exception):
    """A peer broke the protocol.  `code` is the ERR_* value that goes on the wire."""

    def __init__(self, code: int, detail: str = ""):
        self.code, self.detail = code, detail
        super().__init__(f"{ERR_NAMES.get(code, 'error')}{': ' + detail if detail else ''}")


# --- control frames ------------------------------------------------------------------------------
@dataclass
class Hello:
    version: int
    caps: int
    mode: int
    phone_id: int           # 32 bits; 0 in pairing mode
    max_mtu: int
    nonce: bytes            # 16 bytes


@dataclass
class HelloAck:
    version: int
    caps: int
    mtu: int                # the ATT_MTU the peripheral will assume
    nonce: bytes


def encode_hello(h: Hello) -> bytes:
    return bytes([(KIND_CONTROL << 4) | CTRL_HELLO]) + struct.pack(">BBBIH", h.version, h.caps, h.mode,
                                                                    h.phone_id, h.max_mtu) + h.nonce


def encode_hello_ack(a: HelloAck) -> bytes:
    return bytes([(KIND_CONTROL << 4) | CTRL_HELLO_ACK]) + struct.pack(">BBH", a.version, a.caps, a.mtu) + a.nonce


def encode_error(code: int, detail: str = "") -> bytes:
    return bytes([(KIND_CONTROL << 4) | CTRL_ERROR, code]) + detail.encode("utf-8")[:40]


def decode_control(frame: bytes):
    """-> Hello | HelloAck | (code, detail) for an ERROR.  Raises ProtocolError for anything else."""
    kind, low = frame[0] >> 4, frame[0] & 0x0F
    if kind != KIND_CONTROL:
        raise ProtocolError(ERR_PROTOCOL, "not a control frame")
    body = frame[1:]
    try:
        if low == CTRL_HELLO and len(body) == 25:
            v, caps, mode, pid, mtu = struct.unpack(">BBBIH", body[:9])
            return Hello(v, caps, mode, pid, mtu, bytes(body[9:]))
        if low == CTRL_HELLO_ACK and len(body) == 20:
            v, caps, mtu = struct.unpack(">BBH", body[:4])
            return HelloAck(v, caps, mtu, bytes(body[4:]))
        if low == CTRL_ERROR and len(body) >= 1:
            return body[0], bytes(body[1:]).decode("utf-8", "replace")
    except struct.error:
        pass
    raise ProtocolError(ERR_PROTOCOL, "malformed control frame")


# --- fragmentation -------------------------------------------------------------------------------
def chunk_size(att_mtu: int) -> int:
    """Payload bytes per data frame for a given ATT_MTU."""
    if att_mtu < MIN_ATT_MTU:
        raise ProtocolError(ERR_PROTOCOL, f"ATT_MTU {att_mtu} is below the minimum {MIN_ATT_MTU}")
    return min(att_mtu, MAX_ATT_MTU) - 3 - FRAME_HEADER


def fragment(sealed: bytes, att_mtu: int) -> list[bytes]:
    """Split one sealed message into data frames: kind/flags byte, 16-bit fragment number, payload."""
    n = chunk_size(att_mtu)
    pieces = [sealed[i:i + n] for i in range(0, len(sealed), n)] or [b""]
    if len(pieces) > 0xFFFF:
        raise ProtocolError(ERR_TOO_LARGE, "too many fragments")
    out = []
    for i, piece in enumerate(pieces):
        flags = (FLAG_START if i == 0 else 0) | (FLAG_END if i == len(pieces) - 1 else 0)
        out.append(bytes([(KIND_DATA << 4) | flags]) + struct.pack(">H", i) + piece)
    return out


class Reassembler:
    """Puts data frames back together.  `feed()` returns the sealed message when its last frame arrives."""

    def __init__(self, limit: int = MAX_MESSAGE + 64):
        self.limit, self._buf, self._next = limit, None, 0

    def reset(self) -> None:
        self._buf, self._next = None, 0

    def feed(self, frame: bytes) -> bytes | None:
        if len(frame) < FRAME_HEADER or frame[0] >> 4 != KIND_DATA:
            raise ProtocolError(ERR_PROTOCOL, "not a data frame")
        flags, seq = frame[0] & 0x0F, struct.unpack(">H", frame[1:3])[0]
        if flags & FLAG_START:
            self._buf, self._next = bytearray(), 0
        if self._buf is None:
            raise ProtocolError(ERR_LOST, "data without a start")
        if seq != self._next:
            self.reset()
            raise ProtocolError(ERR_LOST, f"expected fragment {self._next}, got {seq}")
        self._buf += frame[FRAME_HEADER:]
        self._next += 1
        if len(self._buf) > self.limit:
            self.reset()
            raise ProtocolError(ERR_TOO_LARGE)
        if flags & FLAG_END:
            done, self._buf = bytes(self._buf), None
            return done
        return None


# --- keys and sealing ----------------------------------------------------------------------------
def hkdf_sha256(secret: bytes, salt: bytes, info: bytes, length: int = 32) -> bytes:
    """RFC 5869 HKDF with SHA-256."""
    prk = hmac.new(salt, secret, hashlib.sha256).digest()
    out, block = b"", b""
    for i in range(1, -(-length // 32) + 1):
        block = hmac.new(prk, block + info + bytes([i]), hashlib.sha256).digest()
        out += block
    return out[:length]


def derive_keys(secret: bytes, nonce_c: bytes, nonce_d: bytes) -> tuple[bytes, bytes]:
    """-> (central-to-peripheral key, peripheral-to-central key), 32 bytes each."""
    salt = nonce_c + nonce_d
    return (hkdf_sha256(secret, salt, b"netscope-ble-v1 c2d"),
            hkdf_sha256(secret, salt, b"netscope-ble-v1 d2c"))


C2D, D2C = 0, 1


def _nonce(direction: int, counter: int) -> bytes:
    return bytes([direction, 0, 0, 0]) + counter.to_bytes(8, "big")


def _aad(direction: int, counter: int) -> bytes:
    return b"NS1" + bytes([direction]) + counter.to_bytes(8, "big")


class Session:
    """The two keys and the two message counters of one connection.

    A sealed message is `counter (8 bytes, big endian) || AES-256-GCM ciphertext || 16-byte tag`.  The
    GCM nonce is the direction byte, three zero bytes and the counter; the associated data is "NS1", the
    direction and the counter.  The counter of each direction starts at 0 and the receiver accepts only
    a counter higher than the last it saw, so a replayed or reordered message is rejected."""

    def __init__(self, secret: bytes, nonce_c: bytes, nonce_d: bytes, role: str):
        if role not in ("central", "peripheral") or len(secret) != 16 or len(nonce_c) != 16 or len(nonce_d) != 16:
            raise ValueError("secret and both nonces are 16 bytes; role is 'central' or 'peripheral'")
        c2d, d2c = derive_keys(secret, nonce_c, nonce_d)
        central = role == "central"
        self.send_dir, self.recv_dir = (C2D, D2C) if central else (D2C, C2D)
        self._send, self._recv = AESGCM(c2d if central else d2c), AESGCM(d2c if central else c2d)
        self.send_counter, self.recv_last = 0, -1

    def seal(self, plaintext: bytes) -> bytes:
        c = self.send_counter
        self.send_counter += 1
        return c.to_bytes(8, "big") + self._send.encrypt(_nonce(self.send_dir, c), plaintext, _aad(self.send_dir, c))

    def open(self, sealed: bytes) -> bytes:
        if len(sealed) < 8 + 16:
            raise ProtocolError(ERR_PROTOCOL, "sealed message too short")
        c = int.from_bytes(sealed[:8], "big")
        if c <= self.recv_last:
            raise ProtocolError(ERR_AUTH, "replayed or out-of-order message")
        try:
            plain = self._recv.decrypt(_nonce(self.recv_dir, c), sealed[8:], _aad(self.recv_dir, c))
        except InvalidTag:
            raise ProtocolError(ERR_AUTH) from None
        self.recv_last = c
        return plain


# --- messages ------------------------------------------------------------------------------------
@dataclass
class Request:
    req_id: int
    method: str
    path: str
    body: bytes = b""


@dataclass
class Response:
    req_id: int
    status: int
    ctype: int
    body: bytes = b""

    @property
    def content_type(self) -> str:
        return CONTENT_TYPES.get(self.ctype, "application/octet-stream")


@dataclass
class Event:
    topic: str
    body: bytes = b""


def _pack_body(body: bytes, may_compress: bool) -> tuple[int, bytes]:
    if may_compress and len(body) >= COMPRESS_MIN:
        packed = zlib.compress(body, 6)            # zlib format (RFC 1950): what CompressionStream("deflate") makes
        if len(packed) < len(body):
            return MSG_FLAG_DEFLATE, packed
    return 0, body


def _unpack_body(flags: int, body: bytes) -> bytes:
    if not flags & MSG_FLAG_DEFLATE:
        return body
    d = zlib.decompressobj()
    try:
        out = d.decompress(body, MAX_MESSAGE)
    except zlib.error:
        raise ProtocolError(ERR_PROTOCOL, "bad compressed body") from None
    if d.unconsumed_tail:
        raise ProtocolError(ERR_TOO_LARGE, "decompressed body too large")
    if not d.eof:
        raise ProtocolError(ERR_PROTOCOL, "truncated compressed body")
    return out


def encode_request(r: Request, compress: bool = False) -> bytes:
    path = r.path.encode("utf-8")
    if r.method not in METHODS or len(path) > MAX_PATH:
        raise ProtocolError(ERR_PROTOCOL, "bad method or path")
    flags, body = _pack_body(r.body, compress)
    return bytes([MSG_REQ]) + struct.pack(">HBBH", r.req_id, METHODS[r.method], flags, len(path)) + path + body


def encode_response(r: Response, compress: bool = False) -> bytes:
    flags, body = _pack_body(r.body, compress)
    return bytes([MSG_RES]) + struct.pack(">HHBB", r.req_id, r.status, r.ctype, flags) + body


def encode_event(e: Event, compress: bool = False) -> bytes:
    topic = e.topic.encode("utf-8")
    if len(topic) > 255:
        raise ProtocolError(ERR_PROTOCOL, "topic too long")
    flags, body = _pack_body(e.body, compress)
    return bytes([MSG_EVT, len(topic)]) + topic + bytes([flags]) + body


def decode_message(plain: bytes) -> Request | Response | Event:
    try:
        t = plain[0]
        if t == MSG_REQ:
            rid, m, flags, plen = struct.unpack(">HBBH", plain[1:7])
            if m not in METHOD_NAMES or plen > MAX_PATH:
                raise ProtocolError(ERR_PROTOCOL, "bad method or path length")
            path = plain[7:7 + plen].decode("utf-8")
            return Request(rid, METHOD_NAMES[m], path, _unpack_body(flags, plain[7 + plen:]))
        if t == MSG_RES:
            rid, status, ctype, flags = struct.unpack(">HHBB", plain[1:7])
            return Response(rid, status, ctype, _unpack_body(flags, plain[7:]))
        if t == MSG_EVT:
            tl = plain[1]
            topic = plain[2:2 + tl].decode("utf-8")
            return Event(topic, _unpack_body(plain[2 + tl], plain[3 + tl:]))
    except (struct.error, IndexError, UnicodeDecodeError):
        pass
    raise ProtocolError(ERR_PROTOCOL, "malformed message")
