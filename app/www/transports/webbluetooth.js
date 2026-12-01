// Bluetooth LE through the browser's Web Bluetooth API (Chrome and Edge on Android, ChromeOS, Windows, macOS
// and Linux; not Safari or Firefox, and not any browser on iOS).  Untested against a real unit: there is
// not one yet.  Two things this API does not let a page do:
//   * read or set the ATT MTU: the browser and the radio negotiate it.  The app tells the unit the largest
//     frame size it is willing to use (`attMtu`), and the unit answers with the smaller of that and the MTU
//     it sees, so the unit's figure decides.  Whether every browser negotiates 185 or more is unverified.
//   * remember a device across page loads without a user gesture, so each connection shows the browser's
//     chooser (the saved unit is then recognised by the id in its INFO characteristic).
import { SERVICE_UUID, RX_UUID, TX_UUID, INFO_UUID } from "../ble/protocol.js";

export class WebBluetoothTransport {
  kind = "webbluetooth";
  attMtu = 185;
  label = "Bluetooth";

  async available() { return typeof navigator !== "undefined" && !!navigator.bluetooth && (await this._powered()); }
  async _powered() {
    try { return navigator.bluetooth.getAvailability ? await navigator.bluetooth.getAvailability() : true; } catch { return true; }
  }
  async pick() {
    const dev = await navigator.bluetooth.requestDevice({ filters: [{ services: [SERVICE_UUID] }] });
    return { deviceId: dev.id, name: dev.name || "NetScope", native: dev };
  }
  async open(picked) {
    const dev = picked.native;
    const server = await dev.gatt.connect();
    const svc = await server.getPrimaryService(SERVICE_UUID);
    const [rx, tx, info] = await Promise.all([svc.getCharacteristic(RX_UUID), svc.getCharacteristic(TX_UUID), svc.getCharacteristic(INFO_UUID)]);
    const link = {
      onFrame: () => {}, onClose: () => {},
      _chain: Promise.resolve(),
      // one write at a time, in order: a write without response must not be issued while one is pending
      write(frame) {
        this._chain = this._chain.then(() => rx.writeValueWithoutResponse(frame));
        return this._chain;
      },
      close() { try { dev.gatt.disconnect(); } catch { /* already gone */ } },
      readInfo: async () => JSON.parse(new TextDecoder().decode(await info.readValue())),
    };
    tx.addEventListener("characteristicvaluechanged", (e) => {
      const v = e.target.value;
      link.onFrame(new Uint8Array(v.buffer, v.byteOffset, v.byteLength).slice());
    });
    dev.addEventListener("gattserverdisconnected", () => link.onClose());
    await tx.startNotifications();
    return link;
  }
}
