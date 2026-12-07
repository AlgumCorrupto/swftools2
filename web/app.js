/* PCK <-> SWF web app. All work happens in worker.js (Pyodide); this file is only UI. */
'use strict';

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

// ------------------------------------------------------------------------------------------------ engine
const worker = new Worker('worker.js');
const pending = new Map();
let nextId = 1, nextFile = 1, busy = 0, engineReady = false;

const engine = $('#engine');
function setEngine(text, cls) { engine.textContent = text; engine.className = 'chip ' + cls; }
setEngine('Starting…', 'chip-wait');

worker.onmessage = ({ data: m }) => {
  if (m.type === 'status') setEngine(m.text, 'chip-wait');
  else if (m.type === 'log') log(m.text);
  else if (m.type === 'ready') { engineReady = true; setEngine('Ready', 'chip-ok'); }
  else if (m.type === 'boot-error') {
    setEngine('Engine failed', 'chip-err');
    log('ENGINE ERROR: ' + m.text);
    note('Could not start the Python engine: ' + m.text + '  (needs an internet connection the first time, or a local web/pyodide copy; see README)', 'err');
    for (const p of pending.values()) p.reject(new Error(m.text));
    pending.clear();
  } else if (m.type === 'done') {
    const p = pending.get(m.id);
    pending.delete(m.id);
    if (!p) return;
    if (m.ok) p.resolve({ result: m.result, outputs: m.outputs || {} });
    else p.reject(new Error(m.error));
  }
};
worker.onerror = e => { setEngine('Engine failed', 'chip-err'); log('WORKER ERROR: ' + e.message); };

/** run a Python tool; resolves {result, outputs:{relative path: ArrayBuffer}} */
function call(tool, args) {
  return new Promise((resolve, reject) => {
    const id = nextId++;
    pending.set(id, { resolve, reject });
    worker.postMessage({ type: 'call', id, tool, args });
  });
}

/** put raw bytes into the worker's file system; returns the name tools refer to it by */
function put(buffer, ext) {
  const name = `f${nextFile++}${ext || ''}`;
  worker.postMessage({ type: 'put', name, buffer }, [buffer]);
  return name;
}

/** run a job with the busy indicator and error reporting; resolves undefined on failure */
async function run(label, fn) {
  if (busy) return;
  busy++;
  $('#bar').classList.add('on');
  document.body.setAttribute('aria-busy', 'true');
  if (label) note(label + (engineReady ? '' : ' (waiting for the engine to start…)'));
  try {
    const r = await fn();
    note('');
    return r;
  } catch (e) {
    log('ERROR: ' + e.message);
    note(e.message + '  (see Log)', 'err');
  } finally {
    busy--;
    if (!busy) { $('#bar').classList.remove('on'); document.body.removeAttribute('aria-busy'); }
  }
}

// ------------------------------------------------------------------------------------------------ small UI helpers
let noteTimer = 0;
function note(text, kind) {
  const el = $('#note');
  clearTimeout(noteTimer);
  el.textContent = text || '';
  el.className = 'note' + (kind ? ' ' + kind : '');
  if (kind === 'ok') noteTimer = setTimeout(() => note(''), 6000);
}
$('#note').addEventListener('click', () => note(''));

const logText = $('#logText');
function log(text) {
  logText.textContent += text + '\n';
  if (logText.textContent.length > 300000) logText.textContent = logText.textContent.slice(-200000);
  logText.scrollTop = logText.scrollHeight;
}
function toggleLog(open) {
  const box = $('#log');
  box.hidden = open === undefined ? !box.hidden : !open;
  $('#logBtn').setAttribute('aria-expanded', String(!box.hidden));
}
$('#logBtn').onclick = () => toggleLog();
$('#logClose').onclick = () => toggleLog(false);
$('#logClear').onclick = () => { logText.textContent = ''; };

function blobURL(buffer, type) { return URL.createObjectURL(new Blob([buffer], { type })); }

function download(buffer, name, type) {
  const url = blobURL(buffer, type || 'application/octet-stream');
  const a = Object.assign(document.createElement('a'), { href: url, download: name });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
  note('Downloaded ' + name, 'ok');
}

