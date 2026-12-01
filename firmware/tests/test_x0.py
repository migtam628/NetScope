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
CELL_D, CELL_L, POST_R, VFL_TUBE_D = 21.6, 71.0, 3.0, 9.0       # enclosure.py: the 21700 cell, a board standoff, the VFL adapter


def _r20_height():
    """R20's real height on the main board, read from the floorplan (PyYAML is not installed in every CI job)."""
    text = (ROOT / "hardware" / "pcb" / "floorplan.yaml").read_text(encoding="utf-8")
    m = re.search(r"\[R20,\s+B,\s+[-\d.]+,\s+[-\d.]+,\s+[\d.]+,\s+[\d.]+,\s+([\d.]+)", text)
    return float(m.group(1))


def _parts(ref):
    return [p for p in X0["front_board"]["place"] if p[0] == ref]


def _lower_cy():
    return -X0["H"] / 2 + X0["lower_off"]


def _cell_rect():
    """The pair of cells in plan: (x0, y0, x1, y1), axis along X, centred on the door."""
    c = X0["cyl"]
    width = c["n"] * CELL_D + (c["n"] - 1) * c["gap"]
    return c["cx"] - CELL_L / 2, X0["door"][2] - width / 2, c["cx"] + CELL_L / 2, X0["door"][2] + width / 2


def _gap_to_rect(px, py, rect):
    x0, y0, x1, y1 = rect
    return ((max(x0 - px, 0, px - x1)) ** 2 + (max(y0 - py, 0, py - y1)) ** 2) ** 0.5


def test_x0_is_smaller_than_the_x1_in_length_depth_and_volume_and_no_wider():
    assert X0["W"] == X1["W"], "the 88 mm boards and the case screws beside them still need 108 mm"
    assert X0["H"] < X1["H"] and X0["D"] < X1["D"] and vol(X0) < vol(X1) < vol(X2)
    assert round(vol(X0) / vol(X1), 2) == 0.63


def test_x0_has_no_display_and_keeps_every_port_and_the_vfl():
    assert X0["display_in"] == 0 and X0["module"] == (0.0, 0.0, 0.0)
    assert X0["vfl"] is True and X0["vfl_end"] == "bottom"
    assert abs(X0["vfl_x"]) <= X0["W"] / 2 - 14.0 - 4.9, "the opening must sit on the flat part of the end wall"


def test_the_button_board_replaces_the_keypad_board():
    fb = X0["front_board"]
    assert fb["size"] == [80, 50] and "keys" not in X0
    assert X0["unfit"] == {"main": ["J1", "J2"]}
    count = {ref: len(_parts(ref)) for ref in ("SW2", "SW1", "LED2", "LED1", "LED3", "BZ1", "J50", "J51", "J20")}
    assert count == {"SW2": 1, "SW1": 0, "LED2": 12, "LED1": 4, "LED3": 4, "BZ1": 1, "J50": 1, "J51": 1, "J20": 1}
    assert len([p for p in fb["place"] if "hole" in p]) == 3, "three board screws: the cells take the fourth corner"
    assert fb["light_ids"] == ["bt", "link", "poe", "vfl"] and len(fb["gauge"]) == 4
    for p in fb["place"]:                                       # every part is on the board
        assert abs(p[2]) <= fb["size"][0] / 2 + 5 and abs(p[3]) <= fb["size"][1] / 2 + 5, p[0]
    height = 9 + 88 + 6 + fb["size"][1] + 5
    assert X0["H"] == height == 158


def test_the_board_stack_and_the_battery_fit_the_depth():
    gap, d = X0["front_gap"], X0["D"]
    assert gap >= X0["sw_h"] + 0.5, "the button switch needs its cavity over the board"
    assert gap >= max(p[6] for p in _parts("BZ1")), "so does the buzzer"
    assert X0["part_height"] == {}, "R20 keeps its real height on the X0"
    assert 2.5 + gap + 1.6 + 0.6 + _r20_height() + 0.6 + 2.5 <= d, "R20, the tallest part behind the main board"
    assert 2.5 + gap + 1.6 + 0.6 + 13.5 + 0.6 + 2.5 <= d, "the RJ45 jacks"
    assert 2.5 + gap + 1.6 + 0.6 + CELL_D + 0.6 + 2.5 <= d, "the cells"


