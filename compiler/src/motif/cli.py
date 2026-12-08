import argparse
import io
import json
import os
import sys

from fractions import Fraction
from lark.exceptions import UnexpectedInput, UnexpectedToken

from motif import __version__
from motif.ast import (
    ChordNode,
    DefinitionNode,
    ImportNode,
    LiteralNode,
    MetadataNode,
    NoteEventNode,
    RestEventNode,
    TemplateDefinitionNode,
    VariableRefNode,
)
from motif.backends.midi import write_midi_file
from motif.compiler import check_program, compile_program
from motif.errors import format_parse_error
from motif.importer import STDLIB_MODULES
from motif.parser import parse_motif
from motif.theory import PITCH_OFFSETS, SCALES


def _format_default_preview(node) -> str:
    """Format a concise human-readable preview of a template parameter default expression."""
    if isinstance(node, LiteralNode):
        val = node.value
        if isinstance(val, str):
            return f'"{val}"'
        if isinstance(val, Fraction):
            orig_num = getattr(val, 'orig_num', val.numerator)
            orig_den = getattr(val, 'orig_den', val.denominator)
            dots = getattr(val, 'dots', 0)
            return f"{orig_num}/{orig_den}{'.' * dots}"
        return str(val)
    if isinstance(node, NoteEventNode) and node.duration is None:
        return str(node.pitch)
    if isinstance(node, VariableRefNode):
        return node.name
    if isinstance(node, RestEventNode) and node.duration is None:
        return "~"
    if isinstance(node, ChordNode) and node.duration is None:
        return "<" + ", ".join(str(p) for p in node.pitches) + ">"
    return "..."


def serialize_error(e: Exception, filepath: str) -> dict:
    message = format_parse_error(e) if isinstance(e, UnexpectedInput) else str(e)
    diag = {
        "severity": getattr(e, 'severity', 'error'),
        "message": message,
        "filepath": filepath,
        "line": None,
        "column": None,
        "length": None,
    }
    if hasattr(e, 'line') and e.line is not None:
        diag["line"] = e.line
    if hasattr(e, 'column') and e.column is not None:
        diag["column"] = e.column
    if hasattr(e, 'filepath') and e.filepath is not None:
        diag["filepath"] = e.filepath
    if hasattr(e, 'length') and e.length is not None:
        diag["length"] = e.length
    elif isinstance(e, UnexpectedToken):
        token = getattr(e, 'token', None)
        if token is not None and getattr(token, 'type', '') != '$END' and str(token):
            diag["length"] = len(str(token))
    return diag


