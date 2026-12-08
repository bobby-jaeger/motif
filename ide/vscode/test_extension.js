const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');
const child_process = require('child_process');
const esbuild = require('esbuild');

const compilerRoot = path.resolve(__dirname, '../../compiler');
const compilerSrc = path.join(compilerRoot, 'src');

child_process.execFile = function (file, args, options, callback) {
    const mergedEnv = Object.assign({}, process.env, options && options.env ? options.env : {});
    mergedEnv.PYTHONPATH = mergedEnv.PYTHONPATH
        ? `${compilerSrc}${path.delimiter}${mergedEnv.PYTHONPATH}`
        : compilerSrc;
    const wantBuffer = Boolean(options && options.encoding === 'buffer');

    const runSync = (stdinInput) => {
        const execOptions = Object.assign({}, options, { env: mergedEnv });
        if (wantBuffer) {
            delete execOptions.encoding;
        }
        if (stdinInput !== undefined) {
            execOptions.input = stdinInput;
        }
        try {
            const rawStdout = child_process.execFileSync(file, args, execOptions);
            const stdout = wantBuffer ? (Buffer.isBuffer(rawStdout) ? rawStdout : Buffer.from(rawStdout)) : rawStdout.toString();
            callback(null, stdout, wantBuffer ? Buffer.alloc(0) : '');
        } catch (err) {
            const out = err.stdout ? (wantBuffer ? err.stdout : err.stdout.toString()) : (wantBuffer ? Buffer.alloc(0) : '');
            const errOut = err.stderr ? (wantBuffer ? err.stderr : err.stderr.toString()) : (wantBuffer ? Buffer.from(err.message) : err.message);
            callback(err, out, errOut);
        }
    };

    const usesStdin = Array.isArray(args) && args.some(
        (arg, i) => arg === '-' && (i === 0 || (args[i - 1] !== '-o' && args[i - 1] !== '--output'))
    );
    if (usesStdin) {
        return {
            stdin: {
                on: () => {},
                end: (data) => runSync(data)
            }
        };
    }

    runSync(undefined);
    return undefined;
};

// Mock VS Code classes
const vscode = {
    Position: class {
        constructor(line, character) {
            this.line = line;
            this.character = character;
        }
    },
    Range: class {
        constructor(start, end) {
            this.start = start;
            this.end = end;
        }
    },
    Location: class {
        constructor(uri, position) {
            this.uri = uri;
            this.position = position;
        }
    },
    Uri: class Uri {
        constructor(fsPath) {
            this.scheme = 'file';
            this.fsPath = fsPath;
        }
        toString() {
            return `file://${this.fsPath}`;
        }
        static file(filePath) {
            return new vscode.Uri(filePath);
        }
        static joinPath(base, ...segments) {
            return new vscode.Uri(path.join(base.fsPath, ...segments));
        }
    },
    CompletionItem: class {
        constructor(label, kind) {
            this.label = label;
            this.kind = kind;
        }
    },
    CompletionItemKind: {
        Function: 1,
        Value: 2,
        Variable: 3,
        Module: 8,
        Property: 9,
        Keyword: 13,
        Snippet: 14,
        File: 16,
        Folder: 18
    },
    SnippetString: class {
        constructor(value) {
            this.value = value;
        }
    },
    DiagnosticSeverity: {
        Error: 0,
        Warning: 1
    },
    DiagnosticTag: {
        Unnecessary: 1
    },
    Diagnostic: class {
        constructor(range, message, severity) {
            this.range = range;
            this.message = message;
            this.severity = severity;
            this.tags = [];
        }
    },
    CodeLens: class {
        constructor(range, command) {
            this.range = range;
            this.command = command;
        }
    },
    EventEmitter: class {
        constructor() {
            this.listeners = [];
            this.event = (listener) => {
                this.listeners.push(listener);
                return { dispose: () => {} };
            };
        }
        fire(data) {
            for (const listener of this.listeners) {
                listener(data);
            }
        }
    },
    languages: {
        registerDefinitionProvider: () => ({ dispose: () => {} }),
        registerCompletionItemProvider: () => ({ dispose: () => {} }),
        registerHoverProvider: () => ({ dispose: () => {} }),
        registerSignatureHelpProvider: () => ({ dispose: () => {} }),
        registerDocumentFormattingEditProvider: () => ({ dispose: () => {} }),
        registerCodeLensProvider: () => ({ dispose: () => {} }),
        createDiagnosticCollection: () => {
            const store = new Map();
            return {
                set: (uri, diagnostics) => {
                    store.set(uri.fsPath, diagnostics);
                },
                get: (uri) => store.get(uri.fsPath),
                delete: (uri) => {
                    store.delete(uri.fsPath);
                },
                dispose: () => {},
                _store: store
            };
        }
    },
    window: {
        activeTextEditor: null,
        _createdOutputChannels: [],
        createOutputChannel: (name) => {
            const channel = {
                name,
                lines: [],
                shown: 0,
                disposed: false,
                show: () => { channel.shown += 1; },
                append: (text) => { channel.lines.push(text); },
                appendLine: (text) => { channel.lines.push(text); },
                dispose: () => { channel.disposed = true; }
            };
            vscode.window._createdOutputChannels.push(channel);
            return channel;
        },
        registerWebviewViewProvider: () => ({ dispose: () => {} }),
        onDidChangeActiveTextEditor: () => ({ dispose: () => {} }),
        showOpenDialog: async () => undefined,
        showErrorMessage: () => {},
        showInformationMessage: () => {}
    },
    ConfigurationTarget: {
        Global: 1,
        Workspace: 2,
        WorkspaceFolder: 3
    },
    commands: {
        _registered: new Map(),
        registerCommand: (name, handler) => {
            vscode.commands._registered.set(name, handler);
            return { dispose: () => vscode.commands._registered.delete(name) };
        },
        executeCommand: async () => {}
    },
    workspace: {
        textDocuments: [],
        _configOverrides: {},
        _configUpdates: [],
        _configListeners: [],
        openTextDocument: async (uri) => new MockDocument(uri.fsPath, 'main = C4'),
        onDidChangeTextDocument: () => ({ dispose: () => {} }),
        onDidSaveTextDocument: () => ({ dispose: () => {} }),
        onDidCloseTextDocument: () => ({ dispose: () => {} }),
        onDidChangeConfiguration: (listener) => {
            vscode.workspace._configListeners.push(listener);
            return {
                dispose: () => {
                    const idx = vscode.workspace._configListeners.indexOf(listener);
                    if (idx !== -1) vscode.workspace._configListeners.splice(idx, 1);
                }
            };
        },
        workspaceFolders: [
            { uri: { fsPath: path.resolve(__dirname, '../..') } }
        ],
        getConfiguration: () => ({
            get: (key, defaultValue) => {
                if (Object.prototype.hasOwnProperty.call(vscode.workspace._configOverrides, key)) {
                    return vscode.workspace._configOverrides[key];
                }
                if (key === 'compilerArgs') {
                    return ['-m', 'motif'];
                }
                if (key === 'compilerPath') {
                    if (process.env.MOTIF_PYTHON) {
                        return process.env.MOTIF_PYTHON;
                    }
                    const isWin = process.platform === 'win32';
                    const binDir = isWin ? 'Scripts' : 'bin';
                    const pyExe = isWin ? 'python.exe' : 'python';
                    const candidates = [
                        path.join(compilerRoot, '.venv', binDir, pyExe),
                        path.resolve(__dirname, '../..', '.venv', binDir, pyExe),
                        path.join(compilerRoot, 'venv', binDir, pyExe)
                    ];
                    const found = candidates.find(p => fs.existsSync(p));
                    return found || (isWin ? 'python' : 'python3');
                }
                if (key === 'enablePlayCodeLens') {
                    return true;
                }
                return defaultValue;
            },
            update: async (key, value, target) => {
                vscode.workspace._configUpdates.push({ key, value, target });
                vscode.workspace._configOverrides[key] = value;
            }
        })
    },
    Hover: class {
        constructor(contents) {
            this.contents = contents;
        }
    },
    MarkdownString: class {
        constructor(value = '') {
            this.value = value;
        }
        appendCodeblock(code, lang) {
            this.value += `\n\`\`\`${lang}\n${code}\n\`\`\`\n`;
        }
        appendMarkdown(md) {
            this.value += md;
        }
    },
    SignatureHelp: class {
        constructor() {
            this.signatures = [];
            this.activeSignature = 0;
            this.activeParameter = 0;
        }
    },
    SignatureInformation: class {
        constructor(label, documentation) {
            this.label = label;
            this.documentation = documentation;
            this.parameters = [];
        }
    },
    ParameterInformation: class {
        constructor(label) {
            this.label = label;
        }
    },
    TextEdit: class {
        constructor(range, newText) {
            this.range = range;
            this.newText = newText;
        }
    }
};

// Override standard require so that require('vscode') resolves to our mock vscode object
const Module = require('module');
const originalRequire = Module.prototype.require;
Module.prototype.require = function (id) {
    if (id === 'vscode') {
        return vscode;
    }
    return originalRequire.apply(this, arguments);
};

// Load Providers from extension.js
const {
    MotifDefinitionProvider,
    MotifCompletionItemProvider,
    MotifHoverProvider,
    MotifSignatureHelpProvider,
    MotifFormattingEditProvider,
    MotifCodeLensProvider,
    updateDiagnostics
} = require('./extension.js');

// Mock Documents
class MockDocument {
    constructor(filePath, text, { scheme = 'file', isDirty = false, isUntitled = false } = {}) {
        this.uri = {
            scheme,
            fsPath: filePath,
            toString: () => `${scheme}://${filePath}`
        };
        this.text = text;
        this.lines = text.split(/\r?\n/);
        this.languageId = 'motif';
        this.isDirty = isDirty;
        this.isUntitled = isUntitled;
        this.saveCount = 0;
        this._saveResult = true;
    }

    async save() {
        this.saveCount += 1;
        if (this._saveResult) {
            this.isDirty = false;
        }
        return this._saveResult;
    }

    getText(range) {
        if (!range) return this.text;
        const line = this.lines[range.start.line];
        return line.substring(range.start.character, range.end.character);
    }

    lineAt(position) {
        let lineIdx = typeof position === 'number' ? position : position.line;
        return { text: this.lines[lineIdx] };
    }

    getWordRangeAtPosition(position, regex) {
        const line = this.lines[position.line];
        let start = position.character;
        while (start > 0 && regex.test(line[start - 1])) start--;
        let end = position.character;
        while (end < line.length && regex.test(line[end])) end++;
        if (start === end) return null;
        return new vscode.Range(new vscode.Position(position.line, start), new vscode.Position(position.line, end));
    }

    positionAt(offset) {
        let remaining = offset;
        for (let i = 0; i < this.lines.length; i++) {
            const lineLengthWithNewline = this.lines[i].length + 1; // including \n
            if (remaining < lineLengthWithNewline) {
                return new vscode.Position(i, remaining);
            }
            remaining -= lineLengthWithNewline;
        }
        return new vscode.Position(this.lines.length - 1, this.lines[this.lines.length - 1].length);
    }
}

// 1. Test DefinitionProvider
function testDefinitionProvider() {
    console.log('Running DefinitionProvider tests...');
    
    const tempFile = path.resolve(__dirname, 'temp_test.mtf');
    const importFile = path.resolve(__dirname, 'imported_lib.mtf');
    
    const importContent = `
    imported_var = C4
    imported_template(x) = x * 2
    `;
    
    const mainContent = `
    import "imported_lib.mtf" as lib
    
    my_var = G3
    my_template(y) = y | transpose(2)
    
    main = { my_var, lib.imported_var }
    `;
    
    fs.writeFileSync(importFile, importContent, 'utf8');
    fs.writeFileSync(tempFile, mainContent, 'utf8');
    
    try {
        const provider = new MotifDefinitionProvider();
        const document = new MockDocument(tempFile, mainContent);
        
        const pos1 = new vscode.Position(6, 15);
        const loc1 = provider.provideDefinition(document, pos1, null);
        assert.ok(loc1, 'Definition for my_var should be found');
        assert.strictEqual(loc1.position.line, 3, 'my_var should be defined on line 3');
        
        const pos2 = new vscode.Position(6, 25);
        const loc2 = provider.provideDefinition(document, pos2, null);
        assert.ok(loc2, 'Definition for lib.imported_var should be found');
        assert.strictEqual(loc2.position.line, 1, 'imported_var should be defined on line 1');

        // Go-to-definition via unquoted stdlib imports (default alias and explicit alias)
        const stdDoc = new MockDocument(tempFile, 'import std.drums\nimport std.chords as c\nmain = { drums.chimes, c.Cmaj }\n');
        const locDrums = provider.provideDefinition(stdDoc, new vscode.Position(2, 16), null);
        assert.ok(locDrums, 'Definition for drums.chimes should be found via import std.drums');
        assert.ok(locDrums.uri.fsPath.endsWith('midi_drums.mtf'), 'drums.chimes should jump to midi_drums.mtf');

        const locChords = provider.provideDefinition(stdDoc, new vscode.Position(2, 26), null);
        assert.ok(locChords, 'Definition for c.Cmaj should be found via import std.chords as c');
        assert.ok(locChords.uri.fsPath.endsWith('standard_chords.mtf'), 'c.Cmaj should jump to standard_chords.mtf');

        // Undefined symbol in an untitled buffer returns null without throwing ENOENT
        const untitledDoc = new MockDocument('Untitled-1', 'main = undefined_sym\n', { scheme: 'untitled', isUntitled: true });
        const locMissing = provider.provideDefinition(untitledDoc, new vscode.Position(0, 10), null);
        assert.strictEqual(locMissing, null, 'Undefined symbol in untitled buffer should return null safely');

        // Transitive import navigation (a.b.leaf) jumps to leaf's defining file
        const transDir = fs.mkdtempSync(path.join(__dirname, '.tmp_trans_def_'));
        try {
            const leafFile = path.join(transDir, 'leaf.mtf');
            const midFile = path.join(transDir, 'mid.mtf');
            const topFile = path.join(transDir, 'top.mtf');
            fs.writeFileSync(leafFile, 'leaf_note = E4\n', 'utf8');
            fs.writeFileSync(midFile, 'import "leaf.mtf" as b\n', 'utf8');
            const topText = 'import "mid.mtf" as a\nmain = a.b.leaf_note\n';
            fs.writeFileSync(topFile, topText, 'utf8');
            const topDoc = new MockDocument(topFile, topText);
            const locTrans = provider.provideDefinition(topDoc, new vscode.Position(1, 13), null);
            assert.ok(locTrans, 'Transitive definition for a.b.leaf_note should be found');
            assert.strictEqual(path.resolve(locTrans.uri.fsPath), path.resolve(leafFile));
            assert.strictEqual(locTrans.position.line, 0);
        } finally {
            fs.rmSync(transDir, { recursive: true, force: true });
        }

        console.log('  DefinitionProvider tests passed!');
    } finally {
        if (fs.existsSync(tempFile)) fs.unlinkSync(tempFile);
        if (fs.existsSync(importFile)) fs.unlinkSync(importFile);
    }
}

