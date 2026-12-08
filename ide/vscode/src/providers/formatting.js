const vscode = require('vscode');

function formatEqualsSpacing(codePart, initialParenDepth) {
    let out = '';
    let parenDepth = initialParenDepth;
    let i = 0;
    while (i < codePart.length) {
        const ch = codePart[i];
        if (ch === '(') {
            parenDepth++;
            out += ch;
            i++;
        } else if (ch === ')') {
            parenDepth = Math.max(0, parenDepth - 1);
            out += ch;
            i++;
        } else if (ch === '=') {
            out = out.replace(/[ \t]+$/, '');
            i++;
            while (i < codePart.length && (codePart[i] === ' ' || codePart[i] === '\t')) {
                i++;
            }
            out += parenDepth > 0 ? '=' : ' = ';
        } else {
            out += ch;
            i++;
        }
    }
    return { text: out, parenDepth };
}

function findLineCommentStart(line) {
    let inString = false;
    for (let i = 0; i < line.length; i++) {
        const ch = line[i];
        if (ch === '"') {
            inString = !inString;
        } else if (!inString && ch === '/' && line[i + 1] === '/') {
            return i;
        }
    }
    return -1;
}

class MotifFormattingEditProvider {
    provideDocumentFormattingEdits(document, options, token) {
        const edits = [];
        const text = document.getText();
        const lines = text.split(/\r?\n/);

        let braceDepth = 0;
        let parenDepth = 0;
        let inMetadata = false;

        const indentChar = options.insertSpaces ? ' '.repeat(options.tabSize) : '\t';

        for (let i = 0; i < lines.length; i++) {
            const originalLine = lines[i];

            // Split line into code and comment outside string literals
            const commentIndex = findLineCommentStart(originalLine);
            let codePart = commentIndex === -1 ? originalLine : originalLine.substring(0, commentIndex);
            const commentPart = commentIndex === -1 ? '' : originalLine.substring(commentIndex);

            // Strip strings out before formatting and brace counting
            const stringMatches = [];
            codePart = codePart.replace(/"[^"]*"/g, (match) => {
                stringMatches.push(match);
                return `__STR_PLACEHOLDER_${stringMatches.length - 1}__`;
            });

            if (/\bmetadata\s*:\s*\{/.test(codePart)) {
                inMetadata = true;
            }

            // Spacing operations on code portion
            if (codePart.trim().length > 0) {
                // Pad top-level '=' while keeping keyword-arg/default '=' tight inside parentheses
                if (!inMetadata) {
                    const eqResult = formatEqualsSpacing(codePart, parenDepth);
                    codePart = eqResult.text;
                    parenDepth = eqResult.parenDepth;
                }
                codePart = codePart.replace(/\s*\|\s*/g, ' | ');
                codePart = codePart.replace(/\s*\*\s*/g, ' * ');
                codePart = codePart.replace(/\s*,\s*/g, ', ');

                // Normalize colons and slashes
                if (inMetadata) {
                    codePart = codePart.replace(/\s*:\s*/g, ': ');
                } else {
                    // Note, rest, degree, and variable durations should be tight (no spaces)
                    const noteDurRegex = /(~|\b(?:[A-G][#b]?[0-9]?|[1-9][0-9]*(?:[#b](?:@-?[0-9]+)?|@-?[0-9]+)?|[a-zA-Z_][a-zA-Z0-9_.]*))\s*([:/])\s*([a-zA-Z0-9_\/.]+)/g;
                    codePart = codePart.replace(noteDurRegex, '$1$2$3');
                }

                // Remove multiple spacing
                codePart = codePart.replace(/\s+/g, ' ');
            }

            // Track brace level updates on placeholder-masked code so string contents cannot shift indentation
            let lineStartIndent = braceDepth;
            const trimmedCode = codePart.trim();

            if (trimmedCode.startsWith(']') || trimmedCode.startsWith('}') || trimmedCode.startsWith(')')) {
                lineStartIndent = Math.max(0, lineStartIndent - 1);
            }

            for (const char of codePart) {
                if (char === '[' || char === '{' || char === '(') {
                    braceDepth++;
                } else if (char === ']' || char === '}' || char === ')') {
                    braceDepth = Math.max(0, braceDepth - 1);
                }
            }

            // Put string contents back after structural counting
            codePart = codePart.replace(/__STR_PLACEHOLDER_([0-9]+)__/g, (match, index) => {
                return stringMatches[parseInt(index, 10)];
            });

            // Compile final line
            let formattedLine = '';
            if (trimmedCode.length > 0) {
                formattedLine = indentChar.repeat(lineStartIndent) + codePart.trim();
                if (commentPart) {
                    formattedLine += ' ' + commentPart.trim();
                }
            } else if (commentPart.trim().length > 0) {
                formattedLine = indentChar.repeat(lineStartIndent) + commentPart.trim();
            }

            if (formattedLine !== originalLine) {
                const range = new vscode.Range(new vscode.Position(i, 0), new vscode.Position(i, originalLine.length));
                edits.push(new vscode.TextEdit(range, formattedLine));
            }

            if (trimmedCode.endsWith('}')) {
                inMetadata = false;
            }
        }
        return edits;
    }
}

module.exports = { MotifFormattingEditProvider };
