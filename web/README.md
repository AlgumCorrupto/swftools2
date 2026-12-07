# PCK ⇄ SWF — web version

The same tools as the desktop GUI, running in the browser through [Pyodide](https://pyodide.org) (Python + Pillow + NumPy + fontTools compiled to WebAssembly).
Files are processed locally; nothing is uploaded.

Tools: Loading screen, Animated background, Bitmaps, PCK → SWF, SWF → PCK.
PCK → SWF and SWF → PCK show the SWF in an embedded [Ruffle](https://ruffle.rs) preview (`preview.html`, Ruffle loaded from unpkg).
Not included: "Port SWF → New PCK", the PCK browser tab, Flash Player / JPEXS launching, image-folder input for animations.
The loading-screen frame overlay works (SVGs are rasterised by the browser instead of cairosvg).

## Run locally
    python3 web/build.py            # packs the library into web/pylib.zip (a built copy is included)
    python3 -m http.server -d web   # open http://localhost:8000
The first visit downloads the Python runtime from the jsDelivr CDN (~30 MB, then cached by the browser).

## Self-host Pyodide (offline / no CDN)
Put a full Pyodide distribution (the `pyodide-<version>.tar.bz2` release, or `npm pack pyodide` plus the wheels for
`pillow`, `numpy`, `fonttools`) in `web/pyodide/` so that `web/pyodide/pyodide.js` and `pyodide-lock.json` exist; the worker uses it automatically.
`PYODIDE_VERSIONS` at the top of `worker.js` lists the CDN versions to try.

## Deploy
`.github/workflows/pages.yml` publishes `web/` to GitHub Pages on every push (Settings → Pages → Source: GitHub Actions).

## Tests
    python3 web/selftest_web.py     # runs web/py/webapi.py (the bridge) against the packed library with normal CPython

## Layout
`index.html`, `style.css`, `app.js` (UI) · `worker.js` (Pyodide host) · `py/webapi.py` (JSON bridge) · `build.py` · `pylib.zip` (generated)
