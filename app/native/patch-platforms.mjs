// Apply the permission edits that @capacitor-community/bluetooth-le documents, to the Android and iOS projects
// that `npx cap add android|ios` generates.  Idempotent: running it twice changes nothing the second time.
// The generated projects (app/android, app/ios) are not committed; this script is how they are made right.
//
// NOT run against a real build: it edits two text files, and the edits follow the plugin README.
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");

export function patchManifest(xml) {
  if (xml.includes('android:usesPermissionFlags="neverForLocation"')) return xml;
  if (!xml.includes("xmlns:tools=")) xml = xml.replace("<manifest ", '<manifest xmlns:tools="http://schemas.android.com/tools" ');
  const add = [
    '    <uses-permission android:name="android.permission.ACCESS_COARSE_LOCATION" android:maxSdkVersion="30" />',
    '    <uses-permission android:name="android.permission.ACCESS_FINE_LOCATION" android:maxSdkVersion="30" />',
    '    <uses-permission android:name="android.permission.BLUETOOTH_SCAN" android:usesPermissionFlags="neverForLocation" tools:targetApi="s" />',
    '    <uses-permission android:name="android.permission.BLUETOOTH_CONNECT" tools:targetApi="s" />',
  ].join("\n");
  return xml.replace("</manifest>", `${add}\n</manifest>`);
}

export function patchPlist(xml) {
  if (xml.includes("NSBluetoothAlwaysUsageDescription")) return xml;
  const add = "\t<key>NSBluetoothAlwaysUsageDescription</key>\n\t<string>NetScope uses Bluetooth to connect to your NetScope unit.</string>\n";
  return xml.replace(/<\/dict>\s*<\/plist>\s*$/, `${add}</dict>\n</plist>\n`);
}

function edit(rel, fn) {
  const p = join(root, rel);
  if (!existsSync(p)) { console.log(`skip ${rel} (not generated: run npx cap add first)`); return; }
  const before = readFileSync(p, "utf8"), after = fn(before);
  if (after === before) console.log(`ok   ${rel} (already patched)`);
  else { writeFileSync(p, after); console.log(`done ${rel}`); }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  edit("android/app/src/main/AndroidManifest.xml", patchManifest);
  edit("ios/App/App/Info.plist", patchPlist);
}
