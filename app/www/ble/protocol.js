// NetScope Bluetooth LE link protocol, version 1.
//
// A port of firmware/netscope/ble/protocol.py.  The two are kept in step by firmware/netscope/ble/vectors.json
// (checked by app/test/ble-vectors.mjs) and by a live conversation between this code and the Python
// peripheral (firmware/tests/test_ble_interop.py).  The specification is docs/17-ble-protocol.md.
//
// Needs WebCrypto (HKDF, AES-GCM) and the Compression Streams API ("deflate" is the zlib format).
// It has been reviewed by nobody but its author.

export const VERSION = 1;

export const SERVICE_UUID = "4e530001-6d0a-4b0f-9d27-7c3d5a9e1b00";
export const RX_UUID = "4e530002-6d0a-4b0f-9d27-7c3d5a9e1b00";     // phone -> unit: write, write without response
export const TX_UUID = "4e530003-6d0a-4b0f-9d27-7c3d5a9e1b00";     // unit -> phone: notify
export const INFO_UUID = "4e530004-6d0a-4b0f-9d27-7c3d5a9e1b00";   // read: identity only

export const MIN_ATT_MTU = 64, DEFAULT_ATT_MTU = 185, MAX_ATT_MTU = 517;
export const FRAME_HEADER = 3, MAX_MESSAGE = 1 << 20, MAX_PATH = 1024;
export const KIND_CONTROL = 0, KIND_DATA = 1;
export const CTRL_HELLO = 1, CTRL_HELLO_ACK = 2, CTRL_ERROR = 3;
export const FLAG_START = 1, FLAG_END = 2;
export const CAP_DEFLATE = 1;
export const MODE_NORMAL = 0, MODE_PAIRING = 1;

export const ERR_VERSION = 1, ERR_AUTH = 2, ERR_BUSY = 3, ERR_PROTOCOL = 4, ERR_TOO_LARGE = 5,
  ERR_LOST = 6, ERR_NOT_PAIRING = 7, ERR_FORBIDDEN = 8;
export const ERR_NAMES = {
  1: "unsupported protocol version", 2: "authentication failed", 3: "busy, try again later",
  4: "protocol error", 5: "message too large", 6: "a fragment was lost",
  7: "unit is not in pairing mode", 8: "request not allowed",
};

export const MSG_REQ = 1, MSG_RES = 2, MSG_EVT = 3;
export const METHODS = { GET: 1, POST: 2, DELETE: 3 };
const METHOD_NAMES = { 1: "GET", 2: "POST", 3: "DELETE" };
export const CT_JSON = 0, CT_CSV = 1, CT_PDF = 2, CT_BINARY = 3, CT_TEXT = 4;
export const CONTENT_TYPES = ["application/json", "text/csv", "application/pdf",
  "application/octet-stream", "text/plain"];
const MSG_FLAG_DEFLATE = 1, COMPRESS_MIN = 200;

export class ProtocolError extends Error {
  constructor(code, detail = "") {
    super(ERR_NAMES[code] ? ERR_NAMES[code] + (detail ? ": " + detail : "") : "error" + (detail ? ": " + detail : ""));
    this.name = "ProtocolError";
    this.code = code;
    this.detail = detail;
  }
}

// --- bytes ------------------------------------------------------------------------------------------
const enc = new TextEncoder();
const dec = new TextDecoder("utf-8", { fatal: true });
const lossy = new TextDecoder("utf-8");

export const toBytes = (x) => (x instanceof Uint8Array ? x : new Uint8Array(x));
export function concat(...parts) {
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let o = 0;
  for (const p of parts) { out.set(p, o); o += p.length; }
  return out;
}
export const hex = (b) => Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
export function unhex(s) {
  if (s.length % 2 || /[^0-9a-f]/i.test(s)) throw new Error("bad hex");
  const out = new Uint8Array(s.length / 2);
  for (let i = 0; i < out.length; i++) out[i] = parseInt(s.substr(i * 2, 2), 16);
  return out;
}
const u16 = (n) => Uint8Array.of(n >> 8 & 255, n & 255);
const u32 = (n) => Uint8Array.of(n >>> 24 & 255, n >>> 16 & 255, n >>> 8 & 255, n & 255);
const view = (b) => new DataView(b.buffer, b.byteOffset, b.byteLength);

