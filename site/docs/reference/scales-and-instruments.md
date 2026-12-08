# Scales, Dynamics & Instruments

## Supported Keys & Scales {#scales}

### Supported Key Tonics

`C`, `C#`, `Db`, `D`, `D#`, `Eb`, `E`, `F`, `F#`, `Gb`, `G`, `G#`, `Ab`, `A`, `A#`, `Bb`, `B`

### Supported Scales

| Scale Name | Semitone Offsets from Tonic | Notes in Key of `C` |
|---|---|---|
| `major` | `0, 2, 4, 5, 7, 9, 11` | `C, D, E, F, G, A, B` |
| `minor` / `natural_minor` | `0, 2, 3, 5, 7, 8, 10` | `C, D, Eb, F, G, Ab, Bb` |
| `harmonic_minor` | `0, 2, 3, 5, 7, 8, 11` | `C, D, Eb, F, G, Ab, B` |
| `melodic_minor` | `0, 2, 3, 5, 7, 9, 11` | `C, D, Eb, F, G, A, B` |
| `dorian` | `0, 2, 3, 5, 7, 9, 10` | `C, D, Eb, F, G, A, Bb` |
| `phrygian` | `0, 1, 3, 5, 7, 8, 10` | `C, Db, Eb, F, G, Ab, Bb` |
| `lydian` | `0, 2, 4, 6, 7, 9, 11` | `C, D, E, F#, G, A, B` |
| `mixolydian` | `0, 2, 4, 5, 7, 9, 10` | `C, D, E, F, G, A, Bb` |
| `locrian` | `0, 1, 3, 5, 6, 8, 10` | `C, Db, Eb, F, Gb, Ab, Bb` |
| `pentatonic_major` | `0, 2, 4, 7, 9` | `C, D, E, G, A` |
| `pentatonic_minor` | `0, 3, 5, 7, 10` | `C, Eb, F, G, Bb` |

---

## Dynamic Markings {#dynamics}

Dynamic strings work in `metadata: { volume: ... }`, `volume()`, `crescendo()`, and `decrescendo()` / `diminuendo()`, alongside raw integers `0`–`127`:

| Marking | Volume / Velocity | Musical Meaning |
|---|---|---|
| `"ppp"` | `16` | Pianississimo (extremely soft) |
| `"pp"` | `33` | Pianissimo (very soft) |
| `"p"` | `49` | Piano (soft) |
| `"mp"` | `64` | Mezzo-piano (moderately soft) |
| `"mf"` | `80` | Mezzo-forte (moderately loud, default) |
| `"f"` | `96` | Forte (loud) |
| `"ff"` | `112` | Fortissimo (very loud) |
| `"fff"` | `127` | Fortississimo (extremely loud) |

---

## MIDI Channel & Part Routing {#midi-channels}

- **Named string parts** (e.g., `part("melody")`, `part("bass")`) are automatically assigned distinct channels (`0`–`8`, `10`–`15`) and separate named tracks when compiled to MIDI.
- **Percussion reservation:** The part names `"drums"`, `"drum"`, and `"percussion"` (case-insensitive) always route to **MIDI channel `9`** (the General MIDI percussion channel).
- **Explicit integer parts (`0`–`15`):** Integer part indices map directly to that MIDI channel number.
- **Channel limit:** Standard MIDI supports 16 channels total, with channel `9` reserved for drums, allowing up to **15 simultaneous non-drum parts**.

---

## General MIDI Instruments {#instruments}

Instrument names passed to `instrument("...")` are matched ignoring case, spaces, underscores, and hyphens, so `"Acoustic Grand Piano"`, `"acoustic_grand_piano"`, and `"acousticgrandpiano"` all resolve identically. Integer program numbers `0`–`127` are also accepted.

### Piano (0–7)

| Program | Instrument | Accepted Names / Aliases |
|---|---|---|
| 0 | Acoustic Grand Piano | `acousticgrandpiano`, `grandpiano`, `piano` |
| 1 | Bright Acoustic Piano | `brightacousticpiano`, `brightpiano` |
| 2 | Electric Grand Piano | `electricgrandpiano` |
| 3 | Honky-Tonk Piano | `honkytonkpiano`, `honkytonk` |
| 4 | Electric Piano 1 | `electricpiano1`, `electricpiano` |
| 5 | Electric Piano 2 | `electricpiano2` |
| 6 | Harpsichord | `harpsichord` |
| 7 | Clavinet | `clavinet`, `clavi` |

### Chromatic Percussion (8–15)

