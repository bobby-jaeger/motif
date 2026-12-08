# Motif Language Specification (`v0.8`)

This specification documents the exact syntax and semantics implemented in the `compiler/src/motif/` package (`parser.py`, `evaluator.py`, `builtins.py`, `templates.py`, `importer.py`, `theory.py`, `state.py`, `ir.py`, and `compiler.py`). Treat this document as the single source of truth for both compiler and IDE features.

---

## 1. Lexical Structure

| Token | Pattern | Priority | Notes |
|---|---|---|---|
| `COMMENT` | `//.*` | Ignored | Single-line comments only (`#` is **not** a comment) |
| `WS` | Standard whitespace | Ignored | |
| `FRACTION` | `[0-9]+/[0-9]+` | 3 | Preserves unreduced `orig_num`/`orig_den` via `MotifFraction` |
| `REL_REST` | `~/(?=[a-zA-Z_])` | 3 | Relative rest prefix before variable name |
| `PITCH` | `[A-G][#b]?[0-9]?(?![a-zA-Z_])` | 2 | Absolute pitch literal (e.g., `C4`, `F#`, `Bb3`) |
| `SCALE_DEGREE` | `[1-9][0-9]*(?:[#b](?:@-?[0-9]+)?\|@-?[0-9]+)(?![a-zA-Z0-9_])` | 2 | Suffixed scale degree literal (e.g., `4#`, `5@3`, `7b@-1`, `8#`, `9@5`); bare integers lex as `NUMBER` |
| `REST` | `~` | 2 | Rest symbol |
| `NUMBER` | `-?[0-9]+` | 1 | Signed integer (no floating-point or boolean literals exist) |
| `STRING` | `"[^"]*"` | 1 | Double-quoted string literal |
| `IDENTIFIER` | `[a-zA-Z_][a-zA-Z0-9_]*(?:\.[a-zA-Z_][a-zA-Z0-9_]*)*` | 1 | Supports dot-namespaced imports (`alias.name`) |
| `DOTS` | `\.+` | 1 | Duration prolongation dots |

**Lexical Reservation:** Single uppercase letters `A`–`G` and tokens matching `^[A-G][#b]?[0-9]?$` lex as `PITCH`, not `IDENTIFIER`, so they cannot be used as variable or template parameter names.

---

## 2. Program Structure & Top-Level Statements

```ebnf
program        ::= statement*
statement      ::= metadata_block | import_stmt | definition

metadata_block ::= "metadata" ":" "{" [ meta_list ] "}"
meta_list      ::= meta_item ( "," meta_item )* [ "," ]
meta_item      ::= IDENTIFIER ":" ( STRING | NUMBER | FRACTION )
import_stmt    ::= "import" STRING "as" IDENTIFIER
                 | "import" IDENTIFIER [ "as" IDENTIFIER ]
definition     ::= IDENTIFIER "=" expression
                 | IDENTIFIER "(" [ param_list ] ")" "=" expression
param_list     ::= param_def ( "," param_def )*
param_def      ::= IDENTIFIER [ "=" expression ]
arg_list       ::= call_arg ( "," call_arg )*
call_arg       ::= IDENTIFIER "=" expression | expression
```

- **Metadata Block:** A file may begin with at most one `metadata: { ... }` block (see Section 3).
- **Single Assignment / Immutability:** Each variable or template name may be defined only once per scope. Redefinition raises `MotifCompilerError`.
- **Imports:**
  - **Standard library module imports:** `import std.<name> [as <alias>]` (currently `std.chords` and `std.drums`) resolves directly against the bundled standard library (never shadowed by local files). `as <alias>` is optional and defaults to the module suffix (`chords` or `drums`).
  - **File path imports:** `import "path.mtf" as alias` (`as <alias>` is required) parses the target file in a sandboxed `State`, resolves transitive imports relative to that file, prefixes all imported definitions and internal references with `alias.`, and inserts them into the importer's environment. Search order for quoted imports:
    1. Absolute path (if given)
    2. Relative to the importing file's directory
    3. Frozen binary: `sys._MEIPASS/stdlib/<path>` → `sys._MEIPASS/<path>` → `<exe_dir>/stdlib/<path>` → `<exe_dir>/<path>`
    4. Unfrozen package: `compiler/src/motif/stdlib/<path>` → `compiler/src/motif/<path>`

---

## 3. Program Evaluation, State & Metadata

- **Target Selection:** Compilation evaluates a single top-level variable definition (`DefinitionNode`). By default, the compiler selects `main` if defined, otherwise the last top-level variable definition (overridable via `--target <name>`). Templates (`TemplateDefinitionNode`) cannot be compiled directly.

Evaluation threads a `State` object with the following defaults:

