# CLI Reference

The `motif` command compiles `.mtf` files into Standard MIDI (`.mid`) files or human-readable text event tables, checks files for errors, and inspects project structure.

## Usage

```text
motif [input] [options]
```

- `input`: Path to a `.mtf` file, or `-` to read from standard input (`stdin`).

## Options

| Flag | Description |
|---|---|
| `-o`, `--output <path>` | Output file path, or `-` to write output to standard output (`stdout`). Defaults to the input filename with `.mid` or `.txt`. |
| `-t`, `--target <name>` | Name of the top-level variable to compile. Defaults to `main`, or the last variable defined in the file if `main` is not defined. |
| `-f`, `--format <midi\|text>` | Output format (`midi` or `text`). Defaults to `midi`. |
| `-c`, `--check` | Check syntax, semantics, and unused definitions without writing an output file. |
| `--json` | Format `--check` diagnostics (or compile errors) as a JSON array on `stdout`. |
| `--filepath <path>` | Logical source path used for resolving relative imports, diagnostics, and default output naming when reading from `stdin`. |
| `--analyze` | Print JSON summary of definitions, templates, imports, metadata, scales, and pitch offsets, then exit. |
| `--dump-ast` | Print the parsed syntax tree as JSON to `stdout` and exit. |
| `--dump-stdlib <dir>` | Extract bundled standard library files (`standard_chords.mtf`, `midi_drums.mtf`) into `<dir>` and exit. |
| `-v`, `--verbose` | Print progress and event count details to `stderr`. |
| `-V`, `--version` | Print the compiler version and exit. |
| `-h`, `--help` | Show help message and exit. |

## Exit Codes

- `0`: Success (compilation succeeded, or `--check` found no errors or warnings).
- `1`: Failure (file error, syntax/semantic error, or `--check` reported errors or warnings).

## Common Commands

```bash
# Compile `main` (or last variable) to song.mid
motif song.mtf

# Compile a specific section (`chorus`) to a custom path
motif song.mtf -t chorus -o build/chorus.mid

# Check for errors and unused-definition warnings
motif song.mtf --check

# Print compiled musical events as a readable table
motif song.mtf -f text -o -

# Stream MIDI bytes from stdin to stdout (useful for pipelines and editors)
cat song.mtf | motif - --filepath song.mtf -f midi -o - > out.mid

# Extract the bundled standard libraries for local inspection
motif --dump-stdlib ./motif_stdlib
```
