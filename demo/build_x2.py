#!/usr/bin/env python3
"""Build the NetScope X2 concept demo: one self-contained HTML file.

    python demo/build_x2.py            # writes demo/dist/netscope-x2-concept-demo.html

The file holds, offline and with no server:
  - the X2's front, drawn from the CAD numbers (mechanical/out/x2/front_layout.json), with the project's real
    touch UI on its 8 inch screen, working keys, status LEDs, a situation picker and a guided tour (the same
    shell as the X1 demo, demo/web/shell.js);
  - the top end with every opening, taken from the 3D viewer's own port list;
  - a sketch of how the proposed VFL key could behave (labelled as a concept, not designed);
  - the committed 3D viewer (mechanical/viewer/netscope-x2-viewer.html), gzipped, unpacked on first use.

What is replayed rather than computed: the engine's results for each situation, exactly as in the X1 offline demo.
What is not in it: any measurement from a built instrument.  Nothing of the X2 has been built or tested.
"""
from __future__ import annotations

import argparse
import base64
import copy
import datetime
import gzip
import hashlib
import html
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "mechanical"))
import build_static as BS  # noqa: E402  (also puts firmware/ on the path)
import variant  # noqa: E402  (pure Python: the X1 and X2 numbers)

from netscope import __version__  # noqa: E402

X2DIR = HERE / "x2"
MECH = ROOT / "mechanical"
LAYOUT = MECH / "out" / "x2" / "front_layout.json"
LAYOUT_X1 = MECH / "out" / "front_layout.json"
VIEWER = MECH / "viewer" / "netscope-x2-viewer.html"
VIEWER_X1 = MECH / "viewer" / "netscope-x1-viewer.html"
DIST = HERE / "dist"
UI_W = 800            # the 8 inch panel is 800 x 1280; the firmware UI is 720 wide (see docs/16)

STRIP_LABEL = {"A": "A", "SD": "microSD", "B": "B", "C": "SFP+", "VFL": "VFL"}
KEYS = {   # layout id -> (data-key, aria-label, extra class, inner html)
    "up": ("ArrowUp", "Up", "", '<i class="g up"></i>'),
    "left": ("ArrowLeft", "Left", "", '<i class="g left"></i>'),
    "ok": ("Enter", "OK", " ok", "<b>OK</b>"),
    "right": ("ArrowRight", "Right", "", '<i class="g right"></i>'),
    "down": ("ArrowDown", "Down", "", '<i class="g down"></i>'),
    "back": ("Escape", "Back", "", "<b>Back</b>"),
    "home": ("F1", "Home", "", "<b>Home</b>"),
    "fn": ("F2", "Fn (context key)", "", "<b>Fn</b>"),
}
LED_TITLES = {
    "pwr": "Demo LED 1 (green): power. The firmware LED map is not defined yet; these four are a demo assumption.",
    "link": "Demo LED 2 (green): link up on the last link result.",
    "poe": "Demo LED 3 (amber): PoE seen on the last PoE result.",
    "res": "Demo LED 4 (red/green): overall result of the last run.",
}


def g(v: float) -> str:
    return f"{v:.3f}".rstrip("0").rstrip(".")


def viewer_cfg(path: Path) -> dict:
    m = re.search(r'<script type="application/json" id="cfg">(.*?)</script>', path.read_text(encoding="utf-8"), re.S)
    if not m:
        raise SystemExit(f"build_x2: no model configuration in {path}")
    return json.loads(m.group(1).replace("<\\/", "</"))


def layout(path: Path = LAYOUT) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


# ------------------------------------------------------------------------------------------ the device
def _at(cls: str, x: float, y: float, w: float, h: float, tag: str = "div", attrs: str = "", inner: str = "") -> str:
    a = f" {attrs}" if attrs else ""
    return f'<{tag} class="at {cls}"{a} style="--x:{g(x)};--y:{g(y)};--w:{g(w)};--h:{g(h)}">{inner}</{tag}>'


