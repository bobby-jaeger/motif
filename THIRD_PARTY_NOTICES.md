# Third-Party Notices & Attributions

Motif builds upon and/or bundles the following open-source projects and assets. Each component remains subject to its respective license terms.

---

## GeneralUser GS SoundFont

- **Author:** S. Christian Collins
- **Project:** https://github.com/mrbumpy409/GeneralUser-GS
- **Website:** https://schristiancollins.com/generaluser.php
- **License:** GeneralUser GS License v2.0 (see `documentation/LICENSE.txt` in the upstream repository)
- **Usage:** Used as the default General MIDI SoundFont for out-of-the-box playback in the packaged Motif VS Code extension and offered as the high-quality SoundFont option in the web playground. The `.sf2` binary and upstream `LICENSE.txt` (`assets/GeneralUser-GS-LICENSE.txt`) are not checked into this repository; both are downloaded from a pinned upstream commit during extension packaging (`ide/vscode/scripts/fetch_soundfont.js`) and documentation site builds (`site/scripts/prepare_assets.mjs`).
- **Note:** GeneralUser GS is free for music creation and software redistribution. Per the author's license notice, while none of the samples originate from commercial SoundFont packages or sample CDs, exact provenance of all historical samples cannot be guaranteed. Users may configure their own SoundFont via the `motif.soundFontPath` setting.

---

## SpessaSynth (`spessasynth_lib`)

- **Author:** spessasus
- **Project:** https://github.com/spessasus/spessasynth_lib
- **License:** Apache License 2.0
- **Usage:** Provides the Web Audio / AudioWorklet SoundFont2 synthesizer and MIDI sequencer powering the Motif VS Code Playback panel and the browser live playground.

---

## TimGM6mb SoundFont

- **Author:** Tim Brechbill
- **Source:** https://github.com/craffel/pretty-midi/blob/c58acefd146c2c6f33c4436d2d66859032bf3956/pretty_midi/TimGM6mb.sf2
- **License:** GNU General Public License v2.0 or later (GPL-2.0-or-later)
- **Usage:** Offered as an optional lightweight (~5.7 MB) General MIDI SoundFont choice in the browser live playground, downloaded from a pinned upstream commit during site builds (`site/scripts/prepare_assets.mjs`) and never checked into this repository.

---

## Pyodide

- **Project:** https://github.com/pyodide/pyodide
- **License:** Mozilla Public License 2.0 (MPL-2.0)
- **Usage:** WebAssembly CPython runtime loaded in a Web Worker to run the pure-Python `motif` compiler client-side in the browser playground.

---

## VitePress

- **Project:** https://github.com/vuejs/vitepress
- **License:** MIT License
- **Usage:** Static documentation site generator powering the hosted user documentation and playground shell (`site/`).

---

## CodeMirror 6

- **Project:** https://github.com/codemirror/dev
- **License:** MIT License
- **Usage:** Browser code editor component powering syntax highlighting, diagnostics, autocomplete, and hover tooltips in the live playground.

---

## Lark (`lark`)

- **Project:** https://github.com/lark-parser/lark
- **License:** MIT License
- **Usage:** Provides the LALR lexer and parser engine for the Motif language compiler.

---

## Mido (`mido`)

- **Project:** https://github.com/mido/mido
- **License:** MIT License
- **Usage:** Used by the Motif MIDI backend (`motif.backends.midi`) to construct and serialize Standard MIDI (`.mid`) files.

---

## esbuild (`esbuild`)

- **Project:** https://github.com/evanw/esbuild
- **License:** MIT License
- **Usage:** Development build tool used to bundle the VS Code Playback webview client (`ide/vscode/build_webview.js`).

---

## PyInstaller (`pyinstaller`)

- **Project:** https://github.com/pyinstaller/pyinstaller
- **License:** GPL-2.0-or-later with Bootloader Exception
- **Usage:** Release build tool used in GitHub Actions to package standalone `motif` compiler executables for Windows, macOS, and Linux.
