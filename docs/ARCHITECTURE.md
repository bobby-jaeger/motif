# Motif Architecture

This document describes the current technical architecture of the Motif monorepo (`v0.8.0`), covering the Python compiler pipeline, the backend-agnostic Intermediate Representation (IR), CLI tooling endpoints, and the VS Code extension with integrated MIDI playback.

---

## 1. Compiler Pipeline (`compiler/src/motif/`)

```mermaid
flowchart LR
    Src[".mtf Source File(s)"] --> Parser["Lark LALR Lexer & Parser\n(parser.py)"]
    Parser --> Trans["MotifASTTransformer\n(AST Construction + Line/Col Metadata)"]
    Trans --> AST["AST Dataclasses\n(ast.py)"]
    AST -->|--dump-ast| AstJson["JSON AST"]
    AST -->|--analyze| AnalyzeJson["IDE Analysis JSON\n(defs, imports, metadata, SCALES)"]
    AST --> Loader["Front-End Loader & Importer\n(importer.py: load_program)"]
    Loader --> Eval["Semantic Evaluator & Builtins\n(evaluator.py, templates.py, builtins.py)"]
    Eval -->|--check --json| DiagJson["Diagnostics JSON\n(check_program: Errors + Warnings)"]
    Eval --> IR["Backend-Agnostic IR:\nMusicalStructure\n(ir.py: Exact Fraction Events)"]
    IR --> Base["BaseBackend Interface\n(ir.py)"]
    Base --> Midi["MidiBackend\n(backends/midi.py)"]
    Base --> Text["TextBackend\n(backends/text.py)"]
    Base -.-> Future["Future Backends\n(LilyPond, MusicXML, Audio...)"]
    Midi --> MidOut[".mid File or Binary Stdout (-o -)"]
    Text --> TxtOut[".txt Table or Stdout (-o -)"]
```

### Key Compiler Modules

| Module | Responsibility |
|---|---|
| `compiler/src/motif/ast.py` | `ASTNode` base (with `line`, `column`, `filepath`, `to_dict()`) and 18 AST dataclass types (`ProgramNode`, `ImportNode`, `DefinitionNode`, `TemplateDefinitionNode`, `PipelineNode`, `EventNode`, `SequenceNode`, `SuperpositionNode`, `ChordNode`, `NoteEventNode`, `RestEventNode`, `RelativeRestNode`, `MetadataNode`, `VariableRefNode`, `VariableEventNode`, `FunctionCallNode`, `ArgNode`, `LiteralNode`, `DurationExprNode`). |
| `compiler/src/motif/parser.py` | Lark LALR grammar (`MOTIF_GRAMMAR`), `MotifFraction` (preserves unreduced `orig_num`/`orig_den` for scale-degree/duration shorthand), `MotifASTTransformer` (AST construction and source location propagation), and `parse_motif()`. |
| `compiler/src/motif/errors.py` | `MotifCompilerError` structured diagnostic exception (source `filepath`, `line`, `column`, `length`, `severity`), `format_parse_error()`, and `describe_ast_node()`. |
| `compiler/src/motif/ir.py` | Backend-agnostic IR classes (`MusicalEvent`, `NoteEvent`, `TempoEvent`, `SustainEvent`, `DynamicEvent`, `KeyChangeEvent`, `FermataEvent`, `MusicalStructure`) and `BaseBackend` interface. |
| `compiler/src/motif/theory.py` | Music theory constants (`SCALES`, `PITCH_OFFSETS`, `DYNAMIC_MARKINGS`, `PITCH_PATTERN`, `GM_INSTRUMENTS`) and pitch, scale-degree, dynamic, part, and instrument normalization helpers. |
| `compiler/src/motif/state.py` | Scoped evaluation context (`State`) and top-level metadata application (`apply_metadata`). |
| `compiler/src/motif/expressions.py` | Scalar duration and repeat count evaluators (`evaluate_duration`, `evaluate_repeat`). |
| `compiler/src/motif/templates.py` | Template parameter validation, AST copying & substitution, duration attachment, call-site octave freezing (`resolve_argument_octaves_in_list`), and template call expansion. |
| `compiler/src/motif/builtins.py` | Argument coercion (`coerce_arg_to_val`), per-function transform handlers (`BUILTIN_HANDLERS`), and pure pipeline dispatch (`apply_function`). |
| `compiler/src/motif/evaluator.py` | Core AST evaluation dispatch (`evaluate_node`, `evaluate_variable`) and staged AST expansion for `each()` pipelines (`evaluate_each_pipeline`). |
| `compiler/src/motif/importer.py` | Shared front-end program loader (`load_program`), top-level metadata validation (`validate_metadata_blocks`), module path resolution (`resolve_import_path`), namespace prefixing, and `evaluate_import`. |
| `compiler/src/motif/compiler.py` | High-level compiler facade orchestrating `compile_program()`, `check_program()`, and `collect_references()`, plus backward-compatible re-exports of core compiler/IR/theory symbols. |
| `compiler/src/motif/backends/midi.py` | `MidiBackend` (`mido`-based `.mid` writer) using `GM_INSTRUMENTS` from `motif.theory`, key signature normalization (`to_midi_key`), dynamic part-to-channel routing, `DynamicCluster` binary-searched CC11 curves, and `write_midi_file()`. |
| `compiler/src/motif/backends/text.py` | `TextBackend` formatting all IR events into a fixed-width text table (beats as float + exact fraction, part, type, details) to file or stdout (`-`). |
| `compiler/src/motif/cli.py` & `__main__.py` | Thin CLI entrypoint (`motif` console script and `python -m motif`) delegating compilation and checking to `compile_program()` and `check_program()`. Handles `-c/--check --json`, `--analyze`, `--dump-ast`, `--dump-stdlib <dir>`, and binary MIDI stdout streaming (`-f midi -o -`). |
| `compiler/src/motif/stdlib/` | Bundled `.mtf` standard libraries: `standard_chords.mtf` and `midi_drums.mtf`. Included as package data in `pyproject.toml` and bundled into `stdlib/` in PyInstaller release binaries. |

