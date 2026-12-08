# Bundled Compositions

The [`examples/`](https://github.com/bobby-jaeger/motif/tree/main/examples) directory contains four complete, heavily commented Motif pieces arranged as a progressive tour of the language. Click any **Open in Playground** button below to load, inspect, and listen to the full arrangement in your browser.

---

## 01: Happy Birthday to You

A self-contained beginner arrangement with zero external imports.

- **Key concepts:** `metadata` block (`key`, `scale`, `tempo`), scale degrees (`1`–`7`) with `@octave` overrides, octave and duration inheritance, simple templates (`swung_rhythm`, `waltz_measure`), repetitions (`* 2`), and a closing `fermata()`.
- **Experiment ideas:** Change `key: "G"` to `"C"` or `"Eb"`, change `scale: "major"` to `"minor"`, or swap out `swung_rhythm` with `straight_rhythm`.

<TryInPlayground preset="01_happy_birthday" label="Open 01: Happy Birthday in Playground →" />

---

## 02: Ode to Joy

A multi-instrument arrangement of Beethoven's Symphony No. 9's main theme using an A-A'-B-A' song structure.

- **Key concepts:** Absolute pitches (`F#4`, `G`, `A`), dotted rhythms (`/4.`), reusable part-wrapper templates (`piano`, `strings`, `bass`, `percussion`), importing `std.drums`, and layering `crescendo()` + `ritardando()` on the grand reprise.
- **Experiment ideas:** Select individual targets such as `opening`, `finale`, or `drum_measure` from the Playground's Target selector.

<TryInPlayground preset="02_ode_to_joy" label="Open 02: Ode to Joy in Playground →" />

---

## 03: Korobeiniki (Modern Synth Arrangement)

An upbeat progressive retro-synth arrangement of the 1861 Russian folk song.

- **Key concepts:** `std.chords` Roman numerals (`i`, `iv`, `V`) with `inversion()`, higher-order `each()` pipelines mapping custom templates (`arp_bar`, `octave_bass`), default parameter values and keyword overrides (`step=1/8, reps=1`), scale-degree accidentals (`7#`), relative rests (`~/intro_first_half`), `accelerando()`, and mid-song scoped modulation (`| key("B")`) keeping drum pitches fixed.
- **Experiment ideas:** Change `scale: "minor"` to `"major"` and change `i  = chords.i` to `i = chords.I` and `iv = chords.iv` to `iv = chords.IV` for a completely different feel.

<TryInPlayground preset="03_korobeiniki" label="Open 03: Korobeiniki in Playground →" />

---

## 04: Canon in D

A full 16-round Baroque ensemble arrangement featuring harp, cello, and twin imitative violins.

- **Key concepts:** Chained `each()` pipelines deriving four distinct harp textures from one chord progression (ending with `each(sustain)` so the pedal lifts cleanly between chords), a parametric `trill()` ornament template using duration arithmetic `:(...)` and keyword overrides, staggered canon counterpoint, role-swapping part templates, dynamic arcs (`crescendo`, `decrescendo`), `ritardando()`, and `fermata()`.
- **Experiment ideas:** Vary the arrangement, moving different melodic lines between the instruments, or add more rounds to the canon.

<TryInPlayground preset="04_canon_in_d" label="Open 04: Canon in D in Playground →" />
