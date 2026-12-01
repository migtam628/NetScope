// A phone, for the interoperability test.  Talks to a Python Peripheral through this process's stdio:
//   stdin  "F <hex>"  a notification from the unit (TX characteristic)
//   stdout "F <hex>"  a write to the unit (RX characteristic);  "D" the phone disconnects;  "R <json>" the result
// Usage: node test/ble-interop.mjs <provisioning-secret-hex> <att-mtu>
// It pairs, enrols, reconnects as the enrolled phone, and exercises the link; see firmware/tests/test_ble_interop.py.
import "./shim.mjs";
import readline from "node:readline";
import * as P from "../www/ble/protocol.js";
import { Central } from "../www/ble/central.js";

const prov = P.unhex(process.argv[2]);
const attMtu = Number(process.argv[3] || 185);
const out = (s) => process.stdout.write(s + "\n");
const text = (r) => new TextDecoder().decode(r.body);
const json = (r) => JSON.parse(text(r));

let central = null;
const events = [];
readline.createInterface({ input: process.stdin }).on("line", (line) => {
  if (line.startsWith("F ") && central) central.feed(P.unhex(line.slice(2).trim()));
});

async function connect(opts) {
  central = new Central({ write: async (f) => out("F " + P.hex(f)), attMtu, timeoutMs: 20000,
    onEvent: (e) => events.push({ topic: e.topic, body: new TextDecoder().decode(e.body) }), ...opts });
  await central.start();
  return central;
}

// deterministic "random" bytes: a linear congruential generator, so the test is repeatable
function noise(n, seed = 1) {
  const b = new Uint8Array(n);
  let s = seed >>> 0;
  for (let i = 0; i < n; i++) { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; b[i] = s >>> 24; }
  return b;
}
const same = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);

const checks = {};
try {
  // 1. pair: the label secret, pairing mode, enrol
  let c = await connect({ secret: prov, mode: P.MODE_PAIRING });
  checks.negotiatedMtu = c.mtu;
  const enrol = await c.request("POST", "/ble/enroll", JSON.stringify({ label: "interop phone" }));
  checks.enrolStatus = enrol.status;
  checks.pairingOnlyEnrols = (await c.request("GET", "/api/info")).status;       // 403
  const creds = json(enrol);
  out("D");

  // 2. connect as the enrolled phone
  c = await connect({ secret: P.unhex(creds.secret), phoneId: parseInt(creds.phone_id, 16) });
  checks.info = json(await c.request("GET", "/api/info"));

  const blob = noise(30000);                                    // incompressible: many fragments each way
  const echoed = await c.request("POST", "/api/echo", blob);
  checks.echoIncompressible = same(echoed.body, blob) && echoed.ctype === P.CT_BINARY;

  const zeros = new Uint8Array(20000).map((_, i) => 65 + (i % 7));   // compressible: the phone deflates it
  checks.echoCompressible = same((await c.request("POST", "/api/echo", zeros)).body, zeros);

  const big = await c.request("GET", "/api/big");
  const rows = json(big);
  checks.bigRows = rows.length;
  checks.bigLast = rows[rows.length - 1].n;

  checks.boom = (await c.request("GET", "/api/boom")).status;
  checks.forbidden = (await c.request("GET", "/etc/passwd")).status;
  checks.traversal = (await c.request("GET", "/api/../etc/passwd")).status;

  events.length = 0;
  const emit = await c.request("GET", "/api/emit");
  checks.emitStatus = emit.status;
  checks.events = events.slice();

  // many requests at once: they must still reach the unit in counter order
  const many = await Promise.all(Array.from({ length: 24 }, (_, i) => c.request("GET", `/api/n/${i}`)));
  checks.manyOk = many.every((r, i) => r.status === 200 && json(r).path === `/api/n/${i}`);

  checks.phones = json(await c.request("GET", "/ble/phones")).length;
  checks.revoke = (await c.request("DELETE", `/ble/phones/${creds.phone_id}`)).status;
  out("D");

  // 3. the revoked phone is refused at its first message
  c = await connect({ secret: P.unhex(creds.secret), phoneId: parseInt(creds.phone_id, 16) });
  try { await c.request("GET", "/api/info"); checks.revokedCode = 0; } catch (e) { checks.revokedCode = e.code; }

  out("R " + JSON.stringify({ ok: true, checks }));
  process.exit(0);
} catch (e) {
  out("R " + JSON.stringify({ ok: false, error: String(e && e.stack || e), checks }));
  process.exit(1);
}