// 2. Test CompletionItemProvider
function testCompletionProvider() {
    console.log('Running CompletionItemProvider tests...');
    
    const tempFile = path.resolve(__dirname, 'temp_test.mtf');
    const importFile = path.resolve(__dirname, 'imported_lib.mtf');
    const subDir = path.resolve(__dirname, 'tmp_import_sub');
    const subFile = path.join(subDir, 'nested_theme.mtf');
    
    const importContent = `
    imported_var = C4
    `;
    
    const mainContent = `
    import "imported_lib.mtf" as lib
    my_var = G3
    main = my_var
    `;
    
    fs.mkdirSync(subDir, { recursive: true });
    fs.writeFileSync(importFile, importContent, 'utf8');
    fs.writeFileSync(subFile, 'theme = E4\n', 'utf8');
    fs.writeFileSync(tempFile, mainContent, 'utf8');
    
    try {
        const provider = new MotifCompletionItemProvider();
        const document = new MockDocument(tempFile, mainContent);
        
        // Context-aware key completions
        const docKey = new MockDocument('dummy.mtf', 'metadata: {\n  key: "');
        const posKey = new vscode.Position(1, 8);
        const completionsKey = provider.provideCompletionItems(docKey, posKey, null, null);
        assert.ok(completionsKey.some(c => c.label === 'F#'), 'Should suggest F# key signature inside metadata key string');

        // Context-aware scale completions (no unsupported blues scale)
        const docScale = new MockDocument('dummy.mtf', 'metadata: {\n  scale: "');
        const posScale = new vscode.Position(1, 10);
        const completionsScale = provider.provideCompletionItems(docScale, posScale, null, null);
        assert.ok(completionsScale.some(c => c.label === 'dorian'), 'Should suggest dorian scale name inside metadata scale string');
        assert.ok(!completionsScale.some(c => c.label === 'blues'), 'Should not suggest unsupported blues scale');

        // Metadata keyword & snippet completions at statement start
        const docMetaStart = new MockDocument('dummy.mtf', 'meta');
        const completionsMetaStart = provider.provideCompletionItems(docMetaStart, new vscode.Position(0, 4), null, null);
        const metaKw = completionsMetaStart.find(c => c.label === 'metadata' && c.kind === vscode.CompletionItemKind.Keyword);
        const metaSnip = completionsMetaStart.find(c => c.kind === vscode.CompletionItemKind.Snippet && c.filterText === 'metadata');
        assert.ok(metaKw, 'Should suggest metadata keyword at statement start');
        assert.ok(metaSnip, 'Should suggest metadata: { ... } snippet at statement start');
        assert.ok(metaSnip.insertText instanceof vscode.SnippetString && metaSnip.insertText.value.includes('metadata: {'), 'Metadata snippet should insert metadata block');

        // Metadata keys inside metadata: { ... } block
        const docInsideMeta = new MockDocument('dummy.mtf', 'metadata: {\n  te');
        const completionsInsideMeta = provider.provideCompletionItems(docInsideMeta, new vscode.Position(1, 4), null, null);
        assert.ok(completionsInsideMeta.some(c => c.label === 'tempo'), 'Should suggest tempo key inside metadata block');
        assert.ok(!completionsInsideMeta.some(c => c.label === 'transpose'), 'Should not suggest pipeline builtins inside metadata block');

        // Instrument completions with spaced filterText for mid-string matching
        const docInst = new MockDocument('dummy.mtf', 'main = C4 | instrument("guit');
        const completionsInst = provider.provideCompletionItems(docInst, new vscode.Position(0, 28), null, null);
        const distGuitar = completionsInst.find(c => c.label === 'distortionguitar');
        assert.ok(distGuitar, 'Should suggest distortionguitar');
        assert.ok(distGuitar.filterText && distGuitar.filterText.includes('distortion guitar'), 'Instrument filterText should contain spaced words for partial/mid-string matching');
        assert.ok(completionsInst.some(c => c.label === 'lead3calliope'), 'Should suggest compiler-valid lead3calliope');
        assert.ok(!completionsInst.some(c => c.label === 'calliope'), 'Should not suggest invalid calliope alias');

        // Drum-kit-only completions inside drums("...")
        const docDrums = new MockDocument('dummy.mtf', 'main = C4 | drums("pow');
        const completionsDrums = provider.provideCompletionItems(docDrums, new vscode.Position(0, 22), null, null);
        assert.strictEqual(completionsDrums.length, 8, 'drums() should suggest exactly the 8 GM drum kits');
        const powerKit = completionsDrums.find(c => c.label === 'powerkit');
        assert.ok(powerKit, 'drums() should suggest powerkit');
        assert.ok(powerKit.filterText && powerKit.filterText.includes('power kit drum'), 'Drum kit filterText should include spaced words and drum');
        assert.ok(!completionsDrums.some(c => c.label === 'acousticgrandpiano'), 'drums() must not suggest melodic instruments');
        assert.ok(!completionsDrums.some(c => c.label === 'distortionguitar'), 'drums() must not suggest melodic instruments');

        // User template ending in drums should not trigger drum-kit completions
        const docMyDrums = new MockDocument('dummy.mtf', 'main = my_drums("');
        const completionsMyDrums = provider.provideCompletionItems(docMyDrums, new vscode.Position(0, 17), null, null);
        assert.ok(!completionsMyDrums.some(c => c.label === 'powerkit'), 'my_drums(" should not trigger drum-kit completions');

        // Import filename completions: local .mtf files (including nested) + bundled stdlib
        const docImportRoot = new MockDocument(tempFile, 'import "');
        const completionsImportRoot = provider.provideCompletionItems(docImportRoot, new vscode.Position(0, 8), null, null);
        assert.ok(completionsImportRoot.some(c => c.label === 'imported_lib.mtf'), 'Should suggest sibling local .mtf file');
        assert.ok(completionsImportRoot.some(c => c.label === 'tmp_import_sub/nested_theme.mtf'), 'Should suggest nested local .mtf file');
        assert.ok(completionsImportRoot.some(c => c.label === 'standard_chords.mtf'), 'Should suggest bundled standard_chords.mtf');
        assert.ok(completionsImportRoot.some(c => c.label === 'midi_drums.mtf'), 'Should suggest bundled midi_drums.mtf');
        assert.ok(!completionsImportRoot.some(c => c.label === 'temp_test.mtf'), 'Should not suggest self-importing current document');

        // Import filename completions inside explicit relative directory prefix
        const docImportSub = new MockDocument(tempFile, 'import "tmp_import_sub/');
        const completionsImportSub = provider.provideCompletionItems(docImportSub, new vscode.Position(0, 23), null, null);
        assert.ok(completionsImportSub.some(c => c.label === 'tmp_import_sub/nested_theme.mtf'), 'Should suggest .mtf files inside explicit subdirectory');
        assert.ok(!completionsImportSub.some(c => c.label === 'standard_chords.mtf'), 'Should not mix root stdlib into explicit subdirectory prefix');

        // Unquoted standard library module completions (`import ` and `import std.`)
        const docStdImport = new MockDocument(tempFile, 'import std.');
        const completionsStdImport = provider.provideCompletionItems(docStdImport, new vscode.Position(0, 11), null, null);
        assert.ok(completionsStdImport.some(c => c.label === 'std.drums'), 'Should suggest std.drums after import std.');
        assert.ok(completionsStdImport.some(c => c.label === 'std.chords'), 'Should suggest std.chords after import std.');

        // Member completions via unquoted `import std.drums` (including extended GM2/GS drums)
        const docStdMembers = new MockDocument(tempFile, 'import std.drums\nmain = drums.');
        const completionsStdMembers = provider.provideCompletionItems(docStdMembers, new vscode.Position(1, 13), null, null);
        assert.ok(completionsStdMembers.some(c => c.label === 'drums.kick'), 'Should suggest drums.kick via import std.drums');
        assert.ok(completionsStdMembers.some(c => c.label === 'drums.chimes'), 'Should suggest drums.chimes via import std.drums');
        assert.ok(completionsStdMembers.some(c => c.label === 'drums.high_q'), 'Should suggest drums.high_q via import std.drums');

        // Custom variable completions in expression context (no pipeline builtins without '|')
        const pos = new vscode.Position(3, 12);
        const completions = provider.provideCompletionItems(document, pos, null, null);
        assert.ok(completions.some(c => c.label === 'my_var'), 'Should suggest local variable my_var');
        assert.ok(completions.some(c => c.label === 'lib.imported_var'), 'Should suggest imported variable lib.imported_var');
        assert.ok(!completions.some(c => c.label === 'volume'), 'Should not suggest pipeline builtins without pipe operator');
        assert.ok(!completions.some(c => c.label === 'crescendo'), 'Should not suggest pipeline builtins in expression RHS without pipe');

        // Pipeline stage completions after '|' (same line and multiline continuation)
        const pipeDoc = new MockDocument(tempFile, 'main = my_var | ');
        const pipeCompletions = provider.provideCompletionItems(pipeDoc, new vscode.Position(0, 16), null, null);
        assert.ok(pipeCompletions.some(c => c.label === 'volume'), 'Should suggest volume builtin after |');
        assert.ok(pipeCompletions.some(c => c.label === 'part'), 'Should suggest part builtin after |');
        assert.ok(pipeCompletions.some(c => c.label === 'shift_octave'), 'Should suggest shift_octave builtin after |');
        assert.ok(!pipeCompletions.some(c => c.label === 'octave'), 'Should not suggest removed octave() builtin');
        assert.ok(pipeCompletions.some(c => c.label === 'key'), 'Should suggest scoped key() builtin after |');
        assert.ok(!pipeCompletions.some(c => c.label === 'velocity'), 'Should not suggest removed velocity alias');
        assert.ok(!pipeCompletions.some(c => c.label === 'channel'), 'Should not suggest removed channel alias');
        assert.ok(!pipeCompletions.some(c => c.label === 'my_var'), 'Pipeline stage should not suggest local variables');

        const multilinePipeDoc = new MockDocument(tempFile, 'main = my_var\n  | c');
        const multilinePipeComps = provider.provideCompletionItems(multilinePipeDoc, new vscode.Position(1, 5), null, null);
        assert.ok(multilinePipeComps.some(c => c.label === 'crescendo'), 'Should suggest crescendo after | on indented line');

        const nextLineAfterTrailingPipeDoc = new MockDocument(tempFile, 'main = my_var |\n  c');
        const nextLineAfterPipeComps = provider.provideCompletionItems(nextLineAfterTrailingPipeDoc, new vscode.Position(1, 3), null, null);
        assert.ok(nextLineAfterPipeComps.some(c => c.label === 'crescendo'), 'Should suggest pipeline builtins on line following trailing |');

        // Top-level blank/prefix lines should not suggest pipeline builtins or variables, only statement starters
        const blankLineDoc = new MockDocument(tempFile, 'my_var = C4\nc');
        const blankLineComps = provider.provideCompletionItems(blankLineDoc, new vscode.Position(1, 1), null, null);
        assert.ok(!blankLineComps.some(c => c.label === 'crescendo'), 'Blank/statement-start line must not suggest crescendo');
        assert.ok(!blankLineComps.some(c => c.label === 'my_var'), 'Statement-start line must not suggest variables');
        assert.ok(blankLineComps.some(c => c.label === 'metadata'), 'Statement-start line should suggest metadata');
        assert.ok(blankLineComps.some(c => c.label === 'import'), 'Statement-start line should suggest import');

        // Line comments suppress completions
        const commentDoc = new MockDocument(tempFile, '// c');
        const commentComps = provider.provideCompletionItems(commentDoc, new vscode.Position(0, 4), null, null);
        assert.strictEqual(commentComps.length, 0, 'Comments should return no completions');

        // each(...) target completions suggest templates + builtins, not plain variables
        const eachDoc = new MockDocument(tempFile, 'my_tmpl(x) = x\nmy_var = C4\nmain = [C4] | each(');
        const eachComps = provider.provideCompletionItems(eachDoc, new vscode.Position(2, 19), null, null);
        assert.ok(eachComps.some(c => c.label === 'my_tmpl'), 'each( should suggest local templates');
        assert.ok(eachComps.some(c => c.label === 'transpose'), 'each( should suggest builtins');
        assert.ok(!eachComps.some(c => c.label === 'my_var'), 'each( should not suggest plain non-template variables');

        const nestedEachDoc = new MockDocument(tempFile, 'my_tmpl(x) = x\nmy_var = C4\nmain = [[C4]] | each(each, ');
        const nestedEachComps = provider.provideCompletionItems(nestedEachDoc, new vscode.Position(2, 27), null, null);
        assert.ok(nestedEachComps.some(c => c.label === 'my_tmpl'), 'each(each, should suggest local templates');
        assert.ok(nestedEachComps.some(c => c.label === 'sustain'), 'each(each, should suggest builtins');
        assert.ok(!nestedEachComps.some(c => c.label === 'my_var'), 'each(each, should not suggest plain variables');

        // Context-aware completions inside key("...") / key(tonic="...") and key("D", "...") / key(scale="...")
        const keyTonicComp = provider.provideCompletionItems(new MockDocument('dummy.mtf', 'main = [1, 3] | key("'), new vscode.Position(0, 21), null, null);
        assert.ok(keyTonicComp.some(c => c.label === 'Eb'), 'Should suggest key names inside key("...")');
        const keyScaleComp = provider.provideCompletionItems(new MockDocument('dummy.mtf', 'main = [1, 3] | key("D", "'), new vscode.Position(0, 26), null, null);
        assert.ok(keyScaleComp.some(c => c.label === 'minor'), 'Should suggest scale names as second argument of key()');
        const keyKwScaleComp = provider.provideCompletionItems(new MockDocument('dummy.mtf', 'main = [1, 3] | key(scale="'), new vscode.Position(0, 27), null, null);
        assert.ok(keyKwScaleComp.some(c => c.label === 'dorian'), 'Should suggest scale names inside key(scale="...")');

        // Keyword args for instrument(name="...") and drums(kit="...")
        const kwInstComp = provider.provideCompletionItems(new MockDocument('dummy.mtf', 'main = C4 | instrument(name="guit'), new vscode.Position(0, 33), null, null);
        assert.ok(kwInstComp.some(c => c.label === 'distortionguitar'), 'Should suggest instruments inside instrument(name="...")');
        const kwDrumsComp = provider.provideCompletionItems(new MockDocument('dummy.mtf', 'main = C4 | drums(kit="pow'), new vscode.Position(0, 26), null, null);
        assert.strictEqual(kwDrumsComp.length, 8, 'drums(kit="...") should suggest the 8 GM drum kits');

        // Metadata key/scale string completions must not fire outside metadata: { ... }
        const nonMetaKeyComp = provider.provideCompletionItems(new MockDocument('dummy.mtf', 'main = key: "'), new vscode.Position(0, 13), null, null);
        assert.ok(!nonMetaKeyComp.some(c => c.label === 'F#'), 'key: "..." outside metadata block should not suggest metadata key names');

        // Templates use CompletionItemKind.Function while variables use CompletionItemKind.Variable
        const tmplKindDoc = new MockDocument('dummy.mtf', 'my_tmpl(x) = x\nmy_var = C4\nmain = ');
        const tmplKindComps = provider.provideCompletionItems(tmplKindDoc, new vscode.Position(2, 7), null, null);
        const tmplItem = tmplKindComps.find(c => c.label === 'my_tmpl');
        const varItem = tmplKindComps.find(c => c.label === 'my_var');
        assert.strictEqual(tmplItem.kind, vscode.CompletionItemKind.Function, 'Template completion should use Function kind');
        assert.strictEqual(varItem.kind, vscode.CompletionItemKind.Variable, 'Variable completion should use Variable kind');

        console.log('  CompletionItemProvider tests passed!');
    } finally {
        if (fs.existsSync(tempFile)) fs.unlinkSync(tempFile);
        if (fs.existsSync(importFile)) fs.unlinkSync(importFile);
        if (fs.existsSync(subDir)) fs.rmSync(subDir, { recursive: true, force: true });
    }
}

