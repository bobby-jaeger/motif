# Introduction

**Motif** is a concise, structured language for writing, organizing, and compiling music.

Its central design principle is separating *musical ideas* (pitches, scale degrees, exact rational durations, chords, parts, tempos, and dynamics) from *playback or engraving details*. Compositions are written as clean, reusable building blocks in `.mtf` text files and compiled into output formats such as Standard MIDI (`.mid`) or human-readable text summaries, while remaining designed to support future sheet-music engraving backends like LilyPond and MusicXML.

## Who Motif Is For

You might enjoy Motif if:

- **You want to write music without fighting a DAW or piano roll:** If dense mixer interfaces, timeline clips, and clicking individual rectangles on a grid feel intimidating or tedious, Motif lets you write melodies, harmonies, and parts directly in plain text.
- **You work with code or game projects:** If you are building a game, prototype, or software project and want music or sound-effect cues stored as readable text alongside your source code, `.mtf` files diff cleanly in Git and reuse shared musical building blocks easily.
- **You have tried other music languages and found them hard to follow:** Many audio and music languages are built around low-level sound synthesis, real-time signal graphs, or print typography. Motif keeps the focus on musical notes, rhythms, and structure with concise, readable syntax.
- **You like shaping music structurally:** Because melodies, rhythms, templates, and transformations are written explicitly, tasks like transposing sections, switching modes, applying ornaments across a phrase, or layering variations require changing only a few lines rather than redrawing every note.

## Core Design Principles

- **Exact rational timing:** Every duration in Motif is represented as an exact fraction of a whole note (such as `/4`, `:3/8`, or `:1/7`) rather than a rounded floating-point decimal. Polyrhythms, tuplets, and multi-bar phrases stay mathematically aligned across a piece of any length.
- **Immutability and safe reuse:** Variables and templates are defined once per scope, and pipeline transformations (`|`) always return a new transformed copy rather than modifying the original structure. The same motif can be reused safely across sections and voices.
- **Scale-aware and key-portable:** Melodies written with scale degrees (`1`, `2`, `3`, ...) and harmonies written with Roman numerals (`chords.I`, `chords.vi`) follow the active key and scale. Changing the key or mode in `metadata` or with `key()` updates every relative note and chord together.
- **Structural composition:** Sequences (`[...]`) arrange elements one after another in order, superpositions (`{...}`) arrange branches in parallel starting at the same time, and templates parameterize rhythms, ornaments, or part definitions for clean reuse.

## How Motif Compares to Other Music Languages

