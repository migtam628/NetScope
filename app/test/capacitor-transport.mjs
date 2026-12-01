// The Capacitor transport against a FAKE Bluetooth plugin.  This checks our wiring (what we call, in what order,
// how frames are copied, how the MTU is capped, what happens when the link drops), not the real plugin or any
// radio: only a phone and a unit can say whether the real plugin behaves the way the fake does.
import assert from "node:assert/strict";
import { build } from "esbuild";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const stub = (name, body) => ({ name, setup(b) {
  b.onResolve({ filter: new RegExp("^" + name.replace(/[/@-]/g, (c) => "\\" + c) + "$") }, () => ({ path: name, namespace: "fake" }));
  b.onLoad({ filter: /.*/, namespace: "fake" }, (a) => a.path === name ? { contents: body, loader: "js" } : undefined);
} });

const out = await build({
  entryPoints: [join(here, "../native/capacitor-entry.js")], bundle: true, format: "esm", write: false, target: "es2020",
  plugins: [
    stub("@capacitor-community/bluetooth-le", "export const BleClient = globalThis.__fake.BleClient;"),
    stub("@capacitor/filesystem", "export const Filesystem = globalThis.__fake.Filesystem; export const Directory = { Cache: 'CACHE' };"),
    stub("@capacitor/share", "export const Share = globalThis.__fake.Share;"),
  ],
});
const calls = [];
let notify = null, onDisc = null, mtu = 247, mtuFails = false, inflight = 0, maxInflight = 0;
globalThis.__fake = {
  BleClient: {
    initialize: async (o) => { calls.push(["initialize", o]); },
    requestDevice: async (o) => { calls.push(["requestDevice", o]); return { deviceId: "AA:BB", name: "NetScope X0" }; },
    connect: async (id, cb) => { calls.push(["connect", id]); onDisc = cb; },
    getMtu: async () => { if (mtuFails) throw new Error("no"); return mtu; },
    startNotifications: async (id, s, c, cb) => { calls.push(["startNotifications", c]); notify = cb; },
    writeWithoutResponse: async (id, s, c, v) => {
      calls.push(["write", c, Array.from(new Uint8Array(v.buffer, v.byteOffset, v.byteLength))]);
      maxInflight = Math.max(maxInflight, ++inflight);
      await new Promise((r) => setTimeout(r, 8));
      inflight--;
    },
    read: async () => { const b = new TextEncoder().encode('{"p":1,"id":"NSX0-1"}'); return new DataView(b.buffer); },
    disconnect: async (id) => { calls.push(["disconnect", id]); },
  },
  Filesystem: { writeFile: async (o) => { calls.push(["writeFile", o]); return { uri: "file:///cache/" + o.path }; } },
  Share: { share: async (o) => { calls.push(["share", o]); } },
};
const mod = await import("data:text/javascript;base64," + Buffer.from(out.outputFiles[0].text).toString("base64"));
const P = await import("../www/ble/protocol.js");

const t = new mod.CapacitorTransport();
assert.equal(t.kind, "native");
assert.equal(await t.available(), true);

const picked = await t.pick();
assert.deepEqual(calls[0], ["initialize", { androidNeverForLocation: true }]);
assert.deepEqual(calls[1], ["requestDevice", { services: [P.SERVICE_UUID] }]);
assert.deepEqual(picked, { deviceId: "AA:BB", name: "NetScope X0" });

// MTU: the plugin's figure is used, capped at the protocol's maximum
mtu = 1000;
let link = await t.open(picked);
assert.equal(link.attMtu, P.MAX_ATT_MTU);
mtu = 247;
link = await t.open(picked);
assert.equal(link.attMtu, 247);
mtuFails = true;
link = await t.open(picked);
assert.equal(link.attMtu, 185, "when the MTU cannot be read the default stands");
mtuFails = false;
assert.deepEqual(calls.filter((c) => c[0] === "startNotifications").map((c) => c[1]).every((c) => c === P.TX_UUID), true);

// notifications are copied out of the plugin's DataView, so a later change to its buffer cannot alter a frame
const got = [];
link.onFrame = (f) => got.push(f);
const buf = new Uint8Array([1, 2, 3, 4, 5, 6]);
notify(new DataView(buf.buffer, 2, 3));
buf.fill(9);
assert.deepEqual(Array.from(got[0]), [3, 4, 5]);
assert.ok(got[0] instanceof Uint8Array);

// writes go out one at a time, in order, to the RX characteristic, exactly the frame's bytes (a sub-view too)
calls.length = 0;
const whole = new Uint8Array([10, 11, 12, 13, 14, 15, 16]);
await Promise.all([link.write(whole.subarray(1, 4)), link.write(new Uint8Array([20])), link.write(new Uint8Array([30, 31]))]);
const writes = calls.filter((c) => c[0] === "write");
assert.deepEqual(writes.map((w) => w[2]), [[11, 12, 13], [20], [30, 31]]);
assert.ok(writes.every((w) => w[1] === P.RX_UUID));
assert.equal(maxInflight, 1, "a write without response must not start while another is pending");

// info, drop, close
assert.deepEqual(await link.readInfo(), { p: 1, id: "NSX0-1" });
let closed = 0;
link.onClose = () => closed++;
onDisc("AA:BB");
assert.equal(closed, 1);
link.close();
await new Promise((r) => setTimeout(r, 5));
assert.ok(calls.some((c) => c[0] === "disconnect" && c[1] === "AA:BB"));

// saving a report: written to the cache as base64 and handed to the share sheet
calls.length = 0;
const pdf = new Uint8Array(70000).map((_, i) => i % 251);                // longer than one btoa chunk
await mod.nativeSave("report.pdf", "application/pdf", pdf);
const w = calls.find((c) => c[0] === "writeFile")[1];
assert.equal(w.path, "report.pdf");
assert.equal(w.directory, "CACHE");
assert.deepEqual(Array.from(Buffer.from(w.data, "base64")), Array.from(pdf));
assert.deepEqual(calls.find((c) => c[0] === "share")[1], { title: "report.pdf", files: ["file:///cache/report.pdf"] });
console.log("capacitor-transport: ok");
