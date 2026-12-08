const vscode = require('vscode');
const { analysisCache } = require('../state');

class MotifCodeLensProvider {
    constructor() {
        this._onDidChangeCodeLenses = new vscode.EventEmitter();
        this.onDidChangeCodeLenses = this._onDidChangeCodeLenses.event;
    }

    refresh() {
        this._onDidChangeCodeLenses.fire();
    }

    provideCodeLenses(document, token) {
        const config = vscode.workspace.getConfiguration('motif');
        if (!config.get('enablePlayCodeLens', true)) {
            return [];
        }

        const codeLenses = [];
        const analysis = analysisCache.get(document.uri.toString());
        if (!analysis || !analysis.definitions) {
            return [];
        }

        for (const def of analysis.definitions) {
            if (def.type === 'variable' && def.line !== undefined && def.line !== null) {
                const position = new vscode.Position(
                    Math.max(0, def.line - 1),
                    Math.max(0, (def.column || 1) - 1)
                );
                const range = new vscode.Range(position, position);

                codeLenses.push(new vscode.CodeLens(range, {
                    title: '▶ Play',
                    command: 'motif.playTarget',
                    arguments: [def.name, document.uri]
                }));
            }
        }
        return codeLenses;
    }
}

module.exports = { MotifCodeLensProvider };
