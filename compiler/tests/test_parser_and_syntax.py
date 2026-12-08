"""Unit tests for Motif parser, syntax rules, durations, nesting, and metadata validation."""

from fractions import Fraction
import json
import os
import subprocess
import sys
import tempfile
import unittest

from lark import UnexpectedInput

from _helpers import cli_env

from motif.ast import DefinitionNode, DurationExprNode, NoteEventNode, PipelineNode, SequenceNode, SuperpositionNode
from motif.compiler import MotifCompilerError, NoteEvent, compile_program
from motif.parser import parse_motif


class TestParser(unittest.TestCase):
    def test_basic_ast_generation(self):
        # 1. Sequence assignment
        ast = parse_motif("ostinato = [5:1/8, 3, 2, 1]")
        self.assertEqual(len(ast.statements), 1)
        self.assertEqual(ast.statements[0].name, "ostinato")

        # 2. Imports
        ast = parse_motif('import "lib/patterns.mtf" as pat')
        self.assertEqual(len(ast.statements), 1)
        self.assertEqual(ast.statements[0].module_path, "lib/patterns.mtf")
        self.assertEqual(ast.statements[0].alias, "pat")

        # 3. Chord progression
        ast = parse_motif("chord_prog = [<C4, E4, G4>:1/4, <F4, A4, C5>/4]")
        self.assertEqual(len(ast.statements), 1)

        # 4. Pipelines
        ast = parse_motif("melody = [C4:1/8, D4, E4:1/4, ~:1/2] | transpose(2) | volume(100)")
        self.assertIsInstance(ast.statements[0].expression, PipelineNode)
        self.assertEqual(len(ast.statements[0].expression.calls), 2)

    def test_multiline_sharp_note(self):
        # Verify that sharp notes at the end of lines inside multiline sequences parse correctly as notes
        code = """baz = [
          A4/8, G#
        ]"""
        ast = parse_motif(code)
        seq = ast.statements[0].expression
        self.assertIsInstance(seq, SequenceNode)
        self.assertEqual(len(seq.events), 2)

        note1 = seq.events[0].expression
        note2 = seq.events[1].expression
        self.assertIsInstance(note1, NoteEventNode)
        self.assertIsInstance(note2, NoteEventNode)
        self.assertEqual(note1.pitch, "A4")
        self.assertIsInstance(note1.duration, DurationExprNode)
        self.assertEqual(note1.duration.op, '/')
        self.assertEqual(note1.duration.left.value, 1)
        self.assertEqual(note1.duration.right.value, 8)
        self.assertEqual(note2.pitch, "G#")
        self.assertIsNone(note2.duration)

    def test_sharp_comments_removed(self):
        # Verify that '#' comments are no longer supported and fail to parse as comments
        # Writing a comment with '#' should cause a parser error (UnexpectedInput)
        code = """
        // this is a valid comment
        melody = [C4] # this should fail
        """
        with self.assertRaises(UnexpectedInput):
            parse_motif(code)


class TestDottedDurations(unittest.TestCase):
    def test_dotted_durations(self):
        # 1. Single dot simple duration: C/2. -> equivalent to 3/4 whole note (3.0 beats)
        # Note: 1/2 whole note = 2.0 beats. Dotted is 2.0 * 1.5 = 3.0 beats.
        ast = parse_motif("main = [C4/2., D4/4]")
        struct, _ = compile_program(ast, 'main')
        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
        self.assertEqual(notes[0].duration, Fraction(3, 1)) # 3 beats
        self.assertEqual(notes[1].duration, Fraction(1, 1)) # 1 beat

        # 2. Single dot complex duration: C:5/8. -> equivalent to 15/16 whole note (3.75 beats)
        # 5/8 * 1.5 = 15/16 whole note. 15/16 * 4 = 15/4 beats.
        ast = parse_motif("main = [C4:5/8.]")
        struct, _ = compile_program(ast, 'main')
        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
        self.assertEqual(notes[0].duration, Fraction(15, 4)) # 3.75 beats

        # 3. Double dot simple duration: C/2.. -> equivalent to 7/8 whole note (3.5 beats)
        # 1/2 * 1.75 = 7/8 whole note. 7/8 * 4 = 7/2 = 3.5 beats.
        ast = parse_motif("main = [C4/2..]")
        struct, _ = compile_program(ast, 'main')
        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
        self.assertEqual(notes[0].duration, Fraction(7, 2)) # 3.5 beats

        # 4. Triple dot simple duration: C/4... -> equivalent to 15/32 whole note (1.875 beats)
        # 1/4 * 1.875 = 1/4 * 15/8 = 15/32 whole note. 15/32 * 4 = 15/8 = 1.875 beats.
        ast = parse_motif("main = [C4/4...]")
        struct, _ = compile_program(ast, 'main')
        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
        self.assertEqual(notes[0].duration, Fraction(15, 8)) # 1.875 beats


