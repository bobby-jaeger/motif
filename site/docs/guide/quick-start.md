# Quick Start Tutorial

This tutorial walks through building a short multi-part piece from scratch. Every step includes a **Try in Playground** button so you can inspect and hear the example directly in the browser.

## Step 1: "Hello World" for Motif: C Major Scale

Create a file (or open the playground) with a `metadata` block and a sequence `[...]`:

<TryInPlayground>

```motif
metadata: {
  key: "C",
  scale: "major",
  tempo: 120
}

main = [ C4/4, D, E, F, G, A, B, C5/2 ]
```

</TryInPlayground>

Here is what each part does:
- `metadata: { ... }` sets the starting key, scale, and tempo (120 BPM).
- `C4/4` represents middle C (`C4`) with a quarter-note duration (`/4`).
- `D`, `E`, ..., `B` omit their octave and duration, so they **inherit** octave `4` and quarter-note duration `/4` from `C4/4`.
- `C5/2` represents the C one octave above middle C (`C5`) with a half-note duration (`/2`).
- When Motif compiles a file, it targets the variable named `main` by default (or the last top-level variable in the file if `main` is not defined).

## Step 2: Using Scale Degrees

Instead of fixed letter names, notes can be written as scale degrees (`1`–`7` relative to the active `key` and `scale`). In G major, `1` = G, `2` = A, `3` = B, and `5` = D:

<TryInPlayground>

```motif
metadata: {
  key: "G",        // Try changing "G" to "D" or "Eb"
  scale: "major",  // Try "minor" or "pentatonic_major"
  tempo: 100
}

main = [ 1/4, 2, 3, 4, 5, 6, 7, 8/2 ]
```

</TryInPlayground>

Try changing `key` from `"G"` to `"D"`, or changing `scale` to `"minor"`. Every scale degree adjusts automatically.

## Step 3: Layering Chords and Parallel Parts

To combine a melody and accompaniment in parallel, place them inside a **superposition** `{...}`, and import `std.chords` alongside `part()` and `instrument()`:

<TryInPlayground>

```motif
metadata: {
  key: "C",
  scale: "major",
  tempo: 108
}

import std.chords

melody = [ 3@5/4, 5, 4, 2, 3/2, 1 ]
  | part("lead")
  | instrument("flute")
  | volume("f")

harmony = [ chords.I/2, chords.V/2, chords.vi/2, chords.I/2 ]
  | each(arpeggiate)
  | shift_octave(-1)
  | part("harp")
  | instrument("harp")
  | volume("mp")

main = { melody, harmony }
```

</TryInPlayground>

Notice two key ideas here:
- **`{ melody, harmony }`** is a superposition whose branches both start at beat `0` in parallel.
- **`| each(arpeggiate)`** applies `arpeggiate` individually to each half-note chord in the `harmony` sequence rather than to the sequence as a whole.

## Step 4: Adding Percussion and Reusable Templates

Now import `std.drums` and define small templates (`lead`, `pad`) to bundle part, instrument, and volume settings:

<TryInPlayground>

```motif
metadata: {
  key: "C",
  scale: "major",
  tempo: 116
}

import std.chords
import std.drums as d

lead(x) = x | part("lead") | instrument("electricpiano1") | volume("f")
pad(x)  = x | part("pad")  | instrument("warmpad")        | volume("mp")

drum_bar = {
  [ d.kick/4, ~, d.kick, ~ ],
  [ ~/4, d.snare, ~, d.snare ],
  [ d.closed_hi_hat/8 ] * 8
} | drums() | volume("mf")

melody_line = [
  1@5/4., 3/8, 5/4, 4/8, 3,
  2/4, 5@4, 1@5/2
]

chords_line = [ chords.I/1, chords.V/1 ]
  | each(roll, 1/32)
  | each(sustain)
  | shift_octave(-1)

main = {
  lead(melody_line),
  pad(chords_line),
  drum_bar * 2
} | ritardando(116, 96) | fermata()
```

</TryInPlayground>

In roughly 30 lines, this defines a multi-part arrangement with reusable templates (`lead`, `pad`), drum percussion, rolled sustained chords, a closing `ritardando()`, and a concluding `fermata()`.

## Next Steps

- Read the complete syntax and semantic rules in the [Language Guide](/language/file-structure).
- Explore the four bundled compositions in [Examples](/examples/).
- Look up every pipeline transform in [Built-In Functions](/reference/builtins).
