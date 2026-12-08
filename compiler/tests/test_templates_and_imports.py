"""Unit tests for Motif templates, duration arithmetic, defaults, imports, and stdlib modules."""

from fractions import Fraction
import json
import os
import subprocess
import sys
import tempfile
import unittest

from lark import UnexpectedInput

from _helpers import cli_env

from motif.compiler import MotifCompilerError, NoteEvent, compile_program
from motif.parser import parse_motif


class TestTemplatesAndDurationArithmetic(unittest.TestCase):
    def test_basic_template_substitution(self):
        code = """
        notes(x, y, z) = { x:3/4, [~/8, y, z/2] }
        main = notes(C3, G4, E4)
        """
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: (e.start_time, e.pitch))
        self.assertEqual(len(notes), 3)
        # pitches: C3 (48), G4 (67), E4 (64)
        self.assertEqual([n.pitch for n in notes], [48, 67, 64])
        # start times: C3 at 0.0, G4 at 0.5 (Rest of 1/8 * 4), E4 at 1.0 (G4 duration defaults to 0.5 beats in sequence)
        self.assertEqual(notes[0].start_time, Fraction(0))
        self.assertEqual(notes[1].start_time, Fraction(1, 2))
        self.assertEqual(notes[2].start_time, Fraction(1, 1))

    def test_template_duration_arithmetic(self):
        code = """
        roll4(w, x, y, z, whole_duration, roll_speed) = {
          w:whole_duration,
          [~:roll_speed, x:(whole_duration - roll_speed)],
          [~:(2 * roll_speed), y:(whole_duration - 2 * roll_speed)],
          [~:(3 * roll_speed), z:(whole_duration - 3 * roll_speed)]
        }
        main = roll4(D4, F#, A, D5, 1/2, 1/32)
        """
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual(len(notes), 4)
        # Verify pitches
        self.assertEqual([n.pitch for n in notes], [62, 66, 69, 74])
        # w: whole_dur=2.0 beats, start=0.0
        self.assertEqual(notes[0].start_time, Fraction(0))
        self.assertEqual(notes[0].duration, Fraction(2, 1))
        # x: dur=2.0 - 0.125 = 1.875 beats, start=0.125 beats
        self.assertEqual(notes[1].start_time, Fraction(1, 8))
        self.assertEqual(notes[1].duration, Fraction(15, 8))
        # y: dur=2.0 - 0.25 = 1.75 beats, start=0.25 beats
        self.assertEqual(notes[2].start_time, Fraction(2, 8))
        self.assertEqual(notes[2].duration, Fraction(14, 8))
        # z: dur=2.0 - 0.375 = 1.625 beats, start=0.375 beats
        self.assertEqual(notes[3].start_time, Fraction(3, 8))
        self.assertEqual(notes[3].duration, Fraction(13, 8))

    def test_template_import_aliasing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            mock_import_path = os.path.join(tmpdir, "mock_template_import.mtf")
            with open(mock_import_path, "w", encoding="utf-8") as f:
                f.write("my_pattern(x, y) = { x:1/4, [ ~:1/4, y:1/4 ] }\n")

            code = """
            import "mock_template_import.mtf" as t
            main = t.my_pattern(C4, E4)
            """
            ast = parse_motif(code, filepath=os.path.join(tmpdir, "test_main.mtf"))
            struct, _ = compile_program(ast, 'main')
            notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
            self.assertEqual(len(notes), 2)
            self.assertEqual([n.pitch for n in notes], [60, 64])
            self.assertEqual(notes[0].start_time, Fraction(0))
            self.assertEqual(notes[1].start_time, Fraction(1, 1))

    def test_duplicate_template_error(self):
        code = """
        foo(x) = [x]
        foo(y) = [y]
        """
        ast = parse_motif(code)
        with self.assertRaises(MotifCompilerError) as ctx:
            compile_program(ast, 'main')
        self.assertIn("already defined", str(ctx.exception))

    def test_template_pitch_parameter_conflict_error(self):
        # defining a template parameter that conflicts with pitch literals should raise MotifCompilerError
        code = """
        foo(x, A) = [x, A]
        """
        ast = parse_motif(code)
        with self.assertRaises(MotifCompilerError) as ctx:
            compile_program(ast, 'main')
        self.assertIn("conflicts with pitch literals", str(ctx.exception))

        # test another pitch literal style parameter
        code2 = """
        foo(x, Gb3) = [x, Gb3]
        """
        ast2 = parse_motif(code2)
        with self.assertRaises(MotifCompilerError) as ctx:
            compile_program(ast2, 'main')
        self.assertIn("conflicts with pitch literals", str(ctx.exception))

    def test_template_argument_octave_inference(self):
        # Template argument octave inference propagation left-to-right (e.g. foo(C2, D, E) resolves D and E to octave 2)
        code = """
        foo(x, y, z) = [x, y, z]
        main = foo(C2, D, E)
        """
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual(len(notes), 3)
        # pitches: C2 (36), D2 (38), E2 (40)
        self.assertEqual([n.pitch for n in notes], [36, 38, 40])

        # Verify a mix of explicit and implicit octaves
        code2 = """
        bar(x, y, z) = {x, y, z}
        main = bar(C2, D, E4)
        """
        ast2 = parse_motif(code2)
        struct2, _ = compile_program(ast2, 'main')
        notes2 = sorted([ev for ev in struct2.events if isinstance(ev, NoteEvent)], key=lambda e: e.pitch)
        self.assertEqual(len(notes2), 3)
        # pitches: C2 (36), D2 (38), E4 (64)
        self.assertEqual([n.pitch for n in notes2], [36, 38, 64])


