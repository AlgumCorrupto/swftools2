"""Bridge between the browser (web/worker.js) and the PCK <-> SWF library.

Runs inside Pyodide, but is plain Python: it can be tested with a normal CPython (see web/selftest_web.py).

The worker writes the user's files to  <WORK>/in/<name>  and calls  call(name, json_args).  Every tool function
returns a JSON-able dict; any file it wants delivered to the page is written to  <WORK>/out/  and listed under
'files' (paths relative to <WORK>/out).  stdout/stderr are shown in the page's log panel.
"""
import os, sys, json, shutil, traceback

WORK = os.environ.get('PCKSWF_WORK', '/work')
IN = os.path.join(WORK, 'in')
OUT = os.path.join(WORK, 'out')

import ops                                                   # gui/ops.py, flattened next to this file by build.py


def _in(name):
    """path of an uploaded file (None / '' -> None)"""
    return os.path.join(IN, name) if name else None


def _out(name):
    os.makedirs(os.path.dirname(os.path.join(OUT, name)) or OUT, exist_ok=True)
    return os.path.join(OUT, name)


def _rgb(c):
    return tuple(int(v) for v in c[:3]) if c else None


def _clean(v):
    """make library return values JSON-friendly (tuples -> lists, bytes dropped, unknown objects -> str)"""
    if isinstance(v, dict):
        return {str(k): _clean(x) for k, x in v.items() if not isinstance(x, (bytes, bytearray))}
    if isinstance(v, (list, tuple, set)):
        return [_clean(x) for x in v]
    if isinstance(v, (int, float, str, bool)) or v is None:
        return v
    return str(v)


def reset():
    """forget previous results (uploads are kept until the page replaces them)"""
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT, exist_ok=True)
    return {}


def _preview(pck_path, name='preview.swf'):
    """Ruffle-friendly preview SWF of a pck written to OUT; never fails the calling tool (returns [] on error)"""
    try:
        ops.pck_to_swf(pck_path, _out(name), compress=False, embed=False)
        return [name]
    except Exception as e:                                   # noqa: BLE001
        traceback.print_exc()
        print('preview unavailable: %s' % e)
        return []


def preview_pck(pck, name='preview.swf', font=None):
    out = _out(name)
    ops.pck_to_swf(_in(pck), out, compress=False, embed=False, font=_in(font))
    return dict(files=[name])


# ------------------------------------------------------------------------------------------------ PCK <-> SWF
def pck_to_swf(pck, name, compress=False, font=None):
    out = _out(name)
    ops.pck_to_swf(_in(pck), out, compress=bool(compress), embed=True, font=_in(font))
    return dict(files=[name])


def swf_to_pck(swf, name, template=None, force=False):
    out = _out(name)
    ops.swf_to_pck(_in(swf), out, template=_in(template), force=bool(force))
    return dict(files=[name])


# ------------------------------------------------------------------------------------------------ loading screen
def load_scan(pck):
    return _clean(ops.load_scan(_in(pck)))


def load_preview(pck, image=None, fit='cover', dither=False, frame=None):
    ops.load_preview(_in(pck), _out('load_prev.png'), _in(image), fit, True, bool(dither), 'shared', _in(frame))
    return dict(files=['load_prev.png'])


def load_edit(pck, name, bar=None, text=None, tint=None, image=None, fit='cover', dither=False, frame=None, preview=False):
    out = _out(name)
    ops.load_edit(_in(pck), out, _rgb(bar), _rgb(text), _rgb(tint), _in(image), fit, True, bool(dither), 'shared', _in(frame))
    return dict(files=[name] + (_preview(out) if preview else []))


def load_export_art(pck, name):
    ops.load_export_art(_in(pck), _out(name))
    return dict(files=[name])


# ------------------------------------------------------------------------------------------------ animated backgrounds
def anim_scan(pck):
    return dict(anims=_clean(ops.anim_scan(_in(pck))))


def anim_source_info(src):
    n, ms = ops.anim_source_info(_in(src))
    return dict(frames=n, ms=ms)


def anim_export_gif(pck, sprite, name):
    ops.anim_export_gif(_in(pck), int(sprite), _out(name))
    return dict(files=[name])


def anim_replace(pck, name, sprite, src, fit='cover', length='timing', dither=False, preview=False):
    out = _out(name)
    ops.anim_replace(_in(pck), out, int(sprite), _in(src), fit, length, None, bool(dither))
    return dict(files=[name] + (_preview(out) if preview else []))


# ------------------------------------------------------------------------------------------------ bitmaps (stateful)
_bs = None
_THUMB = 128


def _thumb(i):
    from PIL import Image
    im = _bs.image(i, True, 'auto')
    im.thumbnail((_THUMB, _THUMB), Image.LANCZOS)
    im.save(_out('thumbs/%d.png' % i))
    return 'thumbs/%d.png' % i


def _bm_state(thumbs):
    """listing + the thumbnails to refresh (indices in `thumbs`; None = all)"""
    import pckbitmaps
    rows = _bs.listing()
    files = []
    for d in rows:
        d['modified'] = d['index'] in _bs.snaps
        if d['ok'] and (thumbs is None or d['index'] in thumbs):
            try:
                files.append(_thumb(d['index']))
            except Exception as e:                           # noqa: BLE001
                print('bitmap #%d: %s' % (d['index'], e))
    return dict(rows=_clean(rows), modified=list(_bs.modified), files=files,
                labels={d['index']: pckbitmaps.describe(d) for d in rows})


def bitmap_open(pck):
    global _bs
    import pckbitmaps
    _bs = pckbitmaps.BitmapSet(_in(pck))
    shutil.rmtree(os.path.join(OUT, 'thumbs'), ignore_errors=True)
    r = _bm_state(None)
    print('%d bitmap(s) in %s' % (len(r['rows']), os.path.basename(pck)))
    return r


def bitmap_png(index, name):
    _bs.export_png(int(index), _out(name), True, 'auto')
    return dict(files=[name])


def bitmap_replace(index, image, fit='cover', dither=False):
    _bs.replace(int(index), _in(image), fit, bool(dither), 'auto')
    print('bitmap #%d replaced (in memory)' % int(index))
    return _bm_state({int(index)})


def bitmap_revert(index):
    _bs.revert(int(index))
    return _bm_state({int(index)})


def bitmap_revert_all():
    had = list(_bs.modified)
    _bs.revert_all()
    return _bm_state(set(had))


def bitmap_save(name, preview=False):
    out = _bs.save(_out(name))
    print('wrote %s' % name)
    return dict(files=[name] + (_preview(out) if preview else []))


# ------------------------------------------------------------------------------------------------ dispatcher
TOOLS = {f.__name__: f for f in (
    reset, preview_pck, pck_to_swf, swf_to_pck, load_scan, load_preview, load_edit, load_export_art, anim_scan, anim_source_info,
    anim_export_gif, anim_replace, bitmap_open, bitmap_png, bitmap_replace, bitmap_revert, bitmap_revert_all, bitmap_save)}


def call(name, args_json):
    """entry point for the worker: returns a JSON string {ok, result | error, trace}"""
    os.makedirs(IN, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    try:
        if name not in TOOLS:
            raise ValueError('unknown tool %r' % name)
        res = TOOLS[name](**json.loads(args_json or '{}'))
        return json.dumps(dict(ok=True, result=_clean(res)))
    except Exception as e:                                   # noqa: BLE001
        traceback.print_exc()
        msg = '%s: %s' % (type(e).__name__, e) if str(e) else type(e).__name__
        return json.dumps(dict(ok=False, error=msg))
