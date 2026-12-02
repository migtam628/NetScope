#!/usr/bin/env python3
"""360 degree turntable and labelled port views of the assembled NetScope X1 (or X2 / X0: NETSCOPE_VARIANT=x2 or x0).

    python mechanical/render_360.py                 # stills + video
    python mechanical/render_360.py --stills        # stills only
    python mechanical/render_360.py --video         # video only
    python mechanical/render_360.py --stills --only 40,42
    NETSCOPE_VARIANT=x2 python mechanical/render_360.py     # the X2, into renders/x2/
    NETSCOPE_VARIANT=x0 python mechanical/render_360.py     # the X0 (no display, so no screen picture), into renders/x0/

Off-screen VTK, same model as assembly.py (envelope geometry from the design CAD, boards not laid out): a
review render, not a photograph.  The screen shows a capture of the real touch UI running on simulated data
(demo/capture_screens.py), so it is the interface, not a measurement.  Port positions are read from
enclosure.py, not typed in here.
"""
from __future__ import annotations

import argparse
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
import vtk
from PIL import Image, ImageDraw, ImageFont
from vtkmodules.util import numpy_support as ns

sys.path.insert(0, str(Path(__file__).resolve().parent))
import assembly as A  # noqa: E402
import render_assembly as R  # noqa: E402

E = A.E
HERE = Path(__file__).resolve().parent
RENDERS = HERE / "renders" / ("" if E.NAME == "x1" else E.NAME)
SCREENS = RENDERS / "screens"
TOP_Y, BOT_Y = E.H / 2, -E.H / 2          # outer faces of the shells (the bumper stands 3 mm proud)
OUT_X = E.W / 2 + 26                      # where front and back labels sit, beside the device (80 on the X1)
SCALE = math.hypot(E.W, E.H) / math.hypot(108.0, 212.0)   # 1.0 on the X1: camera distance and label offsets grow with the device
ORANGE = (0.93, 0.30, 0.08)
INK = (0.05, 0.07, 0.10)
NORMAL = {"top": (0, 1, 0), "bottom": (0, -1, 0), "front": (0, 0, 1), "back": (0, 0, -1)}


# ---------------------------------------------------------------------------------- what is on the housing
def ports() -> list[dict]:
    """Every opening a cable or card goes into, from the model's own numbers.  `row` staggers neighbours in the stills, `lvl` in the video."""
    p = lambda ref: E.part_x(ref)[0]
    top = [
        dict(key="A", text="Port A  RJ45 (test port)", x=p("J10"), z=E.RJ45_Z, w=E.RJ45_W, h=E.RJ45_H, face="top", row=0, lvl=0, dx=-4),
        dict(key="SD", text="microSD slot (option)", x=p("J30"), z=E.SD_Z, w=E.SD_SLOT_W, h=E.SD_SLOT_H, face="top", row=1, lvl=1, dx=-2),
        dict(key="B", text="Port B  RJ45 (uplink)", x=p("J11"), z=E.RJ45_Z, w=E.RJ45_W, h=E.RJ45_H, face="top", row=0, lvl=2, dx=4),
    ]
    if E.HAS_SFP:                                     # the X1 is copper only: no Port C
        top.append(dict(key="C", text="Port C  SFP+ cage (10 Gb fiber)", x=p("J32"), z=E.Z_PCB_BOTTOM - 9.8 / 2, w=E.SFP_W, h=E.SFP_H, face="top", row=1, lvl=3, dx=8))
    usb = dict(key="USB", text="USB-C (charging, data)", x=p("J20"), z=E.USBC_Z, w=E.USBC_W, h=E.USBC_H, face="bottom", row=0, lvl=0, dx=0)
    if not E.HAS_VFL:
        return top + [usb]
    if E.VFL_SIGN > 0:                                # X2: the VFL is the fifth opening on the top end
        return top + [dict(key="VFL", text="VFL port (visible laser)", x=E.VFL_X, z=E.VFL_Z, w=E.VFL_D, h=E.VFL_D, face="top", row=0, lvl=4, dx=12, shape="round"), usb]
    return top + [usb, dict(key="VFL", text="VFL port (visible laser)", x=E.VFL_X, z=E.VFL_Z, w=E.VFL_D, h=E.VFL_D, face="bottom", row=1, lvl=1, dx=8, shape="round")]


