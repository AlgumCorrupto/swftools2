#!/usr/bin/env python3
"""Find and download the PySide6 / shiboken6 *Android* (aarch64) wheels published by the Qt Company.

They are not on PyPI; they live in directory listings on download.qt.io. The newest version that exists for both
packages is used unless --version is given. Prints  KEY=value  lines (also appended to $GITHUB_OUTPUT when set).

    python3 mobile/fetch_android_wheels.py --dest wheels [--version 6.12.1]
    python3 mobile/fetch_android_wheels.py --dest wheels --pyside-url URL --shiboken-url URL   # explicit override
"""
import argparse
import os
import re
import sys
import urllib.parse
import urllib.request

BASE = 'https://download.qt.io/official_releases/QtForPython/%s/'
NAME = re.compile(r'^(?P<pkg>PySide6|shiboken6)-(?P<ver>\d+(?:\.\d+)+)-(?P<qt>\d+(?:\.\d+)+)-cp(?P<py>\d+)-[^-]+-android_aarch64\.whl$')


def vkey(v):
    return tuple(int(x) for x in v.split('.'))


def listing(pkg_dir):
    url = BASE % pkg_dir
    with urllib.request.urlopen(url, timeout=60) as r:
        html = r.read().decode('utf-8', 'replace')
    out = []
    for href in re.findall(r'href="([^"]+)"', html):
        name = urllib.parse.unquote(os.path.basename(href))
        m = NAME.match(name)
        if m:
            out.append((m, urllib.parse.urljoin(url, href)))
    return out


def pick(entries, version=None):
    """-> {version: (name, url)} keeping the highest cp tag per version."""
    best = {}
    for m, url in entries:
        if version and m['ver'] != version:
            continue
        cur = best.get(m['ver'])
        if cur is None or int(m['py']) > cur[0]:
            best[m['ver']] = (int(m['py']), os.path.basename(urllib.parse.unquote(url)), url)
    return best


def download(url, dest):
    name = os.path.basename(urllib.parse.unquote(url))
    path = os.path.join(dest, name)
    print('downloading', url, file=sys.stderr)
    urllib.request.urlretrieve(url, path)
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dest', default='wheels')
    ap.add_argument('--version', default='')
    ap.add_argument('--pyside-url', default='')
    ap.add_argument('--shiboken-url', default='')
    a = ap.parse_args()
    os.makedirs(a.dest, exist_ok=True)

    if a.pyside_url and a.shiboken_url:
        py_url, sh_url = a.pyside_url, a.shiboken_url
        m = NAME.match(os.path.basename(urllib.parse.unquote(py_url)))
        if not m:
            sys.exit('cannot read the version from %s' % py_url)
        ver = m['ver']
    else:
        ps, sh = pick(listing('pyside6'), a.version or None), pick(listing('shiboken6'), a.version or None)
        common = sorted(set(ps) & set(sh), key=vkey)
        if not common:
            sys.exit('no android_aarch64 wheels found on download.qt.io (PySide6: %s, shiboken6: %s). '
                     'Pass explicit wheel URLs with --pyside-url / --shiboken-url.' % (sorted(ps), sorted(sh)))
        ver = common[-1]
        py_url, sh_url = ps[ver][2], sh[ver][2]

    py_path, sh_path = download(py_url, a.dest), download(sh_url, a.dest)
    res = {'PYSIDE_VERSION': ver, 'PYSIDE_WHEEL': os.path.abspath(py_path), 'SHIBOKEN_WHEEL': os.path.abspath(sh_path)}
    for k, v in res.items():
        print('%s=%s' % (k, v))
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
            for k, v in res.items():
                f.write('%s=%s\n' % (k.lower(), v))


if __name__ == '__main__':
    main()