def test_the_cells_fit_the_door_and_stay_clear_of_the_vfl_tube_the_posts_and_usb_c():
    c = X0["cyl"]
    x0, y0, x1, y1 = _cell_rect()
    door_w, door_h, door_y = X0["door"]
    assert c["n"] == 2 and X0["battery"] == "21700"
    assert X0["door_x"] - door_w / 2 < x0 and x1 < X0["door_x"] + door_w / 2, "the cells are under the door opening"
    assert door_y - door_h / 2 < y0 and y1 < door_y + door_h / 2
    assert x1 < X0["vfl_x"] - VFL_TUBE_D / 2 - 1.0, "the VFL adapter and laser module run beside the cells, with a millimetre to spare"
    cy = _lower_cy()
    for ref, _side, x, y, *_ in X0["front_board"]["place"]:
        if ref in ("H5", "H6", "H7"):
            assert _gap_to_rect(x, cy + y, (x0, y0, x1, y1)) >= POST_R + 1.0, f"{ref}: its standoff clears the cells"
            tube = (X0["vfl_x"] - VFL_TUBE_D / 2, -X0["H"] / 2, X0["vfl_x"] + VFL_TUBE_D / 2, -X0["H"] / 2 + 30.0)
            assert _gap_to_rect(x, cy + y, tube) >= POST_R + 1.0, f"{ref}: its standoff clears the VFL tube"
    (_, _, jx, jy, jw, jh, *_), = _parts("J20")
    assert y0 > cy + jy + jh / 2, "the USB-C receptacle is not under the cells"
    assert y1 - (cy + X0["front_board"]["size"][1] / 2) < 6.0, "the cells do not reach the main board"


# ---------------------------------------------------------------------------------------- the runtime in the doc
def _runtime(with_display, wh=36.0):
    """docs/06's method, with its load table read from the file: usable 90 %, boost 90 %, 35 % testing on the typical day."""
    text = (ROOT / "docs" / "06-power-budget.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| ([^|*]+?) \| (\d+\.\d\d) \| (\d+\.\d\d) \|", text, re.M)
    rows = [r for r in rows if with_display or not r[0].startswith("Display")]
    active, idle = sum(float(r[1]) for r in rows) / 0.9, sum(float(r[2]) for r in rows) / 0.9
    typical = 0.35 * active + 0.65 * idle
    return wh * 0.9 / typical, typical


def test_the_runtime_method_reproduces_docs_06_and_gives_the_x0_figure_in_the_doc():
    h_x1, w_x1 = _runtime(True)
    assert round(h_x1, 1) == 6.7 and round(w_x1, 2) == 4.85, "this is docs/06's own two-cell figure"
    assert round(_runtime(True, 54.0)[0], 1) == 10.0
    h, w = _runtime(False)
    assert round(h, 1) == 7.8 and round(w, 2) == 4.17
    doc = (ROOT / "docs" / "19-netscope-x0.md").read_text(encoding="utf-8")
    assert "| Typical field day (35 % testing) | 4.17 W | 7.8 h |" in doc
    assert "arithmetic on estimates, not a measurement" in doc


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
    assert "R20 19.0" in check and "(fits, +3.2 mm)" in check, "R20 at its real height"
    assert "cell 21.6" in check and "(fits, +0.6 mm)" in check, "the battery stack"
    assert "## Button cavity" in check and "(fits, +0.5 mm)" in check


def test_the_reports_carry_the_dimensions_in_variant_py():
    text = (OUT / "check_report.md").read_text(encoding="utf-8")
    assert f"{X0['W']:.1f} x {X0['H']:.1f}" in text
    assert f"against {X0['D']:.1f} mm outside depth" in text
    asm = (OUT / "assembly_report.md").read_text(encoding="utf-8")
    assert "| display |" not in asm, "the X0 has no display solids"
    assert "| vfl_module | 3 |" in asm and "| key_buttons | 2 |" in asm and "| battery | 2 |" in asm