// 3. Test HoverProvider
function testHoverProvider() {
    console.log('Running HoverProvider tests...');
    const provider = new MotifHoverProvider();
    
    // Test 1: Built-in function docs
    const docBuiltin = new MockDocument('dummy.mtf', 'main = C4 | transpose(2)');
    const posBuiltin = new vscode.Position(0, 16); // hover on 'transpose'
    const hoverBuiltin = provider.provideHover(docBuiltin, posBuiltin, null);
    assert.ok(hoverBuiltin, 'Hover for transpose should exist');
    assert.ok(hoverBuiltin.contents.value.includes('Transposes pitches'), 'Hover documentation should contain transpose description');

    // Test 2: Scale degree resolution hover (key G major, octave 4)
    const docScaleDeg = new MockDocument('dummy.mtf', `
    metadata: {
        key: "G",
        scale: "major",
        octave: 4,
    }
    main = 4#
    `);
    const posScaleDeg = new vscode.Position(6, 12); // hover on '4#'
    const hoverScaleDeg = provider.provideHover(docScaleDeg, posScaleDeg, null);
    assert.ok(hoverScaleDeg, 'Hover for scale degree 4# should exist');
    assert.ok(hoverScaleDeg.contents.value.includes('Scale degree resolution'), 'Hover header casing should use sentence case');
    assert.ok(hoverScaleDeg.contents.value.includes('in key of G major, octave 4'), 'Hover header key/scale casing should match');
    assert.ok(hoverScaleDeg.contents.value.includes('Resolves to: `C#5`'), 'Should resolve degree 4# to C#5 in G major');
    assert.ok(!hoverScaleDeg.contents.value.includes('MIDI'), 'MIDI note numbers must be excluded as per feedback');

    // Test 2b: Multi-digit scale degrees (8#, 9@5) resolve in hover; plain multi-digit numbers (tempo: 120) do not
    const docMultiDeg = new MockDocument('dummy.mtf', `metadata: { key: "G", scale: "major", tempo: 120, octave: 4 }\nmain = [8#, 9@5, 10b@-1]`);
    const hoverDeg8Sharp = provider.provideHover(docMultiDeg, new vscode.Position(1, 9), null);
    assert.ok(hoverDeg8Sharp, 'Hover for multi-digit scale degree 8# should exist');
    assert.ok(hoverDeg8Sharp.contents.value.includes('Resolves to: `G#5`'), 'Should resolve 8# to G#5 in G major');

    const hoverDeg9Oct5 = provider.provideHover(docMultiDeg, new vscode.Position(1, 13), null);
    assert.ok(hoverDeg9Oct5, 'Hover for multi-digit scale degree 9@5 should exist');
    assert.ok(hoverDeg9Oct5.contents.value.includes('Resolves to: `A6`'), 'Should resolve 9@5 to A6 in G major');

    const hoverTempoNum = provider.provideHover(docMultiDeg, new vscode.Position(0, 46), null);
    assert.strictEqual(hoverTempoNum, null, 'Plain multi-digit integer like tempo 120 should not show scale degree hover');

    // Test 3: each documentation hover
    const docEach = new MockDocument('dummy.mtf', 'main = C4 | each(transpose)');
    const posEach = new vscode.Position(0, 14); // hover on 'each'
    const hoverEach = provider.provideHover(docEach, posEach, null);
    assert.ok(hoverEach, 'Hover for each should exist');
    assert.ok(hoverEach.contents.value.includes('built-in function'), 'Hover documentation for each should mention built-ins');

    // Test 4: fermata, sustain, and octave hover docs match compiler spec
    const docFermata = new MockDocument('dummy.mtf', 'main = C4 | fermata(3/2)');
    const hoverFermata = provider.provideHover(docFermata, new vscode.Position(0, 15), null);
    assert.ok(hoverFermata, 'Hover for fermata should exist');
    assert.ok(hoverFermata.contents.value.includes('fermata(3/2)'), 'Hover for fermata should show rational example 3/2');
    assert.strictEqual(provider.provideHover(new MockDocument('dummy.mtf', 'main = C4 | velocity(100)'), new vscode.Position(0, 15), null), null);
    assert.strictEqual(provider.provideHover(new MockDocument('dummy.mtf', 'main = C4 | channel(1)'), new vscode.Position(0, 15), null), null);

    const hoverSustain = provider.provideHover(new MockDocument('dummy.mtf', 'main = C4 | sustain(1)'), new vscode.Position(0, 15), null);
    assert.ok(hoverSustain, 'Hover for sustain should exist');
    assert.ok(hoverSustain.contents.value.includes('sustain([enabled])'), 'Hover for sustain should document [enabled] signature');
    assert.ok(!hoverSustain.contents.value.includes('sustain(true)'), 'Hover for sustain must not use invalid boolean literal true');

    const hoverShiftOctave = provider.provideHover(new MockDocument('dummy.mtf', 'main = C4 | shift_octave(-1)'), new vscode.Position(0, 18), null);
    assert.ok(hoverShiftOctave, 'Hover for shift_octave should exist');
    assert.ok(hoverShiftOctave.contents.value.includes('shift_octave(octaves)'), 'Hover for shift_octave should document octaves signature');
    assert.ok(hoverShiftOctave.contents.value.includes('octaves * 12 semitones'), 'Hover for shift_octave should document relative octave shift behavior');
    assert.strictEqual(provider.provideHover(new MockDocument('dummy.mtf', 'main = C4 | octave(5)'), new vscode.Position(0, 15), null), null, 'Removed octave() builtin should not show hover docs');

    const hoverDrums = provider.provideHover(new MockDocument('dummy.mtf', 'main = C4 | drums("powerkit")'), new vscode.Position(0, 15), null);
    assert.ok(hoverDrums, 'Hover for drums should exist');
    assert.ok(hoverDrums.contents.value.includes('drums([kit])'), 'Hover for drums should document drums([kit]) signature');
    assert.ok(hoverDrums.contents.value.includes('part("drums")'), 'Hover for drums should explain part("drums") shorthand');

    const hoverKey = provider.provideHover(new MockDocument('dummy.mtf', 'main = [1, 3] | key("G")'), new vscode.Position(0, 17), null);
    assert.ok(hoverKey, 'Hover for key should exist');
    assert.ok(hoverKey.contents.value.includes('key([tonic][, scale])'), 'Hover for key should document key([tonic][, scale]) signature');

    console.log('  HoverProvider tests passed!');
}

// 4. Test SignatureHelpProvider
function testSignatureHelpProvider() {
    console.log('Running SignatureHelpProvider tests...');
    
    const tempFile = path.resolve(__dirname, 'temp_test.mtf');
    const mainContent = `
    my_template(x, y) = [x, y]
    main = my_template(C4, 
    `;
    fs.writeFileSync(tempFile, mainContent, 'utf8');

    try {
        const provider = new MotifSignatureHelpProvider();
        const document = new MockDocument(tempFile, mainContent);
        
        // Signature help inside my_template(C4, 
        const pos = new vscode.Position(2, 26);
        const sigHelp = provider.provideSignatureHelp(document, pos, null, null);
        assert.ok(sigHelp, 'SignatureHelp should exist');
        assert.strictEqual(sigHelp.signatures[0].label, 'my_template(x, y)', 'Signature label should match my_template');
        assert.strictEqual(sigHelp.activeParameter, 1, 'Active parameter index should be 1 (y) due to the trailing comma');

        // Signature help inside drums(
        const drumsSigHelp = provider.provideSignatureHelp(new MockDocument('dummy.mtf', 'main = C4 | drums('), new vscode.Position(0, 18), null, null);
        assert.ok(drumsSigHelp, 'SignatureHelp for drums() should exist');
        assert.strictEqual(drumsSigHelp.signatures[0].label, 'drums([kit])', 'Signature label should be drums([kit])');

        // Signature help for template imported via `import std.chords`
        const stdChordsSigDoc = new MockDocument(tempFile, 'import std.chords\nmain = chords.major(');
        const stdChordsSig = provider.provideSignatureHelp(stdChordsSigDoc, new vscode.Position(1, 20), null, null);
        assert.ok(stdChordsSig, 'SignatureHelp for chords.major() should exist via import std.chords');
        assert.strictEqual(stdChordsSig.signatures[0].label, 'chords.major(base)', 'Signature label should resolve imported std.chords template');

        // Keyword argument active parameter matching on built-in (`arpeggiate(direction=`)
        const kwBuiltinDoc = new MockDocument('dummy.mtf', 'main = <C4, E4> | arpeggiate(direction="de');
        const kwBuiltinSig = provider.provideSignatureHelp(kwBuiltinDoc, new vscode.Position(0, 42), null, null);
        assert.ok(kwBuiltinSig, 'SignatureHelp for arpeggiate keyword arg should exist');
        assert.strictEqual(kwBuiltinSig.signatures[0].label, 'arpeggiate([step][, direction])');
        assert.strictEqual(kwBuiltinSig.activeParameter, 1, 'Keyword argument direction= should highlight the direction parameter');

        // Template with default parameter values & keyword argument highlighting
        const defTmplContent = 'arp_bar(chord, step=1/8, reps=2) = [chord | arpeggiate(step=step)] * reps\nmain = arp_bar(<C4, E4>, reps=';
        fs.writeFileSync(tempFile, defTmplContent, 'utf8');
        const defTmplDoc = new MockDocument(tempFile, defTmplContent);
        const defTmplSig = provider.provideSignatureHelp(defTmplDoc, new vscode.Position(1, 30), null, null);
        assert.ok(defTmplSig, 'SignatureHelp for template with defaults should exist');
        assert.strictEqual(defTmplSig.signatures[0].label, 'arp_bar(chord, step=1/8, reps=2)');
        assert.strictEqual(defTmplSig.activeParameter, 2, 'Keyword argument reps= should highlight parameter index 2');

        // Multi-line template call & unsaved local template without analysisCache
        const multilineDoc = new MockDocument(
            'Untitled-Sig',
            'unsaved_arp(chord, step=1/8, reps=2) = chord\nmain = unsaved_arp(\n  <C4, E4>, // chord\n  reps=',
            { scheme: 'untitled', isUntitled: true }
        );
        const multilineSig = provider.provideSignatureHelp(multilineDoc, new vscode.Position(3, 7), null, null);
        assert.ok(multilineSig, 'SignatureHelp should work across multi-line calls in unsaved buffers');
        assert.strictEqual(multilineSig.signatures[0].label, 'unsaved_arp(chord, step=1/8, reps=2)');
        assert.strictEqual(multilineSig.activeParameter, 2);

        console.log('  SignatureHelpProvider tests passed!');
    } finally {
        if (fs.existsSync(tempFile)) fs.unlinkSync(tempFile);
    }
}