class TestASTNestingPreservation(unittest.TestCase):
    def test_sequence_nesting_preserved_and_musically_equivalent(self):
        # Nested sequences preserve AST structure for grouping (e.g. each()),
        # while evaluating to the exact same MusicalStructure as a flat sequence.
        code = """
        nested = [C4/8, [[D4, E4], F4, [G4, [A4, B4]]]]
        flat = [C4/8, D4, E4, F4, G4, A4, B4]
        """
        ast = parse_motif(code)
        nested_def = [stmt for stmt in ast.statements if isinstance(stmt, DefinitionNode) and stmt.name == 'nested'][0]
        expr = nested_def.expression
        self.assertIsInstance(expr, SequenceNode)
        self.assertEqual(len(expr.events), 2)
        self.assertIsInstance(expr.events[1].expression, SequenceNode)

        struct_nested, _ = compile_program(ast, 'nested')
        struct_flat, _ = compile_program(ast, 'flat')
        notes_nested = [(e.start_time, e.pitch, e.duration) for e in struct_nested.events if isinstance(e, NoteEvent)]
        notes_flat = [(e.start_time, e.pitch, e.duration) for e in struct_flat.events if isinstance(e, NoteEvent)]
        self.assertEqual(notes_nested, notes_flat)
        self.assertEqual(struct_nested.duration, struct_flat.duration)

    def test_superposition_nesting_preserved_and_musically_equivalent(self):
        # Nested superpositions preserve AST structure while evaluating identically to a flat superposition.
        code = """
        nested = {C4, {D4, {{E4, F4}}}}
        flat = {C4, D4, E4, F4}
        """
        ast = parse_motif(code)
        nested_def = [stmt for stmt in ast.statements if isinstance(stmt, DefinitionNode) and stmt.name == 'nested'][0]
        expr = nested_def.expression
        self.assertIsInstance(expr, SuperpositionNode)
        self.assertEqual(len(expr.events), 2)
        self.assertIsInstance(expr.events[1].expression, SuperpositionNode)

        struct_nested, _ = compile_program(ast, 'nested')
        struct_flat, _ = compile_program(ast, 'flat')
        notes_nested = sorted((e.start_time, e.pitch, e.duration) for e in struct_nested.events if isinstance(e, NoteEvent))
        notes_flat = sorted((e.start_time, e.pitch, e.duration) for e in struct_flat.events if isinstance(e, NoteEvent))
        self.assertEqual(notes_nested, notes_flat)
        self.assertEqual(struct_nested.duration, struct_flat.duration)

    def test_inline_nesting_matches_variable_grouping_in_each(self):
        from motif.compiler import SustainEvent

        # [[a, b], c] | each(sustain) and sub = [a, b]; [sub, c] | each(sustain) must behave identically.
        code = """
        inline = [[C4, D4], E4] | each(sustain)
        sub = [C4, D4]
        via_var = [sub, E4] | each(sustain)
        """
        ast = parse_motif(code)
        s_inline, _ = compile_program(ast, 'inline')
        s_var, _ = compile_program(ast, 'via_var')

        sustains_inline = [(e.start_time, e.duration) for e in s_inline.events if isinstance(e, SustainEvent)]
        sustains_var = [(e.start_time, e.duration) for e in s_var.events if isinstance(e, SustainEvent)]
        self.assertEqual(sustains_inline, [(Fraction(0), Fraction(2)), (Fraction(2), Fraction(1))])
        self.assertEqual(sustains_var, sustains_inline)

    def test_add_octave_chord_equivalence_preserved(self):
        # IR deduplication keeps {ch1, ch1 | inversion(1)} identical to <C4, E4, G4, C5> without AST flattening.
        code = """
        import "standard_chords.mtf" as chords
        ch1 = <C4, E4, G4>
        ch2 = chords.add_octave(ch1)
        direct = <C4, E4, G4, C5>

        arp_ch2 = [ch2] | each(arpeggiate, 1/8)
        arp_direct = [direct] | each(arpeggiate, 1/8)
        dur_ch2 = ch2/2
        dur_direct = direct/2
        """
        ast = parse_motif(code)
        for pair in [('arp_ch2', 'arp_direct'), ('dur_ch2', 'dur_direct')]:
            s1, _ = compile_program(ast, pair[0])
            s2, _ = compile_program(ast, pair[1])
            n1 = [(e.start_time, e.pitch, e.duration) for e in s1.events if isinstance(e, NoteEvent)]
            n2 = [(e.start_time, e.pitch, e.duration) for e in s2.events if isinstance(e, NoteEvent)]
            self.assertEqual(n1, n2)
            self.assertEqual(s1.duration, s2.duration)

    def test_mixed_nesting_preserved(self):
        # Sequence in superposition or vice-versa should retain structure
        code = "main = {C4, [D4, E4]}"
        ast = parse_motif(code)
        main_def = [stmt for stmt in ast.statements if isinstance(stmt, DefinitionNode) and stmt.name == 'main'][0]
        expr = main_def.expression
        self.assertTrue(isinstance(expr, SuperpositionNode))
        self.assertEqual(len(expr.events), 2)
        self.assertTrue(isinstance(expr.events[1].expression, SequenceNode))

    def test_repeats_preserved(self):
        # Nested sequences with repeats > 1 should retain structure
        code = "main = [C4, [D4, E4] * 2]"
        ast = parse_motif(code)
        main_def = [stmt for stmt in ast.statements if isinstance(stmt, DefinitionNode) and stmt.name == 'main'][0]
        expr = main_def.expression
        self.assertTrue(isinstance(expr, SequenceNode))
        self.assertEqual(len(expr.events), 2)
        self.assertEqual(expr.events[1].repeat, 2)
        self.assertTrue(isinstance(expr.events[1].expression, SequenceNode))


