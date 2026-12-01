"""Bluetooth LE link: wire format, crypto, pairing, and the bridge to the engine.

Everything here runs in memory: a Central and a Peripheral joined by a fake "air" that can drop, repeat,
alter and record frames.  No radio is involved, so this checks the protocol, not Bluetooth.
"""
import asyncio
import contextlib
import json
import os
import struct
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from netscope.ble import protocol as P
from netscope.ble.central import Central
from netscope.ble.peripheral import (JsonSecretStore, Peripheral, SecretStore, http_engine,
                                     safe_api_path)

PROV = bytes(range(16))
UI = Path(__file__).resolve().parents[1] / "ui"
MTUS = [64, 100, 185, 517]


# --- harness -------------------------------------------------------------------------------------
class Air:
    """Two lists of frames and a way to interfere with them."""

    def __init__(self):
        self.up, self.down, self.disconnects = [], [], 0
        self.filter_up = self.filter_down = lambda f: [f]
        self.pairing = False
        self.peripheral = self.central = None
        self.connected = True

    def drop_link(self):
        """The unit hung up: nothing more gets through until a phone connects again."""
        self.disconnects += 1
        self.connected = False

    def to_peripheral(self, frame):
        self.up.append(frame)
        if not self.connected:
            return
        for f in self.filter_up(frame):
            self.peripheral.on_write(f)

    def to_central(self, frame):
        self.down.append(frame)
        for f in self.filter_down(frame):
            self.central.feed(f)

    def connect(self, secret, phone_id=0, mode=P.MODE_NORMAL, mtu=185, caps=P.CAP_DEFLATE, on_event=None,
                start=True):
        """A new phone connects to the same unit (the unit keeps its lockout state, the phone is new)."""
        self.peripheral.on_disconnect()
        self.connected = True
        self.central = Central(self.to_peripheral, secret, phone_id=phone_id, mode=mode, att_mtu=mtu,
                               caps=caps, on_event=on_event, timeout=3)
        if start:
            self.central.start()
        return self.central


def fake_engine(calls=None):
    calls = calls if calls is not None else []

    def engine(method, path, body):
        calls.append((method, path, body))
        if path == "/api/boom":
            raise RuntimeError("kaboom")
        if path == "/api/big":
            rows = [{"n": i, "name": f"port {i}", "state": "up"} for i in range(4000)]
            return 200, P.CT_JSON, json.dumps(rows).encode()
        if path == "/api/echo":
            return 200, P.CT_BINARY, body
        return 200, P.CT_JSON, json.dumps({"path": path, "len": len(body)}).encode()
    engine.calls = calls
    return engine


def link(store=None, engine=None, *, secret=None, phone_id=0, mode=P.MODE_NORMAL, mtu=185,
         transport_mtu=None, pairing=False, caps=P.CAP_DEFLATE, clock=time.monotonic, executor=None,
         on_event=None, start=True):
    """A unit and a phone.  With no secret given, a pairing connection uses the label secret and a normal
    one uses a phone that was enrolled directly in the store."""
    air = Air()
    air.pairing = pairing
    store = store or SecretStore(PROV)
    if secret is None:
        if mode == P.MODE_PAIRING:
            secret = PROV
        else:
            phone_id, secret = store.enroll("test phone")
    air.peripheral = Peripheral(store, engine or fake_engine(), air.to_central, unit_id="NSX0-TEST",
                                pairing_mode=lambda: air.pairing, clock=clock, executor=executor,
                                disconnect=air.drop_link,
                                att_mtu=transport_mtu or mtu)
    air.connect(secret, phone_id, mode, mtu, caps, on_event, start)
    return air


def enrolled(air):
    """(secret, phone_id) of some phone already enrolled in this unit's store."""
    pid, rec = next(iter(air.peripheral.store.phones.items()))
    return bytes.fromhex(rec["secret"]), pid


def enroll(store, label="Miguel's phone"):
    air = link(store, mode=P.MODE_PAIRING, pairing=True)
    r = air.central.request("POST", "/ble/enroll", json.dumps({"label": label}).encode())
    assert r.status == 200
    d = json.loads(r.body)
    return int(d["phone_id"], 16), bytes.fromhex(d["secret"])


# --- primitives ----------------------------------------------------------------------------------
def test_hkdf_matches_rfc5869_case_1():
    okm = P.hkdf_sha256(bytes([0x0b] * 22), bytes(range(13)), bytes(range(0xf0, 0xfa)), 42)
    assert okm.hex() == ("3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf"
                         "34007208d5b887185865")


def test_hkdf_matches_rfc5869_case_3_empty_salt_and_info():
    okm = P.hkdf_sha256(bytes([0x0b] * 22), b"", b"", 42)
    assert okm.hex() == ("8da4e775a563c18f715f802a063c5a31b8a11f5c5ee1879ec3454e5f3c738d2d"
                         "9d201395faa4b61a96c8")