def device_html(L: dict) -> str:
    """The front of the device, placed from the CAD numbers (x right, y up, mm from the housing centre)."""
    hw, hh, bt = L["housing"]["w"], L["housing"]["h"], L["bumper"]["t"]
    d = L["display"]
    ww, wh = d["window"]
    out = [f'    <div id="device" style="--dw:{g(hw + 2 * bt)};--dh:{g(hh + 2 * bt)};--hw:{g(hw)};--hh:{g(hh)};--vflx:{g(L["vfl"]["x"] if L["vfl"] else 0)}">',
           '      <div class="bumper"></div>',
           '      <div class="shell">',
           "        " + _at("bezel", 0, d["y"], ww + 2 * d["bezel_w"], wh + 2 * d["bezel_w"]),
           "        " + _at("glass", 0, d["y"], ww, wh),
           "        " + _at("active", 0, d["y"], d["active"][0], d["active"][1], attrs='id="active"', inner=(
               f'<iframe id="screen" title="NetScope X2 touch screen (simulated)" width="{UI_W}" height="1280" src="/"></iframe>'
               '<div class="off" id="off"></div><div class="sheen"></div>'))]
    # the X1 at the same scale, drawn only while "Show the X1's size" is ticked
    L1 = layout(LAYOUT_X1)
    h1, d1 = L1["housing"], L1["display"]
    out.append("        " + _at("ghost", 0, 0, h1["w"], h1["h"], attrs='data-ghost="x1-housing"',
                                inner=f'<span>X1 housing {g(h1["w"])} &times; {g(h1["h"])} mm</span>'))
    out.append("        " + _at("ghost", 0, d1["y"], d1["active"][0], d1["active"][1], attrs='data-ghost="x1-screen"',
                                inner=f'<span>X1 screen {d1["active"][0]:g} &times; {d1["active"][1]:g} mm</span>'))
    for led in L["leds"]:
        out.append("        " + _at("led", led["x"], led["y"], 2.6, 2.6, attrs=f'data-led="{led["id"]}" title="{html.escape(LED_TITLES[led["id"]])}"'))
    for k in L["keys"]:
        if k["id"] == "vfl":
            out.append("        " + _at("key vfl", k["x"], k["y"], k["d"], k["d"], tag="button", attrs=(
                'data-vfl aria-label="VFL key (proposed, not designed)" '
                'title="VFL key: proposed, not designed. Press it to see one possible behaviour."'), inner="<b>VFL</b>"))
            continue
        dk, label, extra, inner = KEYS[k["id"]]
        out.append("        " + _at("key" + extra, k["x"], k["y"], k["d"], k["d"], tag="button", attrs=f'data-key="{dk}" aria-label="{label}"', inner=inner))
    p = L["power"]
    out.append("        " + _at("key power", p["x"], p["y"], p["d"], p["d"], tag="button",
                                attrs='id="power" aria-label="Power" title="Screen on / off"', inner='<i class="g pwr"></i>'))
    v = L["vent"]
    out.append("        " + _at("vent", v["x"], v["y"], v["size"], v["size"]))
    out.append("        " + _at("word", 0, L["wordmark"]["y"], 60, 4, inner=html.escape(L["label"])))
    out += ["      </div>", "    </div>"]
    return "\n".join(out)


# ------------------------------------------------------------------------------------------ the top end
def topend_svg(cfg: dict, L: dict) -> str:
    W, D = L["housing"]["w"], L["housing"]["d"]
    top = [p for p in cfg["ports"] if p["face"] == "top"]
    vb = f"{g(-W / 2 - 2)} -9 {g(W + 4)} {g(D + 9 + 15)}"
    s = [f'      <svg class="topend" viewBox="{vb}" role="group" aria-label="Top end of the NetScope X2: {len(top)} openings">',
         f'        <rect class="wall" x="{g(-W / 2)}" y="0" width="{g(W)}" height="{g(D)}" rx="3"/>',
         f'        <text x="{g(-W / 2)}" y="{g(D + 5)}">front (screen side)</text>',
         f'        <text class="legend" x="{g(-W / 2)}" y="{g(D + 10.5)}">Dashed outline: not final.</text>',
         f'        <text class="legend" x="{g(-W / 2)}" y="{g(D + 14.5)}">microSD is optional, the SFP+ controller is undecided, the VFL is proposed.</text>']
    for p in top:
        cx, cy = p["x"], D / 2 + p["z"]
        open_ = p["status"] != "design intent"
        cls = "port" + (" open" if open_ else "") + (" vfl" if p["key"] == "VFL" else "")
        s.append(f'        <g class="{cls}" data-key="{p["key"]}" tabindex="0" role="button" aria-label="{html.escape(p["title"])}: {html.escape(p["status"])}">')
        hit = p["w"] / 2 + 1.0      # a click target from the label down to the opening (neighbours are at least 15 mm apart)
        s.append(f'          <rect class="hit" x="{g(cx - hit)}" y="-8" width="{g(2 * hit)}" height="{g(cy + p["h"] / 2 + 8)}"/>')
        if p.get("shape") == "round":
            s.append(f'          <circle class="glow" cx="{g(cx)}" cy="{g(cy)}" r="{g(p["w"] / 2 + 2.2)}"/>')
            s.append(f'          <circle class="hole" cx="{g(cx)}" cy="{g(cy)}" r="{g(p["w"] / 2)}"/>')
        else:
            s.append(f'          <rect class="hole" x="{g(cx - p["w"] / 2)}" y="{g(cy - p["h"] / 2)}" width="{g(p["w"])}" height="{g(p["h"])}" rx="1"/>')
        s.append(f'          <text class="lbl" x="{g(cx)}" y="-2.5">{html.escape(STRIP_LABEL.get(p["key"], p["short"]))}</text>')
        s.append("        </g>")
    s.append("      </svg>")
    return "\n".join(x for x in s if x)


