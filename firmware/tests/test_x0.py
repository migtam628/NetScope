"""The NetScope X0 (no display) concept: its numbers, its committed CAD reports, its viewer and its package.

CadQuery is not needed (CI cannot build the CAD): these check the committed outputs against each other and
against mechanical/variant.py, so a changed number without regenerated outputs fails here.  They say nothing
about whether an X0 can be built: every output is envelope geometry.
"""
import base64
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MECH = ROOT / "mechanical"
OUT = MECH / "out" / "x0"
RENDERS = MECH / "renders" / "x0"
VIEWER = MECH / "viewer" / "netscope-x0-viewer.html"


def _variant():
    spec = importlib.util.spec_from_file_location("ns_variant", MECH / "variant.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


V = _variant()
X0, X1, X2 = V.SPECS["x0"], V.SPECS["x1"], V.SPECS["x2"]
vol = lambda s: s["W"] * s["H"] * s["D"]


# ---------------------------------------------------------------------------------------- the numbers
def test_x0_is_smaller_than_the_x1_in_length_depth_and_volume_and_no_wider():
    assert X0["W"] == X1["W"], "the 88 mm boards and the case screws beside them still need 108 mm"
    assert X0["H"] < X1["H"] and X0["D"] < X1["D"] and vol(X0) < vol(X1) < vol(X2)
    assert round(vol(X0) / vol(X1), 2) == 0.58


def test_x0_has_no_display_and_keeps_every_port_and_the_vfl():
    assert X0["display_in"] == 0 and X0["module"] == (0.0, 0.0, 0.0)
    assert X0["vfl"] is True and X0["vfl_end"] == "bottom"
    assert abs(X0["vfl_x"]) <= X0["W"] / 2 - 14.0 - 4.9, "the opening must sit on the flat part of the end wall"


def test_x0_keeps_three_keys_and_drops_the_display_connectors():
    assert [k[0] for k in X0["keys"]] == ["test", "vfl"]          # Power is the existing recessed key
    assert X0["unfit"] == {"main": ["J1", "J2"]}


def test_the_board_stack_and_the_battery_fit_the_depth():
    gap, d = X0["front_gap"], X0["D"]
    assert gap >= X0["sw_h"] + 0.5, "the key switches need their cavity over the keypad board"
    jacks = 2.5 + gap + 1.6 + 0.6 + 13.5 + 0.6 + 2.5
    assert jacks <= d
    assert 2.5 + gap + 1.6 + 0.6 + X0["pack"]["t"] + 0.6 + 2.5 <= d


def test_the_pack_fits_the_door_and_stays_clear_of_the_vfl_tube():
    k = X0["pack"]
    width = k["n"] * k["w"] + (k["n"] - 1) * k["gap"]
    x0, x1 = k["cx"] - width / 2, k["cx"] + width / 2
    door_w, door_h, _ = X0["door"]
    assert width < door_w and k["l"] < door_h
    assert X0["door_x"] - door_w / 2 < x0 and x1 < X0["door_x"] + door_w / 2, "the pack is under the door opening"
    vfl_tube_d = 9.0                                   # VFL_TUBE_D in enclosure.py
    assert x1 < X0["vfl_x"] - vfl_tube_d / 2, "the VFL adapter and laser module run beside the pack"


# ---------------------------------------------------------------------------------------- committed CAD reports
def _overlaps(text, heading):
    """The numbers in the last column of the table under `heading`."""
    body = text.split(heading, 1)[1].split("\n## ", 1)[0]
    rows = [r for r in body.splitlines() if r.startswith("| ") and not r.startswith("| ---") and not r.startswith("|---")]
    return [float(r.rstrip("|").rsplit("|", 1)[1].strip().split()[0]) for r in rows[1:]]


def test_the_committed_reports_say_pass_and_the_shell_clashes_with_nothing():
    for name in ("check_report.md", "assembly_report.md"):
        text = (OUT / name).read_text(encoding="utf-8")
        assert "NetScope X0" in text
        assert text.rstrip().endswith("Overall result: **pass**"), name
    check = (OUT / "check_report.md").read_text(encoding="utf-8")
    for heading in ("## Interference (shell vs. module keep-outs)", "## Interference between internal modules"):
        v = _overlaps(check, heading)
        assert len(v) >= 6 and all(x == 0.0 for x in v), heading
    assert "(fits, +0.7 mm)" in check and "(fits, +0.5 mm)" in check, "jack stack and key cavity margins"


def test_the_reports_carry_the_dimensions_in_variant_py():
    text = (OUT / "check_report.md").read_text(encoding="utf-8")
    assert f"{X0['W']:.1f} x {X0['H']:.1f}" in text
    assert f"against {X0['D']:.1f} mm outside depth" in text
    asm = (OUT / "assembly_report.md").read_text(encoding="utf-8")
    assert "| display | 0 |" in asm, "the X0 has no display solids"
    assert "| vfl_module | 3 |" in asm and "| key_buttons | 3 |" in asm


def test_the_front_layout_matches_the_spec():
    d = json.loads((OUT / "front_layout.json").read_text(encoding="utf-8"))
    assert d["variant"] == "x0" and d["display"] is None
    assert [k["id"] for k in d["keys"]] == ["test", "vfl"] and len(d["leds"]) == 4
    assert d["vfl"] == {"x": X0["vfl_x"], "d": 9.8, "end": "bottom"}
    assert (d["housing"]["w"], d["housing"]["h"], d["housing"]["d"]) == (X0["W"], X0["H"], X0["D"])
    for k in d["keys"] + [d["power"]]:
        assert abs(k["x"]) < X0["W"] / 2 and abs(k["y"]) < X0["H"] / 2


@pytest.mark.parametrize("name", [f"{n}.stl" for n in ("front_shell", "rear_shell", "battery_door", "bumper", "ref_cells", "ref_vfl")]
                         + [f"{n}.step" for n in ("front_shell", "rear_shell", "battery_door", "bumper")]
                         + ["netscope_x0_assembled.glb", "netscope_x0_exploded.glb", "netscope_x0_assembly.step"])
def test_the_cad_files_exist_and_are_not_empty(name):
    # the two reference volumes are a few plain boxes (a few hundred bytes of STL); the rest are real parts
    assert (OUT / name).stat().st_size > (500 if name.startswith("ref_") else 5000)


def test_the_renders_exist():
    for n in ("40_ports_top_end", "41_ports_top_end_from_above", "42_ports_bottom_end", "43_front_controls", "44_back", "45_port_sheet"):
        assert (RENDERS / f"{n}.png").stat().st_size > 50_000, n
    assert (RENDERS / "turntable_360.mp4").stat().st_size > 500_000


# ---------------------------------------------------------------------------------------- the viewer
def _cfg():
    html = VIEWER.read_text(encoding="utf-8")
    m = re.search(r'<script type="[^"]+" id="cfg">(.*?)</script>', html, re.S)
    return html, json.loads(m.group(1).replace("<\\/", "</"))


def test_the_viewer_embeds_the_committed_model():
    html, _ = _cfg()
    sha = re.search(r'name="ns-glb-sha256" content="([0-9a-f]{64})"', html).group(1)
    glb = (OUT / "netscope_x0_assembled.glb").read_bytes()
    assert sha == hashlib.sha256(glb).hexdigest(), "model changed: rerun mechanical/viewer/build.py"
    m = re.search(r'<script type="[^"]+" id="glb">(.*?)</script>', html, re.S)
    assert base64.b64decode(m.group(1).strip()) == glb


def test_the_viewer_lists_every_opening_with_the_vfl_on_the_bottom_end():
    _, cfg = _cfg()
    assert [p["key"] for p in cfg["ports"]] == ["A", "SD", "B", "C", "USB", "VFL"]
    face = {p["key"]: p["face"] for p in cfg["ports"]}
    assert [k for k, f in face.items() if f == "top"] == ["A", "SD", "B", "C"]
    assert face["USB"] == face["VFL"] == "bottom"
    vfl = next(p for p in cfg["ports"] if p["key"] == "VFL")
    assert vfl["status"] == "proposed, not designed" and "bottom end" in vfl["sub"]
    for open_item in ("laser safety", "driver", "emission indicator"):
        assert open_item in vfl["detail"].lower()


def test_the_viewer_has_no_display_and_says_what_the_x0_is():
    html, cfg = _cfg()
    assert cfg["screen"] is None and cfg["screens"] == []
    assert 'class="spec">108 &times; 164 &times; 30 mm &middot; no screen: used from a phone' in html
    assert "Not a photograph" in html and "concept derived from the X1 and X2 electronics" in html
    assert "has not been tested on any phone" in html
    assert not re.search(r'(src|href)="https?://', html), "must work offline"
    assert not any("display" in f["short"].lower() or "screen" in f["short"].lower() for f in cfg["features"])
    front = [f["short"] for f in cfg["features"] if f["face"] == "front"]
    assert front == ["Label", "LEDs", "Test key", "Power", "Buzzer", "VFL key"]


# ---------------------------------------------------------------------------------------- the package and the doc
def _package():
    spec = importlib.util.spec_from_file_location("package_x0", ROOT / "tools" / "package_x0.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_the_package_manifest_lists_only_committed_files_and_the_essentials():
    files = _package().manifest()
    missing = [str(p.relative_to(ROOT)) for _, p in files if not p.is_file()]
    assert not missing, missing
    arcs = [a for a, _ in files]
    assert len(arcs) == len(set(arcs))
    for must in ("1-3d-model/netscope-x0-viewer.html", "1-3d-model/turntable_360.mp4", "3-cad/step/front_shell.step",
                 "3-cad/check_report.md", "4-docs/19-netscope-x0.md", "4-docs/18-phone-app.md", "4-docs/17-ble-protocol.md"):
        assert f"NetScope-X0/{must}" in arcs, must


def test_the_doc_states_the_numbers_of_the_spec_and_the_open_items():
    doc = (ROOT / "docs" / "19-netscope-x0.md").read_text(encoding="utf-8")
    assert f"{X0['W']:g} x {X0['H']:g} x {X0['D']:g}" in doc
    assert "Nothing has been built, printed or tested" in doc
    assert len(V.X0_OPEN) == 7, "an open item was added or removed in variant.py: update the doc and this list"
    for key in ("battery", "lower board", "key switches", "r20", "vfl", "leds", "flat-flex"):
        assert key in doc.lower(), f"the doc does not mention the open item: {key}"
    assert "No cell is chosen" in doc and "not designed" in doc