def main():
    parser = argparse.ArgumentParser(description="Compile Motif (.mtf) files to Standard MIDI (.mid) files or Text dumps.")
    parser.add_argument("input", nargs="?", help="Path to the input Motif (.mtf) file, or '-' to read from stdin.")
    parser.add_argument("--filepath", help="Logical source filepath for relative import resolution, diagnostics, and default output naming when reading from stdin.")
    parser.add_argument("-o", "--output", help="Path to the output file. Defaults to same name as input with appropriate extension.")
    parser.add_argument("-t", "--target", help="Name of the definition variable to compile. Defaults to 'main' or the last defined variable.")
    parser.add_argument("-v", "--verbose", action="store_true", help="Print verbose compilation steps.")
    parser.add_argument("-V", "--version", action="version", version=f"Motif Compiler v{__version__}")
    parser.add_argument("-c", "--check", action="store_true", help="Check syntax and compilation without writing output file.")
    parser.add_argument("--json", action="store_true", help="Format diagnostics output as JSON (to be used with --check).")
    parser.add_argument("--analyze", action="store_true", help="Analyze definitions, templates, and imports as JSON and exit.")
    parser.add_argument("-f", "--format", choices=["midi", "text"], default="midi", help="Output format. Choices: midi, text. Defaults to midi.")
    parser.add_argument("--dump-ast", action="store_true", help="Print the parsed AST in JSON format to stdout and exit.")
    parser.add_argument("--dump-stdlib", help="Path to a directory where standard library files will be extracted, and exit.")

    args = parser.parse_args()

    if args.dump_stdlib:
        import shutil
        target_dir = args.dump_stdlib
        os.makedirs(target_dir, exist_ok=True)

        if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
            stdlib_source_dir = os.path.join(sys._MEIPASS, 'stdlib')
        else:
            stdlib_source_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'stdlib')

        stdlib_files = list(STDLIB_MODULES.values())
        for f in stdlib_files:
            src = os.path.join(stdlib_source_dir, f)
            if os.path.exists(src):
                shutil.copy2(src, os.path.join(target_dir, f))
                if args.verbose:
                    print(f"Extracted {f} to {target_dir}", file=sys.stderr)
            else:
                print(f"Warning: Standard library file {f} not found at {src}", file=sys.stderr)
        sys.exit(0)

    if not args.input:
        parser.print_help()
        sys.exit(0)

    use_stdin = args.input == "-"

    if use_stdin:
        source_path = args.filepath if args.filepath else "<stdin>"
        try:
            if hasattr(sys.stdin, "buffer"):
                code = sys.stdin.buffer.read().decode("utf-8")
            else:
                code = sys.stdin.read()
        except Exception as e:
            print(f"Error reading from stdin: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        source_path = args.input
        if not os.path.exists(args.input):
            print(f"Error: Input file '{args.input}' does not exist.", file=sys.stderr)
            sys.exit(1)

        try:
            with open(args.input, 'r', encoding='utf-8') as f:
                code = f.read()
        except Exception as e:
            print(f"Error reading input file: {e}", file=sys.stderr)
            sys.exit(1)

    if args.verbose and not args.json and not args.analyze:
        print(f"Parsing '{source_path}'...", file=sys.stderr)
    try:
        ast = parse_motif(code, filepath=source_path)
    except Exception as e:
        if args.json or args.analyze:
            print(json.dumps([serialize_error(e, source_path)], indent=2))
            sys.exit(1)
        else:
            print(f"Parser Error: {format_parse_error(e)}", file=sys.stderr)
            sys.exit(1)

    if args.dump_ast:
        print(json.dumps(ast.to_dict(), indent=2))
        sys.exit(0)

    if args.analyze:
        analysis = {
            "definitions": [],
            "imports": [],
            "metadata": {},
            "scales": SCALES,
            "pitch_offsets": PITCH_OFFSETS,
        }
        for idx, stmt in enumerate(ast.statements):
            if isinstance(stmt, MetadataNode) and idx == 0:
                for k, v in stmt.items.items():
                    analysis["metadata"][k] = str(v)
            elif isinstance(stmt, ImportNode):
                analysis["imports"].append({
                    "alias": stmt.alias,
                    "module_path": stmt.module_path,
                    "is_stdlib": stmt.is_stdlib,
                    "line": getattr(stmt, 'line', None),
                    "column": getattr(stmt, 'column', None),
                })
            elif isinstance(stmt, DefinitionNode):
                analysis["definitions"].append({
                    "name": stmt.name,
                    "type": "variable",
                    "line": getattr(stmt, 'line', None),
                    "column": getattr(stmt, 'column', None),
                })
            elif isinstance(stmt, TemplateDefinitionNode):
                entry = {
                    "name": stmt.name,
                    "type": "template",
                    "params": stmt.params,
                    "line": getattr(stmt, 'line', None),
                    "column": getattr(stmt, 'column', None),
                }
                if stmt.defaults:
                    entry["param_defaults"] = {
                        p: _format_default_preview(stmt.defaults[p])
                        for p in stmt.params
                        if p in stmt.defaults
                    }
                analysis["definitions"].append(entry)
        print(json.dumps(analysis, indent=2))
        sys.exit(0)

    if args.verbose and not args.json:
        print("Evaluating AST and compiling structures...", file=sys.stderr)

    if args.check:
        errors = check_program(ast)

        if errors:
            if args.json:
                serialized = [serialize_error(err, source_path) for err in errors]
                unique_serialized = []
                seen = set()
                for item in serialized:
                    key = (item["filepath"], item["severity"], item["message"], item["line"], item["column"])
                    if key not in seen:
                        seen.add(key)
                        unique_serialized.append(item)
                print(json.dumps(unique_serialized, indent=2))
                sys.exit(1)
            else:
                for err in errors:
                    prefix = "Warning" if getattr(err, 'severity', 'error') == 'warning' else "Compiler Error"
                    print(f"{prefix}: {err}", file=sys.stderr)
                sys.exit(1)
        else:
            if args.json:
                print(json.dumps([], indent=2))
            else:
                print("Check successful.")
            sys.exit(0)

    try:
        struct, state = compile_program(ast, target_var=args.target)
    except Exception as e:
        if args.json:
            print(json.dumps([serialize_error(e, source_path)], indent=2))
            sys.exit(1)
        else:
            print(f"Compiler Error: {e}", file=sys.stderr)
            sys.exit(1)

    if state.warnings and not args.json:
        for warn in state.warnings:
            print(f"Warning: {warn}", file=sys.stderr)

    output_path = args.output
    if not output_path:
        if source_path == "<stdin>":
            print("Error: Output path (-o/--output) or --filepath is required when compiling from stdin.", file=sys.stderr)
            sys.exit(1)
        base, _ = os.path.splitext(source_path)
        ext = ".mid" if args.format == "midi" else ".txt"
        output_path = base + ext

    if args.format == "midi":
        if output_path == "-":
            buf = io.BytesIO()
            try:
                write_midi_file(struct, buf)
                if sys.platform == "win32":
                    import msvcrt
                    msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
                sys.stdout.buffer.write(buf.getvalue())
                sys.stdout.buffer.flush()
            except Exception as e:
                print(f"Error streaming MIDI to stdout: {e}", file=sys.stderr)
                sys.exit(1)
            sys.exit(0)
        if args.verbose:
            print(f"Writing MIDI file to '{output_path}'...", file=sys.stderr)
        try:
            write_midi_file(struct, output_path)
            if args.verbose:
                print(f"Success! Compiled successfully. Saved {len(struct.events)} MIDI events.", file=sys.stderr)
        except Exception as e:
            print(f"Error writing MIDI file: {e}", file=sys.stderr)
            sys.exit(1)
    elif args.format == "text":
        from motif.backends.text import TextBackend
        if args.verbose and output_path != "-":
            print(f"Writing Text events to '{output_path}'...", file=sys.stderr)
        try:
            backend = TextBackend()
            backend.compile(struct, output_path)
            if args.verbose and output_path != "-":
                print(f"Success! Compiled successfully. Saved {len(struct.events)} text events.", file=sys.stderr)
        except Exception as e:
            print(f"Error writing Text events: {e}", file=sys.stderr)
            sys.exit(1)


__all__ = ["main", "serialize_error"]


if __name__ == "__main__":
    main()
