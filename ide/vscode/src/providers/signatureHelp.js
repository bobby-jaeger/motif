const vscode = require('vscode');
const fs = require('fs');
const path = require('path');
const { analysisCache } = require('../state');
const { BUILTIN_DOCS } = require('../metadata');
const { resolveQualifiedImportTarget } = require('../imports');

function escapeRegExp(str) {
    return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function stripLineCommentsOutsideStrings(text) {
    let out = '';
    let inString = false;
    for (let i = 0; i < text.length; i++) {
        const ch = text[i];
        if (ch === '"') {
            inString = !inString;
            out += ch;
        } else if (!inString && ch === '/' && text[i + 1] === '/') {
            while (i < text.length && text[i] !== '\n') {
                i++;
            }
            if (i < text.length) {
                out += '\n';
            }
        } else {
            out += ch;
        }
    }
    return out;
}

function splitTopLevelCommas(raw) {
    const parts = [];
    let current = '';
    let depth = 0;
    let inString = false;
    for (let i = 0; i < raw.length; i++) {
        const ch = raw[i];
        if (ch === '"' && raw[i - 1] !== '\\') {
            inString = !inString;
            current += ch;
        } else if (!inString && (ch === '[' || ch === '{' || ch === '(' || ch === '<')) {
            depth++;
            current += ch;
        } else if (!inString && (ch === ']' || ch === '}' || ch === ')' || ch === '>')) {
            depth = Math.max(0, depth - 1);
            current += ch;
        } else if (!inString && ch === ',' && depth === 0) {
            if (current.trim()) parts.push(current.trim());
            current = '';
        } else {
            current += ch;
        }
    }
    if (current.trim()) parts.push(current.trim());
    return parts;
}

function extractParamBaseName(paramLabel) {
    const cleaned = paramLabel.replace(/[\[\]]/g, '').trim();
    const eqIdx = cleaned.indexOf('=');
    const namePart = eqIdx === -1 ? cleaned : cleaned.substring(0, eqIdx);
    return namePart.replace(/^\.\.\./, '').trim();
}

class MotifSignatureHelpProvider {
    provideSignatureHelp(document, position, token, context) {
        const startLine = Math.max(0, position.line - 50);
        const rawLines = [];
        for (let i = startLine; i < position.line; i++) {
            rawLines.push(document.lineAt(i).text);
        }
        rawLines.push(document.lineAt(position.line).text.substring(0, position.character));
        const textBeforeCursor = stripLineCommentsOutsideStrings(rawLines.join('\n'));

        let parenCount = 0;
        let parenIndex = -1;
        for (let i = textBeforeCursor.length - 1; i >= 0; i--) {
            if (textBeforeCursor[i] === ')') {
                parenCount++;
            } else if (textBeforeCursor[i] === '(') {
                if (parenCount > 0) {
                    parenCount--;
                } else {
                    parenIndex = i;
                    break;
                }
            }
        }

        if (parenIndex === -1) return null;

        const wordMatch = textBeforeCursor.substring(0, parenIndex).match(/([a-zA-Z0-9_\.]+)\s*$/);
        if (!wordMatch) return null;
        const name = wordMatch[1];

        // Count commas at nesting depth 0 and track the start of the active argument segment
        let commaCount = 0;
        let braceCount = 0;
        let inString = false;
        let lastCommaIndex = parenIndex;
        for (let i = parenIndex + 1; i < textBeforeCursor.length; i++) {
            const char = textBeforeCursor[i];
            if (char === '"' && textBeforeCursor[i - 1] !== '\\') {
                inString = !inString;
            } else if (!inString) {
                if (char === '[' || char === '{' || char === '(' || char === '<') {
                    braceCount++;
                } else if (char === ']' || char === '}' || char === ')' || char === '>') {
                    braceCount = Math.max(0, braceCount - 1);
                } else if (char === ',' && braceCount === 0) {
                    commaCount++;
                    lastCommaIndex = i;
                }
            }
        }
        const currentArgSegment = textBeforeCursor.substring(lastCommaIndex + 1).trim();
        const kwMatch = currentArgSegment.match(/^([a-zA-Z_][a-zA-Z0-9_]*)\s*=/);
        const activeKwName = kwMatch ? kwMatch[1] : null;

        let label = '';
        let params = [];
        let documentation = '';

        if (BUILTIN_DOCS[name]) {
            const doc = BUILTIN_DOCS[name];
            label = doc.signature;
            documentation = doc.description;

            const paramPart = doc.signature.substring(doc.signature.indexOf('(') + 1, doc.signature.lastIndexOf(')'));
            params = paramPart ? paramPart.split(',').map(p => p.trim()) : [];
        } else {
            const isImported = name.includes('.');

            let resolvedFromCache = false;
            const analysis = analysisCache.get(document.uri.toString());
            if (analysis && !isImported) {
                const def = analysis.definitions.find(d => d.name === name && d.type === 'template');
                if (def) {
                    const paramDefaults = def.param_defaults || {};
                    params = (def.params || []).map(p => (
                        Object.prototype.hasOwnProperty.call(paramDefaults, p)
                            ? `${p}=${paramDefaults[p]}`
                            : p
                    ));
                    label = `${name}(${params.join(', ')})`;
                    documentation = 'Template defined in current file';
                    resolvedFromCache = true;
                }
            }

            if (!resolvedFromCache) {
                let targetVar = name;
                let sourceText = null;
                let sourceLabel = 'current file';

                if (isImported) {
                    const resolved = resolveQualifiedImportTarget(document, name, analysis);
                    if (resolved) {
                        targetVar = resolved.symbolName;
                        sourceLabel = path.basename(resolved.filePath);
                        try {
                            sourceText = fs.readFileSync(resolved.filePath, 'utf8');
                        } catch (e) {
                            sourceText = null;
                        }
                    }
                } else {
                    sourceText = document.getText();
                }

                if (sourceText !== null) {
                    const lines = sourceText.split(/\r?\n/);
                    const defRegex = new RegExp(`^\\s*${escapeRegExp(targetVar)}\\s*\\((.*)\\)\\s*=`);
                    for (const line of lines) {
                        const m = line.match(defRegex);
                        if (m) {
                            params = splitTopLevelCommas(m[1]);
                            label = `${name}(${params.join(', ')})`;
                            documentation = `Template defined in ${sourceLabel}`;
                            break;
                        }
                    }
                }
            }
        }

        if (!label) return null;

        let activeParameter = params.length > 0 ? Math.min(commaCount, params.length - 1) : 0;
        if (activeKwName && params.length > 0) {
            const matchedIdx = params.findIndex(p => extractParamBaseName(p) === activeKwName);
            if (matchedIdx !== -1) {
                activeParameter = matchedIdx;
            }
        }

        const signatureHelp = new vscode.SignatureHelp();
        const signatureInfo = new vscode.SignatureInformation(label, new vscode.MarkdownString(documentation));
        signatureInfo.parameters = params.map(p => new vscode.ParameterInformation(p));
        signatureHelp.signatures = [signatureInfo];
        signatureHelp.activeSignature = 0;
        signatureHelp.activeParameter = activeParameter;

        return signatureHelp;
    }
}

module.exports = { MotifSignatureHelpProvider };
