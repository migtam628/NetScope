// Checks the JavaScript protocol against the vectors Python generated (firmware/netscope/ble/vectors.json).
// Usage: node test/ble-vectors.mjs [path/to/vectors.json]     Exit status is 0 only if everything agrees.
import "./shim.mjs";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
import * as P from "../www/ble/protocol.js";

const here = dirname(fileURLToPath(import.meta.url));
const file = process.argv[2] || resolve(here, "../../firmware/netscope/ble/vectors.json");
const V = JSON.parse(readFileSync(file, "utf8"));

let n = 0;
const bad = [];
const eq = (what, got, want) => {
  n++;
  const g = got instanceof Uint8Array ? P.hex(got) : got, w = want instanceof Uint8Array ? P.hex(want) : want;
  if (JSON.stringify(g) !== JSON.stringify(w)) bad.push(`${what}\n    got  ${JSON.stringify(g)}\n    want ${JSON.stringify(w)}`);
};
const group = async (name, fn) => { try { await fn(); } catch (e) { n++; bad.push(`${name} threw ${e && e.stack || e}`); } };

const secret = P.unhex(V.secret), nonceC = P.unhex(V.nonce_c), nonceD = P.unhex(V.nonce_d);
eq("protocol version", P.VERSION, V.protocol_version);

await group("keys", async () => {
  const [c2d, d2c] = await P.deriveKeys(secret, nonceC, nonceD);
  eq("c2d key", c2d, V.keys.c2d);
  eq("d2c key", d2c, V.keys.d2c);
});

await group("control frames", async () => {
  for (const c of V.control) {
    const d = P.decodeControl(P.unhex(c.hex));
    eq(`${c.name} type`, d.type, c.type);
    if (c.type === "hello") {
      eq("hello fields", [d.version, d.caps, d.mode, d.phoneId, d.maxMtu, P.hex(d.nonce)], [c.version, c.caps, c.mode, c.phone_id, c.max_mtu, c.nonce]);
      eq("hello encode", P.encodeHello({ version: c.version, caps: c.caps, mode: c.mode, phoneId: c.phone_id, maxMtu: c.max_mtu, nonce: P.unhex(c.nonce) }), c.hex);
    } else if (c.type === "hello_ack") {
      eq("ack fields", [d.version, d.caps, d.mtu, P.hex(d.nonce)], [c.version, c.caps, c.mtu, c.nonce]);
      eq("ack encode", P.encodeHelloAck({ version: c.version, caps: c.caps, mtu: c.mtu, nonce: P.unhex(c.nonce) }), c.hex);
    } else {
      eq("error fields", [d.code, d.detail], [c.code, c.detail]);
      eq("error encode", P.encodeError(c.code, c.detail), c.hex);
    }
  }
});

await group("fragments", async () => {
  for (const f of V.fragments) {
    const sealed = P.unhex(f.sealed), frames = P.fragment(sealed, f.mtu);
    eq(`mtu ${f.mtu} frames`, frames.map(P.hex), f.frames);
    const r = new P.Reassembler();
    let out = null;
    for (const fr of f.frames) out = r.feed(P.unhex(fr));
    eq(`mtu ${f.mtu} reassembled`, out, sealed);
  }
});

await group("messages", async () => {
  for (const m of V.messages) {
    const f = m.fields, d = await P.decodeMessage(P.unhex(m.hex));
    eq(`${m.name} type`, d.type, f.type);
    eq(`${m.name} body`, d.body, f.body);
    let again;
    if (f.type === "req") {
      eq(`${m.name} fields`, [d.reqId, d.method, d.path], [f.req_id, f.method, f.path]);
      again = await P.encodeRequest({ reqId: f.req_id, method: f.method, path: f.path, body: P.unhex(f.body) });
    } else if (f.type === "res") {
      eq(`${m.name} fields`, [d.reqId, d.status, d.ctype], [f.req_id, f.status, f.ctype]);
      again = await P.encodeResponse({ reqId: f.req_id, status: f.status, ctype: f.ctype, body: P.unhex(f.body) });
    } else {
      eq(`${m.name} topic`, d.topic, f.topic);
      again = await P.encodeEvent({ topic: f.topic, body: P.unhex(f.body) });
    }
    eq(`${m.name} re-encoded`, again, m.hex);
  }
});

