const vscode = require('vscode');
const fs = require('fs');
const path = require('path');
const { getCompilerCommand, buildStdinArgs, execCompilerWithStdin } = require('./compiler');

class MotifPlaybackProvider {
    static viewType = 'motif.playbackView';

    constructor(extensionUri) {
        this.extensionUri = extensionUri;
        this.view = undefined;
    }

    isDebugPlaybackEnabled() {
        return Boolean(vscode.workspace.getConfiguration('motif').get('debugPlayback', false));
    }

    getLocalResourceRoots() {
        const roots = [this.extensionUri];
        const soundFontPathSetting = vscode.workspace.getConfiguration('motif').get('soundFontPath');
        if (soundFontPathSetting && fs.existsSync(soundFontPathSetting)) {
            roots.push(vscode.Uri.file(path.dirname(path.resolve(soundFontPathSetting))));
        }
        return roots;
    }

    getSoundFontUri(webview) {
        const soundFontPathSetting = vscode.workspace.getConfiguration('motif').get('soundFontPath');
        if (soundFontPathSetting && fs.existsSync(soundFontPathSetting)) {
            return webview.asWebviewUri(vscode.Uri.file(soundFontPathSetting));
        }
        return webview.asWebviewUri(
            vscode.Uri.joinPath(this.extensionUri, 'assets', 'GeneralUser-GS.sf2')
        );
    }

    resolveWebviewView(webviewView, context, token) {
        this.view = webviewView;

        webviewView.webview.options = {
            enableScripts: true,
            localResourceRoots: this.getLocalResourceRoots()
        };

        webviewView.webview.html = this.getHtmlForWebview(webviewView.webview);

        const messageDisposable = webviewView.webview.onDidReceiveMessage(message => {
            if (message.command === 'ready') {
                const workletUri = webviewView.webview.asWebviewUri(
                    vscode.Uri.joinPath(this.extensionUri, 'assets', 'spessasynth_processor.min.js')
                );
                const soundFontUri = this.getSoundFontUri(webviewView.webview);

                webviewView.webview.postMessage({
                    command: 'init',
                    workletUrl: workletUri.toString(),
                    soundFontUrl: soundFontUri.toString(),
                    debugPlayback: this.isDebugPlaybackEnabled()
                });
            }
        });

        const configDisposable = vscode.workspace.onDidChangeConfiguration(e => {
            if (e.affectsConfiguration('motif.soundFontPath')) {
                webviewView.webview.options = {
                    enableScripts: true,
                    localResourceRoots: this.getLocalResourceRoots()
                };
                const updatedUri = this.getSoundFontUri(webviewView.webview);
                webviewView.webview.postMessage({
                    command: 'setSoundFont',
                    uri: updatedUri.toString()
                });
            }
            if (e.affectsConfiguration('motif.debugPlayback')) {
                webviewView.webview.postMessage({
                    command: 'setDebugPlayback',
                    enabled: this.isDebugPlaybackEnabled()
                });
            }
        });

        if (typeof webviewView.onDidDispose === 'function') {
            webviewView.onDidDispose(() => {
                if (messageDisposable && typeof messageDisposable.dispose === 'function') {
                    messageDisposable.dispose();
                }
                if (configDisposable && typeof configDisposable.dispose === 'function') {
                    configDisposable.dispose();
                }
                if (this.view === webviewView) {
                    this.view = undefined;
                }
            });
        }
    }

    playMIDI(midiBytes, targetName) {
        if (this.view) {
            this.view.show(true);
            this.view.webview.postMessage({
                command: 'play',
                midiBytes: new Uint8Array(midiBytes),
                targetName
            });
        } else {
            vscode.window.showErrorMessage('Playback panel is not initialized.');
        }
    }

    getHtmlForWebview(webview) {
        const htmlPath = vscode.Uri.joinPath(this.extensionUri, 'src', 'webview', 'player.html');
        let html = fs.readFileSync(htmlPath.fsPath, 'utf8');

        const cspSource = webview.cspSource || 'https://file+.vscode-resource.vscode-cdn.net';
        html = html.replace(/\$\{cspSource\}/g, cspSource);

        const playerBundleUri = webview.asWebviewUri(
            vscode.Uri.joinPath(this.extensionUri, 'assets', 'player_bundle.js')
        );
        html = html.replace('${playerBundleUrl}', playerBundleUri.toString());

        return html;
    }
}

let latestPlaybackRequestId = 0;

async function runPlayback(document, target, playbackProvider, playbackOutputChannel) {
    const requestId = ++latestPlaybackRequestId;
    const { compilerPath, compilerArgs, wsRoot } = getCompilerCommand(document);
    const isFileBacked = Boolean(document.uri && document.uri.fsPath && (!document.uri.scheme || document.uri.scheme === 'file'));
    const cwd = wsRoot || (isFileBacked ? path.dirname(document.uri.fsPath) : undefined);

    const extraArgs = ['-f', 'midi', '-o', '-'];
    if (target) {
        extraArgs.push('--target', target);
    }
    const args = buildStdinArgs(compilerArgs, document, extraArgs);

    // Focus / show the playback panel first so it's initialized
    await vscode.commands.executeCommand('motif.playbackView.focus');

    if (requestId !== latestPlaybackRequestId) {
        return;
    }

    const config = vscode.workspace.getConfiguration('motif');
    const debugEnabled = config.get('debugPlayback') || false;

    if (debugEnabled) {
        playbackOutputChannel.show(true);
    }
    playbackOutputChannel.appendLine(`Spawning compiler: ${compilerPath} ${args.join(' ')}`);

    execCompilerWithStdin(compilerPath, args, document.getText(), { cwd, encoding: 'buffer' }, (error, stdout, stderr) => {
        if (requestId !== latestPlaybackRequestId) {
            playbackOutputChannel.appendLine(`Ignoring superseded playback result (request #${requestId})`);
            return;
        }

        if (error) {
            const errMsg = stderr && stderr.length > 0 ? stderr.toString() : error.message;
            playbackOutputChannel.appendLine(`Execution failed: ${errMsg}`);
            vscode.window.showErrorMessage(`Playback failed: ${errMsg}`);
            return;
        }

        // Diagnostic logging
        playbackOutputChannel.appendLine(`Output type: ${typeof stdout}, isBuffer: ${Buffer.isBuffer(stdout)}`);
        playbackOutputChannel.appendLine(`Output size: ${stdout ? stdout.length : 0} bytes`);

        let finalBuffer;
        if (Buffer.isBuffer(stdout)) {
            finalBuffer = stdout;
        } else {
            playbackOutputChannel.appendLine('Warning: stdout is not a buffer! Converting.');
            finalBuffer = Buffer.from(stdout, 'binary');
        }

        if (finalBuffer.length >= 4) {
            playbackOutputChannel.appendLine(`MIDI Header Hex: ${finalBuffer.slice(0, 4).toString('hex')}`);
            playbackOutputChannel.appendLine(`MIDI Header ASCII: ${finalBuffer.slice(0, 4).toString('ascii')}`);
        }

        playbackProvider.playMIDI(finalBuffer, target);
    });
}

module.exports = {
    MotifPlaybackProvider,
    runPlayback
};
