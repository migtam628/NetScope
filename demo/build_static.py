#!/usr/bin/env python3
"""Build the offline copy of the NetScope X1 demo: one self-contained HTML file.

    python demo/build_static.py            # writes demo/dist/netscope-x1-demo.html

The file holds the device shell, the project's real touch UI and, for each of
the simulator scenarios, the results the real engine produced for every tool
and for Auto Diagnose.  Opening it needs no server and no network.

What is replayed rather than computed: values typed into a test form that
were not pre-computed (a different ping host, say) get the stored default
result, and the page says so.  The live demo (demo/serve.py) computes any value.
"""
from __future__ import annotations

import argparse
import datetime
import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "firmware"))

from netscope import __version__  # noqa: E402
from netscope.engine import autodiag  # noqa: E402
from netscope.engine.tools import run_tool, tools_for  # noqa: E402
from netscope.hal.base import HalError, HalUnsupported  # noqa: E402
from netscope.hal.sim import SimHal, scenarios_for  # noqa: E402

WEB = Path(__file__).resolve().parent / "web"
UI = ROOT / "firmware" / "ui"
DIST = Path(__file__).resolve().parent / "dist"


def js_str(v) -> str:
    """The string the UI sends for a form default: what JavaScript's String() gives."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v == int(v):
        return str(int(v))
    return str(v)


def canon(params: dict) -> str:
    """Must match canon() in web/static-api.js."""
    items = sorted(([k, str(v)] for k, v in params.items() if k != "authorized"), key=lambda kv: kv[0])
    return json.dumps(items, separators=(",", ":"), ensure_ascii=False)


def variants_for(tool) -> list[dict]:
    """The parameter sets the touch UI actually sends for this tool."""
    defaults = {n: js_str(df) for n, _ty, df in tool.params}
    out = [dict(params={}, default=(tool.id == "poe" or not tool.params))]       # runTool(id, {})
    if tool.params and tool.id != "poe":
        out.append(dict(params=dict(defaults), default=True))                    # the form with its defaults
    if tool.id == "poe":
        out.append(dict(params={"load_w": "13", "authorized": True}, default=False))   # 'Load test'
    if tool.id == "speedtest":                                                         # internet + LAN, as the demo hint suggests
        out.append(dict(params=dict(defaults, lan_server="10.20.30.10", authorized=True), default=False))
    for v in out:
        if tool.disruptive:
            v["params"]["authorized"] = True
    return out


def run_one(hal, tool_id: str, params: dict) -> dict:
    try:
        r = run_tool(hal, tool_id, dict(params))
        return dict(result=dict(overall=r.status.value, results=[r.to_dict()], diagnosis=None,
                                provenance=[r.provenance]))
    except Exception as e:  # recorded the way the live server reports it
        return dict(error=f"{type(e).__name__}: {e}")


def _same(a: dict, b: dict) -> bool:
    """Equal apart from wall-clock fields (`started`, and `duration_s`, which varies with the OS clock's
    granularity: Windows ticks at about 16 ms), which differ between any two runs."""
    def strip(d):
        return json.dumps(json.loads(json.dumps(d, default=str),
                                     object_hook=lambda o: {k: v for k, v in o.items() if k not in ("started", "duration_s")}),
                          sort_keys=True)
    return strip(a) == strip(b)


def entries_for(sid: str, tool, profile: str = "x1") -> list[dict]:
    """Every parameter set the UI sends, run twice: on a port with no IP configuration yet and on one
    that has a DHCP lease, because tools such as 'ping gateway' answer differently.  Where the two
    runs agree one entry (net = None) serves both states.  `sets_net` says the run leaves the port
    configured, so the offline copy can move to the leased state the way the live simulator does."""
    out = []
    for v in variants_for(tool):
        fresh_hal = SimHal(sid, profile)
        fresh = run_one(fresh_hal, tool.id, v["params"])
        leased_hal = SimHal(sid, profile)
        leased_hal.dhcp_discover()
        leased = run_one(leased_hal, tool.id, v["params"])
        head = dict(key=canon(v["params"]), default=v["default"],
                    sets_net=bool(fresh_hal.net) and tool.id != "static")   # a typed-in static address is not replayed
        if _same(fresh, leased):
            out.append(dict(head, net=None, **fresh))
        else:
            out += [dict(head, net=False, **fresh), dict(head, net=True, **leased)]
    return out


def snapshot(profile: str = "x1") -> dict:
    """What the engine does for each situation on one model.  The X1 has no fiber port, so its copy has no fiber
    tool and no fiber situation; the X2 copy (demo/build_x2.py) has both."""
    tools, scenarios = tools_for(profile), scenarios_for(profile)
    runs = {}
    for sid in scenarios:
        hal = SimHal(sid, profile)
        try:
            device = hal.device_info()
        except HalUnsupported:
            device = {}
        try:
            battery = hal.battery()
        except (HalUnsupported, HalError):
            battery = None
        info = dict(version=__version__, provenance=hal.provenance, backend=hal.name,
                    ai_configured=False, device=device, battery=battery)
        ad_hal = SimHal(sid, profile)
        autodiag_result = autodiag.run(ad_hal)
        runs[sid] = dict(info=info, tools={t.id: entries_for(sid, t, profile) for t in tools.values()},
                         autodiag=autodiag_result, autodiag_sets_net=bool(ad_hal.net))
    return dict(
        version=__version__, profile=profile,
        plan=[dict(id=k, title=t) for k, t in autodiag.STEPS],
        tools=[dict(id=t.id, title=t.title, category=t.category, disruptive=t.disruptive,
                    params=[dict(name=n, type=ty, default=df) for n, ty, df in t.params])
               for t in tools.values()],
        scenarios=[dict(id=k, title=v["title"]) for k, v in scenarios.items()],
        runs=runs)


def inputs_hash() -> str:
    """Fingerprint of everything the offline copy is built from.  It is stored in the file, and a test
    compares it with the current sources so a committed copy cannot silently go stale."""
    import hashlib
    h = hashlib.sha256()
    engine = ROOT / "firmware" / "netscope"
    # netscope/ble (the phone link) is not part of what the demo shows or embeds, so it is not an input
    files = [*sorted(f for f in engine.rglob("*.py") if "ble" not in f.relative_to(engine).parts[:1]),
             *sorted(UI.iterdir()), *sorted(WEB.iterdir()), Path(__file__).resolve()]
    for f in files:
        if f.is_file():
            data = f.read_bytes().replace(b"\r\n", b"\n")      # a Windows checkout may have CRLF line endings
            h.update(f.relative_to(ROOT).as_posix().encode() + b"\0" + data + b"\0")
    return h.hexdigest()


def _once(text: str, old: str, new: str, what: str) -> str:
    if text.count(old) != 1:
        raise SystemExit(f"build_static: expected exactly one {what} in the source, found {text.count(old)}; "
                         "the UI changed, update demo/build_static.py")
    return text.replace(old, new)


def script_safe(js: str) -> str:
    if "</script" in js.lower():
        raise SystemExit("build_static: '</script' inside inlined JavaScript")
    return js


def build_screen(snap: dict) -> str:
    page = (UI / "index.html").read_text(encoding="utf-8")
    css = (UI / "style.css").read_text(encoding="utf-8")
    app = script_safe((UI / "app.js").read_text(encoding="utf-8"))
    shim = script_safe((WEB / "static-api.js").read_text(encoding="utf-8"))
    app = _once(app, "download(`reports/${id}/export.${b.dataset.x}`)",
                "window.__nsExport(id, b.dataset.x)", "report export link")
    data = json.dumps(snap, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    page = _once(page, '<link rel="stylesheet" href="/ui/style.css">', f"<style>{css}</style>", "stylesheet link")
    page = _once(page, '<script type="module" src="/ui/app.js"></script>',
                 f"<script>window.__NS_SNAP__={data};</script><script>{shim}</script>"
                 f'<script type="module">{app}</script>', "app script tag")
    return page


def build(out: Path, profile: str = "x1") -> Path:
    snap = snapshot(profile)
    screen = build_screen(snap)
    shell = (WEB / "index.html").read_text(encoding="utf-8")
    css = (WEB / "shell.css").read_text(encoding="utf-8")
    js = script_safe((WEB / "shell.js").read_text(encoding="utf-8"))
    stamp = (f"Offline copy built {datetime.date.today().isoformat()} from NetScope {__version__} by "
             "demo/build_static.py. Results are replayed from the real engine's output for each situation.")
    mode = (f"<script>window.NS_STATIC=true;window.NS_BUILD={json.dumps(stamp)};"
            f'window.NS_INPUTS="{inputs_hash()}";</script>')
    shell = _once(shell, '<link rel="stylesheet" href="shell.css">', f"<style>{css}</style>", "shell stylesheet link")
    shell = _once(shell, '<script src="shell.js"></script>', f"{mode}<script>{js}</script>", "shell script tag")
    shell = _once(shell, ' src="/"></iframe>', f' srcdoc="{html.escape(screen, quote=True)}"></iframe>', "screen iframe")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(shell, encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", default=str(DIST / "netscope-x1-demo.html"))
    a = p.parse_args(argv)
    out = build(Path(a.out))
    print(f"wrote {out} ({out.stat().st_size / 1024:.0f} KiB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
