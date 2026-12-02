"""The committed 3D viewers must carry the committed models and describe the housings' real openings.

The viewers are built by mechanical/viewer/build.py (needs node and CadQuery, so CI cannot rebuild them); this
checks the committed copies, so a changed GLB without a rebuilt viewer fails here. X1, X2 and X0 are all covered.
"""
import base64
import hashlib
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MECH = ROOT / "mechanical"

VARIANTS = {
    # the X1 is copper only: no Port C, no fiber screen (docs/20)
    "x1": dict(viewer=MECH / "viewer" / "netscope-x1-viewer.html", glb=MECH / "out" / "netscope_x1_assembled.glb",
               keys=["A", "SD", "B", "USB"], top=3, label="NetScope X1", spec="108 &times; 212 &times; 40 mm &middot; 5 in screen"),
    "x2": dict(viewer=MECH / "viewer" / "netscope-x2-viewer.html", glb=MECH / "out" / "x2" / "netscope_x2_assembled.glb",
               keys=["A", "SD", "B", "C", "VFL", "USB"], top=5, label="NetScope X2", spec="138.5 &times; 263 &times; 31 mm &middot; 8 in screen"),
    # the X0 has no display, so its viewer carries no screen captures; the VFL is on the bottom end beside USB-C
    "x0": dict(viewer=MECH / "viewer" / "netscope-x0-viewer.html", glb=MECH / "out" / "x0" / "netscope_x0_assembled.glb",
               keys=["A", "SD", "B", "C", "USB", "VFL"], top=4, label="NetScope X0", screens=False,
               spec="108 &times; 158 &times; 34 mm &middot; no screen: used from a phone"),
}


def _html(v):
    return VARIANTS[v]["viewer"].read_text(encoding="utf-8")


def _block(html, tag_id):
    m = re.search(r'<script type="[^"]+" id="%s">(.*?)</script>' % tag_id, html, re.S)
    assert m, tag_id
    return m.group(1)


def _cfg(v):
    return json.loads(_block(_html(v), "cfg").replace("<\\/", "</"))


@pytest.mark.parametrize("v", VARIANTS)
def test_viewer_embeds_the_committed_model(v):
    html, glb = _html(v), VARIANTS[v]["glb"]
    sha = re.search(r'name="ns-glb-sha256" content="([0-9a-f]{64})"', html).group(1)
    assert sha == hashlib.sha256(glb.read_bytes()).hexdigest(), "model changed: rerun mechanical/viewer/build.py"
    data = base64.b64decode(_block(html, "glb").strip())
    assert data[:4] == b"glTF" and hashlib.sha256(data).hexdigest() == sha


@pytest.mark.parametrize("v", VARIANTS)
def test_viewer_lists_exactly_the_real_openings(v):
    cfg = _cfg(v)
    assert cfg["name"] == v and cfg["label"] == VARIANTS[v]["label"]
    assert [p["key"] for p in cfg["ports"]] == VARIANTS[v]["keys"]
    assert {p["face"] for p in cfg["ports"]} == {"top", "bottom"}, "ports are on the two ends only"
    assert sum(p["face"] == "top" for p in cfg["ports"]) == VARIANTS[v]["top"]
    text = " ".join(p["detail"] + p["status"] for p in cfg["ports"]).lower()
    assert "not populated on rev a" in text, "the microSD slot is an option"
    if "C" in VARIANTS[v]["keys"]:
        assert "undecided" in text or "still open" in text, "port C's controller is not chosen"
    else:
        assert "sfp" not in text and "fiber" not in text, "the X1 is copper only: nothing in its viewer may mention a fiber port"


@pytest.mark.parametrize("v", VARIANTS)
def test_viewer_is_self_contained_and_says_what_it_is(v):
    html = _html(v)
    assert not re.search(r'(src|href)="https?://', html), "must work offline"
    assert "Not a photograph" in html
    if VARIANTS[v].get("screens", True):
        assert "simulated data" in html
    else:
        assert "has not been tested on any phone" in html and _cfg(v)["screens"] == []
    assert VARIANTS[v]["label"] in html
    cfg = _cfg(v)
    assert all(s["src"].startswith("data:image/jpeg;base64,") for s in cfg["screens"] if s["id"] != "off")


@pytest.mark.parametrize("v", VARIANTS)
def test_viewer_states_its_size_and_screen(v):
    """The camera auto-fits, so the viewer must say how big the device and its screen are."""
    html = _html(v)
    assert 'class="spec">' + VARIANTS[v]["spec"] in html
    assert _cfg(v)["dims"]["W"] == float(VARIANTS[v]["spec"].split(" ")[0])


def test_x1_viewer_has_no_vfl_and_does_not_mention_the_x2():
    cfg = _cfg("x1")
    assert "VFL" not in [p["key"] for p in cfg["ports"]]
    assert "VFL key" not in [f["short"] for f in cfg["features"]]
    assert "NetScope X2" not in _html("x1")


def test_x2_viewer_marks_the_vfl_as_proposed_not_designed():
    cfg = _cfg("x2")
    vfl = next(p for p in cfg["ports"] if p["key"] == "VFL")
    assert vfl["face"] == "top" and vfl["shape"] == "round"
    assert vfl["status"] == "proposed, not designed"
    text = vfl["detail"].lower()
    for open_item in ("laser safety", "driver", "emission indicator"):
        assert open_item in text, f"the VFL text must say {open_item} is still open"
    assert "VFL key" in [f["short"] for f in cfg["features"]]
    assert next(f for f in cfg["features"] if f["short"] == "VFL key")["face"] == "front"


def test_x2_viewer_says_it_is_a_concept_and_shows_the_x1_ui():
    html = _html("x2")
    assert "concept derived from the X1" in html
    assert "no VFL screen" in html
    assert "placeholders" in html
    assert "different maker" in html and "800 px" in html
