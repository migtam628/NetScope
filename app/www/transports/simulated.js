// The "radio" for the simulated unit (firmware/netscope/ble/simserver.py): the same frames, over a WebSocket.
// Available only when the page was served by that server.  There is no Bluetooth in it.
import { SERVICE_UUID } from "../ble/protocol.js";

export class SimulatedTransport {
  kind = "sim";
  attMtu = 185;
  label = "Simulated unit";

  static async detect() {
    try {
      const r = await fetch("/sim/info", { cache: "no-store" });
      return r.ok ? await r.json() : null;
    } catch { return null; }
  }
  async available() { this.sim = await SimulatedTransport.detect(); return !!this.sim; }
  async pick() {
    const sim = this.sim || await SimulatedTransport.detect();
    if (!sim) throw new Error("There is no simulated unit on this server.");
    return { deviceId: "sim", name: sim.model };
  }
  /** -> {write, close, readInfo, onFrame, onClose}.  Rejects if the unit refuses the connection. */
  async open() {
    const url = new URL("/ble", location.href);
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(url);
    ws.binaryType = "arraybuffer";
    const link = {
      onFrame: () => {}, onClose: () => {},
      write: async (frame) => { if (ws.readyState !== 1) throw new Error("the link is closed"); ws.send(frame); },
      close: () => { try { ws.close(); } catch { /* already closed */ } },
      readInfo: async () => {
        const r = await fetch("/sim/info", { cache: "no-store" });
        const s = await r.json();
        return { p: 1, model: s.model, id: s.unit_id, fw: "sim", pairing: s.pairing };
      },
      service: SERVICE_UUID,
    };
    await new Promise((resolve, reject) => {
      ws.onopen = resolve;
      ws.onerror = () => reject(new Error("The simulated unit is busy or not running."));
    });
    ws.onmessage = (e) => link.onFrame(new Uint8Array(e.data));
    ws.onclose = () => link.onClose();
    return link;
  }
}
