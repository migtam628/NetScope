// The phone's side of the link, independent of how frames travel.
//
//   const c = new Central({ write: (frame) => characteristic.writeValueWithoutResponse(frame),
//                           secret, phoneId, mode, attMtu });
//   transport.onNotify = (frame) => c.feed(frame);
//   await c.start();
//   const res = await c.request("GET", "/api/info");
//
// Port of firmware/netscope/ble/central.py.  Sending and receiving are each serialised here because
// sealing and opening are asynchronous in WebCrypto, and a message must not overtake the one before it
// (the unit rejects a counter that is not higher than the last one it saw).

import * as P from "./protocol.js";

/** The link went away; not a protocol failure.  `code` is 0. */
export class LinkClosedError extends Error {
  constructor(reason) { super(reason); this.name = "LinkClosedError"; this.code = 0; }
}

export class Central {
  constructor({ write, secret, phoneId = 0, mode = P.MODE_NORMAL, attMtu = P.DEFAULT_ATT_MTU,
                caps = P.CAP_DEFLATE, onEvent = null, onError = null, timeoutMs = 10000, nonce = null }) {
    Object.assign(this, { _write: write, secret, phoneId, mode, attMtu, caps, onEvent, onError, timeoutMs });
    this.nonceC = nonce || globalThis.crypto.getRandomValues(new Uint8Array(16));
    this.session = null;
    this.mtu = attMtu;
    this.peerCaps = 0;
    this.error = null;
    this._reasm = new P.Reassembler();
    this._pending = new Map();
    this._nextId = 0;
    this._rx = Promise.resolve();
    this._tx = Promise.resolve();
    this._ack = null;
  }

  /** Send HELLO and wait for the unit's reply.  Rejects with a ProtocolError if the unit refuses. */
  async start() {
    const ack = new Promise((resolve, reject) => {
      this._ack = { resolve, reject, timer: setTimeout(() => reject(new Error("no HELLO reply from the unit")), this.timeoutMs) };
    });
    ack.catch(() => {});
    await this._write(P.encodeHello({ caps: this.caps, mode: this.mode, phoneId: this.phoneId,
      maxMtu: Math.min(this.attMtu, P.MAX_ATT_MTU), nonce: this.nonceC }));
    return ack;
  }

  /** Hand every notification from the unit's TX characteristic to this. */
  feed(frame) {
    frame = P.toBytes(frame);
    this._rx = this._rx.then(() => this._handle(frame)).catch((e) => this._fail(e));
  }

  async _handle(frame) {
    if (frame.length === 0) throw new P.ProtocolError(P.ERR_PROTOCOL, "empty frame");
    if (frame[0] >> 4 === P.KIND_CONTROL) {
      const c = P.decodeControl(frame);
      if (c.type === "hello_ack") {
        if (c.version !== P.VERSION) throw new P.ProtocolError(P.ERR_VERSION);
        this.session = await P.Session.create(this.secret, this.nonceC, c.nonce, "central");
        this.mtu = c.mtu;
        this.peerCaps = c.caps;
        if (this._ack) { clearTimeout(this._ack.timer); this._ack.resolve(); this._ack = null; }
      } else if (c.type === "error") {
        throw new P.ProtocolError(c.code, c.detail);
      } else {
        throw new P.ProtocolError(P.ERR_PROTOCOL, "unexpected control frame");
      }
      return;
    }
    const sealed = this._reasm.feed(frame);
    if (sealed === null) return;
    if (!this.session) throw new P.ProtocolError(P.ERR_PROTOCOL, "data before HELLO reply");
    const msg = await P.decodeMessage(await this.session.open(sealed));
    if (msg.type === "res") {
      const p = this._pending.get(msg.reqId);
      if (p) { clearTimeout(p.timer); this._pending.delete(msg.reqId); p.resolve(msg); }
    } else if (msg.type === "evt" && this.onEvent) {
      try { this.onEvent(msg); } catch { /* a listener's mistake must not break the link */ }
    }
  }

  _fail(e) {
    if (!(e instanceof P.ProtocolError) && !(e instanceof LinkClosedError)) e = new P.ProtocolError(P.ERR_PROTOCOL, String(e && e.message || e));
    if (!this.error) this.error = e;                 // the first error is the cause; later ones follow from it
    if (this._ack) { clearTimeout(this._ack.timer); this._ack.reject(this.error); this._ack = null; }
    for (const p of this._pending.values()) { clearTimeout(p.timer); p.reject(this.error); }
    this._pending.clear();
    if (this.onError) { try { this.onError(this.error); } catch { /* ignore */ } }
  }

  /** The link went away (the transport calls this); pending requests fail. */
  close(reason = "disconnected") {
    this._fail(new LinkClosedError(reason));
  }

  /** -> {status, ctype, contentType, body: Uint8Array}.  `body` may be a Uint8Array, a string or null. */
  request(method, path, body = null, timeoutMs = this.timeoutMs) {
    if (this.error) return Promise.reject(this.error);
    if (!this.session) return Promise.reject(new Error("call start() first"));
    const data = body == null ? new Uint8Array(0) : typeof body === "string" ? new TextEncoder().encode(body) : body;
    this._nextId = this._nextId % 0xffff + 1;
    const reqId = this._nextId;
    const reply = new Promise((resolve, reject) => {
      const timer = setTimeout(() => { this._pending.delete(reqId); reject(new Error(`no reply to ${method} ${path}`)); }, timeoutMs);
      this._pending.set(reqId, { resolve, reject, timer });
    });
    reply.catch(() => {});
    this._tx = this._tx.then(async () => {
      if (this.error) return;
      const plain = await P.encodeRequest({ reqId, method, path, body: data }, !!(this.peerCaps & P.CAP_DEFLATE));
      for (const frame of P.fragment(await this.session.seal(plain), this.mtu)) await this._write(frame);
    }).catch((e) => this._fail(e));
    return reply;
  }
}
