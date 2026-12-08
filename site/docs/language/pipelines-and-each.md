# Pipelines & `each()`

The pipeline operator `|` applies musical transformations sequentially from left to right.

## Pipeline Basics

- **Pure transformations:** Pipeline functions never mutate input variables; each stage operates on a copy and produces a new transformed structure.
- **Left-to-right chaining:** `phrase | transpose(2) | volume("ff") | part("lead")` applies `transpose`, then `volume`, then `part`.
- **Positional or keyword arguments:** Built-in pipeline functions accept both positional arguments and named `param=value` keyword arguments (for example, `arpeggiate(1/8, direction="desc")` or `fermata(multiplier=3/2)`).

<TryInPlayground>

```motif
riff = [ C4/8, E, G, A, G, E ]

main = [
  riff | instrument("acousticgrandpiano"),
  riff | transpose(5) | volume("ff") | instrument("electricpiano1")
]
```

</TryInPlayground>

## Pre-Evaluation vs. Post-Evaluation Stages

Most pipeline functions (`transpose`, `volume`, `part`, `instrument`, `arpeggiate`, `sustain`, `ritardando`, etc.) operate on resolved events **after** an expression has been evaluated.

Two built-ins, **`key()`** and **`each()`**, act **before or during evaluation** because they govern *how* an expression or collection is evaluated:

- **`key([tonic][, scale])`** sets the active key and/or scale *before* evaluating the passage (so scale degrees and `std.chords` Roman numerals resolve in the scoped key), then restores the outer key and scale on exit.
- **`each(fn, ...args)`** applies `fn` element-wise to each child of a sequence `[...]` or superposition `{...}` *before* combining the resulting structures.

Consequently, `key()` and `each()` **must appear at the start of a pipeline**, before any post-evaluation transforms such as `part()`, `instrument()`, or `volume()`:

<TryInPlayground>

```motif
import std.chords

// Valid: `key()` and `each()` precede `part()` and `instrument()`
chorus_chords = [ chords.I/2, chords.V/2 ]
  | key("Eb", "major")
  | each(arpeggiate)
  | part("harp")
  | instrument("harp")

// Invalid: `each()` cannot follow a post-evaluation transform such as `volume()`
// bad = [ chords.I/2, chords.V/2 ] | volume("mp") | each(arpeggiate)
```

</TryInPlayground>

## Element-Wise Mapping with `each()`

By default, a pipeline transform applies to a sequence or superposition as a whole. `each(fn, ...args)` instead applies a built-in function or user-defined template **individually to each element** of a sequence `[...]` or superposition `{...}`:

<TryInPlayground>

```motif
import std.chords

// 1. Add an octave root to each chord
// 2. Arpeggiate each chord individually across its half-note duration
// 3. Apply a clean sustain pedal lift per chord
progression = [ chords.I/2, chords.V/2, chords.vi/2, chords.IV/2 ]
  | each(chords.add_octave)
  | each(arpeggiate, direction="asc")
  | each(sustain)
  | shift_octave(-1)
  | instrument("harp")
```

</TryInPlayground>

### Grouping, Repeats, and Nesting in `each()`

- **Chained `each()` stages:** Multiple `| each(...)` stages execute sequentially, so templates expanded in an earlier `each()` stage can produce elements or collections consumed by subsequent `each()` stages.
- **Repeats inside `each()`:** Direct element repeats (`x * N`) inside a collection or returned by a template expand at each stage so every repeated instance receives the transform.
- **Preserved nesting:** Nested groups are not flattened prior to mapping. `[[a, b], c] | each(fn)` passes two elements (`[a, b]` and `c`) to `fn`, matching the behavior of defining `sub = [a, b]` and evaluating `[sub, c] | each(fn)`.
- **Nested `each(each, fn)`:** To map a transform onto the inner items of nested collections, pass `each` as the function argument: `each(each, fn, ...args)`.

<TryInPlayground>

```motif
// Apply transpose(12) only to the inner notes of grouped motifs
groups = [ [C4/8, D, E], [F, G, A] ]
  | each(each, transpose, 12)
```

</TryInPlayground>