| Field | Default | Metadata Key(s) | Semantics |
|---|---|---|---|
| `octave` | `4` | `octave` (int) | Active default octave |
| `duration` | `Fraction(1, 1)` (1 beat) | `duration` (fraction or int) | Whole-note fraction (`* 4` beats); integer `N` is equivalent to `N/1` (`N * 4` beats) |
| `volume` | `80` (`"mf"`) | `volume` | Integer `0`–`127` or dynamic marking string |
| `part` | `0` | `part` | Named string part (e.g., `"lead"`, `"drums"`) or integer part index |
| `key` | `"C"` | `key` (string) | Tonic pitch validated against `PITCH_OFFSETS` (`C`, `C#`, `Db`, ..., `B`) |
| `scale` | `"major"` | `scale` (string) | Validated against `SCALES` |
| `bpm` | `120.0` | `tempo` (int) | Tempo in beats per minute |

- **Supported Scales (`SCALES`):**
  `major`, `minor`, `natural_minor`, `harmonic_minor`, `melodic_minor`, `dorian`, `phrygian`, `lydian`, `mixolydian`, `locrian`, `pentatonic_major`, `pentatonic_minor`.
- **Supported Dynamic Markings (`DYNAMIC_MARKINGS`):**
  `"ppp"` (16), `"pp"` (33), `"p"` (49), `"mp"` (64), `"mf"` (80), `"f"` (96), `"ff"` (112), `"fff"` (127).
- **Top-of-File Metadata (`metadata: { ... }`):**
  - A file may contain **at most one** `metadata: { ... }` block, and it must appear at the **very top of the file** (first non-comment, non-blank statement, before any `import` or definition). Optional trailing commas are supported, and duplicate keys raise `MotifCompilerError`.
  - Recognized state keys set the initial `State` and inject `TempoEvent` / `KeyChangeEvent` at `t = 0` when `tempo` / `key` / `scale` are specified. Extra descriptive keys (e.g., `title`, `composer`, `version`, `source`, `notes`) are ignored by evaluation and exposed by `--analyze`.

---

## 4. Pitches, Scale Degrees & Octave Inheritance

- **Absolute Pitches:** `<Letter>[#|b][Octave]` (e.g., `C4` = 60, `F#3`, `Bb`).
  - Formula: `semitones = (octave + 1) * 12 + pitch_offset`, clamped to `[0, 127]`.
  - An explicit octave digit updates `state.octave` for subsequent notes; omitting the octave inherits `state.octave`.
- **Scale Degrees:**
  - Any positive integer (`1`–`7`, `8`, `9`, ...) acts as a scale degree in note/chord contexts and wraps across octaves: `octave_shift = (degree - 1) // len(scale)`, `scale_index = (degree - 1) % len(scale)`.
  - Optional `#`/`b` accidentals and `@<octave>` overrides (including negative octaves) are supported on both single- and multi-digit scale degrees (e.g., `4#`, `5@3`, `7b@-1`, `8#`, `9@5`, `10b@3`).
  - Bare integers without `#`/`b`/`@` lex as `NUMBER` (`LiteralNode`) so numeric contexts (durations, repeat counts, built-in arguments) never require pitch-node coercion; suffixed scale degrees (`4#`, `9@5`) are strictly note pitches and cannot be used as numeric arguments.
  - Explicit `@octave` updates `state.octave`; otherwise inherits `state.octave`. Clamped to `[0, 127]`.

---

## 5. Durations & Rests

User-written durations represent **fractions of a whole note** and are multiplied by `4` to convert to internal **beats** (`Fraction`).

- **Simple Duration:** `/<value>` → `1 / value` whole notes (e.g., `C4/4` = 1 beat; `1/8` = scale degree 1, 1/2 beat).
- **Complex Duration:** `:<value>` → `value` whole notes (e.g., `C4:3/8` = 1.5 beats; `C4:2` = 8 beats).
- **Dotted Durations:** Trailing `.` characters multiply the duration by $(2^{d+1} - 1) / 2^d$ (1 dot = `3/2`, 2 dots = `7/4`, etc.). Valid on pitches (`C4/4.`), scale degrees (`1/4.`, `1@5/8..`), chords (`<1, 3, 5>/2.`), rests (`~/4.`), and variable events (`d.snare/4.`).
- **Duration Arithmetic:** Parenthesized expressions `(...)` supporting `+`, `-`, `*`, `/` over integers, fractions, scale degrees, and variable references (e.g., `C4:(1/4 + 1/8)` or `C4:(dur_var / 2)`).
- **Duration Inheritance:** Any explicit duration on a note, chord, rest, or variable event updates `state.duration` for subsequent elements in the same sequence.
- **Rests:**
  - `~` or `~<duration>`: silence of `state.duration` (updating `state.duration` if explicit).
  - `~/<var_name>` (**Relative Rest**): evaluates `<var_name>` in current state and produces silence matching its total duration (does *not* overwrite `state.duration`).

