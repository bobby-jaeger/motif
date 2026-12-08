const vscode = require('vscode');
const fs = require('fs');
const path = require('path');
const child_process = require('child_process');
const { analysisCache, setGlobalStoragePath } = require('./state');

const DEFAULT_MAX_BUFFER = 16 * 1024 * 1024;
let cachedGlobalMotifPath;
const compilerCommandCache = new Map();

function getGlobalMotifPath() {
    if (cachedGlobalMotifPath !== undefined) {
        return cachedGlobalMotifPath;
    }
    try {
        const cmd = process.platform === 'win32' ? 'where' : 'which';
        const output = child_process.execSync(`${cmd} motif`, { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] });
        const firstLine = output.split(/\r?\n/).map(line => line.trim()).find(Boolean) || null;
        cachedGlobalMotifPath = firstLine;
    } catch (e) {
        cachedGlobalMotifPath = null;
    }
    return cachedGlobalMotifPath;
}

function clearCompilerCommandCache() {
    cachedGlobalMotifPath = undefined;
    compilerCommandCache.clear();
}

function resolveCompilerCommandUncached(compilerPath, compilerArgs, wsRoot) {
    // Auto-discovery logic
    if (compilerPath === 'python' || compilerPath === 'motif') {
        const isWindows = process.platform === 'win32';
        const binDir = isWindows ? 'Scripts' : 'bin';
        const motifExe = isWindows ? 'motif.exe' : 'motif';
        const pythonExe = isWindows ? 'python.exe' : 'python';

        // 1. Check if a local standalone binary exists in the active workspace root
        if (wsRoot) {
            const localExe = path.join(wsRoot, motifExe);
            if (fs.existsSync(localExe)) {
                return { compilerPath: localExe, compilerArgs: [], wsRoot };
            }

            // 2. Check monorepo / workspace virtual environments for an installed `motif` CLI
            const venvCandidates = [
                path.join(wsRoot, 'compiler', '.venv'),
                path.join(wsRoot, '.venv'),
                path.join(wsRoot, 'compiler', 'venv'),
                path.join(wsRoot, 'venv')
            ];
            for (const venvDir of venvCandidates) {
                const venvMotif = path.join(venvDir, binDir, motifExe);
                if (fs.existsSync(venvMotif)) {
                    return { compilerPath: venvMotif, compilerArgs: [], wsRoot };
                }
            }

            // 3. Check monorepo / workspace virtual environments with `python -m motif` or legacy `compile_motif.py`
            const monorepoPkgDir = path.join(wsRoot, 'compiler', 'src', 'motif');
            const legacyScript = path.join(wsRoot, 'compile_motif.py');
            for (const venvDir of venvCandidates) {
                const venvPython = path.join(venvDir, binDir, pythonExe);
                if (fs.existsSync(venvPython)) {
                    if (fs.existsSync(monorepoPkgDir)) {
                        return { compilerPath: venvPython, compilerArgs: ['-m', 'motif'], wsRoot };
                    }
                    if (fs.existsSync(legacyScript)) {
                        return { compilerPath: venvPython, compilerArgs: [legacyScript], wsRoot };
                    }
                }
            }
        }

        // 4. Check if standalone binary is globally available
        if (getGlobalMotifPath()) {
            return { compilerPath: 'motif', compilerArgs: [], wsRoot };
        }

        // 5. Default fallback: use `python -m motif` in monorepo or legacy `compile_motif.py`
        if (wsRoot) {
            if (fs.existsSync(path.join(wsRoot, 'compiler', 'src', 'motif'))) {
                return { compilerPath: 'python', compilerArgs: ['-m', 'motif'], wsRoot };
            }
            const possibleScript = path.join(wsRoot, 'compile_motif.py');
            if (fs.existsSync(possibleScript)) {
                return { compilerPath: 'python', compilerArgs: [possibleScript], wsRoot };
            }
        }
    }
    return { compilerPath, compilerArgs, wsRoot };
}