---

## 2. Backend-Agnostic IR Contract

Core semantic evaluation has **zero imports of `mido` or any backend**. Evaluating a target definition returns `(MusicalStructure, State)`.

### IR Event Classes

All `start_time` and `duration` fields are exact `fractions.Fraction` values in **beats** (quarter note = `1`, whole note = `4`):

- `NoteEvent(start_time, pitch, duration, volume=80, part=0, instrument=None)`: `pitch` is clamped to MIDI semitone range `[0, 127]`.
- `TempoEvent(start_time, bpm=120.0)`
- `SustainEvent(start_time, duration, part=0)`
- `DynamicEvent(start_time, volume, part=0, end_volume=None, duration=0)`: models both point dynamics and continuous dynamic sweep spans (`volume` → `end_volume` over `duration`)
- `KeyChangeEvent(start_time, key, scale)`
- `FermataEvent(start_time, duration)`

### Deduplication & Event Ordering

On construction, `MusicalStructure` deduplicates and sorts its `events`:
- `NoteEvent` duplicates sharing `(start_time, pitch, part)` merge via `max(duration)`, `max(volume)`, and first non-`None` `instrument`.
- `TempoEvent`, `SustainEvent`, `DynamicEvent`, `KeyChangeEvent`, and `FermataEvent` entries deduplicate by timestamp/key.
- Events sort by `(start_time, priority)` where `0` = `KeyChange`/`Tempo`/`Fermata`/`Dynamic`, `1` = `Sustain`, `2` = `Note`, `3` = other.

### Backend Interface

New backends subclass `BaseBackend` and implement:
```python
def compile(self, struct: MusicalStructure, filepath: str, **kwargs): ...
```
and register under `--format` in `cli.py`.