// --- control frames ---------------------------------------------------------------------------------
export function encodeHello({ version = VERSION, caps = 0, mode = MODE_NORMAL, phoneId = 0, maxMtu = DEFAULT_ATT_MTU, nonce }) {
  return concat(Uint8Array.of(KIND_CONTROL << 4 | CTRL_HELLO, version, caps, mode), u32(phoneId), u16(maxMtu), nonce);
}
export function encodeHelloAck({ version = VERSION, caps = 0, mtu, nonce }) {
  return concat(Uint8Array.of(KIND_CONTROL << 4 | CTRL_HELLO_ACK, version, caps), u16(mtu), nonce);
}
export function encodeError(code, detail = "") {
  return concat(Uint8Array.of(KIND_CONTROL << 4 | CTRL_ERROR, code), enc.encode(detail).subarray(0, 40));
}

/** -> {type:"hello"|"hello_ack"|"error", ...}.  Throws ProtocolError for anything else. */
export function decodeControl(frame) {
  frame = toBytes(frame);
  if (frame.length < 1 || frame[0] >> 4 !== KIND_CONTROL) throw new ProtocolError(ERR_PROTOCOL, "not a control frame");
  const low = frame[0] & 15, body = frame.length - 1, v = view(frame);
  if (low === CTRL_HELLO && body === 25) {
    return { type: "hello", version: frame[1], caps: frame[2], mode: frame[3], phoneId: v.getUint32(4),
      maxMtu: v.getUint16(8), nonce: frame.slice(10) };
  }
  if (low === CTRL_HELLO_ACK && body === 20) {
    return { type: "hello_ack", version: frame[1], caps: frame[2], mtu: v.getUint16(3), nonce: frame.slice(5) };
  }
  if (low === CTRL_ERROR && body >= 1) return { type: "error", code: frame[1], detail: lossy.decode(frame.subarray(2)) };
  throw new ProtocolError(ERR_PROTOCOL, "malformed control frame");
}

// --- fragmentation ----------------------------------------------------------------------------------
export function chunkSize(attMtu) {
  if (attMtu < MIN_ATT_MTU) throw new ProtocolError(ERR_PROTOCOL, `ATT_MTU ${attMtu} is below the minimum ${MIN_ATT_MTU}`);
  return Math.min(attMtu, MAX_ATT_MTU) - 3 - FRAME_HEADER;
}

/** Split one sealed message into data frames that each fit in one GATT write or notification. */
export function fragment(sealed, attMtu) {
  const n = chunkSize(attMtu), count = Math.max(1, Math.ceil(sealed.length / n)), out = [];
  if (count > 0xffff) throw new ProtocolError(ERR_TOO_LARGE, "too many fragments");
  for (let i = 0; i < count; i++) {
    const flags = (i === 0 ? FLAG_START : 0) | (i === count - 1 ? FLAG_END : 0);
    out.push(concat(Uint8Array.of(KIND_DATA << 4 | flags), u16(i), sealed.subarray(i * n, (i + 1) * n)));
  }
  return out;
}

export class Reassembler {
  constructor(limit = MAX_MESSAGE + 64) { this.limit = limit; this.reset(); }
  reset() { this.parts = null; this.size = 0; this.next = 0; }
  /** Returns the sealed message when its last frame arrives, otherwise null. */
  feed(frame) {
    frame = toBytes(frame);
    if (frame.length < FRAME_HEADER || frame[0] >> 4 !== KIND_DATA) throw new ProtocolError(ERR_PROTOCOL, "not a data frame");
    const flags = frame[0] & 15, seq = view(frame).getUint16(1);
    if (flags & FLAG_START) { this.parts = []; this.size = 0; this.next = 0; }
    if (this.parts === null) throw new ProtocolError(ERR_LOST, "data without a start");
    if (seq !== this.next) {
      const want = this.next;
      this.reset();
      throw new ProtocolError(ERR_LOST, `expected fragment ${want}, got ${seq}`);
    }
    const body = frame.subarray(FRAME_HEADER);
    this.parts.push(body);
    this.size += body.length;
    this.next++;
    if (this.size > this.limit) { this.reset(); throw new ProtocolError(ERR_TOO_LARGE); }
    if (flags & FLAG_END) {
      const done = concat(...this.parts);
      this.reset();
      return done;
    }
    return null;
  }
}