function getCompilerCommand(document) {
    const config = vscode.workspace.getConfiguration('motif');
    const compilerPath = config.get('compilerPath') || 'motif';
    const compilerArgs = config.get('compilerArgs') || [];

    const workspaceFolders = vscode.workspace.workspaceFolders;
    let wsRoot = workspaceFolders && workspaceFolders.length > 0 ? workspaceFolders[0].uri.fsPath : null;

    if (!wsRoot && document && document.uri && document.uri.fsPath && (!document.uri.scheme || document.uri.scheme === 'file')) {
        wsRoot = path.dirname(document.uri.fsPath);
    }

    const cacheKey = `${compilerPath}\0${JSON.stringify(compilerArgs)}\0${wsRoot || ''}`;
    let resolved = compilerCommandCache.get(cacheKey);
    if (!resolved) {
        resolved = resolveCompilerCommandUncached(compilerPath, compilerArgs, wsRoot);
        compilerCommandCache.set(cacheKey, resolved);
    }
    return {
        compilerPath: resolved.compilerPath,
        compilerArgs: [...resolved.compilerArgs],
        wsRoot: resolved.wsRoot
    };
}

function extractStdlib(globalStorageUri) {
    try {
        const storagePath = globalStorageUri.fsPath;
        setGlobalStoragePath(storagePath);
        if (!fs.existsSync(storagePath)) {
            fs.mkdirSync(storagePath, { recursive: true });
        }
        const { compilerPath, compilerArgs, wsRoot } = getCompilerCommand(null);
        const extractArgs = [...compilerArgs, '--dump-stdlib', storagePath];
        child_process.execFile(compilerPath, extractArgs, { cwd: wsRoot }, (err) => {
            if (err) {
                console.error(`Failed to extract Motif standard libraries: ${err.message}`);
            } else {
                console.log(`Motif standard libraries extracted successfully to ${storagePath}`);
            }
        });
    } catch (e) {
        console.error(`Error setting up Motif global storage: ${e.message}`);
    }
}

const latestAnalysisSeq = new Map();
const latestDiagnosticSeq = new Map();

function buildStdinArgs(compilerArgs, document, extraArgs = []) {
    const args = [...compilerArgs, '-'];
    if (document && document.uri && document.uri.fsPath && (!document.uri.scheme || document.uri.scheme === 'file')) {
        args.push('--filepath', document.uri.fsPath);
    }
    args.push(...extraArgs);
    return args;
}

function execCompilerWithStdin(compilerPath, args, stdinText, options, callback) {
    const execOptions = Object.assign({ maxBuffer: DEFAULT_MAX_BUFFER }, options);
    const child = child_process.execFile(compilerPath, args, execOptions, callback);
    if (child && child.stdin) {
        child.stdin.on('error', () => {
            // Ignore broken pipe when the compiler exits before consuming all stdin
        });
        child.stdin.end(stdinText, 'utf8');
    }
    return child;
}

function updateAnalysisCache(document, onAnalysisUpdated) {
    if (!document || document.languageId !== 'motif') return;
    const { compilerPath, compilerArgs, wsRoot } = getCompilerCommand(document);
    const args = buildStdinArgs(compilerArgs, document, ['--analyze']);
    const docKey = document.uri.toString();
    const seq = (latestAnalysisSeq.get(docKey) || 0) + 1;
    latestAnalysisSeq.set(docKey, seq);

    execCompilerWithStdin(compilerPath, args, document.getText(), { cwd: wsRoot || undefined }, (error, stdout, stderr) => {
        if (latestAnalysisSeq.get(docKey) !== seq) return;
        if (stdout) {
            try {
                const analysis = JSON.parse(stdout);
                if (analysis && !Array.isArray(analysis)) {
                    analysisCache.set(docKey, analysis);
                    if (typeof onAnalysisUpdated === 'function') {
                        onAnalysisUpdated(analysis);
                    }
                }
            } catch (e) {
                // Ignore parse errors on incomplete input
            }
        }
    });
}

function isSameFilePath(a, b) {
    if (!a || !b) return false;
    const normA = path.resolve(a);
    const normB = path.resolve(b);
    return process.platform === 'win32'
        ? normA.toLowerCase() === normB.toLowerCase()
        : normA === normB;
}

function findImportLineForFile(document, targetFilePath) {
    if (!document || typeof document.getText !== 'function') return 0;
    const lines = document.getText().split(/\r?\n/);
    const targetBase = path.basename(targetFilePath);
    const docDir = document.uri && document.uri.fsPath ? path.dirname(document.uri.fsPath) : null;
    let firstImportLine = -1;

    for (let i = 0; i < lines.length; i++) {
        const lineText = lines[i];
        const quotedMatch = lineText.match(/^\s*import\s+"([^"]+)"/);
        if (quotedMatch) {
            if (firstImportLine === -1) firstImportLine = i;
            const impPath = quotedMatch[1];
            if (docDir && isSameFilePath(path.resolve(docDir, impPath), targetFilePath)) {
                return i;
            }
            if (path.basename(impPath) === targetBase) {
                return i;
            }
        } else {
            const stdMatch = lineText.match(/^\s*import\s+([a-zA-Z_][a-zA-Z0-9_.]*)/);
            if (stdMatch) {
                if (firstImportLine === -1) firstImportLine = i;
                const modSuffix = stdMatch[1].split('.').pop();
                if (targetBase.includes(modSuffix)) {
                    return i;
                }
            }
        }
    }

    return firstImportLine !== -1 ? firstImportLine : 0;
}

