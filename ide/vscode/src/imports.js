const vscode = require('vscode');
const fs = require('fs');
const path = require('path');
const { getGlobalMotifPath } = require('./compiler');
const { getGlobalStoragePath } = require('./state');
const { BUNDLED_STDLIB_FILES, STDLIB_MODULES } = require('./metadata');

const definitionsCache = new Map();

const SKIP_IMPORT_DIRS = new Set([
    '.git',
    'node_modules',
    '.venv',
    'venv',
    '__pycache__',
    'dist',
    'build'
]);

function resolveImportPath(document, importFile) {
    const isStdlibModule = Object.prototype.hasOwnProperty.call(STDLIB_MODULES, importFile);
    const targetFile = isStdlibModule ? STDLIB_MODULES[importFile] : importFile;

    if (!isStdlibModule) {
        const folder = path.dirname(document.uri.fsPath);
        const targetPath = path.resolve(folder, targetFile);
        if (fs.existsSync(targetPath)) return targetPath;
    }

    const workspaceFolders = vscode.workspace.workspaceFolders;
    if (workspaceFolders) {
        for (const ws of workspaceFolders) {
            if (!isStdlibModule) {
                const wsPath = path.resolve(ws.uri.fsPath, targetFile);
                if (fs.existsSync(wsPath)) return wsPath;
            }

            const monorepoStdlibPath = path.resolve(ws.uri.fsPath, 'compiler', 'src', 'motif', 'stdlib', targetFile);
            if (fs.existsSync(monorepoStdlibPath)) return monorepoStdlibPath;
        }
    }

    const config = vscode.workspace.getConfiguration('motif');
    const compilerArgs = config.get('compilerArgs') || [];
    if (compilerArgs.length > 0) {
        const compilerDir = path.dirname(path.resolve(compilerArgs[0]));
        const stdlibSubPath = path.resolve(compilerDir, 'stdlib', targetFile);
        if (fs.existsSync(stdlibSubPath)) return stdlibSubPath;

        const stdlibPath = path.resolve(compilerDir, targetFile);
        if (fs.existsSync(stdlibPath)) return stdlibPath;
    }

    const compilerPath = config.get('compilerPath') || 'motif';
    if (compilerPath && compilerPath !== 'python' && compilerPath !== 'motif') {
        const compilerDir = path.dirname(path.resolve(compilerPath));
        const stdlibPath = path.resolve(compilerDir, 'stdlib', targetFile);
        if (fs.existsSync(stdlibPath)) return stdlibPath;

        const stdlibPathDirect = path.resolve(compilerDir, targetFile);
        if (fs.existsSync(stdlibPathDirect)) return stdlibPathDirect;
    } else {
        const resolved = getGlobalMotifPath();
        if (resolved && fs.existsSync(resolved)) {
            const compilerDir = path.dirname(resolved);
            const stdlibPath = path.resolve(compilerDir, 'stdlib', targetFile);
            if (fs.existsSync(stdlibPath)) return stdlibPath;

            const stdlibPathDirect = path.resolve(compilerDir, targetFile);
            if (fs.existsSync(stdlibPathDirect)) return stdlibPathDirect;
        }
    }

    const globalStoragePath = getGlobalStoragePath();
    if (globalStoragePath) {
        const stdlibPath = path.resolve(globalStoragePath, targetFile);
        if (fs.existsSync(stdlibPath)) return stdlibPath;
    }

    return null;
}

function findImportFileForAlias(document, importAlias, analysis) {
    const imports = getDocumentImports(document, analysis);
    const imp = imports.find(i => i.alias === importAlias);
    return imp ? imp.module_path : null;
}

