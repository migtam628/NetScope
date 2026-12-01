// NetScope phone app: finds a unit, pairs, connects over Bluetooth LE, and shows the unit's own touch UI.
//
// Honest status: written and tested against a SIMULATED unit (firmware/netscope/ble/simserver.py), which runs
// the real protocol over a WebSocket.  It has not been run with a real radio, a real unit, or on a phone.
import * as P from "./ble/protocol.js";
import { Central } from "./ble/central.js";
import { parseLabel, scanQr } from "./label.js";
import { UnitStore } from "./store.js";
import { SimulatedTransport } from "./transports/simulated.js";
import { WebBluetoothTransport } from "./transports/webbluetooth.js";

const $ = (s, el = document) => el.querySelector(s);
const h = (tag, attrs = {}, ...kids) => {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(kid));
  return el;
};
const screen = $("#screen"), titleEl = $("#title"), badge = $("#badge"), back = $("#back"), menu = $("#menu");

const app = {
  store: new UnitStore(),
  transports: [],
  cur: null,                       // {unit, transport, link, central, sim}
  async request(method, path, body, timeoutMs) {
    if (!this.cur || !this.cur.central) throw new Error("not connected to a unit");
    return this.cur.central.request(method, path, body, timeoutMs);
  },
  async download(path) {
    const res = await this.request("GET", path, null, 120000);
    if (res.status !== 200) throw new Error(`the unit answered ${res.status}`);
    const m = /reports\/([^/]+)\/export\.(\w+)/.exec(path);
    await saveFile(m ? `${m[1]}.${m[2]}` : path.split("/").pop(), res.contentType, res.body);
  },
};
window.nsApp = app;                // used by the touch UI's frame (ui-shim.js) and by tests

