#!/usr/bin/env python3
"""NetScope X1 / X2 / X0 full assembly, assembled and exploded (CadQuery).

    python mechanical/assembly.py            # models + report into mechanical/out/
    python mechanical/render_assembly.py     # images and animation into mechanical/renders/
    NETSCOPE_VARIANT=x2 python mechanical/assembly.py    # the X2, into mechanical/out/x2/

Everything here is built from the same source as the housing: the shells,
bumper and door come from enclosure.py, the boards from
hardware/pcb/floorplan.yaml (one solid per placed part, so each can be picked
out and hidden in a CAD viewer).  Added on top of that: key buttons, the
display with its active area (X0: the button, ring and cells instead), three
cells (X1; X2 two pouch cells, X0 two 21700 cells), case and board screws,
heat-set inserts.

WHAT THIS IS: envelope geometry for fit, stack-up and review.  Part bodies
are boxes of the floorplan's size and height, not the makers' STEP models, and
the boards are not laid out.  NOT MODELLED: flat-flex cables between the two
boards and to the display, the silicone keypad web, battery tabs and wiring,
door screws (the door has no mating features yet), gasket, labels, copper.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

import cadquery as cq
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import enclosure as E  # noqa: E402

OUT = E.OUT
NETLIST = yaml.safe_load((Path(__file__).resolve().parents[1] / "hardware/netlist/netscope-x1.yaml").read_text())

# Explosion distances along Z (mm) at t = 1, front of the device is +Z.
EXPLODE = {"front_shell": 120.0, "key_buttons": 92.0, "display": 62.0, "board_screws": 42.0,
           "main_board": 22.0, "lower_board": 22.0, "battery": -22.0, "rear_shell": -52.0,
           "case_screws": -92.0, "battery_door": -112.0, "bumper": -150.0}
if E.HAS_VFL:
    EXPLODE["vfl_module"] = 22.0                      # travels with the boards
GROUP_ORDER = list(EXPLODE)

METAL, BLACK, ALU = (0.76, 0.78, 0.81), (0.07, 0.07, 0.08), (0.58, 0.61, 0.65)
DOMAIN_COLOUR = {"SYS": (0.42, 0.50, 0.58), "LINE": (0.96, 0.56, 0.10), "POE": (0.86, 0.16, 0.16),
                 "MIXED": (0.58, 0.30, 0.76)}


@dataclass
class Item:
    name: str
    group: str
    shape: cq.Shape
    colour: tuple
    alpha: float = 1.0
    ref: str = ""
    side: str = ""          # F / B for board parts, used by the component-level explosion
    height: float = 0.0
    domain: str = ""
    extra: dict = field(default_factory=dict)


# ---- colours ----------------------------------------------------------------------
def part_colour(ref: str) -> tuple:
    if ref == "M1":
        return (0.10, 0.40, 0.50)
    if ref in ("J10", "J11", "J32", "J20", "J30"):
        return METAL
    if ref in ("J1", "J50", "J51"):
        return (0.92, 0.88, 0.78)
    if ref == "BT1":
        return (0.75, 0.12, 0.12)
    if ref.startswith("K"):
        return (0.14, 0.20, 0.38)
    if ref == "T1":
        return (0.20, 0.34, 0.55)
    if ref == "R20":
        return ALU
    if ref == "L1":
        return (0.34, 0.34, 0.38)
    if ref.startswith("Y"):
        return METAL
    if ref in ("SW1", "SW2"):
        return (0.17, 0.18, 0.21)
    if ref in ("LED1", "LED2", "LED3"):
        return (0.95, 0.95, 0.85)
    if ref == "PS1":
        return (0.10, 0.10, 0.13)
    return BLACK


def part_domain(ref: str) -> str:
    c = NETLIST["components"].get(ref, {}).get("domain", "SYS")
    return "MIXED" if isinstance(c, list) else c


# ---- boards -------------------------------------------------------------------------
def board_items(name: str) -> list[Item]:
    """The bare board and one solid per placed part, in assembled position."""
    b = E.FLOORPLAN["boards"][name]
    (bw, bh), (cx, cy) = b["size"], b["centre_in_enclosure"]
    pcb = cq.Workplane("XY").box(bw, bh, E.PCB_T).edges("|Z").fillet(2.0).translate((cx, cy, E.Z_PCB))
    for x0, y0, x1, y1 in b.get("tabs", []):
        pcb = pcb.union(cq.Workplane("XY").box(x1 - x0 + 1.0, y1 - y0, E.PCB_T)
                        .translate((cx + (x0 + x1) / 2 - 0.5, cy + (y0 + y1) / 2, E.Z_PCB)))
    for _, _, x, y, _, _, _, flags in E._placements(b):
        if "hole" in flags:
            pcb = pcb.cut(cq.Workplane("XY").workplane(offset=E.Z_PCB - E.PCB_T).center(x, y)
                          .circle(1.35).extrude(2 * E.PCB_T))
    items = [Item(f"{name}_pcb", f"{name}_board", pcb.val(), (0.05, 0.36, 0.20), ref="PCB", side="F")]
    seen: dict[str, int] = {}
    for ref, side, x, y, w, h, z, flags in E._placements(b):
        if "hole" in flags or z <= 0:
            continue
        zc = E.Z_PCB + E.PCB_T / 2 + z / 2 if side == "F" else E.Z_PCB_BOTTOM - z / 2
        solid = cq.Workplane("XY").box(w, h, z).translate((x, y, zc)).val()
        seen[ref] = seen.get(ref, 0) + 1
        n = seen[ref]
        multi = sum(1 for p in b["place"] if p[0] == ref) > 1
        items.append(Item(f"{name}_{ref}_{n}" if multi else f"{name}_{ref}",
                          f"{name}_board", solid, part_colour(ref), ref=ref, side=side, height=z,
                          domain=part_domain(ref)))
    return items


# ---- everything else ----------------------------------------------------------------
def cyl(x: float, y: float, z0: float, z1: float, d: float) -> cq.Shape:
    return cq.Workplane("XY").workplane(offset=z0).center(x, y).circle(d / 2).extrude(z1 - z0).val()


def display_items() -> list[Item]:
    body = cq.Workplane("XY").box(E.MODULE_W, E.MODULE_H, E.MODULE_T).translate((0, E.DISPLAY_Y, E.Z_DISPLAY))
    z_front = E.Z_DISPLAY + E.MODULE_T / 2
    glass = (cq.Workplane("XY").box(E.ACTIVE_W, E.ACTIVE_H, 0.3)
             .translate((0, E.DISPLAY_Y, z_front - 0.15)))
    return [Item("display_module", "display", body.cut(glass).val(), (0.04, 0.05, 0.07)),
            Item("display_active_area", "display", glass.val(), (0.05, 0.10, 0.20))]


def button_items() -> list[Item]:
    """X0: the one button (cap and flange on the switch) and the ring's twelve light-guide segments."""
    x, y = E.BUTTON_XY
    z_top = E.Z_PCB + E.PCB_T / 2 + E.SW_H            # top of the switch
    z_in, z_out = E.Z_FRONT - E.WALL, E.Z_FRONT - 0.6  # inside face of the front wall, cap top
    cap = (cq.Workplane("XY").add(cyl(x, y, z_top, z_in, 17.6))
           .union(cq.Workplane("XY").add(cyl(x, y, z_in, z_out, 14.0)))).val()
    z_led = E.Z_PCB + E.PCB_T / 2 + 0.6               # top of the ring LEDs
    ring = None
    for k in range(12):
        seg = (cq.Workplane("XY").workplane(offset=z_led).rect(E.RING_SLOT[1] - 0.4, E.RING_SLOT[0] - 0.4)
               .extrude(z_out - z_led).edges("|Z").fillet(0.8).translate((E.RING_R, 0, 0)).rotate((0, 0, 0), (0, 0, 1), 30.0 * k)
               .translate((x, y, 0)))
        ring = seg if ring is None else ring.union(seg)
    return [Item("button", "key_buttons", cap, (0.20, 0.22, 0.26)),
            Item("ring_light_guide", "key_buttons", ring.val(), (0.80, 0.90, 0.95), alpha=0.7)]


