const vscode = require('vscode');
const path = require('path');
const child_process = require('child_process');
const { getCompilerCommand } = require('./compiler');
const { runPlayback } = require('./playback');

function getTargetFromEditor(editor) {
    const document = editor.document;
    const selection = editor.selection;
    if (!selection.isEmpty) {
        return document.getText(selection);
    }
    const range = document.getWordRangeAtPosition(selection.active, /[a-zA-Z0-9_]+/);
    return range ? document.getText(range) : '';
}

async function ensureDocumentSaved(document) {
    if (!document) return true;
    const needsSave = Boolean(document.isDirty || document.isUntitled || (document.uri && document.uri.scheme === 'untitled'));
    if (needsSave) {
        if (typeof document.save !== 'function') {
            return false;
        }
        const saved = await document.save();
        if (!saved) {
            return false;
        }
    }
    return true;
}

function spawnCompileProcess({ compilerPath, args, cwd, label, outputChannel }) {
    outputChannel.show();
    outputChannel.appendLine(`Running: ${compilerPath} ${args.join(' ')}`);

    const child = child_process.spawn(compilerPath, args, { cwd });

    child.on('error', (err) => {
        outputChannel.appendLine(`Spawn error: ${err.message}`);
        vscode.window.showErrorMessage(`Failed to start compiler: ${err.message}`);
    });

    child.stdout.on('data', (data) => {
        outputChannel.append(data.toString());
    });

    child.stderr.on('data', (data) => {
        outputChannel.append(data.toString());
    });

    child.on('close', (code) => {
        if (code === 0) {
            vscode.window.showInformationMessage(`Compilation of '${label}' succeeded!`);
        } else {
            vscode.window.showErrorMessage(`Compilation failed with code ${code}. See output for details.`);
        }
    });
}

