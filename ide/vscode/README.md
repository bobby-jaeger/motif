# Motif Language Support for VS Code

Language support and built-in MIDI playback for **Motif**, a concise, structured language for writing, organizing, and compiling music.

---

## Requirements & Getting Started

This extension pairs with the **Motif compiler** (`motif`):

1. Install the `motif` compiler (either download and extract a standalone `motif` archive from the Motif GitHub Releases page and add it to your `PATH`, or install from source via `pip install ./compiler`).
2. Install this extension in VS Code.
3. Open any `.mtf` file and click **`▶ Play`** above `main` (or any variable definition) to hear it right away in the **Motif Playback** panel, with no extra audio setup required.

---

## Features

### 1. Built-In Offline MIDI Playback
* **Motif Playback Panel**: Play an entire Motif file or any individual section directly inside VS Code's bottom panel using an offline Web Audio synthesizer (`spessasynth_lib`) bundled with the **GeneralUser GS** SoundFont.
* **Playback Controls**: Play/pause, restart, loop toggle, interactive progress scrubber, volume slider, and playback speed control.
* **Inline `▶ Play` Buttons**: Click **`▶ Play`** above any variable definition to play that section immediately, including unsaved edits.
* **Custom SoundFonts**: Point `motif.soundFontPath` to any local `.sf2` or `.sf3` file to switch SoundFonts on the fly, or use **Browse for SoundFont...** in Settings (**Select Motif SoundFont File...** in the Command Palette).

### 2. Editing, Navigation & Smart Autocomplete
* **Syntax Highlighting**: Dedicated TextMate grammar highlighting notes, scale degrees, durations, chords, rests, metadata, templates, pipelines, and comments.
* **Go to Definition**: `Ctrl+Click` (or `Cmd+Click`) on any local or imported variable/template name (`alias.name`) to jump straight to its definition, including the bundled standard libraries (`standard_chords.mtf`, `midi_drums.mtf`).
* **Context-Aware Autocomplete**:
  * Top-level `metadata` keyword and `metadata: { ... }` snippet, metadata keys (`key`, `scale`, `tempo`, `octave`, `duration`, `volume`, `part`), and key/scale value suggestions.
  * Standard library module imports (`import std.chords`, `import std.drums`) as well as local `.mtf` files and bundled library filenames inside `import "..."`.
  * General MIDI instruments and drum kits inside `instrument("...")` and drum-kit-only suggestions inside `drums("...")` with partial word matching (e.g., typing `"guit"` matches `"distortionguitar"`).
  * Tonic and scale suggestions inside scoped `key(...)` calls (including `tonic=` and `scale=` named options).
  * Built-in pipeline functions after `|` and inside `each(...)`, plus local definitions and imported symbols (`alias.name`) in musical expressions.
* **Hover Help & Pitch Resolution**: Hover over built-in functions to see signatures and examples, or hover over scale degrees (e.g., `1@3`, `4#`) to see the exact resolved note computed from the file's active `metadata: { key, scale, octave }` settings.
* **Signature Help**: Displays parameter signatures, highlights the active parameter for both positional and named (`name=value`) arguments, and previews default parameter values for templates.
* **Document Formatting**: Format `.mtf` files with clean, consistent spacing around `metadata: { ... }`, assignments, lists, durations, and pipelines.

### 3. Live Error Checking & Compiler Commands
* **Live Diagnostics**: Syntax errors, undefined variables, circular references, duplicate definitions, invalid metadata, and dimmed unused-variable warnings update as you type without needing to save first.
* **Play Commands**: Right-click inside an editor (or on a `.mtf` file in the Explorer) to run **Play Motif File** or **Play Motif Target** directly from the live buffer.
* **Save and Compile Commands**: Right-click to run **Save and Compile Motif File to MIDI** or **Save and Compile Motif Target to MIDI** (automatically saving any unsaved edits before compiling to disk).

---

## Configuration

| Setting | Default | Description |
|---|---|---|
| `motif.compilerPath` | `"motif"` | Path to the `motif` compiler executable (or Python interpreter). Leaving `"motif"` enables automatic discovery. |
| `motif.compilerArgs` | `[]` | Extra arguments passed before the input file (e.g., `["-m", "motif"]` when invoking Python directly). |
| `motif.soundFontPath` | `""` | Path to a custom `.sf2` / `.sf3` SoundFont file for playback (includes a **Browse for SoundFont...** link in Settings). Leave blank to use the bundled GeneralUser GS SoundFont. |
| `motif.enablePlayCodeLens` | `true` | Show inline `▶ Play` buttons above variable definitions. |
| `motif.debugPlayback` | `false` | Enable debug logging in the Playback webview console and the `Motif Playback Debug` output channel. |

### Compiler Auto-Discovery
When `motif.compilerPath` is left at `"motif"` (default) or `"python"`, the extension searches automatically in order:
1. A standalone `motif` / `motif.exe` binary in the workspace root.
2. Workspace Python virtual environments (`compiler/.venv`, `.venv`, `compiler/venv`, `venv`) for an installed `motif` CLI or `python -m motif`.
3. A globally installed `motif` executable on `PATH`.
4. Fallback `python -m motif` (for local source checkouts).

---

## License & Attributions

Released under the **MIT License**.

Built-in MIDI playback is powered by **SpessaSynth** (`spessasynth_lib`, Apache-2.0) and bundles the **GeneralUser GS** SoundFont by S. Christian Collins (see `assets/GeneralUser-GS-LICENSE.txt` in the packaged extension).