---

## 6. Compound Expressions, Scoping & Templates

```ebnf
expression     ::= repeat_expr ( "|" function_call )*
repeat_expr    ::= base_expr [ "*" repeat_count ]
```

- **Sequence `[e1, e2, ...]`:** Evaluates elements left-to-right, offsetting each element's events sequentially. **State flows forward** across elements. Nested sequences preserve their grouping in the AST (so `each()` sees grouped elements identically whether written inline or via a variable), while evaluating nested sequences produces the same musical output as a flat sequence.
- **Superposition `{e1, e2, ...}`:** Evaluates each branch at `t = 0` with an **isolated `state.copy()`**. State updates do not leak across branches or outside the superposition. Total duration is `max(branch_durations)`. Nested superpositions preserve their grouping in the AST while evaluating identically to a flat superposition.
- **Chord `<p1, p2, ...>[dur]`:** Simultaneous notes at `t = 0` sharing a duration. Pitches evaluate left-to-right so explicit octaves propagate across pitches within the chord (e.g., `<C3, E, G>` voices all three in octave 3) and update `state.octave`.
- **Repetition `expr * N`:** Evaluates `expr` `N` times sequentially. `N` can be an integer literal, variable reference, or integer arithmetic expression (e.g., `(reps * 2)`).
- **Variable Reference (`var`) & Variable Event (`var<dur>`):**
  - Evaluates `var` in a `state.copy()` so internal state mutations do not leak back to the caller (except `var<dur>` updates the caller's `state.duration` prior to evaluating `var`).
  - User variables are evaluated dynamically (not cached across calls) so variables like `foo = 1` or `d.kick` inherit the caller's active key, scale, octave, volume, part, and duration.
- **Templates `name(p1, p2=default) = body` & Calls `name(a1, p2=a2)`:**
  - **Default parameter values:** Template parameters may specify default expressions (`param=expr`). All defaulted parameters must appear after required parameters, parameter names must be unique and cannot contain dots or conflict with pitch literals.
  - **Keyword arguments:** Both template calls and built-in pipeline calls support `param=expr` keyword arguments (including forwarding through `each()`). Positional arguments must precede keyword arguments; duplicate or unknown keyword names raise `MotifCompilerError`.
  - **Call-by-AST-substitution & octave freezing:** Explicitly passed argument ASTs are deep-copied and relative octaves in `NoteEventNode`, `ChordNode`, and bare numeric/fraction `LiteralNode` arguments are **frozen** against the call site's active octave (advancing the caller's `state.octave` on explicit octaves, while keeping superposition branches isolated). Omitted defaulted arguments are frozen against the post-passed-args octave without leaking explicit default octaves back into the caller's `state.octave`.
  - Supports passing pitches, sequences, durations, repeat counts, and variables (including into `var<dur>` and `~/var`).

---

## 7. Built-In Pipeline Functions (`|`)

All pipeline functions operate on `struct.copy()` (pure with respect to input structures) and accept both positional and `name=expr` keyword arguments using the canonical parameter names shown below.

