import { StreamLanguage } from '@codemirror/language';
import { snippetCompletion } from '@codemirror/autocomplete';
import { hoverTooltip } from '@codemirror/view';
import languageData from '../../../../ide/vscode/src/language_data.json';

const {
    BUILTIN_DOCS,
    BUILTIN_COMPLETIONS,
    METADATA_KEYS,
    DEFAULT_PITCH_OFFSETS,
    DEFAULT_SCALES,
    GM_INSTRUMENT_ENTRIES,
    STDLIB_MODULES,
} = languageData;

const KEY_NAMES = Object.keys(DEFAULT_PITCH_OFFSETS);
const SCALE_NAMES = Object.keys(DEFAULT_SCALES);
const DRUM_KIT_ENTRIES = GM_INSTRUMENT_ENTRIES.filter((entry) => Boolean(entry.isDrumKit));

const KEYWORDS = new Set(['import', 'as', 'metadata']);
const BUILTIN_NAMES = new Set(BUILTIN_COMPLETIONS.map((b) => b.name));
const METADATA_KEY_NAMES = new Set(METADATA_KEYS.map((m) => m.name));

export const motifStreamLanguage = StreamLanguage.define({
    startState() {
        return {
            inMetadata: false,
            braceDepth: 0,
        };
    },

    token(stream, state) {
        if (stream.eatSpace()) return null;

        // Single-line comment
        if (stream.match('//')) {
            stream.skipToEnd();
            return 'comment';
        }

        // Double-quoted string
        if (stream.match(/"[^"]*"/)) {
            return 'string';
        }
        if (stream.peek() === '"') {
            stream.next();
            while (!stream.eol() && stream.next() !== '"') {
                // consume unterminated string safely
            }
            return 'string';
        }

        // Metadata block tracking
        if (stream.match(/\bmetadata(?=\s*:)/)) {
            state.inMetadata = true;
            state.braceDepth = 0;
            return 'keyword';
        }

        const ch = stream.peek();
        if (ch === '{') {
            stream.next();
            if (state.inMetadata) state.braceDepth += 1;
            return 'brace';
        }
        if (ch === '}') {
            stream.next();
            if (state.inMetadata) {
                state.braceDepth -= 1;
                if (state.braceDepth <= 0) {
                    state.inMetadata = false;
                    state.braceDepth = 0;
                }
            }
            return 'brace';
        }

        // Relative rest ~/var and simple rest ~
        if (stream.match(/~\/(?=[a-zA-Z_])/)) {
            return 'atom';
        }
        if (stream.eat('~')) {
            return 'atom';
        }

        // Fractions
        if (stream.match(/[0-9]+\/[0-9]+/)) {
            return 'number';
        }

        // Absolute pitches (C4, F#3, Bb)
        if (stream.match(/[A-G][#b]?[0-9]?(?![a-zA-Z0-9_])/)) {
            return 'atom';
        }

        // Scale degrees with accidental or @octave, or bare 1-7
        if (stream.match(/(?:[1-9][0-9]*(?:[#b](?:@-?[0-9]+)?|@-?[0-9]+)|[1-7])(?![a-zA-Z0-9_])/)) {
            return 'number';
        }

        // Signed integers
        if (stream.match(/-?[0-9]+\b/)) {
            return 'number';
        }

        // Dotted duration dots
        if (stream.match(/\.+/)) {
            return 'punctuation';
        }

        // Identifiers, keywords, built-ins, metadata keys
        if (stream.match(/[a-zA-Z_][a-zA-Z0-9_]*(?:\.[a-zA-Z_][a-zA-Z0-9_]*)*/)) {
            const word = stream.current();
            if (state.inMetadata && stream.match(/\s*(?=:)/, false)) {
                return METADATA_KEY_NAMES.has(word) ? 'propertyName' : 'variableName';
            }
            if (KEYWORDS.has(word)) return 'keyword';
            if (BUILTIN_NAMES.has(word)) return 'builtin';
            return 'variableName';
        }

        // Operators and delimiters
        if (stream.match(/[|*=:<>]/)) {
            return 'operator';
        }
        if (stream.match(/[\[\](),/]/)) {
            return 'punctuation';
        }

        stream.next();
        return null;
    },
});

function resolveScaleDegree(degStr, analysis) {
    const match = degStr.match(/^([1-9][0-9]*)([#b])?(?:@(-?[0-9]+))?$/);
    if (!match) return null;

    const pitchOffsets = analysis?.pitch_offsets || DEFAULT_PITCH_OFFSETS;
    const scales = analysis?.scales || DEFAULT_SCALES;
    const meta = analysis?.metadata || {};

    const key = meta.key || 'C';
    const scale = meta.scale || 'major';
    const startOctave = meta.octave ? parseInt(meta.octave, 10) : 4;

    const deg = parseInt(match[1], 10);
    const accidental = match[2] || '';
    const explicitOctave = match[3] ? parseInt(match[3], 10) : null;

    const intervals = scales[scale.toLowerCase().replace(/\s+/g, '_')] || scales.major;
    const n = intervals.length;
    const step = deg - 1;
    const octaveShift = Math.floor(step / n);
    const scaleIndex = step % n;
    let semitones = intervals[scaleIndex] + octaveShift * 12;

    if (accidental === '#') semitones += 1;
    else if (accidental === 'b') semitones -= 1;

    const finalOctave = explicitOctave !== null ? explicitOctave : startOctave;
    const keyOffset = pitchOffsets[key] ?? 0;
    const totalSemitones = (finalOctave + 1) * 12 + keyOffset + semitones;

    if (totalSemitones < 0 || totalSemitones > 127) return null;

    const octaveOut = Math.floor(totalSemitones / 12) - 1;
    const pitchNames = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
    const noteName = pitchNames[totalSemitones % 12];
    return {
        pitch: `${noteName}${octaveOut}`,
        key,
        scale,
        octave: finalOctave,
    };
}

function isInsideMetadataBlock(docText, offset) {
    const before = docText.slice(0, offset);
    const metaMatch = before.match(/\bmetadata\s*:\s*\{/);
    if (!metaMatch) return false;
    const start = metaMatch.index + metaMatch[0].length;
    let depth = 1;
    for (let i = start; i < before.length; i++) {
        if (before[i] === '{') depth += 1;
        else if (before[i] === '}') depth -= 1;
    }
    return depth > 0;
}

function stripLineCommentOutsideStrings(line) {
    let inString = false;
    for (let i = 0; i < line.length; i++) {
        const ch = line[i];
        if (ch === '"') {
            inString = !inString;
        } else if (!inString && ch === '/' && line[i + 1] === '/') {
            return line.slice(0, i);
        }
    }
    return line;
}

function isInsideLineComment(linePrefix) {
    let inString = false;
    for (let i = 0; i < linePrefix.length; i++) {
        const ch = linePrefix[i];
        if (ch === '"') {
            inString = !inString;
        } else if (!inString && ch === '/' && linePrefix[i + 1] === '/') {
            return true;
        }
    }
    return false;
}

function getBracketDepthBefore(doc, pos) {
    let depth = 0;
    const cursorLine = doc.lineAt(pos);
    for (let n = 1; n <= cursorLine.number; n++) {
        const line = doc.line(n);
        const limit = n === cursorLine.number ? pos - line.from : line.text.length;
        const slice = line.text.slice(0, limit);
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

function getPreviousNonEmptyLine(doc, lineNumber) {
    for (let n = lineNumber - 1; n >= 1; n--) {
        const codeOnly = stripLineCommentOutsideStrings(doc.line(n).text).trim();
        if (codeOnly.length > 0) {
            return codeOnly;
        }
    }
    return '';
}

function buildBuiltinOptions() {
    return BUILTIN_COMPLETIONS.map((b) => {
        const doc = BUILTIN_DOCS[b.name];
        return {
            label: b.name,
            detail: doc ? doc.signature : b.desc,
            info: b.desc,
            type: 'function',
        };
    });
}

function buildDefinitionOptions(analysis, { templatesOnly = false } = {}) {
    if (!analysis?.definitions) return [];
    const options = [];
    for (const def of analysis.definitions) {
        const isTemplate = def.type === 'template';
        if (templatesOnly && !isTemplate) continue;
        const sig = isTemplate ? `${def.name}(${(def.params || []).join(', ')})` : def.name;
        options.push({
            label: def.name,
            detail: isTemplate ? `Template: ${sig}` : 'Variable',
            type: isTemplate ? 'function' : 'variable',
            boost: 1,
        });
    }
    return options;
}

export function createMotifCompletionSource(getAnalysis) {
    return (context) => {
        const docText = context.state.doc.toString();
        const line = context.state.doc.lineAt(context.pos);
        const linePrefix = line.text.slice(0, context.pos - line.from);

        if (isInsideLineComment(linePrefix)) {
            return null;
        }

        // 1. Instrument / Drum kit string completion
        const instMatch = linePrefix.match(/\b(instrument|drums)\s*\(\s*(?:(?:name|kit)\s*=\s*)?"([^"]*)$/);
        if (instMatch) {
            const fnName = instMatch[1];
            const query = instMatch[2].toLowerCase();
            const from = context.pos - instMatch[2].length;
            const entries = fnName === 'drums' ? DRUM_KIT_ENTRIES : GM_INSTRUMENT_ENTRIES;
            return {
                from,
                options: entries
                    .filter((e) => !query || e.name.includes(query) || e.displayName.toLowerCase().includes(query))
                    .map((e) => ({
                        label: e.name,
                        detail: `${e.displayName} (#${e.program})`,
                        type: 'enum',
                    })),
            };
        }

        // 2. Scoped key() tonic or scale string completion
        const keyCallMatch = linePrefix.match(/\bkey\s*\([^)]*"([^"]*)$/);
        if (keyCallMatch) {
            const from = context.pos - keyCallMatch[1].length;
            const beforeQuote = linePrefix.slice(0, linePrefix.length - keyCallMatch[1].length - 1);
            const isScaleArg = /\bscale\s*=\s*$/.test(beforeQuote) || /,[^,]*$/.test(beforeQuote);
            const values = isScaleArg ? SCALE_NAMES : KEY_NAMES;
            return {
                from,
                options: values.map((v) => ({
                    label: v,
                    type: 'constant',
                })),
            };
        }

        // 3. Metadata block keys and values
        if (isInsideMetadataBlock(docText, context.pos)) {
            const metaValMatch = linePrefix.match(/\b(key|scale)\s*:\s*"([^"]*)$/);
            if (metaValMatch) {
                const from = context.pos - metaValMatch[2].length;
                const values = metaValMatch[1] === 'scale' ? SCALE_NAMES : KEY_NAMES;
                return {
                    from,
                    options: values.map((v) => ({ label: v, type: 'constant' })),
                };
            }
            const keyWord = context.matchBefore(/[a-zA-Z_]*/);
            if (keyWord && (keyWord.from < keyWord.to || context.explicit)) {
                return {
                    from: keyWord.from,
                    options: METADATA_KEYS.map((m) => ({
                        label: m.name,
                        detail: m.desc,
                        type: 'property',
                    })),
                };
            }
        }

        // 4. Stdlib imports
        const importMatch = linePrefix.match(/\bimport\s+([a-zA-Z_.]*)$/);
        if (importMatch) {
            const from = context.pos - importMatch[1].length;
            return {
                from,
                options: Object.keys(STDLIB_MODULES).map((mod) => ({
                    label: mod,
                    detail: `Bundled library (${STDLIB_MODULES[mod]})`,
                    type: 'namespace',
                })),
            };
        }

        // 5. Context-aware completions
        const word = context.matchBefore(/[a-zA-Z_][a-zA-Z0-9_.]*/);
        const prevLine = getPreviousNonEmptyLine(context.state.doc, line.number);
        const isLinePrefix = /^\s*[a-zA-Z_]*$/.test(linePrefix);
        const isPipelineStage = /\|\s*[a-zA-Z_]*$/.test(linePrefix)
            || (isLinePrefix && /\|\s*$/.test(prevLine));
        const isEachTarget = /\beach\(\s*(?:each\s*,\s*)*[a-zA-Z0-9_.]*$/.test(linePrefix);

        if (!word && !context.explicit && !isPipelineStage && !isEachTarget) {
            return null;
        }

        const from = word ? word.from : context.pos;
        const analysis = getAnalysis ? getAnalysis() : null;

        // A. Pipeline stage: built-ins only
        if (isPipelineStage) {
            return { from, options: buildBuiltinOptions() };
        }

        // B. each(...) target: built-ins + local templates
        if (isEachTarget) {
            return {
                from,
                options: [
                    ...buildBuiltinOptions(),
                    ...buildDefinitionOptions(analysis, { templatesOnly: true }),
                ],
            };
        }

        // C. Top-level statement start: statement-starter keywords/snippets only
        const bracketDepth = getBracketDepthBefore(context.state.doc, context.pos);
        if (isLinePrefix && bracketDepth === 0 && !/[=|,\[{(]\s*$/.test(prevLine)) {
            return {
                from,
                options: [
                    snippetCompletion('metadata: {\n  key: "${1:C}",\n  scale: "${2:major}",\n  tempo: ${3:120}\n}', {
                        label: 'metadata',
                        detail: 'Top-level song metadata block',
                        type: 'keyword',
                    }),
                    { label: 'import', detail: 'Import stdlib or .mtf file', type: 'keyword' },
                ],
            };
        }

        // D. General expression context: local definitions only (no pipeline built-ins)
        const defOptions = buildDefinitionOptions(analysis, { templatesOnly: false });
        return defOptions.length > 0 ? { from, options: defOptions } : null;
    };
}

export function createMotifHoverTooltip(getAnalysis) {
    return hoverTooltip((view, pos) => {
        const line = view.state.doc.lineAt(pos);
        const lineOffset = pos - line.from;
        const text = line.text;

        const tokenRegex = /[a-zA-Z0-9_@#]+(?:-[0-9]+)?/g;
        let match;
        let found = null;
        while ((match = tokenRegex.exec(text)) !== null) {
            if (lineOffset >= match.index && lineOffset <= match.index + match[0].length) {
                found = {
                    word: match[0],
                    from: line.from + match.index,
                    to: line.from + match.index + match[0].length,
                };
                break;
            }
        }
        if (!found) return null;

        const doc = BUILTIN_DOCS[found.word];
        if (doc) {
            return {
                pos: found.from,
                end: found.to,
                above: true,
                create() {
                    const dom = document.createElement('div');
                    dom.className = 'motif-cm-tooltip';

                    const sig = document.createElement('div');
                    sig.className = 'motif-cm-tooltip-sig';
                    sig.textContent = doc.signature;
                    dom.appendChild(sig);

                    const desc = document.createElement('div');
                    desc.className = 'motif-cm-tooltip-desc';
                    desc.textContent = doc.description;
                    dom.appendChild(desc);

                    if (doc.example) {
                        const ex = document.createElement('pre');
                        ex.className = 'motif-cm-tooltip-ex';
                        ex.textContent = doc.example;
                        dom.appendChild(ex);
                    }
                    return { dom };
                },
            };
        }

        if (/^(?:[1-9][0-9]*(?:[#b](?:@-?[0-9]+)?|@-?[0-9]+)|[1-7])$/.test(found.word)) {
            const analysis = getAnalysis ? getAnalysis() : {};
            const resolved = resolveScaleDegree(found.word, analysis);
            if (resolved) {
                return {
                    pos: found.from,
                    end: found.to,
                    above: true,
                    create() {
                        const dom = document.createElement('div');
                        dom.className = 'motif-cm-tooltip';

                        const title = document.createElement('div');
                        title.className = 'motif-cm-tooltip-sig';
                        title.textContent = `Scale degree ${found.word} → ${resolved.pitch}`;
                        dom.appendChild(title);

                        const info = document.createElement('div');
                        info.className = 'motif-cm-tooltip-desc';
                        info.textContent = `Resolved in ${resolved.key} ${resolved.scale} (default octave ${resolved.octave})`;
                        dom.appendChild(info);

                        return { dom };
                    },
                };
            }
        }

        return null;
    });
}
