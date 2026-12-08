const PYODIDE_VERSION = '0.27.5';
const PYODIDE_BASE_URL = `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`;

let pyodide = null;
let readyPromise = null;

const PYTHON_BRIDGE = `
import contextlib
import io
import json

from motif.ast import DefinitionNode, MetadataNode, TemplateDefinitionNode
from motif.backends.midi import write_midi_file
from motif.backends.text import TextBackend
from motif.cli import _format_default_preview, serialize_error
from motif.compiler import check_program, compile_program
from motif.parser import parse_motif
from motif.theory import PITCH_OFFSETS, SCALES


def _dedupe_diags(diags):
    unique = []
    seen = set()
    for item in diags:
        key = (item.get("filepath"), item.get("severity"), item.get("message"), item.get("line"), item.get("column"))
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def playground_check(code):
    source_path = "<playground>"
    try:
        ast = parse_motif(code, filepath=source_path)
    except Exception as exc:
        return json.dumps({
            "diagnostics": [serialize_error(exc, source_path)],
            "definitions": [],
            "metadata": {},
            "default_target": None,
            "scales": SCALES,
            "pitch_offsets": PITCH_OFFSETS,
        })

    definitions = []
    defined_var_names = []
    metadata = {}
    for idx, stmt in enumerate(ast.statements):
        if isinstance(stmt, MetadataNode) and idx == 0:
            for k, v in stmt.items.items():
                metadata[k] = str(v)
        elif isinstance(stmt, DefinitionNode):
            defined_var_names.append(stmt.name)
            definitions.append({
                "name": stmt.name,
                "type": "variable",
                "line": getattr(stmt, "line", None),
                "column": getattr(stmt, "column", None),
            })
        elif isinstance(stmt, TemplateDefinitionNode):
            entry = {
                "name": stmt.name,
                "type": "template",
                "params": list(stmt.params),
                "line": getattr(stmt, "line", None),
                "column": getattr(stmt, "column", None),
            }
            if stmt.defaults:
                entry["param_defaults"] = {
                    p: _format_default_preview(stmt.defaults[p])
                    for p in stmt.params
                    if p in stmt.defaults
                }
            definitions.append(entry)

    default_target = "main" if "main" in defined_var_names else (defined_var_names[-1] if defined_var_names else None)

    errors = check_program(ast)
    diagnostics = _dedupe_diags([serialize_error(err, source_path) for err in errors])

    return json.dumps({
        "diagnostics": diagnostics,
        "definitions": definitions,
        "metadata": metadata,
        "default_target": default_target,
        "scales": SCALES,
        "pitch_offsets": PITCH_OFFSETS,
    })


def playground_compile(code, target=None):
    source_path = "<playground>"
    try:
        ast = parse_motif(code, filepath=source_path)
    except Exception as exc:
        return {
            "ok": False,
            "diagnostics": [serialize_error(exc, source_path)],
        }

    try:
        target_arg = target if target else None
        struct, state = compile_program(ast, target_var=target_arg)
        midi_buf = io.BytesIO()
        write_midi_file(struct, midi_buf)
        midi_bytes = midi_buf.getvalue()

        text_buf = io.StringIO()
        with contextlib.redirect_stdout(text_buf):
            TextBackend().compile(struct, "-")
        text_output = text_buf.getvalue()
    except Exception as exc:
        return {
            "ok": False,
            "diagnostics": [serialize_error(exc, source_path)],
        }

    warnings = _dedupe_diags([serialize_error(w, source_path) for w in state.warnings])
    return {
        "ok": True,
        "midi_bytes": midi_bytes,
        "text_output": text_output,
        "event_count": len(struct.events),
        "duration_beats": float(struct.duration),
        "duration_fraction": str(struct.duration),
        "warnings": warnings,
    }
`;

function postStatus(status, detail = '') {
    self.postMessage({ type: 'status', status, detail });
}