| Program | Instrument | Accepted Names / Aliases |
|---|---|---|
| 8 | Celesta | `celesta` |
| 9 | Glockenspiel | `glockenspiel`, `glock` |
| 10 | Music Box | `musicbox` |
| 11 | Vibraphone | `vibraphone`, `vibes` |
| 12 | Marimba | `marimba` |
| 13 | Xylophone | `xylophone` |
| 14 | Tubular Bells | `tubularbells` |
| 15 | Dulcimer | `dulcimer` |

### Organ (16–23)

| Program | Instrument | Accepted Names / Aliases |
|---|---|---|
| 16 | Drawbar Organ | `drawbarorgan` |
| 17 | Percussive Organ | `percussiveorgan` |
| 18 | Rock Organ | `rockorgan` |
| 19 | Church Organ | `churchorgan` |
| 20 | Reed Organ | `reedorgan` |
| 21 | Accordion | `accordion` |
| 22 | Harmonica | `harmonica` |
| 23 | Tango Accordion | `tangoaccordion` |

### Guitar (24–31)

| Program | Instrument | Accepted Names / Aliases |
|---|---|---|
| 24 | Acoustic Guitar Nylon | `nylonguitar`, `acousticguitarnylon`, `nylonacoustic` |
| 25 | Acoustic Guitar Steel | `steelguitar`, `acousticguitarsteel`, `steelacoustic` |
| 26 | Electric Guitar Jazz | `jazzguitar`, `electricguitarjazz` |
| 27 | Electric Guitar Clean | `cleanguitar`, `electricguitarclean` |
| 28 | Electric Guitar Muted | `mutedguitar`, `electricguitarmuted` |
| 29 | Overdriven Guitar | `overdrivenguitar` |
| 30 | Distortion Guitar | `distortionguitar` |
| 31 | Guitar Harmonics | `guitarharmonics` |

### Bass (32–39)

| Program | Instrument | Accepted Names / Aliases |
|---|---|---|
| 32 | Acoustic Bass | `acousticbass` |
| 33 | Electric Bass Finger | `fingerbass`, `electricbassfinger` |
| 34 | Electric Bass Pick | `pickbass`, `electricbasspick` |
| 35 | Fretless Bass | `fretlessbass` |
| 36 | Slap Bass 1 | `slapbass1` |
| 37 | Slap Bass 2 | `slapbass2` |
| 38 | Synth Bass 1 | `synthbass1`, `synthbass` |
| 39 | Synth Bass 2 | `synthbass2` |

### Strings (40–47)

| Program | Instrument | Accepted Names / Aliases |
|---|---|---|
| 40 | Violin | `violin` |
| 41 | Viola | `viola` |
| 42 | Cello | `cello` |
| 43 | Contrabass Double Bass | `contrabass`, `doublebass` |
| 44 | Tremolo Strings | `tremolostrings` |
| 45 | Pizzicato Strings | `pizzicato`, `pizzicatostrings` |
| 46 | Orchestral Harp | `harp`, `orchestralharp` |
| 47 | Timpani | `timpani` |

### Ensemble (48–55)

| Program | Instrument | Accepted Names / Aliases |
|---|---|---|
| 48 | String Ensemble 1 | `strings`, `stringensemble1` |
| 49 | String Ensemble 2 | `stringensemble2` |
| 50 | Synth Strings 1 | `synthstrings1` |
| 51 | Synth Strings 2 | `synthstrings2` |
| 52 | Choir Aahs | `choir`, `choiraahs` |
| 53 | Voice Oohs | `voiceoohs` |
| 54 | Synth Voice | `synthvoice`, `synthvox` |
| 55 | Orchestra Hit | `orchestrahit`, `orchhit` |

### Brass (56–63)

| Program | Instrument | Accepted Names / Aliases |
|---|---|---|
| 56 | Trumpet | `trumpet` |
| 57 | Trombone | `trombone` |
| 58 | Tuba | `tuba` |
| 59 | Muted Trumpet | `mutedtrumpet` |
| 60 | French Horn | `frenchhorn`, `horn` |
| 61 | Brass Section | `brass`, `brasssection` |
| 62 | Synth Brass 1 | `synthbrass1` |
| 63 | Synth Brass 2 | `synthbrass2` |

### Reed (64–71)

| Program | Instrument | Accepted Names / Aliases |
|---|---|---|
| 64 | Soprano Sax | `sopranosax` |
| 65 | Alto Sax | `altosax` |
| 66 | Tenor Sax | `tenorsax` |
| 67 | Baritone Sax | `baritonesax` |
| 68 | Oboe | `oboe` |
| 69 | English Horn | `englishhorn` |
| 70 | Bassoon | `bassoon` |
| 71 | Clarinet | `clarinet` |

### Pipe (72–79)