function registerCommands(context, { playbackProvider, compilerOutputChannel, playbackOutputChannel }) {
    const compileCommand = vscode.commands.registerCommand('motif.compileTarget', async () => {
        const editor = vscode.window.activeTextEditor;
        if (!editor) return;

        let document = editor.document;
        const target = getTargetFromEditor(editor);

        if (!target) {
            vscode.window.showErrorMessage('No target variable selected.');
            return;
        }

        const wasUntitled = Boolean(document.isUntitled || (document.uri && document.uri.scheme === 'untitled'));
        if (!(await ensureDocumentSaved(document))) {
            return;
        }
        if (wasUntitled && vscode.window.activeTextEditor && vscode.window.activeTextEditor.document) {
            document = vscode.window.activeTextEditor.document;
        }
        if (document.isUntitled || (document.uri && document.uri.scheme === 'untitled')) {
            return;
        }

        const { compilerPath, compilerArgs, wsRoot } = getCompilerCommand(document);
        const filePath = document.uri.fsPath;
        const args = [...compilerArgs, filePath, '--target', target];

        spawnCompileProcess({
            compilerPath,
            args,
            cwd: wsRoot || path.dirname(filePath),
            label: target,
            outputChannel: compilerOutputChannel
        });
    });
    context.subscriptions.push(compileCommand);

    const compileFileCommand = vscode.commands.registerCommand('motif.compileFile', async (fileUri) => {
        let uri = fileUri;
        if (!uri) {
            const editor = vscode.window.activeTextEditor;
            if (editor) {
                uri = editor.document.uri;
            }
        }

        if (!uri) {
            vscode.window.showErrorMessage('No Motif file selected for compilation.');
            return;
        }

        const openDoc = vscode.workspace.textDocuments.find(d => d.uri.toString() === uri.toString())
            || (vscode.window.activeTextEditor && vscode.window.activeTextEditor.document.uri.toString() === uri.toString()
                ? vscode.window.activeTextEditor.document
                : null);

        if (openDoc) {
            const wasUntitled = Boolean(openDoc.isUntitled || (openDoc.uri && openDoc.uri.scheme === 'untitled'));
            if (!(await ensureDocumentSaved(openDoc))) {
                return;
            }
            if (wasUntitled && vscode.window.activeTextEditor && vscode.window.activeTextEditor.document) {
                uri = vscode.window.activeTextEditor.document.uri;
            } else {
                uri = openDoc.uri;
            }
        }

        if (uri.scheme === 'untitled') {
            return;
        }

        const filePath = uri.fsPath;
        const { compilerPath, compilerArgs, wsRoot } = getCompilerCommand({ uri });
        const args = [...compilerArgs, filePath];

        spawnCompileProcess({
            compilerPath,
            args,
            cwd: wsRoot || path.dirname(filePath),
            label: path.basename(filePath),
            outputChannel: compilerOutputChannel
        });
    });
    context.subscriptions.push(compileFileCommand);

    const playTargetCommand = vscode.commands.registerCommand('motif.playTarget', async (arg1, arg2) => {
        let document = null;
        let target = null;

        // Check if arg1 is a URI (Context Menu call)
        const isUri = arg1 && ((typeof vscode.Uri === 'function' && arg1 instanceof vscode.Uri) || (typeof arg1 === 'object' && arg1.scheme));

        if (isUri) {
            const docUri = arg1;
            document = vscode.workspace.textDocuments.find(d => d.uri.toString() === docUri.toString());
            if (!document) {
                try {
                    document = await vscode.workspace.openTextDocument(docUri);
                } catch (e) {
                    // Ignore open failures; handled below if document remains null
                }
            }
        } else if (typeof arg1 === 'string') {
            target = arg1;
            if (arg2) {
                document = vscode.workspace.textDocuments.find(d => d.uri.toString() === arg2.toString());
            }
        }

        const editor = vscode.window.activeTextEditor;
        if (!document) {
            document = editor ? editor.document : null;
        }

        if (!document) {
            vscode.window.showErrorMessage('No active Motif document.');
            return;
        }

        if (!target) {
            if (editor && editor.document.uri.toString() === document.uri.toString()) {
                target = getTargetFromEditor(editor);
            }
        }

        if (!target) {
            vscode.window.showErrorMessage('No target variable selected to play. Place cursor on a variable name.');
            return;
        }

        await runPlayback(document, target, playbackProvider, playbackOutputChannel);
    });
    context.subscriptions.push(playTargetCommand);

    const playFileCommand = vscode.commands.registerCommand('motif.playFile', async (fileUri) => {
        let uri = fileUri;
        if (!uri && vscode.window.activeTextEditor) {
            uri = vscode.window.activeTextEditor.document.uri;
        }

        if (!uri) {
            vscode.window.showErrorMessage('No Motif file selected to play.');
            return;
        }

        const document = vscode.workspace.textDocuments.find(d => d.uri.toString() === uri.toString())
            || await vscode.workspace.openTextDocument(uri);

        await runPlayback(document, null, playbackProvider, playbackOutputChannel);
    });
    context.subscriptions.push(playFileCommand);

    const selectSoundFontCommand = vscode.commands.registerCommand('motif.selectSoundFont', async () => {
        const uris = await vscode.window.showOpenDialog({
            canSelectFiles: true,
            canSelectFolders: false,
            canSelectMany: false,
            openLabel: 'Select SoundFont',
            filters: {
                'SoundFont Files': ['sf2', 'sf3'],
                'All Files': ['*']
            }
        });
        if (!uris || uris.length === 0) {
            return;
        }
        const selectedPath = uris[0].fsPath;
        await vscode.workspace.getConfiguration('motif').update(
            'soundFontPath',
            selectedPath,
            vscode.ConfigurationTarget.Global
        );
        vscode.window.showInformationMessage(`Motif SoundFont set to '${path.basename(selectedPath)}'.`);
    });
    context.subscriptions.push(selectSoundFontCommand);
}

module.exports = {
    registerCommands
};
