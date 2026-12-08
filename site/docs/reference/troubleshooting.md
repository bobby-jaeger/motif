# Troubleshooting & Pitfalls

Common mistakes, compiler diagnostics, and how to resolve them.

## `A`–`G` Cannot Be Variable, Template, Parameter, or Alias Names

Single uppercase letters `A` through `G` (and pitch tokens such as `C4`, `F#`, and `Bb`) are reserved as pitch literals and cannot be used as variable, template, parameter, or import alias names.

```motif
// Error: `A` conflicts with pitch literals
// A = [ C4/4, D, E ]

// Valid: use a descriptive identifier
section_a = [ C4/4, D, E ]
```

## `#` Is Not a Comment Character

Motif uses `//` for single-line comments. `#` is reserved for sharp accidentals (`F#4`, `4#`).

```motif
// Invalid:
// # Bass line

// Valid:
// Bass line
```

## Shorthand (`/`) vs. Complex (`:`) Durations

- `A3/4` denotes **A in octave 3** with a **quarter-note** duration (`:1/4`).
- `A:3/4` denotes **A in the inherited octave** with a **three-quarter-note** duration (`:3/4`).

The colon `:` is required whenever the duration numerator is anything other than `1`.

## `key()` and `each()` Placement in Pipelines

Both `key()` and `each()` must appear at the **start** of a pipeline, before any post-evaluation transforms such as `part()`, `instrument()`, `volume()`, or `shift_octave()`:

```motif
// Error: `each()` cannot follow `shift_octave()`
// bad = [ chords.I/2, chords.V/2 ] | shift_octave(-1) | each(arpeggiate)

// Valid: `key()` and `each()` precede post-evaluation transforms
good = [ chords.I/2, chords.V/2 ]
  | key("G")
  | each(arpeggiate)
  | shift_octave(-1)
```

## `metadata` Block Placement & Duplicates

- A file may contain **at most one** `metadata: { ... }` block.
- That block must appear at the **very top of the file** (before any `import` or definition).
- Duplicate keys inside `metadata` are rejected.

## Redefining Variables or Templates

Motif enforces **single assignment**: each variable or template name may be defined only once per scope. Distinct variations require distinct names (such as `theme_a` and `theme_a_reprise`).

## Unrecognized Instrument or Drum Kit Warning

```text
Unknown instrument 'my_piano'; falling back to Acoustic Grand Piano (program 0).
```

Verify the spelling against [General MIDI Instruments](/reference/scales-and-instruments#instruments) or [Drum Kits](/reference/scales-and-instruments#drum-kits). Case, spaces, hyphens, and underscores are ignored (`"Acoustic Grand Piano"` and `"acousticgrandpiano"` match identically), but the alphanumeric characters must match a recognized General MIDI name or alias.

## Empty or Rest-Only Targets

Compiling an empty sequence (`[]`) or rest-only passage (`~/1`) succeeds with zero note events (`0`-duration output in playback backends). Target a section containing notes or add pitched events to produce audible output.
