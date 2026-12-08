# Built-In Functions

All built-in pipeline functions operate with the `|` operator, leave input variables unmodified (returning an updated copy), and accept both positional arguments and `name=value` keyword arguments.

---

## Parts & Instruments

### `part(name)` {#part}

Assigns notes, sustain events, and dynamic sweeps in a passage to a named part (recommended) or an integer part index (`0`–`15`).

| Parameter | Required | Accepted Values | Description |
|---|---|---|---|
| `name` | Yes | String (e.g., `"melody"`, `"drums"`) or integer `0`–`15` | Part identifier |

- Named string parts keep voices semantically separated and map to distinct named tracks in Standard MIDI output.
- The names `"drums"`, `"drum"`, and `"percussion"` (case-insensitive) route to percussion channel `9` in Standard MIDI output.
- See [MIDI Channel & Part Routing](/reference/scales-and-instruments#midi-channels) for channel-allocation details.

<TryInPlayground>

```motif
main = {
  [ E5/4, G, E, C ] | part("melody") | instrument("flute"),
  [ C3/2, G2 ]      | part("bass")   | instrument("acousticbass")
}
```

</TryInPlayground>

---

### `instrument(name)` {#instrument}

Sets the General MIDI instrument assignment for all notes in the passage.

| Parameter | Required | Accepted Values | Description |
|---|---|---|---|
| `name` | Yes | GM instrument name string or integer `0`–`127` | Instrument program |

- Name matching ignores case, spaces, hyphens, and underscores (for example, `"acousticgrandpiano"` and `"Acoustic Grand Piano"` both match program `0`).
- Unrecognized string names emit a compiler warning and fall back to Acoustic Grand Piano (program `0`) in MIDI output.
- See [General MIDI Instruments](/reference/scales-and-instruments#instruments) for the complete list of supported names and aliases.

<TryInPlayground>

```motif
phrase = [ C4/8, E, G, C5/4 ]

main = [
  phrase | instrument("acousticgrandpiano"),
  phrase | instrument("harp"),
  phrase | instrument(name="vibraphone")
]
```

</TryInPlayground>

---

### `drums([kit])` {#drums}

Assigns the passage to the `"drums"` percussion part and optionally selects a General MIDI drum kit.

| Parameter | Required | Default | Accepted Values | Description |
|---|---|---|---|---|
| `kit` | No | *(Standard Kit)* | GM drum kit name string or program integer | Drum kit program |

- Shorthand for `| part("drums")` combined with optional `| instrument(kit)`.
- Unrecognized string kit names emit a compiler warning and fall back to Standard Kit (program `0`) in MIDI output.
- See [General MIDI Drum Kits](/reference/scales-and-instruments#drum-kits) and [`std.drums`](/reference/standard-library#std-drums).

<TryInPlayground>

```motif
import std.drums as d

main = {
  [ d.kick/4, ~, d.kick, ~ ],
  [ ~/4, d.electric_snare, ~, d.electric_snare ],
  [ d.closed_hi_hat/8 ] * 8
} | drums(kit="electronickit")
```

</TryInPlayground>

---

## Pitch & Register

### `transpose(steps)` {#transpose}

Shifts every note in the passage up or down by a fixed number of semitones (clamped to `0`–`127`).

| Parameter | Required | Accepted Values | Description |
|---|---|---|---|
| `steps` | Yes | Integer (positive, negative, or `0`) | Semitone offset (`12` equals 1 octave) |

<TryInPlayground>

```motif
motif_c = [ C4/8, D, E, G ]

main = [
  motif_c,
  motif_c | transpose(2),     // Up a whole step (D major)
  motif_c | transpose(-5)     // Down a fourth (G3)
]
```

</TryInPlayground>

---

### `shift_octave(octaves)` {#shift_octave}

Shifts every note in the passage up or down by whole octaves (`octaves * 12` semitones, clamped to `0`–`127`).

| Parameter | Required | Accepted Values | Description |
|---|---|---|---|
| `octaves` | Yes | Integer (positive, negative, or `0`) | Octave offset |

<TryInPlayground>

```motif
import std.chords

main = [
  chords.Cmaj/2,
  chords.Cmaj/2 | shift_octave(1),
  chords.Cmaj/2 | shift_octave(-1)
]
```

</TryInPlayground>

---

## Dynamics & Articulation

### `volume(value)` {#volume}

Sets the dynamic volume for every note in the passage.

| Parameter | Required | Accepted Values | Description |
|---|---|---|---|
| `value` | Yes | Integer `0`–`127` or `"ppp"`–`"fff"` | Target volume or dynamic marking |

- See [Dynamic Markings](/reference/scales-and-instruments#dynamics) for the exact numeric mapping of `"ppp"` through `"fff"`.

<TryInPlayground>

```motif
note_bar = [ C4/8, E, G, C5 ]

main = [
  note_bar | volume("pp"),
  note_bar | volume("mf"),
  note_bar | volume("ff"),
  note_bar | volume(value=127)
]
```

</TryInPlayground>

---

### `crescendo([start,] end)` {#crescendo}

Linearly sweeps volume across the passage from `start` to `end`.

| Parameter | Required | Default | Accepted Values | Description |
|---|---|---|---|---|
| `start` | No | Current note or active state volume | `0`–`127` or `"ppp"`–`"fff"` | Starting volume |
| `end` | Yes | *(none)* | `0`–`127` or `"ppp"`–`"fff"` | Ending volume |

- When only one argument is supplied (`crescendo("ff")`), the sweep starts from the first note's volume (or the active state volume) and moves to `end`.
- Interpolates note volumes across the passage and records a semantic dynamic sweep per part (rendered as smooth `CC11` expression curves in Standard MIDI output).

<TryInPlayground>

```motif
main = [ C4/8, D, E, F, G, A, B, C5/2 ]
  | instrument("strings")
  | crescendo("pp", "ff")
```

</TryInPlayground>

---

### `decrescendo([start,] end)` / `diminuendo([start,] end)` {#decrescendo}

<a id="diminuendo"></a>

Linearly sweeps volume across the passage from `start` to `end`. `diminuendo()` is an alias for `decrescendo()`.

| Parameter | Required | Default | Accepted Values | Description |
|---|---|---|---|---|
| `start` | No | Current note or active state volume | `0`–`127` or `"ppp"`–`"fff"` | Starting volume |
| `end` | Yes | *(none)* | `0`–`127` or `"ppp"`–`"fff"` | Ending volume |

<TryInPlayground>

```motif
main = [ C5/8, B4, A, G, F, E, D, C/2 ]
  | instrument("strings")
  | decrescendo("ff", "pp")
```

</TryInPlayground>

---

### `sustain([enabled])` {#sustain}

Applies a sustain pedal hold across the duration of the passage and releases it at the end.

| Parameter | Required | Default | Accepted Values | Description |
|---|---|---|---|---|
| `enabled` | No | `1` (enabled) | `0` or `1` | Enable (`1`) or disable (`0`) pedal |

- Applying sustain per chord or measure via `each(sustain)` prevents consecutive harmonies from blurring together.

<TryInPlayground>

```motif
import std.chords

main = [ chords.I/2, chords.V/2, chords.vi/2, chords.IV/2 ]
  | each(arpeggiate)
  | each(sustain)
  | shift_octave(-1)
```

</TryInPlayground>

---

## Tempo & Timing

### `tempo(bpm)` {#tempo}

Sets the tempo at the start of the passage in beats per minute (BPM).

| Parameter | Required | Accepted Values | Description |
|---|---|---|---|
| `bpm` | Yes | Positive integer | Tempo in beats per minute |

<TryInPlayground>

```motif
phrase = [ C4/8, D, E, G, C5/4 ]

main = [
  phrase | tempo(90),
  phrase | tempo(150)
]
```

</TryInPlayground>

---

### `accelerando([start,] end)` {#accelerando}

Linearly sweeps the tempo across the passage from `start` BPM to `end` BPM.

| Parameter | Required | Default | Accepted Values | Description |
|---|---|---|---|---|
| `start` | No | Active tempo at start of passage | Positive integer | Starting BPM |
| `end` | Yes | *(none)* | Positive integer | Ending BPM |

<TryInPlayground>

```motif
main = [ C4/8, D, E, F, G, A, B, C5, C4/8, D, E, F, G, A, B, C5/2 ]
  | accelerando(80, 160)
```

</TryInPlayground>

---

### `ritardando([start,] end)` / `rit([start,] end)` {#ritardando}

<a id="rit"></a>

Linearly sweeps the tempo across the passage from `start` BPM to `end` BPM. `rit()` is an alias for `ritardando()`.

| Parameter | Required | Default | Accepted Values | Description |
|---|---|---|---|---|
| `start` | No | Active tempo at start of passage | Positive integer | Starting BPM |
| `end` | Yes | *(none)* | Positive integer | Ending BPM |

<TryInPlayground>

```motif
main = [ G4/4, F, E, D, C/2 ] | ritardando(120, 72)
```

</TryInPlayground>

---

### `fermata([multiplier])` {#fermata}

Extends the duration of notes, sustain holds, or a trailing rest ending at the end of the passage by `multiplier`.

| Parameter | Required | Default | Accepted Values | Description |
|---|---|---|---|---|
| `multiplier` | No | `2` | Positive integer or fraction (e.g., `3/2`) | Duration multiplier |

<TryInPlayground>

```motif
main = [ C4/4, E, G, C5/2 ] | fermata(3/2)
```

</TryInPlayground>

---

## Chords & Voicing

### `inversion(inversions)` {#inversion}

Inverts simultaneous chord notes grouped by part and onset time:
- Positive values (`inversions > 0`) shift the lowest pitch up by 1 octave, repeated `inversions` times.
- Negative values (`inversions < 0`) shift the highest pitch down by 1 octave, repeated `|inversions|` times.

| Parameter | Required | Accepted Values | Description |
|---|---|---|---|
| `inversions` | Yes | Integer (`1`, `2`, `-1`, etc.) | Number and direction of inversions |

<TryInPlayground>

```motif
triad = <C4, E, G>/2

main = [
  triad,
  triad | inversion(1),    // First inversion: <E4, G4, C5>
  triad | inversion(2),    // Second inversion: <G4, C5, E5>
  triad | inversion(-1)    // Downward inversion: <G3, C4, E4>
]
```

</TryInPlayground>

---

### `arpeggiate([step][, direction])` {#arpeggiate}

Lays out all notes in the passage sequentially, ordered by onset time and pitch.

| Parameter | Required | Default | Accepted Values | Description |
|---|---|---|---|---|
| `step` | No | Total duration / note count | Positive fraction (e.g., `1/8`, `1/16`) | Duration of each arpeggiated note |
| `direction` | No | `"asc"` | `"asc"`, `"ascending"`, `"up"`, `"desc"`, `"descending"`, `"down"` | Pitch sort order |

- When `step` is omitted, the passage's total duration is divided evenly across its notes (for example, a four-note half-note chord becomes four eighth notes).
- When `step` is supplied, each note receives duration `step` (whole-note fraction), and the total passage duration becomes `note_count * step`.
- `direction` may be passed alone as a string (`arpeggiate("desc")` or `arpeggiate(direction="desc")`).

<TryInPlayground>

```motif
import std.chords

c_maj7 = chords.add_octave(chords.Cmaj7/2)

main = [
  c_maj7 | arpeggiate(),                     // Evenly fills 1/2
  c_maj7 | arpeggiate("desc"),               // Descending, fills 1/2
  c_maj7 | arpeggiate(1/16, direction="asc") // Fast 16th-note sweep
]
```

</TryInPlayground>

---

### `roll(delay[, direction])` {#roll}

Staggers the start times of simultaneous chord notes by `delay` while keeping each chord's ending time fixed (shortening delayed notes accordingly).

| Parameter | Required | Default | Accepted Values | Description |
|---|---|---|---|---|
| `delay` | Yes | *(none)* | Non-negative fraction (e.g., `1/32`, `1/48`) | Stagger delay per note |
| `direction` | No | `"asc"` | `"asc"`, `"ascending"`, `"up"`, `"desc"`, `"descending"`, `"down"` | Roll order |

<TryInPlayground>

```motif
import std.chords

main = [
  chords.add_octave(chords.Cmaj/1) | roll(1/32),
  chords.add_octave(chords.Gmaj/1) | roll(1/32, direction="desc")
] | instrument("harp")
```

</TryInPlayground>

---

## Key Changes & Mapping

### `key([tonic][, scale])` {#key}

Evaluates the passage within a scoped `tonic` key and/or `scale`, then restores the outer key and scale on exit.

| Parameter | Required | Default | Accepted Values | Description |
|---|---|---|---|---|
| `tonic` | At least one of `tonic` or `scale` | Active key | Supported key name (`"C"`, `"Eb"`, `"F#"`, etc.) | Scoped tonic key |
| `scale` | At least one of `tonic` or `scale` | Active scale | Supported scale name (`"major"`, `"minor"`, `"dorian"`, etc.) | Scoped scale |

- **Placement rule:** `key()` must appear at the **start of a pipeline** (alongside `each()` or chained `key()` calls), before post-evaluation transforms such as `part()`, `instrument()`, or `volume()`.
- Scale degrees (`1`, `2`, `3`, ...) and `std.chords` Roman numerals inside the passage resolve using the scoped key and scale, while absolute pitches (including `std.drums` definitions) remain fixed.
- See [Supported Keys & Scales](/reference/scales-and-instruments#scales) for the list of supported key tonics and scales.

<TryInPlayground>

```motif
metadata: { key: "C", scale: "major", tempo: 112 }

import std.chords

cadence = [ chords.I/2, chords.IV/2, chords.V/2, chords.I/2 ]
  | shift_octave(-1)

main = [
  cadence,
  cadence | key("Eb"),
  cadence | key(scale="minor")
]
```

</TryInPlayground>

---

### `each(fn, ...args)` {#each}

Applies a built-in function or user-defined template individually to each child element of a sequence `[...]` or superposition `{...}`.

| Parameter | Required | Accepted Values | Description |
|---|---|---|---|
| `fn` | Yes | Built-in function name or template name | Function or template applied per element |
| `...args` | No | Positional and/or keyword arguments | Extra arguments forwarded to `fn` |

- **Placement rule:** `each()` is only valid on sequences or superpositions (or chained after another `each()` or `key()`), never after post-evaluation transforms such as `volume()` or `part()`.
- Passing `each` itself (`each(each, fn, ...args)`) maps a transform into nested inner collections.

<TryInPlayground>

```motif
import std.chords

main = [ chords.I/2, chords.V/2, chords.vi/2, chords.IV/2 ]
  | each(chords.add_octave)
  | each(arpeggiate, direction="asc")
  | each(sustain)
  | shift_octave(-1)
  | instrument("harp")
```

</TryInPlayground>