def features() -> list[dict]:
    """Front and back controls, for the labelled front and back views (world positions, head-on shots).
    `short` and `node` are for the 3D viewer (its label text and the part the label moves with)."""
    zf, zb = E.Z_FRONT, E.Z_BACK
    if not E.HAS_DISPLAY:                             # X0: a label, one button inside a ring of lights, four lights, a gauge and a buzzer vent
        bx, by = E.BUTTON_XY
        lx, ly = sum(p[0] for p in E.LIGHTS_XY) / 4, E.LIGHTS_XY[0][1]
        gx, gy = sum(p[0] for p in E.GAUGE_XY) / 4, E.GAUGE_XY[0][1]
        f = [
            dict(text="Label: name, serial, pairing QR", short="Label", at=(E.LABEL_RECESS_XY[0], E.LABEL_RECESS_XY[1], zf), out=(-OUT_X, E.LABEL_RECESS_XY[1]), face="front"),
            dict(text="Button with 12-segment light ring", short="Button + ring", at=(bx, by, zf), out=(-OUT_X, by), face="front", node="key_buttons"),
            dict(text="Status lights x4: Bluetooth, link, PoE, VFL", short="Lights", at=(lx, ly, zf), out=(OUT_X, ly + 6), face="front"),
            dict(text="Battery gauge x4", short="Gauge", at=(gx, gy, zf), out=(OUT_X, gy - 2), face="front"),
            dict(text="Buzzer vent", short="Buzzer", at=(E.VENT_XY[0], E.VENT_XY[1], zf), out=(OUT_X, E.VENT_XY[1] - 6), face="front"),
            dict(text=E.BATTERY_TEXT, short="Battery door", at=(E.DOOR_X, E.DOOR_Y, zb), out=(-OUT_X, E.DOOR_Y), face="back", node="battery_door"),
            dict(text="Case screws M2.5 x6", short="Case screws", at=(E.BOSS_XY[3][0], E.BOSS_XY[3][1], zb), out=(OUT_X, E.BOSS_XY[3][1]), face="back", node="case_screws"),
            dict(text="Lanyard hole", short="Lanyard hole", at=(-E.W / 2 + 9.5, E.H / 2 - 9.5, zb), out=(-OUT_X, E.H / 2 - 9.5), face="back", node="rear_shell"),
        ]
        for d in f:
            d.setdefault("node", "front_shell" if d["face"] == "front" else "rear_shell")
        return f
    k = E.RIGHT_KEYS
    fr, bk = ("front_shell", "front"), ("rear_shell", "back")
    f = [
        dict(text=f"Touch display, {E.DISPLAY_IN} in", short="Display", at=(0, E.DISPLAY_Y + 55, zf), out=(-OUT_X, E.DISPLAY_Y + 55), face="front"),
        dict(text="Status LEDs x4", short="LEDs", at=(-12, E.LED_Y, zf), out=(-OUT_X, E.LED_Y), face="front"),
        dict(text="D-pad and OK", short="D-pad", at=(E.DPAD_C[0] - E.DPAD_PITCH, E.DPAD_C[1], zf), out=(-OUT_X, E.DPAD_C[1]), face="front"),
        dict(text="Power key", short="Power", at=(E.POWER_KEY[0], E.POWER_KEY[1], zf), out=(OUT_X, E.POWER_KEY[1] + 24), face="front"),
        dict(text="Back  Home  Fn", short="Back / Home / Fn", at=(k[2][0], k[2][1], zf), out=(OUT_X, k[2][1] - (24 if E.HAS_VFL else 14)), face="front",
             vdy=(24 if E.HAS_VFL else 0)),
        dict(text="Buzzer vent", short="Buzzer", at=(E.VENT_XY[0], E.VENT_XY[1], zf), out=(OUT_X, E.VENT_XY[1] + 4), face="front"),
    ]
    if E.HAS_VFL:
        x, y = E.EXTRA_KEYS[0]
        f.append(dict(text="VFL key", short="VFL key", at=(x, y, zf), out=(OUT_X, y - 3), face="front"))
    f += [
        dict(text=E.BATTERY_TEXT, short="Battery door", at=(0, E.DOOR_Y, zb), out=(-OUT_X, E.DOOR_Y), face="back", node="battery_door"),
        dict(text="Case screws M2.5 x6", short="Case screws", at=(E.BOSS_XY[3][0], E.BOSS_XY[3][1], zb), out=(OUT_X, E.BOSS_XY[3][1]), face="back", node="case_screws"),
        dict(text="Lanyard hole", short="Lanyard hole", at=(-E.W / 2 + 9.5, E.H / 2 - 9.5, zb), out=(-OUT_X, E.H / 2 - 9.5), face="back", node="rear_shell"),
    ]
    for d in f:
        d.setdefault("node", "front_shell" if d["face"] == "front" else "rear_shell")
    return f


