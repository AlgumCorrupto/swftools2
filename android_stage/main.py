#!/usr/bin/env python3
"""PCK <-> SWF Tools - mobile frontend (PySide6 / QtWidgets, single column, touch-sized controls).

Entry point must be called main.py for pyside6-android-deploy. Runs on desktop too:  python3 mobile/main.py
(the build workflow stages the library .py files next to this file; on desktop the parent folder is used).
"""
import io
import os
import sys
import shutil
import tempfile
import threading
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
for p in (HERE, os.path.dirname(HERE)):
    if p not in sys.path:
        sys.path.append(p)

# the library lives in gui/ops.py in the repo; flat next to main.py when staged for Android
try:
    import ops
except ImportError:
    sys.path.append(os.path.join(os.path.dirname(HERE), 'gui'))
    import ops

import androidio as aio                                    # noqa: E402

from PySide6.QtCore import Qt, QObject, QThread, Signal, QSize                      # noqa: E402
from PySide6.QtGui import QColor, QIcon, QPixmap, QGuiApplication, QMovie            # noqa: E402
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,   # noqa: E402
                               QStackedWidget, QScrollArea, QPlainTextEdit, QCheckBox, QComboBox, QProgressBar,
                               QMessageBox, QListWidget, QListWidgetItem, QDialog, QColorDialog, QDoubleSpinBox)

QSS = """
* { font-size: 16px; }
QWidget { background: #1e1f22; color: #e6e6e6; }
QLabel#title { font-size: 20px; font-weight: bold; }
QLabel#hint, QLabel#file { color: #9aa0a6; }
QLabel#file { padding: 4px 2px; }
QPushButton { background: #2f3136; border: 1px solid #44474d; border-radius: 10px; padding: 12px 14px; min-height: 28px; }
QPushButton:pressed { background: #3d4046; }
QPushButton:disabled { color: #6b6f76; background: #26272b; }
QPushButton#primary { background: #3a7afe; border: none; font-weight: bold; }
QPushButton#primary:disabled { background: #2a3f6b; color: #8a93a6; }
QPushButton#card { text-align: left; padding: 16px; }
QPushButton#nav { padding: 8px 14px; min-height: 24px; }
QComboBox, QDoubleSpinBox { background: #2f3136; border: 1px solid #44474d; border-radius: 10px; padding: 10px; min-height: 28px; }
QComboBox QAbstractItemView { background: #2f3136; selection-background-color: #3a7afe; }
QCheckBox { spacing: 12px; padding: 8px 0; }
QCheckBox::indicator { width: 26px; height: 26px; }
QPlainTextEdit { background: #151618; border: 1px solid #333; font-family: monospace; font-size: 12px; }
QListWidget { background: #151618; border: 1px solid #333; border-radius: 10px; }
QListWidget::item { padding: 10px; }
QListWidget::item:selected { background: #3a7afe; }
QProgressBar { background: #26272b; border: none; height: 6px; }
QProgressBar::chunk { background: #3a7afe; }
QScrollArea { border: none; }
"""


# ---------------------------------------------------------------------------------------------------------- plumbing
class LogBridge(QObject):
    line = Signal(str)


class LogStream(io.TextIOBase):
    """sys.stdout / sys.stderr replacement: forwards to a Qt signal (thread safe) and the real stream."""
    def __init__(self, bridge, real):
        super().__init__()
        self.bridge, self.real, self.buf = bridge, real, ''

    def writable(self):
        return True

    def write(self, s):
        if self.real:
            try:
                self.real.write(s)
            except Exception:
                pass
        self.buf += s
        while '\n' in self.buf:
            ln, self.buf = self.buf.split('\n', 1)
            if ln.strip():
                self.bridge.line.emit(ln)
        return len(s)

    def flush(self):
        pass


class Job(QThread):
    finished_ok = Signal(bool, object)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.finished_ok.emit(True, self.fn())
        except Exception as e:                              # noqa: BLE001
            traceback.print_exc()
            self.finished_ok.emit(False, e)


