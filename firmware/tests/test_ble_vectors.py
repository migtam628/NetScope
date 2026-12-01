"""The committed test vectors are what the generator produces, and they decode as they claim."""
import json

from netscope.ble import protocol as P
from netscope.ble import vectors as V


def committed():
    return json.loads(V.PATH.read_text(encoding="utf-8"))


def test_committed_vectors_are_current():
    d = committed()
    d.pop("compressed_samples")
    assert d == V.build(), "run: python -m netscope.ble.vectors  (and re-run app/test/ble-vectors.mjs)"


def test_vector_file_has_unix_line_endings_and_a_trailing_newline():
    raw = V.PATH.read_bytes()
    assert b"\r" not in raw and raw.endswith(b"\n")


def test_every_message_vector_decodes_to_its_fields():
    for m in committed()["messages"]:
        msg = P.decode_message(bytes.fromhex(m["hex"]))
        assert V._fields(msg) == m["fields"], m["name"]


def test_sealed_vectors_open_with_the_stated_keys():
    d = committed()
    central = P.Session(bytes.fromhex(d["secret"]), bytes.fromhex(d["nonce_c"]), bytes.fromhex(d["nonce_d"]), "central")
    unit = P.Session(bytes.fromhex(d["secret"]), bytes.fromhex(d["nonce_c"]), bytes.fromhex(d["nonce_d"]), "peripheral")
    for s in d["sealed"]:
        opener = unit if s["dir"] == "c2d" else central
        assert opener.open(bytes.fromhex(s["sealed"])).hex() == s["plain"], s["name"]


def test_control_and_fragment_vectors():
    d = committed()
    for c in d["control"]:
        assert c["hex"] and P.decode_control(bytes.fromhex(c["hex"])) is not None
    for f in d["fragments"]:
        r, out = P.Reassembler(), None
        for fr in f["frames"]:
            out = r.feed(bytes.fromhex(fr))
        assert out.hex() == f["sealed"]


def test_compressed_samples_are_zlib_and_decode_to_the_plain_message():
    for s in committed()["compressed_samples"]:
        packed, plain = bytes.fromhex(s["hex"]), bytes.fromhex(s["plain_hex"])
        assert len(packed) < len(plain)
        assert P.decode_message(packed) == P.decode_message(plain)
        assert V._fields(P.decode_message(packed)) == s["fields"]
