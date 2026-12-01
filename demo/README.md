# NetScope X1 interactive demo

The instrument's touch screen inside a model of its housing, with working keys, status LEDs, a picker for what the simulator pretends is plugged in, and a guided tour. Open it and use the device.

![Montage](screenshots/00_montage.png)

**Everything shown is simulated data.** The touch interface and the diagnostic engine are the project's real code. Every measurement comes from the simulator, which describes a situation (a cable with an open pair, a PoE source, a DNS fault) and lets the engine interpret it as it would real readings. That shows how the instrument behaves. It is not evidence that a built unit works, and the cable test is continuity and wiring verification, not certification.

## Two ways to run it

| | Live | Offline copy |
|---|---|---|
| Start | `python demo/serve.py` then open `http://127.0.0.1:8090/demo/` | open `demo/dist/netscope-x1-demo.html` in a browser |
| Needs | Python 3.10+, `pip install -e firmware` | a browser, nothing else |
| Engine | runs on request, any value you type is computed | results were computed by the same engine ahead of time for every situation and replayed |
| Reports | saved to a temporary folder; export PDF, CSV, JSON | kept in the page; export CSV and JSON (PDF needs the live demo) |
| Limits | none | a value you type that was not pre-computed (another ping host, say) gets the stored default result, and the page tells you |

Rebuild the offline copy after any change to the UI, the engine or the simulator:

```
python demo/build_static.py          # writes demo/dist/netscope-x1-demo.html (about 0.9 MB, one file)
```

## Using it

- **Screen:** tap it with the mouse, as on the real touch panel.
- **Keys:** click the D-pad, OK, Back, Home and Fn, or use the keyboard (arrows, Enter, Esc, F1, F2). Every function is reachable from the keys, which is the glove-use requirement. The small key at the top right switches the screen off and on.
- **Situation:** pick one on the right. The screen restarts and opens the function it is mainly for (cable faults open Cable Test, PoE cases open the PoE Analyzer, and so on). The same list is under Settings on the device screen.
- **Tour:** nine steps, about a minute: Auto Diagnose on a healthy link and on a DNS fault, Cable Test with an open pair and a short, PoE, fiber, Wi-Fi, Device Discovery, and saving a report. Stop it at any point and take over.
- **LEDs:** four lights between the display and the keys. In the demo they show power, link up, PoE seen and the overall result of the last run. **That mapping is a demo assumption.** The firmware does not define what the LEDs mean yet.

The housing is drawn to scale from the CAD model's numbers (108 x 212 mm housing, 114 x 218 mm with the bumper, 62.1 x 110.4 mm display, key and LED positions from `mechanical/enclosure.py`). It is a flat picture, not the 3D model; for that see `mechanical/`.

## Pictures and video

```
pip install playwright && playwright install ffmpeg     # plus a Chromium or Chrome
python demo/make_screenshots.py --chrome /usr/bin/google-chrome --video
```

Writes one image per function, a contact sheet and `tour.mp4` to `demo/screenshots/`. Use `--scale 2` for sharper images (about 0.75 MB each instead of 0.4). Images are lossless on purpose: palette-reduced PNGs turn the blue and brown wiremap pairs grey.

## NetScope X2 concept demo

`demo/dist/netscope-x2-concept-demo.html` is the same idea for the 8 inch X2 concept (`docs/16-netscope-x2.md`): its front drawn from the CAD numbers with the real touch UI at 800 px on simulated data, the keys, LEDs, situations and tour of this demo, a tick box that draws the X1's housing and screen on top at the same scale, the top end's openings, a 3D model tab and a sketch of how the proposed VFL key could behave. It is offline only (no live server mode).

```
python demo/build_x2.py     # writes demo/dist/netscope-x2-concept-demo.html (about 3 MB, one file)
```

It is a concept: nothing is built, the VFL is **proposed, not designed** (the sketch is not a laser design and the UI has no VFL screen), and the 8 inch panel is a different maker and driver from the X1's, unchecked against the electronics. The 3D tab needs a browser with `DecompressionStream` (current Chrome, Edge, Firefox or Safari). Screenshots are in `screenshots/x2/`. Tests: `firmware/tests/test_demo_x2.py`.

## Files

| Path | What it is |
|---|---|
| `serve.py` | live server: the project's API and simulator plus the shell page at `/demo/` |
| `build_static.py` | runs the engine over every scenario and tool, inlines everything into one HTML file |
| `web/index.html`, `shell.css`, `shell.js` | the device shell: housing, keys, LEDs, situation picker, tour |
| `web/static-api.js` | offline stand-in for `/api`; replays the recorded results, nothing is computed in it |
| `make_screenshots.py` | drives the page to produce the images and the video |
| `build_x2.py`, `x2/index.html`, `x2.css`, `x2.js` | the X2 concept demo: builder, page, styles and tabs, VFL sketch, port list |
| `dist/` | the built offline copies (X1 demo, X2 concept demo) |
| `screenshots/` | images and video of the X1 demo; `screenshots/x2/` for the X2 concept demo |

Tests are in `firmware/tests/test_demo_build.py`. They check that the build covers every scenario and tool, that every recorded result is labelled simulated, and, by running the shim under Node, that it replays exactly what the engine produced.