def cam_basis(d, up):
    """Right and up vectors of a camera that looks along -d."""
    f = -np.asarray(d, float); f /= np.linalg.norm(f)
    r = np.cross(f, np.asarray(up, float)); r /= np.linalg.norm(r)
    return r, np.cross(r, f)


# ---------------------------------------------------------------------------------- vtk helpers
def lines_actor(polylines, colour, width=2.0) -> vtk.vtkActor:
    pts, cells = vtk.vtkPoints(), vtk.vtkCellArray()
    for pl in polylines:
        ids = [pts.InsertNextPoint(*p) for p in pl]
        cells.InsertNextCell(len(ids), ids)
    pd = vtk.vtkPolyData(); pd.SetPoints(pts); pd.SetLines(cells)
    m = vtk.vtkPolyDataMapper(); m.SetInputData(pd)
    a = vtk.vtkActor(); a.SetMapper(m)
    pr = a.GetProperty(); pr.SetColor(*colour); pr.SetLineWidth(width); pr.SetLighting(False)
    return a


def text_actor(text, pos, size) -> vtk.vtkBillboardTextActor3D:
    t = vtk.vtkBillboardTextActor3D()
    t.SetInput(text); t.SetPosition(*pos)
    tp = t.GetTextProperty()
    tp.SetFontSize(size); tp.SetColor(*INK); tp.SetBold(True)
    tp.SetBackgroundColor(1, 1, 1); tp.SetBackgroundOpacity(0.9)
    tp.SetFrameColor(*ORANGE); tp.SetFrame(True); tp.SetFrameWidth(2)
    tp.SetJustificationToCentered(); tp.SetVerticalJustificationToCentered()
    return t


def rect_loop(face, x, z, w, h, grow=0.6, shape="rect"):
    y = (TOP_Y + 0.08) if face == "top" else (BOT_Y - 0.08)
    if shape == "round":
        r = w / 2 + grow
        return [(x + r * math.cos(a), y, z + r * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 41)]
    x0, x1, z0, z1 = x - w / 2 - grow, x + w / 2 + grow, z - h / 2 - grow, z + h / 2 + grow
    return [(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1), (x0, y, z0)]