| Function | Signature | Semantics |
|---|---|---|
| `part` | `part(name)` | Sets `.part` on `NoteEvent`, `SustainEvent`, and `DynamicEvent` (string name or integer index). |
| `instrument` | `instrument(name)` | Sets `NoteEvent.instrument` (GM name string or `0`–`127` program int). Unrecognized string names emit a compiler warning and fall back to program `0` (Acoustic Grand Piano) in `MidiBackend`. |
| `drums` | `drums([kit])` | Shorthand for `part("drums")` on `NoteEvent`, `SustainEvent`, and `DynamicEvent`, plus optional `instrument(kit)` on `NoteEvent` (GM drum kit name string or program int). Unrecognized string kit names emit a compiler warning and fall back to program `0` (Standard Kit) in `MidiBackend`. |
| `transpose` | `transpose(steps)` | Shifts all `NoteEvent` pitches by `steps` semitones (clamped `[0, 127]`). |
| `shift_octave` | `shift_octave(octaves)` | Shifts all `NoteEvent` pitches relatively by `octaves * 12` semitones (positive or negative, clamped `[0, 127]`). |
| `volume` | `volume(value)` | Sets `NoteEvent.volume` (`0`–`127` or quoted dynamic marking `"ppp"`–`"fff"`). |
| `crescendo` / `decrescendo` / `diminuendo` | `crescendo([start,] end)` | Linearly interpolates `NoteEvent.volume` across `struct.duration` and records a semantic `DynamicEvent` sweep span (`start` → `end` over `struct.duration`) per part (rendered as smooth CC11 curves with post-sweep reset in `MidiBackend`). |
| `sustain` | `sustain([enabled])` | Inserts `SustainEvent(0, struct.duration)` per part present (enabled by default; pass `0` to disable or `1` to enable). |
| `tempo` | `tempo(bpm)` | Updates `state.bpm` and prepends `TempoEvent(0, bpm)`. |
| `accelerando` / `ritardando` / `rit` | `rit([start,] end)` | Replaces existing `TempoEvent`s with a linear sweep across event onset times + boundaries; updates `state.bpm = end`. |
| `fermata` | `fermata([multiplier])` | Default `multiplier = 2` (accepts integer or fraction, e.g., `3/2`). Stretches notes/sustain/dynamic sweeps ending at `struct.duration` (or trailing rest) by `multiplier`, updates `struct.duration`, and appends `FermataEvent`. |
| `inversion` | `inversion(inversions)` | Groups `NoteEvent`s by `(part, start_time)`; for chords (`len > 1`), shifts lowest note `+12` (`inversions > 0`) or highest note `-12` (`inversions < 0`), `|inversions|` times. |
| `arpeggiate` | `arpeggiate([step][, direction])` | Sorts all `NoteEvent`s by `(start_time, ±pitch)` (`"asc"`/`"ascending"`/`"up"` or `"desc"`/`"descending"`/`"down"`) and lays them out sequentially (`step * 4` beats each, or `struct.duration / count` if omitted). |
| `roll` | `roll(delay[, direction])` | Staggers simultaneous chord notes at each onset by `i * delay * 4` beats while keeping chord end time fixed (shortening delayed notes; `"asc"`/`"ascending"`/`"up"` or `"desc"`/`"descending"`/`"down"`). |
| `key` | `key([tonic][, scale])` | **Pre-evaluation context stage:** evaluates the passage in a scoped `tonic` (validated against `PITCH_OFFSETS`) and/or `scale` (validated against `SCALES`) and restores the outer key/scale on exit. Requires at least one of `tonic` or `scale`. Must appear at the start of a pipeline (alongside `each()` or chained `key()` calls) before post-evaluation transforms; works on variables containing internal transforms (e.g., `chorus \| key("Eb")`) and inside `each()`. Emits entry and scope-exit restoration `KeyChangeEvent`s (collapsing adjacent transitions and dropping trailing post-song restores). |
| `each` | `each(fn, ...args)` | Applies a built-in function or user template element-wise to each child of a `SequenceNode` or `SuperpositionNode` via **staged AST expansion** (unwrapping variables, template calls returning collections, repeated collections, and consecutive chained `each()` calls). Forwards both positional and keyword `...args` to `fn`. Strictly rejected on non-collections or after any non-`each` pipeline transform. |

- **Notes on `each()` semantics:**
  - **Staged AST expansion & repeats:** Each `each()` stage expands templates into the collection AST before the next `each()` stage runs, unrolling direct element repeats (`x * N`) at each stage. For example, with `double(x) = x * 2`, `[a, b] | each(double) | each(foo)` expands stage 1 to `[a * 2, b * 2]` and then invokes `foo` 4 times (`[foo(a), foo(a), foo(b), foo(b)]`), matching `[a * 2, b * 2] | each(foo)`. Inside a superposition `{...}`, repeated elements expand sequentially along their branch rather than simultaneously.
  - **Consistent grouping:** Because nested collections are not flattened at parse time, `[[a, b], c] | each(fn)` behaves identically to defining `sub = [a, b]` and evaluating `[sub, c] | each(fn)`. Both pass 2 elements (`[a, b]` and `c`) to `fn`. Nested `each(each, fn)` can be used to map into inner collections.

---

## 8. Bundled Standard Libraries (`compiler/src/motif/stdlib/`)

- **`std.chords` (`standard_chords.mtf`)**: Utility `add_octave(chord)`, chord-construction templates (`major`, `minor`, `sus4`, `sus2`, `dim`, `aug`, `maj7`, `min7`, `dom7`), Roman numeral major, minor, and diminished triads built on scale degrees (`I`–`vii`, `io`–`viio`), and named chords (`<Root>maj`/`M`, `min`/`m`, `dim`, `aug`, `sus4`/`sus`, `sus2`, `dom7`, `maj7`/`M7`, `min7`/`m7`) voiced around octave 4 across 17 root spellings (naturals, sharps, flats).
- **`std.drums` (`midi_drums.mtf`)**: 61 General MIDI percussion pitch definitions covering GM1 core (`35`–`81`: `B1`–`A5`) and GM2/Roland GS extensions (`27`–`34`: `D#1`–`A#1` including `high_q`, `slap`, `scratch_push`, `scratch_pull`, `sticks`, `square_click`, `metronome_click`, `metronome_bell`; and `82`–`87`: `A#5`–`D#6` including `shaker`, `jingle_bell`, `bell_tree` / `chimes` at `C6`, `castanets`, `mute_surdo`, `open_surdo`).
