const vscode = require('vscode');
const { analysisCache } = require('../state');
const { BUILTIN_DOCS, resolveScaleDegree } = require('../metadata');

class MotifHoverProvider {
    provideHover(document, position, token) {
        const wordRange = document.getWordRangeAtPosition(position, /[a-zA-Z0-9_\.@#]+(?:-[0-9]+)?/);
        if (!wordRange) return null;
        const word = document.getText(wordRange);

        // 1. Built-in function documentation
        if (BUILTIN_DOCS[word]) {
            const doc = BUILTIN_DOCS[word];
            const content = new vscode.MarkdownString();
            content.appendCodeblock(doc.signature, 'motif');
            content.appendMarkdown(`\n**Description:** ${doc.description}\n`);
            if (doc.example) {
                content.appendMarkdown('\n**Example:**\n');
                content.appendCodeblock(doc.example, 'motif');
            }
            return new vscode.Hover(content);
        }

        // 2. Scale degrees hover resolution
        const scaleDegreeRegex = /^(?:[1-9][0-9]*(?:[#b](?:@-?[0-9]+)?|@-?[0-9]+)|[1-7])$/;
        if (scaleDegreeRegex.test(word)) {
            let key = 'C';
            let scale = 'major';
            let octave = 4;

            const analysis = analysisCache.get(document.uri.toString());
            if (analysis && analysis.metadata) {
                if (analysis.metadata.key) key = analysis.metadata.key;
                if (analysis.metadata.scale) scale = analysis.metadata.scale;
                if (analysis.metadata.octave) octave = parseInt(analysis.metadata.octave, 10);
            } else {
                const text = document.getText();
                const metaRegex = /metadata\s*:\s*\{([^}]*)\}/;
                const metaMatch = text.match(metaRegex);
                if (metaMatch) {
                    const body = metaMatch[1];
                    const keyM = body.match(/\bkey\s*:\s*"([^"]+)"/);
                    const scaleM = body.match(/\bscale\s*:\s*"([^"]+)"/);
                    const octaveM = body.match(/\boctave\s*:\s*(-?[0-9]+)/);
                    if (keyM) key = keyM[1];
                    if (scaleM) scale = scaleM[1];
                    if (octaveM) octave = parseInt(octaveM[1], 10);
                }
            }

            const pitch = resolveScaleDegree(word, key, scale, octave, document.uri);
            if (pitch) {
                const content = new vscode.MarkdownString();
                content.appendMarkdown(`**Scale degree resolution** (in key of ${key} ${scale}, octave ${octave}):\n\n`);
                content.appendMarkdown(`Resolves to: \`${pitch}\``);
                return new vscode.Hover(content);
            }
        }

        return null;
    }
}

module.exports = { MotifHoverProvider };
