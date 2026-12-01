// patch-platforms.mjs edits two generated text files; check it does so once and only once, and keeps them valid.
import assert from "node:assert/strict";
import { patchManifest, patchPlist } from "../native/patch-platforms.mjs";

const manifest = `<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <application android:label="x"></application>
    <uses-permission android:name="android.permission.INTERNET" />
</manifest>
`;
const m1 = patchManifest(manifest);
assert.ok(m1.includes('xmlns:tools="http://schemas.android.com/tools"'));
assert.ok(m1.includes('android:name="android.permission.BLUETOOTH_SCAN" android:usesPermissionFlags="neverForLocation"'));
assert.ok(m1.includes('android:name="android.permission.BLUETOOTH_CONNECT"'));
assert.equal((m1.match(/ACCESS_FINE_LOCATION/g) || []).length, 1);
assert.ok(m1.includes('ACCESS_FINE_LOCATION" android:maxSdkVersion="30"'));
assert.equal(patchManifest(m1), m1, "second run must change nothing");
assert.ok(m1.includes("INTERNET"), "existing permissions are kept");

const plist = `<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0">
<dict>
\t<key>CFBundleName</key>
\t<string>App</string>
</dict>
</plist>
`;
const p1 = patchPlist(plist);
assert.ok(p1.includes("<key>NSBluetoothAlwaysUsageDescription</key>"));
assert.ok(p1.indexOf("NSBluetoothAlwaysUsageDescription") < p1.indexOf("</dict>"));
assert.ok(p1.includes("CFBundleName"));
assert.equal(patchPlist(p1), p1, "second run must change nothing");
console.log("patch-platforms: ok");