class Labels:
    """Outlines, leader lines and text, grouped by the face they belong to.

    Two placements.  `cam` = (right, up): the leader leaves in the picture plane, so labels never land on the
    opening whatever the viewing angle (stills).  Otherwise a fixed world offset up from the face (video).
    """

    def __init__(self, size: int, with_features: bool, cam=None, z_sign=1.0, scale=1.0):
        self.size = size
        self.groups: dict[str, list[vtk.vtkProp]] = {}
        self.anchors: list[tuple[str, np.ndarray, float, float]] = []   # face, label centre (world), box size (px)
        self.shown: set[str] = set(NORMAL)
        for p in ports():
            y = TOP_Y if p["face"] == "top" else BOT_Y
            mouth = np.array([p["x"], y, p["z"]])
            if cam is not None:
                r, u = cam
                dy = (24 + 15 * p["row"]) * (1 if p["face"] == "top" else -1)
                end = mouth + r * p["dx"] + u * dy
            else:                                               # world: outward and up (or down, seen from below)
                out = np.array(NORMAL[p["face"]], float)
                end = mouth + out * 14 * scale + np.array([p["dx"] * 2.5 * scale, 0, z_sign * (26 + 14 * p["row"]) * scale])
            self._add(p["face"], [rect_loop(p["face"], p["x"], p["z"], p["w"], p["h"], shape=p.get("shape", "rect"))], mouth, end, p["text"])
        if with_features:
            for f in features():
                zo = f["at"][2] + (1.5 if f["face"] == "front" else -1.5)
                self._add(f["face"], [], np.array([f["at"][0], f["at"][1], zo]), np.array([f["out"][0], f["out"][1], zo]), f["text"])

    def _add(self, face, loops, mouth, end, text):
        props = [lines_actor(loops, ORANGE, 3.0)] if loops else []
        props += [lines_actor([[tuple(mouth), tuple(end)]], ORANGE, 2.0), text_actor(text, tuple(end), self.size)]
        self.groups.setdefault(face, []).extend(props)
        self.anchors.append((face, np.asarray(end, float), 0.60 * self.size * len(text) + 20, 1.9 * self.size))

    def add_to(self, ren):
        for props in self.groups.values():
            for a in props:
                ren.AddActor(a)

    def remove_from(self, ren):
        for props in self.groups.values():
            for a in props:
                ren.RemoveActor(a)

    def show(self, faces: set[str]):
        self.shown = set(faces)
        for face, props in self.groups.items():
            for a in props:
                a.SetVisibility(face in faces)

    def show_facing(self, cam_dir, threshold, faces=None):
        self.show({f for f in self.groups if float(np.dot(NORMAL[f], cam_dir)) > threshold and (faces is None or f in faces)})


def screen_quad(scene: R.Scene, png: Path) -> vtk.vtkActor:
    """The touch UI on the display plate: self-lit, upright as seen from the front."""
    b = scene.cache["display_active_area"].GetBounds()
    z = b[5] + 0.03
    plane = vtk.vtkPlaneSource()
    plane.SetOrigin(b[0], b[2], z); plane.SetPoint1(b[1], b[2], z); plane.SetPoint2(b[0], b[3], z)
    rd = vtk.vtkPNGReader(); rd.SetFileName(str(png))
    tex = vtk.vtkTexture(); tex.SetInputConnection(rd.GetOutputPort()); tex.InterpolateOn(); tex.MipmapOn()
    m = vtk.vtkPolyDataMapper(); m.SetInputConnection(plane.GetOutputPort())
    a = vtk.vtkActor(); a.SetMapper(m); a.SetTexture(tex)
    pr = a.GetProperty(); pr.SetAmbient(1.0); pr.SetDiffuse(0.0); pr.SetSpecular(0.0)
    return a


def ground_actors() -> list[vtk.vtkActor]:
    """A soft contact shadow under the device, on the seamless backdrop, so it does not look pinned in space."""
    z = E.Z_BACK - 4.2          # underside of the bumper
    out = []
    for i, (grow, op) in enumerate([(12, 0.025), (9, 0.035), (6, 0.05), (4, 0.07), (2, 0.10), (0.8, 0.16)]):
        box = vtk.vtkCubeSource()
        box.SetXLength(E.W + 6 + 2 * grow); box.SetYLength(E.H + 6 + 2 * grow); box.SetZLength(0.02)
        box.SetCenter(0, 0, z + 0.02 * (i + 1))
        mm = vtk.vtkPolyDataMapper(); mm.SetInputConnection(box.GetOutputPort())
        a = vtk.vtkActor(); a.SetMapper(mm)
        a.GetProperty().SetColor(0.1, 0.12, 0.16); a.GetProperty().SetOpacity(op); a.GetProperty().SetLighting(False)
        out.append(a)
    return out


