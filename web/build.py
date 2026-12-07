#!/usr/bin/env python3
"""Pack the Python library for the browser:  python3 web/build.py   ->  web/pylib.zip

Flat zip (library modules + gui/ops.py + web/py/webapi.py); the worker unpacks it into Pyodide's file system.
Also renders nothing else - the page itself (index.html / app.js / worker.js / style.css) is static.
"""
import os, sys, glob, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, 'web')
SKIP = ('selftest', 'bulk_')      # dev / CLI-only helpers


def files():
    for f in sorted(glob.glob(os.path.join(ROOT, '*.py'))):
        if not os.path.basename(f).startswith(SKIP):
            yield f
    yield os.path.join(ROOT, 'gui', 'ops.py')
    yield os.path.join(WEB, 'py', 'webapi.py')


def main():
    out = os.path.join(WEB, 'pylib.zip')
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in files():
            z.write(f, os.path.basename(f))
    print('wrote %s (%d files, %d KB)' % (out, len(z.namelist()), os.path.getsize(out) // 1024))


if __name__ == '__main__':
    main()