const stem = name => (name || 'out').replace(/\.[^.]*$/, '').replace(/[^\w.\- ]+/g, '_') || 'out';
const kb = n => n < 1024 * 1024 ? Math.max(1, Math.round(n / 1024)) + ' KB' : (n / 1048576).toFixed(1) + ' MB';
const hex = rgb => '#' + rgb.map(v => v.toString(16).padStart(2, '0')).join('');
const unhex = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));

// ------------------------------------------------------------------------------------------------ file slots
/** slots[name] = {fs, name, size, file} once a file was chosen; onFile[name](slot | null) is called on change */
const slots = {}, onFile = {};

function buildSlot(el) {
  const id = el.dataset.slot;
  el.classList.add('drop');
  el.innerHTML = '<div><div class="label"></div><div class="name sub">or drop a file here</div></div>' +
                 '<input type="file"><button type="button" class="ghost x" hidden aria-label="Remove file">✕</button>';
  const input = $('input', el), label = $('.label', el), sub = $('.name', el), x = $('.x', el);
  input.accept = el.dataset.accept || '';
  label.textContent = el.dataset.label || 'Choose file';
  const idle = 'or drop a file here';

  async function take(file) {
    if (!file) return;
    const buffer = await file.arrayBuffer();
    const m = /\.[^.]*$/.exec(file.name);
    slots[id] = { fs: put(buffer, m ? m[0].toLowerCase() : ''), name: file.name, size: file.size, file };
    sub.textContent = `${file.name}  (${kb(file.size)})`;
    el.classList.add('has');
    x.hidden = false;
    onFile[id] && onFile[id](slots[id]);
  }
  function clear() {
    delete slots[id];
    input.value = '';
    sub.textContent = idle;
    el.classList.remove('has');
    x.hidden = true;
    onFile[id] && onFile[id](null);
  }
  input.onchange = () => take(input.files[0]);
  x.onclick = e => { e.preventDefault(); e.stopPropagation(); clear(); };
  el.addEventListener('dragover', e => { e.preventDefault(); el.classList.add('over'); });
  el.addEventListener('dragleave', () => el.classList.remove('over'));
  el.addEventListener('drop', e => { e.preventDefault(); el.classList.remove('over'); take(e.dataTransfer.files[0]); });
  el.clearSlot = clear;
}
$$('.file[data-slot]').forEach(buildSlot);