def test_derived_keys_differ_by_direction_and_nonces():
    a, b = P.derive_keys(PROV, b"c" * 16, b"d" * 16)
    assert a != b and len(a) == len(b) == 32
    assert P.derive_keys(PROV, b"c" * 16, b"e" * 16) != (a, b)
    assert P.derive_keys(PROV, b"x" * 16, b"d" * 16) != (a, b)
    assert P.derive_keys(bytes(16), b"c" * 16, b"d" * 16) != (a, b)


def test_uuids_are_distinct_128_bit_and_share_a_prefix():
    uuids = [P.SERVICE_UUID, P.RX_UUID, P.TX_UUID, P.INFO_UUID]
    assert len(set(uuids)) == 4
    assert all(len(u) == 36 and u.startswith("4e53") for u in uuids)


# --- control frames ------------------------------------------------------------------------------
def test_hello_round_trip_and_layout():
    h = P.Hello(1, P.CAP_DEFLATE, P.MODE_PAIRING, 0xDEADBEEF, 517, bytes(range(16)))
    raw = P.encode_hello(h)
    assert len(raw) == 26 and raw[0] == 0x01
    assert P.decode_control(raw) == h


def test_hello_ack_round_trip_and_layout():
    a = P.HelloAck(1, P.CAP_DEFLATE, 185, bytes(range(16, 32)))
    raw = P.encode_hello_ack(a)
    assert len(raw) == 21 and raw[0] == 0x02
    assert P.decode_control(raw) == a


def test_error_frame_round_trip():
    raw = P.encode_error(P.ERR_BUSY, "later")
    assert raw[0] == 0x03 and P.decode_control(raw) == (P.ERR_BUSY, "later")
    assert len(P.encode_error(P.ERR_PROTOCOL, "x" * 500)) == 2 + 40


@pytest.mark.parametrize("raw", [b"\x01" + b"\0" * 24, b"\x01" + b"\0" * 26, b"\x02" + b"\0" * 19,
                                 b"\x03", b"\x0f", b"\x10\x00\x00"])
def test_malformed_control_frames_are_rejected(raw):
    with pytest.raises(P.ProtocolError):
        P.decode_control(raw)


# --- fragmentation -------------------------------------------------------------------------------
def test_data_frame_header_layout():
    frames = P.fragment(bytes(range(200)), 64)
    assert frames[0][0] == 0x11 and frames[-1][0] == 0x12 and frames[1][0] == 0x10
    assert [struct.unpack(">H", f[1:3])[0] for f in frames] == list(range(len(frames)))
    assert P.fragment(b"abc", 185)[0][0] == 0x13          # one frame is both first and last


@pytest.mark.parametrize("mtu", MTUS)
@pytest.mark.parametrize("size", [1, 57, 58, 59, 179, 180, 1000, 100_000])
def test_fragments_fit_the_mtu_and_reassemble(mtu, size):
    data = bytes((i * 7) % 256 for i in range(size))
    frames = P.fragment(data, mtu)
    assert all(len(f) <= mtu - 3 for f in frames)
    r, out = P.Reassembler(), None
    for f in frames:
        out = r.feed(f)
    assert out == data


def test_mtu_below_the_minimum_is_refused():
    with pytest.raises(P.ProtocolError):
        P.chunk_size(63)
    assert P.chunk_size(64) == 58


def test_reassembler_reports_lost_duplicate_and_orphan_fragments():
    frames = P.fragment(bytes(500), 64)
    for bad in ([frames[0], frames[2]],                   # one lost
                [frames[0], frames[1], frames[1]],        # one repeated
                [frames[1]]):                             # no start
        r = P.Reassembler()
        with pytest.raises(P.ProtocolError) as e:
            for f in bad:
                r.feed(f)
        assert e.value.code == P.ERR_LOST


def test_reassembler_recovers_when_a_new_message_starts():
    r = P.Reassembler()
    old = P.fragment(bytes(300), 64)
    r.feed(old[0])
    new = P.fragment(b"fresh", 64)
    assert r.feed(new[0]) == b"fresh"


def test_reassembler_enforces_a_size_limit():
    r = P.Reassembler(limit=100)
    with pytest.raises(P.ProtocolError) as e:
        for f in P.fragment(bytes(500), 64):
            r.feed(f)
    assert e.value.code == P.ERR_TOO_LARGE


# --- sealing -------------------------------------------------------------------------------------
def sessions(secret=PROV):
    nc, nd = b"c" * 16, b"d" * 16
    return P.Session(secret, nc, nd, "central"), P.Session(secret, nc, nd, "peripheral")


def test_session_round_trip_both_ways():
    c, d = sessions()
    for i in range(5):
        assert d.open(c.seal(b"to the unit %d" % i)) == b"to the unit %d" % i
        assert c.open(d.seal(b"to the phone %d" % i)) == b"to the phone %d" % i