async function initRuntime(baseUrl) {
    if (readyPromise) return readyPromise;

    readyPromise = (async () => {
        postStatus('loading-pyodide', 'Loading Python WebAssembly runtime...');
        const { loadPyodide } = await import(/* @vite-ignore */ `${PYODIDE_BASE_URL}pyodide.mjs`);
        pyodide = await loadPyodide({ indexURL: PYODIDE_BASE_URL });

        postStatus('installing-motif', 'Installing Motif compiler...');

        const normalizedBase = baseUrl.endsWith('/') ? baseUrl : `${baseUrl}/`;
        const manifestUrl = new URL(`${normalizedBase}wheels/manifest.json`, self.location.origin).href;
        const manifestRes = await fetch(manifestUrl);
        if (!manifestRes.ok) {
            throw new Error(`Failed to fetch compiler wheel manifest: HTTP ${manifestRes.status}`);
        }
        const manifest = await manifestRes.json();
        const wheelNames = manifest.wheels || [];
        if (!wheelNames.length) {
            throw new Error('Compiler wheel manifest is empty.');
        }

        const wheelBuffers = await Promise.all(
            wheelNames.map(async (name) => {
                const url = new URL(`${normalizedBase}wheels/${name}`, self.location.origin).href;
                const res = await fetch(url);
                if (!res.ok) {
                    throw new Error(`Failed to fetch wheel '${name}': HTTP ${res.status}`);
                }
                const bytes = new Uint8Array(await res.arrayBuffer());
                if (bytes.length < 4 || bytes[0] !== 0x50 || bytes[1] !== 0x4b) {
                    throw new Error(`Downloaded asset '${name}' is not a valid wheel archive.`);
                }
                return { name, bytes };
            }),
        );

        const sitePackages = pyodide.runPython('import site; site.getsitepackages()[0]');
        pyodide.globals.set('_pg_site_packages', sitePackages);

        for (let i = 0; i < wheelBuffers.length; i++) {
            const tmpPath = `/tmp/wheel_${i}.whl`;
            pyodide.FS.writeFile(tmpPath, wheelBuffers[i].bytes);
            pyodide.globals.set('_pg_wheel_path', tmpPath);
            pyodide.runPython(`
import os, zipfile
with zipfile.ZipFile(_pg_wheel_path, "r") as zf:
    zf.extractall(_pg_site_packages)
os.remove(_pg_wheel_path)
`);
        }

        pyodide.runPython('import importlib; importlib.invalidate_caches()');
        pyodide.runPython(PYTHON_BRIDGE);
        postStatus('ready', 'Compiler ready');
    })().catch((err) => {
        readyPromise = null;
        postStatus('error', err.message || String(err));
        throw err;
    });

    return readyPromise;
}

self.addEventListener('message', async (event) => {
    const { id, action, payload } = event.data || {};
    try {
        if (action === 'init') {
            await initRuntime(payload.baseUrl);
            self.postMessage({ id, ok: true, result: { ready: true } });
            return;
        }

        if (!pyodide) {
            await initRuntime(payload.baseUrl);
        }

        if (action === 'check') {
            pyodide.globals.set('_pg_code', payload.code);
            const rawJson = pyodide.runPython('playground_check(_pg_code)');
            self.postMessage({ id, ok: true, result: JSON.parse(rawJson) });
            return;
        }

        if (action === 'compile') {
            pyodide.globals.set('_pg_code', payload.code);
            pyodide.globals.set('_pg_target', payload.target || '');
            const pyResult = pyodide.runPython('playground_compile(_pg_code, _pg_target)');
            const jsResult = pyResult.toJs({ dict_converter: Object.fromEntries });
            pyResult.destroy();

            if (!jsResult.ok) {
                self.postMessage({ id, ok: true, result: jsResult });
                return;
            }

            const rawMidi = jsResult.midi_bytes instanceof Uint8Array
                ? jsResult.midi_bytes
                : new Uint8Array(jsResult.midi_bytes);
            const midiCopy = new Uint8Array(rawMidi.byteLength);
            midiCopy.set(rawMidi);

            self.postMessage(
                {
                    id,
                    ok: true,
                    result: {
                        ok: true,
                        midiBytes: midiCopy,
                        textOutput: jsResult.text_output,
                        eventCount: jsResult.event_count,
                        durationBeats: jsResult.duration_beats,
                        durationFraction: jsResult.duration_fraction,
                        warnings: jsResult.warnings || [],
                    },
                },
                [midiCopy.buffer],
            );
            return;
        }

        throw new Error(`Unknown worker action: ${action}`);
    } catch (err) {
        self.postMessage({
            id,
            ok: false,
            error: err?.message || String(err),
        });
    }
});
