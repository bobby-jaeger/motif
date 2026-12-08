const vscode = require('vscode');
const { analysisCache } = require('./src/state');
const { clearCompilerCommandCache, extractStdlib, updateAnalysisCache, updateDiagnostics } = require('./src/compiler');
const { MotifDefinitionProvider } = require('./src/providers/definition');
const { MotifCompletionItemProvider } = require('./src/providers/completion');
const { MotifHoverProvider } = require('./src/providers/hover');
const { MotifSignatureHelpProvider } = require('./src/providers/signatureHelp');
const { MotifFormattingEditProvider } = require('./src/providers/formatting');
const { MotifCodeLensProvider } = require('./src/providers/codeLens');
const { MotifPlaybackProvider } = require('./src/playback');
const { registerCommands } = require('./src/commands');

function activate(context) {
    // Initialize global storage path and auto-extract standard libraries
    extractStdlib(context.globalStorageUri);

    // Create singleton output channels once and dispose with extension lifecycle
    const compilerOutputChannel = vscode.window.createOutputChannel('Motif Compiler');
    const playbackOutputChannel = vscode.window.createOutputChannel('Motif Playback Debug');
    context.subscriptions.push(compilerOutputChannel, playbackOutputChannel);

    const definitionProvider = vscode.languages.registerDefinitionProvider('motif', new MotifDefinitionProvider());
    context.subscriptions.push(definitionProvider);

    const completionProvider = vscode.languages.registerCompletionItemProvider(
        'motif',
        new MotifCompletionItemProvider(),
        '(', '"', '/', '.', '|'
    );
    context.subscriptions.push(completionProvider);

    const hoverProvider = vscode.languages.registerHoverProvider('motif', new MotifHoverProvider());
    context.subscriptions.push(hoverProvider);

    const signatureHelpProvider = vscode.languages.registerSignatureHelpProvider(
        'motif',
        new MotifSignatureHelpProvider(),
        '(', ','
    );
    context.subscriptions.push(signatureHelpProvider);

    const formattingProvider = vscode.languages.registerDocumentFormattingEditProvider(
        'motif',
        new MotifFormattingEditProvider()
    );
    context.subscriptions.push(formattingProvider);

    const codeLensProvider = new MotifCodeLensProvider();
    context.subscriptions.push(
        vscode.languages.registerCodeLensProvider('motif', codeLensProvider)
    );

    const diagnosticCollection = vscode.languages.createDiagnosticCollection('motif');
    context.subscriptions.push(diagnosticCollection);

    const refreshDocument = (doc) => {
        updateDiagnostics(doc, diagnosticCollection);
        updateAnalysisCache(doc, () => codeLensProvider.refresh());
    };

    const diagnosticTimeouts = new Map();
    function triggerDiagnostics(doc) {
        if (!doc || !doc.uri) return;
        const docKey = doc.uri.toString();
        const existing = diagnosticTimeouts.get(docKey);
        if (existing) {
            clearTimeout(existing);
        }
        const handle = setTimeout(() => {
            diagnosticTimeouts.delete(docKey);
            refreshDocument(doc);
        }, 300);
        diagnosticTimeouts.set(docKey, handle);
    }
    context.subscriptions.push({
        dispose: () => {
            for (const handle of diagnosticTimeouts.values()) {
                clearTimeout(handle);
            }
            diagnosticTimeouts.clear();
        }
    });

    if (vscode.window.activeTextEditor) {
        refreshDocument(vscode.window.activeTextEditor.document);
    }

    context.subscriptions.push(
        vscode.window.onDidChangeActiveTextEditor(editor => {
            if (editor) {
                refreshDocument(editor.document);
            }
        })
    );
    context.subscriptions.push(
        vscode.workspace.onDidChangeTextDocument(event => {
            triggerDiagnostics(event.document);
        })
    );
    context.subscriptions.push(
        vscode.workspace.onDidSaveTextDocument(document => {
            refreshDocument(document);
        })
    );
    context.subscriptions.push(
        vscode.workspace.onDidCloseTextDocument(document => {
            const docKey = document.uri.toString();
            const pending = diagnosticTimeouts.get(docKey);
            if (pending) {
                clearTimeout(pending);
                diagnosticTimeouts.delete(docKey);
            }
            diagnosticCollection.delete(document.uri);
            analysisCache.delete(docKey);
        })
    );

    context.subscriptions.push(
        vscode.workspace.onDidChangeConfiguration(e => {
            if (e.affectsConfiguration('motif.compilerPath') || e.affectsConfiguration('motif.compilerArgs')) {
                clearCompilerCommandCache();
            }
        })
    );
    if (typeof vscode.workspace.onDidChangeWorkspaceFolders === 'function') {
        context.subscriptions.push(
            vscode.workspace.onDidChangeWorkspaceFolders(() => {
                clearCompilerCommandCache();
            })
        );
    }

    const playbackProvider = new MotifPlaybackProvider(context.extensionUri);
    context.subscriptions.push(
        vscode.window.registerWebviewViewProvider(MotifPlaybackProvider.viewType, playbackProvider)
    );

    registerCommands(context, {
        playbackProvider,
        compilerOutputChannel,
        playbackOutputChannel
    });
}

function deactivate() {}

module.exports = {
    activate,
    deactivate,
    MotifDefinitionProvider,
    MotifCompletionItemProvider,
    MotifHoverProvider,
    MotifSignatureHelpProvider,
    MotifFormattingEditProvider,
    MotifPlaybackProvider,
    MotifCodeLensProvider,
    updateDiagnostics,
    analysisCache
};
