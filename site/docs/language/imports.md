# Imports & Standard Libraries

Compositions can import Motif's bundled standard libraries or be split across multiple `.mtf` files.

## Importing the Standard Library

Motif includes two bundled standard library modules:

- **`std.chords`**: Chord-building templates (`major`, `minor`, `maj7`, `dom7`, etc.), `add_octave(chord)`, key-relative Roman numerals (`I`–`vii`, `io`–`viio`), and named chords (`Cmaj`, `Am`, `Fmaj7`, etc.).
- **`std.drums`**: 61 General MIDI percussion definitions (`kick`, `snare`, `closed_hi_hat`, `crash_cymbal`, toms, Latin percussion, and GM2/GS extensions).

```motif
import std.chords
import std.drums as d
```

- When `as <alias>` is omitted, the alias defaults to the module suffix (`chords` for `std.chords`, `drums` for `std.drums`).
- Imported symbols are referenced using dot notation: `chords.I`, `chords.add_octave(...)`, `d.kick`, `d.snare`.
- Standard library module imports (`import std.<name>`) resolve directly against the bundled libraries and are never shadowed by local files.

<TryInPlayground>

```motif
metadata: { key: "F", scale: "major", tempo: 112 }

import std.chords
import std.drums as d

harmony = [ chords.I/2, chords.vi/2, chords.IV/2, chords.V/2 ]
  | shift_octave(-1)

beat = {
  [ d.kick/4, ~, d.kick, ~ ],
  [ ~/4, d.snare, ~, d.snare ],
  [ d.closed_hi_hat/8 ] * 8
} | drums()

main = { harmony, beat * 2 }
```

</TryInPlayground>

See the [Standard Library Reference](/reference/standard-library) for the complete inventory of chords and drum sounds.

## Importing `.mtf` Files

Larger works or shared libraries can import external `.mtf` files using a quoted path and a required `as <alias>` clause:

```motif
import "motifs/basslines.mtf" as bass
import "themes.mtf" as themes

main = {
  themes.melody | instrument("violin"),
  bass.walking  | instrument("acousticbass")
}
```

### How File Imports Work

- **Namespace prefixing:** All definitions and internal references from the imported file are prefixed with `alias.`, preventing name collisions across files.
- **Transitive imports:** Imported files may import additional files relative to their own directory.
- **Dynamic context inheritance:** Imported scale-degree variables inherit the caller's active key, scale, octave, and duration at evaluation time.
- **Search order for quoted paths:**
  1. Absolute path (if provided)
  2. Relative to the importing file's directory
  3. Bundled standard library directory (for example, `import "standard_chords.mtf" as chords`)
