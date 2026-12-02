"""The product line (docs/20): X1 copper only, X2 everything, X0 the X2 without a screen.

Four places state what a model has: hardware/variants.yaml (parts and BOM), mechanical/variant.py (the housing
model), netscope/profiles.py (firmware) and the cost roll-up.  These tests keep them saying the same thing, and check
that the check that guards them can fail."""
import copy
import csv
import importlib.util
import sys
from pathlib import Path

import pytest
import yaml

from netscope import profiles

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def variants():
    return yaml.safe_load((ROOT / "hardware" / "variants.yaml").read_text(encoding="utf-8"))["models"]


@pytest.fixture(scope="module")
def netlist():
    return yaml.safe_load((ROOT / "hardware" / "netlist" / "netscope-x1.yaml").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def bom():
    with (ROOT / "hardware" / "bom" / "bom.csv").open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def checker():
    return _load("ns_check_netlist", ROOT / "tools" / "check_netlist.py")


@pytest.fixture(scope="module")
def costs():
    return _load("ns_cost_rollup", ROOT / "tools" / "cost_rollup.py")


@pytest.fixture(scope="module")
def housing():
    return _load("ns_variant", ROOT / "mechanical" / "variant.py")


def test_hardware_firmware_and_housing_agree_on_every_model(variants, housing):
    assert set(variants) == set(profiles.PROFILES) == {"x1", "x2", "x0"}
    for mid, m in variants.items():
        prof = profiles.PROFILES[mid]
        assert (m["fiber"], m["vfl"]) == (prof.fiber, prof.vfl), mid
        assert (m["display_in"] > 0) == prof.screen, mid
        cad = getattr(housing, mid.upper())
        assert cad["display_in"] == m["display_in"], mid
        assert cad["vfl"] == m["vfl"], mid
        assert sorted(sum(cad.get("unfit", {}).values(), [])) == sorted(m["not_fitted"]), mid


def test_the_line_up_in_one_place(variants):
    assert variants["x1"]["fiber"] is False and variants["x1"]["vfl"] is False
    assert variants["x1"]["not_fitted"] == ["U70", "J32"]        # the 10 Gb controller and the SFP+ cage, together
    assert variants["x2"]["fiber"] and variants["x2"]["vfl"] and variants["x2"]["not_fitted"] == []
    assert variants["x2"]["display_in"] > variants["x1"]["display_in"] > variants["x0"]["display_in"] == 0
    assert variants["x0"]["fiber"] and variants["x0"]["vfl"]       # the "X2 lite" keeps the X2's ports


def test_the_main_board_is_still_the_superset(netlist):
    """Leaving parts off does not delete them from the design: the X2 and X0 need them."""
    assert {"U70", "J32"} <= set(netlist["components"])
    fp = yaml.safe_load((ROOT / "hardware" / "pcb" / "floorplan.yaml").read_text(encoding="utf-8"))
    placed = {i[0] for b in fp["boards"].values() for i in b["place"]}
    assert {"U70", "J32"} <= placed


def test_variants_pass_the_consistency_check(checker, netlist, bom, variants):
    assert checker.check_variants(netlist, bom, dict(models=variants)) == []


def test_the_consistency_check_can_fail(checker, netlist, bom, variants):
    def run(edit):
        v = copy.deepcopy(variants)
        edit(v["x1"])
        return checker.check_variants(netlist, bom, dict(models=v))

    # the controller left on without the cage: half a port
    errs = run(lambda m: m.update(not_fitted=["J32"], bom_without=["sfp_cage"]))
    assert any("together" in e for e in errs)
    # a BOM line left on although its part is not fitted
    assert any("bom_without" in e for e in run(lambda m: m.update(bom_without=["mac_10g"])))
    # a net that would be left dangling is not declared unused
    assert any("strands" in e for e in run(lambda m: m.update(nets_unused=[n for n in m["nets_unused"] if n != "SFP_I2C"])))
    # a net declared unused that an unfitted part never touched
    assert any("no unfitted part" in e for e in run(lambda m: m["nets_unused"].append("KEYS")))
    # a part that does not exist
    assert any("not a netlist component" in e for e in run(lambda m: m.update(not_fitted=["U70", "J32", "U999"])))
    # the flag disagrees with the parts
    assert any("fiber is" in e for e in run(lambda m: m.update(fiber=True)))


def _total(costs, bom, without, col):
    t = costs.totals(bom, frozenset(without))
    return costs.grand(t, col)


def test_x1_costs_the_two_dropped_lines_less_at_every_quantity(costs, bom, variants):
    drop = variants["x1"]["bom_without"]
    assert drop == ["mac_10g", "sfp_cage"]
    for _, col in costs.QTYS:
        ref, x1 = _total(costs, bom, [], col), _total(costs, bom, drop, col)
        lines = sum(float(r[col]) * int(r["qty"]) for r in bom if r["key"] in drop)
        assert x1 < ref and ref - x1 == pytest.approx(lines)
    assert _total(costs, bom, drop, "cost_1") == pytest.approx(_total(costs, bom, [], "cost_1") - 29.5)


def test_only_the_x1_is_priced_and_nothing_is_priced_from_nothing(variants, bom):
    assert [m for m, v in variants.items() if v["priced"]] == ["x1"]
    # the VFL, the 8 inch panel, the pouch pack and the X0's button board have no BOM line: they cannot be priced
    text = " ".join(r["description"].lower() for r in bom)
    assert "laser" not in text and "8 in" not in text and "pouch" not in text and "button board" not in text


def test_generated_docs_match_the_data(costs, tmp_path):
    """docs/14 is generated from the BOM and variants: committing a stale copy fails here."""
    src = (ROOT / "docs" / "14-bom-and-cost.md").read_text(encoding="utf-8")
    assert "## Per model" in src and "NetScope X1" in src and "| Not on |" in src
    assert "-$29.50" in src


def test_x1_package_is_copper_only_and_complete():
    pkg = _load("ns_package_x1", ROOT / "tools" / "package_x1.py")
    files = pkg.manifest()
    missing = [str(p.relative_to(ROOT)) for _, p in files if not p.is_file()]
    assert not missing, missing
    names = {arc.split("/", 1)[1] for arc, _ in files}
    assert "1-3d-model/netscope-x1-viewer.html" in names and "5-hardware/variants.yaml" in names
    assert "6-docs/20-product-line.md" in names and "2-demo/netscope-x1-demo.html" in names
    assert not any("fiber" in n.lower() for n in names), "no fiber screen in an X1 package"
    r = pkg.README
    assert "no SFP+ fiber port" in r and "Nothing in this package is built or tested" in r
    assert "continuity" in r.lower() or "certification" in r.lower()


def test_docs_name_the_line_up_consistently():
    text = (ROOT / "docs" / "20-product-line.md").read_text(encoding="utf-8")
    for needle in ("affordable", "high-end", "X2 lite", "copper only", "U70", "J32", "$716", "-$29.50", "What is not established"):
        assert needle in text, needle
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "copper only" in readme and "docs/20-product-line.md" in readme