// ---- small helpers --------------------------------------------------------------------------------
let toastTimer;
function toast(text, ms = 4000) {
  const t = $("#toast");
  t.textContent = text;
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, ms);
}
async function saveFile(name, type, bytes) {
  if (app.nativeSave) return app.nativeSave(name, type, bytes);          // set by the native wrapper, when there is one
  const url = URL.createObjectURL(new Blob([bytes], { type }));
  const a = h("a", { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
const text = (res) => new TextDecoder().decode(res.body);
const json = (res) => JSON.parse(text(res));
const spinner = (msg) => h("p", {}, h("span", { class: "spin" }), "  ", msg);
function setBar({ title = "NetScope", back: b = null, badgeText = null, dot = false, showMenu = false }) {
  titleEl.textContent = title;
  back.hidden = !b;
  back.onclick = b;
  badge.hidden = !badgeText;
  badge.textContent = badgeText || "";
  badge.className = dot ? "dot" : "";
  menu.hidden = !showMenu;
}
function show(...nodes) { screen.className = ""; screen.replaceChildren(...nodes); }
function sheet(...nodes) {
  const s = $("#sheet");
  s.replaceChildren(h("div", {}, ...nodes));
  s.hidden = false;
  s.onclick = (e) => { if (e.target === s) closeSheet(); };
}
function closeSheet() { $("#sheet").hidden = true; }
const errMsg = (e) => (e && e.code ? `${e.message}` : e && e.message ? e.message : String(e));

// ---- transports -----------------------------------------------------------------------------------
async function findTransports() {
  const list = [];
  const sim = new SimulatedTransport();
  if (await sim.available()) list.push(sim);
  if (window.Capacitor && window.Capacitor.isNativePlatform && window.Capacitor.isNativePlatform()) {
    try {
      const m = await import("./transports/capacitor.bundle.js");        // only present in a native build
      app.nativeSave = m.nativeSave;
      list.push(new m.CapacitorTransport());
    } catch { /* no native transport in this build */ }
  }
  const wb = new WebBluetoothTransport();
  if (await wb.available()) list.push(wb);
  app.transports = list;
}
const transportFor = (kind) => app.transports.find((t) => t.kind === kind);

function newCentral(link, transport, opts) {
  const c = new Central({ write: (f) => link.write(f), attMtu: link.attMtu || transport.attMtu, timeoutMs: 30000,
    onEvent: (e) => onUnitEvent(e), onError: (e) => onLinkError(c, e), ...opts });
  link.onFrame = (f) => c.feed(f);
  link.onClose = () => c.close("the Bluetooth link closed");
  return c;
}

// ---- home -----------------------------------------------------------------------------------------
async function home() {
  setBar({ title: "NetScope" });
  const units = await app.store.list();
  const nodes = [h("h2", {}, "Your units")];
  if (!units.length) nodes.push(h("p", { class: "dim" }, "No unit is paired with this phone yet."));
  for (const u of units) {
    const t = transportFor(u.transport);
    nodes.push(h("div", { class: "card" }, h("div", { class: "row" },
      h("div", { class: "grow" }, h("b", {}, u.name), h("span", { class: "dim small" }, `${u.id} · ${u.transport === "sim" ? "simulated unit" : "Bluetooth"}`)),
      h("button", { class: "btn primary", disabled: !t, onclick: () => connect(u) }, "Connect"))));
    if (!t) nodes.push(h("p", { class: "dim small" }, u.transport === "sim" ? "Open this app from the simulator server to use this unit." : "This browser cannot use Bluetooth."));
  }
  nodes.push(h("button", { class: "btn block", id: "add", disabled: !app.transports.length, onclick: addUnit }, "Add a unit"));
  if (!app.transports.length) {
    nodes.push(h("p", { class: "note bad" }, "This browser cannot use Bluetooth LE. Use Chrome or Edge, or install the app. (Safari and every browser on iOS need the app.)"));
  }
  if (app.transports.some((t) => t.kind === "sim")) {
    nodes.push(h("p", { class: "note sim" }, "SIMULATED UNIT available on this server. It runs the real protocol over a WebSocket; there is no Bluetooth in it and every reading is simulated."));
  }
  nodes.push(h("p", { class: "dim small" }, "Concept app. Tested against a simulated unit only: not yet run with a real unit, a radio or on a phone.",
    app.store.secure ? "" : " Pairing secrets are kept in this browser's storage, which is not protected like a phone keychain."));
  show(...nodes);
}

// ---- add / pair -----------------------------------------------------------------------------------
function addUnit() {
  setBar({ title: "Add a unit", back: home });
  const sim = transportFor("sim");
  const transportSel = h("select", { id: "transport" }, ...app.transports.map((t) => h("option", { value: t.kind }, t.kind === "sim" ? "Simulated unit" : "Bluetooth")));
  const code = h("input", { type: "text", id: "code", placeholder: "NS1:NSX0-0001:…", autocomplete: "off", autocapitalize: "off", spellcheck: "false" });
  const name = h("input", { type: "text", id: "name", value: "NetScope X0" });
  const status = h("div", { id: "status" });
  const video = h("video", { playsinline: true, muted: true, hidden: true });
  const go = h("button", { class: "btn primary block", id: "pair" }, "Pair");
  let abort = null;

  const scan = h("button", { class: "btn", id: "scan", type: "button", hidden: !("BarcodeDetector" in window) }, "Scan the label");
  scan.onclick = async () => {
    if (abort) { abort.abort(); return; }
    abort = new AbortController();
    video.hidden = false;
    scan.textContent = "Stop scanning";
    try {
      const got = await scanQr(video, abort.signal);
      if (got) code.value = got;
    } catch (e) { status.replaceChildren(h("p", { class: "note bad" }, `Camera: ${errMsg(e)}`)); }
    abort = null; video.hidden = true; scan.textContent = "Scan the label";
  };

  go.onclick = async () => {
    status.replaceChildren(spinner("Pairing..."));
    go.disabled = true;
    try {
      const unit = await pair(app.transports.find((t) => t.kind === transportSel.value), code.value, name.value.trim() || "NetScope X0");
      toast(`Paired with ${unit.id}`);
      await connect(unit);
    } catch (e) {
      status.replaceChildren(h("p", { class: "note bad", id: "error" }, errMsg(e)));
      go.disabled = false;
    }
  };

  show(
    h("div", { class: "step" }, h("i", {}, "1"), h("div", {}, h("b", {}, "Open the pairing window"),
      h("p", { class: "dim small" }, "On the unit, hold the button for 6 seconds until the ring breathes blue. The window stays open for 2 minutes."),
      sim ? h("button", { class: "btn", id: "hold", onclick: async () => { await fetch("/sim/button-hold", { method: "POST" }); toast("Simulated: button held 6 s, pairing window open"); } }, "Hold button 6 s (simulated)") : null)),
    h("div", { class: "step" }, h("i", {}, "2"), h("div", { style: "flex:1" }, h("b", {}, "Label code"),
      h("p", { class: "dim small" }, "Scan the QR code on the unit's label, or type the code printed under it."),
      scan, video, h("label", { for: "code" }, "Code"), code,
      sim ? h("button", { class: "btn", id: "readlabel", type: "button", onclick: async () => { code.value = (await (await fetch("/sim/label")).json()).payload; } }, "Read the simulated unit's label") : null)),
    h("div", { class: "step" }, h("i", {}, "3"), h("div", { style: "flex:1" }, h("b", {}, "Name it"), h("label", { for: "name" }, "Name"), name,
      app.transports.length > 1 ? [h("label", { for: "transport" }, "Connect through"), transportSel] : null)),
    go, status);
}

async function pair(transport, labelText, name) {
  if (!transport) throw new Error("There is no way to reach a unit from this browser.");
  const { unitId, secret } = parseLabel(labelText);
  const picked = await transport.pick();                       // must run straight from the click (the browser's chooser)
  const link = await transport.open(picked);
  try {
    const info = await link.readInfo();
    if (unitId && info.id !== unitId) throw new Error(`That is ${info.id}, but the label is for ${unitId}.`);
    if (!info.pairing) throw new Error("The unit is not accepting new phones. Hold its button for 6 seconds, then try again.");
    const c = newCentral(link, transport, { secret, mode: P.MODE_PAIRING });
    await c.start();
    const res = await c.request("POST", "/ble/enroll", JSON.stringify({ label: name }));
    if (res.status !== 200) throw new Error(res.status === 409 ? "The unit already has 8 phones. Remove one first." : `The unit refused (${res.status}).`);
    const got = json(res);
    const unit = { id: info.id, name, phoneId: parseInt(got.phone_id, 16), secret: got.secret, transport: transport.kind, added: Date.now() };
    await app.store.put(unit);
    return unit;
  } finally {
    link.onClose = () => {};
    link.close();
  }
}

// ---- connect / session ----------------------------------------------------------------------------
async function connect(unit) {
  const transport = transportFor(unit.transport);
  setBar({ title: unit.name, back: home });
  show(spinner(`Connecting to ${unit.name}...`));
  let link;
  try {
    const picked = await transport.pick();
    link = await transport.open(picked);
    const info = await link.readInfo();
    if (info.id !== unit.id) throw new Error(`That is ${info.id}, not ${unit.id}.`);
    const central = newCentral(link, transport, { secret: P.unhex(unit.secret), phoneId: unit.phoneId });
    app.cur = { unit, transport, link, central, sim: transport.kind === "sim" };
    await central.start();
    await central.request("GET", "/api/info");               // the first message proves both sides hold the secret
  } catch (e) {
    if (link) { link.onClose = () => {}; link.close(); }
    app.cur = null;
    return failed(unit, e);
  }
  session();
}

function failed(unit, e) {
  const revoked = e && e.code === P.ERR_AUTH;
  setBar({ title: unit.name, back: home });
  show(h("p", { class: "note bad", id: "error" }, revoked
      ? "The unit did not accept this phone. It may have been removed from the unit, or the unit was reset. Pair it again."
      : `Could not connect: ${errMsg(e)}`),
    h("button", { class: "btn primary block", onclick: () => connect(unit) }, "Try again"),
    revoked ? h("button", { class: "btn danger block", onclick: async () => { await app.store.remove(unit.id); home(); } }, "Forget this unit") : null);
}

function session() {
  const { unit, sim } = app.cur;
  app.cur.ready = true;
  setBar({ title: unit.name, back: disconnect, badgeText: sim ? "SIMULATED UNIT" : null, showMenu: true });
  menu.onclick = unitMenu;
  screen.className = "full";
  screen.replaceChildren(h("iframe", { id: "ui", src: "ui/index.html", title: "NetScope" }));
}

function disconnect() {
  const c = app.cur;
  app.cur = null;
  if (c) { c.link.onClose = () => {}; c.central.close("disconnected"); c.link.close(); }
  closeSheet();
  home();
}

function onLinkError(central, err) {
  if (!app.cur || app.cur.central !== central || !app.cur.ready) return;     // not an established session
  const { unit } = app.cur;
  const lost = h("div", { class: "lost", id: "lost" },
    h("p", { class: "note bad" }, `Connection lost: ${errMsg(err)}`),
    h("button", { class: "btn primary block", id: "reconnect", onclick: () => { app.cur.link.close(); app.cur = null; connect(unit); } }, "Reconnect"),
    h("button", { class: "btn block", onclick: disconnect }, "Back to units"));
  screen.append(lost);
}

function onUnitEvent(e) {
  let body = {};
  try { body = JSON.parse(new TextDecoder().decode(e.body)); } catch { /* not JSON */ }
  toast(`Unit: ${e.topic}${body.name ? " " + body.name : ""}`);
}

// ---- the unit's menu ------------------------------------------------------------------------------
function unitMenu() {
  sheet(h("h2", {}, app.cur.unit.name),
    h("button", { class: "btn block", id: "phones", onclick: phones }, "Phones paired with this unit"),
    h("button", { class: "btn block", onclick: disconnect }, "Disconnect"),
    h("button", { class: "btn danger block", id: "forget", onclick: forget }, "Remove this phone from the unit"),
    h("button", { class: "btn block", onclick: closeSheet }, "Close"));
}

async function phones() {
  sheet(spinner("Loading..."));
  try {
    const list = json(await app.request("GET", "/ble/phones"));
    const mine = app.cur.unit.phoneId.toString(16).padStart(8, "0");
    sheet(h("h2", {}, "Phones paired with this unit"),
      ...list.map((p) => h("div", { class: "card" }, h("div", { class: "row" },
        h("div", { class: "grow" }, h("b", {}, p.label || "(no name)"), h("span", { class: "dim small" }, `${p.id === mine ? "this phone · " : ""}${p.created ? new Date(p.created * 1000).toLocaleDateString() : ""}`)),
        h("button", { class: "btn danger", "data-id": p.id, onclick: () => (p.id === mine ? forget() : revoke(p.id)) }, "Remove")))),
      h("p", { class: "dim small" }, "A phone that is removed cannot connect again until it is paired again (hold the unit's button for 6 seconds)."),
      h("button", { class: "btn block", onclick: closeSheet }, "Close"));
  } catch (e) { sheet(h("p", { class: "note bad" }, errMsg(e)), h("button", { class: "btn block", onclick: closeSheet }, "Close")); }
}
async function revoke(id) {
  try { await app.request("DELETE", `/ble/phones/${id}`); toast("Phone removed"); phones(); } catch (e) { toast(errMsg(e)); }
}
async function forget() {
  const { unit } = app.cur;
  try { await app.request("DELETE", `/ble/phones/${unit.phoneId.toString(16).padStart(8, "0")}`); } catch { /* it may already be gone */ }
  await app.store.remove(unit.id);
  disconnect();
}

// ---- start ----------------------------------------------------------------------------------------
(async () => {
  await findTransports();
  await home();
})();
