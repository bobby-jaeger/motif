const vscode = require('vscode');
const { analysisCache } = require('../state');
const {
    BUILTIN_COMPLETIONS,
    METADATA_KEYS,
    KEY_NAMES,
    SCALE_NAMES,
    GM_INSTRUMENT_ENTRIES,
    GM_DRUM_KIT_ENTRIES,
    STDLIB_MODULES
} = require('../metadata');
const {
    resolveImportPath,
    getDocumentImports,
    findDefinitionsInText,
    findDefinitionsInFileCached,
    getImportCompletionCandidates
} = require('../imports');

function getTextBeforePosition(document, position) {
    const parts = [];
    for (let i = 0; i < position.line; i++) {
        parts.push(document.lineAt(i).text);
    }
    parts.push(document.lineAt(position.line).text.substring(0, position.character));
    return parts.join('\n');
}

function isInsideMetadataBlock(document, position) {
    const textBefore = getTextBeforePosition(document, position);
    const openIdx = textBefore.lastIndexOf('metadata');
    if (openIdx === -1) return false;
    const tail = textBefore.substring(openIdx);
    if (!/^metadata\s*:\s*\{/.test(tail)) return false;
    return !tail.includes('}');
}

function stripLineCommentOutsideStrings(line) {
    let inString = false;
    for (let i = 0; i < line.length; i++) {
        const ch = line[i];
        if (ch === '"') {
            inString = !inString;
        } else if (!inString && ch === '/' && line[i + 1] === '/') {
            return line.substring(0, i);
        }
    }
    return line;
}

function isInsideLineComment(lineUntilCursor) {
    let inString = false;
    for (let i = 0; i < lineUntilCursor.length; i++) {
        const ch = lineUntilCursor[i];
        if (ch === '"') {
            inString = !inString;
        } else if (!inString && ch === '/' && lineUntilCursor[i + 1] === '/') {
            return true;
        }
    }
    return false;
}

function getBracketDepthBefore(document, position) {
    let depth = 0;
    for (let lineIdx = 0; lineIdx <= position.line; lineIdx++) {
        const rawLine = document.lineAt(lineIdx).text;
        const limit = lineIdx === position.line ? position.character : rawLine.length;
        const slice = rawLine.substring(0, limit);
        let inString = false;
        for (let i = 0; i < slice.length; i++) {
            const ch = slice[i];
            if (ch === '"') {
                inString = !inString;
            } else if (!inString) {
                if (ch === '/' && slice[i + 1] === '/') {
                    break;
                }
                if (ch === '[' || ch === '{' || ch === '(') {
                    depth += 1;
                } else if ((ch === ']' || ch === '}' || ch === ')') && depth > 0) {
                    depth -= 1;
                }
            }
        }
    }
    return depth;
}

function getPreviousNonEmptyLine(document, lineIdx) {
    for (let i = lineIdx - 1; i >= 0; i--) {
        const codeOnly = stripLineCommentOutsideStrings(document.lineAt(i).text).trim();
        if (codeOnly.length > 0) {
            return codeOnly;
        }
    }
    return '';
}

function buildBuiltinCompletionItems(wordRange) {
    return BUILTIN_COMPLETIONS.map(b => {
        const item = new vscode.CompletionItem(b.name, vscode.CompletionItemKind.Function);
        item.detail = b.desc;
        if (wordRange) {
            item.range = wordRange;
        }
        return item;
    });
}

function buildDefinitionCompletionItems(document, wordRange, { templatesOnly = false } = {}) {
    const items = [];
    const analysis = analysisCache.get(document.uri.toString());

    const localDefs = findDefinitionsInText(document.getText());
    localDefs.forEach(def => {
        if (templatesOnly && !def.isTemplate) return;
        const kind = def.isTemplate
            ? vscode.CompletionItemKind.Function
            : vscode.CompletionItemKind.Variable;
        const item = new vscode.CompletionItem(def.name, kind);
        item.detail = def.isTemplate ? 'Local Template' : 'Local Variable';
        if (wordRange) {
            item.range = wordRange;
        }
        items.push(item);
    });

    const imports = getDocumentImports(document, analysis);
    imports.forEach(imp => {
        const targetPath = resolveImportPath(document, imp.module_path);
        if (targetPath) {
            const importedDefs = findDefinitionsInFileCached(targetPath);
            importedDefs.forEach(def => {
                if (templatesOnly && !def.isTemplate) return;
                const fullName = `${imp.alias}.${def.name}`;
                const kind = def.isTemplate
                    ? vscode.CompletionItemKind.Function
                    : vscode.CompletionItemKind.Variable;
                const item = new vscode.CompletionItem(fullName, kind);
                item.detail = def.isTemplate
                    ? `Imported Template from ${imp.module_path}`
                    : `Imported Variable from ${imp.module_path}`;
                if (wordRange) {
                    item.range = wordRange;
                }
                items.push(item);
            });
        }
    });

    return items;
}

class MotifCompletionItemProvider {
    provideCompletionItems(document, position, token, context) {
        const lineText = document.lineAt(position).text;
        const lineUntilCursor = lineText.substring(0, position.character);
        if (isInsideLineComment(lineUntilCursor)) {
            return [];
        }
        const wordRange = document.getWordRangeAtPosition(position, /[a-zA-Z0-9_\.]+/);

        // Quoted file/stdlib import path: import "..."
        const importMatch = lineUntilCursor.match(/\bimport\s+"([^"]*)$/);
        if (importMatch) {
            const prefix = importMatch[1];
            const replaceRange = new vscode.Range(
                new vscode.Position(position.line, position.character - prefix.length),
                position
            );
            const candidates = getImportCompletionCandidates(document, prefix);
            return candidates.map(c => {
                const kind = c.isDirectory
                    ? vscode.CompletionItemKind.Folder
                    : vscode.CompletionItemKind.File;
                const item = new vscode.CompletionItem(c.label, kind);
                item.detail = c.isStdlib
                    ? 'Motif Standard Library'
                    : (c.isDirectory ? 'Directory' : 'Local Motif File');
                item.range = replaceRange;
                item.sortText = `${c.isStdlib ? '1' : '0'}_${c.label}`;
                return item;
            });
        }

        // Unquoted standard library import: import std.
        const stdImportMatch = lineUntilCursor.match(/^\s*import[ \t]+([a-zA-Z_][a-zA-Z0-9_.]*)?$/);
        if (stdImportMatch) {
            const prefix = stdImportMatch[1] || '';
            const replaceRange = new vscode.Range(
                new vscode.Position(position.line, position.character - prefix.length),
                position
            );
            return Object.entries(STDLIB_MODULES).map(([moduleName, filename]) => {
                const item = new vscode.CompletionItem(moduleName, vscode.CompletionItemKind.Module);
                item.detail = `Motif Standard Library (${filename})`;
                item.range = replaceRange;
                return item;
            });
        }

        // key("...", "...") or key(scale="...") -> scale names
        const keyCallScaleMatch = lineUntilCursor.match(/\bkey\(\s*(?:(?:tonic\s*=\s*)?"[^"]*"\s*,\s*(?:scale\s*=\s*)?|scale\s*=\s*)"([^"]*)$/);
        if (keyCallScaleMatch) {
            const prefix = keyCallScaleMatch[1];
            const replaceRange = new vscode.Range(
                new vscode.Position(position.line, position.character - prefix.length),
                position
            );
            return SCALE_NAMES.map(s => {
                const item = new vscode.CompletionItem(s, vscode.CompletionItemKind.Value);
                item.range = replaceRange;
                return item;
            });
        }

        // key("...") or key(tonic="...") -> key names
        const keyCallTonicMatch = lineUntilCursor.match(/\bkey\(\s*(?:tonic\s*=\s*)?"([^"]*)$/);
        if (keyCallTonicMatch) {
            const prefix = keyCallTonicMatch[1];
            const replaceRange = new vscode.Range(
                new vscode.Position(position.line, position.character - prefix.length),
                position
            );
            return KEY_NAMES.map(k => {
                const item = new vscode.CompletionItem(k, vscode.CompletionItemKind.Value);
                item.range = replaceRange;
                return item;
            });
        }

        const insideMeta = isInsideMetadataBlock(document, position);

        // Metadata block: key: "..."
        const keyMatch = insideMeta ? lineUntilCursor.match(/key\s*:\s*"([^"]*)$/) : null;
        if (keyMatch) {
            const prefix = keyMatch[1];
            const replaceRange = new vscode.Range(
                new vscode.Position(position.line, position.character - prefix.length),
                position
            );
            return KEY_NAMES.map(k => {
                const item = new vscode.CompletionItem(k, vscode.CompletionItemKind.Value);
                item.range = replaceRange;
                return item;
            });
        }

        // Metadata block: scale: "..."
        const scaleMatch = insideMeta ? lineUntilCursor.match(/scale\s*:\s*"([^"]*)$/) : null;
        if (scaleMatch) {
            const prefix = scaleMatch[1];
            const replaceRange = new vscode.Range(
                new vscode.Position(position.line, position.character - prefix.length),
                position
            );
            return SCALE_NAMES.map(s => {
                const item = new vscode.CompletionItem(s, vscode.CompletionItemKind.Value);
                item.range = replaceRange;
                return item;
            });
        }

        // instrument("...") or instrument(name="...") -> GM instruments
        const instrumentMatch = lineUntilCursor.match(/\binstrument\(\s*(?:name\s*=\s*)?"([^"]*)$/);
        if (instrumentMatch) {
            const prefix = instrumentMatch[1];
            const replaceRange = new vscode.Range(
                new vscode.Position(position.line, position.character - prefix.length),
                position
            );
            return GM_INSTRUMENT_ENTRIES.map(entry => {
                const item = new vscode.CompletionItem(entry.name, vscode.CompletionItemKind.Value);
                item.detail = entry.isDrumKit
                    ? `${entry.displayName} (GM Drum Kit #${entry.program})`
                    : `${entry.displayName} (GM #${entry.program})`;
                item.filterText = entry.filterText;
                item.insertText = entry.name;
                item.range = replaceRange;
                return item;
            });
        }

        // drums("...") or drums(kit="...") -> GM drum kits only
        const drumsMatch = lineUntilCursor.match(/\bdrums\(\s*(?:kit\s*=\s*)?"([^"]*)$/);
        if (drumsMatch) {
            const prefix = drumsMatch[1];
            const replaceRange = new vscode.Range(
                new vscode.Position(position.line, position.character - prefix.length),
                position
            );
            return GM_DRUM_KIT_ENTRIES.map(entry => {
                const item = new vscode.CompletionItem(entry.name, vscode.CompletionItemKind.Value);
                item.detail = `${entry.displayName} (GM Drum Kit #${entry.program})`;
                item.filterText = entry.filterText;
                item.insertText = entry.name;
                item.range = replaceRange;
                return item;
            });
        }

        // Metadata block key snippets
        if (insideMeta && !lineUntilCursor.includes(':')) {
            return METADATA_KEYS.map(meta => {
                const item = new vscode.CompletionItem(meta.name, vscode.CompletionItemKind.Property);
                item.detail = meta.desc;
                item.insertText = new vscode.SnippetString(meta.snippet);
                if (wordRange) {
                    item.range = wordRange;
                }
                return item;
            });
        }

        const prevLine = getPreviousNonEmptyLine(document, position.line);
        const isLinePrefix = /^\s*[a-zA-Z_]*$/.test(lineUntilCursor);

        // 1. Pipeline stage context: after '|' on same line or continuing a trailing '|' from previous line
        if (/\|\s*[a-zA-Z_]*$/.test(lineUntilCursor) || (isLinePrefix && /\|\s*$/.test(prevLine))) {
            return buildBuiltinCompletionItems(wordRange);
        }

        // 2. each(...) first target argument (including nested each(each, ...))
        if (/\beach\(\s*(?:each\s*,\s*)*[a-zA-Z0-9_.]*$/.test(lineUntilCursor)) {
            return [
                ...buildBuiltinCompletionItems(wordRange),
                ...buildDefinitionCompletionItems(document, wordRange, { templatesOnly: true })
            ];
        }

        // 3. Top-level statement start: only statement-starter keywords/snippets
        const bracketDepth = getBracketDepthBefore(document, position);
        if (isLinePrefix && bracketDepth === 0 && !/[=|,\[{(]\s*$/.test(prevLine)) {
            const completions = [];

            const metaKeyword = new vscode.CompletionItem('metadata', vscode.CompletionItemKind.Keyword);
            metaKeyword.detail = 'Top-of-file metadata block keyword';
            if (wordRange) {
                metaKeyword.range = wordRange;
            }
            completions.push(metaKeyword);

            const metaSnippet = new vscode.CompletionItem('metadata: { ... }', vscode.CompletionItemKind.Snippet);
            metaSnippet.detail = 'Insert top-of-file metadata block';
            metaSnippet.filterText = 'metadata';
            metaSnippet.insertText = new vscode.SnippetString(
                'metadata: {\n\tkey: "${1:C}",\n\tscale: "${2:major}",\n\ttempo: ${3:120},\n}$0'
            );
            if (wordRange) {
                metaSnippet.range = wordRange;
            }
            completions.push(metaSnippet);

            const importKeyword = new vscode.CompletionItem('import', vscode.CompletionItemKind.Keyword);
            importKeyword.detail = 'Import a standard library or local Motif file';
            if (wordRange) {
                importKeyword.range = wordRange;
            }
            completions.push(importKeyword);

            return completions;
        }

        // 4. General expression context: local and imported definitions (no pipeline builtins)
        return buildDefinitionCompletionItems(document, wordRange, { templatesOnly: false });
    }

    findDefinitionsInText(text) {
        return findDefinitionsInText(text);
    }
}

module.exports = { MotifCompletionItemProvider };
