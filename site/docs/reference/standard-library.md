# Standard Library

Motif bundles two standard library modules that are available across the CLI, VS Code, and the browser Playground.

---

## Standard Chord Library (`std.chords`) {#std-chords}

Import syntax:

```motif
import std.chords           // accessed as `chords.<name>`
import std.chords as c      // custom short alias `c.<name>`
```

### Utility & Chord-Builder Templates

All chord-builder templates take a `base` pitch (an absolute pitch such as `C4` or a scale degree such as `1` or `4@3`) and construct a chord voiced upward from `base`:

| Template | Intervals (semitones) | Description |
|---|---|---|
| `add_octave(chord)` | `{ chord, chord \| inversion(1) }` | Doubles the lowest note one octave higher |
| `major(base)` | `0, +4, +7` | Major triad |
| `minor(base)` | `0, +3, +7` | Minor triad |
| `sus4(base)` | `0, +5, +7` | Suspended 4th triad |
| `sus2(base)` | `0, +2, +7` | Suspended 2nd triad |
| `dim(base)` | `0, +3, +6` | Diminished triad |
| `aug(base)` | `0, +4, +8` | Augmented triad |
| `maj7(base)` | `0, +4, +7, +11` | Major 7th chord |
| `min7(base)` | `0, +3, +7, +10` | Minor 7th chord |
| `dom7(base)` | `0, +4, +7, +10` | Dominant 7th chord |

### Key-Relative Roman Numerals

Roman numerals build major, minor, or diminished triads directly on degrees `1`–`7` of the active `key` and `scale`:

- **Major triads:** `I`, `II`, `III`, `IV`, `V`, `VI`, `VII` (`major(1)` through `major(7)`)
- **Minor triads:** `i`, `ii`, `iii`, `iv`, `v`, `vi`, `vii` (`minor(1)` through `minor(7)`)
- **Diminished triads:** `io`, `iio`, `iiio`, `ivo`, `vo`, `vio`, `viio` (`dim(1)` through `dim(7)`)

