# Variables & Repetition

Variables bind names to notes, rhythms, chords, motifs, or complete sections so musical structures can be reused and transformed cleanly throughout a file.

## Defining and Reusing Variables

Any expression may be bound to an identifier using `=`:

```motif
motif_a = [ C4/8, E, G, E ]
motif_b = [ D4/8, F, A, F ]

main = [ motif_a, motif_b, motif_a, C4/2 ]
```

### Rules for Variables

- **Single assignment:** Each variable name may be defined only once per scope. Redefining an existing variable raises a compiler error.
- **No circular references:** A variable cannot reference itself directly or indirectly.
- **Dynamic context inheritance:** User-defined variables evaluate within the **caller's active musical context** (key, scale, octave, duration, volume, and part). Consequently, a definition such as `tonic = 1` adapts automatically under `key()` or `metadata` changes.
- **Scope isolation:** Evaluating a variable reference runs in a copy of the caller's state, so internal octave or duration changes inside the variable do not leak back into the enclosing sequence.

## Variable Duration Overrides (`var<dur>`)

An explicit duration may be attached directly to a variable reference, which is especially common with `std.chords` and `std.drums`:

<TryInPlayground>

```motif
import std.chords
import std.drums as d

groove = {
  [ d.kick/4, ~, d.kick, ~ ],
  [ ~/4, d.snare, ~, d.snare ]
} | drums()

// Override duration per chord and inherit across subsequent chords
progression = [ chords.I/2, chords.V, chords.vi/4, chords.IV, chords.I/1 ]
  | shift_octave(-1)

main = { progression, groove * 2 }
```

</TryInPlayground>

When `var<dur>` is written (for example, `chords.I/2` or `d.snare/8.`), the explicit duration updates the caller's active duration prior to evaluating `var`, and that duration remains active for subsequent elements in the sequence.

## Repetition (`* N`)

Appending `* N` after a note, chord, rest, sequence, superposition, variable, or template call repeats that element `N` times sequentially:

- `N` may be a non-negative integer literal (`* 4`), a variable holding an integer (`* bars`), or a parenthesized integer arithmetic expression (`* (bars * 2)`).
- `*` binds more tightly than `|`, so `[ C4/8, G4/8 ] * 4 | transpose(2)` repeats the two-note sequence four times and then transposes the resulting eight-note structure.

<TryInPlayground>

```motif
metadata: { tempo: 120 }

bars = 2
ostinato = [ C3/8, G, E, G ]

main = [
  ostinato * bars,
  ostinato * (bars + 1) | transpose(5),
  C3/2
]
```

</TryInPlayground>
