import { autocompletion } from '@codemirror/autocomplete';
import { indentWithTab } from '@codemirror/commands';
import { HighlightStyle, syntaxHighlighting } from '@codemirror/language';
import { setDiagnostics } from '@codemirror/lint';
import { Compartment, EditorState, Prec } from '@codemirror/state';
import { EditorView, keymap } from '@codemirror/view';
import { tags } from '@lezer/highlight';
import { basicSetup } from 'codemirror';
import { assertEditorAdapter } from './editorInterface.js';
import {
    createMotifCompletionSource,
    createMotifHoverTooltip,
    motifStreamLanguage,
} from './motifLanguage.js';

const lightHighlight = HighlightStyle.define([
    { tag: tags.comment, color: '#6a737d', fontStyle: 'italic' },
    { tag: tags.string, color: '#0a3069' },
    { tag: tags.keyword, color: '#cf222e', fontWeight: '600' },
    { tag: tags.standard(tags.variableName), color: '#8250df' },
    { tag: tags.propertyName, color: '#0550ae' },
    { tag: tags.atom, color: '#0550ae', fontWeight: '500' },
    { tag: tags.number, color: '#116329' },
    { tag: tags.operator, color: '#cf222e' },
    { tag: tags.brace, color: '#24292f' },
    { tag: tags.punctuation, color: '#57606a' },
]);

const darkHighlight = HighlightStyle.define([
    { tag: tags.comment, color: '#7f849c', fontStyle: 'italic' },
    { tag: tags.string, color: '#a6e3a1' },
    { tag: tags.keyword, color: '#cba6f7', fontWeight: '600' },
    { tag: tags.standard(tags.variableName), color: '#89b4fa' },
    { tag: tags.propertyName, color: '#89dceb' },
    { tag: tags.atom, color: '#f9e2af', fontWeight: '500' },
    { tag: tags.number, color: '#fab387' },
    { tag: tags.operator, color: '#f38ba8' },
    { tag: tags.brace, color: '#cdd6f4' },
    { tag: tags.punctuation, color: '#9399b2' },
]);

function buildThemeExtension(isDark) {
    const theme = EditorView.theme(
        {
            '&': {
                height: '100%',
                fontSize: '13.5px',
                backgroundColor: isDark ? '#181825' : '#ffffff',
                color: isDark ? '#cdd6f4' : '#1f2328',
            },
            '.cm-scroller': {
                fontFamily: 'var(--vp-font-family-mono)',
                lineHeight: '1.55',
            },
            '.cm-gutters': {
                backgroundColor: isDark ? '#14141f' : '#f6f8fa',
                color: isDark ? '#6c7086' : '#8c959f',
                borderRight: isDark ? '1px solid #2b2b3d' : '1px solid #e1e4e8',
            },
            '.cm-activeLine': {
                backgroundColor: isDark ? 'rgba(137, 180, 250, 0.06)' : 'rgba(9, 105, 218, 0.04)',
            },
            '.cm-activeLineGutter': {
                backgroundColor: isDark ? 'rgba(137, 180, 250, 0.1)' : 'rgba(9, 105, 218, 0.08)',
            },
            '.cm-cursor': {
                borderLeftColor: isDark ? '#f5e0dc' : '#0969da',
            },
        },
        { dark: isDark },
    );

    return [
        theme,
        syntaxHighlighting(isDark ? darkHighlight : lightHighlight),
    ];
}

export function createMotifEditor(container, options = {}) {
    const {
        initialValue = '',
        isDark = false,
        onChange = () => {},
        onRunShortcut = () => {},
        getAnalysis = () => null,
    } = options;

    const themeCompartment = new Compartment();

    const state = EditorState.create({
        doc: initialValue,
        extensions: [
            basicSetup,
            motifStreamLanguage,
            themeCompartment.of(buildThemeExtension(isDark)),
            autocompletion({
                override: [createMotifCompletionSource(getAnalysis)],
            }),
            createMotifHoverTooltip(getAnalysis),
            Prec.highest(
                keymap.of([
                    {
                        key: 'Mod-Enter',
                        run: () => {
                            onRunShortcut();
                            return true;
                        },
                    },
                ]),
            ),
            keymap.of([indentWithTab]),
            EditorView.updateListener.of((update) => {
                if (update.docChanged) {
                    onChange(update.state.doc.toString());
                }
            }),
        ],
    });

    const view = new EditorView({
        state,
        parent: container,
    });

    const adapter = {
        getValue() {
            return view.state.doc.toString();
        },
        setValue(value) {
            const current = view.state.doc.toString();
            if (current === value) return;
            view.dispatch({
                changes: { from: 0, to: current.length, insert: value },
            });
        },
        setDiagnostics(diagnostics = []) {
            const doc = view.state.doc;
            const cmDiags = [];
            for (const diag of diagnostics) {
                const lineNum = Math.max(1, Math.min(doc.lines, Number(diag.line) || 1));
                const lineInfo = doc.line(lineNum);
                const colOffset = Math.max(0, (Number(diag.column) || 1) - 1);
                const from = Math.min(lineInfo.to, lineInfo.from + colOffset);
                const len = Math.max(1, Number(diag.length) || 1);
                const to = Math.min(lineInfo.to, Math.max(from + 1, from + len));
                cmDiags.push({
                    from,
                    to: Math.max(from, to),
                    severity: diag.severity === 'warning' ? 'warning' : 'error',
                    message: diag.message || 'Compiler error',
                });
            }
            view.dispatch(setDiagnostics(view.state, cmDiags));
        },
        setTheme(dark) {
            view.dispatch({
                effects: themeCompartment.reconfigure(buildThemeExtension(Boolean(dark))),
            });
        },
        goToLocation(line, column = 1) {
            const doc = view.state.doc;
            const lineNum = Math.max(1, Math.min(doc.lines, Number(line) || 1));
            const lineInfo = doc.line(lineNum);
            const colOffset = Math.max(0, (Number(column) || 1) - 1);
            const pos = Math.min(lineInfo.to, lineInfo.from + colOffset);
            view.dispatch({
                selection: { anchor: pos },
                effects: EditorView.scrollIntoView(pos, { y: 'center' }),
            });
            view.focus();
        },
        focus() {
            view.focus();
        },
        destroy() {
            view.destroy();
        },
    };

    return assertEditorAdapter(adapter);
}