// ------------------------------------------------------------------------------------------------ navigation
const TOOLS = [
  ['loading', 'Loading screen'], ['anim', 'Animated background'], ['bitmaps', 'Bitmaps'], ['view', 'Preview PCK'], ['p2s', 'PCK → SWF'], ['s2p', 'SWF → PCK'],
];
const nav = $('#nav');
for (const [id, title] of TOOLS) {
  const b = document.createElement('button');
  b.textContent = title;
  b.dataset.tool = id;
  b.onclick = () => { location.hash = id; };
  nav.appendChild(b);
}
function route() {
  const id = TOOLS.some(t => t[0] === location.hash.slice(1)) ? location.hash.slice(1) : TOOLS[0][0];
  $$('.tool').forEach(s => { s.hidden = s.id !== 't-' + id; });
  $$('button', nav).forEach(b => (b.dataset.tool === id ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current')));
  note('');
}
addEventListener('hashchange', route);
route();

// ------------------------------------------------------------------------------------------------ frame overlay (SVG -> PNG in the browser; no cairosvg needed)
async function svgToPng(text, w = 512, h = 256) {
  const doc = new DOMParser().parseFromString(text, 'image/svg+xml');
  const svg = doc.documentElement;
  if (svg.localName !== 'svg' || doc.querySelector('parsererror')) throw new Error('That file is not a valid SVG.');
  const ow = parseFloat(svg.getAttribute('width')), oh = parseFloat(svg.getAttribute('height'));
  if (!svg.getAttribute('viewBox') && ow > 0 && oh > 0) svg.setAttribute('viewBox', `0 0 ${ow} ${oh}`);
  svg.setAttribute('width', w);
  svg.setAttribute('height', h);
  svg.setAttribute('preserveAspectRatio', 'none');                      // the whole viewBox is stretched to the artwork, like the desktop tool
  const url = blobURL(new XMLSerializer().serializeToString(svg), 'image/svg+xml');
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const c = Object.assign(document.createElement('canvas'), { width: w, height: h });
    c.getContext('2d').drawImage(img, 0, 0, w, h);
    const blob = await new Promise(res => c.toBlob(res, 'image/png'));
    return await blob.arrayBuffer();
  } finally { URL.revokeObjectURL(url); }
}

let builtinFrame = null;
/** name of the frame image in the worker's file system, or null for "no frame" */
async function frameArg() {
  const mode = $('#load-frame').value;
  if (!mode) return null;
  if (mode === 'builtin') {
    if (!builtinFrame) {
      const res = await fetch('frame.svg');
      if (!res.ok) throw new Error('frame.svg is missing from the site.');
      builtinFrame = put(await svgToPng(await res.text()), '.png');
    }
    return builtinFrame;
  }
  const s = slots.loadframe;
  if (!s) throw new Error('Choose a frame file first (or set Frame to None).');
  if (/\.svg$/i.test(s.name)) {
    if (!s.png) s.png = put(await svgToPng(await s.file.text()), '.png');
    return s.png;
  }
  return s.fs;
}

// ------------------------------------------------------------------------------------------------ Loading screen
const LOAD = { orig: {}, hasArt: false, prevURL: '' };
const colorKeys = ['bar', 'text', 'tint'];

function loadReset() {
  LOAD.orig = {}; LOAD.hasArt = false;
  $('#load-status').hidden = true;
  $('#load-prev-box').hidden = true;
  $('#load-art').disabled = true;
  $('#load-go').disabled = true;
  $('#load-art-png').disabled = true;
  for (const k of colorKeys) { $('#c-' + k).disabled = true; $('#h-' + k).textContent = 'not found'; }
}
loadReset();
colorKeys.forEach(k => { $('#c-' + k).oninput = e => { $('#h-' + k).textContent = e.target.value; }; });

onFile.load = async f => {
  loadReset();
  if (!f) return;
  const s = await run('Reading…', () => call('load_scan', { pck: f.fs }));
  if (!s) return;
  const r = s.result;
  $('#load-status').textContent = r.text;
  $('#load-status').hidden = false;
  for (const k of colorKeys) {
    const c = r.colors && r.colors[k];
    if (c) { LOAD.orig[k] = hex(c); $('#c-' + k).value = hex(c); $('#h-' + k).textContent = hex(c); $('#c-' + k).disabled = false; }
  }
  LOAD.hasArt = !!r.art;
  $('#load-art').disabled = !LOAD.hasArt;
  $('#load-go').disabled = false;
  $('#load-art-png').disabled = !LOAD.hasArt;
  if (LOAD.hasArt) loadPreview();
  else note('This pck has no loading artwork.');
};

async function loadPreview() {
  const f = slots.load;
  if (!f || !LOAD.hasArt) return;
  const r = await run('Rendering preview…', async () => call('load_preview', {
    pck: f.fs, image: slots.loadimg ? slots.loadimg.fs : null, fit: $('#load-fit').value,
    dither: $('#load-dither').checked, frame: await frameArg(),
  }));
  if (!r) return;
  if (LOAD.prevURL) URL.revokeObjectURL(LOAD.prevURL);
  LOAD.prevURL = blobURL(r.outputs['load_prev.png'], 'image/png');
  $('#load-prev').src = LOAD.prevURL;
  $('#load-prev-box').hidden = false;
}
$('#load-prevbtn').onclick = loadPreview;
onFile.loadimg = () => loadPreview();
onFile.loadframe = () => { if ($('#load-frame').value === 'custom') loadPreview(); };
$('#load-frame').onchange = e => {
  $('#load-frame-file').hidden = e.target.value !== 'custom';
  if (e.target.value !== 'custom') loadPreview();
};

$('#load-go').onclick = async () => {
  const f = slots.load;
  const args = { pck: f.fs, name: stem(f.name) + '_edited.pck', image: slots.loadimg ? slots.loadimg.fs : null,
                 fit: $('#load-fit').value, dither: $('#load-dither').checked };
  for (const k of colorKeys) {                                          // only what changed is written
    const v = $('#c-' + k).value;
    args[k] = LOAD.orig[k] && v !== LOAD.orig[k] ? unhex(v) : null;
  }
  const r = await run('Writing PCK…', async () => { args.frame = await frameArg(); return call('load_edit', { ...args, preview: true }); });
  if (r) { showPrev('load', r.outputs); download(r.outputs[args.name], args.name); }
};
$('#load-art-png').onclick = async () => {
  const f = slots.load, name = stem(f.name) + '_art.png';
  const r = await run('Exporting artwork…', () => call('load_export_art', { pck: f.fs, name }));
  if (r) download(r.outputs[name], name, 'image/png');
};

// ------------------------------------------------------------------------------------------------ Animated background
const ANIM = { list: [], sel: -1 };
function animButtons() {
  $('#anim-exp').disabled = ANIM.sel < 0;
  $('#anim-go').disabled = !(ANIM.sel >= 0 && slots.animsrc);
}
onFile.anim = async f => {
  ANIM.list = []; ANIM.sel = -1;
  $('#anim-list').hidden = true;
  $('#anim-list').textContent = '';
  animButtons();
  if (!f) return;
  const r = await run('Scanning…', () => call('anim_scan', { pck: f.fs }));
  if (!r) return;
  ANIM.list = r.result.anims;
  if (!ANIM.list.length) return note('No frame animation found in this pck.');
  const box = $('#anim-list');
  ANIM.list.forEach((a, i) => {
    const lab = document.createElement('label');
    lab.className = 'choice';
    const inp = Object.assign(document.createElement('input'), { type: 'radio', name: 'anim', checked: i === 0 });
    inp.onchange = () => { ANIM.sel = i; animButtons(); };
    const txt = document.createElement('span');
    txt.textContent = a.text;
    txt.style.whiteSpace = 'pre-wrap';
    lab.append(inp, txt);
    box.appendChild(lab);
  });
  box.hidden = false;
  ANIM.sel = 0;
  animButtons();
};
onFile.animsrc = async f => {
  const info = $('#anim-src-info');
  info.hidden = true;
  animButtons();
  if (!f) return;
  const r = await run('', () => call('anim_source_info', { src: f.fs }));
  if (r) { info.textContent = `${r.result.frames} frame(s), ${(r.result.ms / 1000).toFixed(2)} s`; info.hidden = false; }
};
$('#anim-exp').onclick = async () => {
  const f = slots.anim, name = stem(f.name) + '_anim.gif';
  const r = await run('Exporting GIF…', () => call('anim_export_gif', { pck: f.fs, sprite: ANIM.list[ANIM.sel].sprite, name }));
  if (r) download(r.outputs[name], name, 'image/gif');
};
$('#anim-go').onclick = async () => {
  const f = slots.anim, name = stem(f.name) + '_edited.pck';
  const r = await run('Replacing animation…', () => call('anim_replace', {
    pck: f.fs, name, sprite: ANIM.list[ANIM.sel].sprite, src: slots.animsrc.fs,
    fit: $('#anim-fit').value, length: $('#anim-len').value, dither: $('#anim-dither').checked, preview: true,
  }));
  if (r) { showPrev('anim', r.outputs); download(r.outputs[name], name); }
};

// ------------------------------------------------------------------------------------------------ Bitmaps
const BM = { rows: [], labels: {}, modified: [], thumbs: {}, cur: -1, curURL: '', curBuf: null };

function bmApply(res, outputs) {
  BM.rows = res.rows; BM.labels = res.labels; BM.modified = res.modified;
  for (const [rel, buf] of Object.entries(outputs || {})) {
    const m = /^thumbs\/(\d+)\.png$/.exec(rel);
    if (!m) continue;
    if (BM.thumbs[m[1]]) URL.revokeObjectURL(BM.thumbs[m[1]]);
    BM.thumbs[m[1]] = blobURL(buf, 'image/png');
  }
  bmRender();
}
function bmRender() {
  const grid = $('#bm-grid');
  grid.textContent = '';
  for (const d of BM.rows) {
    const t = document.createElement('div');
    t.className = 'tile' + (d.ok ? '' : ' bad') + (BM.modified.includes(d.index) ? ' mod' : '');
    t.setAttribute('role', 'listitem');
    const th = document.createElement('div');
    th.className = 'th checker';
    if (d.ok && BM.thumbs[d.index]) {
      const img = document.createElement('img');
      img.src = BM.thumbs[d.index]; img.alt = '';
      th.appendChild(img);
    } else th.textContent = d.ok ? '…' : 'unsupported';
    const cap = document.createElement('div');
    cap.textContent = `#${d.index}${d.ok ? '  ' + d.src_w + '×' + d.src_h : ''}${BM.modified.includes(d.index) ? ' *' : ''}`;
    t.append(th, cap);
    if (d.ok) { t.tabIndex = 0; t.onclick = () => bmOpen(d.index); t.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); bmOpen(d.index); } }; }
    grid.appendChild(t);
  }
  $('#bm-empty').hidden = BM.rows.length > 0 || !slots.bm;
  $('#bm-save').disabled = !BM.modified.length;
  $('#bm-revert').disabled = !BM.modified.length;
}