function getImportsInText(text) {
    const imports = [];
    const quotedRegex = /^\s*import[ \t]+"([^"]+)"[ \t]+as[ \t]+([a-zA-Z_][a-zA-Z0-9_]*)/gm;
    let matchImport;
    while ((matchImport = quotedRegex.exec(text)) !== null) {
        imports.push({
            module_path: matchImport[1],
            alias: matchImport[2],
            is_stdlib: false
        });
    }
    const stdlibRegex = /^\s*import[ \t]+([a-zA-Z_][a-zA-Z0-9_]*(?:\.[a-zA-Z_][a-zA-Z0-9_]*)*)(?:[ \t]+as[ \t]+([a-zA-Z_][a-zA-Z0-9_]*))?/gm;
    while ((matchImport = stdlibRegex.exec(text)) !== null) {
        const moduleName = matchImport[1];
        const alias = matchImport[2] || moduleName.split('.').pop();
        imports.push({
            module_path: moduleName,
            alias,
            is_stdlib: true
        });
    }
    return imports;
}

function getDocumentImports(document, analysis) {
    if (analysis && analysis.imports) {
        return analysis.imports;
    }
    return getImportsInText(document.getText());
}

function resolveQualifiedImportTarget(document, qualifiedName, analysis) {
    if (!qualifiedName || !qualifiedName.includes('.')) return null;
    const parts = qualifiedName.split('.');
    if (parts.length < 2) return null;

    const firstImport = findImportFileForAlias(document, parts[0], analysis);
    if (!firstImport) return null;

    let currentFile = resolveImportPath(document, firstImport);
    if (!currentFile) return null;

    const visited = new Set();
    for (let i = 1; i < parts.length - 1; i++) {
        const canon = path.resolve(currentFile);
        if (visited.has(canon)) return null;
        visited.add(canon);

        let content;
        try {
            content = fs.readFileSync(currentFile, 'utf8');
        } catch (e) {
            return null;
        }
        const nestedImports = getImportsInText(content);
        const imp = nestedImports.find(item => item.alias === parts[i]);
        if (!imp) return null;

        currentFile = resolveImportPath({ uri: { fsPath: currentFile } }, imp.module_path);
        if (!currentFile) return null;
    }

    return {
        filePath: currentFile,
        symbolName: parts[parts.length - 1]
    };
}

function findDefinitionsInText(text) {
    const vars = [];
    const lines = text.split(/\r?\n/);
    const defRegex = /^\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*(\([^)]*\))?\s*=/;
    lines.forEach(line => {
        const m = line.match(defRegex);
        if (m) {
            const name = m[1];
            const isTemplate = !!m[2];
            if (!vars.some(v => v.name === name)) {
                vars.push({ name, isTemplate });
            }
        }
    });
    return vars;
}

function findDefinitionsInFileCached(filePath) {
    if (!filePath) return [];
    try {
        const stats = fs.statSync(filePath);
        const cached = definitionsCache.get(filePath);
        if (cached && cached.mtimeMs === stats.mtimeMs) {
            return cached.defs;
        }
        const content = fs.readFileSync(filePath, 'utf8');
        const defs = findDefinitionsInText(content);
        definitionsCache.set(filePath, { mtimeMs: stats.mtimeMs, defs });
        return defs;
    } catch (e) {
        return [];
    }
}

function clearDefinitionsCache() {
    definitionsCache.clear();
}

function collectLocalMtfFiles(rootDir, currentDocPath, maxDepth = 3, maxFiles = 200) {
    const results = [];

    function walk(dir, relPrefix, depth) {
        if (depth > maxDepth || results.length >= maxFiles) return;
        let entries;
        try {
            entries = fs.readdirSync(dir, { withFileTypes: true });
        } catch (e) {
            return;
        }
        entries.sort((a, b) => a.name.localeCompare(b.name));
        for (const entry of entries) {
            if (results.length >= maxFiles) break;
            if (entry.isFile() && entry.name.endsWith('.mtf')) {
                const fullPath = path.resolve(dir, entry.name);
                if (currentDocPath && fullPath === currentDocPath) continue;
                results.push(relPrefix ? `${relPrefix}/${entry.name}` : entry.name);
            } else if (entry.isDirectory()) {
                if (entry.name.startsWith('.') || SKIP_IMPORT_DIRS.has(entry.name)) continue;
                const nextPrefix = relPrefix ? `${relPrefix}/${entry.name}` : entry.name;
                walk(path.join(dir, entry.name), nextPrefix, depth + 1);
            }
        }
    }

    walk(rootDir, '', 0);
    return results;
}

