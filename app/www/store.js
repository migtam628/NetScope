// The units this phone has been paired with: name, which phone id the unit gave it, and its secret.
//
// A secret here is as good as the phone's key to the unit.  On the web build it sits in the browser's
// localStorage, which any script on this origin can read and which is not protected like a phone's
// keychain: fine for trying the app, not for a customer's network.  The native build is meant to use
// the platform's secure storage (Keychain / Keystore) through a plugin; that wrapper is not tested.

const KEY = "netscope.units.v1";

export class LocalBackend {
  secure = false;
  async load() { try { return JSON.parse(localStorage.getItem(KEY) || "[]"); } catch { return []; } }
  async save(units) { localStorage.setItem(KEY, JSON.stringify(units)); }
}

export class UnitStore {
  constructor(backend = new LocalBackend()) { this.backend = backend; }
  get secure() { return !!this.backend.secure; }
  list() { return this.backend.load(); }
  async get(id) { return (await this.list()).find((u) => u.id === id) || null; }
  async put(unit) {
    const all = (await this.list()).filter((u) => u.id !== unit.id);
    all.push(unit);
    await this.backend.save(all);
  }
  async remove(id) { await this.backend.save((await this.list()).filter((u) => u.id !== id)); }
}