// 5. Test FormattingProvider
function testFormattingProvider() {
    console.log('Running FormattingProvider tests...');
    const provider = new MotifFormattingEditProvider();
    
    const code = `
metadata:{
key: "F",
scale: "minor",
}
my_var  =  [C4,D4, E4]
my_beat  =  d.kick  :  1/4
params  =  foo(dur  :  4)
ext_deg  =  [8#  :  1/4, 9@5  /  8]
tmpl(x, dur = 1/4)  =  x | arpeggiate(direction = "desc")
    `;
    const document = new MockDocument('dummy.mtf', code);
    const options = { insertSpaces: true, tabSize: 4 };
    
    const edits = provider.provideDocumentFormattingEdits(document, options, null);
    assert.ok(edits.length > 0, 'Should generate formatting edits');
    
    // Check if metadata header and entries get normalized spacing
    const editedLine1 = edits.find(e => e.range.start.line === 1);
    assert.ok(editedLine1 && editedLine1.newText === 'metadata: {', 'Should format metadata: { spacing');

    const editedLine2 = edits.find(e => e.range.start.line === 2);
    assert.ok(editedLine2.newText.includes('key: "F"'), 'Should format metadata key: value');
    
    const editedLine5 = edits.find(e => e.range.start.line === 5);
    assert.ok(editedLine5.newText.includes('my_var = [C4, D4, E4]'), 'Should normalize spacing around = and commas');

    const editedLine6 = edits.find(e => e.range.start.line === 6);
    assert.ok(editedLine6.newText.includes('my_beat = d.kick:1/4'), 'Should format imported variable duration tightly');

    const editedLine7 = edits.find(e => e.range.start.line === 7);
    assert.ok(editedLine7.newText.includes('dur:4'), 'Should format duration colons tightly');

    const editedLine8 = edits.find(e => e.range.start.line === 8);
    assert.ok(editedLine8 && editedLine8.newText.includes('[8#:1/4, 9@5/8]'), 'Should format multi-digit scale degree durations tightly');

    const editedLine9 = edits.find(e => e.range.start.line === 9);
    assert.ok(
        editedLine9 && editedLine9.newText === 'tmpl(x, dur=1/4) = x | arpeggiate(direction="desc")',
        `Should pad top-level '=' while keeping default/kwarg '=' tight inside parentheses (got: ${editedLine9 && editedLine9.newText})`
    );

    // String URLs with //, brackets inside strings, indented comments, and rest durations
    const edgeCode = [
        'metadata: {',
        '  source: "https://example.com/song",',
        '  title: "Open ( paren",',
        '}',
        'main = [',
        '  // indented comment',
        '  ~ / 4, ~ / 4., C4',
        ']'
    ].join('\n');
    const edgeDoc = new MockDocument('dummy_edge.mtf', edgeCode);
    const edgeEdits = provider.provideDocumentFormattingEdits(edgeDoc, { insertSpaces: true, tabSize: 2 }, null);
    const formattedLines = edgeCode.split('\n');
    for (const e of edgeEdits) {
        formattedLines[e.range.start.line] = e.newText;
    }
    assert.strictEqual(formattedLines[1], '  source: "https://example.com/song",', 'Should preserve // inside string literals');
    assert.strictEqual(formattedLines[2], '  title: "Open ( paren",', 'Should not let brackets inside strings affect indentation');
    assert.strictEqual(formattedLines[5], '  // indented comment', 'Should preserve block indentation on comment-only lines');
    assert.strictEqual(formattedLines[6], '  ~/4, ~/4., C4', 'Should tighten rest durations');
    assert.strictEqual(formattedLines[7], ']', 'Closing bracket should remain at column 0');

    console.log('  FormattingProvider tests passed!');
}

// 6. Test Diagnostics (Linter)
function testLinterDiagnostics() {
    console.log('Running LinterDiagnostics tests...');
    
    const tempFile = path.resolve(__dirname, 'temp_test.mtf');
    const code = `
    import "imported_lib.mtf" as chords
    down(chord) = chord
    a = b
    b = a
    my_pitch = D4
    unused_var = G3
    main = [undefined_var, down(<A5, F, E, D>)]
    `;
    fs.writeFileSync(tempFile, code, 'utf8');

    try {
        const document = new MockDocument(tempFile, code);
        const diagnosticCollection = vscode.languages.createDiagnosticCollection('motif');
        
        updateDiagnostics(document, diagnosticCollection);
        const diags = diagnosticCollection.get(document.uri);
        assert.ok(diags, 'Diagnostics list should exist');

        // Check circular reference diagnostic
        const circularDiag = diags.find(d => d.message.includes('Circular reference detected'));
        assert.ok(circularDiag, 'Should flag circular reference error');
        assert.strictEqual(circularDiag.severity, vscode.DiagnosticSeverity.Error);

        // Check unused variable diagnostic
        const unusedDiag = diags.find(d => d.message.includes('never used'));
        assert.ok(unusedDiag, 'Should flag unused variable warning');
        assert.strictEqual(unusedDiag.severity, vscode.DiagnosticSeverity.Warning);
        assert.ok(unusedDiag.tags.includes(vscode.DiagnosticTag.Unnecessary), 'Unused warning must be marked unnecessary/dimmed');

        // Check undefined variable diagnostic
        const undefinedDiag = diags.find(d => d.message.includes('not defined'));
        assert.ok(undefinedDiag, 'Should flag undefined variable error');
        assert.strictEqual(undefinedDiag.severity, vscode.DiagnosticSeverity.Error);

        // Check that chord arguments with commas are not flagged as multiple arguments
        assert.ok(!diags.some(d => d.message.includes('expects')), 'Should not trigger parameter mismatch for chords');

        console.log('  LinterDiagnostics tests passed!');
    } finally {
        if (fs.existsSync(tempFile)) fs.unlinkSync(tempFile);
    }
}

// 7. Test CodeLens Provider
function testCodeLensProvider() {
    console.log('Running CodeLensProvider tests...');
    
    const { MotifCodeLensProvider, analysisCache } = require('./extension.js');
    const provider = new MotifCodeLensProvider();
    
    const document = new MockDocument('dummy_codelens.mtf', 'main = [C4, D4]\nmy_template(x) = x');
    
    // Seed analysis cache manually (1-based line and column from Lark)
    const analysis = {
        definitions: [
            { name: 'main', type: 'variable', line: 1, column: 1 },
            { name: 'my_template', type: 'template', line: 2, column: 1 }
        ]
    };
    analysisCache.set(document.uri.toString(), analysis);
    
    const codeLenses = provider.provideCodeLenses(document, null);
    
    // We expect only 1 CodeLens for the 'main' variable (since 'my_template' is a template)
    assert.strictEqual(codeLenses.length, 1, 'Should generate exactly 1 CodeLens');
    assert.strictEqual(codeLenses[0].command.title, '▶ Play', 'CodeLens title should be ▶ Play');
    assert.strictEqual(codeLenses[0].command.command, 'motif.playTarget', 'CodeLens command should be playTarget');
    assert.strictEqual(codeLenses[0].command.arguments[0], 'main', 'CodeLens argument should be main');
    assert.strictEqual(codeLenses[0].range.start.line, 0, 'CodeLens range should be at 0-based line 0');
    assert.strictEqual(codeLenses[0].range.start.character, 0, '1-based column 1 should map to 0-based character 0');
    
    console.log('  CodeLensProvider tests passed!');
}

// 8. Test Singleton Output Channels & Activation Wiring
async function testSingletonOutputChannels() {
    console.log('Running SingletonOutputChannel tests...');

    const { activate } = require('./extension.js');
    const tempStorageDir = path.resolve(__dirname, '.tmp_test_storage');

    // Reset mock tracking state
    vscode.window._createdOutputChannels = [];
    vscode.commands._registered.clear();

    const savedExecFile = child_process.execFile;
    const savedSpawn = child_process.spawn;

    const mockDoc = new MockDocument(path.resolve(__dirname, 'dummy_cmd.mtf'), 'main = C4');
    mockDoc.uri.toString = () => `file://${mockDoc.uri.fsPath}`;

    vscode.workspace.textDocuments = [mockDoc];
    vscode.window.activeTextEditor = {
        document: mockDoc,
        selection: {
            isEmpty: true,
            active: new vscode.Position(0, 1)
        }
    };

    // Stub execFile and spawn so command invocations run synchronously without leaking child processes
    child_process.execFile = (file, args, options, cb) => {
        if (args.includes('-f') && args.includes('midi')) {
            cb(null, Buffer.from('MThd\x00\x00\x00\x06'), '');
        } else {
            cb(null, '', '');
        }
    };
    child_process.spawn = () => {
        const handlers = {};
        return {
            stdout: { on: () => {} },
            stderr: { on: () => {} },
            on: (event, handler) => {
                handlers[event] = handler;
                if (event === 'close') {
                    handler(0);
                }
            }
        };
    };

    try {
        const context = {
            subscriptions: [],
            extensionUri: { fsPath: __dirname },
            globalStorageUri: { fsPath: tempStorageDir }
        };

        activate(context);

        assert.strictEqual(vscode.window._createdOutputChannels.length, 2, 'activate() should create exactly 2 singleton output channels');
        const compilerChannel = vscode.window._createdOutputChannels.find(c => c.name === 'Motif Compiler');
        const playbackChannel = vscode.window._createdOutputChannels.find(c => c.name === 'Motif Playback Debug');
        assert.ok(compilerChannel, 'Motif Compiler output channel should be created');
        assert.ok(playbackChannel, 'Motif Playback Debug output channel should be created');
        assert.ok(context.subscriptions.includes(compilerChannel), 'Motif Compiler channel must be registered in subscriptions');
        assert.ok(context.subscriptions.includes(playbackChannel), 'Motif Playback Debug channel must be registered in subscriptions');

        const compileTarget = vscode.commands._registered.get('motif.compileTarget');
        const compileFile = vscode.commands._registered.get('motif.compileFile');
        const playTarget = vscode.commands._registered.get('motif.playTarget');
        const playFile = vscode.commands._registered.get('motif.playFile');

        await compileTarget();
        await compileTarget();
        await compileFile(mockDoc.uri);
        await compileFile(mockDoc.uri);

        await playTarget('main', mockDoc.uri);
        await playTarget('main', mockDoc.uri);
        await playFile(mockDoc.uri);
        await playFile(mockDoc.uri);

        assert.strictEqual(vscode.window._createdOutputChannels.length, 2, 'Repeated compile/play commands must reuse singleton output channels');
        assert.strictEqual(compilerChannel.lines.filter(l => l.startsWith('Running:')).length, 4, 'Compiler channel should log all 4 compile invocations');
        assert.strictEqual(playbackChannel.lines.filter(l => l.startsWith('Spawning compiler:')).length, 4, 'Playback channel should log all 4 playback invocations');

        // Verify disposal through context.subscriptions
        context.subscriptions.forEach(d => {
            if (d && typeof d.dispose === 'function') d.dispose();
        });
        assert.strictEqual(compilerChannel.disposed, true, 'Compiler output channel should be disposed');
        assert.strictEqual(playbackChannel.disposed, true, 'Playback output channel should be disposed');

        console.log('  SingletonOutputChannel tests passed!');
    } finally {
        child_process.execFile = savedExecFile;
        child_process.spawn = savedSpawn;
        vscode.window.activeTextEditor = null;
        vscode.workspace.textDocuments = [];
        if (fs.existsSync(tempStorageDir)) {
            fs.rmSync(tempStorageDir, { recursive: true, force: true });
        }
    }
}

