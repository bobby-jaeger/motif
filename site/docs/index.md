---
layout: home

hero:
  name: Motif
  text: Write music with structure.
  tagline: A concise, structured language for writing, organizing, and compiling music.
  image:
    src: /motif_icon.png
    alt: Motif logo
  actions:
    - theme: brand
      text: Try Live Playground
      link: /playground
    - theme: alt
      text: Get Started
      link: /guide/introduction
    - theme: alt
      text: Language Guide
      link: /language/file-structure

features:
  - title: Musical Semantics First
    details: Express pitches, scale degrees, exact rational durations, chords, parts, tempos, and dynamics independently of playback or engraving details.
  - title: Reusable Structure & Templates
    details: Build compositions from sequences, parallel superpositions, parameterized templates, and element-wise each() pipelines.
  - title: Built-In Standard Libraries
    details: Import std.chords for chord builders and key-relative Roman numerals, and std.drums for standard percussion mappings.
  - title: Multi-Target Compilation & Tooling
    details: Compile to Standard MIDI (.mid) or readable text event tables, preview in the browser playground, or compose in VS Code.
---

## A Quick Taste of Motif

<TryInPlayground>

```motif
metadata: {
  key: "C",
  scale: "major",
  tempo: 100
}

import std.chords

melody = [ E5/4, G, F, D, E/2, C/2 ]
  | part("melody") | instrument("acousticgrandpiano")

backing = [ chords.I/2, chords.V/2, chords.vi/2, chords.I/2 ]
  | each(arpeggiate)
  | shift_octave(-1)
  | part("backing") | instrument("harp") | volume("mp")

main = { melody, backing }
```

</TryInPlayground>