Because Roman numerals are defined in terms of scale degrees, changing `key` in `metadata` or via [`key()`](/reference/builtins#key) transposes them automatically.

### Named Chords (Voiced Around Octave 4)

Pre-built chords are provided across **17 root spellings**:
`C`, `Csharp`, `Db`, `D`, `Dsharp`, `Eb`, `E`, `F`, `Fsharp`, `Gb`, `G`, `Gsharp`, `Ab`, `A`, `Asharp`, `Bb`, `B`.

For each root `<Root>`, the following suffixes are defined:

| Suffix | Chord Type | Example (`C`) |
|---|---|---|
| `maj`, `M` | Major triad | `Cmaj`, `CM` |
| `min`, `m` | Minor triad | `Cmin`, `Cm` |
| `dim` | Diminished triad | `Cdim` |
| `aug` | Augmented triad | `Caug` |
| `sus4`, `sus` | Suspended 4th | `Csus4`, `Csus` |
| `sus2` | Suspended 2nd | `Csus2` |
| `dom7` | Dominant 7th | `Cdom7` |
| `maj7`, `M7` | Major 7th | `Cmaj7`, `CM7` |
| `min7`, `m7` | Minor 7th | `Cmin7`, `Cm7` |

*(For sharps, `#` is written as `sharp`, as in `Fsharpm7` or `Csharpmaj7`.)*

<TryInPlayground>

```motif
metadata: { key: "G", scale: "major", tempo: 96 }

import std.chords as c

main = [
  c.I/2,
  c.V/2,
  c.vi/2,
  c.IV/2,
  c.add_octave(c.Gmaj/1) | roll(1/32)
] | shift_octave(-1)
```

</TryInPlayground>

---

## Standard Drum Library (`std.drums`) {#std-drums}

Import syntax:

```motif
import std.drums            // accessed as `drums.<name>`
import std.drums as d       // common short alias `d.<name>`
```

`std.drums` defines pitch variables mapped to standard General MIDI percussion note numbers (`27`–`87`), paired with [`| drums()`](/reference/builtins#drums) to assign the `"drums"` percussion part.

<TryInPlayground>

```motif
metadata: { tempo: 118 }

import std.drums as d

main = {
  [ d.kick/4, ~, d.kick, d.kick/8, d.kick ],
  [ ~/4, d.snare, ~, d.snare ],
  [ d.closed_hi_hat/8 * 6, d.open_hi_hat/4 ]
} * 2 | drums("powerkit")
```

</TryInPlayground>

### Kicks, Snares & Claps

| Variable | Note Number | Pitch | General MIDI Name |
|---|---|---|---|
| `kick` | 35 | `B1` | Acoustic Bass Drum |
| `bass_drum` | 36 | `C2` | Bass Drum 1 |
| `side_stick` | 37 | `C#2` | Side Stick |
| `snare` | 38 | `D2` | Acoustic Snare |
| `hand_clap` | 39 | `D#2` | Hand Clap |
| `electric_snare` | 40 | `E2` | Electric Snare |

### Toms, Hi-Hats & Cymbals

| Variable | Note Number | Pitch | General MIDI Name |
|---|---|---|---|
| `low_floor_tom` | 41 | `F2` | Low Floor Tom |
| `closed_hi_hat` | 42 | `F#2` | Closed Hi-Hat |
| `high_floor_tom` | 43 | `G2` | High Floor Tom |
| `pedal_hi_hat` | 44 | `G#2` | Pedal Hi-Hat |
| `low_tom` | 45 | `A2` | Low Tom |
| `open_hi_hat` | 46 | `A#2` | Open Hi-Hat |
| `low_mid_tom` | 47 | `B2` | Low-Mid Tom |
| `hi_mid_tom` | 48 | `C3` | Hi-Mid Tom |
| `crash_cymbal` | 49 | `C#3` | Crash Cymbal 1 |
| `high_tom` | 50 | `D3` | High Tom |
| `ride_cymbal` | 51 | `D#3` | Ride Cymbal 1 |
| `chinese_cymbal` | 52 | `E3` | Chinese Cymbal |
| `ride_bell` | 53 | `F3` | Ride Bell |
| `splash_cymbal` | 55 | `G3` | Splash Cymbal |
| `crash_cymbal_2` | 57 | `A3` | Crash Cymbal 2 |
| `ride_cymbal_2` | 59 | `B3` | Ride Cymbal 2 |

### Latin & Auxiliary Percussion (GM1 Core)

| Variable | Note Number | Pitch | General MIDI Name |
|---|---|---|---|
| `tambourine` | 54 | `F#3` | Tambourine |
| `cowbell` | 56 | `G#3` | Cowbell |
| `vibraslap` | 58 | `A#3` | Vibraslap |
| `high_bongo` | 60 | `C4` | High Bongo |
| `low_bongo` | 61 | `C#4` | Low Bongo |
| `mute_hi_conga` | 62 | `D4` | Mute High Conga |
| `open_hi_conga` | 63 | `D#4` | Open High Conga |
| `low_conga` | 64 | `E4` | Low Conga |
| `high_timbale` | 65 | `F4` | High Timbale |
| `low_timbale` | 66 | `F#4` | Low Timbale |
| `high_agogo` | 67 | `G4` | High Agogo |
| `low_agogo` | 68 | `G#4` | Low Agogo |
| `cabasa` | 69 | `A4` | Cabasa |
| `maracas` | 70 | `A#4` | Maracas |
| `short_whistle` | 71 | `B4` | Short Whistle |
| `long_whistle` | 72 | `C5` | Long Whistle |
| `short_guiro` | 73 | `C#5` | Short Guiro |
| `long_guiro` | 74 | `D5` | Long Guiro |
| `claves` | 75 | `D#5` | Claves |
| `high_wood_block` | 76 | `E5` | High Wood Block |
| `low_wood_block` | 77 | `F5` | Low Wood Block |
| `mute_cuica` | 78 | `F#5` | Mute Cuica |
| `open_cuica` | 79 | `G5` | Open Cuica |
| `mute_triangle` | 80 | `G#5` | Mute Triangle |
| `open_triangle` | 81 | `A5` | Open Triangle |

### Extended Percussion (GM2 / Roland GS)

| Variable | Note Number | Pitch | Description |
|---|---|---|---|
| `high_q` | 27 | `D#1` | High Q (Filter Snap) |
| `slap` | 28 | `E1` | Slap |
| `scratch_push` | 29 | `F1` | Scratch Push |
| `scratch_pull` | 30 | `F#1` | Scratch Pull |
| `sticks` | 31 | `G1` | Sticks |
| `square_click` | 32 | `G#1` | Square Click |
| `metronome_click` | 33 | `A1` | Metronome Click |
| `metronome_bell` | 34 | `A#1` | Metronome Bell |
| `shaker` | 82 | `A#5` | Shaker |
| `jingle_bell` | 83 | `B5` | Jingle Bell |
| `bell_tree` | 84 | `C6` | Bell Tree (GM2) / Chimes (GS) |
| `chimes` | 84 | `C6` | Chimes (GS alias for `bell_tree`) |
| `castanets` | 85 | `C#6` | Castanets |
| `mute_surdo` | 86 | `D6` | Mute Surdo |
| `open_surdo` | 87 | `D#6` | Open Surdo |