await group("sealing", async () => {
  const central = await P.Session.create(secret, nonceC, nonceD, "central");
  const unit = await P.Session.create(secret, nonceC, nonceD, "peripheral");
  const central2 = await P.Session.create(secret, nonceC, nonceD, "central");
  const unit2 = await P.Session.create(secret, nonceC, nonceD, "peripheral");
  for (const s of V.sealed) {
    const plain = P.unhex(s.plain), sealed = P.unhex(s.sealed);
    const [sender, receiver, opener] = s.dir === "c2d" ? [central, unit, unit2] : [unit, central, central2];
    eq(`${s.name} sealed`, await sender.seal(plain), sealed);              // AES-GCM is deterministic for a given nonce
    eq(`${s.name} opened`, await opener.open(sealed), plain);              // what Python sealed opens here
    void receiver;
  }
  // replay and tamper
  const first = P.unhex(V.sealed[0].sealed);
  for (const [what, fn] of [["replay", () => unit2.open(first)],
      ["tamper", () => { const b = first.slice(); b[b.length - 1] ^= 1; return (async () => (await P.Session.create(secret, nonceC, nonceD, "peripheral")).open(b))(); }]]) {
    try { await fn(); bad.push(`${what} was accepted`); } catch (e) { eq(`${what} code`, e.code, P.ERR_AUTH); }
  }
});

await group("compressed samples", async () => {
  for (const s of V.compressed_samples) {
    const packed = P.unhex(s.hex), plain = P.unhex(s.plain_hex);
    const a = await P.decodeMessage(packed), b = await P.decodeMessage(plain);
    eq("compressed decodes to the plain message", a, b);
    eq("compressed body", a.body, s.fields.body);
    // and what this side compresses, it can read back; Python reads it in test_ble_interop.py
    const again = a.type === "req" ? await P.encodeRequest(a, true) : a.type === "res" ? await P.encodeResponse(a, true) : await P.encodeEvent(a, true);
    eq("this side compresses it too", again.length < plain.length, true);
    eq("and reads it back", (await P.decodeMessage(again)).body, s.fields.body);
  }
});

await group("rejects bad input", async () => {
  const must = async (what, fn, code) => {
    try { await fn(); bad.push(`${what}: not rejected`); } catch (e) { eq(what, e.code, code); }
  };
  await must("empty message", () => P.decodeMessage(new Uint8Array(0)), P.ERR_PROTOCOL);
  await must("unknown message type", () => P.decodeMessage(Uint8Array.of(9)), P.ERR_PROTOCOL);
  await must("truncated request", () => P.decodeMessage(Uint8Array.of(1, 0, 1)), P.ERR_PROTOCOL);
  await must("bad method", () => P.decodeMessage(Uint8Array.of(1, 0, 1, 9, 0, 0, 0)), P.ERR_PROTOCOL);
  await must("bad utf-8 path", () => P.decodeMessage(Uint8Array.of(1, 0, 1, 1, 0, 0, 2, 0xff, 0xfe)), P.ERR_PROTOCOL);
  await must("truncated event", () => P.decodeMessage(Uint8Array.of(3, 5, 97, 98)), P.ERR_PROTOCOL);
  await must("not zlib", () => P.decodeMessage(Uint8Array.of(2, 0, 1, 0, 200, 0, 1, 1, 2, 3)), P.ERR_PROTOCOL);
  await must("mtu below minimum", () => P.chunkSize(63), P.ERR_PROTOCOL);
  const frames = P.fragment(new Uint8Array(500), 64);
  await must("lost fragment", () => { const r = new P.Reassembler(); r.feed(frames[0]); r.feed(frames[2]); }, P.ERR_LOST);
  await must("fragment without a start", () => new P.Reassembler().feed(frames[1]), P.ERR_LOST);
  await must("size limit", () => { const r = new P.Reassembler(100); for (const f of frames) r.feed(f); }, P.ERR_TOO_LARGE);
  // a decompression bomb: 4 MiB of zeros compresses to a few KiB
  const bomb = await (async () => {
    const cs = new CompressionStream("deflate");
    return new Uint8Array(await new Response(new Blob([new Uint8Array(4 << 20)]).stream().pipeThrough(cs)).arrayBuffer());
  })();
  await must("decompression bomb", () => P.decodeMessage(P.concat(Uint8Array.of(2, 0, 1, 0, 200, 0, 1), bomb)), P.ERR_TOO_LARGE);
});

if (bad.length) {
  console.error(`FAIL: ${bad.length} of ${n} checks\n` + bad.map((b) => "  - " + b).join("\n"));
  process.exit(1);
}
console.log(`ok: ${n} checks agree with ${file.split(/[\\/]/).slice(-3).join("/")}`);