// 9. Test PlaybackProvider debug config propagation & stale-play superseding
async function testPlaybackProviderAndRunPlayback() {
    console.log('Running PlaybackProvider & runPlayback tests...');

    const { MotifPlaybackProvider, runPlayback } = require('./src/playback');
    const savedExecFile = child_process.execFile;

    vscode.workspace._configOverrides = {};
    vscode.workspace._configListeners = [];

    const tempSfDir = fs.mkdtempSync(path.join(__dirname, '.tmp_sf_test_'));
    const customSfPath = path.join(tempSfDir, 'custom.sf2');
    fs.writeFileSync(customSfPath, 'RIFF', 'utf8');

    try {
        vscode.workspace._configOverrides.soundFontPath = customSfPath;
        const provider = new MotifPlaybackProvider(vscode.Uri.file(__dirname));
        const postedMessages = [];
        let messageListener = null;
        let disposeListener = null;

        const mockWebviewView = {
            webview: {
                options: {},
                html: '',
                cspSource: 'https://mock-csp.vscode-cdn.net',
                asWebviewUri: (uri) => uri,
                postMessage: (msg) => postedMessages.push(msg),
                onDidReceiveMessage: (cb) => {
                    messageListener = cb;
                    return { dispose: () => { messageListener = null; } };
                }
            },
            show: () => {},
            onDidDispose: (cb) => {
                disposeListener = cb;
                return { dispose: () => {} };
            }
        };

        provider.resolveWebviewView(mockWebviewView);
        assert.ok(
            mockWebviewView.webview.html.includes('https://mock-csp.vscode-cdn.net'),
            'Webview HTML should inject webview.cspSource into CSP header'
        );
        assert.ok(
            !mockWebviewView.webview.html.includes('${cspSource}'),
            'Webview HTML must not leave unresolved ${cspSource} placeholders'
        );
        assert.ok(
            !mockWebviewView.webview.html.includes("'unsafe-eval'"),
            'Webview CSP must not allow unsafe-eval'
        );
        assert.ok(
            !/connect-src[^;]*\shttps:(?=[\s;])/.test(mockWebviewView.webview.html),
            'Webview CSP connect-src must not allow arbitrary https: origins'
        );
        assert.ok(
            mockWebviewView.webview.options.localResourceRoots.some(u => u.fsPath === tempSfDir),
            'resolveWebviewView should include custom soundFontPath parent directory in localResourceRoots'
        );

        // Changing soundFontPath updates localResourceRoots before posting setSoundFont
        const tempSfDir2 = fs.mkdtempSync(path.join(__dirname, '.tmp_sf_test2_'));
        const customSfPath2 = path.join(tempSfDir2, 'custom2.sf2');
        fs.writeFileSync(customSfPath2, 'RIFF', 'utf8');
        try {
            vscode.workspace._configOverrides.soundFontPath = customSfPath2;
            for (const listener of [...vscode.workspace._configListeners]) {
                listener({ affectsConfiguration: (section) => section === 'motif.soundFontPath' });
            }
            assert.ok(
                mockWebviewView.webview.options.localResourceRoots.some(u => u.fsPath === tempSfDir2),
                'soundFontPath config change should update localResourceRoots'
            );
            assert.strictEqual(postedMessages[0].command, 'setSoundFont');
            postedMessages.length = 0;
        } finally {
            fs.rmSync(tempSfDir2, { recursive: true, force: true });
            delete vscode.workspace._configOverrides.soundFontPath;
        }

        // Initial ready handshake with default debugPlayback = false
        messageListener({ command: 'ready' });
        assert.strictEqual(postedMessages.length, 1, 'ready handshake should post init message');
        assert.strictEqual(postedMessages[0].command, 'init');
        assert.strictEqual(postedMessages[0].debugPlayback, false, 'init should default debugPlayback to false');

        // Live configuration toggle -> true
        vscode.workspace._configOverrides.debugPlayback = true;
        for (const listener of [...vscode.workspace._configListeners]) {
            listener({ affectsConfiguration: (section) => section === 'motif.debugPlayback' });
        }
        assert.strictEqual(postedMessages.length, 2, 'debugPlayback config change should post setDebugPlayback');
        assert.deepStrictEqual(postedMessages[1], { command: 'setDebugPlayback', enabled: true });

        // Live configuration toggle -> false
        vscode.workspace._configOverrides.debugPlayback = false;
        for (const listener of [...vscode.workspace._configListeners]) {
            listener({ affectsConfiguration: (section) => section === 'motif.debugPlayback' });
        }
        assert.deepStrictEqual(postedMessages[2], { command: 'setDebugPlayback', enabled: false });

        // playMIDI posts binary Uint8Array rather than plain JS Array
        postedMessages.length = 0;
        provider.playMIDI(Buffer.from('MThd'), 'melody');
        assert.strictEqual(postedMessages.length, 1);
        assert.ok(postedMessages[0].midiBytes instanceof Uint8Array, 'playMIDI should post a Uint8Array');
        assert.deepStrictEqual(Array.from(postedMessages[0].midiBytes), [0x4d, 0x54, 0x68, 0x64]);

        // Dispose cleans up listeners
        disposeListener();
        assert.strictEqual(vscode.workspace._configListeners.length, 0, 'dispose should remove config listener');

        // Stale runPlayback result should be ignored when a newer playback starts before it finishes
        const pendingCallbacks = [];
        child_process.execFile = (file, args, options, cb) => {
            pendingCallbacks.push({ args, cb });
        };

        const playedCalls = [];
        const stubProvider = {
            playMIDI: (buf, target) => playedCalls.push({ buf, target })
        };
        const playbackChannel = vscode.window.createOutputChannel('Test Playback');
        const mockDoc = new MockDocument(path.resolve(__dirname, 'dummy_play.mtf'), 'a = C4\nb = D4');

        await runPlayback(mockDoc, 'a', stubProvider, playbackChannel);
        await runPlayback(mockDoc, 'b', stubProvider, playbackChannel);
        assert.strictEqual(pendingCallbacks.length, 2, 'Both playback compiles should have started');

        // Complete the newer one first, then the older stale one
        pendingCallbacks[1].cb(null, Buffer.from('MThdBBBB'), '');
        pendingCallbacks[0].cb(null, Buffer.from('MThdAAAA'), '');

        assert.strictEqual(playedCalls.length, 1, 'Superseded playback compile should not invoke playMIDI');
        assert.strictEqual(playedCalls[0].target, 'b', 'Only the latest playback request should play');

        console.log('  PlaybackProvider & runPlayback tests passed!');
    } finally {
        child_process.execFile = savedExecFile;
        vscode.workspace._configOverrides = {};
        vscode.workspace._configListeners = [];
        if (fs.existsSync(tempSfDir)) {
            fs.rmSync(tempSfDir, { recursive: true, force: true });
        }
    }
}