// --- keys and sealing -------------------------------------------------------------------------------
const subtle = () => {
  const c = globalThis.crypto;
  if (!c || !c.subtle) throw new Error("WebCrypto is not available (it needs a secure context)");
  return c.subtle;
};

export async function hkdfSha256(secret, salt, info, length = 32) {
  const key = await subtle().importKey("raw", secret, "HKDF", false, ["deriveBits"]);
  return new Uint8Array(await subtle().deriveBits({ name: "HKDF", hash: "SHA-256", salt, info: enc.encode(info) }, key, length * 8));
}

/** -> [central-to-unit key, unit-to-central key], 32 bytes each. */
export async function deriveKeys(secret, nonceC, nonceD) {
  const salt = concat(nonceC, nonceD);
  return [await hkdfSha256(secret, salt, "netscope-ble-v1 c2d"), await hkdfSha256(secret, salt, "netscope-ble-v1 d2c")];
}

export const C2D = 0, D2C = 1;
const counterBytes = (c) => { const b = new Uint8Array(8); view(b).setBigUint64(0, BigInt(c)); return b; };
const nonceOf = (dir, c) => concat(Uint8Array.of(dir, 0, 0, 0), counterBytes(c));
const aadOf = (dir, c) => concat(enc.encode("NS1"), Uint8Array.of(dir), counterBytes(c));

/** The two keys and two message counters of one connection (see protocol.py for the layout).
 *  Not safe for concurrent use: seal() and open() calls must each be made one after the other. */
export class Session {
  static async create(secret, nonceC, nonceD, role) {
    if (role !== "central" && role !== "peripheral") throw new Error("role is 'central' or 'peripheral'");
    if (secret.length !== 16 || nonceC.length !== 16 || nonceD.length !== 16) throw new Error("secret and both nonces are 16 bytes");
    const [c2d, d2c] = await deriveKeys(secret, nonceC, nonceD);
    const central = role === "central", imp = (k) => subtle().importKey("raw", k, "AES-GCM", false, ["encrypt", "decrypt"]);
    const s = new Session();
    s.sendDir = central ? C2D : D2C;
    s.recvDir = central ? D2C : C2D;
    s.sendKey = await imp(central ? c2d : d2c);
    s.recvKey = await imp(central ? d2c : c2d);
    s.sendCounter = 0;
    s.recvLast = -1n;
    return s;
  }
  async seal(plain) {
    const c = this.sendCounter++;
    const ct = await subtle().encrypt({ name: "AES-GCM", iv: nonceOf(this.sendDir, c), additionalData: aadOf(this.sendDir, c), tagLength: 128 }, this.sendKey, plain);
    return concat(counterBytes(c), new Uint8Array(ct));
  }
  async open(sealed) {
    if (sealed.length < 24) throw new ProtocolError(ERR_PROTOCOL, "sealed message too short");
    const big = view(sealed).getBigUint64(0);
    if (big <= this.recvLast) throw new ProtocolError(ERR_AUTH, "replayed or out-of-order message");
    let plain;
    try {
      plain = await subtle().decrypt({ name: "AES-GCM", iv: nonceOf(this.recvDir, big), additionalData: aadOf(this.recvDir, big), tagLength: 128 }, this.recvKey, sealed.subarray(8));
    } catch {
      throw new ProtocolError(ERR_AUTH);
    }
    this.recvLast = big;
    return new Uint8Array(plain);
  }
}

