# Installation

You can run Motif locally using a standalone executable (no Python required) or install it as a Python package. To try the language with no local setup at all, open the [browser Live Playground](/playground).

## Option A: Standalone Executable (Fastest)

Prebuilt `motif` binaries for **Windows**, **macOS**, and **Linux** are published on the [GitHub Releases](https://github.com/bobby-jaeger/motif/releases) page. Both standard libraries (`std.chords` and `std.drums`) are bundled directly inside the executable.

1. Download the archive for your platform (`motif-windows-x64.zip`, `motif-macos-arm64.tar.gz`, or `motif-linux-x64.tar.gz`) and extract the `motif` executable (`motif.exe` on Windows).
2. Place `motif` in a directory on your system `PATH` (or alongside your `.mtf` project files). *(On macOS and Linux, `.tar.gz` archives normally preserve executable permissions; if needed, run `chmod +x motif`.)*
3. Verify the installation:

```bash
motif --version
```

## Option B: Install from Source (Python 3.11+)

If you have Python 3.11 or newer installed:

```bash
git clone https://github.com/bobby-jaeger/motif.git
cd motif
pip install ./compiler
motif --version
```

## Compiling Your First File

Save a `.mtf` file (or use one of the bundled files in `examples/`) and compile it:

```bash
motif examples/01_happy_birthday.mtf
```

This compiles `examples/01_happy_birthday.mtf` into `examples/01_happy_birthday.mid` in the same folder.

To check a file for errors without writing output, or print the compiled event summary to your terminal:

```bash
motif song.mtf --check
motif song.mtf -f text -o -
```

See the [CLI Reference](/reference/cli) for every command-line flag and option.

## Next Step: Editor Setup

For syntax highlighting, live diagnostics, autocomplete, and built-in offline playback inside your editor, set up the [VS Code Extension](/guide/vscode).