// 10. Test WebviewPlayer debug gating & completion/restart state
async function testWebviewPlayer() {
    console.log('Running WebviewPlayer tests...');

    const playerSrcPath = path.resolve(__dirname, 'src', 'webview', 'player.js');
    const playerSource = fs.readFileSync(playerSrcPath, 'utf8');
    const transformed = esbuild.transformSync(playerSource, {
        loader: 'js',
        format: 'cjs',
        target: 'es2020'
    });

    function createMockClassList() {
        const classes = new Set();
        return {
            add: (c) => classes.add(c),
            remove: (c) => classes.delete(c),
            contains: (c) => classes.has(c),
            toggle: (c, force) => {
                if (force === undefined) {
                    if (classes.has(c)) classes.delete(c);
                    else classes.add(c);
                } else if (force) {
                    classes.add(c);
                } else {
                    classes.delete(c);
                }
            }
        };
    }

    function createMockElement(initial = {}) {
        const listeners = {};
        return Object.assign({
            disabled: false,
            textContent: '',
            title: '',
            value: '0',
            classList: createMockClassList(),
            addEventListener: (event, fn) => {
                listeners[event] = listeners[event] || [];
                listeners[event].push(fn);
            },
            _listeners: listeners
        }, initial);
    }

    function createWebviewHarness({ audioContextState = 'running', fetchImpl = null } = {}) {
        const elements = {
            'play-btn': createMockElement(),
            'play-icon': createMockElement(),
            'pause-icon': createMockElement(),
            'restart-btn': createMockElement(),
            'loop-btn': createMockElement(),
            'scrubber': createMockElement({ value: '0' }),
            'time-text': createMockElement(),
            'speed-slider': createMockElement({ value: '1' }),
            'speed-val': createMockElement(),
            'volume-slider': createMockElement({ value: '0.7' }),
            'volume-val': createMockElement(),
            'status-dot': createMockElement(),
            'status-text': createMockElement()
        };

        const windowListeners = {};
        const docListeners = {};
        const logCalls = [];
        const errorCalls = [];
        const postedToExtension = [];
        const synthOps = [];
        const seqOps = [];
        let lastSequencer = null;

        class MockAudioContext {
            constructor() {
                this.state = audioContextState;
                this.destination = {};
                this.audioWorklet = {
                    addModule: async () => {}
                };
            }
            createGain() {
                return { gain: { value: 1 }, connect: () => {} };
            }
            async resume() {
                this.state = 'running';
            }
        }

        class MockWorkletSynthesizer {
            constructor() {
                this.isReady = Promise.resolve();
                this.soundBankManager = {
                    soundBankList: [],
                    deleteSoundBank: async () => {},
                    addSoundBank: async () => {
                        this.soundBankManager.soundBankList.push({ id: 'default' });
                    }
                };
            }
            connect() {}
            stopAll(force) {
                synthOps.push({ op: 'stopAll', force });
            }
        }

        class MockSequencer {
            constructor(synth) {
                this.synth = synth;
                this.duration = 0;
                this._currentTime = 0;
                this.pausedTime = 0;
                this.playbackRate = 1;
                this.loopCount = 0;
                this.isLoading = false;
                this.isFinished = false;
                this._events = new Map();
                this._workletQueue = [];
                this.eventHandler = {
                    addEvent: (type, id, fn) => {
                        this._events.set(type, fn);
                    }
                };
                lastSequencer = this;
            }
            get paused() {
                return this.pausedTime !== undefined;
            }
            get currentTime() {
                if (this.isLoading) return 0;
                if (this.pausedTime !== undefined) return this.pausedTime;
                return this._currentTime;
            }
            set currentTime(val) {
                this._currentTime = val;
                if (this.paused) this.pausedTime = val;
                seqOps.push({ op: 'setTime', value: val });
            }
            // Mirrors spessasynth_lib's FIFO AudioWorklet MessagePort: async
            // acknowledgments (pause, songChange) arrive in a later task in exact send order.
            _enqueueWorkletReply(fn) {
                const wasEmpty = this._workletQueue.length === 0;
                this._workletQueue.push(fn);
                if (wasEmpty) {
                    setImmediate(() => {
                        while (this._workletQueue.length > 0) {
                            const next = this._workletQueue.shift();
                            next();
                        }
                    });
                }
            }
            loadNewSongList(list) {
                this.isLoading = true;
                this.isFinished = false;
                seqOps.push({ op: 'loadNewSongList', byteLength: list[0].binary.byteLength });
                this._enqueueWorkletReply(() => {
                    this.isLoading = false;
                    this.duration = 12;
                    this._currentTime = 0;
                    if (this.paused) this.pausedTime = 0;
                    this.emit('songChange', { duration: this.duration });
                });
            }
            pause() {
                if (this.paused) return;
                this.pausedTime = this.currentTime;
                seqOps.push({ op: 'pause' });
                // Simulate AudioWorklet posting back `{ type: 'pause' }` asynchronously
                this._enqueueWorkletReply(() => {
                    this.pausedTime = this.currentTime;
                });
            }
            play() {
                this.pausedTime = undefined;
                this.isFinished = false;
                seqOps.push({ op: 'play' });
            }
            emit(type, payload) {
                const fn = this._events.get(type);
                if (fn) fn(payload);
            }
        }

        const sandbox = {
            console: {
                log: (...args) => logCalls.push(args),
                error: (...args) => errorCalls.push(args)
            },
            setInterval,
            clearInterval,
            Uint8Array,
            DataView,
            ArrayBuffer,
            Blob: class { constructor(parts, opts) { this.parts = parts; this.opts = opts; } },
            URL: {
                createObjectURL: () => 'blob:mock',
                revokeObjectURL: () => {}
            },
            fetch: fetchImpl || (async () => ({
                ok: true,
                status: 200,
                statusText: 'OK',
                text: async () => '// worklet',
                arrayBuffer: async () => new ArrayBuffer(16)
            })),
            acquireVsCodeApi: () => ({
                postMessage: (msg) => postedToExtension.push(msg)
            }),
            window: {
                AudioContext: MockAudioContext,
                addEventListener: (event, fn) => {
                    windowListeners[event] = windowListeners[event] || [];
                    windowListeners[event].push(fn);
                }
            },
            document: {
                getElementById: (id) => elements[id],
                addEventListener: (event, fn, opts) => {
                    docListeners[event] = docListeners[event] || [];
                    docListeners[event].push({ fn, once: Boolean(opts && opts.once) });
                }
            },
            module: { exports: {} },
            exports: {},
            require: (id) => {
                if (id === 'spessasynth_lib') {
                    return { WorkletSynthesizer: MockWorkletSynthesizer, Sequencer: MockSequencer };
                }
                throw new Error(`Unexpected require in webview test: ${id}`);
            }
        };
        sandbox.exports = sandbox.module.exports;

        vm.runInNewContext(transformed.code, sandbox);

        // Trigger DOMContentLoaded to instantiate WebviewPlayer
        for (const entry of docListeners['DOMContentLoaded'] || []) {
            entry.fn();
        }

        return {
            player: sandbox.window.player,
            isZeroDurationMidi: sandbox.module.exports.isZeroDurationMidi,
            elements,
            logCalls,
            errorCalls,
            postedToExtension,
            synthOps,
            seqOps,
            getSequencer: () => lastSequencer,
            sendMessage: async (data) => {
                for (const fn of windowListeners['message'] || []) {
                    await fn({ data });
                }
            },
            clickDocument: () => {
                const listeners = docListeners['click'] || [];
                docListeners['click'] = listeners.filter(l => !l.once);
                for (const l of listeners) {
                    l.fn();
                }
            },
            emitWindowEvent: (event) => {
                for (const fn of windowListeners[event] || []) {
                    fn();
                }
            },
            getDocumentClickListenerCount: () => (docListeners['click'] || []).length
        };
    }

    const flushMicrotasks = () => new Promise(resolve => setImmediate(resolve));

    // Scenario A: debugPlayback gating + completion/pause/resume + restart while playing
    const harness = createWebviewHarness({ audioContextState: 'running' });
    try {
        assert.strictEqual(harness.postedToExtension.length, 1);
        assert.strictEqual(harness.postedToExtension[0].command, 'ready');

        await harness.sendMessage({
            command: 'init',
            workletUrl: 'https://mock/worklet.js',
            soundFontUrl: 'https://mock/sf.sf2',
            debugPlayback: false
        });
        await flushMicrotasks();

        const seq = harness.getSequencer();
        assert.ok(seq, 'Sequencer should be initialized');
        assert.strictEqual(harness.player.soundFontLoaded, true, 'SoundFont should load when context is running');
        assert.strictEqual(harness.logCalls.length, 0, 'No console.log should fire when debugPlayback is false');

        // Start playing target "melody"
        const midiA = [0x4d, 0x54, 0x68, 0x64, 0, 0, 0, 6];
        await harness.sendMessage({ command: 'play', midiBytes: midiA, targetName: 'melody' });
        await flushMicrotasks();

        assert.strictEqual(harness.logCalls.length, 0, 'Playback with debugPlayback=false must remain silent on console.log');
        assert.strictEqual(harness.elements['status-text'].textContent, 'Playing: melody');
        assert.strictEqual(harness.elements['status-dot'].classList.contains('playing'), true);
        assert.strictEqual(harness.player.isPlaying, true);
        assert.strictEqual(seq.paused, false, 'Sequencer should be actively playing after songChange');

        // Completion updates status text and clears playing indicator
        seq.isFinished = true;
        seq.pausedTime = seq.duration;
        seq.emit('songEnded');
        assert.strictEqual(harness.player.isPlaying, false);
        assert.strictEqual(harness.player.hasFinished, true);
        assert.strictEqual(harness.elements['status-text'].textContent, 'Finished: melody');
        assert.strictEqual(harness.elements['status-dot'].classList.contains('playing'), false);
        assert.strictEqual(harness.player.progressTimer, null, 'Progress timer should stop on songEnded');

        // Clicking Play after completion seeks back to 0 and resumes playing
        harness.seqOps.length = 0;
        harness.player.togglePlay();
        assert.strictEqual(harness.seqOps[0].op, 'setTime');
        assert.strictEqual(harness.seqOps[0].value, 0);
        assert.strictEqual(harness.seqOps[1].op, 'play');
        assert.strictEqual(harness.elements['status-text'].textContent, 'Playing: melody');
        assert.strictEqual(harness.elements['status-dot'].classList.contains('playing'), true);

        // Pausing updates status text and indicator
        harness.player.togglePlay();
        await flushMicrotasks();
        assert.strictEqual(harness.player.isPlaying, false);
        assert.strictEqual(seq.paused, true);
        assert.strictEqual(harness.elements['status-text'].textContent, 'Paused: melody');
        assert.strictEqual(harness.elements['status-dot'].classList.contains('playing'), false);

        // Loop toggle updates action-oriented tooltip
        harness.player.toggleLoop();
        assert.strictEqual(harness.elements['loop-btn'].title, 'Disable Loop');
        harness.player.toggleLoop();
        assert.strictEqual(harness.elements['loop-btn'].title, 'Enable Loop');

        // Resume playing, then send a new play command while already playing
        harness.player.togglePlay();
        assert.strictEqual(harness.player.isPlaying, true);
        assert.strictEqual(seq.paused, false);
        seq._currentTime = 4.5;
        harness.seqOps.length = 0;
        harness.synthOps.length = 0;

        const midiB = [0x4d, 0x54, 0x68, 0x64, 0, 0, 0, 6, 1, 2];
        await harness.sendMessage({ command: 'play', midiBytes: midiB, targetName: 'bass' });

        // Before songChange arrives, only pause + stopAll(true) + loadNewSongList should have fired
        assert.deepStrictEqual(harness.seqOps.map(e => e.op), ['pause', 'loadNewSongList']);
        assert.deepStrictEqual(harness.synthOps, [{ op: 'stopAll', force: true }]);

        // Once the AudioWorklet delivers pause-ack followed by songChange, playback starts cleanly
        await flushMicrotasks();
        assert.deepStrictEqual(harness.seqOps.map(e => e.op), ['pause', 'loadNewSongList', 'setTime', 'play']);
        assert.strictEqual(harness.elements['status-text'].textContent, 'Playing: bass');
        assert.strictEqual(harness.elements['status-dot'].classList.contains('playing'), true);
        assert.strictEqual(seq.paused, false, 'Async pause reply from prior target must not leave sequencer paused');

        // Smooth currentTime tracking and Pause button must both work after switching targets mid-playback
        seq._currentTime = 2.5;
        assert.strictEqual(seq.currentTime, 2.5, 'currentTime must advance smoothly instead of freezing at pausedTime');
        harness.seqOps.length = 0;
        harness.player.togglePlay();
        await flushMicrotasks();
        assert.deepStrictEqual(harness.seqOps.map(e => e.op), ['pause'], 'Pause button must actually pause the new target');
        assert.strictEqual(seq.paused, true);
        assert.strictEqual(harness.elements['status-text'].textContent, 'Paused: bass');

        // Rapid back-to-back reloads ignore the superseded first songChange and only auto-play the latest
        harness.seqOps.length = 0;
        await harness.sendMessage({ command: 'play', midiBytes: midiA, targetName: 'melody' });
        await harness.sendMessage({ command: 'play', midiBytes: midiB, targetName: 'bass' });
        await flushMicrotasks();
        assert.strictEqual(
            harness.seqOps.filter(e => e.op === 'play').length,
            1,
            'Only the latest queued songChange should trigger play()'
        );
        assert.strictEqual(harness.elements['status-text'].textContent, 'Playing: bass');
        assert.strictEqual(seq.paused, false);

        // Stale songEnded arriving while new song is still loading is ignored
        seq.isLoading = true;
        seq.emit('songEnded');
        assert.strictEqual(harness.player.isPlaying, true, 'Stale songEnded during load must be ignored');
        assert.strictEqual(harness.elements['status-text'].textContent, 'Playing: bass');
        seq.isLoading = false;

        // Real 0-duration SMF (compiled `empty = []`) while actively playing stops old audio cleanly
        const emptyMidiBytes = Array.from(Buffer.from('4d546864000000060001000101e04d54726b0000000b00ff510307a12000ff2f00', 'hex'));
        const playableMidiBytes = Array.from(Buffer.from('4d546864000000060001000201e04d54726b0000000b00ff510307a12000ff2f004d54726b0000001700ff030650617274203000903c508360803c0000ff2f00', 'hex'));
        assert.strictEqual(harness.isZeroDurationMidi(new Uint8Array(emptyMidiBytes).buffer), true);
        assert.strictEqual(harness.isZeroDurationMidi(new Uint8Array(playableMidiBytes).buffer), false);

        harness.seqOps.length = 0;
        harness.synthOps.length = 0;
        await harness.sendMessage({ command: 'play', midiBytes: emptyMidiBytes, targetName: 'empty' });
        await flushMicrotasks();
        assert.deepStrictEqual(harness.seqOps.map(e => e.op), ['pause'], 'Playing empty target while playing must pause without calling loadNewSongList/play');
        assert.deepStrictEqual(harness.synthOps, [{ op: 'stopAll', force: true }]);
        assert.strictEqual(harness.player.isPlaying, false);
        assert.strictEqual(harness.player.hasLoadedSong, false);
        assert.strictEqual(harness.elements['status-text'].textContent, 'Nothing to play: empty');
        assert.strictEqual(harness.elements['status-dot'].classList.contains('playing'), false);
        assert.strictEqual(harness.elements['time-text'].textContent, '0:00 / 0:00');
        assert.strictEqual(harness.elements['scrubber'].value, 0);

        // Clicking Play or Restart after an empty target must not replay the previous song
        harness.seqOps.length = 0;
        harness.player.togglePlay();
        harness.player.restart();
        assert.deepStrictEqual(harness.seqOps, [], 'Play/Restart after empty target must not resurrect previous song');

        // Playing empty target while idle (after a finished song) must not replay the previous song
        await harness.sendMessage({ command: 'play', midiBytes: playableMidiBytes, targetName: 'note' });
        await flushMicrotasks();
        seq.isFinished = true;
        seq.pausedTime = seq.duration;
        seq.emit('songEnded');
        harness.seqOps.length = 0;
        await harness.sendMessage({ command: 'play', midiBytes: emptyMidiBytes, targetName: 'empty' });
        await flushMicrotasks();
        assert.deepStrictEqual(harness.seqOps, [], 'Playing empty target while idle must not invoke sequencer play');
        assert.strictEqual(harness.elements['status-text'].textContent, 'Nothing to play: empty');
        assert.strictEqual(harness.elements['time-text'].textContent, '0:00 / 0:00');

        // Untargeted (whole-file) status strings are concise and symmetrical
        await harness.sendMessage({ command: 'play', midiBytes: midiB, targetName: null });
        await flushMicrotasks();
        assert.strictEqual(harness.elements['status-text'].textContent, 'Playing');
        harness.player.togglePlay();
        await flushMicrotasks();
        assert.strictEqual(harness.elements['status-text'].textContent, 'Paused');
        harness.player.togglePlay();
        seq.isFinished = true;
        seq.pausedTime = seq.duration;
        seq.emit('songEnded');
        assert.strictEqual(harness.elements['status-text'].textContent, 'Finished');

        // Errors still log to console.error even when debugPlayback is false
        seq.emit('midiError', new Error('corrupt midi'));
        assert.strictEqual(harness.errorCalls.length, 1, 'console.error must remain ungated');
        assert.strictEqual(harness.elements['status-dot'].classList.contains('playing'), false);

        // Enabling debugPlayback live unlocks console.log
        await harness.sendMessage({ command: 'setDebugPlayback', enabled: true });
        const logsAfterEnable = harness.logCalls.length;
        assert.ok(logsAfterEnable >= 1, 'Enabling debugPlayback should allow debug logging');

        await harness.sendMessage({ command: 'play', midiBytes: midiB, targetName: 'bass' });
        await flushMicrotasks();
        assert.ok(harness.logCalls.length > logsAfterEnable, 'loadAndPlayMIDI should log when debugPlayback is true');

        // Disabling debugPlayback silences console.log again
        await harness.sendMessage({ command: 'setDebugPlayback', enabled: false });
        const logsAfterDisable = harness.logCalls.length;
        await harness.sendMessage({ command: 'play', midiBytes: midiB, targetName: 'bass' });
        await flushMicrotasks();
        assert.strictEqual(harness.logCalls.length, logsAfterDisable, 'Disabling debugPlayback should silence debug logs again');

        // Scrubber release outside slider clears isDraggingScrubber via window mouseup
        const mousedownHandlers = harness.elements['scrubber']._listeners['mousedown'] || [];
        assert.ok(mousedownHandlers.length > 0, 'Scrubber should register mousedown listener');
        mousedownHandlers[0]();
        assert.strictEqual(harness.player.isDraggingScrubber, true);
        harness.emitWindowEvent('mouseup');
        assert.strictEqual(harness.player.isDraggingScrubber, false, 'Window mouseup should clear isDraggingScrubber');

        // Uint8Array view with non-zero byteOffset slices to exact MIDI payload bounds
        const backing = new Uint8Array([0xff, 0xff, ...playableMidiBytes, 0xee]).buffer;
        const subView = new Uint8Array(backing, 2, playableMidiBytes.length);
        harness.seqOps.length = 0;
        await harness.sendMessage({ command: 'play', midiBytes: subView, targetName: 'subview' });
        await flushMicrotasks();
        const loadOp = harness.seqOps.find(e => e.op === 'loadNewSongList');
        assert.ok(loadOp, 'Sub-view Uint8Array should trigger loadNewSongList');
        assert.strictEqual(loadOp.byteLength, playableMidiBytes.length, 'Sub-view byteLength must match sliced buffer');
    } finally {
        harness.player.stopProgressTimer();
    }

    // Scenario B: suspended AudioContext deduplicates click-to-resume listeners, updates setSoundFont, and plays latest target
    const fetchedSfUrls = [];
    const suspendedHarness = createWebviewHarness({
        audioContextState: 'suspended',
        fetchImpl: async (url) => {
            fetchedSfUrls.push(url);
            return {
                ok: true,
                status: 200,
                statusText: 'OK',
                text: async () => '// worklet',
                arrayBuffer: async () => new ArrayBuffer(16)
            };
        }
    });
    try {
        await suspendedHarness.sendMessage({
            command: 'init',
            workletUrl: 'https://mock/worklet.js',
            soundFontUrl: 'https://mock/sf.sf2',
            debugPlayback: false
        });
        await flushMicrotasks();

        // Changing soundFont while suspended updates soundFontUrl so resume loads the updated URL
        await suspendedHarness.sendMessage({
            command: 'setSoundFont',
            uri: 'https://mock/custom.sf2'
        });

        const midi1 = [0x4d, 0x54, 0x68, 0x64, 1];
        const midi2 = [0x4d, 0x54, 0x68, 0x64, 2, 3];
        await suspendedHarness.sendMessage({ command: 'play', midiBytes: midi1, targetName: 'first' });
        await suspendedHarness.sendMessage({ command: 'play', midiBytes: midi2, targetName: 'second' });

        assert.strictEqual(suspendedHarness.getDocumentClickListenerCount(), 1, 'Multiple plays while suspended should only register 1 resume click listener');

        suspendedHarness.clickDocument();
        await flushMicrotasks();
        await flushMicrotasks();

        assert.ok(fetchedSfUrls.includes('https://mock/custom.sf2'), 'Click-to-resume should load the updated soundFontUrl');
        assert.strictEqual(suspendedHarness.elements['status-text'].textContent, 'Playing: second');
        assert.strictEqual(suspendedHarness.elements['status-dot'].classList.contains('playing'), true);
    } finally {
        suspendedHarness.player.stopProgressTimer();
    }

    // Scenario C: failed SoundFont fetch rejects cleanly instead of feeding error response to synthesizer
    const failHarness = createWebviewHarness({
        audioContextState: 'running',
        fetchImpl: async (url) => {
            if (url.endsWith('.sf2')) {
                return { ok: false, status: 404, statusText: 'Not Found' };
            }
            return { ok: true, status: 200, statusText: 'OK', text: async () => '// worklet' };
        }
    });
    try {
        await failHarness.sendMessage({
            command: 'init',
            workletUrl: 'https://mock/worklet.js',
            soundFontUrl: 'https://mock/missing.sf2',
            debugPlayback: false
        });
        await flushMicrotasks();
        assert.strictEqual(failHarness.player.soundFontLoaded, false, 'Failed SoundFont fetch must not mark soundFontLoaded=true');
        assert.ok(failHarness.elements['status-text'].textContent.includes('HTTP 404'), 'Failed fetch should report HTTP status');
    } finally {
        failHarness.player.stopProgressTimer();
    }

    // Verify player.html offline fonts & consistent UI hover copy
    const playerHtml = fs.readFileSync(path.resolve(__dirname, 'src', 'webview', 'player.html'), 'utf8');
    assert.ok(!playerHtml.includes('fonts.googleapis.com'), 'player.html must not depend on external Google Fonts');
    assert.ok(playerHtml.includes('title="Enable Loop"'), 'Loop button should start with Enable Loop tooltip');
    assert.ok(!playerHtml.includes('Playback Speed (Tempo)'), 'Speed label tooltip should match slider (Playback Speed)');

    // Verify extension icon is configured and exists in ide/vscode/assets/
    const pkg = JSON.parse(fs.readFileSync(path.resolve(__dirname, 'package.json'), 'utf8'));
    assert.strictEqual(pkg.icon, 'assets/motif_icon.png');
    assert.ok(fs.existsSync(path.resolve(__dirname, pkg.icon)), 'Extension icon file must exist inside ide/vscode/');

    console.log('  WebviewPlayer tests passed!');
}

