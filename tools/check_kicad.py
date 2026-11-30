#!/usr/bin/env python3
"""Check the generated KiCad project with KiCad itself (needs kicad-cli 9).

    python tools/check_kicad.py [--pdf OUT.pdf]

1. Electrical rule check on the whole hierarchy; any violation fails.
2. Block sheets: KiCad's exported netlist is compared with
   hardware/netlist/netscope-x1.yaml: same parts, values, nets and pins.
   Captured sheets (tools/main_sheets.py): every part's pin-level nets must
   still implement the block nets listed for it; MCU pin functions must exist
   in the library symbol's alternate-function list; power and relay controls
   need hold-off resistors; the cable pin tables must match the lower board.
3. Net classes: each sheet is loaded on its own and every net must carry the
   class of its domain (kicad-cli reports "Default" for nets on sub-sheets
   when it exports a hierarchy, so the hierarchy export cannot show this).
4. If the board file exists: design rule check of the outline, holes and the
   footprints of captured sheets.  The board is not routed, so open
   connections are counted, not failed.  Footprint/schematic parity is NOT
   checked: block symbols have no footprints yet.
5. Isolation rule probe (needs KiCad's `pcbnew` module under /usr/bin/python3):
   a scratch board with one track pair per domain pair 1 mm apart, plus two
   same-domain tracks 0.4 mm apart.  Each cross-domain pair must be flagged
   by its rule and the same-domain pair must not.  This is needed because
   kicad-cli silently ignores a rules file it cannot parse.

Passing means the KiCad files say what the YAML netlist says.  It does not
mean the design is electrically correct: pins are function names, and ERC
only sees the pin types the generator assigned (one driver per power net).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from kicad_lib import children as kids, load_symbol, unq  # noqa: E402
from main_sheets import (CAPTURED, CM5_PINS, EXTRA_OK, GROUPS, K_PAIRS, LOWER_BOARD_PARTS, REALISED_BY,  # noqa: E402
                         TO_CONFIRM, WE_LAN, HELD_OFF, M1_NETS, MCU, NO_FOOTPRINT, OPEN_VALUES, REFINES, U40_PINS, cable_table)
from gen_lower import J50 as LOWER_J50, J51 as LOWER_J51  # noqa: E402

NETLIST = ROOT / "hardware/netlist/netscope-x1.yaml"
PRJ = ROOT / "hardware/kicad/netscope-x1"
NAME = "netscope-x1"


def cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["kicad-cli", *args], capture_output=True, text=True)


def parse_sexpr(text: str):
    """Minimal S-expression reader: nested lists of strings."""
    stack, cur, i, n = [], [], 0, len(text)
    while i < n:
        c = text[i]
        if c == "(":
            stack.append(cur)
            cur = []
        elif c == ")":
            done, cur = cur, stack.pop()
            cur.append(done)
        elif c == '"':
            j, buf = i + 1, []
            while text[j] != '"':
                if text[j] == "\\":
                    j += 1
                buf.append(text[j])
                j += 1
            cur.append("".join(buf))
            i = j
        elif not c.isspace():
            j = i
            while j < n and not text[j].isspace() and text[j] not in "()":
                j += 1
            cur.append(text[i:j])
            i = j - 1
        i += 1
    return cur[0]


def find(node, key):
    return [c for c in node[1:] if isinstance(c, list) and c and c[0] == key]


def attr(node, key):
    hit = find(node, key)
    return hit[0][1] if hit and len(hit[0]) > 1 else ""


def footprints_and_values(sch: Path, out: Path):
    """{ref: (footprint, value)} for every part in the schematic."""
    cli("sch", "export", "netlist", "--format", "kicadsexpr", "-o", str(out), str(sch))
    tree = parse_sexpr(out.read_text())
    return {attr(c, "ref"): (attr(c, "footprint"), attr(c, "value")) for c in find(find(tree, "components")[0], "comp")}


def export_netlist(sch: Path, out: Path):
    r = cli("sch", "export", "netlist", "--format", "kicadsexpr", "-o", str(out), str(sch))
    if r.returncode or not out.exists():
        raise SystemExit(f"netlist export failed for {sch.name}:\n{r.stdout}{r.stderr}")
    tree = parse_sexpr(out.read_text())
    comps = {attr(c, "ref"): attr(c, "value") for c in find(find(tree, "components")[0], "comp")}
    nets = {}
    for net in find(find(tree, "nets")[0], "net"):
        nets[attr(net, "name")] = (attr(net, "class"),
                                   {f"{attr(n, 'ref')}.{attr(n, 'pinfunction')}" for n in find(net, "node")},
                                   {(attr(n, "ref"), attr(n, "pin")) for n in find(net, "node")})
    return comps, nets


def main() -> int:
    if not shutil.which("kicad-cli"):
        print("kicad-cli not found: install KiCad 9 to run this check")
        return 2
    version = cli("version").stdout.strip()
    design = yaml.safe_load(NETLIST.read_text())
    root = PRJ / f"{NAME}.kicad_sch"
    problems: list[str] = []
    tmp = Path(tempfile.mkdtemp(prefix="nsx-kicad-"))

    # 1. ERC
    erc_out = tmp / "erc.json"
    r = cli("sch", "erc", "--format", "json", "--severity-all", "-o", str(erc_out), str(root))
    if not erc_out.exists():
        raise SystemExit(f"ERC did not run:\n{r.stdout}{r.stderr}")
    erc = json.loads(erc_out.read_text())
    violations = [(s["path"], v) for s in erc["sheets"] for v in s["violations"]]
    # A sheet captured for real talks to block sheets through nets that only exist at pin level on one
    # side and as a bundle on the other.  Until both sides are captured, such a label has no partner:
    # those, and only those, are accepted and listed as open interfaces.
    real_refs_yaml = {r for t in CAPTURED for r in design["sheets"][t]}
    explainable = set(REFINES) | {n["name"] for n in design["nets"]
                                  if any(node.split(".")[0] in real_refs_yaml for node in n["nodes"])}
    open_ends = set()
    for path, v in violations:
        items = "; ".join(i["description"] for i in v["items"])
        label = items.split("'")[1] if v["type"] == "global_label_dangling" and "'" in items else None
        if label in explainable:
            open_ends.add(label)
        else:
            problems.append(f"ERC {v['severity']} on {path}: {v['description']} [{items}]")
    print(f"ERC: {len(erc['sheets'])} sheets, {len(violations) - len(open_ends)} violations; "
          f"{len(open_ends)} nets end at a sheet that is not captured yet")

    # 2. netlist comparison
    comps, nets = export_netlist(root, tmp / "root.net")
    block_refs = {r for t, refs in design["sheets"].items() if t not in CAPTURED for r in refs}
    want_comps = {ref: c["part"] for ref, c in design["components"].items() if ref in block_refs}
    want_nets = {n["name"]: {x for x in n["nodes"] if x.split(".")[0] in block_refs} for n in design["nets"]}
    want_nets = {k: v for k, v in want_nets.items() if v}
    real = {ref: value for ref, value in comps.items() if ref not in block_refs}
    real_nets = {name: {(r, p) for r, p in v[2] if r in real} for name, v in nets.items()}
    real_nets = {k: v for k, v in real_nets.items() if v}
    comps = {ref: value for ref, value in comps.items() if ref in block_refs}
    nets = {name: (v[0], {x for x in v[1] if x.split(".")[0] in block_refs}) for name, v in nets.items()}
    nets = {k: v for k, v in nets.items() if v[1]}
    for ref in sorted(set(want_comps) - set(comps)):
        problems.append(f"part {ref} is in the YAML netlist but not in KiCad")
    for ref in sorted(set(comps) - set(want_comps)):
        problems.append(f"part {ref} is in KiCad but not in the YAML netlist")
    for ref in sorted(set(comps) & set(want_comps)):
        if comps[ref] != want_comps[ref]:
            problems.append(f"{ref}: value {comps[ref]!r} in KiCad, {want_comps[ref]!r} in YAML")
    for name in sorted(set(want_nets) - set(nets)):
        problems.append(f"net {name} is in the YAML netlist but not in KiCad")
    for name in sorted(set(nets) - set(want_nets)):
        problems.append(f"net {name} is in KiCad but not in the YAML netlist")
    for name in sorted(set(nets) & set(want_nets)):
        got, want = nets[name][1], want_nets[name]
        if got != want:
            problems.append(f"net {name}: only in KiCad {sorted(got - want)}, only in YAML {sorted(want - got)}")
    nodes = sum(len(v[1]) for v in nets.values())
    print(f"block sheets: {len(comps)} parts, {len(nets)} nets, {nodes} pins in KiCad; "
          f"{len(want_comps)} parts, {len(want_nets)} nets, {sum(map(len, want_nets.values()))} pins in YAML")

    # 2b. captured sheets: do the pin-level nets still implement the block netlist?
    net_of = {node: name for name, nodes_ in real_nets.items() for node in nodes_}
    for name in sorted(real_nets):
        if name not in REFINES and not name.startswith(("unconnected-", "Net-(")) and name not in want_nets \
                and name not in {n["name"] for n in design["nets"]}:
            problems.append(f"pin-level net {name} has no entry in REFINES (tools/main_sheets.py)")
    block_of = {}
    for n in design["nets"]:
        for node in n["nodes"]:
            block_of.setdefault(node.split(".")[0], set()).add(n["name"])
    def refined(parts) -> set:
        got = set()
        for (r, _pin), name in net_of.items():
            if r in parts:
                got |= set(REFINES.get(name, (name,) if name in {n["name"] for n in design["nets"]} else ()))
        return got
    for ref in sorted(real_refs_yaml):                 # a block part may not silently disappear from a captured sheet
        if ref not in real and ref not in GROUPS and ref not in LOWER_BOARD_PARTS:
            problems.append(f"{ref}: on a captured sheet in the YAML netlist, but no such part (and no GROUPS entry) there")
    for ref in sorted(GROUPS):
        for member in GROUPS[ref]:
            if member not in real:
                problems.append(f"{ref}: GROUPS lists {member}, which is not on a captured sheet")
    for ref in sorted({r for r in real if r in design["components"]} | set(GROUPS)):
        got = refined(set(GROUPS.get(ref, (ref,))))
        need = block_of.get(ref, set())
        for missing in sorted(need - got):
            by = REALISED_BY.get((ref, missing))
            if by and missing in refined({by}):
                continue                               # the block pin is built from another part, which does touch the net
            problems.append(f"{ref}: block net {missing} is not implemented on the captured sheet")
        for extra in sorted(got - need - set(EXTRA_OK.get(ref, {}))):
            problems.append(f"{ref}: captured sheet connects it to {extra}, which the block netlist does not")
    for (ref, net), by in sorted(REALISED_BY.items()):
        if net not in block_of.get(ref, set()) or by not in real:
            problems.append(f"REALISED_BY ({ref}, {net}) -> {by}: not a block net of {ref}, or {by} is not on a captured sheet")
    # pin functions against the library symbol's alternate-function list
    sym = load_symbol(*MCU.split(":"))
    alts = {}
    for unit in kids(sym, "symbol"):
        for pin in kids(unit, "pin"):
            alts.setdefault(unq(kids(pin, "name")[0][1]), set()).update(unq(a[1]) for a in kids(pin, "alternate"))
    for pin, (net, function) in U40_PINS.items():
        if function and function not in alts.get(pin, set()):
            problems.append(f"U40 {pin}: {function} (for {net}) is not a function of that pin in the library symbol")
    # module pins: a net named ..._P / ..._N must sit on the module pin of the same polarity, and
    # the two halves of a pair must come from the same module signal
    def polarity(name):
        return "P" if name.endswith(("_P", "-DP", "_DP")) else "N" if name.endswith(("_N", "-DM", "_DM", "_DN")) else ""
    stem = lambda name: name[:-1] if name.endswith(("DP", "DM", "DN")) else name[:-2]      # noqa: E731
    pair_source = {}
    for i, pin_name in enumerate(CM5_PINS, 1):
        net = M1_NETS.get(pin_name)
        if not net or net_of.get(("M1", str(i))) != net:
            if net and pin_name not in ("5V", "GND", "CM5_3V3"):
                problems.append(f"M1 pin {i} ({pin_name}): {net_of.get(('M1', str(i)))} in KiCad, {net} planned")
            continue
        if polarity(net) != polarity(pin_name):
            problems.append(f"M1 pin {i}: net {net} is on module signal {pin_name}, polarity differs")
        if polarity(net):
            pair_source.setdefault(stem(net), set()).add(stem(pin_name))
    for net_stem, sources in pair_source.items():
        if len(sources) != 1:
            problems.append(f"pair {net_stem}: its two halves come from different module signals {sorted(sources)}")
    # hold-off resistors, and the two cable pin tables
    value_of = real
    for net in HELD_OFF:
        rs = [r for r, _ in real_nets.get(net, ()) if r.startswith("R")]
        if not any(net_of.get((r, p)) == "GND" for r in rs for p in ("1", "2")) or any(value_of[r] != "100k" for r in rs):
            problems.append(f"{net}: no 100k hold-off resistor to ground")
    for ref, lower in (("J50", LOWER_J50), ("J51", LOWER_J51)):
        for i, want in enumerate(cable_table(lower), 1):
            got = net_of.get((ref, str(i)), "")
            if (want is None and not got.startswith("unconnected-")) or (want is not None and got != want):
                problems.append(f"{ref} pin {i}: {got or 'nothing'} on the main board, {want} expected from the lower board")
    # Port A: the relay rest position and the transformer windings are wired the way the block netlist names them.  Net
    # membership alone would not notice two swapped contacts of one relay, and the rest position is the fail-safe.
    wname = {num: name for num, name, _, _ in WE_LAN}
    for k, (a, b) in K_PAIRS.items():
        for pin, net in {"3": f"A_L{a}", "6": f"A_L{b}", "2": f"A_M{a}", "7": f"A_M{b}", "4": f"A_T{a}", "5": f"A_T{b}"}.items():
            if net_of.get((k, pin)) != net:
                problems.append(f"{k} pin {pin}: {net_of.get((k, pin))} in KiCad, {net} expected "
                                f"(pins 2 and 7 are closed at rest and must go to T1, pins 4 and 5 to PROT1)")
    for i in range(1, 9):
        if net_of.get(("J10", str(i))) != f"A_L{i}":
            problems.append(f"J10 pin {i}: {net_of.get(('J10', str(i)))} in KiCad, A_L{i} expected")
    for n, (a, b) in enumerate(K_PAIRS.values(), 1):
        pair = "ABCD"[n - 1]
        want = {f"D{n}+": f"A_MDI_{pair}_P", f"D{n}-": f"A_MDI_{pair}_N", f"CD{n}": f"A_CT_PHY_{pair}",
                f"X{n}+": f"A_M{a}", f"X{n}-": f"A_M{b}", f"CX{n}": f"CT_{pair}"}
        for pin, name in wname.items():
            if name in want and net_of.get(("T1", pin)) != want[name]:
                problems.append(f"T1 pin {pin} ({name}): {net_of.get(('T1', pin))} in KiCad, {want[name]} expected")
    # every real part has a footprint and a value, except the ones openly listed as undecided
    fv = footprints_and_values(root, tmp / "fv.net")
    no_fp = {r for r in real if not fv[r][0]}
    tbd = {r for r in real if fv[r][1].strip().upper() == "TBD"}
    for r in sorted(no_fp ^ set(NO_FOOTPRINT)):
        problems.append(f"{r}: footprint missing in the schematic and NO_FOOTPRINT in tools/main_sheets.py disagree")
    for r in sorted(tbd ^ set(OPEN_VALUES)):
        problems.append(f"{r}: value TBD in the schematic and OPEN_VALUES in tools/main_sheets.py disagree")
    for r in sorted(TO_CONFIRM):
        if r not in real or not fv[r][0]:
            problems.append(f"{r}: listed in TO_CONFIRM but has no footprint on a captured sheet")
    print(f"open items on captured sheets: {len(no_fp)} parts without a footprint ({', '.join(sorted(no_fp))}), "
          f"{len(TO_CONFIRM)} footprints or pin tables to confirm against the maker's drawing "
          f"({', '.join(sorted(TO_CONFIRM))}), {len(tbd)} values not chosen ({', '.join(sorted(tbd))})")
    checked = sum(1 for v in U40_PINS.values() if v[1])
    print(f"module pins: {sum(1 for n in CM5_PINS if n in M1_NETS)} of 200 connected as planned, {len(pair_source)} "
          f"differential pairs checked for polarity")
    print(f"captured sheets: {len(real)} parts, {len(real_nets)} nets; refinement of the block netlist, {checked} pin "
          f"functions, {len(HELD_OFF)} hold-off resistors and both cable pin tables checked")

    # 3. net classes, one sheet at a time
    domain = {n["name"]: n["domain"] for n in design["nets"]}
    for real_net, block in REFINES.items():
        domain.setdefault(real_net, domain[block[0]] if block else "SYS")
    checked = 0
    for sheet in sorted(PRJ.glob("*.kicad_sch")):
        if sheet == root:
            continue
        flat = tmp / sheet.stem
        flat.mkdir()
        shutil.copy(sheet, flat / "flat.kicad_sch")
        shutil.copy(PRJ / f"{NAME}.kicad_pro", flat / "flat.kicad_pro")
        shutil.copy(PRJ / f"{NAME}.kicad_sym", flat)
        shutil.copy(PRJ / "sym-lib-table", flat)
        _, flat_nets = export_netlist(flat / "flat.kicad_sch", flat / "flat.net")
        for name, (cls, *_rest) in flat_nets.items():
            if name.startswith(("unconnected-", "Net-(")):
                continue
            checked += 1
            if cls != domain.get(name):
                problems.append(f"net {name} on {sheet.name}: class {cls!r}, domain {domain.get(name)!r}")
    print(f"net classes: {checked} net-on-sheet assignments checked against domains")

    # 4. board
    pcb = PRJ / f"{NAME}.kicad_pcb"
    if pcb.exists():
        drc_out = tmp / "drc.json"
        r = cli("pcb", "drc", "--format", "json", "--severity-all", "-o", str(drc_out), str(pcb))
        if not drc_out.exists():
            raise SystemExit(f"DRC did not run:\n{r.stdout}{r.stderr}")
        if "rror" in r.stderr:
            problems.append(f"DRC reported: {r.stderr.strip()}")
        drc = json.loads(drc_out.read_text())
        accepted = cosmetic = 0
        for v in drc.get("violations", []):
            items = "; ".join(i["description"] for i in v["items"])
            # the cable connectors' open actuators overhang the bottom edge by design
            if v["type"] == "silk_edge_clearance" and ("of J50 " in items or "of J51 " in items):
                accepted += 1
                continue
            if v["type"].startswith("silk_") and v["severity"] == "warning":
                cosmetic += 1                              # placement is not final on an unrouted board
                continue
            problems.append(f"DRC {v['severity']}: {v['description']} [{items}]")
        open_links = len(drc.get("unconnected_items", []))
        board_tree = parse_sexpr(pcb.read_text())
        if find(board_tree, "segment") or find(board_tree, "via"):
            problems.append("the main board file contains tracks; this checker assumes it is still unrouted")
        print(f"DRC: {len(drc.get('violations', [])) - accepted - cosmetic} violations ({accepted} accepted: cable connectors "
              f"overhang the edge; {cosmetic} silkscreen warnings left for layout); board is NOT ROUTED: {open_links} "
              f"connections open, footprints only for captured sheets")
    else:
        print("DRC: no board file, skipped")

    # 5. isolation rules really fire
    by_domain: dict[str, list[str]] = {}
    for n in design["nets"]:
        by_domain.setdefault(n["domain"], []).append(n["name"])
    pairs = [("LINE", "SYS"), ("POE", "SYS"), ("LINE", "POE")]
    tracks, y = [], 100.0
    for a, b in pairs:                                   # 0.2 mm tracks, 1.0 mm apart
        tracks += [(by_domain[a][0], y), (by_domain[b][1], y + 1.2)]
        y += 20
    tracks += [(by_domain["LINE"][2], y), (by_domain["LINE"][3], y + 0.6)]   # same domain, 0.4 mm
    probe = tmp / "probe"
    probe.mkdir()
    shutil.copy(PRJ / f"{NAME}.kicad_pro", probe / "probe.kicad_pro")
    shutil.copy(PRJ / f"{NAME}.kicad_dru", probe / "probe.kicad_dru")
    # Two-pad footprints with a LINE pad and a SYS pad 1.0 mm apart: inside a declared barrier part
    # (exempt, the part's own rating applies) and inside an ordinary part (must be flagged).
    barrier = sorted(design.get("barriers", {}))[0]
    parts = [(barrier, by_domain["LINE"][4], by_domain["SYS"][4], y + 20), ("X99", by_domain["LINE"][5], by_domain["SYS"][5], y + 40)]
    script = (
        "import pcbnew, json, sys\n"
        "b = pcbnew.BOARD()\n"
        "nets = {}\n"
        "def net(name):\n"
        "    if name not in nets:\n"
        "        nets[name] = pcbnew.NETINFO_ITEM(b, name); b.Add(nets[name])\n"
        "    return nets[name]\n"
        "for name, y in json.loads(sys.argv[1]):\n"
        "    t = pcbnew.PCB_TRACK(b)\n"
        "    t.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(100), pcbnew.FromMM(y)))\n"
        "    t.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(120), pcbnew.FromMM(y)))\n"
        "    t.SetWidth(pcbnew.FromMM(0.2)); t.SetLayer(pcbnew.F_Cu); t.SetNet(net(name)); b.Add(t)\n"
        "for ref, a, c, y in json.loads(sys.argv[3]):\n"
        "    f = pcbnew.FOOTPRINT(b); f.SetReference(ref); b.Add(f)\n"
        "    for i, (name, x) in enumerate(((a, 100.0), (c, 101.5))):\n"
        "        p = pcbnew.PAD(f); p.SetNumber(str(i + 1)); p.SetAttribute(pcbnew.PAD_ATTRIB_SMD)\n"
        "        p.SetShape(pcbnew.PAD_SHAPE_RECT); p.SetSize(pcbnew.VECTOR2I(pcbnew.FromMM(0.5), pcbnew.FromMM(0.5)))\n"
        "        p.SetLayerSet(pcbnew.PAD.SMDMask()); f.Add(p)\n"
        "        p.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))); p.SetNet(net(name))\n"
        "pcbnew.SaveBoard(sys.argv[2], b)\n")
    made = subprocess.run(["/usr/bin/python3", "-c", script, json.dumps(tracks), str(probe / "scratch.kicad_pcb"),
                           json.dumps(parts)], capture_output=True, text=True)
    has_pcbnew = subprocess.run(["/usr/bin/python3", "-c", "import pcbnew"], capture_output=True).returncode == 0
    if not has_pcbnew:
        print("isolation rules: SKIPPED, KiCad's pcbnew Python module is not available")
    elif made.returncode or not (probe / "scratch.kicad_pcb").exists():
        problems.append(f"isolation probe board could not be made: {made.stderr.strip()[-400:]}")
    else:
        shutil.copy(probe / "scratch.kicad_pcb", probe / "probe.kicad_pcb")
        cli("pcb", "drc", "--format", "json", "--severity-all", "-o", str(probe / "drc.json"),
            str(probe / "probe.kicad_pcb"))
        found = [v for v in json.loads((probe / "drc.json").read_text())["violations"] if v["type"] == "clearance"]
        hits = [v["description"] for v in found]
        where = ["; ".join(i["description"] for i in v["items"]) for v in found]
        on_parts = {ref: sum(f"of {ref}" in w for w in where) for ref, *_ in parts}
        for a, b in pairs:
            if sum(f"isolation_{a}_{b}" in h for h in hits) != 2 if (a, b) == ("LINE", "SYS") else \
                    sum(f"isolation_{a}_{b}" in h for h in hits) != 1:
                problems.append(f"isolation rule {a}-{b} did not flag what it should (rules file not applied?)")
        if on_parts[barrier] or on_parts["X99"] != 1 or len(hits) != len(pairs) + 1:
            problems.append(f"isolation probe: barrier part {barrier} flagged {on_parts[barrier]} time(s) (want 0), "
                            f"ordinary part flagged {on_parts['X99']} (want 1), {len(hits)} violations in all: {hits}")
        print(f"isolation rules: {len(hits) - 1} of {len(pairs)} cross-domain track pairs flagged at 1.0 mm, same-domain "
              f"pair at 0.4 mm not; a LINE/SYS pad pair 1.0 mm apart flagged in an ordinary part, exempt inside "
              f"barrier part {barrier}")

    if "--pdf" in sys.argv:
        out = Path(sys.argv[sys.argv.index("--pdf") + 1]).resolve()
        r = cli("sch", "export", "pdf", "-o", str(out), str(root))
        print(f"pdf: {out}" if out.exists() else f"pdf export failed: {r.stderr}")

    shutil.rmtree(tmp, ignore_errors=True)
    for p in problems:
        print("  FAIL " + p)
    print(f"KiCad check ({version}): " + ("passed" if not problems else f"{len(problems)} problem(s)"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
