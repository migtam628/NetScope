#!/usr/bin/env python3
"""Shaded views of the full assembly and the boards, assembled and exploded.

    python mechanical/render_assembly.py [--no-video]

Reads the model from assembly.py (no intermediate files), renders off-screen with
VTK into mechanical/renders/.  Flat-coloured envelope geometry for review, not
photographs: see the status note in assembly.py for what is not modelled.
"""
from __future__ import annotations

import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import vtk
from vtkmodules.util import numpy_support as ns

sys.path.insert(0, str(Path(__file__).resolve().parent))
import assembly as A  # noqa: E402

RENDERS = Path(__file__).resolve().parent / "renders"
LEGEND = [("SYS: battery-referenced electronics", "SYS"), ("LINE: straight to the cable under test", "LINE"),
          ("POE: rectified network power", "POE"), ("crosses a barrier (relay, transformer, isolator)", "MIXED")]


def polydata(shape: A.cq.Shape) -> vtk.vtkPolyData:
    verts, tris = shape.tessellate(0.08, 0.25)
    pts = np.array([(v.x, v.y, v.z) for v in verts], dtype=float)
    cells = np.hstack([np.full((len(tris), 1), 3), np.array(tris, dtype=np.int64)]).ravel()
    pd = vtk.vtkPolyData()
    p = vtk.vtkPoints()
    p.SetData(ns.numpy_to_vtk(pts, deep=True))
    pd.SetPoints(p)
    ca = vtk.vtkCellArray()
    ca.SetCells(len(tris), ns.numpy_to_vtkIdTypeArray(cells, deep=True))
    pd.SetPolys(ca)
    n = vtk.vtkPolyDataNormals()
    n.SetInputData(pd)
    n.SetFeatureAngle(40)
    n.SplittingOn()
    n.Update()
    return n.GetOutput()