class TestTemplateAdvancedFeatures(unittest.TestCase):
    def test_template_each_mapping(self):
        # Map a 1-parameter template over a sequence
        code = """
        foo(x) = {x, x | transpose(12)}
        main = [C4, D4] | each(foo)
        """
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: (e.start_time, e.pitch))
        # Expected notes:
        # At start 0.0: C4 (60), C5 (72)
        # At start 4.0: D4 (62), D5 (74)
        self.assertEqual(len(notes), 4)
        self.assertEqual([n.pitch for n in notes], [60, 72, 62, 74])
        self.assertEqual([n.start_time for n in notes], [Fraction(0), Fraction(0), Fraction(1), Fraction(1)])

    def test_template_each_mapping_with_extra_args(self):
        # Map a 2-parameter template with extra args over a sequence
        code = """
        bar(x, y) = x:y
        main = [C4, D4] | each(bar, 1/8)
        """
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual(len(notes), 2)
        self.assertEqual([n.pitch for n in notes], [60, 62])
        self.assertEqual([n.duration for n in notes], [Fraction(1, 2), Fraction(1, 2)])
        self.assertEqual([n.start_time for n in notes], [Fraction(0), Fraction(1, 2)])

    def test_pachelbel_canon_progression(self):
        # Full progression using template mapping and octave inference
        code = """
        import "standard_chords.mtf" as chords
        aM(base) = chords.major(base) | arpeggiate(1/4)
        am(base) = chords.minor(base) | arpeggiate(1/4)
        main = [[D4, A3] | each(aM), [B3, F#] | each(am), [G3, D, G, A] | each(aM)]
        """
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        # Total notes = 8 arpeggios * 3 notes/arpeggio = 24 note events
        self.assertEqual(len(notes), 24)

        # Verify the first few pitches:
        # aM(D4) -> D4 (62), F#4 (66), A4 (69)
        self.assertEqual([n.pitch for n in notes[:3]], [62, 66, 69])

        # Verify am(F#) with octave 3 inferred from B3:
        # B3 is at index 6 (start of 3rd arpeggio)
        # F# is at index 9 (start of 4th arpeggio)
        # pitches of am(F#3) -> F#3 (54), A3 (57), C#4 (61)
        self.assertEqual([n.pitch for n in notes[9:12]], [54, 57, 61])

    def test_imported_nested_template_resolution(self):
        # Verify that imported templates defined in terms of other templates resolve correctly
        code = """
        import "standard_chords.mtf" as chords
        main = chords.maj7(C4)
        """
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.pitch)
        self.assertEqual(len(notes), 4)
        # pitches: C4 (60), E4 (64), G4 (67), B4 (71)
        self.assertEqual([n.pitch for n in notes], [60, 64, 67, 71])

    def test_template_target_compilation_error(self):
        code = """
        down(chord) = chord | arpeggiate(1/8)
        main = C4
        """
        ast = parse_motif(code)
        with self.assertRaises(MotifCompilerError) as ctx:
            compile_program(ast, 'down')
        self.assertIn("Cannot compile template 'down' directly", str(ctx.exception))

    def test_template_argument_octave_freezing(self):
        # Test that scale degree arguments are frozen to the call site's active octave
        code = """
        foo(x, y) = [x, y, x]
        main = foo(5, 1@5)
        """
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual(len(notes), 3)
        self.assertEqual(notes[0].pitch, 67) # G4 (degree 5 in default octave 4)
        self.assertEqual(notes[1].pitch, 72) # C5 (degree 1 in octave 5)
        self.assertEqual(notes[2].pitch, 67) # G4 (degree 5 in octave 4, frozen!)

    def test_template_argument_octave_freezing_literals(self):
        # 1. Bare multi-digit int argument freezes to call-site octave
        code_int = """
        foo(x, y) = [x, y, x]
        main = foo(8, 1@5)
        """
        struct_int, _ = compile_program(parse_motif(code_int), 'main')
        notes_int = sorted([ev for ev in struct_int.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        # 8 in octave 4 is C5 (72); after 1@5 (C5=72), second x must stay 8@4 (C5=72), not 8@5 (C6=84)
        self.assertEqual([n.pitch for n in notes_int], [72, 72, 72])

        # 2. Bare Fraction literal arguments (1/4, 2/8, 8/4) freeze to call-site octave and preserve duration
        code_frac = """
        foo(x, y) = [x, y, x]
        main = foo(2/8, 1@5)
        """
        struct_frac, _ = compile_program(parse_motif(code_frac), 'main')
        notes_frac = sorted([ev for ev in struct_frac.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        # 2/8 in octave 4 is D4 (62, dur 1/2); 1@5 is C5 (72, dur 1/2); second x stays D4 (62, dur 1/2)
        self.assertEqual([n.pitch for n in notes_frac], [62, 72, 62])
        self.assertEqual([n.duration for n in notes_frac], [Fraction(1, 2), Fraction(1, 2), Fraction(1, 2)])

        # 3. Duration attachment inside template works on frozen int & Fraction arguments
        code_dur = """
        play_half(n) = [1@5, n/2]
        main = [play_half(5), play_half(8)]
        """
        struct_dur, _ = compile_program(parse_motif(code_dur), 'main')
        notes_dur = sorted([ev for ev in struct_dur.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        # Call 1 (caller octave 4): 1@5 (72, dur 1), 5@4/2 (67, dur 2) -> ends in octave 4
        # Call 2 (caller octave 4): 1@5 (72, dur 2), 8@4/2 (72, dur 2)
        self.assertEqual([n.pitch for n in notes_dur], [72, 67, 72, 72])
        self.assertEqual([n.duration for n in notes_dur], [Fraction(1), Fraction(2), Fraction(2), Fraction(2)])

        # 4. Numeric template arguments used in builtins/durations/repeats are unaffected by octave freezing
        code_num = """
        shift(note, amt) = note | transpose(amt)
        main = [1@5, shift(C4, 2), shift(C4, -12)]
        """
        struct_num, _ = compile_program(parse_motif(code_num), 'main')
        notes_num = sorted([ev for ev in struct_num.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual([n.pitch for n in notes_num], [72, 62, 48])

        # 5. Superposition branches inside template arguments stay octave-isolated
        code_super = """
        wrap(x) = [x, 1]
        main = wrap({C3, E})
        """
        struct_super, _ = compile_program(parse_motif(code_super), 'main')
        notes_super = sorted([ev for ev in struct_super.events if isinstance(ev, NoteEvent)], key=lambda e: (e.start_time, e.pitch))
        # {C3 (48), E4 (64)} at t=0, followed by 1 in octave 4 (C4=60) at t=1
        self.assertEqual([n.pitch for n in notes_super], [48, 64, 60])

    def test_keyword_arguments_templates_builtins_and_each(self):
        from motif.ir import DynamicEvent, SustainEvent, TempoEvent

        # 1. Template calls with keyword arguments (reordered & mixed positional/keyword)
        code_tmpl = """
        pattern(note, step, reps) = [note:step] * reps
        a = pattern(reps=3, note=E4, step=1/8)
        b = pattern(C4, reps=2, step=1/4)
        """
        ast_tmpl = parse_motif(code_tmpl)
        struct_a, _ = compile_program(ast_tmpl, "a")
        notes_a = [ev for ev in struct_a.events if isinstance(ev, NoteEvent)]
        self.assertEqual([(n.pitch, n.duration) for n in notes_a], [(64, Fraction(1, 2))] * 3)

        struct_b, _ = compile_program(ast_tmpl, "b")
        notes_b = [ev for ev in struct_b.events if isinstance(ev, NoteEvent)]
        self.assertEqual([(n.pitch, n.duration) for n in notes_b], [(60, Fraction(1))] * 2)

        # 2. Built-ins with full-word keyword arguments
        code_builtins = """
        import std.drums
        t1 = C4/4 | transpose(steps=2) | volume(value="ff") | part(name="lead") | instrument(name="violin")
        t2 = [drums.kick/4] | drums(kit="powerkit") | sustain(enabled=1)
        t3 = [C4/4, D4/4] | crescendo(start="p", end="ff") | tempo(bpm=140)
        t4 = [C4/4, D4/4] | crescendo("p", end="ff")
        t5 = [C4/4, D4/4] | crescendo(end="ff")
        t6 = [C4/4, D4/4] | rit(start=120, end=80)
        t7 = C4/4 | fermata(multiplier=3/2)
        t8 = <C4, E4, G4> | inversion(inversions=1) | shift_octave(octaves=-1)
        t9 = <C4, E4, G4>/4 | arpeggiate(direction="desc")
        t10 = <C4, E4, G4>/4 | arpeggiate(step=1/8, direction="desc")
        t11 = <C4, E4, G4>/4 | roll(delay=1/16, direction="desc")
        """
        ast_b = parse_motif(code_builtins)

        s1, _ = compile_program(ast_b, "t1")
        n1 = [ev for ev in s1.events if isinstance(ev, NoteEvent)]
        self.assertEqual((n1[0].pitch, n1[0].volume, n1[0].part, n1[0].instrument), (62, 112, "lead", "violin"))

        s2, _ = compile_program(ast_b, "t2")
        n2 = [ev for ev in s2.events if isinstance(ev, NoteEvent)]
        self.assertEqual((n2[0].part, n2[0].instrument), ("drums", "powerkit"))
        self.assertTrue(any(isinstance(ev, SustainEvent) and ev.part == "drums" for ev in s2.events))

        for target in ("t3", "t4"):
            s_c, _ = compile_program(ast_b, target)
            dyns = [ev for ev in s_c.events if isinstance(ev, DynamicEvent)]
            self.assertEqual((dyns[0].volume, dyns[0].end_volume), (49, 112))
        s3, _ = compile_program(ast_b, "t3")
        self.assertTrue(any(isinstance(ev, TempoEvent) and ev.bpm == 140.0 for ev in s3.events))

        s5, _ = compile_program(ast_b, "t5")
        dyns5 = [ev for ev in s5.events if isinstance(ev, DynamicEvent)]
        self.assertEqual((dyns5[0].volume, dyns5[0].end_volume), (80, 112))

        s6, _ = compile_program(ast_b, "t6")
        tempos6 = sorted([ev for ev in s6.events if isinstance(ev, TempoEvent)], key=lambda e: e.start_time)
        self.assertEqual((tempos6[0].bpm, tempos6[-1].bpm), (120.0, 80.0))

        s7, _ = compile_program(ast_b, "t7")
        self.assertEqual(s7.duration, Fraction(3, 2))

        s8, _ = compile_program(ast_b, "t8")
        self.assertEqual([ev.pitch for ev in s8.events if isinstance(ev, NoteEvent)], [52, 55, 60])

        s9, _ = compile_program(ast_b, "t9")
        n9 = sorted([ev for ev in s9.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual([n.pitch for n in n9], [67, 64, 60])

        s10, _ = compile_program(ast_b, "t10")
        n10 = sorted([ev for ev in s10.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual([(n.pitch, n.duration) for n in n10], [(67, Fraction(1, 2)), (64, Fraction(1, 2)), (60, Fraction(1, 2))])

        s11, _ = compile_program(ast_b, "t11")
        n11 = sorted([ev for ev in s11.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual([n.pitch for n in n11], [67, 64, 60])
        self.assertEqual([n.start_time for n in n11], [Fraction(0), Fraction(1, 4), Fraction(1, 2)])

        # 3. Keyword argument forwarding through each() for both built-ins and user templates
        code_each = """
        rep_step(note, reps, step) = [note:step] * reps
        a = [<C4, E4, G4>/4, <D4, F4, A4>/4] | each(arpeggiate, direction="desc")
        b = [C4, E4] | each(rep_step, step=1/8, reps=2)
        """
        ast_each = parse_motif(code_each)
        se_a, _ = compile_program(ast_each, "a")
        ne_a = sorted([ev for ev in se_a.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual([n.pitch for n in ne_a], [67, 64, 60, 69, 65, 62])

        se_b, _ = compile_program(ast_each, "b")
        ne_b = sorted([ev for ev in se_b.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual([(n.pitch, n.duration) for n in ne_b], [
            (60, Fraction(1, 2)), (60, Fraction(1, 2)),
            (64, Fraction(1, 2)), (64, Fraction(1, 2)),
        ])

        # 4. Invalid keyword argument usage raises clear MotifCompilerError
        invalid_cases = [
            ("foo(x, y) = [x, y]\nmain = foo(x=C4, E4)", "Positional argument cannot follow keyword argument"),
            ("main = <C4, E4> | arpeggiate(direction=\"desc\", 1/8)", "Positional argument cannot follow keyword argument"),
            ("foo(x) = x\nmain = foo(unknown=C4)", "unexpected keyword argument"),
            ("main = C4 | transpose(amount=2)", "unexpected keyword argument"),
            ("foo(x) = x\nmain = foo(C4, x=E4)", "multiple values for argument 'x'"),
            ("main = C4 | transpose(steps=2, steps=3)", "multiple values for argument 'steps'"),
            ("main = [C4, D4] | crescendo(start=\"p\")", "missing required argument: 'end'"),
            ("main = <C4, E4> | roll(direction=\"desc\")", "missing required argument(s): delay"),
            ("main = [C4, E4] | each(fn=transpose, steps=2)", "First argument to each() must be a positional"),
        ]
        for bad_code, expected_msg in invalid_cases:
            with self.assertRaises(MotifCompilerError) as ctx:
                compile_program(parse_motif(bad_code), "main")
            self.assertIn(expected_msg, str(ctx.exception))

    def test_template_default_parameters(self):
        from motif.compiler import check_program

        # 1. Defaults omitted, partially overridden positionally, or skipped via keyword args
        code = """
        arp_bar(chord, step=1/8, reps=2, direction="asc") = [chord | arpeggiate(step=step, direction=direction)] * reps
        a = arp_bar(<C4, E4, G4>)
        b = arp_bar(<C4, E4, G4>, direction="desc")
        c = arp_bar(<C4, E4, G4>, 1/16, reps=1)
        """
        ast = parse_motif(code)

        sa, _ = compile_program(ast, "a")
        na = sorted([ev for ev in sa.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual([n.pitch for n in na], [60, 64, 67, 60, 64, 67])
        self.assertTrue(all(n.duration == Fraction(1, 2) for n in na))

        sb, _ = compile_program(ast, "b")
        nb = sorted([ev for ev in sb.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual([n.pitch for n in nb], [67, 64, 60, 67, 64, 60])

        sc, _ = compile_program(ast, "c")
        nc = sorted([ev for ev in sc.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual([n.pitch for n in nc], [60, 64, 67])
        self.assertTrue(all(n.duration == Fraction(1, 4) for n in nc))

        # 2. Defaulted arguments freeze against post-passed-args octave without leaking octave to caller
        code_oct = """
        riff(root, accent=5) = [root, accent, root]
        bass(mel, pedal=C2) = { mel, pedal }
        a = riff(1@3)
        b = riff(1@3, 5)
        c = [C4, bass(E), G]
        """
        ast_oct = parse_motif(code_oct)
        so_a, _ = compile_program(ast_oct, "a")
        so_b, _ = compile_program(ast_oct, "b")
        pa = [ev.pitch for ev in sorted(so_a.events, key=lambda e: e.start_time) if isinstance(ev, NoteEvent)]
        pb = [ev.pitch for ev in sorted(so_b.events, key=lambda e: e.start_time) if isinstance(ev, NoteEvent)]
        self.assertEqual(pa, [48, 55, 48])
        self.assertEqual(pa, pb)

        so_c, _ = compile_program(ast_oct, "c")
        nc_notes = sorted([ev for ev in so_c.events if isinstance(ev, NoteEvent)], key=lambda e: (e.start_time, e.pitch))
        # C4 (60) at t=0; {C2 (36), E4 (64)} at t=1; G4 (67) at t=2 (NOT G2!)
        self.assertEqual([(n.start_time, n.pitch) for n in nc_notes], [
            (Fraction(0), 60),
            (Fraction(1), 36),
            (Fraction(1), 64),
            (Fraction(2), 67),
        ])

        # 3. Defaults work via each() (both omitted and overridden by kwarg)
        code_each = """
        pulse(note, reps=2, step=1/8) = [note:step] * reps
        a = [C4, G4] | each(pulse)
        b = [C4, G4] | each(pulse, reps=3)
        """
        ast_each = parse_motif(code_each)
        sea, _ = compile_program(ast_each, "a")
        self.assertEqual([n.pitch for n in sorted(sea.events, key=lambda e: e.start_time) if isinstance(n, NoteEvent)], [60, 60, 67, 67])
        seb, _ = compile_program(ast_each, "b")
        self.assertEqual([n.pitch for n in sorted(seb.events, key=lambda e: e.start_time) if isinstance(n, NoteEvent)], [60, 60, 60, 67, 67, 67])

        # 4. Imported template default references local variable in imported module & unused-var check respects defaults
        with tempfile.TemporaryDirectory() as tmpdir:
            lib_path = os.path.join(tmpdir, "lib.mtf")
            with open(lib_path, "w", encoding="utf-8") as f:
                f.write("default_dur = 1/8\nhit(note, default_dur=default_dur) = note:default_dur\n")
            song_path = os.path.join(tmpdir, "song.mtf")
            song_code = 'import "lib.mtf" as lib\nfallback = 1/8\nwrap(n, d=fallback) = n:d\nmain = [lib.hit(C4), wrap(E4)]\n'
            ast_imp = parse_motif(song_code, filepath=song_path)
            self.assertEqual(check_program(ast_imp), [])  # `fallback` used in default must NOT warn as unused
            struct_imp, _ = compile_program(ast_imp, "main")
            notes_imp = sorted([ev for ev in struct_imp.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
            self.assertEqual([(n.pitch, n.duration) for n in notes_imp], [(60, Fraction(1, 2)), (64, Fraction(1, 2))])

        # 5. Template parameter definition validation errors
        for bad_def, expected_msg in [
            ("bad(a=1, b) = [a, b]\nmain = bad(1, 2)", "Non-default parameter 'b' cannot follow a default parameter"),
            ("bad(a, a) = [a]\nmain = bad(1, 2)", "Duplicate parameter name 'a'"),
            ("bad(a.b) = [a.b]\nmain = bad(1)", "cannot contain dots"),
        ]:
            with self.assertRaises(MotifCompilerError) as ctx:
                compile_program(parse_motif(bad_def), "main")
            self.assertIn(expected_msg, str(ctx.exception))

        # 6. CLI --analyze reports param_defaults cleanly
        python_exe = sys.executable
        env = cli_env()
        res_analyze = subprocess.run(
            [python_exe, "-m", "motif", "-", "--analyze"],
            input=b'arp(chord, step=1/8, direction="asc") = chord | arpeggiate(step=step, direction=direction)\nmain = arp(<C4, E4>)\n',
            capture_output=True,
            env=env,
        )
        self.assertEqual(res_analyze.returncode, 0, res_analyze.stderr.decode("utf-8", errors="replace"))
        analysis = json.loads(res_analyze.stdout.decode("utf-8"))
        arp_def = next(d for d in analysis["definitions"] if d["name"] == "arp")
        self.assertEqual(arp_def["params"], ["chord", "step", "direction"])
        self.assertEqual(arp_def["param_defaults"], {"step": "1/8", "direction": '"asc"'})


class TestImportsAndDuplicateDefinitions(unittest.TestCase):
    def test_duplicate_definition_in_same_file(self):
        code = """
        foo = [C4]
        foo = [D4]
        """
        ast = parse_motif(code, filepath="test_dup.mtf")
        with self.assertRaises(MotifCompilerError) as ctx:
            compile_program(ast, 'foo')
        e = ctx.exception
        self.assertEqual(e.line, 3)
        self.assertEqual(e.column, 9)
        self.assertIn("Variable 'foo' is already defined", str(e))

    def test_duplicate_definition_in_imported_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            mock_import_path = os.path.join(tmpdir, "mock_dup_import.mtf")
            with open(mock_import_path, "w", encoding="utf-8") as f:
                f.write("bar = [C4]\nbar = [D4]\n")

            code = """
            import "mock_dup_import.mtf" as mock
            main = mock.bar
            """
            ast = parse_motif(code, filepath=os.path.join(tmpdir, "test_main.mtf"))
            with self.assertRaises(MotifCompilerError) as ctx:
                compile_program(ast, 'main')
            e = ctx.exception
            self.assertIsNotNone(e.filepath)
            self.assertIn("mock_dup_import.mtf", e.filepath)
            self.assertEqual(e.line, 2)
            self.assertIn("Variable 'bar' is already defined", str(e))

    def test_clash_with_imported_prefix(self):
        code = """
        import "standard_chords.mtf" as chords
        chords.Cmaj = [C4]
        """
        ast = parse_motif(code, filepath="test_main.mtf")
        with self.assertRaises(MotifCompilerError) as ctx:
            compile_program(ast, 'chords.Cmaj')
        e = ctx.exception
        self.assertIn("Variable 'chords.Cmaj' is already defined", str(e))

    def test_metadata_constraint_and_relative_imports_and_octave_inference_each(self):
        # 1. Test multiple metadata blocks error
        code_meta = """
        metadata: {
            title: "Song 1"
        }
        metadata: {
            title: "Song 2"
        }
        main = C4
        """
        ast_meta = parse_motif(code_meta)
        with self.assertRaises(MotifCompilerError) as ctx:
            compile_program(ast_meta, 'main')
        self.assertIn("at most one metadata block", str(ctx.exception))

        # 2. Test relative import resolution with parent directory path
        import tempfile
        import shutil
        import os

        temp_dir = tempfile.mkdtemp()
        try:
            # Create a songs subdirectory
            songs_dir = os.path.join(temp_dir, "songs")
            os.makedirs(songs_dir)

            foo_path = os.path.join(songs_dir, "foo.mtf")
            bar_path = os.path.join(songs_dir, "bar.mtf")

            with open(foo_path, "w", encoding="utf-8") as f:
                f.write("val = G3\n")
            with open(bar_path, "w", encoding="utf-8") as f:
                f.write('import "foo.mtf" as foo\nmain = foo.val\n')

            # Compile with bar_path relative path settings
            with open(bar_path, "r", encoding="utf-8") as f:
                bar_code = f.read()
            ast_bar = parse_motif(bar_code, filepath=bar_path)
            struct_bar, _ = compile_program(ast_bar, 'main')
            notes_bar = [ev for ev in struct_bar.events if isinstance(ev, NoteEvent)]
            self.assertEqual(len(notes_bar), 1)
            self.assertEqual(notes_bar[0].pitch, 55) # G3 = 55
        finally:
            shutil.rmtree(temp_dir)

        # 3. Test octave isolation in each loops
        code_each = """
        foo(bar) = [bar, A3/8]
        main = [D4/8, E, F, E, D] | each(foo)
        """
        ast_each = parse_motif(code_each)
        struct_each, _ = compile_program(ast_each, 'main')
        notes_each = [ev for ev in struct_each.events if isinstance(ev, NoteEvent)]
        # We expect [D4/8, A3/8, E4/8, A3/8, F4/8, A3/8, E4/8, A3/8, D4/8, A3/8]
        # Pitches: D4=62, A3=57, E4=64, F4=65
        pitches = [n.pitch for n in notes_each]
        self.assertEqual(pitches, [62, 57, 64, 57, 65, 57, 64, 57, 62, 57])

    def test_stdlib_module_imports(self):
        # 1. Default aliases and explicit aliases for std.drums and std.chords
        code = """
        import std.drums
        import std.drums as d
        import std.chords
        import std.chords as c
        drum_line = [drums.kick/4, d.snare/4, d.chimes/4] | drums()
        chord_line = [chords.Cmaj/4, c.Dm/4, chords.major(C4/4)]
        main = { drum_line, chord_line }
        """
        struct, _ = compile_program(parse_motif(code), "main")
        drum_notes = sorted(
            [ev for ev in struct.events if isinstance(ev, NoteEvent) and ev.part == "drums"],
            key=lambda e: e.start_time,
        )
        self.assertEqual([n.pitch for n in drum_notes], [35, 38, 84])

        chord_notes = sorted(
            [ev for ev in struct.events if isinstance(ev, NoteEvent) and ev.part != "drums"],
            key=lambda e: (e.start_time, e.pitch),
        )
        self.assertEqual([n.pitch for n in chord_notes], [60, 64, 67, 62, 65, 69, 60, 64, 67])

        # 2. Local file with same name does NOT shadow `import std.drums`
        with tempfile.TemporaryDirectory() as tmpdir:
            fake_local = os.path.join(tmpdir, "midi_drums.mtf")
            with open(fake_local, "w", encoding="utf-8") as f:
                f.write("kick = C6\n")
            song_path = os.path.join(tmpdir, "song.mtf")
            ast_shadow = parse_motif("import std.drums\nmain = drums.kick\n", filepath=song_path)
            struct_shadow, _ = compile_program(ast_shadow, "main")
            notes_shadow = [ev for ev in struct_shadow.events if isinstance(ev, NoteEvent)]
            self.assertEqual([n.pitch for n in notes_shadow], [35])  # real GM kick B1, not local C6

        # 3. Quoted file import still requires explicit `as <alias>`
        with self.assertRaises(UnexpectedInput):
            parse_motif('import "midi_drums.mtf"\nmain = C4\n')

        # 4. Unknown stdlib module raises clear compiler error listing available modules
        with self.assertRaises(MotifCompilerError) as ctx_unknown:
            compile_program(parse_motif("import std.nonexistent\nmain = C4\n"), "main")
        self.assertIn("Unknown standard library module 'std.nonexistent'", str(ctx_unknown.exception))
        self.assertIn("std.drums", str(ctx_unknown.exception))
        self.assertIn("std.chords", str(ctx_unknown.exception))

        # 5. CLI --analyze emits module_path, alias, and is_stdlib for stdlib imports
        python_exe = sys.executable
        env = cli_env()
        res_analyze = subprocess.run(
            [python_exe, "-m", "motif", "-", "--analyze"],
            input=b'import std.drums\nimport std.chords as c\nimport "midi_drums.mtf" as legacy\nmain = drums.kick\n',
            capture_output=True,
            env=env,
        )
        self.assertEqual(res_analyze.returncode, 0, res_analyze.stderr.decode("utf-8", errors="replace"))
        analysis = json.loads(res_analyze.stdout.decode("utf-8"))
        self.assertEqual(
            [(i["module_path"], i["alias"], i["is_stdlib"]) for i in analysis["imports"]],
            [
                ("std.drums", "drums", True),
                ("std.chords", "c", True),
                ("midi_drums.mtf", "legacy", False),
            ],
        )

    def test_template_assigned_to_variable_rejected(self):
        from motif.compiler import check_program

        # 1. Imported template assigned to a variable
        code_imp = """
        import std.chords
        foo = chords.add_octave
        main = C4
        """
        ast_imp = parse_motif(code_imp)
        with self.assertRaises(MotifCompilerError) as ctx_imp:
            compile_program(ast_imp, "main")
        self.assertIn("Cannot assign template 'chords.add_octave' to variable 'foo'", str(ctx_imp.exception))
        self.assertIn("foo(chord) = chords.add_octave(chord)", str(ctx_imp.exception))

        errs_imp = check_program(ast_imp)
        imp_errors = [e for e in errs_imp if getattr(e, "severity", "error") == "error"]
        self.assertEqual(len(imp_errors), 1)
        self.assertIn("Cannot assign template 'chords.add_octave' to variable 'foo'", str(imp_errors[0]))
        self.assertFalse(any("Cannot compile template" in str(e) for e in errs_imp))

        # 2. Local template assigned to a variable, plus transitive chain
        code_local = """
        my_tmpl(x, y) = [x, y]
        foo = my_tmpl
        bar = foo
        main = C4
        """
        ast_local = parse_motif(code_local)
        with self.assertRaises(MotifCompilerError) as ctx_local:
            compile_program(ast_local, "main")
        self.assertIn("Cannot assign template 'my_tmpl' to variable 'foo'", str(ctx_local.exception))
        self.assertIn("foo(x, y) = my_tmpl(x, y)", str(ctx_local.exception))

        errs_local = check_program(ast_local)
        msgs_local = [str(e) for e in errs_local]
        self.assertTrue(any("Cannot assign template 'my_tmpl' to variable 'foo'" in m for m in msgs_local))
        self.assertTrue(any("Cannot assign template 'my_tmpl' to variable 'bar'" in m for m in msgs_local))
        self.assertFalse(any("Cannot compile template" in m for m in msgs_local))


if __name__ == "__main__":
    unittest.main()