class TestMetadataAndSyntaxEdgeCases(unittest.TestCase):
    def test_inline_metadata_disallowed(self):
        from lark.exceptions import UnexpectedInput

        inline_seq = """
        song = [
            metadata: { key: "C", scale: "major" },
            1:1/4, 3, 5
        ]
        """
        with self.assertRaises(UnexpectedInput):
            parse_motif(inline_seq)

        inline_assign = """
        x = metadata: { key: "G" }
        """
        with self.assertRaises(UnexpectedInput):
            parse_motif(inline_assign)

        old_syntax = """
        metadata { key: "C", scale: "major" }
        main = [1, 3, 5]
        """
        with self.assertRaises(UnexpectedInput):
            parse_motif(old_syntax)

    def test_dotted_duration_fraction_parsing(self):
        # 1. Dotted scale degree in note context (1/4., 2/4., 8/4..)
        struct, _ = compile_program(parse_motif("main = [1/4., 2/4., 8/4..]"), 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual([(n.pitch, n.duration) for n in notes], [
            (60, Fraction(3, 2)),  # C4 dotted quarter
            (62, Fraction(3, 2)),  # D4 dotted quarter
            (72, Fraction(7, 4)),  # C5 double-dotted quarter
        ])

        # 2. Dotted fraction passed as template duration argument (e.g. trill(D5, 1/4., 8))
        code_trill = """
        trill(note, dur, subdiv) = [[note:(dur / (subdiv * 2)), note:(dur / (subdiv * 2)) | transpose(2)] * subdiv]
        main = trill(D5, 1/4., 8)
        """
        struct_trill, _ = compile_program(parse_motif(code_trill), 'main')
        self.assertEqual(struct_trill.duration, Fraction(3, 2))  # dotted quarter = 1.5 beats
        trill_notes = [ev for ev in struct_trill.events if isinstance(ev, NoteEvent)]
        self.assertEqual(len(trill_notes), 16)
        self.assertTrue(all(n.duration == Fraction(3, 32) for n in trill_notes))

        # 3. Dotted fraction in built-in duration argument and parenthesized duration arithmetic
        struct_arp, _ = compile_program(parse_motif("main = <C4, E4, G4> | arpeggiate(1/8.)"), 'main')
        arp_notes = sorted([ev for ev in struct_arp.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual([n.duration for n in arp_notes], [Fraction(3, 4), Fraction(3, 4), Fraction(3, 4)])

        struct_expr, _ = compile_program(parse_motif("main = C4:(1/4. + 1/8)"), 'main')
        self.assertEqual(struct_expr.duration, Fraction(2))

        # 4. Dotted fraction freezes call-site octave in template arguments
        struct_freeze, _ = compile_program(parse_motif("foo(x, y) = [x, y, x]\nmain = foo(2/4., 1@5)"), 'main')
        freeze_notes = sorted([ev for ev in struct_freeze.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual([(n.pitch, n.duration) for n in freeze_notes], [
            (62, Fraction(3, 2)),
            (72, Fraction(3, 2)),
            (62, Fraction(3, 2)),
        ])

    def test_metadata_top_of_file_placement_trailing_commas_and_duplicate_keys(self):
        # 1. Comments, blank lines, trailing commas, and empty metadata block at top of file are valid
        code_valid = """
        // File header comment

        // Another comment
        metadata: {
            title: "Trailing Comma Song",
            key: "D",
            scale: "major",
            tempo: 132,
        }
        main = [1/4, 3, 5]
        """
        struct, state = compile_program(parse_motif(code_valid), 'main')
        self.assertEqual(state.key, "D")
        self.assertEqual(state.bpm, 132.0)
        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
        self.assertEqual([n.pitch for n in notes], [62, 66, 69])

        # Single-item trailing comma and empty metadata block
        struct_single, state_single = compile_program(parse_motif('metadata: { tempo: 90, }\nmain = C4'), 'main')
        self.assertEqual(state_single.bpm, 90.0)
        self.assertEqual(len([ev for ev in struct_single.events if isinstance(ev, NoteEvent)]), 1)

        struct_empty, _ = compile_program(parse_motif('metadata: {}\nmain = C4'), 'main')
        self.assertEqual(len([ev for ev in struct_empty.events if isinstance(ev, NoteEvent)]), 1)

        # 2. Metadata block after a definition fails
        code_after_def = """
        melody = [1, 3, 5]
        metadata: { key: "G" }
        main = melody
        """
        with self.assertRaises(MotifCompilerError) as ctx_def:
            compile_program(parse_motif(code_after_def), 'main')
        self.assertIn("must appear at the top of the file", str(ctx_def.exception))

        # 3. Metadata block after an import fails
        code_after_import = """
        import "midi_drums.mtf" as d
        metadata: { tempo: 120 }
        main = d.kick
        """
        with self.assertRaises(MotifCompilerError) as ctx_imp:
            compile_program(parse_motif(code_after_import), 'main')
        self.assertIn("must appear at the top of the file", str(ctx_imp.exception))

        # 4. Duplicate keys inside metadata block fail with exact line info
        code_dup_key = """metadata: {
    key: "C",
    tempo: 120,
    key: "G",
}
main = 1
"""
        with self.assertRaises(MotifCompilerError) as ctx_dup:
            compile_program(parse_motif(code_dup_key), 'main')
        self.assertIn("Duplicate metadata key 'key'", str(ctx_dup.exception))
        self.assertEqual(ctx_dup.exception.line, 4)

        # 5. CLI --check --json reports both misplaced metadata and duplicate keys cleanly
        python_exe = sys.executable
        env = cli_env()

        with tempfile.TemporaryDirectory() as tmpdir:
            bad_mtf = os.path.join(tmpdir, "bad_meta.mtf")
            with open(bad_mtf, "w", encoding="utf-8") as f:
                f.write('main = 1\nmetadata: {\n    key: "C",\n    key: "D",\n}\n')

            res = subprocess.run([python_exe, "-m", "motif", bad_mtf, "-c", "--json"], capture_output=True, text=True, env=env)
            self.assertEqual(res.returncode, 1)
            diags = json.loads(res.stdout)
            messages = [d["message"] for d in diags]
            self.assertTrue(any("must appear at the top of the file" in m for m in messages))
            dup_diag = next((d for d in diags if "Duplicate metadata key 'key'" in d["message"]), None)
            self.assertIsNotNone(dup_diag)
            self.assertEqual(dup_diag["line"], 4)
            self.assertEqual(dup_diag["length"], len("key"))

            # 6. Imported file with misplaced metadata block fails during import
            lib_mtf = os.path.join(tmpdir, "bad_lib.mtf")
            with open(lib_mtf, "w", encoding="utf-8") as f:
                f.write('note = C4\nmetadata: { key: "G" }\n')
            importer_mtf = os.path.join(tmpdir, "importer.mtf")
            with open(importer_mtf, "w", encoding="utf-8") as f:
                f.write('import "bad_lib.mtf" as lib\nmain = lib.note\n')

            with open(importer_mtf, "r", encoding="utf-8") as f:
                importer_ast = parse_motif(f.read(), filepath=importer_mtf)
            with self.assertRaises(MotifCompilerError) as ctx_lib:
                compile_program(importer_ast, 'main')
            self.assertIn("must appear at the top of the file", str(ctx_lib.exception))

    def test_key_metadata_validation(self):
        from motif.compiler import PITCH_OFFSETS, State, check_program

        # Valid keys from PITCH_OFFSETS succeed
        for valid_key in ("C", "F#", "Bb", "Eb", "C#"):
            self.assertIn(valid_key, PITCH_OFFSETS)
            ast = parse_motif(f'metadata: {{ key: "{valid_key}" }}\nmain = 1\n')
            struct, state = compile_program(ast, "main")
            self.assertEqual(state.key, valid_key)
            self.assertEqual(len(check_program(ast)), 0)
            self.assertGreater(len(struct.events), 0)

        # Invalid keys raise ValueError in State.apply_metadata and MotifCompilerError during compile/check
        for invalid_key in ("H", "Cm", "c", "invalid", ""):
            st = State()
            with self.assertRaises(ValueError) as ctx_state:
                st.apply_metadata({"key": invalid_key})
            self.assertIn(f"Unrecognized key name: '{invalid_key}'", str(ctx_state.exception))
            self.assertIn("Supported keys:", str(ctx_state.exception))

            ast = parse_motif(f'metadata: {{ key: "{invalid_key}" }}\nmain = 1\n')
            with self.assertRaises(MotifCompilerError) as ctx_compile:
                compile_program(ast, "main")
            self.assertIn(f"Unrecognized key name: '{invalid_key}'", str(ctx_compile.exception))

            errors = check_program(ast)
            self.assertEqual(len(errors), 1)
            self.assertIn(f"Unrecognized key name: '{invalid_key}'", str(errors[0]))

    def test_empty_and_comment_only_programs(self):
        from motif.compiler import check_program

        # 1. Empty, whitespace-only, and comment-only inputs parse and pass check_program()
        for source in ("", "   \n\t\n", "// just a comment\n// another line\n"):
            ast = parse_motif(source, filepath="empty.mtf")
            self.assertEqual(ast.statements, [])
            self.assertEqual(check_program(ast), [])

            # Explicit compilation still reports no definitions found
            with self.assertRaises(MotifCompilerError) as ctx:
                compile_program(ast)
            self.assertIn("No definitions found to compile", str(ctx.exception))

        # 2. Metadata-only and template-only files also pass check_program(), while compile_program() rejects them
        meta_only = parse_motif('metadata: { key: "D", tempo: 110 }\n')
        self.assertEqual(check_program(meta_only), [])
        with self.assertRaises(MotifCompilerError) as ctx_meta:
            compile_program(meta_only)
        self.assertIn("No definitions found to compile", str(ctx_meta.exception))

        tmpl_only = parse_motif('double(x) = [x, x]\n')
        self.assertEqual(check_program(tmpl_only), [])
        with self.assertRaises(MotifCompilerError) as ctx_tmpl:
            compile_program(tmpl_only)
        self.assertIn("No definitions found to compile", str(ctx_tmpl.exception))

        # 3. Importing an empty/comment-only file succeeds cleanly
        with tempfile.TemporaryDirectory() as tmpdir:
            empty_lib = os.path.join(tmpdir, "empty_lib.mtf")
            with open(empty_lib, "w", encoding="utf-8") as f:
                f.write("// placeholder library\n")
            song_path = os.path.join(tmpdir, "song.mtf")
            song_code = 'import "empty_lib.mtf" as lib\nmain = C4/4\n'
            ast_song = parse_motif(song_code, filepath=song_path)
            self.assertEqual(check_program(ast_song), [])
            struct, _ = compile_program(ast_song, "main")
            self.assertEqual(len(struct.events), 1)

        # 4. CLI --check --json, --analyze, and --dump-ast succeed on empty & comment-only stdin
        python_exe = sys.executable
        env = cli_env()

        for raw_input in (b"", b"// empty file\n"):
            res_check = subprocess.run(
                [python_exe, "-m", "motif", "-", "-c", "--json"],
                input=raw_input,
                capture_output=True,
                env=env,
            )
            self.assertEqual(res_check.returncode, 0, res_check.stderr.decode("utf-8", errors="replace"))
            self.assertEqual(json.loads(res_check.stdout.decode("utf-8")), [])

            res_analyze = subprocess.run(
                [python_exe, "-m", "motif", "-", "--analyze"],
                input=raw_input,
                capture_output=True,
                env=env,
            )
            self.assertEqual(res_analyze.returncode, 0, res_analyze.stderr.decode("utf-8", errors="replace"))
            analysis = json.loads(res_analyze.stdout.decode("utf-8"))
            self.assertEqual(analysis["definitions"], [])
            self.assertEqual(analysis["imports"], [])
            self.assertEqual(analysis["metadata"], {})

            res_ast = subprocess.run(
                [python_exe, "-m", "motif", "-", "--dump-ast"],
                input=raw_input,
                capture_output=True,
                env=env,
            )
            self.assertEqual(res_ast.returncode, 0, res_ast.stderr.decode("utf-8", errors="replace"))
            self.assertEqual(json.loads(res_ast.stdout.decode("utf-8"))["statements"], [])

    def test_format_parse_error_and_cli_syntax_errors(self):
        from motif.errors import format_parse_error

        # 1. '#' comment hint
        with self.assertRaises(UnexpectedInput) as ctx_hash:
            parse_motif("main = [C4] # bad comment\n")
        msg_hash = format_parse_error(ctx_hash.exception)
        self.assertIn("Unexpected character '#'", msg_hash)
        self.assertIn("use '//' for comments", msg_hash)

        # 2. UnexpectedToken avoids raw Lark internal terminal names (LPAR, RSQB, RBRACE, etc.)
        with self.assertRaises(UnexpectedInput) as ctx_tok:
            parse_motif("main = [C4, D4\n")
        msg_tok = format_parse_error(ctx_tok.exception)
        self.assertNotIn("RSQB", msg_tok)
        self.assertNotIn("$END", msg_tok)
        self.assertIn("Unexpected end of input", msg_tok)

        # 3. CLI --check --json surfaces formatted parse error cleanly
        python_exe = sys.executable
        env = cli_env()
        res = subprocess.run(
            [python_exe, "-m", "motif", "-", "-c", "--json"],
            input=b"main = [C4] # bad comment\n",
            capture_output=True,
            env=env,
        )
        self.assertEqual(res.returncode, 1)
        diags = json.loads(res.stdout.decode("utf-8"))
        self.assertEqual(len(diags), 1)
        self.assertIn("use '//' for comments", diags[0]["message"])

    def test_pitch_literal_definition_names_rejected(self):
        from motif.compiler import check_program

        invalid_sources = [
            ("A = [1, 2, 3]\nmain = [1]\n", "Variable name 'A'"),
            ("C4 = [C4, E4]\nmain = [1]\n", "Variable name 'C4'"),
            ("Bb = [1, 2]\nmain = [1]\n", "Variable name 'Bb'"),
            ("A(x) = [x, x]\nmain = [1]\n", "Template name 'A'"),
            ("import std.chords as C\nmain = [1]\n", "Import alias 'C'"),
        ]
        for source, expected_fragment in invalid_sources:
            ast = parse_motif(source)
            with self.assertRaises(MotifCompilerError) as ctx:
                compile_program(ast)
            self.assertIn(expected_fragment, str(ctx.exception))
            self.assertIn("conflicts with pitch literals", str(ctx.exception))

            errs = check_program(ast)
            self.assertTrue(
                any(expected_fragment in str(e) and "conflicts with pitch literals" in str(e) for e in errs),
                f"Expected check_program error for {source!r}, got {errs}",
            )
            self.assertFalse(
                any("never used" in str(e) for e in errs),
                f"Invalid pitch-literal name should not emit unused warning: {errs}",
            )


if __name__ == "__main__":
    unittest.main()