def test_sealed_layout_counter_ciphertext_tag():
    c, _ = sessions()
    s0, s1 = c.seal(b"hello"), c.seal(b"hello")
    assert len(s0) == 8 + 5 + 16
    assert s0[:8] == bytes(8) and s1[:8] == b"\0\0\0\0\0\0\0\1"
    assert s0[8:] != s1[8:]                                # same text, different counter, different bytes


def test_every_single_bit_flip_is_detected():
    c, _ = sessions()
    sealed = c.seal(b"reboot now")
    for i in range(len(sealed)):
        for bit in (0, 7):
            bad = bytearray(sealed)
            bad[i] ^= 1 << bit
            _, d2 = sessions()
            with pytest.raises(P.ProtocolError):
                d2.open(bytes(bad))


def test_replay_and_reorder_are_rejected():
    c, d = sessions()
    a, b = c.seal(b"one"), c.seal(b"two")
    assert d.open(b) == b"two"
    for old in (a, b):
        with pytest.raises(P.ProtocolError) as e:
            d.open(old)
        assert e.value.code == P.ERR_AUTH


def test_a_message_cannot_be_reflected_back_to_its_sender():
    c, d = sessions()
    with pytest.raises(P.ProtocolError):
        c.open(c.seal(b"echo"))
    with pytest.raises(P.ProtocolError):
        d.open(d.seal(b"echo"))


def test_wrong_secret_or_nonce_cannot_open():
    c, _ = sessions()
    sealed = c.seal(b"secret")
    _, wrong_secret = sessions(bytes(16))
    with pytest.raises(P.ProtocolError):
        wrong_secret.open(sealed)
    wrong_nonce = P.Session(PROV, b"c" * 16, b"x" * 16, "peripheral")
    with pytest.raises(P.ProtocolError):
        wrong_nonce.open(sealed)


def test_a_failed_open_does_not_advance_the_counter():
    c, d = sessions()
    good = c.seal(b"ok")
    bad = bytearray(good)
    bad[-1] ^= 1
    with pytest.raises(P.ProtocolError):
        d.open(bytes(bad))
    assert d.open(good) == b"ok"


def test_session_rejects_bad_arguments():
    with pytest.raises(ValueError):
        P.Session(b"short", b"c" * 16, b"d" * 16, "central")
    with pytest.raises(ValueError):
        P.Session(PROV, b"c" * 16, b"d" * 16, "phone")
    with pytest.raises(P.ProtocolError):
        sessions()[1].open(b"\0" * 10)


# --- messages ------------------------------------------------------------------------------------
def test_request_round_trip_and_layout():
    r = P.Request(7, "POST", "/api/jobs", b'{"tool":"speedtest"}')
    raw = P.encode_request(r)
    assert raw[0] == 1 and raw[1:3] == b"\0\7" and raw[3] == 2 and raw[4] == 0
    assert P.decode_message(raw) == r


def test_response_round_trip_and_layout():
    r = P.Response(9, 404, P.CT_JSON, b'{"error":"no"}')
    raw = P.encode_response(r)
    assert raw[0] == 2 and struct.unpack(">HHBB", raw[1:7]) == (9, 404, P.CT_JSON, 0)
    assert P.decode_message(raw) == r and r.content_type == "application/json"


def test_event_round_trip_and_layout():
    e = P.Event("link", b'{"port":"A","up":true}')
    raw = P.encode_event(e)
    assert raw[0] == 3 and raw[1] == 4 and raw[2:6] == b"link"
    assert P.decode_message(raw) == e


@pytest.mark.parametrize("method", ["GET", "POST", "DELETE"])
def test_every_method_round_trips(method):
    assert P.decode_message(P.encode_request(P.Request(1, method, "/api/x"))).method == method


def test_unicode_paths_and_topics_survive():
    r = P.Request(1, "GET", "/api/reports/ñandú")
    assert P.decode_message(P.encode_request(r)) == r
    e = P.Event("batería", b"x")
    assert P.decode_message(P.encode_event(e)) == e


def test_compression_is_only_used_when_allowed_and_worthwhile():
    big = json.dumps([{"n": i} for i in range(2000)]).encode()
    plain = P.encode_response(P.Response(1, 200, P.CT_JSON, big), compress=False)
    packed = P.encode_response(P.Response(1, 200, P.CT_JSON, big), compress=True)
    assert plain[6] == 0 and packed[6] == P.MSG_FLAG_DEFLATE and len(packed) < len(plain) / 4
    assert P.decode_message(packed).body == big
    small = P.encode_response(P.Response(1, 200, P.CT_JSON, b"{}"), compress=True)
    assert small[6] == 0
    incompressible = os.urandom(2000)
    assert P.encode_response(P.Response(1, 200, P.CT_BINARY, incompressible), compress=True)[6] == 0


