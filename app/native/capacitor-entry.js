// The native (Capacitor) side: Bluetooth LE through @capacitor-community/bluetooth-le, and saving a file
// through Filesystem + Share.  Bundled to dist/transports/capacitor.bundle.js by `node build.mjs --native`,
// and loaded by the app only when it is running inside the native shell.
//
// The calls below were checked against the TYPE DEFINITIONS shipped in those packages (bluetooth-le 8.4.0,
// Capacitor 9.0.0).  They have NOT been run: there is no phone, no Android or iOS build, and no unit here.
import { BleClient } from "@capacitor-community/bluetooth-le";
import { Filesystem, Directory } from "@capacitor/filesystem";
import { Share } from "@capacitor/share";
import { SERVICE_UUID, RX_UUID, TX_UUID, INFO_UUID, MAX_ATT_MTU } from "../www/ble/protocol.js";

const view = (b) => new DataView(b.buffer, b.byteOffset, b.byteLength);
const bytes = (v) => new Uint8Array(v.buffer, v.byteOffset, v.byteLength).slice();

export class CapacitorTransport {
  kind = "native";
  attMtu = 185;                      // replaced by the real MTU once connected
  label = "Bluetooth";

  async available() { return true; }

  async pick() {
    await BleClient.initialize({ androidNeverForLocation: true });
    const d = await BleClient.requestDevice({ services: [SERVICE_UUID] });
    return { deviceId: d.deviceId, name: d.name || "NetScope" };
  }

  async open(picked) {
    const id = picked.deviceId;
    const link = {
      onFrame: () => {}, onClose: () => {}, attMtu: this.attMtu, _chain: Promise.resolve(),
      // one write at a time and in order
      write(frame) {
        this._chain = this._chain.then(() => BleClient.writeWithoutResponse(id, SERVICE_UUID, RX_UUID, view(frame)));
        return this._chain;
      },
      close() { BleClient.disconnect(id).catch(() => {}); },
      readInfo: async () => JSON.parse(new TextDecoder().decode(await BleClient.read(id, SERVICE_UUID, INFO_UUID))),
    };
    await BleClient.connect(id, () => link.onClose());
    try { link.attMtu = Math.min(await BleClient.getMtu(id), MAX_ATT_MTU); } catch { /* keep the default */ }
    await BleClient.startNotifications(id, SERVICE_UUID, TX_UUID, (v) => link.onFrame(bytes(v)));
    return link;
  }
}

const b64 = (b) => { let s = ""; for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode(...b.subarray(i, i + 0x8000)); return btoa(s); };

/** Save a received file (a report) to the app's cache and offer it to the share sheet. */
export async function nativeSave(name, type, data) {
  const { uri } = await Filesystem.writeFile({ path: name, data: b64(data), directory: Directory.Cache });
  await Share.share({ title: name, files: [uri] });
}