Motif sits within a long tradition of text-based music and audio tools (see Wikipedia's [List of audio programming languages](https://en.wikipedia.org/wiki/List_of_audio_programming_languages) for a broad overview). Different languages in this space are designed for very different jobs:

- **Synthesis and sound-design environments** (such as Csound, SuperCollider, or ChucK) focus on oscillators, filters, DSP graphs, and real-time audio synthesis.
- **Live-coding pattern systems** (such as TidalCycles or Strudel) focus on real-time algorithmic pattern improvisation and performance.
- **Engraving and notation formats** (such as LilyPond or ABC notation) focus on typesetting sheet music and page layout.

Motif is not meant to replace those tools; rather, it targets a distinct niche: **declarative, output-agnostic musical composition**. Several design choices set it apart:

- **Composition first, output second:** Motif does not ask you to design audio synthesis patches or configure page margins. You describe pitches, rhythms, voices, dynamics, and instrumentation, and backends translate that structure into concrete output.
- **Minimal boilerplate:** Any single musical expression or assignment is already a complete, compilable `.mtf` file, with `metadata`, `import`, parts, and instruments added only when needed.
- **Dual pitch models:** Compositions can mix exact **Scientific pitch notation** (`C4`, `F#3`, `Bb5`) with key-relative **scale degrees** (`1`, `3`, `4#`, `5@3`) and Roman-numeral chords (`chords.I`, `chords.V`) as first-class syntax.
- **Native exact fractions and transforms:** Tuplets, polyrhythms, templates, `|` pipelines, and element-wise `each()` transformations are built directly into the core language without needing an embedded general-purpose scripting language.

### Motif and LilyPond

Because [LilyPond](https://lilypond.org/) is one of the most widely recognized text-based music languages (and one of Motif's planned future engraving targets), comparing the two helps clarify Motif's design philosophy.

- **Core goals and design philosophy:** LilyPond is a dedicated music engraving system inspired by TeX/LaTeX. Its primary goal is publication-quality printed notation (staff layout, beaming, ties, clefs, spacing, and typography), with MIDI treated as an auxiliary check. Motif's primary goal is capturing reusable musical structure independently of how it is printed or played, omitting engraving layout details altogether so compositions stay clean and portable across outputs.
- **Pitch notation:** LilyPond uses a lowercase form of **Helmholtz pitch notation** (`c'`, `d'`, `cis`, `bes` in default note names, often paired with `\relative` octave tracking). Motif uses **Scientific pitch notation** (`C4`, `D4`, `C#4`, `Bb4`) with left-to-right octave inheritance, alongside first-class **scale degrees** (`1`, `3`, `4#`, `5@3`) that resolve automatically from the active key and scale.
- **Sequences and superpositions:** Both languages separate sequential and simultaneous music cleanly, though their delimiters differ. LilyPond uses `{ ... }` for sequential music and `<< ... >>` for simultaneous music. Motif uses `[ ... ]` for **sequences** (elements occurring one after another in order) and `{ ... }` for **superpositions** (elements starting at the same time). Both Motif containers can hold any combination of notes, rests, chords, variables, template calls, or nested containers.
- **Timing and durations:** LilyPond writes reciprocal duration integers (`4`, `8`, `4.`) and groups non-power-of-two subdivisions inside `\tuplet 3/2 { ... }` blocks. Motif writes every duration as an exact rational fraction of a whole note (`/4`, `:3/8`, `:1/3`, `:1/7`), so tuplets and arbitrary subdivisions use the same syntax as ordinary note values and align mathematically across parts.
- **Transformations and reuse:** LilyPond supports variables, `\repeat`, and built-in commands such as `\transpose`, while custom structural transformations generally rely on embedded Guile Scheme (`#(...)`). Motif builds parameterized templates, pure `|` pipelines, and `each()` transformations directly into its main syntax.
- **Boilerplate:** A typical LilyPond score includes `\version`, `\score`, `\new Staff` / `\new Voice`, `\clef`, `\layout`, and `\midi` blocks to control engraving and output. In Motif, a single line such as `main = [ C4/4, D, E, F ]` is already valid, and `metadata` blocks or `import` statements are optional.

To summarize the above comparisons:
| Aspect | Motif | LilyPond |
|---|---|---|
| **Primary goal** | Output-agnostic musical structure and composition | Publication-grade sheet-music engraving |
| **Pitch notation** | Scientific (`C4`, `F#3`, `Bb5`) and scale degrees (`1`, `4#`, `5@3`) | Helmholtz lowercase (`c'`, `fis`, `bes`), often with `\relative` |
| **Sequential / parallel** | `[ ... ]` sequences and `{ ... }` superpositions | `{ ... }` sequential and `<< ... >>` simultaneous |
| **Durations & tuplets** | Exact fractions of a whole note (`/4`, `:3/8`, `:1/3`, `:1/7`) | Reciprocal integers (`4`, `8`, `4.`) plus `\tuplet` blocks |
| **Reuse & transforms** | Native templates, pure `\|` pipelines, `each()` | Variables, `\repeat`, built-in commands, embedded Scheme |
| **Typical boilerplate** | None required; optional `metadata` and `import` | `\version`, `\score`, `\new Staff`, `\layout` / `\midi` |

## Ways to Use Motif

1. **Try it in your browser:** Open the [Live Playground](/playground) to edit Motif code, see live diagnostics, inspect compiled event tables, listen immediately via SoundFont playback, and export `.mid` or `.mtf` files with no installation.
2. **Compose in VS Code:** Install the [VS Code extension](/guide/vscode) for syntax highlighting, live error checking, context-aware autocomplete, scale-degree pitch hover, formatting, and inline **`▶ Play`** buttons above every section.
3. **Compile from the command line:** Run `motif song.mtf` to generate Standard MIDI (`.mid`) output for a DAW or notation tool, or `motif song.mtf -f text -o -` to inspect resolved musical events in the terminal.

## Where to Go Next

- Ready to install locally? Continue to [Installation](/guide/installation).
- Prefer learning by building a short piece step by step? Follow the [Quick Start Tutorial](/guide/quick-start).
- Looking for full syntax and feature details? Read the [Language Guide](/language/file-structure) or the [Built-In Functions Reference](/reference/builtins).