def test_deflate_is_the_zlib_format():
    """Browsers' CompressionStream("deflate") produces RFC 1950 zlib streams, so this must too."""
    body = b"abc" * 500
    raw = P.encode_response(P.Response(1, 200, P.CT_TEXT, body), compress=True)
    assert zlib.decompress(raw[7:]) == body and raw[7] == 0x78


def test_a_decompression_bomb_is_refused():
    bomb = zlib.compress(bytes(P.MAX_MESSAGE * 4), 9)
    assert len(bomb) < 10_000
    raw = bytes([P.MSG_RES]) + struct.pack(">HHBB", 1, 200, 0, P.MSG_FLAG_DEFLATE) + bomb
    with pytest.raises(P.ProtocolError) as e:
        P.decode_message(raw)
    assert e.value.code == P.ERR_TOO_LARGE


@pytest.mark.parametrize("raw", [b"", b"\x09", b"\x01\0\1", b"\x01\0\1\x09\0\0\0",
                                 b"\x01\0\1\1\0\xff\xff", b"\x02\0", b"\x03\x05ab",
                                 b"\x01\0\1\1\0\0\2\xff\xfe",
                                 bytes([2]) + struct.pack(">HHBB", 1, 200, 0, 1) + b"not zlib"])
def test_malformed_messages_raise_protocol_error(raw):
    with pytest.raises(P.ProtocolError):
        P.decode_message(raw)


def test_requests_with_bad_methods_or_long_paths_cannot_be_built():
    with pytest.raises(P.ProtocolError):
        P.encode_request(P.Request(1, "PUT", "/api/x"))
    with pytest.raises(P.ProtocolError):
        P.encode_request(P.Request(1, "GET", "/api/" + "x" * 2000))


# --- the whole link ------------------------------------------------------------------------------
@pytest.mark.parametrize("mtu", MTUS)
def test_request_and_response_at_every_mtu(mtu):
    air = link(mtu=mtu)
    r = air.central.request("GET", "/api/info")
    assert r.status == 200 and json.loads(r.body) == {"path": "/api/info", "len": 0}
    assert all(len(f) <= mtu - 3 for f in air.up + air.down)


def test_info_characteristic_is_readable_without_authenticating():
    air = link(start=False, pairing=True)
    info = json.loads(air.peripheral.info())
    assert info == {"p": 1, "model": "NetScope X0", "id": "NSX0-TEST", "fw": "0", "pairing": True}
    air.pairing = False
    assert json.loads(air.peripheral.info())["pairing"] is False


def test_a_large_response_is_fragmented_compressed_and_intact():
    engine = fake_engine()
    plain_len = len(engine("GET", "/api/big", b"")[2])
    air = link(engine=engine, mtu=64)
    r = air.central.request("GET", "/api/big")
    assert len(r.body) == plain_len and json.loads(r.body)[3999]["n"] == 3999
    assert sum(len(f) for f in air.down) < plain_len / 5           # compression applied
    assert len(air.down) > 100                                     # and it really was many frames


def test_a_central_that_declines_compression_gets_plain_bodies():
    engine = fake_engine()
    plain_len = len(engine("GET", "/api/big", b"")[2])
    air = link(engine=engine, caps=0)
    r = air.central.request("GET", "/api/big")
    assert len(r.body) == plain_len
    assert sum(len(f) for f in air.down) > plain_len                # headers and tags make it a bit bigger


def test_a_large_request_body_arrives_intact():
    engine = fake_engine()
    body = bytes((i * 31) % 256 for i in range(50_000))
    air = link(engine=engine, mtu=100)
    r = air.central.request("POST", "/api/echo", body)
    assert r.body == body and engine.calls[-1] == ("POST", "/api/echo", body)


def test_many_requests_in_a_row_keep_their_ids_straight():
    air = link()
    for i in range(300):
        r = air.central.request("GET", f"/api/n/{i}")
        assert json.loads(r.body)["path"] == f"/api/n/{i}"


def test_request_ids_wrap_without_hitting_zero():
    air = link()
    air.central._next_id = 0xFFFE
    ids = []
    for _ in range(3):
        air.central.request("GET", "/api/x")
        ids.append(air.central._next_id)
    assert ids == [0xFFFF, 1, 2]


def test_the_engine_failing_gives_a_500_not_silence():
    r = link().central.request("GET", "/api/boom")
    assert r.status == 500 and "kaboom" in json.loads(r.body)["error"]


def test_events_reach_an_authenticated_phone():
    got = []
    air = link(on_event=got.append)
    assert air.peripheral.send_event("key", b'{"name":"test"}') is True
    assert got == [P.Event("key", b'{"name":"test"}')]


def test_no_events_go_to_a_phone_that_has_not_authenticated_or_is_pairing():
    air = link(start=False)
    assert air.peripheral.send_event("key") is False and air.down == []
    air = link(mode=P.MODE_PAIRING, pairing=True)
    assert air.peripheral.send_event("key") is False