onFile.bm = async f => {
  Object.values(BM.thumbs).forEach(u => URL.revokeObjectURL(u));
  Object.assign(BM, { rows: [], labels: {}, modified: [], thumbs: {} });
  bmRender();
  if (!f) return;
  const r = await run('Reading bitmaps…', () => call('bitmap_open', { pck: f.fs }));
  if (r) bmApply(r.result, r.outputs);
};

const dlg = $('#bm-dialog');
async function bmShow() {
  const i = BM.cur;
  $('#bm-title').textContent = 'Bitmap #' + i;
  const d = BM.rows.find(r => r.index === i);
  $('#bm-info').textContent = (BM.labels[i] || '') + (BM.modified.includes(i) ? '   — MODIFIED' : '') +
    (d && d.ncol ? '' : '');
  const r = await run('', () => call('bitmap_png', { index: i, name: `bitmap_${i}.png` }));
  if (!r) return;
  BM.curBuf = r.outputs[`bitmap_${i}.png`];
  if (BM.curURL) URL.revokeObjectURL(BM.curURL);
  BM.curURL = blobURL(BM.curBuf, 'image/png');
  $('#bm-img').src = BM.curURL;
}
async function bmOpen(i) {
  BM.cur = i;
  $('#bm-img').removeAttribute('src');
  dlg.showModal();
  bmShow();
}
dlg.addEventListener('close', () => { if (BM.curURL) URL.revokeObjectURL(BM.curURL); BM.curURL = ''; BM.curBuf = null; });
$('#bm-export').onclick = () => BM.curBuf && download(BM.curBuf.slice(0), `${stem(slots.bm.name)}_bitmap_${BM.cur}.png`, 'image/png');
$('#bm-replace').onclick = () => $('#bm-file').click();
$('#bm-file').onchange = async e => {
  const file = e.target.files[0];
  e.target.value = '';
  if (!file) return;
  const img = put(await file.arrayBuffer(), (/\.[^.]*$/.exec(file.name) || [''])[0].toLowerCase());
  const r = await run('Replacing bitmap…', () => call('bitmap_replace', { index: BM.cur, image: img, fit: $('#bm-fit').value, dither: $('#bm-dither').checked }));
  if (r) { bmApply(r.result, r.outputs); await bmShow(); note(`Bitmap #${BM.cur} replaced in memory. Use “Download modified PCK” to keep it.`, 'ok'); }
};
$('#bm-revert1').onclick = async () => {
  const r = await run('', () => call('bitmap_revert', { index: BM.cur }));
  if (r) { bmApply(r.result, r.outputs); await bmShow(); }
};
$('#bm-revert').onclick = async () => {
  const r = await run('', () => call('bitmap_revert_all', {}));
  if (r) bmApply(r.result, r.outputs);
};
$('#bm-save').onclick = async () => {
  const name = stem(slots.bm.name) + '_edited.pck';
  const r = await run('Saving PCK…', () => call('bitmap_save', { name, preview: true }));
  if (r) { showPrev('bm', r.outputs); download(r.outputs[name], name); }
};