#### `MidiBackend` Specifics
- `PPQ = 480` ticks per beat (`MidiFile(type=1, ticks_per_beat=PPQ)`).
- Emits SMF Type 1 multi-track MIDI: Track 0 carries global `set_tempo` and `key_signature` meta messages, followed by one named `MidiTrack` (`track_name`) per distinct part.
- Named string parts dynamically map to MIDI channels `0`–`15`, reserving **channel `9`** exclusively for `"drums"`, `"drum"`, and `"percussion"` (skipping channel `9` when auto-assigning other parts), pre-claiming explicit integer part indices to avoid collisions, and raising `ValueError` if a song exceeds 15 non-drum parts.
- Program changes are deduplicated per channel via `last_program_per_channel`.
- Dynamic sweep spans (`DynamicEvent` with `duration > 0`) partition overlapping note and sustain spans into `DynamicCluster` intervals, emitting normalized per-cluster CC11 expression curves that peak at `127` to preserve natural note velocities without releasing-tail gain spikes.
- `CC64=0` lifts are ordered before any CC11 reset, and `CC11=127` resets are deferred to the next non-sweep `note_on` onset (omitting trailing resets after the final note).
- Emits `control_change` (CC64 sustain, CC11 expression), `program_change`, `note_on`, and `note_off` on each part's track.
- Intentionally ignores `FermataEvent` (durations are already stretched during evaluation).

---

## 3. CLI Tooling & IDE Integration Contract

The VS Code extension (and any future IDE/LSP integration) communicates with the compiler via CLI subprocesses:

| Command | Purpose | Output Format |
|---|---|---|
| `motif [<file> \| - [--filepath <file>]] -c --json` | Syntax, semantic, and unused-variable diagnostics (supports live unsaved buffers via stdin) | JSON array of `{severity, message, filepath, line, column, length}` (exit `0` if empty, `1` if errors/warnings) |
| `motif [<file> \| - [--filepath <file>]] --analyze` | Structural metadata for CodeLenses, hover, signature help, imports | JSON object `{definitions, imports, metadata, scales, pitch_offsets}` |
| `motif [<file> \| -] --dump-ast` | Debugging / AST inspection | JSON serialized `ProgramNode` |
| `motif --dump-stdlib <dir>` | Extract bundled `.mtf` stdlib files for Go-to-Definition | Copies `standard_chords.mtf` and `midi_drums.mtf` into `<dir>` |
| `motif [<file> \| - [--filepath <file>]] [-t <target>] -f midi -o -` | Fully in-memory playback streaming (`stdin` → `io.BytesIO` → `stdout`) | Raw Standard MIDI bytes written to binary stdout |

---

## 4. VS Code Extension Architecture (`ide/vscode/`)

```mermaid
flowchart TD
    Editor["VS Code Editor (.mtf)"]
    Editor -->|TextMate Grammar| Syntax["syntaxes/motif.tmLanguage.json"]
    Editor -->|300ms Debounce / Save / Open| Subproc["Compiler Subprocess\n(getCompilerCommand auto-discovery)"]
    Subproc -->|"-c --json"| Diags["DiagnosticCollection\n(Errors + Unnecessary Warnings)"]
    Subproc -->|"--analyze"| Cache["analysisCache Map\n(defs, imports, metadata, SCALES)"]
    Cache --> CodeLens["MotifCodeLensProvider\n(▶ Play + EventEmitter)"]
    Cache --> Hover["MotifHoverProvider\n(Builtins + Live Scale Degree Pitch)"]
    Cache --> SigHelp["MotifSignatureHelpProvider\n(Builtins + Local/Imported Templates)"]
    Editor -->|In-Memory Buffer| LocalNav["MotifDefinitionProvider & MotifCompletionItemProvider\n(Local scan + monorepo/globalStorage stdlib fallback)"]
    Editor -->|Format Document| Formatter["MotifFormattingEditProvider"]
    CodeLens -->|motif.playTarget| PlayFlow["runPlayback()\nmotif -f midi -o - (Buffer)"]
    PlayFlow -->|postMessage midiBytes| Webview["MotifPlaybackProvider Webview\n(player.html + esbuild player_bundle.js)"]
    Webview --> Audio["spessasynth_lib\nWorkletSynthesizer (Blob URL) + Sequencer\n+ GeneralUser-GS.sf2"]
```