def test_a_unit_without_the_secret_cannot_make_the_phone_accept_a_reply():
    """The HELLO exchange carries no secret, so the first sealed message is what proves the unit has it."""
    nonce_d = b"d" * 16
    box = {}

    def write(frame):
        box["central"].feed(P.encode_hello_ack(P.HelloAck(1, P.CAP_DEFLATE, 185, nonce_d)))
    c = box["central"] = Central(write, PROV, phone_id=5, timeout=2)
    c.start()
    forger = P.Session(bytes(16), c._nonce_c, nonce_d, "peripheral")        # a unit that guesses the secret
    reply = forger.seal(P.encode_response(P.Response(1, 200, P.CT_JSON, b'{"ok":true}')))
    for f in P.fragment(reply, 185):
        c.feed(f)
    assert c.error is not None and c.error.code == P.ERR_AUTH
    with pytest.raises(P.ProtocolError):
        c.request("GET", "/api/info")


# --- interference on the air ---------------------------------------------------------------------
def test_a_flipped_bit_in_flight_ends_the_connection():
    air = link(mtu=64)
    air.filter_up = lambda f: [bytes([f[0]]) + f[1:-1] + bytes([f[-1] ^ 1])] if f[0] & 2 else [f]
    with pytest.raises(P.ProtocolError) as e:
        air.central.request("POST", "/api/echo", os.urandom(500))
    assert e.value.code == P.ERR_AUTH and air.disconnects == 1


def test_a_lost_fragment_is_reported_and_the_link_recovers_on_reconnect():
    air = link(mtu=64)
    count = {"n": 0}

    def drop_second(f):
        count["n"] += 1
        return [] if count["n"] == 2 else [f]
    air.filter_up = drop_second
    with pytest.raises(P.ProtocolError) as e:
        air.central.request("POST", "/api/echo", os.urandom(500))
    assert e.value.code == P.ERR_LOST
    air.filter_up = lambda f: [f]
    air.connect(*enrolled(air))                                     # a fresh connection works
    assert air.central.request("GET", "/api/info").status == 200


def test_a_repeated_frame_is_caught():
    air = link(mtu=64)
    air.filter_up = lambda f: [f, f]
    with pytest.raises(P.ProtocolError) as e:
        air.central.request("POST", "/api/echo", os.urandom(500))
    assert e.value.code == P.ERR_LOST


def test_a_whole_message_sent_twice_is_a_replay():
    engine = fake_engine()
    air = link(engine=engine)
    air.filter_up = lambda f: [f, f]
    air.central.request("POST", "/api/echo", b"{}")                 # one frame: the copy is a replay
    assert len(engine.calls) == 1 and air.disconnects == 1


def test_replaying_a_recorded_request_is_rejected():
    engine = fake_engine()
    air = link(engine=engine)
    air.central.request("POST", "/api/jobs", b'{"tool":"reboot"}')
    recorded = list(air.up[1:])                      # everything after HELLO
    assert len(engine.calls) == 1
    for f in recorded:
        air.peripheral.on_write(f)
    assert len(engine.calls) == 1                    # not executed a second time
    assert air.disconnects == 1


# --- handshake errors ----------------------------------------------------------------------------
def raw_peripheral(**kw):
    sent = []
    p = Peripheral(kw.pop("store", SecretStore(PROV)), kw.pop("engine", fake_engine()), sent.append,
                   unit_id="NSX0-TEST", **kw)
    return p, sent


def hello(**kw):
    d = dict(version=1, caps=1, mode=0, phone_id=0, max_mtu=185, nonce=bytes(16))
    d.update(kw)
    return P.encode_hello(P.Hello(**d))


def test_a_newer_protocol_version_is_refused_with_its_own_code():
    p, sent = raw_peripheral()
    p.on_write(hello(version=2))
    assert P.decode_control(sent[0])[0] == P.ERR_VERSION


def test_an_mtu_below_the_minimum_is_refused():
    p, sent = raw_peripheral()
    p.on_write(hello(max_mtu=23))
    assert P.decode_control(sent[0])[0] == P.ERR_PROTOCOL


def test_the_agreed_mtu_is_the_smaller_of_the_two():
    air = link(mtu=517, transport_mtu=100)
    assert air.central.mtu == 100 and air.peripheral.mtu == 100
    air.central.request("GET", "/api/info")
    assert all(len(f) <= 97 for f in air.up + air.down)


@pytest.mark.parametrize("frame", [b"", b"\x20\x00\x00", b"\x11\x00\x00abc", b"\x01", hello()[:10]])
def test_garbage_before_a_handshake_is_refused(frame):
    p, sent = raw_peripheral()
    p.on_write(frame)
    assert P.decode_control(sent[0])[0] == P.ERR_PROTOCOL