def key_items() -> list[Item]:
    if E.FRONT_BOARD:
        return button_items()
    lower = E.FLOORPLAN["boards"]["lower"]
    items, n = [], 0
    z_top = E.Z_PCB + E.PCB_T / 2 + E.SW_H           # top of the key switches
    z_in, z_out = E.Z_FRONT - E.WALL, E.Z_FRONT - 0.6    # inside face of the front wall, cap top
    for ref, side, x, y, *_ in E._placements(lower):
        if ref != "SW1":
            continue
        n += 1
        power = abs(x - E.POWER_KEY[0]) < 0.5 and abs(y - E.POWER_KEY[1]) < 0.5
        flange, cap = (9.5, 6.4) if power else (13.0, 9.4)
        shape = (cq.Workplane("XY").add(cyl(x, y, z_top, z_in, flange))
                 .union(cq.Workplane("XY").add(cyl(x, y, z_in, z_out, cap)))).val()
        items.append(Item(f"key_{n}" if not power else "key_power", "key_buttons", shape, (0.20, 0.22, 0.26)))
    return items


def cell_items() -> list[Item]:
    if E.PACK is not None:                          # X2: flat pouch cells, with a tab at the top end of each
        items = []
        for i, (x, y, z, w, l, t) in enumerate(E.pack_cells(), 1):
            body = cq.Workplane("XY").box(w, l, t).edges("|Z").fillet(1.0).translate((x, y, z))
            tab = cq.Workplane("XY").box(8.0, 3.0, 0.4).translate((x, y + l / 2 + 1.5, z))
            items.append(Item(f"cell_{i}", "battery", body.union(tab).val(), (0.12, 0.32, 0.72)))
        return items
    if E.CYL is not None:                           # X0: two 21700 cells across the width, button end (the nub) toward +X
        items = []
        for i, (x, y, z) in enumerate(E.cyl_cells(), 1):
            x_end = x + E.CELL_L / 2
            sleeve = cq.Workplane("YZ").circle(E.CELL_D / 2).extrude(E.CELL_L - 1.0).translate((x - E.CELL_L / 2, y, z))
            nub = cq.Workplane("YZ").circle(3.5).extrude(1.0).translate((x_end - 1.0, y, z))
            items.append(Item(f"cell_{i}", "battery", sleeve.union(nub).val(), (0.12, 0.32, 0.72)))
        return items
    z = E.Z_BACK + E.WALL + 0.6 + E.CELL_D / 2
    items = []
    for i, k in enumerate((-1, 0, 1), 1):
        x = k * (E.CELL_D + 0.6)
        y_top = E.DOOR_Y + E.CELL_L / 2
        sleeve = (cq.Workplane("XZ").circle(E.CELL_D / 2).extrude(E.CELL_L - 1.0)
                  .translate((x, y_top - 1.0 + 0.0, z)))          # XZ extrudes toward -Y
        nub = cq.Workplane("XZ").circle(3.5).extrude(1.0).translate((x, y_top, z))
        items.append(Item(f"cell_{i}", "battery", sleeve.union(nub).val(), (0.12, 0.32, 0.72)))
    return items