# ---------------------------------------------------------------------------------- the view
class View:
    def __init__(self, scene: R.Scene, size, screen: Path | None, ground=False):
        self.size = size
        self.ren = vtk.vtkRenderer()
        self.ren.SetBackground(0.97, 0.975, 0.985); self.ren.SetBackground2(0.80, 0.83, 0.88); self.ren.GradientBackgroundOn()
        for a in scene.actors():
            self.ren.AddActor(a)
        if screen is not None:
            self.ren.AddActor(screen_quad(scene, screen))
        self.ground = ground_actors() if ground else []
        for a in self.ground:
            self.ren.AddActor(a)
        self.labels: Labels | None = None
        self.win = vtk.vtkRenderWindow()
        self.win.SetOffScreenRendering(1); self.win.SetMultiSamples(8); self.win.SetSize(*size); self.win.AddRenderer(self.ren)
        self.cam = self.ren.GetActiveCamera(); self.cam.SetViewAngle(22.0)

    def use_labels(self, labels: Labels):
        if self.labels is not None:
            self.labels.remove_from(self.ren)
        self.labels = labels; labels.add_to(self.ren)

    def place(self, focus, d, dist, up):
        d = np.asarray(d, float); d = d / np.linalg.norm(d)
        self.cam.SetFocalPoint(*focus); self.cam.SetPosition(*(np.asarray(focus, float) + d * dist)); self.cam.SetViewUp(*up)
        self.ren.ResetCameraClippingRange()
        return d

    def ndc(self, pts) -> np.ndarray:
        W, H = self.size
        m = self.cam.GetCompositeProjectionTransformMatrix(W / H, -1, 1)
        M = np.array([[m.GetElement(i, j) for j in range(4)] for i in range(4)])
        P = np.hstack([np.asarray(pts, float), np.ones((len(pts), 1))]) @ M.T
        return P[:, :2] / P[:, 3:4]

    def fit(self, focus, d, up, region, margin=0.93, iters=14):
        """Frame the device region and every label box: centre the extent, then back off until it fits."""
        W, H = self.size
        f, dist = np.asarray(focus, float), 250.0
        r, u = cam_basis(d, up)
        for _ in range(iters):
            self.place(f, d, dist, up)
            pts = [np.asarray(q, float) for q in region]
            lo, hi = np.full(2, 9.0), np.full(2, -9.0)
            n = self.ndc(pts)
            lo, hi = np.minimum(lo, n.min(0)), np.maximum(hi, n.max(0))
            if self.labels is not None:
                for face, pos, wpx, hpx in self.labels.anchors:
                    if face not in self.labels.shown:
                        continue
                    c = self.ndc([pos])[0]
                    lo = np.minimum(lo, c - [wpx / W, hpx / H]); hi = np.maximum(hi, c + [wpx / W, hpx / H])
            cen, span = (lo + hi) / 2, (hi - lo) / 2
            hh = dist * math.tan(math.radians(self.cam.GetViewAngle() / 2))
            f = f + r * cen[0] * hh * (W / H) + u * cen[1] * hh
            dist *= max(span[0], span[1]) / margin
        return self.place(f, d, dist, up)

    def set_ground(self, a: float):
        for g in self.ground:
            g.SetVisibility(a > 0.02)

    def rgb(self) -> np.ndarray:
        self.win.Render()
        f = vtk.vtkWindowToImageFilter(); f.SetInput(self.win); f.ReadFrontBufferOff(); f.Update()
        im = f.GetOutput(); w, h, _ = im.GetDimensions()
        arr = ns.vtk_to_numpy(im.GetPointData().GetScalars()).reshape(h, w, -1)[::-1, :, :3]
        return np.ascontiguousarray(arr)

    def save(self, path: Path):
        Image.fromarray(self.rgb()).save(path, optimize=True)


def fonts():
    d = "/usr/share/fonts/truetype/dejavu/"
    try:
        return (ImageFont.truetype(d + "DejaVuSans-Bold.ttf", 34), ImageFont.truetype(d + "DejaVuSans.ttf", 21),
                ImageFont.truetype(d + "DejaVuSans-Bold.ttf", 22))
    except OSError:
        f = ImageFont.load_default(); return f, f, f


NOTE = ("Envelope model from the design CAD, boards not laid out. Not a photograph." + (" Screen: real UI, simulated data." if E.HAS_DISPLAY else ""))


def box(x0, x1, y0, y1, z0, z1):
    return [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]