class Scene:
    def __init__(self, items: list[A.Item]):
        self.items = items
        self.cache = {it.name: polydata(it.shape) for it in items}
        self.visible = {it.name: True for it in items}
        self.alpha = {it.name: it.alpha for it in items}
        self.by_domain = False
        self.t = 0.0
        self.component_t = 0.0

    def offset(self, it: A.Item) -> float:
        return A.EXPLODE.get(it.group, 0.0) * self.t + A.component_offset(it) * self.component_t

    def only(self, groups: set[str]) -> "Scene":
        self.visible = {it.name: it.group in groups for it in self.items}
        return self

    def actors(self) -> list[vtk.vtkProp]:
        out: list[vtk.vtkProp] = []
        for it in self.items:
            if not self.visible[it.name]:
                continue
            m = vtk.vtkPolyDataMapper()
            m.SetInputData(self.cache[it.name])
            a = vtk.vtkActor()
            a.SetMapper(m)
            c = A.DOMAIN_COLOUR[it.domain] if self.by_domain and it.domain else it.colour
            pr = a.GetProperty()
            pr.SetColor(*c)
            pr.SetOpacity(self.alpha[it.name])
            pr.SetAmbient(0.25)
            pr.SetDiffuse(0.75)
            pr.SetSpecular(0.25)
            pr.SetSpecularPower(30)
            a.SetPosition(0, 0, self.offset(it))
            out.append(a)
        return out

    def guides(self) -> vtk.vtkActor:
        """Thin lines from each lifted board part back to its seat on the board."""
        pts, lines = vtk.vtkPoints(), vtk.vtkCellArray()
        for it in self.items:
            if not self.visible[it.name] or not it.ref or it.ref == "PCB" or not self.component_t:
                continue
            bb = it.shape.BoundingBox()
            cx, cy = (bb.xmin + bb.xmax) / 2, (bb.ymin + bb.ymax) / 2
            z_seat = A.E.Z_PCB + (A.E.PCB_T / 2 if it.side == "F" else -A.E.PCB_T / 2)
            z_part = (bb.zmin if it.side == "F" else bb.zmax) + self.offset(it)
            i = pts.InsertNextPoint(cx, cy, z_seat)
            j = pts.InsertNextPoint(cx, cy, z_part)
            lines.InsertNextCell(2, [i, j])
        pd = vtk.vtkPolyData()
        pd.SetPoints(pts)
        pd.SetLines(lines)
        m = vtk.vtkPolyDataMapper()
        m.SetInputData(pd)
        a = vtk.vtkActor()
        a.SetMapper(m)
        a.GetProperty().SetColor(0.35, 0.38, 0.42)
        a.GetProperty().SetLineWidth(1.0)
        return a

    def labels(self, size: int = 13) -> list[vtk.vtkProp]:
        out, seen = [], {}
        for it in self.items:
            if self.visible[it.name] and it.ref and it.ref != "PCB":
                seen[it.ref] = seen.get(it.ref, 0) + 1
        done = set()
        for it in self.items:
            if not self.visible[it.name] or not it.ref or it.ref == "PCB" or it.ref in done:
                continue
            done.add(it.ref)
            bb = it.shape.BoundingBox()
            z = (bb.zmax + 1.5 if it.side == "F" else bb.zmin - 1.5) + self.offset(it)
            t = vtk.vtkBillboardTextActor3D()
            t.SetInput(it.ref + (f" x{seen[it.ref]}" if seen[it.ref] > 1 else ""))
            t.SetPosition((bb.xmin + bb.xmax) / 2, (bb.ymin + bb.ymax) / 2, z)
            tp = t.GetTextProperty()
            tp.SetFontSize(size)
            tp.SetColor(0.05, 0.07, 0.10)
            tp.SetBold(True)
            tp.SetBackgroundColor(1, 1, 1)
            tp.SetBackgroundOpacity(0.75)
            tp.SetJustificationToCentered()
            tp.SetVerticalJustificationToBottom() if it.side == "F" else tp.SetVerticalJustificationToTop()
            out.append(t)
        return out

    def bounds(self) -> tuple:
        lo, hi = np.full(3, 1e9), np.full(3, -1e9)
        for it in self.items:
            if not self.visible[it.name]:
                continue
            bb = it.shape.BoundingBox()
            dz = self.offset(it)
            lo = np.minimum(lo, (bb.xmin, bb.ymin, bb.zmin + dz))
            hi = np.maximum(hi, (bb.xmax, bb.ymax, bb.zmax + dz))
        return lo, hi


def legend(ren: vtk.vtkRenderer, title: str, entries=LEGEND) -> None:
    t = vtk.vtkTextActor()
    t.SetInput(title)
    t.GetTextProperty().SetFontSize(22)
    t.GetTextProperty().SetBold(True)
    t.GetTextProperty().SetColor(0.08, 0.10, 0.14)
    t.SetDisplayPosition(24, ren.GetRenderWindow().GetSize()[1] - 40)
    ren.AddActor2D(t)
    for i, (text, key) in enumerate(entries):
        y = ren.GetRenderWindow().GetSize()[1] - 78 - i * 26
        sw = vtk.vtkTextActor()
        sw.SetInput("    ")
        sw.GetTextProperty().SetFontSize(16)
        sw.GetTextProperty().SetBackgroundColor(*A.DOMAIN_COLOUR[key])
        sw.GetTextProperty().SetBackgroundOpacity(1.0)
        sw.SetDisplayPosition(24, y)
        ren.AddActor2D(sw)
        lb = vtk.vtkTextActor()
        lb.SetInput(text)
        lb.GetTextProperty().SetFontSize(16)
        lb.GetTextProperty().SetColor(0.1, 0.12, 0.16)
        lb.SetDisplayPosition(52, y + 3)
        ren.AddActor2D(lb)