### Extension Components

- **`ide/vscode/extension.js`**: Thin extension entrypoint and backward-compatible facade handling `activate()`/`deactivate()`, singleton `OutputChannel` lifecycle (`Motif Compiler`, `Motif Playback Debug`), debounced diagnostics/analysis listeners, provider registration, and re-exports.

| Module | Responsibility |
|---|---|
| `ide/vscode/src/state.js` | Shared `analysisCache` map and `globalStoragePath` getter/setter. |
| `ide/vscode/src/metadata.js` | Built-in documentation (`BUILTIN_DOCS`), completion metadata (`BUILTIN_COMPLETIONS`, `KEY_NAMES`, `SCALE_NAMES`, `GM_INSTRUMENTS`), fallback theory tables, and `resolveScaleDegree()`. |
| `ide/vscode/src/imports.js` | Import file path resolution (`resolveImportPath`, including workspace, monorepo stdlib, compiler dir, PATH, and global storage), alias lookup (`findImportFileForAlias`, `getDocumentImports`), and local definition text scanning (`findDefinitionsInText`). |
| `ide/vscode/src/compiler.js` | Compiler auto-discovery (`getCompilerCommand`), bundled stdlib extraction (`extractStdlib`), and live-buffer `-` (stdin) subprocess runners for `--analyze` (`updateAnalysisCache`) and `-c --json` (`updateDiagnostics`). |
| `ide/vscode/src/playback.js` | `MotifPlaybackProvider` WebviewViewProvider (SoundFont URI resolution, HTML loading, AudioWorklet init/config sync, listener disposal) and `runPlayback()` live-buffer `-` (stdin) → MIDI stdout streaming helper. |
| `ide/vscode/src/commands.js` | Command registration (`motif.compileTarget` / "Save and Compile Motif Target to MIDI", `motif.compileFile` / "Save and Compile Motif File to MIDI", `motif.playTarget`, `motif.playFile`, `motif.selectSoundFont` / "Select Motif SoundFont File..."), save-before-compile guard, target extraction, and shared compiler spawn helper reusing singleton output channels. |
| `ide/vscode/src/providers/` | Focused VS Code language providers: `definition.js` (`MotifDefinitionProvider`), `completion.js` (`MotifCompletionItemProvider`), `hover.js` (`MotifHoverProvider`), `signatureHelp.js` (`MotifSignatureHelpProvider`), `formatting.js` (`MotifFormattingEditProvider`), and `codeLens.js` (`MotifCodeLensProvider`). |

- **Compiler Auto-Discovery (`getCompilerCommand`)**: When `motif.compilerPath` is `"motif"` (default) or `"python"`, checks in order:
  1. `<wsRoot>/motif[.exe]`
  2. Monorepo/workspace virtual environments (`compiler/.venv`, `.venv`, `compiler/venv`, `venv`) for an installed `motif[.exe]`
  3. Those same venvs with `python -m motif` (if `compiler/src/motif` exists) or legacy `compile_motif.py`
  4. Global `motif` on `PATH`
  5. Fallback `python -m motif` (monorepo) or `python compile_motif.py`
- **Playback Webview (`src/webview/player.js`, `src/webview/player.html`, `build_webview.js`)**:
  - `npm run build` runs `esbuild` to bundle `src/webview/player.js` into gitignored `assets/player_bundle.js` (IIFE, ES2020) and copies `spessasynth_processor.min.js` from `node_modules` into `assets/`.
  - Registers the AudioWorklet via `fetch` → `Blob` → `URL.createObjectURL` to satisfy VS Code Webview CSP/origin rules.
  - Lazy-loads `GeneralUser-GS.sf2` once `AudioContext.state === 'running'` (deferring to first user click if Chromium suspends autoplay) and queues incoming MIDI bytes in `pendingMidi` until ready.
  - `assets/GeneralUser-GS.sf2` (~32 MB) is gitignored and fetched via `npm run fetch-soundfont` (`scripts/fetch_soundfont.js`) for local dev or `.vsix` release packaging.
