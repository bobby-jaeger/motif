# Pitches & Scale Degrees

Motif supports two complementary pitch notations: **absolute pitches** (`C4`, `F#3`, `Bb`) and **scale degrees** (`1`, `4#`, `5@3`). Both notations can be mixed freely within the same composition.

## Absolute Pitches

An absolute pitch follows the form:

```text
<Letter>[#|b][Octave]
```

- **Letter:** An uppercase pitch letter `A` through `G`.
- **Optional accidental:** `#` (sharp, `+1` semitone) or `b` (flat, `-1` semitone).
- **Optional octave:** A non-negative integer (`0`–`9`), where `C4` corresponds to middle C (semitone `60`). Resolved pitches are clamped to the standard `0`–`127` semitone range.

### Octave Inheritance

Writing an explicit octave (such as `C4`) updates the active octave for subsequent notes in the same sequence. When the octave digit is omitted (such as `D`, `E`, `G`), the pitch inherits the active octave:

<TryInPlayground>

```motif
// C4 sets octave 4; D, E, and G inherit octave 4.
// C5 switches to octave 5; B4 steps back to octave 4.
main = [ C4/4, D, E, G, C5, B4, A, G/2 ]
```

</TryInPlayground>

::: warning Reserved Pitch Tokens
Because `A`, `B`, `C`, `D`, `E`, `F`, `G` and tokens matching `[A-G][#b]?[0-9]?` always lex as pitch literals, single uppercase letters `A` through `G` (and those pitch tokens) cannot be used as variable, template, parameter, or import alias names. Descriptive identifiers such as `section_a`, `part_b`, or `melody` should be used instead.
:::

## Scale Degrees

Scale degrees express pitches relative to the active **`key`** and **`scale`** (configured in `metadata` or scoped via [`key()`](/reference/builtins#key)):

- **`1`–`7`** denote the steps of a 7-note scale (or `1`–`5` for pentatonic scales).
- **Extended degrees (`8`, `9`, `10`, ...)** wrap upward across octaves automatically. For example, in C major, `8` resolves to `C5`, `9` to `D5`, and `10` to `E5`.
- **Accidentals (`#` / `b`):** Appending `#` or `b` shifts the resolved scale degree up or down by one semitone (for example, `7#` for a raised leading tone in minor, or `4#` for a raised fourth).
- **Explicit octave (`@octave`):** Appending `@<n>` overrides the active octave (including negative octaves such as `1@-1`) and updates the active octave for subsequent notes:
  - `1@5` resolves to the tonic in octave 5 and sets the active octave to `5`
  - `7#@3` resolves to the raised 7th degree in octave 3
  - `5@3` resolves to the 5th degree in octave 3

<TryInPlayground>

```motif
metadata: {
  key: "A",
  scale: "minor",
  tempo: 112
}

// In A minor: 1=A, 2=B, 3=C, 4=D, 5=E, 6=F, 7=G, 7#=G#
melody = [ 1/4, 3, 5, 8, 7#, 8/2, 5@4/4, 3, 1/2 ]
```

</TryInPlayground>

::: tip Bare Integers vs. Suffixed Scale Degrees
Because bare integers such as `2` or `8` also serve as repeat counts (`* 2`) and numeric function arguments (`transpose(2)`), bare positive integers act as scale degrees only in note and chord contexts. Suffixed scale degrees such as `4#` and `5@3` are strictly pitch literals and cannot be passed as numeric arguments.
:::

## Key & Scale Modulation

Scale degrees resolve against whichever `key` and `scale` are active when a passage is evaluated. The [`key()`](/reference/builtins#key) pipeline function temporarily changes the active key and/or scale for a passage and restores the outer key and scale afterward, while absolute pitches (including `std.drums` percussion notes) remain fixed:

<TryInPlayground>

```motif
metadata: {
  key: "C",
  scale: "major",
  tempo: 120
}

phrase = [ 1/4, 2, 3, 5, 3, 2, 1/2 ]

main = [
  phrase,                        // C major
  phrase | key("C", "minor"),    // C minor
  phrase | key("Eb")             // Eb major (restores C major afterward)
]
```

</TryInPlayground>