// 11. Test Compiler <-> VS Code Metadata Parity
function testCompilerMetadataParity() {
    console.log('Running CompilerMetadataParity tests...');

    const {
        BUILTIN_DOCS,
        BUILTIN_COMPLETIONS,
        DEFAULT_SCALES,
        DEFAULT_PITCH_OFFSETS,
        GM_INSTRUMENT_ENTRIES,
        STDLIB_MODULES,
        BUNDLED_STDLIB_FILES
    } = require('./src/metadata');

    const pyExe = vscode.workspace.getConfiguration('motif').get('compilerPath');
    const pyScript = [
        'import json',
        'from motif.builtins import BUILTIN_HANDLERS',
        'from motif.importer import STDLIB_MODULES',
        'from motif.theory import SCALES, PITCH_OFFSETS',
        'from motif.backends.midi import GM_INSTRUMENTS',
        'print(json.dumps({',
        '  "builtins": sorted(BUILTIN_HANDLERS.keys()),',
        '  "scales": SCALES,',
        '  "pitch_offsets": PITCH_OFFSETS,',
        '  "gm_instruments": GM_INSTRUMENTS,',
        '  "stdlib_modules": STDLIB_MODULES,',
        '}))'
    ].join('\n');

    const env = Object.assign({}, process.env, {
        PYTHONPATH: process.env.PYTHONPATH
            ? `${compilerSrc}${path.delimiter}${process.env.PYTHONPATH}`
            : compilerSrc
    });
    const raw = child_process.execFileSync(pyExe, ['-c', pyScript], { env, encoding: 'utf8' });
    const compilerMeta = JSON.parse(raw);

    // 1. Built-in functions parity across compiler, BUILTIN_DOCS, BUILTIN_COMPLETIONS, and TextMate grammar
    const docNames = Object.keys(BUILTIN_DOCS).sort();
    const completionNames = BUILTIN_COMPLETIONS.map(b => b.name).sort();
    assert.deepStrictEqual(docNames, compilerMeta.builtins, 'BUILTIN_DOCS keys must match compiler BUILTIN_HANDLERS');
    assert.deepStrictEqual(completionNames, compilerMeta.builtins, 'BUILTIN_COMPLETIONS names must match compiler BUILTIN_HANDLERS');

    const grammar = JSON.parse(fs.readFileSync(path.resolve(__dirname, 'syntaxes', 'motif.tmLanguage.json'), 'utf8'));
    const builtinMatch = grammar.repository.builtins.patterns[0].match;
    const grammarBuiltins = builtinMatch.replace(/^\\b\(/, '').replace(/\)\\b$/, '').split('|').sort();
    assert.deepStrictEqual(grammarBuiltins, compilerMeta.builtins, 'TextMate grammar builtins must match compiler BUILTIN_HANDLERS');

    // 2. Scales & pitch offsets parity
    assert.deepStrictEqual(DEFAULT_SCALES, compilerMeta.scales, 'DEFAULT_SCALES must match compiler SCALES');
    assert.deepStrictEqual(DEFAULT_PITCH_OFFSETS, compilerMeta.pitch_offsets, 'DEFAULT_PITCH_OFFSETS must match compiler PITCH_OFFSETS');

    // 3. Every GM instrument entry must resolve to a valid compiler GM_INSTRUMENTS key & matching program number
    for (const entry of GM_INSTRUMENT_ENTRIES) {
        assert.ok(
            Object.prototype.hasOwnProperty.call(compilerMeta.gm_instruments, entry.name),
            `GM instrument '${entry.name}' must exist in compiler GM_INSTRUMENTS`
        );
        assert.strictEqual(
            compilerMeta.gm_instruments[entry.name],
            entry.program,
            `GM instrument '${entry.name}' program number must match compiler (${compilerMeta.gm_instruments[entry.name]})`
        );
    }

    // 4. Bundled stdlib files & module registry must match compiler
    const stdlibDir = path.join(compilerSrc, 'motif', 'stdlib');
    const actualStdlib = fs.readdirSync(stdlibDir).filter(f => f.endsWith('.mtf')).sort();
    assert.deepStrictEqual([...BUNDLED_STDLIB_FILES].sort(), actualStdlib, 'BUNDLED_STDLIB_FILES must match compiler stdlib');
    assert.deepStrictEqual(STDLIB_MODULES, compilerMeta.stdlib_modules, 'STDLIB_MODULES must match compiler STDLIB_MODULES');

    console.log('  CompilerMetadataParity tests passed!');
}

// 12. Test Unsaved-Buffer Stdin Mode & Save-and-Compile Commands
async function testUnsavedBufferAndSaveAndCompile() {
    console.log('Running UnsavedBuffer & SaveAndCompile tests...');

    const { updateAnalysisCache, buildStdinArgs } = require('./src/compiler');
    const { runPlayback } = require('./src/playback');
    const { registerCommands } = require('./src/commands');
    const { analysisCache } = require('./src/state');

    const pkg = JSON.parse(fs.readFileSync(path.resolve(__dirname, 'package.json'), 'utf8'));
    const compileTargetCmd = pkg.contributes.commands.find(c => c.command === 'motif.compileTarget');
    const compileFileCmd = pkg.contributes.commands.find(c => c.command === 'motif.compileFile');
    const selectSfCmd = pkg.contributes.commands.find(c => c.command === 'motif.selectSoundFont');
    assert.strictEqual(compileTargetCmd.title, 'Save and Compile Motif Target to MIDI');
    assert.strictEqual(compileFileCmd.title, 'Save and Compile Motif File to MIDI');
    assert.strictEqual(selectSfCmd.title, 'Select Motif SoundFont File...');
    const sfProp = pkg.contributes.configuration.properties['motif.soundFontPath'];
    assert.ok(
        sfProp.markdownDescription && sfProp.markdownDescription.includes('command:motif.selectSoundFont'),
        'motif.soundFontPath should include clickable command:motif.selectSoundFont link'
    );

    const tempDir = fs.mkdtempSync(path.join(__dirname, '.tmp_stdin_test_'));
    const helperFile = path.join(tempDir, 'helper.mtf');
    const songFile = path.join(tempDir, 'song.mtf');

    fs.writeFileSync(helperFile, 'riff = [C4/4, E4/4]\n', 'utf8');
    // On-disk song.mtf is intentionally valid & different from unsaved editor buffer
    fs.writeFileSync(songFile, 'main = C4\n', 'utf8');

    const savedSpawn = child_process.spawn;
    try {
        // 1. Live unsaved buffer diagnostics detect unsaved errors (even though disk file is valid)
        const unsavedErrDoc = new MockDocument(
            songFile,
            'import "helper.mtf" as h\nmain = [h.riff, missing_unsaved_var]\n',
            { isDirty: true }
        );
        const diagCollection = vscode.languages.createDiagnosticCollection('motif-stdin-test');
        updateDiagnostics(unsavedErrDoc, diagCollection);
        const diags = diagCollection.get(unsavedErrDoc.uri);
        assert.ok(diags && diags.some(d => d.message.includes('missing_unsaved_var')), 'Unsaved diagnostics should flag undefined variable from live buffer');
        assert.ok(!diags.some(d => d.message.includes('Imported file not found')), 'Relative imports should resolve via --filepath');

        // 2. Live unsaved buffer --analyze updates analysisCache (driving CodeLenses/hover)
        const unsavedValidDoc = new MockDocument(
            songFile,
            'import "helper.mtf" as h\nlive_theme = h.riff\nmain = live_theme\n',
            { isDirty: true }
        );
        let refreshed = false;
        updateAnalysisCache(unsavedValidDoc, () => { refreshed = true; });
        const cached = analysisCache.get(unsavedValidDoc.uri.toString());
        assert.ok(refreshed, 'updateAnalysisCache should invoke refresh callback');
        assert.ok(cached && cached.definitions.some(d => d.name === 'live_theme'), 'analysisCache should reflect unsaved live_theme definition');

        // 3. Untitled document omits --filepath and still lints & analyzes cleanly via stdin
        const untitledDoc = new MockDocument('Untitled-1', 'main = [C4/4, G4/4]\n', { scheme: 'untitled', isUntitled: true, isDirty: true });
        const untitledArgs = buildStdinArgs(['-m', 'motif'], untitledDoc, ['-c', '--json']);
        assert.ok(untitledArgs.includes('-'), 'Untitled args must include - for stdin');
        assert.ok(!untitledArgs.includes('--filepath'), 'Untitled args must omit --filepath');
        updateDiagnostics(untitledDoc, diagCollection);
        assert.deepStrictEqual(diagCollection.get(untitledDoc.uri), [], 'Valid untitled buffer should produce zero diagnostics');

        // 4. Live unsaved buffer playback pipes stdin to compiler and receives valid MIDI bytes
        const played = [];
        const playbackProvider = { playMIDI: (buf, target) => played.push({ buf, target }) };
        const playbackChannel = vscode.window.createOutputChannel('Test Live Playback');
        await runPlayback(unsavedValidDoc, 'live_theme', playbackProvider, playbackChannel);
        assert.strictEqual(played.length, 1, 'Unsaved playback of live_theme should succeed even though live_theme is not on disk');
        assert.strictEqual(played[0].target, 'live_theme');
        assert.strictEqual(played[0].buf.slice(0, 4).toString('ascii'), 'MThd', 'Playback should receive valid MIDI header from BytesIO stdout');

        // 5. Save and Compile commands save dirty documents before spawning compiler, and abort if save is cancelled
        const events = [];
        child_process.spawn = (cmd, args) => {
            events.push({ type: 'spawn', cmd, args });
            return {
                stdout: { on: () => {} },
                stderr: { on: () => {} },
                on: (ev, cb) => { if (ev === 'close') cb(0); }
            };
        };

        const dirtyDoc = new MockDocument(songFile, 'main = D4\n', { isDirty: true });
        const origSave = dirtyDoc.save.bind(dirtyDoc);
        dirtyDoc.save = async () => {
            events.push({ type: 'save' });
            return origSave();
        };

        vscode.commands._registered.clear();
        vscode.workspace.textDocuments = [dirtyDoc];
        vscode.window.activeTextEditor = {
            document: dirtyDoc,
            selection: { isEmpty: true, active: new vscode.Position(0, 1) }
        };

        const ctx = { subscriptions: [] };
        registerCommands(ctx, {
            playbackProvider,
            compilerOutputChannel: vscode.window.createOutputChannel('Test Compiler'),
            playbackOutputChannel: playbackChannel
        });

        // Save succeeds -> save happens before spawn
        await vscode.commands._registered.get('motif.compileTarget')();
        assert.strictEqual(events.length, 2, 'Save and Compile Target should save then spawn');
        assert.strictEqual(events[0].type, 'save', 'Save must occur before spawning compiler');
        assert.strictEqual(events[1].type, 'spawn');
        assert.ok(events[1].args.includes(songFile), 'Compile Target should compile the saved file path');

        // Save cancelled -> abort without spawning compiler
        events.length = 0;
        dirtyDoc.isDirty = true;
        dirtyDoc._saveResult = false;
        await vscode.commands._registered.get('motif.compileFile')(dirtyDoc.uri);
        assert.strictEqual(events.length, 1, 'Cancelled save should not spawn compiler');
        assert.strictEqual(events[0].type, 'save');

        // Save succeeds on compileFile -> save then spawn
        events.length = 0;
        dirtyDoc.isDirty = true;
        dirtyDoc._saveResult = true;
        await vscode.commands._registered.get('motif.compileFile')(dirtyDoc.uri);
        assert.strictEqual(events.length, 2, 'Save and Compile File should save then spawn');
        assert.strictEqual(events[0].type, 'save');
        assert.strictEqual(events[1].type, 'spawn');

        // 6. Select SoundFont command updates motif.soundFontPath globally when selected and is a no-op when cancelled
        const savedOpenDialog = vscode.window.showOpenDialog;
        try {
            vscode.workspace._configUpdates.length = 0;
            vscode.window.showOpenDialog = async () => undefined;
            await vscode.commands._registered.get('motif.selectSoundFont')();
            assert.strictEqual(vscode.workspace._configUpdates.length, 0, 'Cancelled SoundFont dialog should not update configuration');

            const customSfPath = path.join(tempDir, 'custom.sf2');
            vscode.window.showOpenDialog = async () => [vscode.Uri.file(customSfPath)];
            await vscode.commands._registered.get('motif.selectSoundFont')();
            assert.strictEqual(vscode.workspace._configUpdates.length, 1, 'Selected SoundFont should update configuration');
            assert.strictEqual(vscode.workspace._configUpdates[0].key, 'soundFontPath');
            assert.strictEqual(vscode.workspace._configUpdates[0].value, customSfPath);
            assert.strictEqual(vscode.workspace._configUpdates[0].target, vscode.ConfigurationTarget.Global);
        } finally {
            vscode.window.showOpenDialog = savedOpenDialog;
            delete vscode.workspace._configOverrides.soundFontPath;
            vscode.workspace._configUpdates.length = 0;
        }

        console.log('  UnsavedBuffer & SaveAndCompile tests passed!');
    } finally {
        child_process.spawn = savedSpawn;
        vscode.window.activeTextEditor = null;
        vscode.workspace.textDocuments = [];
        analysisCache.delete(new vscode.Uri(songFile).toString());
        if (fs.existsSync(tempDir)) {
            fs.rmSync(tempDir, { recursive: true, force: true });
        }
    }
}