# ------------------------------------------------------------------------------------------ the X1 / X2 table
def spec_rows(L: dict, cfg1: dict, cfg2: dict) -> str:
    a, b = variant.X1, variant.X2
    share = lambda v, w, h: f"{v['active'][0] * v['active'][1] / (w * h):.0%}"
    n_top = lambda cfg: sum(1 for p in cfg["ports"] if p["face"] == "top")
    pk = b["pack"]
    rows = [
        ("Housing", f"{a['W']:g} &times; {a['H']:g} &times; {a['D']:g} mm", f"{b['W']:g} &times; {b['H']:g} &times; {b['D']:g} mm"),
        ("With bumper", f"{a['W'] + 2 * L['bumper']['t']:g} &times; {a['H'] + 2 * L['bumper']['t']:g} mm",
         f"{b['W'] + 2 * L['bumper']['t']:g} &times; {b['H'] + 2 * L['bumper']['t']:g} mm"),
        ("Screen", f"{a['display_in']} in, {a['active'][0]:g} &times; {a['active'][1]:g} mm", f"{b['display_in']} in, {b['active'][0]:g} &times; {b['active'][1]:g} mm"),
        ("Share of the front", share(a, a["W"], a["H"]), share(b, b["W"], b["H"])),
        ("Resolution", "720 &times; 1280", "800 &times; 1280"),
        ("Panel", "Raspberry Pi Touch Display 2", "Waveshare 8-DSI-TOUCH-A (different maker, not checked against the electronics)"),
        ("Battery", "3 &times; 21700 cells", f"{pk['n']} pouch cells, envelope only, no cell chosen"),
        ("Openings, top end", f"{n_top(cfg1)} (A, microSD, B)", f"{n_top(cfg2)} (A, microSD, B, SFP+, VFL)"),
        ("Fiber (SFP+ port, fiber test)", "none: the X1 is copper only", "yes"),
        ("VFL", "none", "yes (proposed, not designed)"),
        ("Front keys", "8 and power", "9 and power (adds the VFL key)"),
    ]
    if a["battery"] != "21700" or a["vfl"] or not b["vfl"] or "J32" not in a.get("unfit", {}).get("main", []) or "J32" in b.get("unfit", {}).get("main", []):
        raise SystemExit("build_x2: the X1/X2 table text is out of date with mechanical/variant.py")
    return "\n".join(f"          <tr><th scope=\"row\">{k}</th><td>{x}</td><td>{y}</td></tr>" for k, x, y in rows)


# ------------------------------------------------------------------------------------------ the touch screen
def build_screen_x2(snap: dict) -> str:
    """The real UI, widened to the 8 inch panel's 800 px.  Two display-only changes: the home heading and the
    simulated device's model name say X2.  Nothing the engine measured or decided is touched."""
    snap = copy.deepcopy(snap)
    for run in snap["runs"].values():
        dev = run["info"].get("device") or {}
        if dev.get("model"):
            dev["model"] = "NetScope X2 concept (simulated)"
    page = BS.build_screen(snap)
    page = BS._once(page, r"<h1>${esc(((state.info.device || {}).model || 'NetScope X1').replace(/ \(simulator\)$/, ''))}</h1>",
                    "<h1>NetScope X2</h1>", "home heading")
    return BS._once(page, "</head>", f"<style>#frame {{ width: {UI_W}px !important }}</style></head>", "head end")


