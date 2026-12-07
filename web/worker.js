/* Web Worker: loads Pyodide + the PCK <-> SWF Python library and runs tool calls off the UI thread.
 *
 * main -> worker   {type:'put',  name, buffer}                 store an uploaded file as /work/in/<name>
 *                  {type:'call', id, tool, args}               run webapi.call(tool, args)
 * worker -> main   {type:'status', text} {type:'log', text} {type:'ready'} {type:'boot-error', text}
 *                  {type:'done', id, ok, result|error, outputs:{relative path: ArrayBuffer}}
 */
'use strict';

// Pyodide is loaded from a local copy when web/pyodide/ exists (see README), otherwise from the jsDelivr CDN.
// Versions are tried in order (all have Pillow, NumPy and fontTools); the first one that downloads is used.
const PYODIDE_VERSIONS = ['0.27.7', '0.26.4', '0.25.1'];
const cdn = v => `https://cdn.jsdelivr.net/pyodide/v${v}/full/`;
const PACKAGES = ['pillow', 'numpy', 'fonttools'];
const WORK = '/work';

let py = null, api = null;
const queue = [];

const post = (msg, transfer) => self.postMessage(msg, transfer || []);
const status = text => post({ type: 'status', text });

async function exists(url) {                          // a real file, not a host's catch-all HTML page
  try { const r = await fetch(url); return r.ok && /json|javascript/.test(r.headers.get('content-type') || ''); } catch (_) { return false; }
}

async function boot() {
  if (self.location.protocol === 'file:') throw new Error('this page was opened from a file:// address; browsers block workers there. Serve the folder instead: python3 -m http.server -d web  (then open http://localhost:8000)');
  const bases = [];
  if (await exists('pyodide/pyodide.js') && await exists('pyodide/pyodide-lock.json')) bases.push(new URL('pyodide/', self.location.href).href);
  PYODIDE_VERSIONS.forEach(v => bases.push(cdn(v)));
  status('Loading Python…');
  let base = null;
  for (const b of bases) {
    try { importScripts(b + 'pyodide.js'); base = b; break; } catch (_) { /* try the next one */ }
  }
  if (!base) throw new Error('could not download Python from any of: ' + bases.join(', ') + ' . Check your connection / ad-blocker, or self-host Pyodide (web/README.md).');
  py = await loadPyodide({ indexURL: base });
  py.setStdout({ batched: s => post({ type: 'log', text: s }) });
  py.setStderr({ batched: s => post({ type: 'log', text: s }) });

  status('Loading Pillow, NumPy, fontTools…');
  try { await py.loadPackage(PACKAGES); }
  catch (e) { throw new Error('could not load ' + PACKAGES.join(', ') + ': ' + (e.message || e)); }

  status('Loading the PCK / SWF library…');
  const res = await fetch('pylib.zip', { cache: 'no-cache' });
  if (!res.ok) throw new Error('pylib.zip not found (run: python3 web/build.py)');
  py.FS.mkdirTree('/lib');
  py.unpackArchive(await res.arrayBuffer(), 'zip', { extractDir: '/lib' });
  py.FS.mkdirTree(WORK + '/in');
  py.FS.mkdirTree(WORK + '/out');
  py.runPython("import sys\nsys.path.insert(0, '/lib')\nimport webapi");
  api = py.pyimport('webapi');
  post({ type: 'ready' });
}

function readOutputs(files) {
  const outputs = {}, transfer = [];
  for (const rel of files || []) {
    const data = py.FS.readFile(`${WORK}/out/${rel}`);
    const buf = data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength);
    outputs[rel] = buf;
    transfer.push(buf);
  }
  return { outputs, transfer };
}

function handle(m) {
  if (m.type === 'put') {
    py.FS.writeFile(`${WORK}/in/${m.name}`, new Uint8Array(m.buffer));
    return;
  }
  if (m.type === 'call') {
    let out;
    try {
      out = JSON.parse(api.call(m.tool, JSON.stringify(m.args || {})));
    } catch (e) {                                   // a crash outside the Python try/except (e.g. MemoryError)
      out = { ok: false, error: String(e && e.message || e) };
    }
    if (!out.ok) return post({ type: 'done', id: m.id, ok: false, error: out.error });
    const { outputs, transfer } = readOutputs(out.result.files);
    out.result.files = Object.keys(outputs);
    // thumbnails etc. that the tool lists under other keys are returned too
    post({ type: 'done', id: m.id, ok: true, result: out.result, outputs }, transfer);
  }
}

self.onmessage = e => {
  if (!py) { queue.push(e.data); return; }
  handle(e.data);
};

boot().then(() => { while (queue.length) handle(queue.shift()); })
      .catch(err => post({ type: 'boot-error', text: String(err && err.message || err) }));