def make_window(scene: Scene, size: tuple[int, int], direction, up=(0, 0, 1), zoom=1.0, labels=0,
                guides=False, title: str | None = None, legend_entries=None, view_angle=22.0, bounds=None):
    ren = vtk.vtkRenderer()
    ren.SetBackground(0.96, 0.97, 0.98)
    ren.SetBackground2(0.80, 0.83, 0.87)
    ren.GradientBackgroundOn()
    for a in scene.actors():
        ren.AddActor(a)
    if guides:
        ren.AddActor(scene.guides())
    if labels:
        for t in scene.labels(labels):
            ren.AddActor(t)
    win = vtk.vtkRenderWindow()
    win.SetOffScreenRendering(1)
    win.SetMultiSamples(8)
    win.SetSize(*size)
    win.AddRenderer(ren)
    lo, hi = bounds or scene.bounds()
    centre = (np.array(lo) + np.array(hi)) / 2
    radius = float(np.linalg.norm(np.array(hi) - np.array(lo))) / 2
    d = np.array(direction, float)
    d /= np.linalg.norm(d)
    cam = ren.GetActiveCamera()
    cam.SetViewAngle(view_angle)
    cam.SetFocalPoint(*centre)
    cam.SetPosition(*(centre + d * radius / math.sin(math.radians(view_angle / 2))))
    cam.SetViewUp(*up)
    ren.ResetCameraClippingRange()
    cam.Zoom(zoom)
    if title:
        legend(ren, title, legend_entries if legend_entries is not None else [])
    return win


def save(win: vtk.vtkRenderWindow, path: Path) -> None:
    win.Render()
    w2i = vtk.vtkWindowToImageFilter()
    w2i.SetInput(win)
    w2i.ReadFrontBufferOff()
    w2i.Update()
    wr = vtk.vtkPNGWriter()
    wr.SetFileName(str(path))
    wr.SetInputConnection(w2i.GetOutputPort())
    wr.Write()