function collectStdlibFilenames() {
    const stdlibNames = new Set(BUNDLED_STDLIB_FILES);

    const candidateDirs = [];
    const workspaceFolders = vscode.workspace.workspaceFolders;
    if (workspaceFolders) {
        for (const ws of workspaceFolders) {
            candidateDirs.push(path.resolve(ws.uri.fsPath, 'compiler', 'src', 'motif', 'stdlib'));
        }
    }

    const globalStoragePath = getGlobalStoragePath();
    if (globalStoragePath) {
        candidateDirs.push(globalStoragePath);
    }

    for (const dir of candidateDirs) {
        if (!dir || !fs.existsSync(dir)) continue;
        try {
            const entries = fs.readdirSync(dir, { withFileTypes: true });
            for (const entry of entries) {
                if (entry.isFile() && entry.name.endsWith('.mtf')) {
                    stdlibNames.add(entry.name);
                }
            }
        } catch (e) {
            // Ignore unreadable stdlib directories
        }
    }

    return Array.from(stdlibNames).sort((a, b) => a.localeCompare(b));
}

function getImportCompletionCandidates(document, rawPrefix = '') {
    const normalizedPrefix = String(rawPrefix || '').replace(/\\/g, '/');
    const docPath = document && document.uri && document.uri.fsPath
        ? path.resolve(document.uri.fsPath)
        : null;
    const docDir = docPath ? path.dirname(docPath) : null;

    const lastSlash = normalizedPrefix.lastIndexOf('/');
    if (lastSlash !== -1) {
        const dirPrefix = normalizedPrefix.substring(0, lastSlash + 1);
        const candidates = [];
        if (docDir) {
            const searchDir = path.resolve(docDir, dirPrefix);
            try {
                const entries = fs.readdirSync(searchDir, { withFileTypes: true });
                entries.sort((a, b) => a.name.localeCompare(b.name));
                for (const entry of entries) {
                    if (entry.isFile() && entry.name.endsWith('.mtf')) {
                        const fullPath = path.resolve(searchDir, entry.name);
                        if (docPath && fullPath === docPath) continue;
                        candidates.push({
                            label: `${dirPrefix}${entry.name}`,
                            isStdlib: false,
                            isDirectory: false
                        });
                    } else if (entry.isDirectory()) {
                        if (entry.name.startsWith('.') || SKIP_IMPORT_DIRS.has(entry.name)) continue;
                        candidates.push({
                            label: `${dirPrefix}${entry.name}/`,
                            isStdlib: false,
                            isDirectory: true
                        });
                    }
                }
            } catch (e) {
                // Ignore non-existent or unreadable directory prefixes
            }
        }
        return candidates;
    }

    const candidates = [];
    const seen = new Set();

    if (docDir && fs.existsSync(docDir)) {
        const localFiles = collectLocalMtfFiles(docDir, docPath);
        for (const relPath of localFiles) {
            if (!seen.has(relPath)) {
                seen.add(relPath);
                candidates.push({
                    label: relPath,
                    isStdlib: false,
                    isDirectory: false
                });
            }
        }
    }

    const stdlibFiles = collectStdlibFilenames();
    for (const filename of stdlibFiles) {
        if (!seen.has(filename)) {
            seen.add(filename);
            candidates.push({
                label: filename,
                isStdlib: true,
                isDirectory: false
            });
        }
    }

    return candidates;
}

module.exports = {
    resolveImportPath,
    findImportFileForAlias,
    getImportsInText,
    getDocumentImports,
    resolveQualifiedImportTarget,
    findDefinitionsInText,
    findDefinitionsInFileCached,
    clearDefinitionsCache,
    getImportCompletionCandidates
};