# ---------------------------------------------------------------------------------- stills
def stills(scene: R.Scene, screen: Path, out_dir: Path, only: set[str] | None) -> list[Path]:
    made: list[Path] = []
    W, H = 1600, 1200
    v = View(scene, (W, H), screen)
    bw, bh = E.W / 2 + 3, E.H / 2 + 3
    yc = E.H / 2 - 36                      # the end regions reach 36 mm in from each end (y = 70 on the X1)
    top_region = box(-bw, bw, yc, bh, -E.D / 2, E.D / 2)
    bot_region = box(-bw, bw, -bh, -yc, -E.D / 2, E.D / 2)
    whole = box(-bw, bw, -bh, bh, -E.D / 2 - 1, E.D / 2 + 1)

    def shot(num, name, focus, d, up, region, faces, features=False, size=17):
        if only and num not in only:
            return
        d = np.asarray(d, float); d /= np.linalg.norm(d)
        v.use_labels(Labels(size, features, cam=cam_basis(d, up)))
        v.labels.show(faces)
        v.fit(focus, d, up, region)
        v.save(p := out_dir / f"{num}_{name}.png"); made.append(p); print("wrote", p)

    ye = E.H / 2 - 6
    shot("40", "ports_top_end", (0, ye, 0), (0, 0.88, 0.48), (0, 1, 0), top_region, {"top"}, size=22)
    shot("41", "ports_top_end_from_above", (0, ye, 0), (0, 1, 0.12), (0, 0, -1), top_region, {"top"}, size=22)
    shot("42", "ports_bottom_end", (0, -ye, 0), (0, -0.88, 0.48), (0, 1, 0), bot_region, {"bottom"}, size=22)
    shot("43", "front_controls", (0, 0, 0), (0, 0, 1), (0, 1, 0), whole, {"front"}, features=True, size=21)
    shot("44", "back", (0, 0, 0), (0, 0, -1), (0, 1, 0), whole, {"back"}, features=True, size=21)

    need = {"40", "42"}
    if (not only or need <= only) or all((out_dir / f"{n}.png").exists() for n in ("40_ports_top_end", "42_ports_bottom_end")):
        sheet(out_dir); made.append(out_dir / "45_port_sheet.png")
    return made


def sheet(out_dir: Path):
    """One page: both ends with their ports, and a table with the opening sizes the model uses."""
    a = Image.open(out_dir / "40_ports_top_end.png").convert("RGB").resize((1000, 750), Image.LANCZOS)
    b = Image.open(out_dir / "42_ports_bottom_end.png").convert("RGB").resize((1000, 750), Image.LANCZOS)
    big, small, bold = fonts()
    P = {p["key"]: p for p in ports()}
    size = lambda p: f"dia {p['w']:.1f} mm" if p.get("shape") == "round" else f"{p['w']:.1f} x {p['h']:.1f} mm"
    rows = [
        ("Top end", "Port A", f"RJ45, the test port: cable test, PoE analysis", size(P["A"])),
        ("", "microSD", "card slot, an option: not populated on rev A (docs/14)", size(P["SD"])),
        ("", "Port B", "RJ45, uplink: inline monitoring, throughput", size(P["B"])),
    ]
    if "C" in P:
        rows.append(("", "Port C", "SFP+ cage, 10 Gb fiber (controller choice still open)", size(P["C"])))
    vfl = ("", "VFL", "visible red laser for tracing fiber, 2.5 mm ferrule (proposed, not designed)", size(P["VFL"])) if "VFL" in P else None
    if vfl and P["VFL"]["face"] == "top":
        rows.append(vfl)
    rows.append(("Bottom end", "USB-C", "charging, data (5 V input, no USB PD)", size(P["USB"])))
    if vfl and P["VFL"]["face"] == "bottom":
        rows.append(vfl)
    rows.append(("Sides, back", "none", "no ports; the back carries the battery door", ""))
    H = 90 + 750 + 50 + 38 * len(rows) + 90
    s = Image.new("RGB", (2000, H), (247, 248, 250))
    s.paste(a, (0, 90)); s.paste(b, (1000, 90))
    d = ImageDraw.Draw(s)
    d.text((28, 24), f"{E.LABEL}: every port and opening", font=big, fill=(20, 28, 38))
    y = 90 + 750 + 50
    d.text((1560, y - 30), "opening in the model", font=small, fill=(90, 100, 112))
    for head, name, txt, sz in rows:
        d.text((28, y), head, font=bold, fill=(20, 28, 38)); d.text((250, y), name, font=bold, fill=(20, 28, 38))
        d.text((400, y), txt, font=small, fill=(40, 50, 62)); d.text((1560, y), sz, font=small, fill=(40, 50, 62))
        y += 38
    d.text((28, y + 14), NOTE + " Functions are design intent from docs/; nothing has been built.", font=small, fill=(90, 100, 112))
    s.save(out_dir / "45_port_sheet.png", optimize=True)


