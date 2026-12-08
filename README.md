# Motif

**Motif** is a concise, structured language for writing, organizing, and compiling music.

Motif separates *musical ideas* (pitches, durations, chords, parts, tempos, and dynamics) from *playback or engraving details*. Songs are written as clean, reusable building blocks that compile to multi-track Standard MIDI files (`.mid`) or human-readable text summaries, and the language is designed to support future sheet-music formats like LilyPond and MusicXML.

> **Try Motif in your browser:** Launch the [**Live Interactive Playground**](https://bobby-jaeger.github.io/motif/playground) or browse the [**Full User Documentation**](https://bobby-jaeger.github.io/motif/).

```motif
metadata: {
  key: "C",
  scale: "major",
  tempo: 100
}

import std.chords

melody = [ E5/4, G, F, D, E/2, C/2 ]
  | part("melody") | instrument("acousticgrandpiano")

backing = [ chords.I/2, chords.V/2, chords.vi/2, chords.I/2 ]
  | each(arpeggiate)
  | shift_octave(-1)
  | part("backing") | instrument("harp") | volume("mp")

main = { melody, backing }
```

---

## Quick Start

### 1. Install the Compiler

**Option A: Standalone Download (Fastest, no Python required)**
1. Download and extract the latest `motif` archive for Windows, macOS, or Linux from the [**Releases**](https://github.com/bobby-jaeger/motif/releases) page.
2. Add it to your system `PATH` (or place it in the folder with your songs).
3. Check that it works and compile a bundled example:
   ```bash
   motif --version
   motif examples/01_happy_birthday.mtf
   ```
   This compiles `examples/01_happy_birthday.mtf` into `examples/01_happy_birthday.mid`.

**Option B: Install from Source (Python 3.11+)**
```bash
git clone https://github.com/bobby-jaeger/motif.git
cd motif
pip install ./compiler
motif --version
```

#### Common CLI Commands
```bash
motif song.mtf                     # Compile `main` (or the last variable) to song.mid
motif song.mtf -t chorus           # Compile a specific variable `chorus` to song.mid
motif song.mtf -o out.mid          # Save the output to a custom file path
motif song.mtf --check             # Check a file for errors without writing output
motif song.mtf -f text -o -        # Print the resolved notes and events as text
motif --help                       # Show all available options
```

### 2. Set Up the VS Code Extension (Recommended)

The official VS Code extension turns VS Code into an interactive Motif studio with **built-in offline MIDI playback** (no extra setup needed; the GeneralUser GS SoundFont is included), inline **`▶ Play`** buttons above every section, live error checking as you type, smart autocomplete, and more.

<p align="center">
  <img src="assets/hello_motif.gif" alt="Motif VS Code extension demo showing inline Play button and MIDI playback panel" width="750">
</p>

1. Install [Visual Studio Code](https://code.visualstudio.com/) if you don't already have it.
2. Install the **Motif Language Support** extension:
   - **Option A: [VS Code Marketplace](https://marketplace.visualstudio.com/items?itemName=bobby-jaeger.motif-vscode):** Open the **Extensions** view (`Ctrl+Shift+X` / `Cmd+Shift+X`), search for **Motif**, and click **Install** (or install directly from the Marketplace link).
   - **Option B: Manual Install (`.vsix`):** Download the latest `motif-vscode-*.vsix` package from the [**Releases**](https://github.com/bobby-jaeger/motif/releases) page, open the **Extensions** view, click the `...` menu in the top-right corner, and choose **Install from VSIX...** (or run `code --install-extension motif-vscode-*.vsix` in a terminal).
3. Open any `.mtf` file (try [`examples/01_happy_birthday.mtf`](examples/01_happy_birthday.mtf)) and click **`▶ Play`** above `main` to hear it immediately in the Motif Playback panel.

> **Tip:** As long as `motif` is on your `PATH` (or in your project folder / virtual environment), the extension finds it automatically. Otherwise, point `motif.compilerPath` to it in VS Code settings. See [`ide/vscode/README.md`](ide/vscode/README.md) for all extension settings.

---

## Bundled Examples

The [`examples/`](examples/) folder contains four heavily commented compositions arranged as a progressive tour of the language:

| Example | Highlights |
|---|---|
| [`01_happy_birthday.mtf`](examples/01_happy_birthday.mtf) | Self-contained starter: `metadata`, scale degrees, duration/octave inheritance, simple templates, `fermata()` |
| [`02_ode_to_joy.mtf`](examples/02_ode_to_joy.mtf) | Absolute pitches, A-A'-B-A' phrase reuse, reusable instrument templates, standard drum library, `crescendo()` + `ritardando()` |
| [`03_korobeiniki.mtf`](examples/03_korobeiniki.mtf) | Modern synth arrangement: standard chord library, `each()`, default and named template options, scale degree accidentals, relative rests, mid-song `key()` changes |
| [`04_canon_in_d.mtf`](examples/04_canon_in_d.mtf) | Full 16-round Pachelbel's Canon: harp textures built with chained `each()` transforms, custom `trill()` ornament, overlapping canon voices, multi-part arrangement |

---

## Basic Language Reference

This section covers the core building blocks of Motif. For the complete user guide and specification, see the [**User Documentation**](https://bobby-jaeger.github.io/motif/language/file-structure) and [`docs/LANGUAGE_SPEC.md`](docs/LANGUAGE_SPEC.md).

### 1. Fundamental Elements

#### Metadata
An optional `metadata: { ... }` block at the top of a file sets the starting musical options (`key`, `scale`, `tempo`, `octave`, `duration`, `volume`, `part`) along with optional song info like `title` and `composer`:
```motif
metadata: {
  title: "My Piece",
  key: "G",
  scale: "major",
  tempo: 120
}
```
If omitted, Motif defaults to key `"C"`, scale `"major"`, `120` BPM, octave `4`, quarter-note duration (`1/4`), and medium volume (`"mf"`).

#### Pitches
Pitches in Motif can be written in two ways:
* **Absolute Pitches**: A note letter (`A`–`G`), an optional accidental (`#` or `b`), and an optional octave (e.g., `C4`, `F#3`, `Bb5`). If the octave is omitted, it is inherited from the previous note.
* **Scale Degrees**: Numbers starting at `1` (`1`–`7`, with `8`, `9`, ... continuing into higher octaves) that automatically follow the active `key` and `scale`. For example, in G major, `1` is `G4` and `3` is `B4`. Scale degrees also support `#`/`b` accidentals and explicit `@octave` overrides (e.g., `4#`, `7b`, `5@3`, `1@5`). Changing `key` or `scale` in `metadata` (or mid-song with `key()`) automatically transposes or re-modes every scale degree.

#### Durations
In order to know how long a note should play, its duration needs to be specified. Durations in Motif are exact fractions of a whole note, written with a colon followed by a fraction (e.g., `:1/4` for a quarter note, `:1/8` for an eighth note, `:2/1` for two whole notes). Because Motif tracks durations as exact fractions rather than rounded decimals, non-standard subdivisions like `:1/3`, `:1/7`, or `:5/13` work just fine as durations and stay perfectly in sync.

Pitches and durations are attached directly: `C4:1/2` is C4 played for a half note, and `G#5:3/8` is G#5 played for three eighth notes.

* **Shorthand for `1/N` durations**: When the numerator is `1`, a shorthand form can be used which omits the colon and numerator, leaving just `/` and the denominator. For example, `A3/4` is equivalent to `A3:1/4`. *(Notice the difference between `A3/4` (A in octave 3 for a quarter note) and `A:3/4` (A in the inherited octave for three quarter notes).)*
* **Dotted durations**: Appending one or more `.` characters extends a duration just like standard musical notation (one dot multiplies by `3/2`, two dots by `7/4`, etc.). For example, `D4/2.` is a dotted half note, equivalent to `D4:3/4`.
* **Duration inheritance**: When a duration is omitted, it carries over from the preceding note, chord, or rest.

#### Rests
Rests represent timed silence and are written with a tilde `~` followed by an optional duration (e.g., `~/2` for a half rest, `~:3/4` for three beats of rest, or bare `~` to inherit the active duration).

#### Sequences
Sequences (`[...]`) are musical structures in which elements play one after another in order. Octave and duration choices carry forward from left to right:
```motif
// Explicit form
melody_explicit = [ C4:1/4, D4:1/8, E4:1/8, ~:1/2, G4:1/4 ]

// Equivalent concise form using shorthand and inheritance
melody = [ C4/4, D/8, E, ~/2, G/4 ]
```

#### Superpositions
Superpositions (`{...}`) are musical structures in which multiple elements play in parallel, all starting at the same time. Each element keeps its own octave and duration settings so parallel elements never interfere with one another:
```motif
// Play a melody line and a bass line simultaneously
main = {
  [ C4/4, D, E, F, G, F, E, D, C/1 ],  // melody
  [ C3/2, G2, F, G, C3/1 ]             // bass
}
```

#### Chords
Chords (`<...>`) are a concise way to write simultaneous notes that share a single duration (e.g., `<C4, E, G>/2` or `<1, 3, 5>/4`). Explicit octaves carry left-to-right inside the chord, so `<C3, E, G>` voices all three notes in octave 3.

---

### 2. Building & Transforming Music

#### Variables
Variables give names to musical structures, from short motifs up to full verses and choruses, so they can be reused throughout a song:
```motif
phrase_a = [ C4/4, E, G, C5 ]
phrase_b = [ E5/4, D, C, G4 ]
ending   = [ F4/4, E, D, C/2 ]

main = [ phrase_a, phrase_b, phrase_a, ending ]
```
Each variable name can only be defined once in a file. When compiling, Motif targets `main` by default (or the last variable in the file if there is no `main`), which can be overridden with `-t <name>`.

#### Repetitions
Any note, chord, or phrase can be repeated with `*` followed by a whole number (or a parenthesized whole-number expression):
```motif
bass_riff    = [ E2/4., E/8, G/8., E, D/8, C/2, B1 ]
bass_intro   = bass_riff * 2
bass_verse_1 = bass_riff * 10
```

#### Relative Rests
A relative rest (`~/<var>`) inserts silence matching the exact length of another variable, making staggered entrances effortless without counting beats by hand:
```motif
intro = [ C5/8, D, E, F, G, F, E, D, C/1 ]

// Wait for the exact length of `intro`, then enter on bass
bass = [ ~/intro, F3:2/3, G/3, A:2/3, B/3 ]
```
Relative rests allow multi-part music to be organized horizontally (part-by-part) or vertically (section-by-section) interchangeably. For instance, these two arrangements sound identical:
```motif
foo = [ C4/2, D ]
bar = [ E4/2, F ]
baz = [ C3/2, G2 ]

song_1 =  [ foo, { bar,
                   baz }]

song_2 = {[ foo,   bar ],
          [ ~/foo, baz ]}
```

#### Templates
Templates are reusable musical recipes that take inputs, such as pitches, chords, phrases, durations, or repeat counts, and build musical structures from them. Inputs can have **default values** (`param=default`), can be passed by name (`name=value`), and support basic math inside parentheses `(...)` for durations and repeat counts:
```motif
// A reusable 3/4 waltz measure
waltz(bass, chord) = [ bass/4, chord, chord ]

// A reusable trill template with sensible defaults and duration math
trill(pitch, duration, subdivisions=8, steps=2) = [
  pitch:(duration / (subdivisions * 2)),
  pitch:(duration / (subdivisions * 2)) | transpose(steps)
] * subdivisions

main = [
  waltz(C3, <C4, E, G>),
  trill(D5, 1/4.),                               // uses defaults (8x, +2 semitones)
  trill(C#5, 1/4., subdivisions=6, steps=1)      // half-step trill with named options
]
```
*(Note: single uppercase letters `A`–`G` and pitch literals like `C4` or `Bb` are reserved for note names and cannot be used as variable, template, template parameter, or import alias names.)*

#### Standard Libraries & Imports
Motif includes two built-in libraries that can be used in any file with `import std.<name>` (and an optional short alias via `as <alias>`):
* **`std.chords`**: Chord-builder templates (`major`, `minor`, `sus2`, `sus4`, `dim`, `aug`, `maj7`, `min7`, `dom7`), `add_octave(chord)`, key-relative Roman numerals (`I`–`vii`, `io`–`viio`), and named chords (`Cmaj`, `Am`, `Fmaj7`, etc.).
* **`std.drums`**: General MIDI drum and percussion sounds (`kick`, `snare`, `closed_hi_hat`, `open_hi_hat`, `crash_cymbal`, toms, Latin percussion, and extended GM2/GS sounds).

```motif
import std.chords
import std.drums as d

harmony = [ chords.I/2, chords.V/2, chords.vi/2, chords.IV/2 ]
beat = {
  [ d.kick/4, ~, d.kick, ~ ],
  [ ~/4, d.snare, ~, d.snare ],
  [ d.closed_hi_hat/8 ] * 8
} | drums()
```
Larger projects can also be split across multiple `.mtf` files using quoted paths (`import "melody.mtf" as melody`), accessing imported variables and templates with dot notation (`melody.verse`).

#### Pipelines & Built-In Functions
The pipeline operator `|` chains musical transformations from left to right. Transforms never alter the original variable but rather produce an updated copy. Their options can be passed either in order or by name:
```motif
bass = [ 1/8, 1, 5@3, 1@4, 3, 2, 1, 5@3 ]
  | shift_octave(-2)
  | part("bass")
  | instrument("fingerbass")
  | volume("mf")
```
As an example, common part, instrument, and volume pipelines can be bundled into small **instrument templates** (e.g., `lead(x) = x | part("lead") | instrument("violin") | volume("f")`) to keep multi-voice arrangements easy to read.

| Category | Built-In Functions |
|---|---|
| **Parts & Instruments** | `part(name)`, `instrument(name)`, `drums([kit])` |
| **Pitch & Register** | `transpose(steps)`, `shift_octave(octaves)` |
| **Dynamics** | `volume(value)` (`0`–`127` or `"ppp"`–`"fff"`), `crescendo([start,] end)`, `decrescendo([start,] end)` / `diminuendo(...)`, `sustain([enabled])` |
| **Tempo & Timing** | `tempo(bpm)`, `accelerando([start,] end)`, `ritardando([start,] end)` / `rit(...)`, `fermata([multiplier])` |
| **Chords & Voicing** | `inversion(inversions)`, `arpeggiate([step][, direction])`, `roll(delay[, direction])` |
| **Key & Scale Changes** | `key([tonic][, scale])` *(placed at the start of a pipeline; switches key/scale for that passage and switches back afterward)* |

See the [**Built-In Functions Reference**](https://bobby-jaeger.github.io/motif/reference/builtins) and [`docs/LANGUAGE_SPEC.md`](docs/LANGUAGE_SPEC.md) for full option details and supported scales. Supported General MIDI instrument names are listed in the [**Instruments Reference**](https://bobby-jaeger.github.io/motif/reference/scales-and-instruments#instruments) (and [`compiler/src/motif/theory.py`](compiler/src/motif/theory.py)) and suggested via VS Code autocomplete.

#### Transforming Items Individually with `each()`
By default, a pipeline transform applies to a sequence or superposition as a whole. `each(fn, ...args)` instead applies a built-in function or user template **individually to each element** in a sequence or superposition, and multiple `each()` steps can be chained together:
```motif
import std.chords

// Build a 4-chord progression, then apply three transforms to each chord:
//   1. Add the octave root to each chord
//   2. Arpeggiate each chord ascending across its half-note duration
//   3. Apply a clean sustain pedal lift per chord
progression = [ chords.I/2, chords.V/2, chords.vi/2, chords.IV/2 ]
  | each(chords.add_octave)
  | each(arpeggiate, direction="asc")
  | each(sustain)
```
`each()` works with both built-in functions and templates, and passes any extra options along to each item.

---

## Roadmap

Motif is actively evolving toward `v1.0`. Highlights on the horizon include:
* **Sheet music / engraving formats**: Export directly to LilyPond and/or MusicXML from Motif files.
* **Expressive humanization & MIDI effects**: Subtle timing and volume styling, swing, and extended MIDI effects (e.g., reverb, chorus, pan).
* **More editor integrations**: Bring Motif's autocomplete, error checking, and navigation to editors beyond VS Code (Neovim, Helix, JetBrains, etc.).

---

## License & Attributions

Motif is released under the [MIT License](LICENSE).

The VS Code extension's integrated MIDI playback is powered by **SpessaSynth** (`spessasynth_lib`, Apache-2.0) and bundles the **GeneralUser GS** SoundFont by S. Christian Collins. See [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) for full license details.