// --- compression ------------------------------------------------------------------------------------
async function collect(readable, limit) {
  const reader = readable.getReader(), parts = [];
  let n = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    n += value.length;
    if (n > limit) {
      reader.cancel().catch(() => {});                // stop the stream; whatever it says about that does not matter
      throw new ProtocolError(ERR_TOO_LARGE, "decompressed body too large");
    }
    parts.push(value);
  }
  return concat(...parts);
}
const through = (bytes, stream) => new Blob([bytes]).stream().pipeThrough(stream);

async function packBody(body, mayCompress) {
  if (mayCompress && body.length >= COMPRESS_MIN && typeof CompressionStream === "function") {
    const packed = await collect(through(body, new CompressionStream("deflate")), MAX_MESSAGE * 2);
    if (packed.length < body.length) return [MSG_FLAG_DEFLATE, packed];
  }
  return [0, body];
}
async function unpackBody(flags, body) {
  if (!(flags & MSG_FLAG_DEFLATE)) return body;
  if (typeof DecompressionStream !== "function") throw new ProtocolError(ERR_PROTOCOL, "this runtime cannot decompress");
  try {
    return await collect(through(body, new DecompressionStream("deflate")), MAX_MESSAGE);
  } catch (e) {
    if (e instanceof ProtocolError) throw e;
    throw new ProtocolError(ERR_PROTOCOL, "bad compressed body");
  }
}

// --- messages ---------------------------------------------------------------------------------------
export async function encodeRequest({ reqId, method, path, body = new Uint8Array(0) }, compress = false) {
  const p = enc.encode(path);
  if (!(method in METHODS) || p.length > MAX_PATH) throw new ProtocolError(ERR_PROTOCOL, "bad method or path");
  const [flags, b] = await packBody(body, compress);
  return concat(Uint8Array.of(MSG_REQ), u16(reqId), Uint8Array.of(METHODS[method], flags), u16(p.length), p, b);
}
export async function encodeResponse({ reqId, status, ctype = CT_JSON, body = new Uint8Array(0) }, compress = false) {
  const [flags, b] = await packBody(body, compress);
  return concat(Uint8Array.of(MSG_RES), u16(reqId), u16(status), Uint8Array.of(ctype, flags), b);
}
export async function encodeEvent({ topic, body = new Uint8Array(0) }, compress = false) {
  const t = enc.encode(topic);
  if (t.length > 255) throw new ProtocolError(ERR_PROTOCOL, "topic too long");
  const [flags, b] = await packBody(body, compress);
  return concat(Uint8Array.of(MSG_EVT, t.length), t, Uint8Array.of(flags), b);
}

/** -> {type:"req",reqId,method,path,body} | {type:"res",reqId,status,ctype,contentType,body} | {type:"evt",topic,body} */
export async function decodeMessage(plain) {
  plain = toBytes(plain);
  try {
    const v = view(plain);
    if (plain[0] === MSG_REQ) {
      const method = METHOD_NAMES[plain[3]], plen = v.getUint16(5);
      if (!method || plen > MAX_PATH || plain.length < 7 + plen) throw new ProtocolError(ERR_PROTOCOL, "bad method or path length");
      return { type: "req", reqId: v.getUint16(1), method, path: dec.decode(plain.subarray(7, 7 + plen)),
        body: await unpackBody(plain[4], plain.subarray(7 + plen)) };
    }
    if (plain[0] === MSG_RES) {
      if (plain.length < 7) throw new RangeError("short");
      const ctype = plain[5];
      return { type: "res", reqId: v.getUint16(1), status: v.getUint16(3), ctype,
        contentType: CONTENT_TYPES[ctype] || "application/octet-stream", body: await unpackBody(plain[6], plain.subarray(7)) };
    }
    if (plain[0] === MSG_EVT) {
      const tl = plain[1];
      if (plain.length < 3 + tl) throw new RangeError("short");
      return { type: "evt", topic: dec.decode(plain.subarray(2, 2 + tl)), body: await unpackBody(plain[2 + tl], plain.subarray(3 + tl)) };
    }
  } catch (e) {
    if (e instanceof ProtocolError) throw e;
  }
  throw new ProtocolError(ERR_PROTOCOL, "malformed message");
}
