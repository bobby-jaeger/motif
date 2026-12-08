# VS Code Extension

The official **Motif Language Support** extension turns Visual Studio Code into an interactive Motif composition studio with built-in offline playback, live diagnostics, and context-aware editing tools.

![Motif VS Code extension demo showing inline Play button and built-in playback panel](/hello_motif.gif)

## Installation

1. Make sure the `motif` compiler is installed (see [Installation](/guide/installation)). As long as `motif` is on your `PATH` (or inside a workspace virtual environment), the extension discovers it automatically.
2. Install the **Motif Language Support** extension:
   - **[VS Code Marketplace](https://marketplace.visualstudio.com/items?itemName=bobby-jaeger.motif-vscode):** Open the Extensions view (`Ctrl+Shift+X` / `Cmd+Shift+X`), search for **Motif**, and click **Install** (or install directly from the Marketplace page).
   - **Manual Install (`.vsix`):** Download `motif-vscode-*.vsix` from [GitHub Releases](https://github.com/bobby-jaeger/motif/releases), open the Extensions view, click the `...` menu in the top-right corner, and choose **Install from VSIX...** (or run `code --install-extension motif-vscode-*.vsix`).

## Features

### Built-In Offline Playback

- **Motif Playback Panel:** Play an entire `.mtf` file or any individual section directly inside VS Code's bottom panel using an offline Web Audio synthesizer powered by `spessasynth_lib` and the bundled **GeneralUser GS** SoundFont (no external MIDI player or audio setup needed).
- **Inline `▶ Play` CodeLens:** Click **`▶ Play`** above any variable definition to play that section right away, even with unsaved edits in your buffer.
- **Transport Controls:** Play/pause, restart, loop toggle, interactive progress scrubber, playback speed slider, and volume control.
- **Custom SoundFonts:** Point `motif.soundFontPath` in VS Code settings to any local `.sf2` or `.sf3` file to change playback sounds, or click **Browse for SoundFont...** right in the setting description (also available via the **Select Motif SoundFont File...** command).

### Editing, Navigation & Smart Assistance

- **Syntax Highlighting:** Highlights pitches, scale degrees, durations, chords, rests, metadata blocks, templates, pipelines, and comments.
- **Go to Definition:** `Ctrl+Click` (or `Cmd+Click`) any local or imported variable or template name (`alias.name`), including bundled `std.chords` and `std.drums` definitions.
- **Context-Aware Autocomplete:**
  - Top-level `metadata` snippet, metadata keys, and valid key/scale values.
  - Standard library modules (`std.chords`, `std.drums`) and local `.mtf` file paths inside `import`.
  - General MIDI instruments and drum kits inside `instrument("...")`, and drum-kit-only suggestions inside `drums("...")` with partial word matching (for example, typing `"guit"` matches `"distortionguitar"`).
  - Tonic and scale suggestions inside `key(...)` (both positional and named `tonic=` / `scale=` arguments).
  - Built-in pipeline functions after `|` and inside `each(...)`, plus local definitions and imported symbols (`alias.name`) in musical expressions.
- **Hover Help & Pitch Resolution:** Hover over any built-in function for its signature and example, or hover over a scale degree (such as `1@3` or `4#`) to see its exact resolved note name based on the file's active `metadata`.
- **Signature Help:** Shows parameter names, highlights the active positional or `name=value` keyword parameter, and previews template default values.
- **Document Formatting:** Format `.mtf` files with clean spacing around `metadata: { ... }`, assignments, lists, durations, and pipelines.

### Live Diagnostics & Commands

- **Live Error & Warning Checking:** Syntax errors, undefined references, circular definitions, invalid metadata, and unused-definition warnings appear as you type without saving first.
- **Context Menu Commands** (right-click in a `.mtf` editor or Explorer):
  - **Play Motif Target** / **Play Motif File** (compiles from your live unsaved buffer)
  - **Save and Compile Motif Target to MIDI** / **Save and Compile Motif File to MIDI** (saves the file and writes `.mid` output to disk)

## Extension Settings

| Setting | Default | Description |
|---|---|---|
| `motif.compilerPath` | `"motif"` | Path to the `motif` executable (or Python interpreter). Keeping `"motif"` enables automatic discovery. |
| `motif.compilerArgs` | `[]` | Extra arguments passed before the input file (e.g. `["-m", "motif"]` if invoking Python directly). |
| `motif.soundFontPath` | `""` | Path to a custom `.sf2` / `.sf3` SoundFont file for playback (includes a **Browse for SoundFont...** link in Settings). Leave blank to use the bundled GeneralUser GS SoundFont. |
| `motif.enablePlayCodeLens` | `true` | Show inline `▶ Play` buttons above variable definitions. |
| `motif.debugPlayback` | `false` | Enable debug logging in the Playback panel and `Motif Playback Debug` output channel. |

### Compiler Auto-Discovery Order

When `motif.compilerPath` is `"motif"` (the default) or `"python"`, the extension searches in this order:
1. A standalone `motif` / `motif.exe` in the workspace root.
2. Workspace Python virtual environments (`compiler/.venv`, `.venv`, `compiler/venv`, `venv`) for an installed `motif` CLI or `python -m motif`.
3. A globally installed `motif` executable on `PATH`.
4. Fallback `python -m motif` (for local source checkouts).