def test_a_second_hello_on_one_connection_is_refused():
    p, sent = raw_peripheral()
    p.on_write(hello())
    p.on_write(hello())
    assert P.decode_control(sent[-1])[0] == P.ERR_PROTOCOL


def test_the_peripheral_is_usable_again_after_any_failure():
    p, sent = raw_peripheral()
    p.on_write(b"")
    p.on_write(hello())
    assert isinstance(P.decode_control(sent[-1]), P.HelloAck)


def test_a_disconnect_forgets_the_session():
    air = link()
    air.peripheral.on_disconnect()
    assert air.peripheral.session is None
    assert air.peripheral.send_event("x") is False


# --- pairing and authorisation -------------------------------------------------------------------
def test_pairing_is_refused_unless_the_technician_has_opened_the_window():
    air = link(mode=P.MODE_PAIRING, pairing=False, start=False)
    with pytest.raises(P.ProtocolError) as e:
        air.central.start()
    assert e.value.code == P.ERR_NOT_PAIRING


def test_the_label_secret_alone_does_not_give_normal_access():
    air = link(secret=PROV, phone_id=0x1234, mode=P.MODE_NORMAL)
    with pytest.raises(P.ProtocolError) as e:
        air.central.request("GET", "/api/info")
    assert e.value.code == P.ERR_AUTH


def test_enrolling_then_connecting_normally():
    store = SecretStore(PROV)
    pid, secret = enroll(store, "Miguel's phone")
    assert pid in store.phones and len(secret) == 16
    r = link(store, secret=secret, phone_id=pid).central.request("GET", "/api/info")
    assert r.status == 200


def test_a_pairing_connection_may_only_enroll():
    engine = fake_engine()
    air = link(engine=engine, mode=P.MODE_PAIRING, pairing=True)
    for method, path in (("GET", "/api/info"), ("GET", "/ble/phones"), ("POST", "/api/jobs")):
        assert air.central.request(method, path).status == 403
    assert engine.calls == []


def test_a_normal_connection_cannot_enroll_more_phones():
    store = SecretStore(PROV)
    pid, secret = enroll(store)
    air = link(store, secret=secret, phone_id=pid)
    assert air.central.request("POST", "/ble/enroll", b"{}").status == 403
    assert len(store.phones) == 1


def test_enrolment_needs_the_pairing_window_to_be_open_when_connecting():
    store = SecretStore(PROV)
    air = link(store, mode=P.MODE_PAIRING, pairing=True)
    air.pairing = False                                   # window closes after the HELLO
    assert air.central.request("POST", "/ble/enroll", b"{}").status == 200   # that session was admitted
    assert len(store.phones) == 1
    with pytest.raises(P.ProtocolError):
        link(store, mode=P.MODE_PAIRING, pairing=False)   # but no new one is


def test_enrol_with_a_bad_body_is_a_400_and_enrols_nothing():
    store = SecretStore(PROV)
    air = link(store, mode=P.MODE_PAIRING, pairing=True)
    assert air.central.request("POST", "/ble/enroll", b"{not json").status == 400
    assert store.phones == {}


def test_at_most_eight_phones_can_be_enrolled():
    store = SecretStore(PROV)
    for i in range(8):
        enroll(store, f"phone {i}")
    air = link(store, mode=P.MODE_PAIRING, pairing=True)
    r = air.central.request("POST", "/ble/enroll", b"{}")
    assert r.status == 409 and "revoke" in json.loads(r.body)["error"]


def test_listing_and_revoking_phones():
    store = SecretStore(PROV)
    a_id, a_secret = enroll(store, "alpha")
    b_id, b_secret = enroll(store, "bravo")
    air = link(store, secret=a_secret, phone_id=a_id)
    listing = json.loads(air.central.request("GET", "/ble/phones").body)
    assert {p["label"] for p in listing} == {"alpha", "bravo"}
    assert all("secret" not in p for p in listing)
    r = air.central.request("DELETE", f"/ble/phones/{b_id:08x}")
    assert r.status == 200 and b_id not in store.phones
    assert air.central.request("DELETE", f"/ble/phones/{b_id:08x}").status == 404
    assert air.central.request("DELETE", "/ble/phones/zzzz").status == 400
    with pytest.raises(P.ProtocolError):                  # the revoked phone is out
        link(store, secret=b_secret, phone_id=b_id).central.request("GET", "/api/info")


def test_a_phone_can_revoke_itself_and_is_cut_off_at_once():
    store = SecretStore(PROV)
    pid, secret = enroll(store)
    air = link(store, secret=secret, phone_id=pid)
    assert air.central.request("DELETE", f"/ble/phones/{pid:08x}").status == 200
    with pytest.raises(P.ProtocolError):
        link(store, secret=secret, phone_id=pid).central.request("GET", "/api/info")