// 13. Test Imported-File Diagnostics Routing, Non-JSON Crash Surfacing & Per-Doc Debounce
async function testDiagnosticsRoutingAndDebounce() {
    console.log('Running DiagnosticsRouting & Debounce tests...');

    const { activate, updateDiagnostics } = require('./extension.js');
    const savedExecFile = child_process.execFile;
    const savedOnDidChange = vscode.workspace.onDidChangeTextDocument;
    const savedOnDidClose = vscode.workspace.onDidCloseTextDocument;
    const savedCreateDiag = vscode.languages.createDiagnosticCollection;

    const tempDir = fs.mkdtempSync(path.join(__dirname, '.tmp_diag_route_'));
    const badLib = path.join(tempDir, 'bad_lib.mtf');
    const mainFile = path.join(tempDir, 'main.mtf');
    const otherFile = path.join(tempDir, 'other.mtf');
    fs.writeFileSync(badLib, 'a = C4\nb = D4\nc = missing_imported_sym\n', 'utf8');
    const mainCode = 'main_header = C4\nimport "bad_lib.mtf" as lib\nmain = [main_header, lib.c]\n';
    fs.writeFileSync(mainFile, mainCode, 'utf8');
    fs.writeFileSync(otherFile, 'main = E4\n', 'utf8');

    try {
        // 1. Error in imported file is anchored on the matching import line in main.mtf
        const diagCollection = vscode.languages.createDiagnosticCollection('motif-route-test');
        const mainDoc = new MockDocument(mainFile, mainCode);
        updateDiagnostics(mainDoc, diagCollection);
        const routeDiags = diagCollection.get(mainDoc.uri);
        const impDiag = routeDiags.find(d => d.message.includes('missing_imported_sym'));
        assert.ok(impDiag, 'Should surface diagnostic from imported file');
        assert.strictEqual(impDiag.range.start.line, 1, 'Imported error must anchor to import line (index 1), not imported file line');
        assert.ok(impDiag.message.includes('bad_lib.mtf'), 'Imported error message should identify imported filename');

        // 2. Non-JSON compiler crash with error surfaces a Compiler error diagnostic
        child_process.execFile = (file, args, options, cb) => {
            const err = new Error('Process exited with code 1');
            cb(err, 'Traceback (most recent call last): crash', '');
            return { stdin: { on: () => {}, end: () => {} } };
        };
        updateDiagnostics(mainDoc, diagCollection);
        const crashDiags = diagCollection.get(mainDoc.uri);
        assert.strictEqual(crashDiags.length, 1, 'Non-JSON crash should surface an error diagnostic');
        assert.ok(crashDiags[0].message.includes('Compiler error:'), 'Crash diagnostic should have Compiler error prefix');

        // 3. Per-document debounce timers do not cancel each other, and closing a doc cancels its pending timer
        const compiledDocs = [];
        child_process.execFile = (file, args, options, cb) => {
            const fpIdx = args.indexOf('--filepath');
            const fp = fpIdx !== -1 ? args[fpIdx + 1] : '';
            if (args.includes('-c')) {
                compiledDocs.push(fp);
                cb(null, '[]', '');
            } else {
                cb(null, '{}', '');
            }
            return { stdin: { on: () => {}, end: () => {} } };
        };

        let changeHandler = null;
        let closeHandler = null;
        vscode.workspace.onDidChangeTextDocument = (fn) => {
            changeHandler = fn;
            return { dispose: () => {} };
        };
        vscode.workspace.onDidCloseTextDocument = (fn) => {
            closeHandler = fn;
            return { dispose: () => {} };
        };
        const tempStorageDir = path.join(tempDir, 'storage');
        const ctx = {
            subscriptions: [],
            extensionUri: { fsPath: __dirname },
            globalStorageUri: { fsPath: tempStorageDir }
        };
        activate(ctx);

        const doc1 = new MockDocument(mainFile, 'main = C4\n');
        const doc2 = new MockDocument(otherFile, 'main = E4\n');
        const doc3 = new MockDocument(badLib, 'x = G4\n');

        changeHandler({ document: doc1 });
        changeHandler({ document: doc2 });
        changeHandler({ document: doc3 });
        closeHandler(doc3);

        await new Promise(resolve => setTimeout(resolve, 420));

        assert.ok(compiledDocs.includes(mainFile), 'First document debounce timer must not be cancelled by second document');
        assert.ok(compiledDocs.includes(otherFile), 'Second document debounce timer must fire');
        assert.ok(!compiledDocs.includes(badLib), 'Closing a document must cancel its pending debounce timer');

        for (const d of ctx.subscriptions) {
            if (d && typeof d.dispose === 'function') d.dispose();
        }
        console.log('  DiagnosticsRouting & Debounce tests passed!');
    } finally {
        child_process.execFile = savedExecFile;
        vscode.workspace.onDidChangeTextDocument = savedOnDidChange;
        vscode.workspace.onDidCloseTextDocument = savedOnDidClose;
        vscode.languages.createDiagnosticCollection = savedCreateDiag;
        if (fs.existsSync(tempDir)) {
            fs.rmSync(tempDir, { recursive: true, force: true });
        }
    }
}

// 14. Test Compiler Command Caching, Import Definition Caching, maxBuffer & TextMate Grammar
function testCachingGrammarAndIpc() {
    console.log('Running Caching, Grammar & IPC tests...');

    const { getCompilerCommand, clearCompilerCommandCache, execCompilerWithStdin } = require('./src/compiler');
    const { findDefinitionsInFileCached, clearDefinitionsCache } = require('./src/imports');

    // 1. getCompilerCommand caches and clears via clearCompilerCommandCache
    clearCompilerCommandCache();
    const savedExists = fs.existsSync;
    let existsCalls = 0;
    fs.existsSync = (...args) => {
        existsCalls += 1;
        return savedExists.apply(fs, args);
    };
    try {
        vscode.workspace._configOverrides.compilerPath = 'motif';
        vscode.workspace._configOverrides.compilerArgs = [];
        const cmd1 = getCompilerCommand(null);
        const callsAfterFirst = existsCalls;
        assert.ok(callsAfterFirst > 0, 'First getCompilerCommand call should probe filesystem');

        const cmd2 = getCompilerCommand(null);
        assert.strictEqual(existsCalls, callsAfterFirst, 'Second getCompilerCommand call should use cache');
        assert.deepStrictEqual(cmd2, cmd1);

        clearCompilerCommandCache();
        getCompilerCommand(null);
        assert.ok(existsCalls > callsAfterFirst, 'After clearCompilerCommandCache, getCompilerCommand should re-probe');
    } finally {
        fs.existsSync = savedExists;
        vscode.workspace._configOverrides = {};
        clearCompilerCommandCache();
    }

    // 2. execCompilerWithStdin defaults maxBuffer >= 16 MB
    const savedExecFile = child_process.execFile;
    let capturedOptions = null;
    child_process.execFile = (file, args, opts, cb) => {
        capturedOptions = opts;
        cb(null, '', '');
        return { stdin: { on: () => {}, end: () => {} } };
    };
    try {
        execCompilerWithStdin('motif', ['-'], 'main = C4', {}, () => {});
        assert.ok(capturedOptions && capturedOptions.maxBuffer >= 16 * 1024 * 1024, 'maxBuffer should default to at least 16 MB');
    } finally {
        child_process.execFile = savedExecFile;
    }

    // 3. findDefinitionsInFileCached memoizes by mtimeMs and refreshes on file update
    clearDefinitionsCache();
    const cacheDir = fs.mkdtempSync(path.join(__dirname, '.tmp_def_cache_'));
    const cacheFile = path.join(cacheDir, 'lib.mtf');
    fs.writeFileSync(cacheFile, 'alpha = C4\n', 'utf8');
    try {
        const firstDefs = findDefinitionsInFileCached(cacheFile);
        const secondDefs = findDefinitionsInFileCached(cacheFile);
        assert.strictEqual(firstDefs, secondDefs, 'Unchanged file should return cached definitions array');
        assert.deepStrictEqual(firstDefs.map(d => d.name), ['alpha']);

        // Update file and bump mtime explicitly so fast filesystems still register new mtimeMs
        fs.writeFileSync(cacheFile, 'alpha = C4\nbeta(x) = x\n', 'utf8');
        const nextTime = new Date(Date.now() + 2000);
        fs.utimesSync(cacheFile, nextTime, nextTime);
        const thirdDefs = findDefinitionsInFileCached(cacheFile);
        assert.notStrictEqual(thirdDefs, firstDefs, 'Modified file mtime should invalidate cached definitions');
        assert.deepStrictEqual(thirdDefs.map(d => d.name), ['alpha', 'beta']);
    } finally {
        clearDefinitionsCache();
        fs.rmSync(cacheDir, { recursive: true, force: true });
    }

    // 4. TextMate grammar checks
    const grammar = JSON.parse(fs.readFileSync(path.resolve(__dirname, 'syntaxes', 'motif.tmLanguage.json'), 'utf8'));
    const topIncludes = grammar.patterns.map(p => p.include);
    assert.ok(
        topIncludes.indexOf('#fractions') < topIncludes.indexOf('#scale_degrees'),
        '#fractions must precede #scale_degrees in TextMate grammar'
    );
    assert.ok(
        !grammar.repository.strings.patterns[0].patterns,
        '#strings should not define backslash escape sub-patterns'
    );
    const pitchRegex = new RegExp(grammar.repository.pitches.patterns[0].match.replace(/\(\?![^)]*\)$/, ''));
    // Test exact PCRE-equivalent pattern behavior on `F#, G` and negative ints `-1` in `shift_octave(-1)`
    assert.ok(!grammar.repository.pitches.patterns[0].match.endsWith('\\b'), '#pitches must not end with \\b after optional #/b');
    assert.ok(pitchRegex.test('F#'), 'pitch pattern should match F#');
    assert.strictEqual('F#, G'.match(new RegExp(grammar.repository.pitches.patterns[0].match))[0], 'F#');
    assert.strictEqual('shift_octave(-1)'.match(new RegExp(grammar.repository.numbers.patterns[0].match))[0], '-1');

    console.log('  Caching, Grammar & IPC tests passed!');
}

(async () => {
    try {
        testDefinitionProvider();
        testCompletionProvider();
        testHoverProvider();
        testSignatureHelpProvider();
        testFormattingProvider();
        testLinterDiagnostics();
        testCodeLensProvider();
        await testSingletonOutputChannels();
        await testPlaybackProviderAndRunPlayback();
        await testWebviewPlayer();
        testCompilerMetadataParity();
        await testUnsavedBufferAndSaveAndCompile();
        await testDiagnosticsRoutingAndDebounce();
        testCachingGrammarAndIpc();
        console.log('All mock extension tests passed successfully!');
    } catch (err) {
        console.error('Test failed:', err);
        process.exit(1);
    }
})();