- **Test Harness (`ide/vscode/test_extension.js`)**: Standalone Node mock harness (`npm test`) exercising all 7 providers, live compiler-backed diagnostics, and extension activation / singleton output channel reuse without launching a full VS Code host.
- **Shared IDE Scaffolding (`ide/shared/`)**: Reserved for future editor-agnostic assets (canonical TextMate/Tree-sitter grammars, shared builtin/scale metadata schemas, and future LSP server).

---

## 5. Build, CI & Release Pipeline (`.github/workflows/`)

- **`tests.yml`**: Runs compiler unit tests + CLI smoke tests and VS Code webview build + extension mock tests on `ubuntu-latest` and `windows-latest`.
- **`lint.yml`**: Runs `ruff check compiler` (Python) and `node --check` + JSON validation on `ide/vscode/`.
- **`release.yml`**: Triggered on `v*` tag push or manual `workflow_dispatch`. Builds standalone PyInstaller binaries packaged inside platform archives (`motif-linux-x64.tar.gz`, `motif-macos-arm64.tar.gz`, `motif-windows-x64.zip` containing `motif` / `motif.exe` with `stdlib/` embedded), fetches `GeneralUser-GS.sf2` and packages the VS Code `.vsix` via `@vscode/vsce`, generates `SHA256SUMS.txt`, publishes a GitHub Release when a tag is present, and optionally publishes non-prerelease `.vsix` builds to the VS Code Marketplace when the `VSCE_PAT` secret is configured.
- **`pages.yml`**: Triggered on pushes to `main` touching site/compiler/docs/grammar assets or `workflow_dispatch`. Runs `site/scripts/prepare_assets.mjs`, builds the VitePress static site (`site/docs/.vitepress/dist/`), and deploys to GitHub Pages.

---

## 6. User Documentation Site & Browser Live Playground (`site/`)

The `site/` workspace builds a static VitePress documentation site and 100% client-side live playground hosted on GitHub Pages (`/motif/`):

- **Shared Language Metadata & Grammar:**
  - `ide/vscode/src/language_data.json` holds the canonical built-in docs, completions, metadata keys, default scales/pitch offsets, GM instruments/drum kits, and stdlib modules shared by both `ide/vscode/src/metadata.js` and the browser editor (`site/src/playground/editor/motifLanguage.js`).
  - `site/docs/.vitepress/config.mjs` loads `ide/vscode/syntaxes/motif.tmLanguage.json` directly into Shiki so fenced `motif` code blocks in docs match VS Code highlighting.
- **Asset Staging (`site/scripts/prepare_assets.mjs`):**
  - Builds pure-Python `none-any.whl` wheels (`motif_compiler`, `lark`, `mido`, `packaging`) into gitignored `site/docs/public/wheels/` alongside `manifest.json`.
  - Copies `assets/motif_icon.png`, `assets/hello_motif.gif`, and `spessasynth_processor.min.js`, and fetches/SHA-256-verifies `GeneralUser-GS.sf2` (~31 MB) and `TimGM6mb.sf2` (~5.7 MB) into gitignored `site/docs/public/soundfonts/`.
- **Client-Side Execution & Playback (`site/src/playground/`):**
  - `pyodideWorker.js` + `compilerClient.js` run the real `motif` compiler wheel in a Pyodide Web Worker (`playground_check` for live diagnostics/metadata and `playground_compile` for in-memory MIDI bytes + `TextBackend` output).
  - `editor/codemirrorAdapter.js` wraps CodeMirror 6 behind a thin swappable `editorInterface.js` contract with live lint squiggles, completions, and scale-degree hover resolution.
  - `audioEngine.js` wraps `spessasynth_lib` AudioWorklet synthesis with consent-first SoundFont selection (`GeneralUser GS`, `TimGM6mb`, or local `.sf2`/`.sf3` file picker) and Browser Cache API caching.
  - `share.js` encodes/decodes `#code=...` URL hashes for shareable snippets and `"Try in Playground →"` doc links (`TryInPlayground.vue`).
