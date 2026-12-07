# PCK ⇄ SWF Tools — mobile frontend

Touch-first PySide6 (Qt for Android) app on top of the same library as the desktop GUI.

Screens: **Loading screen** (recolour + artwork), **Animated background** (GIF replace / export), **Bitmaps**
(browse, export PNG, replace, save), **PCK → SWF**, **SWF → PCK**, plus a **Log** view. Android back button goes up one level.
Not included on mobile: the "Port SWF → New PCK" tab, the PCK browser tab, the SVG frame overlay (needs cairosvg/Cairo),
and the Flash-Player / JPEXS settings.

Files are picked and saved through the system file picker (Storage Access Framework, `androidio.py`): the pick is copied into
the app's private cache, the tools run on that copy, and the result is copied to the location you choose.

## Run on a PC
    pip install PySide6 Pillow
    python3 mobile/main.py        # resize the window to ~400x800 to see the phone layout

## Build the APK
GitHub → Actions → **Build Android APK** (runs on push / PR touching the app, or manually). The APK is the
`pckswf-android-apk` artifact (and is attached to the release for `v*` tags). It is a **debug-signed** build: enable
"install unknown apps" to sideload it. aarch64 only.

How it works: `mobile/fetch_android_wheels.py` downloads the PySide6/shiboken6 Android wheels from download.qt.io,
`mobile/stage.sh` flattens the library + `main.py` into `android_stage/`, and `pyside6-android-deploy` (buildozer +
python-for-android + Qt bootstrap) produces the APK. The workflow patches the tool's hardcoded `requirements` line to add
`pillow` (set the `extra_requirements` input to empty for a UI-only smoke build).

Local build (Linux x86_64, JDK 17): see the workflow steps; the same commands work in a shell.