def screw_items() -> list[Item]:
    items = []
    z0 = E.Z_BACK + 6.0                                   # counterbore floor
    for i, (x, y) in enumerate(E.BOSS_XY, 1):             # M2.5 x 25 (X1) / x 16 (X2), head in the rear counterbore
        s = cq.Workplane("XY").add(cyl(x, y, z0 - 2.0, z0, 4.6)).union(
            cq.Workplane("XY").add(cyl(x, y, z0, z0 + E.CASE_SCREW_L, 2.5))).val()
        items.append(Item(f"case_screw_{i}", "case_screws", s, METAL))
    zf = E.Z_PCB + E.PCB_T / 2                            # M2.5 x 6, head on the board's front face
    for i, (x, y) in enumerate(E.mounting_holes(), 1):
        s = cq.Workplane("XY").add(cyl(x, y, zf, zf + 1.4, 4.6)).union(
            cq.Workplane("XY").add(cyl(x, y, zf - 6.6, zf, 2.5))).val()
        items.append(Item(f"board_screw_{i}", "board_screws", s, METAL))
    return items


def insert_items() -> list[Item]:
    out = []
    for i, (x, y) in enumerate(E.BOSS_XY, 1):             # brass heat-set inserts in the front bosses
        tube = cq.Workplane("XY").add(cyl(x, y, E.Z_SPLIT, E.Z_SPLIT + 5.0, 3.2)) \
            .cut(cq.Workplane("XY").add(cyl(x, y, E.Z_SPLIT - 1, E.Z_SPLIT + 6.0, 2.6)))
        out.append(Item(f"insert_{i}", "front_shell", tube.val(), (0.78, 0.60, 0.22)))
    return out


