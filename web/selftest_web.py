#!/usr/bin/env python3
"""Exercise web/py/webapi.py with a normal CPython (the same code Pyodide runs).  python3 web/selftest_web.py"""
import os, sys, json, tempfile, zipfile, shutil, importlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
lib = tempfile.mkdtemp(prefix='pylib_')
work = tempfile.mkdtemp(prefix='work_')
zipfile.ZipFile(os.path.join(HERE, 'pylib.zip')).extractall(lib)       # test the packed library, not the repo checkout
os.environ['PCKSWF_WORK'] = work
sys.path.insert(0, lib)
import webapi                                                           # noqa: E402
assert os.path.dirname(os.path.abspath(webapi.__file__)) == lib


def call(_tool, **kw):
    r = json.loads(webapi.call(_tool, json.dumps(kw)))
    assert r['ok'], r
    return r['result']


def put(name, data):
    os.makedirs(os.path.join(work, 'in'), exist_ok=True)
    open(os.path.join(work, 'in', name), 'wb').write(data)


def get(name):
    return open(os.path.join(work, 'out', name), 'rb').read()


# the bundled example SWF carries its original pck -> swf_to_pck needs no template
put('legal.swf', open(os.path.join(ROOT, 'examples', 'legal_pck_fixed.swf'), 'rb').read())
r = call('swf_to_pck', swf='legal.swf', name='legal.pck'); assert r['files'] == ['legal.pck']
pck = get('legal.pck'); print('swf -> pck', len(pck))
put('legal.pck', pck)

call('reset')
r = call('pck_to_swf', pck='legal.pck', name='legal.swf', compress=True); swf = get('legal.swf'); print('pck -> swf', len(swf))
assert swf[:3] in (b'CWS', b'FWS')
put('rt.swf', swf)
call('swf_to_pck', swf='rt.swf', name='rt.pck'); assert get('rt.pck') == pck, 'round trip must be byte identical'
print('round trip identical')

r = call('bitmap_open', pck='legal.pck'); print('bitmaps', len(r['rows']), 'thumbs', len(r['files']))
assert r['rows'] and r['files']
ok = [d for d in r['rows'] if d['ok']]
i = ok[0]['index']
call('bitmap_png', index=i, name='b.png'); png = get('b.png'); assert png[:4] == b'\x89PNG'
put('new.png', png)
r = call('bitmap_replace', index=i, image='new.png', fit='cover', dither=False); assert r['modified'] == [i]
call('bitmap_save', name='edited.pck'); assert len(get('edited.pck')) == len(pck)
r = call('bitmap_revert', index=i); assert r['modified'] == []
r = call('bitmap_revert_all'); assert r['modified'] == []
r = call('bitmap_save', name='e2.pck', preview=True); assert r['files'] == ['e2.pck', 'preview.swf'], r
assert get('preview.swf')[:3] in (b'FWS', b'CWS')
r = call('preview_pck', pck='legal.pck', name='preview.swf'); assert r['files'] == ['preview.swf']
print('previews ok')
print('bitmaps ok')

for tool, kw in (('load_scan', dict(pck='legal.pck')), ('anim_scan', dict(pck='legal.pck'))):
    try:
        print(tool, str(call(tool, **kw))[:120])
    except AssertionError as e:                                        # legal.pck is neither a loading nor a menu pck
        print(tool, 'refused as expected:', str(e)[:100])

bad = json.loads(webapi.call('load_scan', json.dumps(dict(pck='missing.pck'))))
assert not bad['ok'] and bad['error']
print('errors reported as JSON: ok')
shutil.rmtree(lib); shutil.rmtree(work)
print('ALL OK')
