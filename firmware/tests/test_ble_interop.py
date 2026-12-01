"""The JavaScript phone against the Python unit, joined by pipes.

app/test/ble-interop.mjs runs the same protocol code the phone app uses (app/www/ble/) under Node and talks
to a real `Peripheral` frame by frame, so a mistake that both ports share with their own tests, or that
only shows when the two meet, is caught here.  Skipped if Node 18 or newer is not installed.
"""
import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from netscope.ble import protocol as P
from netscope.ble.peripheral import Peripheral, SecretStore

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app"
NODE = shutil.which("node")
PROV = bytes(range(16))


def _node_ok() -> bool:
    if not NODE:
        return False
    try:
        v = subprocess.run([NODE, "--version"], capture_output=True, text=True, timeout=20).stdout
        return int(re.match(r"v(\d+)", v).group(1)) >= 18
    except (OSError, subprocess.SubprocessError, AttributeError):
        return False


needs_node = pytest.mark.skipif(not _node_ok(), reason="Node 18 or newer is not installed")


@needs_node
def test_the_js_protocol_agrees_with_the_shared_vectors():
    r = subprocess.run([NODE, str(APP / "test" / "ble-vectors.mjs")], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "checks agree" in r.stdout


def run_phone(att_mtu: int, store: SecretStore, calls: list):
    """Run the JS phone against a Peripheral.  Returns (result dict, notification bytes sent to the phone)."""
    proc = subprocess.Popen([NODE, str(APP / "test" / "ble-interop.mjs"), PROV.hex(), str(att_mtu)],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    lock, result, stderr, sent = threading.Lock(), [], [], [0]
    box = {}

    def notify(frame: bytes):
        with lock:
            sent[0] += len(frame)
            try:
                proc.stdin.write("F " + frame.hex() + "\n")
                proc.stdin.flush()
            except (OSError, ValueError):
                pass

    def engine(method, path, body):
        calls.append((method, path))
        if path == "/api/boom":
            raise RuntimeError("kaboom")
        if path == "/api/big":
            rows = [{"n": i, "name": f"port {i}", "state": "up"} for i in range(4000)]
            return 200, P.CT_JSON, json.dumps(rows).encode()
        if path == "/api/echo":
            return 200, P.CT_BINARY, body
        if path == "/api/emit":
            box["unit"].send_event("link", b'{"port":"A","up":true}')
            return 200, P.CT_JSON, b"{}"
        return 200, P.CT_JSON, json.dumps({"path": path}).encode()

    unit = box["unit"] = Peripheral(store, engine, notify, unit_id="NSX0-INTEROP", pairing_mode=lambda: True,
                                    att_mtu=P.MAX_ATT_MTU)

    def pump():
        for line in proc.stdout:
            line = line.strip()
            if line.startswith("F "):
                unit.on_write(bytes.fromhex(line[2:]))
            elif line == "D":
                unit.on_disconnect()
            elif line.startswith("R "):
                result.append(json.loads(line[2:]))

    t1 = threading.Thread(target=pump, daemon=True)
    t2 = threading.Thread(target=lambda: stderr.append(proc.stderr.read()), daemon=True)
    t1.start()
    t2.start()
    try:
        t1.join(90)
        proc.wait(timeout=20)
    finally:
        if proc.poll() is None:
            proc.kill()
        t2.join(5)
    assert result, f"the phone printed no result; stderr: {''.join(stderr)[-2000:]}"
    return result[0], sent[0]


@needs_node
@pytest.mark.parametrize("att_mtu", [64, 185, 517])
def test_js_phone_pairs_and_uses_a_python_unit(att_mtu):
    store, calls = SecretStore(PROV), []
    res, sent = run_phone(att_mtu, store, calls)
    assert res["ok"], res.get("error")
    c = res["checks"]

    assert c["negotiatedMtu"] == att_mtu
    assert c["enrolStatus"] == 200 and c["pairingOnlyEnrols"] == 403
    assert c["info"] == {"path": "/api/info"}
    assert c["echoIncompressible"] and c["echoCompressible"]
    assert c["bigRows"] == 4000 and c["bigLast"] == 3999
    assert c["boom"] == 500 and c["forbidden"] == 403 and c["traversal"] == 403
    assert c["emitStatus"] == 200 and c["events"] == [{"topic": "link", "body": '{"port":"A","up":true}'}]
    assert c["manyOk"] and c["phones"] == 1 and c["revoke"] == 200
    assert c["revokedCode"] == P.ERR_AUTH

    assert store.phones == {}                                          # the phone revoked itself
    assert ("GET", "/etc/passwd") not in calls and ("GET", "/api/../etc/passwd") not in calls
    assert sent < 120_000                                              # /api/big alone is ~190 kB uncompressed


@needs_node
def test_platform_patch_script_is_idempotent():
    r = subprocess.run([NODE, str(APP / "test" / "patch-platforms.mjs")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "patch-platforms: ok" in r.stdout


@needs_node
@pytest.mark.skipif(not (APP / "node_modules" / "esbuild").exists(), reason="run `npm ci` in app/ first")
def test_native_transport_wiring_against_a_fake_plugin():
    """Our calls into the Capacitor Bluetooth plugin (a fake one: the real plugin needs a phone)."""
    r = subprocess.run([NODE, str(APP / "test" / "capacitor-transport.mjs")], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "capacitor-transport: ok" in r.stdout
