"""The committed 3D viewer must carry the committed model and describe the housing's real openings.

The viewer is built by mechanical/viewer/build.py (needs node and CadQuery, so CI cannot rebuild it); this
checks the committed copy, so a changed GLB without a rebuilt viewer fails here.
"""
import base64
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VIEWER = ROOT / "mechanical" / "viewer" / "netscope-x1-viewer.html"
GLB = ROOT / "mechanical" / "out" / "netscope_x1_assembled.glb"
HTML = VIEWER.read_text(encoding="utf-8")


def _block(tag_id):
    m = re.search(r'<script type="[^"]+" id="%s">(.*?)</script>' % tag_id, HTML, re.S)
    assert m, tag_id
    return m.group(1)


def test_viewer_embeds_the_committed_model():
    sha = re.search(r'name="ns-glb-sha256" content="([0-9a-f]{64})"', HTML).group(1)
    assert sha == hashlib.sha256(GLB.read_bytes()).hexdigest(), "model changed: rerun mechanical/viewer/build.py"
    data = base64.b64decode(_block("glb").strip())
    assert data[:4] == b"glTF" and hashlib.sha256(data).hexdigest() == sha


def test_viewer_lists_exactly_the_five_openings():
    cfg = json.loads(_block("cfg").replace("<\\/", "</"))
    assert [p["key"] for p in cfg["ports"]] == ["A", "SD", "B", "C", "USB"]
    assert {p["face"] for p in cfg["ports"]} == {"top", "bottom"}, "ports are on the two ends only"
    assert sum(p["face"] == "top" for p in cfg["ports"]) == 4
    text = " ".join(p["detail"] + p["status"] for p in cfg["ports"]).lower()
    assert "not populated on rev a" in text, "the microSD slot is an option"
    assert "undecided" in text or "still open" in text, "port C's controller is not chosen"


def test_viewer_is_self_contained_and_says_what_it_is():
    assert not re.search(r'(src|href)="https?://', HTML), "must work offline"
    assert "Not a photograph" in HTML and "simulated data" in HTML
    cfg = json.loads(_block("cfg").replace("<\\/", "</"))
    assert all(s["src"].startswith("data:image/jpeg;base64,") for s in cfg["screens"] if s["id"] != "off")