def test_an_unknown_phone_looks_the_same_as_a_wrong_secret_until_it_speaks():
    store = SecretStore(PROV)
    pid, secret = enroll(store)
    known_wrong = link(store, secret=bytes(16), phone_id=pid)
    unknown = link(store, secret=secret, phone_id=pid ^ 1)
    assert len(known_wrong.down[0]) == len(unknown.down[0])      # same HELLO_ACK either way
    for air in (known_wrong, unknown):
        with pytest.raises(P.ProtocolError) as e:
            air.central.request("GET", "/api/info")
        assert e.value.code == P.ERR_AUTH


def test_repeated_authentication_failures_lock_the_unit_out_for_a_while():
    now = [100.0]
    store = SecretStore(PROV)
    pid, secret = store.enroll("phone")
    air = link(store, secret=bytes(16), phone_id=pid, clock=lambda: now[0])
    for i in range(3):
        if i:
            air.connect(bytes(16), pid)
        with pytest.raises(P.ProtocolError) as e:
            air.central.request("GET", "/api/info")
        assert e.value.code == P.ERR_AUTH
    with pytest.raises(P.ProtocolError) as e:                 # even the right secret is told to wait
        air.connect(secret, pid)
    assert e.value.code == P.ERR_BUSY
    now[0] += 31
    air.connect(secret, pid)
    assert air.central.request("GET", "/api/info").status == 200


def test_a_successful_message_clears_the_failure_count():
    store = SecretStore(PROV)
    pid, secret = enroll(store)
    air = link(store, secret=secret, phone_id=pid)
    air.peripheral._fails = 2
    air.central.request("GET", "/api/info")
    assert air.peripheral._fails == 0


# --- the bridge ----------------------------------------------------------------------------------
@pytest.mark.parametrize("path,ok", [
    ("/api/info", True), ("/api/jobs/12", True), ("/api/reports/ab12/export.csv", True),
    ("/api/reports?limit=5", True), ("/api/x?name=a%20b", True),
    ("/", False), ("", False), ("/api", False), ("api/info", False), ("/ui/app.js", False),
    ("/api/../secret", False), ("/api/./x", False), ("//evil.example/api/x", False),
    ("http://evil.example/api/x", False), ("/api/%2e%2e/x", False), ("/api/%2E%2E/x", False),
    ("/api/a%2Fb", False), ("/api/a\\b", False), ("/api/a b", False), ("/api/a\nb", False),
    ("/api/a%00b", False), ("/api/" + "x" * 2000, False)])
def test_safe_api_path(path, ok):
    assert safe_api_path(path) is ok


def test_paths_outside_the_api_are_forbidden_and_never_reach_the_engine():
    engine = fake_engine()
    air = link(engine=engine)
    for path in ("/etc/passwd", "/api/../x", "/ble/enroll", "/ble/unknown"):
        assert air.central.request("GET", path).status == 403
    assert engine.calls == []


def test_methods_and_bodies_reach_the_engine_unchanged():
    engine = fake_engine()
    air = link(engine=engine)
    air.central.request("POST", "/api/jobs", b'{"tool":"autodiag"}')
    air.central.request("DELETE", "/api/reports/ab")
    assert engine.calls == [("POST", "/api/jobs", b'{"tool":"autodiag"}'), ("DELETE", "/api/reports/ab", b"")]


def test_a_reply_is_dropped_if_the_phone_left_while_the_engine_worked():
    queued = []

    class Manual:
        @staticmethod
        def submit(fn, *a):
            queued.append((fn, a))

    air = link(executor=Manual)
    plain = P.encode_request(P.Request(1, "GET", "/api/info"))
    for f in P.fragment(air.central.session.seal(plain), air.central.mtu):
        air.to_peripheral(f)
    assert len(queued) == 1
    before = len(air.down)
    air.peripheral.on_disconnect()
    for fn, a in queued:
        fn(*a)
    assert len(air.down) == before


def test_a_threaded_engine_still_answers():
    with ThreadPoolExecutor(max_workers=2) as pool:
        def slow(method, path, body):
            time.sleep(0.05)
            return 200, P.CT_JSON, b'{"slow":true}'
        air = link(engine=slow, executor=pool)
        assert json.loads(air.central.request("GET", "/api/x").body) == {"slow": True}


def test_http_engine_reports_an_unreachable_engine_as_a_502():
    status, ctype, body = http_engine("http://127.0.0.1:9", timeout=2)("GET", "/api/info", b"")
    assert status == 502 and ctype == P.CT_JSON and b"not reachable" in body