function updateDiagnostics(document, diagnosticCollection) {
    if (!document || document.languageId !== 'motif') return;
    const { compilerPath, compilerArgs, wsRoot } = getCompilerCommand(document);
    const args = buildStdinArgs(compilerArgs, document, ['-c', '--json']);
    const docKey = document.uri.toString();
    const seq = (latestDiagnosticSeq.get(docKey) || 0) + 1;
    latestDiagnosticSeq.set(docKey, seq);

    execCompilerWithStdin(compilerPath, args, document.getText(), { cwd: wsRoot || undefined }, (error, stdout, stderr) => {
        if (latestDiagnosticSeq.get(docKey) !== seq) return;
        const diagnostics = [];
        let diagsData = [];
        let parseFailed = false;

        if (stdout) {
            try {
                diagsData = JSON.parse(stdout);
            } catch (e) {
                parseFailed = true;
            }
        }

        if ((!stdout || parseFailed) && error && error.message) {
            if (error.code === 'ENOENT') {
                console.warn(`Motif compiler not found: ${compilerPath}`);
                return;
            }
            const msg = (stderr || stdout || error.message).trim();
            diagnostics.push(new vscode.Diagnostic(
                new vscode.Range(new vscode.Position(0, 0), new vscode.Position(0, 10)),
                `Compiler error: ${msg}`,
                vscode.DiagnosticSeverity.Error
            ));
        }

        const docIsFile = Boolean(
            document.uri && document.uri.fsPath && (!document.uri.scheme || document.uri.scheme === 'file')
        );

        if (Array.isArray(diagsData)) {
            diagsData.forEach(d => {
                const severity = d.severity === 'warning' ? vscode.DiagnosticSeverity.Warning : vscode.DiagnosticSeverity.Error;
                const isImportedError = Boolean(
                    docIsFile
                    && d.filepath
                    && !d.filepath.startsWith('<')
                    && !isSameFilePath(d.filepath, document.uri.fsPath)
                );

                let range;
                let message = d.message;

                if (isImportedError) {
                    const importLine = findImportLineForFile(document, d.filepath);
                    const importLineText = document.lineAt(importLine).text;
                    range = new vscode.Range(
                        new vscode.Position(importLine, 0),
                        new vscode.Position(importLine, Math.max(1, importLineText.length))
                    );
                    const baseName = path.basename(d.filepath);
                    if (!message.includes(baseName)) {
                        const lineSuffix = typeof d.line === 'number' ? ` (line ${d.line})` : '';
                        message = `In ${baseName}${lineSuffix}: ${message}`;
                    }
                } else {
                    const line = typeof d.line === 'number' ? Math.max(0, d.line - 1) : 0;
                    const col = typeof d.column === 'number' ? Math.max(0, d.column - 1) : 0;

                    let len = typeof d.length === 'number' ? d.length : 1;
                    if (len === 1 && document) {
                        const pos = new vscode.Position(line, col);
                        const wordRange = document.getWordRangeAtPosition(pos, /[a-zA-Z0-9_]+/);
                        if (wordRange) {
                            len = wordRange.end.character - wordRange.start.character;
                        }
                    }

                    range = new vscode.Range(new vscode.Position(line, col), new vscode.Position(line, col + len));
                }

                const diag = new vscode.Diagnostic(range, message, severity);
                if (severity === vscode.DiagnosticSeverity.Warning && message.includes('never used')) {
                    diag.tags = [vscode.DiagnosticTag.Unnecessary];
                }
                diagnostics.push(diag);
            });
        }

        diagnosticCollection.set(document.uri, diagnostics);
    });
}

module.exports = {
    getGlobalMotifPath,
    clearCompilerCommandCache,
    getCompilerCommand,
    buildStdinArgs,
    execCompilerWithStdin,
    extractStdlib,
    updateAnalysisCache,
    updateDiagnostics
};
