const vscode = require('vscode');
const fs = require('fs');
const { analysisCache } = require('../state');
const { resolveQualifiedImportTarget } = require('../imports');

function escapeRegExp(str) {
    return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

class MotifDefinitionProvider {
    provideDefinition(document, position, token) {
        const range = document.getWordRangeAtPosition(position, /[a-zA-Z0-9_\.@#]+/);
        if (!range) return null;
        const word = document.getText(range);

        if (word.includes('.')) {
            const analysis = analysisCache.get(document.uri.toString());
            const resolved = resolveQualifiedImportTarget(document, word, analysis);
            if (resolved) {
                return this.findDefinitionInFile(resolved.filePath, resolved.symbolName);
            }
            return null;
        }

        // Search in current file (in-memory)
        const text = document.getText();
        const lines = text.split(/\r?\n/);
        const defRegex = new RegExp(`^\\s*${escapeRegExp(word)}\\b(?:\\s*\\([^)]*\\))?\\s*=`);
        for (let i = 0; i < lines.length; i++) {
            if (defRegex.test(lines[i])) {
                return new vscode.Location(document.uri, new vscode.Position(i, lines[i].indexOf(word)));
            }
        }
        return null;
    }

    findDefinitionInFile(filePath, varName) {
        let content;
        try {
            content = fs.readFileSync(filePath, 'utf8');
        } catch (e) {
            return null;
        }
        const lines = content.split(/\r?\n/);
        // Look for varName = or varName(...) =
        const defRegex = new RegExp(`^\\s*${escapeRegExp(varName)}\\b(?:\\s*\\([^)]*\\))?\\s*=`);
        for (let i = 0; i < lines.length; i++) {
            if (defRegex.test(lines[i])) {
                const uri = vscode.Uri.file(filePath);
                return new vscode.Location(uri, new vscode.Position(i, lines[i].indexOf(varName)));
            }
        }
        return null;
    }
}

module.exports = { MotifDefinitionProvider };