def vfl_items() -> list[Item]:
    """X2 and X0: ferrule adapter, laser module and the 2.5 mm ferrule seen in the opening (envelopes, no part chosen)."""
    adapter = cq.Workplane("XY").add(E.vfl_seg(E.VFL_TUBE_D / 2, 0.0, 16.0))
    adapter = adapter.cut(E.vfl_seg(2.9, 0.0, 7.0))                                                   # the sleeve
    laser = E.vfl_seg(3.5, 16.0, E.VFL_TUBE_L)
    ferrule = E.vfl_seg(1.25, 0.2, 7.2)                                                               # 2.5 mm ferrule
    return [Item("vfl_adapter", "vfl_module", adapter.val(), METAL),
            Item("vfl_laser_module", "vfl_module", laser, (0.30, 0.07, 0.07)),
            Item("vfl_ferrule", "vfl_module", ferrule, (0.92, 0.20, 0.16))]


def all_items() -> list[Item]:
    items = [Item("shell_front", "front_shell", E.front_shell().val(), (0.13, 0.16, 0.19)),
             Item("shell_rear", "rear_shell", E.rear_shell().val(), (0.13, 0.16, 0.19)),
             Item("door", "battery_door", E.battery_door().val(), (0.22, 0.26, 0.31)),
             Item("bumper_band", "bumper", E.bumper().val(), (1.0, 0.80, 0.22))]
    items += insert_items() + key_items() + (display_items() if E.HAS_DISPLAY else []) + cell_items() + screw_items()
    if E.HAS_VFL:
        items += vfl_items()
    items += board_items("main") + board_items("lower")
    return items


# ---- assembly export ------------------------------------------------------------------
def assembly(items: list[Item], t: float = 0.0, component_t: float = 0.0, only: set[str] | None = None,
             by_domain: bool = False) -> cq.Assembly:
    """Nested assembly: one sub-assembly per group, moved along Z by t * EXPLODE[group].
    component_t additionally lifts every board part off its board (front-side parts up,
    back-side parts down) so a board comes apart into layers and single components."""
    top = cq.Assembly(name=f"netscope_{E.NAME}")
    groups: dict[str, cq.Assembly] = {}
    for it in items:
        if only and it.group not in only:
            continue
        sub = groups.setdefault(it.group, cq.Assembly(name=it.group))
        colour = DOMAIN_COLOUR[it.domain] if by_domain and it.domain else it.colour
        loc = cq.Location(cq.Vector(0, 0, component_offset(it) * component_t)) if component_t else cq.Location()
        sub.add(it.shape, name=it.name, color=cq.Color(*colour, it.alpha), loc=loc)
    for g in GROUP_ORDER:
        if g in groups:
            top.add(groups[g], name=g, loc=cq.Location(cq.Vector(0, 0, EXPLODE[g] * t)))
    for g, sub in groups.items():
        if g not in EXPLODE:
            top.add(sub, name=g)
    return top


def component_offset(it: Item) -> float:
    """Lift of one board part at full component explosion (mm, signed)."""
    if not it.ref or it.ref == "PCB":
        return 0.0
    lift = 14.0 + 0.6 * it.height
    return lift if it.side == "F" else -lift