class FilePick(QWidget):
    """Button + name label. `picked(local_path)` fires after the file was copied into the work dir."""
    picked = Signal(str)

    def __init__(self, win, text, exts, default_ext=''):
        super().__init__()
        self.win, self.exts, self.default_ext, self.path = win, exts, default_ext, ''
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.btn = QPushButton(text)
        self.btn.clicked.connect(self._pick)
        self.lbl = QLabel('nothing selected')
        self.lbl.setObjectName('file')
        self.lbl.setWordWrap(True)
        lay.addWidget(self.btn)
        lay.addWidget(self.lbl)

    def _pick(self):
        try:
            p = aio.import_file(self, self.win.workdir, self.btn.text().rstrip('.…'), self.exts, self.default_ext)
        except Exception as e:                              # noqa: BLE001
            traceback.print_exc()
            return self.win.error('Could not open the file:\n%s' % e)
        if p:
            self.set_path(p)

    def set_path(self, p):
        self.path = p
        self.lbl.setText(os.path.basename(p).split('_', 1)[-1] + '  (%d KB)' % max(1, os.path.getsize(p) // 1024))
        self.picked.emit(p)


def hint(text):
    lb = QLabel(text)
    lb.setObjectName('hint')
    lb.setWordWrap(True)
    return lb


class ToolPage(QScrollArea):
    """Scrollable single-column page."""
    def __init__(self, win, title, blurb):
        super().__init__()
        self.win, self.page_title = win, title
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        self.setWidget(body)
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(14, 10, 14, 24)
        self.lay.setSpacing(12)
        self.lay.addWidget(hint(blurb))

    def add(self, w):
        self.lay.addWidget(w)
        return w

    def finish(self):
        self.lay.addStretch(1)

    def stem(self, p, fallback='out'):
        n = os.path.splitext(os.path.basename(p or ''))[0].split('_', 1)[-1]
        return n or fallback

    def deliver(self, local, name):
        try:
            dst = aio.export_file(self, local, name)
        except Exception as e:                              # noqa: BLE001
            traceback.print_exc()
            return self.win.error('Could not save the file:\n%s' % e)
        if dst:
            self.win.note('Saved %s' % name)
        else:
            self.win.note('Save cancelled (result kept until the app closes)')

    def outpath(self, name):
        d = os.path.join(self.win.workdir, 'out')
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, name)


# ---------------------------------------------------------------------------------------------------------- tools
class PckToSwf(ToolPage):
    def __init__(self, win):
        super().__init__(win, 'PCK → SWF', 'Export a Midnight Club 3 .pck as a Flash movie you can open and edit on a PC. '
                                           'Exported in preview mode, so it converts back with SWF → PCK.')
        self.src = self.add(FilePick(win, 'Choose .pck…', ['.pck'], '.pck'))
        self.zlib = self.add(QCheckBox('Compress the SWF (zlib)'))
        self.go = self.add(QPushButton('Convert and save SWF'))
        self.go.setObjectName('primary')
        self.go.setEnabled(False)
        self.src.picked.connect(lambda _: self.go.setEnabled(True))
        self.go.clicked.connect(self.run)
        self.finish()

    def run(self):
        name = self.stem(self.src.path) + '.swf'
        out, pck, z = self.outpath(name), self.src.path, self.zlib.isChecked()
        self.win.run_job(lambda: ops.pck_to_swf(pck, out, compress=z, embed=True),
                         lambda ok, _r: ok and self.deliver(out, name), 'Converting to SWF…')


class SwfToPck(ToolPage):
    def __init__(self, win):
        super().__init__(win, 'SWF → PCK', 'Turn an edited SWF back into a .pck. SWFs made by PCK → SWF carry the original '
                                           'inside, so no template is needed.')
        self.src = self.add(FilePick(win, 'Choose .swf…', ['.swf'], '.swf'))
        self.tpl = self.add(FilePick(win, 'Template .pck (optional)…', ['.pck'], '.pck'))
        self.force = self.add(QCheckBox('Re-emit every shape / sprite (force)'))
        self.go = self.add(QPushButton('Convert and save PCK'))
        self.go.setObjectName('primary')
        self.go.setEnabled(False)
        self.src.picked.connect(lambda _: self.go.setEnabled(True))
        self.go.clicked.connect(self.run)
        self.finish()

    def run(self):
        name = self.stem(self.src.path) + '.pck'
        out, swf, tpl, f = self.outpath(name), self.src.path, self.tpl.path or None, self.force.isChecked()
        self.win.run_job(lambda: ops.swf_to_pck(swf, out, template=tpl, force=f),
                         lambda ok, _r: ok and self.deliver(out, name), 'Converting to PCK…')


class BitmapsPage(ToolPage):
    def __init__(self, win):
        super().__init__(win, 'Bitmaps', 'Browse the textures in a .pck. Tap one to export it as PNG or replace it with your own image.')
        self.bset = None
        self.thumbs = {}
        self.src = self.add(FilePick(win, 'Choose .pck…', ['.pck'], '.pck'))
        self.list = self.add(QListWidget())
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMovement(QListWidget.Static)
        self.list.setIconSize(QSize(96, 96))
        self.list.setGridSize(QSize(120, 130))
        self.list.setMinimumHeight(380)
        self.list.setWordWrap(True)
        self.list.itemClicked.connect(self.open_item)
        self.save = self.add(QPushButton('Save modified PCK'))
        self.save.setObjectName('primary')
        self.save.setEnabled(False)
        self.save.clicked.connect(self.do_save)
        self.revert = self.add(QPushButton('Revert all changes'))
        self.revert.setEnabled(False)
        self.revert.clicked.connect(self.do_revert)
        self.src.picked.connect(self.load)
        self.finish()

    def load(self, path):
        def work():
            import pckbitmaps
            bs = pckbitmaps.BitmapSet(path)
            rows = bs.listing()
            tdir = os.path.join(self.win.workdir, 'thumb%d' % id(bs))
            os.makedirs(tdir, exist_ok=True)
            res = []
            for d in rows:
                png = os.path.join(tdir, '%d.png' % d['index'])
                try:
                    bs.export_png(d['index'], png, True, 'auto')
                except Exception as e:                      # noqa: BLE001
                    print('bitmap #%d: %s' % (d['index'], e))
                    png = ''
                res.append((d, png))
            return bs, res
        self.win.run_job(work, self._loaded, 'Reading bitmaps…')

    def _loaded(self, ok, res):
        if not ok:
            return
        self.bset, rows = res
        self.list.clear()
        self.thumbs = {}
        for d, png in rows:
            it = QListWidgetItem(self._label(d))
            it.setData(Qt.UserRole, d['index'])
            it.setTextAlignment(Qt.AlignHCenter)
            if png:
                pm = QPixmap(png)
                self.thumbs[d['index']] = png
                it.setIcon(QIcon(pm.scaled(96, 96, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
            self.list.addItem(it)
        self._dirty()

    @staticmethod
    def _label(d):
        return '#%d\n%dx%d' % (d['index'], d['src_w'], d['src_h'])

    def _dirty(self):
        m = bool(self.bset and self.bset.modified)
        self.save.setEnabled(m)
        self.revert.setEnabled(m)

    def refresh_item(self, index):
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.data(Qt.UserRole) == index:
                png = os.path.join(self.win.workdir, 'thumb%d' % id(self.bset), '%d.png' % index)
                self.bset.export_png(index, png, True, 'auto')
                self.thumbs[index] = png
                it.setIcon(QIcon(QPixmap(png).scaled(96, 96, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
                it.setText(self._label(self.bset.info(index)) + (' *' if index in self.bset.modified else ''))

    def open_item(self, it):
        if self.bset is not None:
            BitmapDialog(self, it.data(Qt.UserRole)).exec()

    def do_save(self):
        name = self.stem(self.src.path) + '_edited.pck'
        out, bs = self.outpath(name), self.bset
        self.win.run_job(lambda: bs.save(out), lambda ok, _r: ok and self.deliver(out, name), 'Saving PCK…')

    def do_revert(self):
        self.bset.revert_all()
        for d in self.bset.listing():
            self.refresh_item(d['index'])
        for i in range(self.list.count()):
            it = self.list.item(i)
            it.setText(self._label(self.bset.info(it.data(Qt.UserRole))))
        self._dirty()


class BitmapDialog(QDialog):
    def __init__(self, tab, index):
        super().__init__(tab.win)
        self.tab, self.index = tab, index
        self.setWindowTitle('Bitmap #%d' % index)
        lay = QVBoxLayout(self)
        self.info = QLabel()
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        self.img = QLabel(alignment=Qt.AlignCenter)
        self.img.setMinimumSize(280, 280)
        lay.addWidget(self.img, 1)
        self.fit = QComboBox()
        for lbl, v in (('Fit: crop to fill', 'cover'), ('Fit: letterbox', 'contain'), ('Fit: stretch', 'stretch')):
            self.fit.addItem(lbl, v)
        lay.addWidget(self.fit)
        self.dither = QCheckBox('Dither when reducing colours')
        lay.addWidget(self.dither)
        for text, fn in (('Export as PNG…', self.export), ('Replace with image…', self.replace), ('Revert this bitmap', self.revert),
                         ('Close', self.accept)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            lay.addWidget(b)
        self.refresh()

    def refresh(self):
        d = self.tab.bset.info(self.index)
        self.info.setText('%dx%d, %d colours%s%s' % (d['src_w'], d['src_h'], d['ncol'],
                                                     '  - shared with ' + ', '.join('#%d' % s for s in d['shared_with']) if d['shared_with'] else '',
                                                     '  - MODIFIED' if d['modified'] else ''))
        png = os.path.join(self.tab.win.workdir, 'cur_%d.png' % self.index)
        self.tab.bset.export_png(self.index, png, True, 'auto')
        pm = QPixmap(png)
        self.img.setPixmap(pm.scaled(self.img.width() or 300, 320, Qt.KeepAspectRatio, Qt.FastTransformation))

    def export(self):
        png = os.path.join(self.tab.win.workdir, 'cur_%d.png' % self.index)
        self.tab.bset.export_png(self.index, png, True, 'auto')
        self.tab.deliver(png, 'bitmap_%d.png' % self.index)

    def replace(self):
        try:
            p = aio.import_file(self, self.tab.win.workdir, 'Choose image', ['.png', '.jpg', '.jpeg', '.gif', '.webp'], '.png')
        except Exception as e:                              # noqa: BLE001
            return self.tab.win.error('Could not open the image:\n%s' % e)
        if not p:
            return
        try:
            self.tab.bset.replace(self.index, p, self.fit.currentData(), self.dither.isChecked(), 'auto')
        except Exception as e:                              # noqa: BLE001
            traceback.print_exc()
            return self.tab.win.error('Could not replace the bitmap:\n%s' % e)
        self.tab.win.note('Bitmap #%d replaced (in memory - tap "Save modified PCK")' % self.index)
        self.tab.refresh_item(self.index)
        self.tab._dirty()
        self.refresh()

    def revert(self):
        if self.tab.bset.revert(self.index):
            self.tab.refresh_item(self.index)
            self.tab._dirty()
            self.refresh()


class ColorBtn(QPushButton):
    def __init__(self, label):
        super().__init__()
        self.label, self.rgb = label, None
        self.clicked.connect(self._pick)
        self.set_rgb(None)

    def set_rgb(self, rgb):
        self.rgb = rgb
        if rgb:
            c = QColor(*rgb)
            fg = '#000' if c.lightness() > 140 else '#fff'
            self.setText('%s   #%02x%02x%02x' % (self.label, *rgb))
            self.setStyleSheet('background:%s;color:%s;' % (c.name(), fg))
        else:
            self.setText('%s   (not found)' % self.label)
            self.setStyleSheet('')
        self.setEnabled(rgb is not None)

    def _pick(self):
        c = QColorDialog.getColor(QColor(*self.rgb), self, self.label)
        if c.isValid():
            self.set_rgb((c.red(), c.green(), c.blue()))


class LoadingPage(ToolPage):
    def __init__(self, win):
        super().__init__(win, 'Loading screen', 'Recolour a loading_*.pck / loadscreen_*.pck and optionally swap its artwork.')
        self.orig = {}
        self.src = self.add(FilePick(win, 'Choose loading .pck…', ['.pck'], '.pck'))
        self.status = self.add(hint(''))
        self.bar, self.text, self.tint = (self.add(ColorBtn(n)) for n in ('Loader bar', 'Big text', 'Strip tint'))
        self.art = self.add(QLabel(alignment=Qt.AlignCenter))
        self.art.setMinimumHeight(140)
        self.img = self.add(FilePick(win, 'Replacement artwork (optional)…', ['.png', '.jpg', '.jpeg', '.gif', '.webp'], '.png'))
        self.fit = self.add(QComboBox())
        for lbl, v in (('Crop to fill', 'cover'), ('Stretch', 'stretch'), ('Letterbox', 'contain')):
            self.fit.addItem(lbl, v)
        self.dither = self.add(QCheckBox('Dither'))
        self.prev = self.add(QPushButton('Update preview'))
        self.prev.clicked.connect(self.preview)
        self.go = self.add(QPushButton('Apply and save PCK'))
        self.go.setObjectName('primary')
        self.go.clicked.connect(self.save)
        for w in (self.prev, self.go, self.img.btn, self.fit, self.dither):
            w.setEnabled(False)
        self.src.picked.connect(self.scan)
        self.finish()

    def scan(self, path):
        self.win.run_job(lambda: ops.load_scan(path), self._scanned, 'Reading…')

    def _scanned(self, ok, s):
        if not ok:
            return
        self.status.setText(s['text'])
        for b, k in ((self.bar, 'bar'), (self.text, 'text'), (self.tint, 'tint')):
            b.set_rgb(s['colors'].get(k))
        has_art = bool(s['art'])
        for w in (self.prev, self.go):
            w.setEnabled(True)
        for w in (self.img.btn, self.fit, self.dither):
            w.setEnabled(has_art)
        self.prev.setEnabled(has_art)
        if has_art:
            self.preview()
        else:
            self.art.setText('(this pck has no loading artwork)')

    def preview(self):
        png, pck, img, fit, dith = self.outpath('load_prev.png'), self.src.path, self.img.path or None, self.fit.currentData(), self.dither.isChecked()

        def done(ok, _r):
            if ok:
                self.art.setPixmap(QPixmap(png).scaled(self.width() - 40, 220, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else:
                self.art.setText('(no artwork preview)')
        self.win.run_job(lambda: ops.load_preview(pck, png, img, fit, True, dith), done, 'Rendering preview…', quiet=True)

    def save(self):
        name = self.stem(self.src.path) + '_edited.pck'
        out, pck = self.outpath(name), self.src.path
        kw = dict(bar=self.bar.rgb, text=self.text.rgb, tint=self.tint.rgb, image=self.img.path or None,
                  fit=self.fit.currentData(), dither=self.dither.isChecked())
        self.win.run_job(lambda: ops.load_edit(pck, out, **kw), lambda ok, _r: ok and self.deliver(out, name), 'Writing PCK…')


class AnimPage(ToolPage):
    def __init__(self, win):
        super().__init__(win, 'Animated background', 'Replace a menu background animation (bg_*.pck) with your own GIF / APNG / animated WebP.')
        self.anims = []
        self.src = self.add(FilePick(win, 'Choose menu .pck…', ['.pck'], '.pck'))
        self.list = self.add(QListWidget())
        self.list.setMinimumHeight(120)
        self.list.setMaximumHeight(200)
        self.gif = self.add(FilePick(win, 'Choose replacement animation…', ['.gif', '.png', '.webp'], '.gif'))
        self.fit = self.add(QComboBox())
        for lbl, v in (('Crop to fill', 'cover'), ('Stretch', 'stretch'), ('Letterbox', 'contain')):
            self.fit.addItem(lbl, v)
        self.length = self.add(QComboBox())
        for lbl, v in (("Play at the animation's own speed", 'timing'), ('Keep the original frame count', 'original'),
                       ('One game frame per image frame', 'frames')):
            self.length.addItem(lbl, v)
        self.dither = self.add(QCheckBox('Dither'))
        self.exp = self.add(QPushButton('Export current animation as GIF'))
        self.exp.clicked.connect(self.export)
        self.go = self.add(QPushButton('Replace animation and save PCK'))
        self.go.setObjectName('primary')
        self.go.clicked.connect(self.replace)
        self.exp.setEnabled(False)
        self.go.setEnabled(False)
        self.src.picked.connect(self.scan)
        self.gif.picked.connect(lambda _: self._buttons())
        self.list.currentRowChanged.connect(lambda _: self._buttons())
        self.finish()

    def scan(self, path):
        self.win.run_job(lambda: ops.anim_scan(path), self._scanned, 'Scanning…')

    def _scanned(self, ok, res):
        if not ok:
            return
        self.anims = res
        self.list.clear()
        for a in res:
            self.list.addItem(a['text'])
        if res:
            self.list.setCurrentRow(0)
        else:
            self.win.note('No frame animation found in this pck')
        self._buttons()

    def _buttons(self):
        sel = self.list.currentRow() >= 0
        self.exp.setEnabled(sel)
        self.go.setEnabled(sel and bool(self.gif.path))

    def _sprite(self):
        return self.anims[self.list.currentRow()]['sprite']

    def export(self):
        name, out, pck, sp = self.stem(self.src.path) + '_anim.gif', self.outpath('anim_cur.gif'), self.src.path, self._sprite()
        self.win.run_job(lambda: ops.anim_export_gif(pck, sp, out), lambda ok, _r: ok and self.deliver(out, name), 'Exporting GIF…')

    def replace(self):
        name = self.stem(self.src.path) + '_edited.pck'
        out, pck, sp, src = self.outpath(name), self.src.path, self._sprite(), self.gif.path
        fit, ln, dith = self.fit.currentData(), self.length.currentData(), self.dither.isChecked()
        self.win.run_job(lambda: ops.anim_replace(pck, out, sp, src, fit, ln, None, dith),
                         lambda ok, _r: ok and self.deliver(out, name), 'Replacing animation…')


class LogPage(QWidget):
    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 14)
        self.text = QPlainTextEdit(readOnly=True)
        self.text.setMaximumBlockCount(3000)
        clr = QPushButton('Clear')
        clr.clicked.connect(self.text.clear)
        lay.addWidget(self.text)
        lay.addWidget(clr)


# ---------------------------------------------------------------------------------------------------------- window
class MainWindow(QMainWindow):
    TOOLS = [
        ('Loading screen', 'Recolour bar / text, swap artwork', LoadingPage),
        ('Animated background', 'Replace a menu animation with a GIF', AnimPage),
        ('Bitmaps', 'Browse, export and replace textures', BitmapsPage),
        ('PCK → SWF', 'Export a .pck as a Flash movie', PckToSwf),
        ('SWF → PCK', 'Convert an edited SWF back', SwfToPck),
    ]

    def __init__(self, bridge):
        super().__init__()
        self.workdir = tempfile.mkdtemp(prefix='pckswf_')
        self.jobs = []
        self.setWindowTitle('PCK ⇄ SWF')
        root = QWidget()
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        scr = QGuiApplication.primaryScreen()
        g, a = scr.geometry(), scr.availableGeometry()
        v.setContentsMargins(0, max(6, a.top() - g.top()), 0, max(6, g.bottom() - a.bottom()))
        v.setSpacing(0)

        bar = QHBoxLayout()
        bar.setContentsMargins(10, 4, 10, 4)
        self.back = QPushButton('‹ Back')
        self.back.setObjectName('nav')
        self.back.clicked.connect(self.go_home)
        self.title = QLabel('PCK ⇄ SWF')
        self.title.setObjectName('title')
        self.logbtn = QPushButton('Log')
        self.logbtn.setObjectName('nav')
        self.logbtn.clicked.connect(self.toggle_log)
        bar.addWidget(self.back)
        bar.addWidget(self.title, 1)
        bar.addWidget(self.logbtn)
        v.addLayout(bar)
        self.busy = QProgressBar()
        self.busy.setTextVisible(False)
        self.busy.setRange(0, 1)
        self.busy.setFixedHeight(6)
        v.addWidget(self.busy)

        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)
        self.status = QLabel('')
        self.status.setObjectName('hint')
        self.status.setContentsMargins(14, 4, 14, 6)
        self.status.setWordWrap(True)
        v.addWidget(self.status)

        home = QScrollArea()
        home.setWidgetResizable(True)
        hb = QWidget()
        hl = QVBoxLayout(hb)
        hl.setContentsMargins(14, 10, 14, 24)
        hl.setSpacing(12)
        self.stack.addWidget(home)
        home.setWidget(hb)
        self.pages = {}
        for title, sub, cls in self.TOOLS:
            page = cls(self)
            self.pages[title] = self.stack.addWidget(page)
            b = QPushButton('%s\n%s' % (title, sub))
            b.setObjectName('card')
            b.clicked.connect(lambda _=False, t=title: self.open_tool(t))
            hl.addWidget(b)
        hl.addStretch(1)
        self.logpage = LogPage()
        self.log_index = self.stack.addWidget(self.logpage)
        bridge.line.connect(self.logpage.text.appendPlainText)
        self._prev = 0
        self.go_home()

    # navigation
    def open_tool(self, title):
        self.stack.setCurrentIndex(self.pages[title])
        self.title.setText(title)
        self.back.setVisible(True)

    def go_home(self):
        self.stack.setCurrentIndex(0)
        self.title.setText('PCK ⇄ SWF')
        self.back.setVisible(False)
        self.status.setText('')

    def toggle_log(self):
        if self.stack.currentIndex() == self.log_index:
            self.stack.setCurrentIndex(self._prev)
            self.title.setText(self._prev_title)
            self.back.setVisible(self._prev != 0)
        else:
            self._prev, self._prev_title = self.stack.currentIndex(), self.title.text()
            self.stack.setCurrentIndex(self.log_index)
            self.title.setText('Log')
            self.back.setVisible(True)

    def keyPressEvent(self, e):                              # Android back button
        if e.key() in (Qt.Key_Back, Qt.Key_Escape) and self.stack.currentIndex() != 0:
            if self.stack.currentIndex() == self.log_index:
                return self.toggle_log()
            return self.go_home()
        super().keyPressEvent(e)

    # feedback
    def note(self, text):
        self.status.setText(text)
        print(text)

    def error(self, text):
        print('ERROR:', text)
        QMessageBox.warning(self, 'Problem', text)

    def run_job(self, fn, done=None, what='Working…', quiet=False):
        self.busy.setRange(0, 0)
        if not quiet:
            self.status.setText(what)
        self.setEnabled(False)
        job = Job(fn)
        self.jobs.append(job)

        def fin(ok, res):
            self.busy.setRange(0, 1)
            self.setEnabled(True)
            if not ok and not quiet:
                self.status.setText('Failed')
                self.error('%s\n\n(see Log for details)' % res)
            elif ok and not quiet:
                self.status.setText('Done')
            if done:
                done(ok, res)
            if job in self.jobs:
                self.jobs.remove(job)
        job.finished_ok.connect(fin)
        job.start()

    def closeEvent(self, e):
        shutil.rmtree(self.workdir, ignore_errors=True)
        super().closeEvent(e)


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)
    bridge = LogBridge()
    sys.stdout = LogStream(bridge, sys.__stdout__)
    sys.stderr = LogStream(bridge, sys.__stderr__)
    win = MainWindow(bridge)
    win.show()
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