def main() -> int:
    RENDERS.mkdir(exist_ok=True)
    sc = Scene(A.all_items())
    big = (1500, 1500)

    # ---- full device: assembled ---------------------------------------------------------
    save(make_window(sc, big, (0.35, -0.55, 0.75), up=(0, 1, 0), zoom=0.95,
                     title="NetScope X1, assembled (front)", legend_entries=[]), RENDERS / "10_assembled_front.png")
    save(make_window(sc, big, (-0.40, -0.50, -0.75), up=(0, 1, 0), zoom=0.95,
                     title="NetScope X1, assembled (back)", legend_entries=[]), RENDERS / "11_assembled_back.png")
    # X-ray: shells and bumper translucent, everything inside visible
    for it in sc.items:
        if it.group in ("front_shell", "rear_shell", "bumper", "battery_door") and it.name.startswith(("shell", "door", "bumper")):
            sc.alpha[it.name] = 0.22
    w = make_window(sc, big, (-0.30, -0.45, -0.85), up=(0, 1, 0), zoom=0.95,
                    title="NetScope X1, assembled, housing see-through (from the back)", legend_entries=[])
    save(w, RENDERS / "12_assembled_xray.png")
    for it in sc.items:
        sc.alpha[it.name] = it.alpha

    # ---- full device: exploded ------------------------------------------------------------
    sc.t = 1.0
    save(make_window(sc, (1700, 1500), (0.86, -0.43, 0.42), up=(0, 0, 1), zoom=1.1,
                     title="NetScope X1, exploded (front at the top)", legend_entries=[]),
         RENDERS / "13_exploded.png")
    save(make_window(sc, (1700, 1000), (1, 0, 0.05), up=(0, 0, 1), zoom=1.05,
                     title="Exploded, side view: the layer stack", legend_entries=[]),
         RENDERS / "14_exploded_side.png")
    sc.t = 0.0

    # ---- main board ------------------------------------------------------------------------
    main = Scene(sc.items).only({"main_board"})
    save(make_window(main, big, (0.25, -0.45, 0.85), up=(0, 1, 0), zoom=1.25, title="Main board, front side (display side)",
                     legend_entries=[]), RENDERS / "20_main_board_front.png")
    save(make_window(main, big, (-0.25, -0.45, -0.85), up=(0, 1, 0), zoom=1.25, title="Main board, back side",
                     legend_entries=[]), RENDERS / "21_main_board_back.png")
    main.by_domain = True
    save(make_window(main, big, (-0.25, -0.45, -0.85), up=(0, 1, 0), zoom=1.25,
                     title="Main board, back side, coloured by isolation domain", legend_entries=LEGEND),
         RENDERS / "22_main_board_domains_back.png")
    save(make_window(main, big, (0.25, -0.45, 0.85), up=(0, 1, 0), zoom=1.25,
                     title="Main board, front side, coloured by isolation domain", legend_entries=LEGEND),
         RENDERS / "23_main_board_domains_front.png")
    main.by_domain = False
    main.component_t = 1.0
    save(make_window(main, (1800, 1500), (0.55, -0.80, 0.45), up=(0, 0, 1), zoom=1.1, labels=15, guides=True,
                     title="Main board, taken apart, seen from the front: front-side parts lifted up"),
         RENDERS / "24_main_board_exploded_front.png")
    save(make_window(main, (1800, 1500), (0.55, -0.80, -0.45), up=(0, 0, 1), zoom=1.1, labels=15, guides=True,
                     title="Main board, taken apart, seen from below: back-side parts lowered"),
         RENDERS / "25_main_board_exploded_back.png")
    save(make_window(main, (1800, 1500), (0.0, -1.0, 0.0), up=(0, 0, 1), zoom=1.2, guides=True,
                     title="Main board, taken apart, edge view"), RENDERS / "26_main_board_exploded_edge.png")

    # ---- lower board ------------------------------------------------------------------------
    low = Scene(sc.items).only({"lower_board"})
    save(make_window(low, (1500, 1200), (0.3, -0.5, 0.85), up=(0, 1, 0), zoom=1.2, title="Lower board (keys, LEDs, buzzer, USB-C), front"),
         RENDERS / "27_lower_board_front.png")
    low.component_t = 1.0
    save(make_window(low, (1800, 1300), (0.55, -0.80, 0.30), up=(0, 0, 1), zoom=1.1, labels=14, guides=True,
                     title="Lower board, taken apart"), RENDERS / "28_lower_board_exploded.png")

    # ---- animation: assemble -> explode -> assemble -------------------------------------------
    if "--no-video" not in sys.argv:
        sc.t = 1.0
        frame_bounds = sc.bounds()          # fixed framing so the model does not jump around
        frames = Path(tempfile.mkdtemp(prefix="nsx1_frames_"))
        steps = 36
        for i in range(steps * 2):
            u = i / steps if i <= steps else (2 * steps - i) / steps
            sc.t = 0.5 - 0.5 * math.cos(math.pi * u)      # ease in and out
            az = math.radians(28 + 22 * math.sin(math.pi * (i / (2 * steps))))
            d = (math.cos(az) * 0.9, -math.sin(az) * 0.9 - 0.1, 0.42)
            save(make_window(sc, (900, 1000), d, up=(0, 0, 1), zoom=1.1, bounds=frame_bounds),
                 frames / f"f{i:03d}.png")
        if shutil.which("ffmpeg"):
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "24", "-i", str(frames / "f%03d.png"),
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", str(RENDERS / "assemble_explode.mp4")],
                           check=True)
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "24", "-i", str(frames / "f%03d.png"),
                            "-vf", "scale=560:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=bayer:bayer_scale=4",
                            "-loop", "0", str(RENDERS / "assemble_explode.gif")], check=True)
        shutil.rmtree(frames, ignore_errors=True)
    print("renders written to", RENDERS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