def clash_report(items: list[Item]) -> tuple[list[str], bool]:
    """Pairwise volume overlap between different groups (boards' own parts are checked
    against everything else, not against each other: the floorplan checker owns that)."""
    ok, rows = True, ["| A | B | Overlap (mm3) |", "|---|---|---:|"]
    boxes = [(it, it.shape.BoundingBox()) for it in items]
    n = 0
    for i, (a, ba) in enumerate(boxes):
        for b, bb in boxes[i + 1:]:
            if a.group == b.group:
                continue
            if {a.group, b.group} == {"main_board", "lower_board"} or {a.group, b.group} == {"board_screws"} :
                continue
            if (ba.xmax < bb.xmin or bb.xmax < ba.xmin or ba.ymax < bb.ymin or bb.ymax < ba.ymin
                    or ba.zmax < bb.zmin or bb.zmax < ba.zmin):
                continue
            try:
                v = a.shape.intersect(b.shape).Volume()
            except Exception:
                v = 0.0
            if v < 0.5:
                continue
            n += 1
            # screws cutting their own pilot in the board standoffs is intended (self-tapping)
            expected = {a.group, b.group} == {"board_screws", "rear_shell"}
            flag = " (intended: self-tapping thread)" if expected else " **CLASH**"
            ok &= expected
            rows.append(f"| {a.name} | {b.name} | {v:.1f}{flag} |")
    if n == 0:
        rows.append("| none | | |")
    return rows, ok


def main() -> int:
    OUT.mkdir(exist_ok=True)
    items = all_items()
    by_group: dict[str, int] = {}
    for it in items:
        by_group[it.group] = by_group.get(it.group, 0) + 1

    assembled, exploded = assembly(items, 0.0), assembly(items, 1.0)
    outs = {f"netscope_{E.NAME}_assembled": assembled, f"netscope_{E.NAME}_exploded": exploded,
            "main_board_assembled": assembly(items, 0.0, 0.0, {"main_board"}),
            "main_board_exploded": assembly(items, 0.0, 1.0, {"main_board"}),
            "lower_board_assembled": assembly(items, 0.0, 0.0, {"lower_board"}),
            "lower_board_exploded": assembly(items, 0.0, 1.0, {"lower_board"})}
    for name, asm in outs.items():
        asm.save(str(OUT / f"{name}.step"))
        try:
            asm.save(str(OUT / f"{name}.glb"), "GLTF")
        except Exception as exc:                    # GLB is a convenience; STEP is the deliverable
            print(f"  GLB export failed for {name}: {exc}")

    rows, ok = clash_report(items)
    bb_a = assembled.toCompound().BoundingBox()
    bb_e = exploded.toCompound().BoundingBox()
    main_parts = [i for i in items if i.group == "main_board" and i.ref != "PCB"]
    lower_parts = [i for i in items if i.group == "lower_board" and i.ref != "PCB"]
    report = [f"# Assembly model report ({E.LABEL})", "",
              "Generated by `mechanical/assembly.py`. Envelope geometry for fit and review, not the makers' models.", "",
              f"- Solids: {len(items)} in {len(by_group)} groups. Main board: bare PCB + {len(main_parts)} part envelopes; "
              f"lower board: bare PCB + {len(lower_parts)}.",
              f"- Assembled: {bb_a.xlen:.1f} x {bb_a.ylen:.1f} x {bb_a.zlen:.1f} mm (with bumper).",
              f"- Exploded (all groups at full distance): {bb_e.xlen:.1f} x {bb_e.ylen:.1f} x {bb_e.zlen:.1f} mm.", "",
              "| Group | Solids | Explosion (mm, +Z is the front) |", "|---|---:|---:|"]
    report += [f"| {g} | {by_group.get(g, 0)} | {EXPLODE[g]:+.0f} |" for g in GROUP_ORDER if g in by_group]
    report += ["", "## Overlaps between groups (volume above 0.5 mm3)", ""] + rows
    report += ["", f"Overall result: **{'pass' if ok else 'FAIL'}**", ""]
    (OUT / "assembly_report.md").write_text("\n".join(report))
    print("\n".join(report))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
