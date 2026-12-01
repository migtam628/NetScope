"""A reference central (the phone's side) in Python.

The phone app uses `app/www/ble/central.js`.  This one exists so the protocol can be tested end to end
in Python, and so a script on a laptop can drive a unit.  It is transport-independent: give it a `write`
function that puts a frame on the RX characteristic, and call `feed` with every TX notification.
"""
from __future__ import annotations

import os
import threading
from typing import Callable

from . import protocol as P


class Central:
    def __init__(self, write: Callable[[bytes], None], secret: bytes, *, phone_id: int = 0,
                 mode: int = P.MODE_NORMAL, att_mtu: int = P.DEFAULT_ATT_MTU, caps: int = P.CAP_DEFLATE,
                 rng=os.urandom, on_event: Callable[[P.Event], None] | None = None, timeout: float = 10.0):
        self._write, self._secret, self.phone_id, self.mode = write, secret, phone_id, mode
        self.att_mtu, self.caps, self._rng, self.on_event, self.timeout = att_mtu, caps, rng, on_event, timeout
        self.session: P.Session | None = None
        self.mtu, self.peer_caps = att_mtu, 0
        self.error: P.ProtocolError | None = None
        self._nonce_c = rng(16)
        self._reasm = P.Reassembler()
        self._cond = threading.Condition()
        self._tx_lock = threading.Lock()      # sealing and writing happen together, or messages overtake each other
        self._results: dict[int, P.Response] = {}
        self._next_id = 0

    # -- connecting
    def start(self) -> None:
        """Send HELLO and wait for the peripheral's reply.  Raises ProtocolError if it refuses."""
        self._write(P.encode_hello(P.Hello(P.VERSION, self.caps, self.mode, self.phone_id,
                                           min(self.att_mtu, P.MAX_ATT_MTU), self._nonce_c)))
        with self._cond:
            if not self._cond.wait_for(lambda: self.session is not None or self.error, self.timeout):
                raise TimeoutError("no HELLO reply from the unit")
        if self.error:
            raise self.error

    def feed(self, frame: bytes) -> None:
        """Hand every TX notification to this."""
        try:
            if frame[0] >> 4 == P.KIND_CONTROL:
                c = P.decode_control(frame)
                if isinstance(c, P.HelloAck):
                    if c.version != P.VERSION:
                        raise P.ProtocolError(P.ERR_VERSION)
                    with self._cond:
                        self.session = P.Session(self._secret, self._nonce_c, c.nonce, "central")
                        self.mtu, self.peer_caps = c.mtu, c.caps
                        self._cond.notify_all()
                elif isinstance(c, tuple):
                    raise P.ProtocolError(c[0], c[1])
                return
            sealed = self._reasm.feed(frame)
            if sealed is None:
                return
            if self.session is None:
                raise P.ProtocolError(P.ERR_PROTOCOL, "data before HELLO reply")
            msg = P.decode_message(self.session.open(sealed))     # a unit without the secret fails here
            if isinstance(msg, P.Response):
                with self._cond:
                    self._results[msg.req_id] = msg
                    self._cond.notify_all()
            elif isinstance(msg, P.Event) and self.on_event:
                self.on_event(msg)
        except P.ProtocolError as e:
            with self._cond:
                self.error = self.error or e            # the first error is the cause; later ones follow from it
                self._cond.notify_all()

    # -- using it
    def request(self, method: str, path: str, body: bytes = b"", timeout: float | None = None) -> P.Response:
        if self.session is None:
            raise RuntimeError("call start() first")
        with self._cond:
            self._next_id = self._next_id % 0xFFFF + 1
            rid = self._next_id
        plain = P.encode_request(P.Request(rid, method, path, body), bool(self.peer_caps & P.CAP_DEFLATE))
        with self._tx_lock:
            for frame in P.fragment(self.session.seal(plain), self.mtu):
                self._write(frame)
        with self._cond:
            if not self._cond.wait_for(lambda: rid in self._results or self.error, timeout or self.timeout):
                raise TimeoutError(f"no reply to {method} {path}")
            if rid in self._results:
                return self._results.pop(rid)
        raise self.error
