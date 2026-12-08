"""Regression tests for compiler core, importer, templates, IR, MIDI backend, and CLI invariants."""

from fractions import Fraction
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import mido

from _helpers import cli_env

from motif.backends.midi import MidiBackend, to_midi_key, write_midi_file
from motif.compiler import check_program, compile_program
from motif.errors import MotifCompilerError
from motif.ir import (
    DynamicEvent,
    FermataEvent,
    KeyChangeEvent,
    NoteEvent,
    SustainEvent,
    TempoEvent,
)
from motif.parser import parse_motif
from motif.theory import GM_INSTRUMENTS


class TestImportPrefixingAndCycles(unittest.TestCase):
    def test_imported_module_prefixes_nested_duration_args_and_each(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            lib_path = os.path.join(tmpdir, "lib.mtf")
            with open(lib_path, "w", encoding="utf-8") as f:
                f.write(
                    "\n".join([
                        "step = 2",
                        "dur = 1/8",
                        "n = C4",
                        "via_pipe = n | transpose(step)",
                        "via_kw_pipe = n | transpose(steps=step)",
                        "via_dur = n:dur",
                        "wrap(x) = x | transpose(step)",
                        "via_tmpl = wrap(n)",
                        "shift_by(x, amt) = x | transpose(amt)",
                        "via_each = [n, D4] | each(shift_by, step)",
                        "shadow(step) = n | transpose(steps=step)",
                        "via_shadow = shadow(5)",
                    ])
                    + "\n"
                )

            main_path = os.path.join(tmpdir, "main.mtf")
            code = (
                'import "lib.mtf" as lib\n'
                "a = lib.via_pipe\n"
                "b = lib.via_kw_pipe\n"
                "c = lib.via_dur\n"
                "d = lib.via_tmpl\n"
                "e = lib.via_each\n"
                "f = lib.via_shadow\n"
                "main = [a, b, c, d, e, f]\n"
            )
            ast = parse_motif(code, filepath=main_path)
            self.assertEqual(check_program(ast), [])

            sa, _ = compile_program(ast, "a")
            self.assertEqual([ev.pitch for ev in sa.events if isinstance(ev, NoteEvent)], [62])

            sb, _ = compile_program(ast, "b")
            self.assertEqual([ev.pitch for ev in sb.events if isinstance(ev, NoteEvent)], [62])

            sc, _ = compile_program(ast, "c")
            nc = [ev for ev in sc.events if isinstance(ev, NoteEvent)]
            self.assertEqual([(nc[0].pitch, nc[0].duration)], [(60, Fraction(1, 2))])

            sd, _ = compile_program(ast, "d")
            self.assertEqual([ev.pitch for ev in sd.events if isinstance(ev, NoteEvent)], [62])

            se, _ = compile_program(ast, "e")
            ne = sorted([ev for ev in se.events if isinstance(ev, NoteEvent)], key=lambda ev: ev.start_time)
            self.assertEqual([ev.pitch for ev in ne], [62, 64])

            sf, _ = compile_program(ast, "f")
            self.assertEqual([ev.pitch for ev in sf.events if isinstance(ev, NoteEvent)], [65])

    def test_circular_and_diamond_imports(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            a_path = os.path.join(tmpdir, "a.mtf")
            b_path = os.path.join(tmpdir, "b.mtf")
            self_path = os.path.join(tmpdir, "self_imp.mtf")
            c_path = os.path.join(tmpdir, "c.mtf")
            main_path = os.path.join(tmpdir, "main.mtf")

            with open(a_path, "w", encoding="utf-8") as f:
                f.write('import "b.mtf" as b\nx = C4\n')
            with open(b_path, "w", encoding="utf-8") as f:
                f.write('import "a.mtf" as a\ny = D4\n')
            with open(self_path, "w", encoding="utf-8") as f:
                f.write('import "self_imp.mtf" as s\nx = C4\n')
            with open(c_path, "w", encoding="utf-8") as f:
                f.write("base = E4\n")

            # Mutual cycle A <-> B
            ast_mutual = parse_motif('import "a.mtf" as a\nmain = a.x\n', filepath=main_path)
            with self.assertRaises(MotifCompilerError) as ctx_mutual:
                compile_program(ast_mutual, "main")
            self.assertIn("Circular import detected", str(ctx_mutual.exception))

            # Direct self-import
            with open(self_path, "r", encoding="utf-8") as f:
                ast_self = parse_motif(f.read(), filepath=self_path)
            with self.assertRaises(MotifCompilerError) as ctx_self:
                compile_program(ast_self, "x")
            self.assertIn("Circular import detected", str(ctx_self.exception))

            # Diamond import (main -> a2, b2 -> c) must still succeed
            a2_path = os.path.join(tmpdir, "a2.mtf")
            b2_path = os.path.join(tmpdir, "b2.mtf")
            with open(a2_path, "w", encoding="utf-8") as f:
                f.write('import "c.mtf" as c\nval = c.base\n')
            with open(b2_path, "w", encoding="utf-8") as f:
                f.write('import "c.mtf" as c\nval = c.base | transpose(2)\n')
            ast_diamond = parse_motif(
                'import "a2.mtf" as a\nimport "b2.mtf" as b\nmain = [a.val, b.val]\n',
                filepath=main_path,
            )
            struct_d, _ = compile_program(ast_diamond, "main")
            pitches_d = [
                ev.pitch
                for ev in sorted(struct_d.events, key=lambda e: e.start_time)
                if isinstance(ev, NoteEvent)
            ]
            self.assertEqual(pitches_d, [64, 66])


class TestTemplateLocationsAndRecursion(unittest.TestCase):
    def test_template_expansion_preserves_error_location(self):
        code = "bad(x) = [x, missing_var]\nmain = bad(C4)\n"
        ast = parse_motif(code, filepath="tmpl_err.mtf")
        with self.assertRaises(MotifCompilerError) as ctx:
            compile_program(ast, "main")
        err = ctx.exception
        self.assertEqual(err.filepath, "tmpl_err.mtf")
        self.assertEqual(err.line, 1)
        self.assertIsNotNone(err.column)
        self.assertIn("missing_var", str(err))

    def test_template_relative_rest_rejects_non_variable(self):
        code = "wait(x) = [~/x, C4]\nmain = wait([C4/4, D4/4])\n"
        with self.assertRaises(MotifCompilerError) as ctx:
            compile_program(parse_motif(code), "main")
        self.assertIn("requires a variable reference argument", str(ctx.exception))

    def test_template_and_scalar_cycle_detection(self):
        # Direct & mutual template recursion hit depth guard cleanly
        for bad_tmpl in (
            "f(x) = [f(x)]\nmain = f(C4)\n",
            "f(x) = [g(x)]\ng(x) = [f(x)]\nmain = f(C4)\n",
        ):
            with self.assertRaises(MotifCompilerError) as ctx:
                compile_program(parse_motif(bad_tmpl), "main")
            self.assertIn("Maximum template expansion depth", str(ctx.exception))

        # Nested non-cyclic template calls continue to work
        nested_code = "double(x) = [x, x]\nmain = double(double(C4))\n"
        struct_ok, _ = compile_program(parse_motif(nested_code), "main")
        self.assertEqual(len([e for e in struct_ok.events if isinstance(e, NoteEvent)]), 4)

        # Circular scalar duration & repeat references raise Circular reference error
        for bad_scalar in (
            "a = b\nb = a\nmain = C4:a\n",
            "a = b\nb = a\nmain = C4 * a\n",
        ):
            with self.assertRaises(MotifCompilerError) as ctx_s:
                compile_program(parse_motif(bad_scalar), "main")
            self.assertIn("Circular reference detected", str(ctx_s.exception))


class TestDomainValidation(unittest.TestCase):
    def test_invalid_tempo_duration_repeat_and_sweep_bounds_rejected(self):
        invalid_programs = [
            ("main = C4 | tempo(0)", "BPM must be positive"),
            ("main = C4 | tempo(-10)", "BPM must be positive"),
            ("main = [C4, D4] | rit(120, 0)", "BPM must be positive"),
            ("main = [C4, D4] | accelerando(0, 120)", "BPM must be positive"),
            ("metadata: { tempo: 0 }\nmain = C4", "tempo"),
            ("metadata: { duration: 0 }\nmain = C4", "duration"),
            ("metadata: { duration: -4 }\nmain = C4", "duration"),
            ("metadata: { duration: 0/4 }\nmain = C4", "duration"),
            ("main = C4/-4", "duration must be positive"),
            ("main = C4:0", "duration must be positive"),
            ("main = <C4, E4>:0", "duration must be positive"),
            ("main = ~:0", "duration must be positive"),
            ("n = C4\nmain = n:0", "duration must be positive"),
            ("main = <C4, E4> | arpeggiate(0)", "step duration must be positive"),
            ("neg = -1\nmain = <C4, E4> | arpeggiate(neg)", "step duration must be positive"),
            ("neg = -1\nmain = <C4, E4> | roll(neg)", "delay must be non-negative"),
            ("main = C4 * -2", "Repeat count must be non-negative"),
            ("main = <0, 3, 5>", "positive integer"),
            ("main = 0/4", "positive integer"),
            ('main = C4/4 | sustain("off")', "0 or 1"),
        ]
        for code, expected in invalid_programs:
            with self.subTest(code=code):
                with self.assertRaises(MotifCompilerError) as ctx:
                    compile_program(parse_motif(code), "main")
                self.assertIn(expected, str(ctx.exception))

    def test_valid_boundary_cases_preserved(self):
        # roll(0), zero repeats, arithmetic repeat subtraction, and negative scalar variable arg all work
        s_roll, _ = compile_program(parse_motif("main = <C4, E4>/4 | roll(0)"), "main")
        self.assertEqual(len([e for e in s_roll.events if isinstance(e, NoteEvent)]), 2)

        s_rep0, _ = compile_program(parse_motif("main = C4 * 0"), "main")
        self.assertEqual(s_rep0.duration, Fraction(0))

        s_sub, _ = compile_program(parse_motif("neg = -1\nmain = C4 * (3 + neg)"), "main")
        self.assertEqual(len([e for e in s_sub.events if isinstance(e, NoteEvent)]), 2)

        s_shift, _ = compile_program(parse_motif("shift = -1\nmain = C4 | shift_octave(shift)"), "main")
        self.assertEqual([e.pitch for e in s_shift.events if isinstance(e, NoteEvent)], [48])

        with self.assertRaises(ValueError):
            MidiBackend(default_tempo_bpm=0)


class TestIRAndBuiltinInvariants(unittest.TestCase):
    def test_tempo_event_dedup_at_t0_and_per_part_inversion_and_roll(self):
        # TempoEvent at t=0 should be overwritten by pipeline tempo()
        ast_t = parse_motif("metadata: { tempo: 120 }\nmain = [C4, D4] | tempo(140)\n")
        struct_t, _ = compile_program(ast_t, "main")
        tempos = [ev for ev in struct_t.events if isinstance(ev, TempoEvent)]
        self.assertEqual(len(tempos), 1)
        self.assertEqual(tempos[0].bpm, 140.0)

        # inversion() isolates by (part, start_time)
        ast_inv = parse_motif('main = { <C4, E4, G4> | part("piano"), C2 | part("bass") } | inversion(1)')
        struct_inv, _ = compile_program(ast_inv, "main")
        piano_pitches = sorted(ev.pitch for ev in struct_inv.events if isinstance(ev, NoteEvent) and ev.part == "piano")
        bass_pitches = [ev.pitch for ev in struct_inv.events if isinstance(ev, NoteEvent) and ev.part == "bass"]
        self.assertEqual(piano_pitches, [64, 67, 72])
        self.assertEqual(bass_pitches, [36])

        # roll() isolates by (part, start_time)
        ast_roll = parse_motif('main = { <C4, E4>/2 | part("a"), <C3, E3>/2 | part("b") } | roll(1/8)')
        struct_roll, _ = compile_program(ast_roll, "main")
        part_a = [(ev.start_time, ev.pitch) for ev in struct_roll.events if isinstance(ev, NoteEvent) and ev.part == "a"]
        part_b = [(ev.start_time, ev.pitch) for ev in struct_roll.events if isinstance(ev, NoteEvent) and ev.part == "b"]
        self.assertEqual(part_a, [(Fraction(0), 60), (Fraction(1, 2), 64)])
        self.assertEqual(part_b, [(Fraction(0), 48), (Fraction(1, 2), 52)])

    def test_post_eval_builtins_preserve_canonical_event_priority_order(self):
        for code in (
            "main = [C4, D4] | sustain() | fermata(2)",
            "main = <C4, E4, G4> | sustain() | crescendo(40, 100) | inversion(1)",
            "main = <C4, E4, G4> | tempo(110) | sustain() | arpeggiate(1/8)",
            "main = <C4, E4, G4>/2 | tempo(110) | sustain() | roll(1/16)",
        ):
            struct, _ = compile_program(parse_motif(code), "main")
            # At t=0, control events (Key/Tempo/Fermata/Dynamic, then Sustain) must precede NoteEvent
            at_zero = [ev for ev in struct.events if ev.start_time == 0]
            seen_note = False
            seen_sustain = False
            for ev in at_zero:
                if isinstance(ev, NoteEvent):
                    seen_note = True
                elif isinstance(ev, SustainEvent):
                    self.assertFalse(seen_note, f"SustainEvent appeared after NoteEvent in {code}")
                    seen_sustain = True
                elif isinstance(ev, (KeyChangeEvent, TempoEvent, FermataEvent, DynamicEvent)):
                    self.assertFalse(seen_sustain or seen_note, f"{type(ev).__name__} out of order in {code}")


class TestReferenceChecking(unittest.TestCase):
    def test_variable_event_duration_and_param_shadowing_and_trailing_var(self):
        # Duration var on VariableEventNode must count as used
        self.assertEqual(check_program(parse_motif("d = 1/8\nn = C4\nmain = n:d\n")), [])

        # Template parameter shadowing top-level variable must not silence unused warning
        diags_shadow = check_program(parse_motif("x = C4\nf(x) = x\nmain = f(D4)\n"))
        self.assertTrue(any("Variable 'x'" in str(d) and "never used" in str(d) for d in diags_shadow))

        # Trailing variable after `main` is still unused when `main` exists
        diags_tail = check_program(parse_motif("main = C4\nextra = D4\n"))
        self.assertTrue(any("Variable 'extra'" in str(d) and "never used" in str(d) for d in diags_tail))

    def test_check_program_skips_unused_bundled_stdlib_definitions(self):
        from motif import compiler as motif_compiler

        orig_eval_var = motif_compiler.evaluate_variable

        # 1. std.* and quoted bundled stdlib imports skip unused stdlib keys
        code = (
            "import std.chords\n"
            "import std.drums\n"
            'import "standard_chords.mtf" as sc\n'
            "main = [chords.Cmaj, drums.kick, sc.Dm]\n"
        )
        evaluated = []

        def spy_eval(name, state):
            evaluated.append(name)
            return orig_eval_var(name, state)

        with mock.patch.object(motif_compiler, "evaluate_variable", side_effect=spy_eval):
            diags = check_program(parse_motif(code))

        self.assertEqual(diags, [])
        self.assertEqual(evaluated, ["main"])

        # 2. Transitive user import: user definitions still check while transitive stdlib keys are skipped
        with tempfile.TemporaryDirectory() as tmpdir:
            user_lib = os.path.join(tmpdir, "user_lib.mtf")
            with open(user_lib, "w", encoding="utf-8") as f:
                f.write("import std.chords as c\nlocal_chord = c.Cmaj\nbad_local = missing_var\n")
            song_path = os.path.join(tmpdir, "song.mtf")
            song_code = 'import "user_lib.mtf" as u\nmain = u.local_chord\n'

            evaluated_trans = []

            def spy_trans(name, state):
                evaluated_trans.append(name)
                return orig_eval_var(name, state)

            with mock.patch.object(motif_compiler, "evaluate_variable", side_effect=spy_trans):
                diags_trans = check_program(parse_motif(song_code, filepath=song_path))

            self.assertIn("u.local_chord", evaluated_trans)
            self.assertIn("u.bad_local", evaluated_trans)
            self.assertNotIn("u.c.Abmaj", evaluated_trans)
            self.assertTrue(any("missing_var" in str(d) for d in diags_trans))


class TestMidiBackendAndCLI(unittest.TestCase):
    def test_to_midi_key_preserves_valid_enharmonics(self):
        self.assertEqual(to_midi_key("Db", "major"), "Db")
        self.assertEqual(to_midi_key("Gb", "major"), "Gb")
        self.assertEqual(to_midi_key("G#", "minor"), "G#m")
        self.assertEqual(to_midi_key("D#", "minor"), "D#m")
        self.assertEqual(to_midi_key("A#", "minor"), "A#m")

        self.assertEqual(to_midi_key("A#", "major"), "Bb")
        self.assertEqual(to_midi_key("D#", "major"), "Eb")
        self.assertEqual(to_midi_key("G#", "major"), "Ab")
        self.assertEqual(to_midi_key("Db", "minor"), "C#m")
        self.assertEqual(to_midi_key("Gb", "minor"), "F#m")

    def test_septuplet_midi_ticks_have_no_quantization_gaps(self):
        struct, _ = compile_program(parse_motif("main = [C4/28, D4/28, E4/28]"), "main")
        buf = io.BytesIO()
        write_midi_file(struct, buf)
        mid = mido.MidiFile(file=io.BytesIO(buf.getvalue()))

        t = 0
        events = []
        for msg in mid.tracks[1]:
            t += msg.time
            if msg.type in ("note_on", "note_off"):
                events.append((t, msg.type, msg.note))

        self.assertEqual(
            events,
            [
                (0, "note_on", 60),
                (68, "note_off", 60),
                (68, "note_on", 62),
                (137, "note_off", 62),
                (137, "note_on", 64),
                (205, "note_off", 64),
            ],
        )

    def test_cli_verbose_stderr_and_json_dedup(self):
        env = cli_env()
        cli = [sys.executable, "-m", "motif"]

        # 1. -v -f midi -o - keeps stdout pure MIDI and writes verbose logs to stderr
        res_midi = subprocess.run(
            [*cli, "-", "-v", "-f", "midi", "-o", "-"],
            input=b"main = C4/4\n",
            capture_output=True,
            env=env,
        )
        self.assertEqual(res_midi.returncode, 0)
        self.assertTrue(res_midi.stdout.startswith(b"MThd"))
        mid = mido.MidiFile(file=io.BytesIO(res_midi.stdout))
        self.assertGreater(len(mid.tracks), 0)
        self.assertIn("Parsing", res_midi.stderr.decode("utf-8"))

        # 2. -v --dump-ast keeps stdout valid JSON
        res_ast = subprocess.run(
            [*cli, "-", "-v", "--dump-ast"],
            input="main = C4/4\n",
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual(res_ast.returncode, 0)
        parsed_ast = json.loads(res_ast.stdout)
        self.assertEqual(parsed_ast["type"], "ProgramNode")
        self.assertIn("Parsing", res_ast.stderr)

        # 3. --check --json deduplication preserves identical errors across distinct files
        with tempfile.TemporaryDirectory() as tmpdir:
            lib1 = os.path.join(tmpdir, "lib1.mtf")
            lib2 = os.path.join(tmpdir, "lib2.mtf")
            main_mtf = os.path.join(tmpdir, "main.mtf")
            with open(lib1, "w", encoding="utf-8") as f:
                f.write("x = bad_ref\n")
            with open(lib2, "w", encoding="utf-8") as f:
                f.write("y = bad_ref\n")
            with open(main_mtf, "w", encoding="utf-8") as f:
                f.write('import "lib1.mtf" as a\nimport "lib2.mtf" as b\nmain = [a.x, b.y]\n')

            res_chk = subprocess.run(
                [*cli, main_mtf, "-c", "--json"],
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertEqual(res_chk.returncode, 1)
            diags = json.loads(res_chk.stdout)
            bad_ref_files = {d["filepath"] for d in diags if "bad_ref" in d["message"]}
            self.assertEqual(len(bad_ref_files), 2)


class TestScaleDegreeAndScalarResolution(unittest.TestCase):
    def test_bare_non_positive_scale_degrees_rejected(self):
        for bad_code in (
            "main = 0\n",
            "main = [0, -1]\n",
            "bad = 0\nmain = [bad, C4]\n",
        ):
            with self.subTest(code=bad_code):
                ast = parse_motif(bad_code)
                with self.assertRaises(MotifCompilerError) as ctx:
                    compile_program(ast, "main")
                self.assertIn("positive integer", str(ctx.exception))

                diags = check_program(ast)
                self.assertTrue(any("positive integer" in str(d) for d in diags))

    def test_scalar_literal_constants_and_chains_allowed(self):
        code = "\n".join([
            "shift = -1",
            "chained = shift",
            "zero_dur = 0/4",
            "step_note = C4",
            "main = [step_note | shift_octave(chained), C4:1/4 | arpeggiate(1/4), <C4, E4> | roll(zero_dur)]",
        ])
        ast = parse_motif(code)
        diags = check_program(ast)
        self.assertEqual(diags, [])
        struct, _ = compile_program(ast, "main")
        pitches = [e.pitch for e in struct.events if isinstance(e, NoteEvent)]
        self.assertEqual(pitches[0], 48)

    def test_circular_scalar_references_still_rejected(self):
        for bad_code in (
            "a = b\nb = a\nmain = C4 | shift_octave(a)\n",
            "a = b\nb = a\nmain = C4\n",
        ):
            with self.subTest(code=bad_code):
                ast = parse_motif(bad_code)
                diags = check_program(ast)
                self.assertTrue(any("Circular reference detected" in str(d) for d in diags))

        with self.assertRaises(MotifCompilerError) as ctx:
            compile_program(parse_motif("a = b\nb = a\nmain = C4 | shift_octave(a)\n"), "main")
        self.assertIn("Circular reference detected", str(ctx.exception))


class TestUnknownInstrumentWarningsAndRepr(unittest.TestCase):
    def test_unknown_instrument_and_drum_kit_emit_deduplicated_warnings(self):
        # 1. Literal unknown instrument name warns with quoted length and falls back cleanly
        code_lit = 'main = C4 | instrument("pinao")\n'
        ast_lit = parse_motif(code_lit)
        diags_lit = check_program(ast_lit)
        self.assertEqual(len(diags_lit), 1)
        warn = diags_lit[0]
        self.assertEqual(warn.severity, "warning")
        self.assertIn("Unknown instrument 'pinao'", str(warn))
        self.assertIn("Acoustic Grand Piano", str(warn))
        self.assertEqual(warn.line, 1)
        self.assertEqual(warn.length, len('"pinao"'))

        struct, state = compile_program(ast_lit, "main")
        self.assertEqual(len(state.warnings), 1)
        buf = io.BytesIO()
        write_midi_file(struct, buf)
        mid = mido.MidiFile(file=io.BytesIO(buf.getvalue()))
        progs = [msg.program for tr in mid.tracks for msg in tr if msg.type == "program_change"]
        self.assertEqual(progs, [0])

        # 2. Keyword arg, variable reference arg, and unknown drum kit all produce accurate warnings
        code_var = 'inst = "pinao"\nmain = [C4 | instrument(name=inst), 36 | drums(kit="boguskit")]\n'
        diags_var = check_program(parse_motif(code_var))
        self.assertEqual(len(diags_var), 2)
        inst_warn = next(d for d in diags_var if "Unknown instrument 'pinao'" in str(d))
        drum_warn = next(d for d in diags_var if "Unknown drum kit 'boguskit'" in str(d))
        self.assertEqual(inst_warn.length, len("inst"))
        self.assertEqual(drum_warn.length, len('"boguskit"'))

        # 3. Repeated template/variable expansion deduplicates identical warnings
        code_rep = 'lead = C4 | instrument("pinao")\nmain = [lead * 4]\n'
        diags_rep = check_program(parse_motif(code_rep))
        self.assertEqual(len([d for d in diags_rep if "Unknown instrument 'pinao'" in str(d)]), 1)

    def test_known_instruments_and_numeric_programs_produce_no_warnings(self):
        code = "\n".join([
            'a = C4 | instrument("violin") | part("melody")',
            'b = C4 | instrument("Acoustic Grand Piano") | part("piano")',
            'c = C4 | instrument(40) | part("strings")',
            'd = 36 | drums("powerkit")',
            'main = {a, b, c, d}',
        ])
        self.assertIn("violin", GM_INSTRUMENTS)
        self.assertEqual(check_program(parse_motif(code)), [])
        _, state = compile_program(parse_motif(code), "main")
        self.assertEqual(state.warnings, [])

    def test_unknown_instrument_cli_check_json_and_stderr_warning(self):
        env = cli_env()
        cli = [sys.executable, "-m", "motif"]
        code = 'main = C4/4 | instrument("pinao")\n'

        res_chk = subprocess.run(
            [*cli, "-", "-c", "--json"],
            input=code,
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual(res_chk.returncode, 1)
        diags = json.loads(res_chk.stdout)
        self.assertEqual(len(diags), 1)
        self.assertEqual(diags[0]["severity"], "warning")
        self.assertEqual(diags[0]["length"], len('"pinao"'))
        self.assertIn("Unknown instrument 'pinao'", diags[0]["message"])

        res_midi = subprocess.run(
            [*cli, "-", "-f", "midi", "-o", "-"],
            input=code.encode("utf-8"),
            capture_output=True,
            env=env,
        )
        self.assertEqual(res_midi.returncode, 0)
        self.assertTrue(res_midi.stdout.startswith(b"MThd"))
        self.assertIn("Warning:", res_midi.stderr.decode("utf-8"))
        self.assertIn("Unknown instrument 'pinao'", res_midi.stderr.decode("utf-8"))

    def test_ir_repr_and_disjoint_or_overlapping_dynamic_clusters(self):
        note_ev = NoteEvent(start_time=Fraction(0), pitch=60, duration=Fraction(1))
        tempo_ev = TempoEvent(start_time=Fraction(0), bpm=120.0)
        self.assertTrue(repr(note_ev).startswith("NoteEvent("))
        self.assertTrue(repr(tempo_ev).startswith("TempoEvent("))

        # Disjoint sweeps separated by a non-sweep gap and overlapping sweeps compile cleanly
        code = "\n".join([
            'seg1 = [C4/4, D4/4] | crescendo("p", "f")',
            'gap = E4/4',
            'seg2 = [F4/4, G4/4] | diminuendo("ff", "pp")',
            'overlap = {[C4/2, D4/2] | crescendo("p", "f"), [E4/4, F4/4, G4/4, A4/4] | decrescendo("f", "p")}',
            'main = [seg1, gap, seg2, overlap]',
        ])
        struct, _ = compile_program(parse_motif(code), "main")
        buf = io.BytesIO()
        write_midi_file(struct, buf)
        mid = mido.MidiFile(file=io.BytesIO(buf.getvalue()))
        cc11_vals = [msg.value for tr in mid.tracks for msg in tr if msg.type == "control_change" and msg.control == 11]
        self.assertGreater(len(cc11_vals), 0)
        # Non-sweep gap note E4 should have triggered a CC11=127 reset at its onset
        self.assertIn(127, cc11_vals)


if __name__ == "__main__":
    unittest.main()