@contextlib.contextmanager
def engine_server(tmp_path, scenario="healthy"):
    """The real engine API (simulator HAL) on loopback, in a thread of its own."""
    from aiohttp import web
    from netscope.api.server import make_app
    from netscope.hal.sim import SimHal
    from netscope.reports import store as rstore

    loop, ready, box = asyncio.new_event_loop(), threading.Event(), {}

    async def start():
        runner = web.AppRunner(make_app(SimHal(scenario), rstore.ReportStore(tmp_path), UI))
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        box["runner"], box["port"] = runner, site._server.sockets[0].getsockname()[1]
        ready.set()

    def run():
        asyncio.set_event_loop(loop)
        loop.run_until_complete(start())
        loop.run_forever()

    t = threading.Thread(target=run, daemon=True)
    t.start()
    assert ready.wait(20), "the engine API did not start"
    try:
        yield f"http://127.0.0.1:{box['port']}"
    finally:
        with contextlib.suppress(Exception):
            asyncio.run_coroutine_threadsafe(box["runner"].cleanup(), loop).result(10)
        loop.call_soon_threadsafe(loop.stop)
        t.join(10)


def wait_job(central, jid):
    for _ in range(400):
        job = json.loads(central.request("GET", f"/api/jobs/{jid}").body)
        if job["state"] != "running":
            return job
        time.sleep(0.01)
    raise AssertionError("job did not finish")


def test_the_real_engine_over_the_link_end_to_end(tmp_path):
    """The flow the app performs: info, run a job, save a report, fetch the CSV and the PDF."""
    with engine_server(tmp_path, "no_internet") as base:
        air = link(engine=http_engine(base, timeout=30), mtu=185)
        c = air.central

        info = json.loads(c.request("GET", "/api/info").body)
        assert info["provenance"] == "simulated"

        r = c.request("POST", "/api/jobs", json.dumps(dict(tool="autodiag", params={})).encode())
        assert r.status in (200, 201)
        job = wait_job(c, json.loads(r.body)["id"])
        assert job["state"] == "done" and job["result"]["overall"] == "FAIL"

        res = job["result"]
        r = c.request("POST", "/api/reports", json.dumps(dict(
            job="WO-1", technician="M. T.", notes="over Bluetooth", test_type="Auto Diagnose",
            results=res["results"], diagnosis=res["diagnosis"], overall=res["overall"])).encode())
        assert r.status == 201
        rid = json.loads(r.body)["id"]

        csv = c.request("GET", f"/api/reports/{rid}/export.csv")
        assert csv.status == 200 and csv.ctype == P.CT_CSV and b"WO-1" in csv.body
        pdf = c.request("GET", f"/api/reports/{rid}/export.pdf")
        assert pdf.status == 200 and pdf.ctype == P.CT_PDF and pdf.body[:5] == b"%PDF-" and len(pdf.body) > 2000

        assert c.request("GET", "/api/reports/nonexistent/export.csv").status == 404


def test_the_speed_test_runs_over_the_link(tmp_path):
    with engine_server(tmp_path, "healthy") as base:
        c = link(engine=http_engine(base, timeout=30)).central

        def run(tool):
            r = c.request("POST", "/api/jobs", json.dumps(dict(tool=tool, params={})).encode())
            return wait_job(c, json.loads(r.body)["id"])
        assert run("dhcp")["state"] == "done"                          # the unit needs an address first
        job = run("speedtest")
        res = job["result"]["results"][0]
        assert job["state"] == "done" and res["status"] == "PASS" and "internet" in res["measurements"]


# --- storage -------------------------------------------------------------------------------------
def test_json_store_persists_enrolments_and_revocations(tmp_path):
    path = str(tmp_path / "ble.json")
    s = JsonSecretStore(path, PROV)
    pid, secret = s.enroll("alpha")
    again = JsonSecretStore(path)
    assert again.provisioning == PROV and again.secret_for(P.MODE_NORMAL, pid) == secret
    assert again.listing()[0]["label"] == "alpha"
    again.revoke(pid)
    assert JsonSecretStore(path).phones == {}


def test_json_store_file_is_private_and_left_complete(tmp_path):
    path = tmp_path / "ble.json"
    JsonSecretStore(str(path), PROV).enroll("alpha")
    if os.name == "posix":
        assert path.stat().st_mode & 0o077 == 0
    assert not (tmp_path / "ble.json.tmp").exists()
    json.loads(path.read_text())


def test_json_store_without_a_file_or_secret_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        JsonSecretStore(str(tmp_path / "missing.json"))


def test_the_provisioning_secret_must_be_16_bytes():
    with pytest.raises(ValueError):
        SecretStore(b"short")


def test_unique_phone_ids_even_when_the_random_source_repeats():
    # phone id 1 (and its secret), then id 1 again (taken), id 0 (not allowed), then id 2
    seq = iter([b"\0\0\0\1", bytes(16), b"\0\0\0\1", bytes(16), b"\0\0\0\2", bytes(16)])
    s = SecretStore(PROV, rng=lambda n: next(seq))
    a, _ = s.enroll("a")
    b, _ = s.enroll("b")
    assert (a, b) == (1, 2)