def test_the_front_layout_matches_the_spec():
    d = json.loads((OUT / "front_layout.json").read_text(encoding="utf-8"))
    assert d["variant"] == "x0" and d["display"] is None
    assert d["vfl"] == {"x": X0["vfl_x"], "d": 9.8, "end": "bottom"}
    assert (d["housing"]["w"], d["housing"]["h"], d["housing"]["d"]) == (X0["W"], X0["H"], X0["D"])
    assert [l["id"] for l in d["lights"]] == ["bt", "link", "poe", "vfl"] and len(d["gauge"]) == 4
    assert d["ring"]["segments"] == 12 and (d["ring"]["x"], d["ring"]["y"]) == (d["button"]["x"], d["button"]["y"])
    assert "keys" not in d and "power" not in d, "one button: no keypad, no separate power key"
    cy = _lower_cy()
    assert d["button"]["y"] == pytest.approx(cy + X0["front_board"]["button"][1]) and d["ring"]["r"] == X0["front_board"]["ring_r"]
    for k in [d["button"], d["vent"]] + d["lights"] + d["gauge"]:
        assert abs(k["x"]) < X0["W"] / 2 and abs(k["y"]) < X0["H"] / 2
    ring_r, slot_r = d["ring"]["r"], d["ring"]["slot"][1] / 2
    assert ring_r - slot_r > d["button"]["d"] / 2 + 1.5, "the wall between the button hole and the ring is not a hair"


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
    assert 'class="spec">108 &times; 158 &times; 34 mm &middot; no screen: used from a phone' in html
    assert "Not a photograph" in html and "concept derived from the X1 and X2 electronics" in html
    assert "has not been tested on any phone" in html
    assert not re.search(r'(src|href)="https?://', html), "must work offline"
    assert not any("display" in f["short"].lower() or "screen" in f["short"].lower() for f in cfg["features"])
    front = [f["short"] for f in cfg["features"] if f["face"] == "front"]
    assert front == ["Label", "Button + ring", "Lights", "Gauge", "Buzzer"]
    assert "button board is a new board that has not been designed" in html and "nothing has ever been lit" in html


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
    assert "Nothing has been built, printed or tested" in doc and "has ever been lit" in doc
    assert len(V.X0_OPEN) == 9, "an open item was added or removed in variant.py: update the doc and this list"
    for key in ("button board", "battery pack", "ring", "bluetooth", "vfl", "flat-flex", "r20", "forced restart", "fuel gauge"):
        assert key in doc.lower(), f"the doc does not mention the open item: {key}"
    assert "No cell is chosen" in doc and "not designed" in doc


def test_the_doc_tables_match_the_button_and_the_indication_scheme_in_use():
    doc = (ROOT / "docs" / "19-netscope-x0.md").read_text(encoding="utf-8")
    for row in ("| Press |", "| Double press |", "| Hold 3 s |", "| Hold 6 s (unit on) |", "| Hold 15 s |"):
        assert row in doc, row
    for state in ("| Pairing window open |", "| Hazard |", "| VFL on |", "| Charging (USB connected) |"):
        assert state in doc, state
    assert "Any press stops the VFL" in doc.replace("**", "") or "any press stops the vfl" in doc.lower().replace("**", "")
    assert "nothing means anything by colour alone" in doc.lower().replace("**", "")


def test_the_pairing_gesture_is_the_button_everywhere_and_the_test_key_is_gone():
    """The X0 has no Test key; a 3 s hold is power and the 6 s hold opens the pairing window."""
    paths = ["docs/17-ble-protocol.md", "docs/18-phone-app.md", "docs/09-verification-plan.md", "app/www/app.js", "app/www/label.js",
             "app/README.md", "firmware/netscope/ble/peripheral.py", "firmware/netscope/ble/simserver.py"]
    for rel in paths:
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "Test key" not in text and "Test** key" not in text, rel
    assert "holds the unit's button for 6 seconds" in (ROOT / "docs/17-ble-protocol.md").read_text(encoding="utf-8")
    assert "hold the button for 6 seconds" in (ROOT / "firmware/netscope/ble/peripheral.py").read_text(encoding="utf-8")
    doc = (ROOT / "docs" / "19-netscope-x0.md").read_text(encoding="utf-8")
    assert "Hold 6 s (unit on) | Opens the pairing window" in doc