| Program | Instrument | Accepted Names / Aliases |
|---|---|---|
| 72 | Piccolo | `piccolo` |
| 73 | Flute | `flute` |
| 74 | Recorder | `recorder` |
| 75 | Pan Flute | `panflute` |
| 76 | Blown Bottle | `blownbottle` |
| 77 | Shakuhachi | `shakuhachi` |
| 78 | Whistle | `whistle` |
| 79 | Ocarina | `ocarina` |

### Synth Lead (80–87)

| Program | Instrument | Accepted Names / Aliases |
|---|---|---|
| 80 | Lead 1 Square | `square`, `lead1square`, `squarelead` |
| 81 | Lead 2 Sawtooth | `sawtooth`, `lead2sawtooth`, `sawtoothlead`, `saw` |
| 82 | Lead 3 Calliope | `lead3calliope` |
| 83 | Lead 4 Chiff | `lead4chiff` |
| 84 | Lead 5 Charang | `lead5charang` |
| 85 | Lead 6 Voice | `lead6voice` |
| 86 | Lead 7 Fifths | `lead7fifths` |
| 87 | Lead 8 Bass Lead | `lead8basslead` |

### Synth Pad (88–95)

| Program | Instrument | Accepted Names / Aliases |
|---|---|---|
| 88 | Pad 1 New Age | `pad1newage` |
| 89 | Pad 2 Warm | `warmpad`, `pad2warm` |
| 90 | Pad 3 Polysynth | `pad3polysynth` |
| 91 | Pad 4 Choir | `pad4choir` |
| 92 | Pad 5 Bowed | `pad5bowed` |
| 93 | Pad 6 Metallic | `pad6metallic` |
| 94 | Pad 7 Halo | `pad7halo` |
| 95 | Pad 8 Sweep | `pad8sweep` |

### Synth Effects (96–103)

| Program | Instrument | Accepted Names / Aliases |
|---|---|---|
| 96 | FX 1 Rain | `fx1rain` |
| 97 | FX 2 Soundtrack | `fx2soundtrack` |
| 98 | FX 3 Crystal | `fx3crystal` |
| 99 | FX 4 Atmosphere | `fx4atmosphere` |
| 100 | FX 5 Brightness | `fx5brightness` |
| 101 | FX 6 Goblins | `fx6goblins` |
| 102 | FX 7 Echoes | `fx7echoes` |
| 103 | FX 8 Sci-Fi | `fx8scifi` |

### Ethnic (104–111)

| Program | Instrument | Accepted Names / Aliases |
|---|---|---|
| 104 | Sitar | `sitar` |
| 105 | Banjo | `banjo` |
| 106 | Shamisen | `shamisen` |
| 107 | Koto | `koto` |
| 108 | Kalimba | `kalimba` |
| 109 | Bagpipe | `bagpipe` |
| 110 | Fiddle | `fiddle` |
| 111 | Shanai | `shanai` |

### Percussive (112–119)

| Program | Instrument | Accepted Names / Aliases |
|---|---|---|
| 112 | Tinkle Bell | `tinklebell` |
| 113 | Agogo | `agogo` |
| 114 | Steel Drums | `steeldrums`, `steeldrum` |
| 115 | Woodblock | `woodblock` |
| 116 | Taiko Drum | `taikodrum`, `taiko` |
| 117 | Melodic Tom | `melodictom` |
| 118 | Synth Drum | `synthdrum` |
| 119 | Reverse Cymbal | `reversecymbal` |

### Sound Effects (120–127)

| Program | Instrument | Accepted Names / Aliases |
|---|---|---|
| 120 | Guitar Fret Noise | `guitarfretnoise` |
| 121 | Breath Noise | `breathnoise` |
| 122 | Seashore | `seashore` |
| 123 | Bird Tweet | `birdtweet` |
| 124 | Telephone Ring | `telephonering` |
| 125 | Helicopter | `helicopter` |
| 126 | Applause | `applause` |
| 127 | Gunshot | `gunshot` |

---

## General MIDI Drum Kits {#drum-kits}

The following names (or program numbers) can be passed to `drums("...")` or `instrument("...")` to select a drum kit:

| Program | Drum Kit | Accepted Names / Aliases |
|---|---|---|
| 0 | Standard Kit | `standardkit`, `standard` |
| 8 | Room Kit | `roomkit`, `room` |
| 16 | Power Kit | `powerkit`, `power` |
| 24 | Electronic Kit | `electronickit`, `electronic`, `synthkit` |
| 32 | Jazz Kit | `jazzkit`, `jazz` |
| 40 | Brush Kit | `brushkit`, `brush` |
| 48 | Orchestra Kit | `orchestrakit`, `orchestradrums` |
| 56 | SFX Kit | `sfxkit` |
