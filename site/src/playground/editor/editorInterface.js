/**
 * Swappable editor adapter contract for the Motif web playground.
 *
 * Any editor implementation (CodeMirror 6, Monaco, etc.) should export:
 *   createMotifEditor(container, options) -> EditorAdapter
 *
 * Options:
 *   - initialValue: string
 *   - isDark: boolean
 *   - onChange: (value: string) => void
 *   - onRunShortcut: () => void
 *   - getAnalysis: () => { definitions?: Array, metadata?: Object, scales?: Object, pitch_offsets?: Object }
 *
 * Returned EditorAdapter methods:
 *   - getValue(): string
 *   - setValue(value: string): void
 *   - setDiagnostics(diagnostics: Array<{ severity, message, line, column, length }>): void
 *   - setTheme(isDark: boolean): void
 *   - goToLocation(line: number, column?: number): void
 *   - focus(): void
 *   - destroy(): void
 */
export function assertEditorAdapter(adapter) {
    const required = ['getValue', 'setValue', 'setDiagnostics', 'setTheme', 'goToLocation', 'focus', 'destroy'];
    for (const method of required) {
        if (typeof adapter?.[method] !== 'function') {
            throw new Error(`Editor adapter missing required method: ${method}`);
        }
    }
    return adapter;
}