# ---------------------------------------------------------------------------------- video
def smooth(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def video(scene: R.Scene, screen: Path, path: Path, fps=30, size=(1280, 960), secs=16.0, frames_dir: Path | None = None):
    """Orbit the device lying on its back, looking down on it at 30 degrees, then swing underneath and keep
    going, so the back is seen too.  Port labels show while their end faces the camera."""
    n = int(secs * fps)
    v = View(scene, size, screen, ground=True)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}", "-r", str(fps),
           "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    big, small, bold = fonts()
    up_labels, down_labels = Labels(15, False, z_sign=1.0, scale=SCALE), Labels(15, False, z_sign=-1.0, scale=SCALE)
    cur = None
    phi = -90.0                                                  # start looking at the USB-C end
    for i in range(n):
        t = i / fps
        if i:                                                    # slow down while an end faces the camera, so its ports can be read
            phi += (30 + 60 * math.cos(math.radians(phi)) ** 2) / fps
        elev_deg = 30 - 60 * smooth((t - 6.5) / 2.0)
        elev = math.radians(elev_deg)
        d = np.array([math.cos(math.radians(phi)) * math.cos(elev), math.sin(math.radians(phi)) * math.cos(elev), math.sin(elev)])
        want = up_labels if elev_deg >= 0 else down_labels
        if want is not cur:
            v.use_labels(want); cur = want
        v.place((0, 0, 0), d, 640 * SCALE, (0, 0, 1))
        faces = set() if abs(elev_deg) < 12 else {f for f in ("top", "bottom") if float(np.dot(NORMAL[f], d)) > 0.50}
        v.labels.show(faces)
        v.set_ground((elev_deg - 3) / 8)
        img = Image.fromarray(v.rgb())
        dr = ImageDraw.Draw(img)
        dr.text((22, 16), E.LABEL, font=big, fill=(20, 28, 38))
        dr.text((22, size[1] - 34), ("Design CAD envelope model, not a photograph. Screen: real UI on simulated data." if E.HAS_DISPLAY
                                        else "Design CAD envelope model, not a photograph. Nothing built."), font=small, fill=(70, 82, 95))
        if frames_dir is not None and i % 30 == 0:
            img.save(frames_dir / f"f{i:04d}.png")
        ff.stdin.write(np.asarray(img).tobytes())
    ff.stdin.close(); ff.wait()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--stills", action="store_true"); ap.add_argument("--video", action="store_true")
    ap.add_argument("--only", default="", help="comma list of still numbers, e.g. 40,42")
    ap.add_argument("--screen", default=str(SCREENS / "home.png"), help="PNG for the display (the UI at 720 x 1280); not used by the X0, which has none")
    ap.add_argument("--out", default=str(RENDERS))
    ap.add_argument("--frames", default=None, help="also dump one frame per second here (for checking)")
    a = ap.parse_args(argv)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    both = not (a.stills or a.video)
    screen = Path(a.screen) if E.HAS_DISPLAY else None
    if screen is not None and not screen.exists():
        raise SystemExit(f"{screen} not found: run python demo/capture_screens.py first (for the X2: --product X2 --out mechanical/renders/x2/screens)")
    scene = R.Scene(A.all_items())
    if a.stills or both:
        stills(scene, screen, out, {s for s in a.only.split(",") if s} or None)
    if a.video or both:
        fd = Path(a.frames) if a.frames else None
        if fd:
            fd.mkdir(parents=True, exist_ok=True)
        video(scene, screen, out / "turntable_360.mp4", frames_dir=fd); print("wrote", out / "turntable_360.mp4")
    return 0


if __name__ == "__main__":
    sys.exit(main())
