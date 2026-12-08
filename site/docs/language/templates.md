# Templates & Parameters

**Templates** are parameterized definitions that take musical or numeric arguments (pitches, chords, phrases, durations, or repeat counts) and expand into musical structures.

## Basic Syntax

A template lists its parameters in parentheses before `=`:

<TryInPlayground>

```motif
waltz_measure(bass, chord) = [ bass/4, chord, chord ]

main = [
  waltz_measure(C3, <C4, E, G>),
  waltz_measure(G2, <B3, D4, G>)
]
```

</TryInPlayground>

## Default Parameter Values & Keyword Arguments

Parameters may declare default expressions using `param=default`. All defaulted parameters must appear after required parameters. Parameter names must be unique within the template and cannot contain dots or conflict with pitch literals (`A`–`G`).

Template calls accept arguments **positionally**, by **keyword name** (`name=value`), or in combination (with all positional arguments preceding keyword arguments):

<TryInPlayground>

```motif
metadata: { tempo: 108 }

// `subdivisions` and `steps` are optional with default values
trill(pitch, duration, subdivisions=8, steps=2) = [
  pitch:(duration / (subdivisions * 2)),
  pitch:(duration / (subdivisions * 2)) | transpose(steps)
] * subdivisions

main = [
  C5/4,
  trill(D5, 1/4.),                               // Whole-step trill, 8x
  trill(C#5, 1/4., subdivisions=6, steps=1),     // Half-step trill, 6x
  D5/2
]
```

</TryInPlayground>

## Supported Argument Types

Templates accept any Motif expression or scalar value:
- **Notes and chords:** `pulse(C4)` or `arp_bar(<C4, E, G>)`
- **Sequences or superpositions:** `piano([ C4/4, D, E, F ])`
- **Durations:** `roll_helper(chord, step=1/32)`
- **Repeat counts:** `octave_bass(root, reps=4) = [ root/8, root | shift_octave(1) ] * reps`

## Call-Site Octave Freezing

When notes with implicit octaves are passed as arguments to a template, Motif freezes their relative octaves **at the call site** before expanding the template body:

<TryInPlayground>

```motif
// Chord builder taking three pitch arguments (using `{...}` to layer them)
triad(a, b, c) = { a/2, b/2, c/2 }

main = [
  C3/4,
  // `E`, `G`, and `B` inherit octave 3 from C3 at the call site,
  // regardless of octave changes inside the template body.
  triad(E, G, B),
  // Explicit octaves in passed arguments advance the caller's octave:
  triad(C5, E, G),
  D
]
```

</TryInPlayground>

Call-site octave freezing guarantees that notes written as arguments resolve in the octave established by their surrounding context, while omitted defaulted parameters freeze against the post-argument octave without leaking explicit default octaves back into the caller's sequence.

## Common Pattern: Part-Wrapper Templates

Bundling `part()`, `instrument()`, and `volume()` into small wrapper templates keeps multi-voice arrangements concise and readable:

<TryInPlayground>

```motif
metadata: { key: "D", scale: "major", tempo: 100 }

flute(x) = x | part("flute") | instrument("flute") | volume("f")
harp(x)  = x | part("harp")  | instrument("harp")  | volume("mp")

main = {
  flute([ 3@5/4, 2, 1, 2, 3/2 ]),
  harp([ <1, 3, 5>/2, <5@3, 7, 2@4>/2 ] | each(arpeggiate))
}
```

</TryInPlayground>
