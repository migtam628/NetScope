"""The X2 concept demo (demo/build_x2.py): one offline page with the 8 inch X2's front drawn from the CAD numbers,
the real touch UI on simulated data, the top end's openings, a labelled sketch of the proposed VFL, and the
committed 3D viewer.  These tests guard that the page is built from the committed sources, that its drawing of the
front agrees with the layout the CAD model exports, and that it says what it is (a concept, simulated, nothing built).
"""
import base64
import gzip
import hashlib
import html
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "demo"
MECH = ROOT / "mechanical"
PAGE = DEMO / "dist" / "netscope-x2-concept-demo.html"


@pytest.fixture(scope="module")
def builder():
    sys.path[:0] = [str(DEMO), str(MECH)]
    spec = importlib.util.spec_from_file_location("ns_demo_build_x2", DEMO / "build_x2.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def page():
    return PAGE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def layout():
    return json.loads((MECH / "out" / "x2" / "front_layout.json").read_text(encoding="utf-8"))


def _strip_clock(d):
    """The engine writes the wall-clock minute into its work-order note, so two runs a minute apart differ in that alone."""
    return json.loads(re.sub(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", "<time>", json.dumps(d)))


def _at_elements(markup):
    """{(kind, id): (x, y, w, h)} for every element placed by centre in the device markup."""
    out = {}
    for m in re.finditer(r'<(?:div|button) class="at ([^"]*)"([^>]*?) style="--x:([-\d.]+);--y:([-\d.]+);--w:([-\d.]+);--h:([-\d.]+)"', markup):
        cls, attrs, *nums = m.groups()
        ident = re.search(r'(?:data-key|data-led|id)="([^"]+)"', attrs)
        kind = cls.split()[0] if not ident else ("key" if "key" in cls.split() else cls.split()[0])
        out[(kind, ident.group(1) if ident else "")] = tuple(round(float(n), 1) for n in nums)
    return out


# ------------------------------------------------------------------------------------------ the drawing of the front
def test_generator_reproduces_the_x1_shell_from_the_x1_layout(builder):
    """The X1 demo's housing was placed by hand and checked against the CAD; the generator that draws the X2 must
    give the same positions for the X1's layout, or its X2 positions cannot be trusted."""
    l1 = builder.layout(builder.LAYOUT_X1)
    generated = _at_elements(builder.device_html(l1))
    by_hand = _at_elements((DEMO / "web" / "index.html").read_text(encoding="utf-8"))
    checked = 0
    for key, pos in by_hand.items():
        if key[0] == "ghost":
            continue
        assert key in generated, key
        assert generated[key] == pos, (key, generated[key], pos)
        checked += 1
    assert checked == 18          # bezel, glass, display, 4 LEDs, 8 keys, power, vent, wordmark


def test_x2_layout_matches_the_variant_and_is_physically_sane(layout):
    sys.path.insert(0, str(MECH))
    import variant
    x2 = variant.X2
    h = layout["housing"]
    assert (h["w"], h["h"], h["d"]) == (x2["W"], x2["H"], x2["D"])
    assert layout["display"]["active"] == list(x2["active"])
    assert layout["display"]["module"] == list(x2["module"][:2])
    win_w, win_h = layout["display"]["window"]
    y, bezel = layout["display"]["y"], layout["display"]["bezel_w"]
    assert abs(y - (h["h"] / 2 - 4.25 - x2["module"][1] / 2)) < 1e-6       # the module sits 4.25 mm below the top end
    keys = layout["keys"]
    assert {k["id"] for k in keys} == {"up", "left", "ok", "right", "down", "back", "home", "fn", "vfl"}
    for k in keys:                                  # every key hole is inside the housing and below the display's bezel
        r = k["d"] / 2
        assert abs(k["x"]) + r < h["w"] / 2 - 2 and abs(k["y"]) + r < h["h"] / 2 - 2, k
        assert k["y"] + r < y - win_h / 2 - bezel, k
    for i, a in enumerate(keys):                    # no two key holes overlap
        for b in keys[i + 1:]:
            assert ((a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2) ** 0.5 >= (a["d"] + b["d"]) / 2, (a["id"], b["id"])
    assert len(layout["leds"]) == 4 and layout["vfl"]["x"] == 49.0


# ------------------------------------------------------------------------------------------ the page
def test_page_is_one_self_contained_file(page):
    assert "srcdoc=" in page and "window.NS_STATIC=true" in page and "__NS_SNAP__" in page
    assert 'href="/ui/' not in page and 'src="/ui/' not in page
    assert not re.search(r'(?:src|href)="https?://', page)                      # nothing fetched from the network
    assert not re.search(r'<script[^>]+src=', page) and "<link " not in page.replace('<link rel="icon" href="data:,">', "")
    assert PAGE.stat().st_size < 5 * 1024 * 1024


def test_committed_concept_demo_is_current(builder, page):
    """Edit the UI, the engine, the demo shell, the X2 page, the layout or the viewer without rebuilding and this fails."""
    m = re.search(r'window\.NS_INPUTS="([0-9a-f]{64})"', page)
    assert m, "no input fingerprint: run python demo/build_x2.py"
    assert m.group(1) == builder.inputs_hash(), "demo/dist/netscope-x2-concept-demo.html is out of date: run python demo/build_x2.py and commit it"


def test_page_carries_the_committed_viewer(page):
    m = re.search(r'<script type="application/x-gzip-base64" id="viewer-gz" data-sha256="([0-9a-f]{64})">([^<]+)</script>', page)
    assert m
    raw = gzip.decompress(base64.b64decode(m.group(2)))
    committed = (MECH / "viewer" / "netscope-x2-viewer.html").read_text(encoding="utf-8").encode("utf-8")   # LF, as built (a Windows checkout has CRLF)
    assert raw == committed
    assert hashlib.sha256(raw).hexdigest() == m.group(1)


def test_top_end_lists_exactly_the_viewers_top_openings(page):
    cfg = json.loads(re.search(r'<script type="application/json" id="cfg">(.*?)</script>',
                               (MECH / "viewer" / "netscope-x2-viewer.html").read_text(encoding="utf-8"), re.S).group(1).replace("<\\/", "</"))
    top = [p["key"] for p in cfg["ports"] if p["face"] == "top"]
    drawn = re.findall(r'<g class="port[^"]*" data-key="([A-Z]+)"', page)
    assert drawn == top == ["A", "SD", "B", "C", "VFL"]
    ns = json.loads(re.search(r"window\.NS_X2=(\{.*?\});</script>", page, re.S).group(1).replace("<\\/", "</"))
    vfl = next(p for p in ns["ports"] if p["key"] == "VFL")
    assert vfl["status"] == "proposed, not designed"


def test_touch_ui_is_the_real_engine_output_at_800_px(builder, page):
    screen = html.unescape(re.search(r' srcdoc="([^"]*)"', page).group(1))
    assert "#frame { width: 800px !important }" in screen
    assert "<h1>NetScope X2</h1>" in screen and "<h1>NetScope X1</h1>" not in screen
    snap = json.loads(re.search(r"window\.__NS_SNAP__=(\{.*?\});</script>", screen, re.S).group(1).replace("<\\/", "</"))
    ref = builder.BS.snapshot("x2")
    assert "fiber_dirty" in snap["runs"] and "fiber" in snap["runs"]["healthy"]["tools"]   # the X2 has the SFP+ port
    assert set(snap["runs"]) == set(ref["runs"])
    for sid, run in snap["runs"].items():
        assert run["info"]["device"]["model"] == "NetScope X2 concept (simulated)"
        assert run["info"]["provenance"] == "simulated"
        assert builder.BS._same(_strip_clock(run["tools"]), _strip_clock(ref["runs"][sid]["tools"])), sid     # measurements and verdicts untouched
        assert builder.BS._same(_strip_clock(run["autodiag"]), _strip_clock(ref["runs"][sid]["autodiag"])), sid


def test_page_says_what_it_is(page):
    text = re.sub(r"<[^>]+>", " ", page.split('<script type="application/x-gzip-base64"')[0])
    low = text.lower()
    assert "concept" in low and "simulated" in low
    assert "nothing has been built or tested" in low
    assert "proposed, not designed" in low                                     # the VFL
    assert "different maker" in low and "800 px" in low                        # the 8 inch panel is unchecked, the UI is 720 wide in firmware
    assert "continuity, not certification" in low
    assert "not a working or certified laser" in low
    for banned in ("production-ready", "production ready", "certified link", "field-proven", "tested and"):
        assert banned not in low, banned


def test_shell_defaults_stay_the_x1_numbers_and_the_x2_sets_its_own(page):
    assert "{ w: 114, h: 218, aw: 62.1, uiw: 720 }" in (DEMO / "web" / "shell.js").read_text(encoding="utf-8")
    dev = json.loads(re.search(r"window\.NS_DEVICE=(\{.*?\});", page).group(1))
    assert dev == {"w": 144.5, "h": 269.0, "aw": 108.24, "uiw": 800}


def test_package_manifest_lists_only_committed_files_and_the_essentials():
    spec = importlib.util.spec_from_file_location("ns_package_x2", ROOT / "tools" / "package_x2.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    files = mod.manifest()
    missing = [str(p.relative_to(ROOT)) for _, p in files if not p.is_file()]
    assert not missing, missing
    arcs = {a for a, _ in files}
    for must in ("1-concept-demo/netscope-x2-concept-demo.html", "2-3d-model/netscope-x2-viewer.html", "2-3d-model/turntable_360.mp4",
                 "4-cad/step/netscope_x2_assembled.step", "4-cad/drawings/drawing_front.svg", "5-docs/16-netscope-x2.md"):
        assert f"NetScope-X2/{must}" in arcs, must
    assert len(arcs) == len(files)                                            # no two files share a path in the zip
    assert "proposed, not designed" in mod.README and "Nothing in this package is built or tested" in mod.README