# ------------------------------------------------------------------------------------------ whole page
def _norm(path: Path) -> bytes:
    return path.read_bytes().replace(b"\r\n", b"\n")


def inputs_hash() -> str:
    """Fingerprint of everything the concept demo is built from (the X1 demo's inputs, the X2 page, the layout and the viewer)."""
    h = hashlib.sha256(BS.inputs_hash().encode())
    for f in [*sorted(p for p in X2DIR.iterdir() if p.is_file()), Path(__file__).resolve(), LAYOUT, LAYOUT_X1, VIEWER, VIEWER_X1]:
        h.update(f.relative_to(ROOT).as_posix().encode() + b"\0" + _norm(f) + b"\0")
    return h.hexdigest()


def build(out: Path) -> Path:
    L, cfg2, cfg1 = layout(), viewer_cfg(VIEWER), viewer_cfg(VIEWER_X1)
    if (L["housing"]["w"], L["housing"]["h"], L["housing"]["d"]) != (variant.X2["W"], variant.X2["H"], variant.X2["D"]):
        raise SystemExit("build_x2: mechanical/out/x2/front_layout.json is out of date; run NETSCOPE_VARIANT=x2 python mechanical/front_layout.py")
    screen = build_screen_x2(BS.snapshot("x2"))

    # Read as text and re-encode: a Windows checkout turns the committed file's LF into CRLF, and the
    # page must come out byte-identical on every platform.
    viewer_html = VIEWER.read_text(encoding="utf-8").encode("utf-8")
    gz = gzip.compress(viewer_html, compresslevel=9, mtime=0)
    stamp = (f"Concept demo built {datetime.date.today().isoformat()} from NetScope {__version__} by demo/build_x2.py. "
             "Results are replayed from the real engine's output for each situation. The 3D model is mechanical/viewer/netscope-x2-viewer.html.")
    ports = [{k: p[k] for k in ("key", "title", "status", "detail", "face")} for p in cfg2["ports"]]
    dev = dict(w=L["housing"]["w"] + 2 * L["bumper"]["t"], h=L["housing"]["h"] + 2 * L["bumper"]["t"], aw=L["display"]["active"][0], uiw=UI_W)
    js = lambda v: json.dumps(v, ensure_ascii=False).replace("</", "<\\/")      # JSON inside a <script> must not close it
    data = (f"<script>window.NS_STATIC=true;window.NS_BUILD={js(stamp)};window.NS_INPUTS={js(inputs_hash())};"
            f"window.NS_DEVICE={js(dev)};window.NS_X2={js(dict(ports=ports))};</script>"
            f'<script type="application/x-gzip-base64" id="viewer-gz" data-sha256="{hashlib.sha256(viewer_html).hexdigest()}">'
            f"{base64.b64encode(gz).decode()}</script>")

    page = (X2DIR / "index.html").read_text(encoding="utf-8")
    sub = BS._once
    page = sub(page, '<link rel="stylesheet" href="shell.css">', f"<style>{(BS.WEB / 'shell.css').read_text(encoding='utf-8')}</style>", "shell stylesheet link")
    page = sub(page, '<link rel="stylesheet" href="x2.css">', f"<style>{(X2DIR / 'x2.css').read_text(encoding='utf-8')}</style>", "x2 stylesheet link")
    page = sub(page, '<script src="shell.js"></script>', f"<script>{BS.script_safe((BS.WEB / 'shell.js').read_text(encoding='utf-8'))}</script>", "shell script tag")
    page = sub(page, '<script src="x2.js"></script>', f"<script>{BS.script_safe((X2DIR / 'x2.js').read_text(encoding='utf-8'))}</script>", "x2 script tag")
    page = sub(page, "{{DEVICE}}", device_html(L), "device marker")
    page = sub(page, "{{TOPEND}}", topend_svg(cfg2, L), "top end marker")
    page = sub(page, "{{SPECROWS}}", spec_rows(L, cfg1, cfg2), "spec marker")
    page = sub(page, "{{DATA}}", data, "data marker")
    page = sub(page, ' src="/"></iframe>', f' srcdoc="{html.escape(screen, quote=True)}"></iframe>', "screen iframe")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", default=str(DIST / "netscope-x2-concept-demo.html"))
    a = p.parse_args(argv)
    out = build(Path(a.out))
    print(f"wrote {out} ({out.stat().st_size / 1024:.0f} KiB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
