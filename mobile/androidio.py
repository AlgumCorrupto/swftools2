"""File import / export that works on Android's scoped storage and on desktop.

On Android the system file picker returns content:// URIs, which Python's open() cannot read. Qt's QFile can, so
everything goes through QFile: picked files are copied into an app-private work directory (the tools then work on plain
local paths) and results are copied back out to whatever location the user picked in the "save" dialog.
"""
import os
import shutil
import sys
import itertools

from PySide6.QtCore import QFile, QFileInfo, QIODevice, QUrl
from PySide6.QtWidgets import QFileDialog

IS_ANDROID = sys.platform == 'android' or 'ANDROID_ARGUMENT' in os.environ or 'ANDROID_STORAGE' in os.environ
_counter = itertools.count(1)


def _filter(exts):
    # Android maps name filters to MIME types, and unknown extensions (.pck) would hide everything -> allow all there
    if IS_ANDROID or not exts:
        return 'All files (*)'
    pats = ' '.join('*' + e for e in exts)
    return 'Supported (%s);;All files (*)' % pats


def _copy_qfile(src, dst):
    """Copy between two QFile-addressable names (local path or content:// URI)."""
    fi, fo = QFile(src), QFile(dst)
    if not fi.open(QIODevice.ReadOnly):
        raise IOError('cannot read %s: %s' % (src, fi.errorString()))
    if not fo.open(QIODevice.WriteOnly | QIODevice.Truncate):
        fi.close()
        raise IOError('cannot write %s: %s' % (dst, fo.errorString()))
    try:
        while True:
            chunk = fi.read(1 << 20)
            if not chunk:
                break
            if fo.write(bytes(chunk)) < 0:
                raise IOError('write failed: %s' % fo.errorString())
    finally:
        fi.close()
        fo.close()


def _display_name(url, default_ext):
    name = ''
    try:
        name = QFileInfo(url.toString()).fileName()
    except Exception:
        pass
    name = os.path.basename(url.path()) if not name else name
    name = ''.join(c if (c.isalnum() or c in '._-') else '_' for c in name) or 'file'
    if default_ext and not os.path.splitext(name)[1]:
        name += default_ext
    return name


def import_file(parent, workdir, title, exts=(), default_ext=''):
    """Let the user pick a file; return a local copy in `workdir` (or None if cancelled)."""
    url, _ = QFileDialog.getOpenFileUrl(parent, title, QUrl(), _filter(exts))
    if not url.isValid() or url.isEmpty():
        return None
    inbox = os.path.join(workdir, 'in')
    os.makedirs(inbox, exist_ok=True)
    dst = os.path.join(inbox, '%d_%s' % (next(_counter), _display_name(url, default_ext)))
    if url.isLocalFile():
        shutil.copyfile(url.toLocalFile(), dst)
    else:
        _copy_qfile(url.toString(), dst)
    return dst


def export_file(parent, local_path, suggested):
    """Ask where to save `local_path`; copy it there. Returns the destination string or None if cancelled."""
    ext = os.path.splitext(suggested)[1]
    url, _ = QFileDialog.getSaveFileUrl(parent, 'Save "%s"' % suggested, QUrl.fromLocalFile(suggested),
                                        _filter([ext] if ext else []))
    if not url.isValid() or url.isEmpty():
        return None
    if url.isLocalFile():
        dst = url.toLocalFile()
        shutil.copyfile(local_path, dst)
        return dst
    _copy_qfile(local_path, url.toString())
    return url.toString()
