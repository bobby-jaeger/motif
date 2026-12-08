# File Structure & Metadata

A Motif source file (`.mtf`) consists of an optional `metadata` block at the top, followed by `import` statements, variable definitions, and template definitions.

## Comments & Whitespace

- Single-line comments begin with `//` and extend to the end of the line.
- `#` is **not** a comment character in Motif; it is reserved for sharp accidentals such as `F#4` and `4#`.
- Whitespace and line breaks are ignored outside tokens, allowing expressions and collections to span multiple lines freely.

```motif
// Single-line comment
melody = [ C4/4, D, E, F ] // Inline comment
```

## The `metadata` Block

An optional `metadata: { ... }` block configures the starting musical defaults and descriptive information for a file:

<TryInPlayground>

```motif
metadata: {
  title: "Morning Prelude",
  composer: "Composer Name",
  version: "1.0",
  key: "D",
  scale: "major",
  tempo: 96,
  octave: 4,
  duration: 1/4,
  volume: "mf",
  part: "piano", // trailing commas are allowed
}

main = [ 1, 2, 3, 5, 4, 3, 2, 1/2 ]
```

</TryInPlayground>

### Rules for `metadata`

- **Top of file only:** A file may contain **at most one** `metadata: { ... }` block, and it must appear as the very first non-comment statement (before any `import`, variable, or template definition).
- **No duplicate keys:** Listing the same key more than once inside `metadata` raises a compiler error.
- **Allowed value types:** Metadata values may be double-quoted strings (`"D"`), integers (`96`, `4`), or fractions (`1/4`, `3/8`).

### Recognized Musical `metadata` Keys

| Key | Default | Accepted Values | Effect |
|---|---|---|---|
| `key` | `"C"` | `"C"`, `"C#"`, `"Db"`, ..., `"B"` | Starting tonic key (see [Scales & Instruments](/reference/scales-and-instruments#scales)) |
| `scale` | `"major"` | Any supported scale name | Starting scale for scale degrees (`1`, `2`, `3`, ...) |
| `tempo` | `120` | Positive integer BPM | Starting tempo in beats per minute |
| `octave` | `4` | Integer (typically `0`–`8`) | Starting default octave |
| `duration` | `1/4` | Positive fraction (`1/8`, `3/8`) or integer (`1`, `2`, equivalent to `1/1`, `2/1` whole notes) | Starting default note duration |
| `volume` | `"mf"` (`80`) | `0`–`127` or `"ppp"`–`"fff"` | Starting note volume |
| `part` | `0` | String (`"melody"`) or integer (`0`–`15`) | Default part assignment |

Descriptive keys outside this table (such as `title`, `composer`, `version`, `source`, or `notes`) are ignored during musical evaluation and exposed for documentation and editor tooling.

## Other Structural Considerations

- **Immutable names:** Each variable or template name may be defined **only once** per scope. Redefining an existing name raises an error.
- **Reserved pitch tokens:** Single uppercase letters `A` through `G` (and pitch tokens such as `C4`, `F#`, or `Bb3`) are parsed as pitches rather than identifiers, so they cannot be used as variable, template, parameter, or import alias names.
- **Flexible declaration order:** Aside from `metadata` appearing at the top, `import` statements, variables, and templates may appear in any order. A variable or template can be referenced before it is defined or imported, as long as it is declared somewhere in the file (note that declaration order still determines the fallback compilation target when `main` is omitted).
- **Target selection:**
  - By default, compilation evaluates the top-level variable named **`main`**.
  - If `main` is not defined, compilation evaluates the **last top-level variable** defined in the file.
  - A specific variable can be targeted explicitly via the Target selector in the [Playground](/playground), the **`▶ Play`** action in [VS Code](/guide/vscode), or `--target <name>` in the [CLI](/reference/cli).
  - Templates (`name(x) = ...`) require arguments and cannot be compiled directly as targets.
