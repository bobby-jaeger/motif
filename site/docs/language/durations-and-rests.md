# Durations & Rests

Durations in Motif are exact rational fractions of a **whole note**, rather than rounded floating-point decimals. Internally, durations are converted to **beats** by multiplying by `4` (a quarter note, `1/4` of a whole note, equals `1` beat; a half note equals `2` beats; a whole note equals `4` beats).

## Duration Syntax

### 1. Complex Duration (`:value`)

A colon `:` followed by a positive fraction or integer specifies duration directly in whole notes:

- `C4:1/4`: quarter note (`1` beat)
- `C4:3/8`: three eighth notes (`1.5` beats)
- `C4:2`: two whole notes (`8` beats)
- `C4:1/3`: triplet whole-note subdivision (`4/3` beats)
- `C4:5/13`: arbitrary rational tuplet (`20/13` beats), represented without rounding drift

### 2. Simple Shorthand (`/denominator`)

When the numerator is `1`, the colon and numerator may be omitted in favor of `/denominator`:

- `C4/4` is equivalent to `C4:1/4` (quarter note)
- `1/8` is equivalent to `1:1/8` (scale degree `1`, eighth note)
- `C4/16` is equivalent to `C4:1/16` (sixteenth note)

::: warning `A3/4` vs. `A:3/4`
- `A3/4` denotes **pitch A in octave 3** with duration `:1/4` (a quarter note).
- `A:3/4` denotes **pitch A in the inherited octave** with duration `:3/4` (three quarter notes).

When the numerator is anything other than `1`, the colon `:` is required.
:::

## Dotted Durations (`.`)

Appending one or more `.` characters extends a duration according to standard rhythmic dot rules:

- 1 dot (`.`): multiplies duration by `3/2` (`C4/4.` equals `:3/8`, or `1.5` beats)
- 2 dots (`..`): multiplies duration by `7/4` (`C4/4..` equals `:7/16`, or `1.75` beats)
- *d* dots: multiplies duration by `(2^(d+1) - 1) / 2^d` (for example, 3 dots multiplies by `15/8`)

Dots may be attached to absolute pitches (`C4/4.`), scale degrees (`1@5/8..`), chords (`<1, 3, 5>/2.`), rests (`~/4.`), and variable duration overrides (`snare/4.`).

## Duration Inheritance

Specifying an explicit duration on a note, chord, rest, or variable duration override updates the active duration for subsequent elements in the same sequence:

```motif
// Explicit form
explicit = [ C4:1/4, D4:1/4, E4:1/8, F4:1/8, G4:1/2 ]

// Equivalent concise form using shorthand and inheritance
concise = [ C4/4, D, E/8, F, G/2 ]
```

## Duration Arithmetic `:(expr)`

Complex durations accept parenthesized arithmetic expressions supporting `+`, `-`, `*`, and `/` over integers, fractions, variables, and template parameters:

<TryInPlayground>

```motif
unit = 1/8

main = [
  C4:(unit),          // 1/8
  D:(unit * 2),       // 1/4
  E:(1/4 + 1/8),      // 3/8 (dotted quarter)
  G:(1/2 - unit)      // 3/8
]
```

</TryInPlayground>

## Rests (`~`) and Relative Rests (`~/var`)

### Timed Rests (`~`)

A tilde `~` denotes timed silence:
- `~/4`: quarter rest (updates the active duration to `/4`)
- `~:3/4`: three-quarter rest (updates the active duration to `:3/4`)
- `~/4.`: dotted quarter rest
- `~`: inherits the current active duration

### Relative Rests (`~/var`)

A **relative rest** `~/<var_name>` evaluates `<var_name>` in the current state and produces silence matching its **exact total duration**, without overwriting the caller's active duration:

<TryInPlayground>

```motif
metadata: { tempo: 112 }

intro = [ C5/8, D, E, F, G, F, E, D, C/2 ]

// Silence matching the exact duration of `intro`, followed by the bass entrance
bass = [ ~/intro, C3/4, G2, C3/2 ]

main = { intro, bass }
```

</TryInPlayground>

Relative rests allow multi-part music to be organized horizontally (part by part) or vertically (section by section) interchangeably.