// ------------------------------------------------------------------------------------------------ PCK -> SWF, SWF -> PCK
/** show outputs['preview.swf'] (made by the tool when preview:true) in the panel '#<id>-prev' */
function showPrev(id, outputs) {
  const buf = outputs['preview.swf'];
  $('#' + id + '-prev').hidden = !buf;
  if (buf) previewSwf($('#' + id + '-frame'), buf);
  else note('Saved, but the Ruffle preview could not be built (see Log).', 'err');
}

/** show `buffer` (an SWF) in the Ruffle iframe `frame`; preview.html loads Ruffle and waits for the bytes */
const ready = new WeakSet();
function previewSwf(frame, buffer) {
  const send = () => frame.contentWindow.postMessage({ type: 'swf', buffer: buffer.slice(0) }, '*');
  if (ready.has(frame)) return send();
  frame.dataset.pending = '1';
  frame._send = send;
  if (!frame.getAttribute('src')) frame.src = 'preview.html';
}
addEventListener('message', e => {
  if (!e.data || e.data.type !== 'preview-ready') return;
  for (const fr of $$('.ruffle iframe')) if (fr.contentWindow === e.source) { ready.add(fr); if (fr._send) { fr._send(); fr._send = null; } }
});

onFile.p2s = f => { $('#p2s-prev').hidden = true; $('#p2s-go').disabled = !f; };
$('#p2s-go').onclick = async () => {
  const f = slots.p2s, name = stem(f.name) + '.swf';
  const r = await run('Converting to SWF…', () => call('pck_to_swf', {
    pck: f.fs, name, compress: $('#p2s-zlib').checked, font: slots.p2sfont ? slots.p2sfont.fs : null,
  }));
  if (r) {
    $('#p2s-prev').hidden = false;
    previewSwf($('#p2s-frame'), r.outputs[name]);
    download(r.outputs[name], name, 'application/x-shockwave-flash');
  }
};
onFile.s2p = f => { $('#s2p-go').disabled = !f; $('#s2p-prev').disabled = !f; $('#s2p-prevbox').hidden = true; };
$('#s2p-prev').onclick = async () => {
  $('#s2p-prevbox').hidden = false;
  previewSwf($('#s2p-frame'), await slots.s2p.file.arrayBuffer());
};
$('#s2p-go').onclick = async () => {
  const f = slots.s2p, name = stem(f.name) + '.pck';
  const r = await run('Converting to PCK…', () => call('swf_to_pck', {
    swf: f.fs, name, template: slots.s2ptpl ? slots.s2ptpl.fs : null, force: $('#s2p-force').checked,
  }));
  if (r) download(r.outputs[name], name);
};

// ------------------------------------------------------------------------------------------------ Preview PCK
let viewSwf = null;
async function viewRun() {
  const f = slots.view;
  if (!f) return;
  const r = await run('Building preview…', () => call('preview_pck', { pck: f.fs, name: 'preview.swf', font: slots.viewfont ? slots.viewfont.fs : null }));
  if (!r) return;
  viewSwf = r.outputs['preview.swf'];
  $('#view-dl').disabled = false;
  $('#view-prev').hidden = false;
  previewSwf($('#view-frame'), viewSwf);
}
onFile.view = f => { viewSwf = null; $('#view-go').disabled = !f; $('#view-dl').disabled = true; $('#view-prev').hidden = true; if (f) viewRun(); };
onFile.viewfont = () => { if (slots.view) viewRun(); };
$('#view-go').onclick = viewRun;
$('#view-dl').onclick = () => viewSwf && download(viewSwf.slice(0), stem(slots.view.name) + '_preview.swf', 'application/x-shockwave-flash');
