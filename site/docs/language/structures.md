# Sequences, Superpositions & Chords

Motif provides three structural containers for organizing musical events in time: **sequences** (`[...]`), **superpositions** (`{...}`), and **chords** (`<...>`).

## Sequences `[...]`

A **sequence** (`[...]`) is a musical structure in which elements occur one after another in order from left to right. Elements inside a sequence may be notes, rests, chords, variable references, template calls, superpositions, or nested sequences.

- **Forward state propagation:** Octave and duration choices propagate forward from left to right across elements in the same sequence.
- **Total duration:** The total duration of a sequence equals the sum of the durations of its elements.
- **Nesting:** Sequences may be nested arbitrarily (for example, `[[C4/8, D], [E, F]]`). Evaluation yields the same musical timing as a flat sequence, while preserving the grouped structure so [`each()`](/language/pipelines-and-each) operates on the intended top-level elements.

<TryInPlayground>

```motif
main = [ C4/4, D, E/8, F, G/2 ]
```

</TryInPlayground>

## Superpositions `{...}`

A **superposition** (`{...}`) is a musical structure in which multiple elements (branches) occur in parallel, all starting at the same time. Like sequences, branches may be notes, rests, chords, sequences, variable references, template calls, or nested superpositions.

- **Total duration:** The duration of a superposition equals the maximum duration among its branches.
- **Branch isolation:** Each branch is evaluated with its own isolated copy of the surrounding state (octave, duration, key, scale, volume, and part). State updates inside one branch never leak into sibling branches or past the closing `}` of the superposition.

<TryInPlayground>

```motif
main = {
  // Branch 1: eighth-note line in octave 5
  [ E5/8, G, F, D, E/2 ],

  // Branch 2: independent bass line in octave 3 (unaffected by branch 1)
  [ C3/2, G2 ]
}
```

</TryInPlayground>

When a superposition appears inside a sequence, the outer sequence retains its pre-superposition octave and duration afterward:

<TryInPlayground>

```motif
main = [
  C4/4,
  {
    [ E5/16, G, E, G ],  // Changes octave to 5 and duration to /16 locally
    [ C3/4 ]
  },
  D                      // Remains in octave 4 with /4 duration
]
```

</TryInPlayground>

## Chords `<...>`

A **chord** (`<...>`) is a shorthand musical structure representing multiple simultaneous pitches or scale degrees sharing a single duration:

```motif
<pitch1, pitch2, ...>[duration]
```

Unlike superpositions (`{...}`), which accept arbitrary compound expressions, chords specifically group literal pitches or scale degrees.

- **Left-to-right octave propagation:** Pitches inside `<...>` evaluate from left to right, so explicit octaves propagate across pitches within the chord and update the active octave (for example, `<C3, E, G>/2` voices all three notes in octave `3`).
- **Duration inheritance:** Attaching an explicit duration (such as `<C4, E, G>/2.`) updates the active duration for subsequent elements in the enclosing sequence; omitting the duration (`<C4, E, G>`) inherits the active duration.
- **Scale degrees in chords:** `<1, 3, 5>/2` constructs a triad from scale degrees in the active key and scale.

<TryInPlayground>

```motif
metadata: { key: "C", scale: "major", tempo: 100 }

main = [
  <C4, E, G>/2,   // C major triad (updates octave to 4, duration to /2)
  <F, A, C5>,     // F major triad (inherits /2, updates octave to 5)
  <G4, B, D5>,    // G major triad
  <1, 3, 5, 8>/1  // Scale-degree C major chord with octave
]
```

</TryInPlayground>
