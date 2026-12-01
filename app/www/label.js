// The code on a unit's label (shown as a QR code and as text): `NS1:<unit id>:<32 hex characters>`.
// The 32 hex characters are the unit's provisioning secret.  It lets a phone ask to be enrolled while the
// technician holds the unit's button for 6 seconds; it does not open a normal connection.
import { unhex } from "./ble/protocol.js";

export function parseLabel(text) {
  const t = String(text || "").trim().replace(/\s+/g, "");
  let m = /^NS1:([A-Za-z0-9-]{3,24}):([0-9a-fA-F]{32})$/.exec(t);
  if (m) return { unitId: m[1], secret: unhex(m[2].toLowerCase()) };
  m = /^([0-9a-fA-F]{32})$/.exec(t);                  // the bare code, if someone types only that
  if (m) return { unitId: null, secret: unhex(m[1].toLowerCase()) };
  throw new Error("That is not a NetScope label code. It looks like NS1:NSX0-0001:0123456789abcdef0123456789abcdef");
}

/** Scan a QR code with the camera, where the browser can (Chrome on Android, Safari 17+).  Returns text or null. */
export async function scanQr(video, signal) {
  if (!("BarcodeDetector" in window) || !navigator.mediaDevices) return null;
  const det = new BarcodeDetector({ formats: ["qr_code"] });
  const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
  video.srcObject = stream;
  await video.play();
  try {
    while (!signal.aborted) {
      const found = await det.detect(video).catch(() => []);
      if (found.length) return found[0].rawValue;
      await new Promise((r) => setTimeout(r, 250));
    }
    return null;
  } finally {
    stream.getTracks().forEach((t) => t.stop());
  }
}
