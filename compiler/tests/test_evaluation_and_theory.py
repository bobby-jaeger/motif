"""Unit tests for Motif evaluation semantics, scale degrees, caching, deduplication, and boundaries."""

from fractions import Fraction
import os
import tempfile
import unittest

import _helpers  # noqa: F401 - ensures compiler/src is on sys.path

from motif.compiler import MotifCompilerError, NoteEvent, compile_program
from motif.parser import parse_motif


class TestCoreEvaluation(unittest.TestCase):
    def test_octave_duration_persistence(self):
        code = "melody = [C4:1/8, D4, E4:1/4, ~:1/2]"
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'melody')

        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
        self.assertEqual(len(notes), 3)
        # pitches
        self.assertEqual(notes[0].pitch, 60) # C4
        self.assertEqual(notes[1].pitch, 62) # D4
        self.assertEqual(notes[2].pitch, 64) # E4
        # durations (beats = whole note fraction * 4)
        self.assertEqual(notes[0].duration, Fraction(1, 2)) # 1/8 * 4
        self.assertEqual(notes[1].duration, Fraction(1, 2)) # persists
        self.assertEqual(notes[2].duration, Fraction(1, 1)) # 1/4 * 4

        # Verify relative start times
        self.assertEqual(notes[0].start_time, Fraction(0))
        self.assertEqual(notes[1].start_time, Fraction(1, 2))
        self.assertEqual(notes[2].start_time, Fraction(1, 1))
        # Total duration includes the 1/2 rest (2 beats) at the end -> 0.5 + 0.5 + 1.0 + 2.0 = 4.0
        self.assertEqual(struct.duration, Fraction(4, 1))

    def test_scale_degree_resolution(self):
        code = """
        metadata: {
            key: "G",
            scale: "major",
            octave: 4,
            duration: 1/4
        }
        prog = [1, 3, 5, 8]
        """
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'prog')
        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
        self.assertEqual(len(notes), 4)
        # pitches in G major: G4 (67), B4 (71), D5 (74), G5 (79)
        self.assertEqual([n.pitch for n in notes], [67, 71, 74, 79])
        self.assertEqual([n.duration for n in notes], [Fraction(1, 1)] * 4)

    def test_metadata_duration_integer_and_fraction(self):
        cases = [
            ("metadata: { duration: 1 }\nmain = C4", Fraction(4, 1)),
            ("metadata: { duration: 1/1 }\nmain = C4", Fraction(4, 1)),
            ("metadata: { duration: 2 }\nmain = C4", Fraction(8, 1)),
            ("metadata: { duration: 2/1 }\nmain = C4", Fraction(8, 1)),
            ("metadata: { duration: 1/8 }\nmain = C4", Fraction(1, 2)),
        ]
        for code, expected_beats in cases:
            with self.subTest(code=code):
                struct, _ = compile_program(parse_motif(code), "main")
                notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
                self.assertEqual(len(notes), 1)
                self.assertEqual(notes[0].duration, expected_beats)

    def test_polyphony_and_repeats(self):
        # Polyphony
        code_poly = """
        backing = {
            [<C4, E4, G4>:1/2, <F4, A4, C5>/2],
            [C3:1/4, G3, C4, G3]
        }
        """
        ast = parse_motif(code_poly)
        struct, _ = compile_program(ast, 'backing')
        self.assertEqual(struct.duration, Fraction(4, 1)) # max(2+2, 1+1+1+1)
        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
        self.assertEqual(len(notes), 10) # 3 notes + 3 notes + 4 notes

        # Repeats and Relative Rests
        code_repeat = """
        bar = [C4:1/8, D4:1/8]
        melody = [bar * 2, ~/bar, E4:1/4]
        """
        ast = parse_motif(code_repeat)
        struct, _ = compile_program(ast, 'melody')
        # bar is 2 * 1/8 * 4 = 1.0 beats. bar * 2 = 2.0 beats. ~/bar adds 1.0 beat rest. E4 is 1.0 beat.
        self.assertEqual(struct.duration, Fraction(4, 1))
        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
        self.assertEqual(len(notes), 5) # 2 * 2 + 1

    def test_scale_degree_extensions(self):
        # 1. Scale degree accidental test (4# in key of C major -> F#4)
        code1 = """
        metadata: { key: "C", scale: "major" }
        main = 4#
        """
        ast1 = parse_motif(code1)
        struct1, _ = compile_program(ast1, 'main')
        notes1 = [ev for ev in struct1.events if isinstance(ev, NoteEvent)]
        self.assertEqual(len(notes1), 1)
        self.assertEqual(notes1[0].pitch, 66)  # F#4

        # 2. Scale degree octave test (1@3 -> C3)
        code2 = """
        metadata: { key: "C", scale: "major" }
        main = 1@3
        """
        ast2 = parse_motif(code2)
        struct2, _ = compile_program(ast2, 'main')
        notes2 = [ev for ev in struct2.events if isinstance(ev, NoteEvent)]
        self.assertEqual(len(notes2), 1)
        self.assertEqual(notes2[0].pitch, 48)  # C3

        # 3. Scale degree accidental + octave test (3#@5 -> E#5 / F5)
        code3 = """
        metadata: { key: "C", scale: "major" }
        main = 3#@5
        """
        ast3 = parse_motif(code3)
        struct3, _ = compile_program(ast3, 'main')
        notes3 = [ev for ev in struct3.events if isinstance(ev, NoteEvent)]
        self.assertEqual(len(notes3), 1)
        self.assertEqual(notes3[0].pitch, 77)  # E#5 (76 + 1)

        # 4. Mixed chords test
        code4 = """
        metadata: { key: "C", scale: "major" }
        main = <1@3, 3@3, 5@3>
        """
        ast4 = parse_motif(code4)
        struct4, _ = compile_program(ast4, 'main')
        notes4 = sorted([ev for ev in struct4.events if isinstance(ev, NoteEvent)], key=lambda e: e.pitch)
        self.assertEqual(len(notes4), 3)
        self.assertEqual(notes4[0].pitch, 48)  # C3
        self.assertEqual(notes4[1].pitch, 52)  # E3
        self.assertEqual(notes4[2].pitch, 55)  # G3

        # 5. Suffixed scale degrees are rejected in numeric repeat/duration/builtin contexts
        code5 = """
        trill(note, dur, subdiv) = [[note:(dur / (subdiv * 2)), note:(dur / (subdiv * 2)) | transpose(2)] * subdiv]
        main = trill(C5, 1/2, 4#)
        """
        with self.assertRaises(MotifCompilerError):
            compile_program(parse_motif(code5), 'main')

        with self.assertRaises(MotifCompilerError):
            compile_program(parse_motif("main = C4 | transpose(4#)"), 'main')

        # 6. Multi-digit scale degrees with accidentals, octaves, durations, and chords
        code6 = """
        metadata: { key: "C", scale: "major" }
        main = [8#, 9@5, 10b@3, 12#@3/8., <1@3, 5, 8#, 9@5>]
        """
        struct6, _ = compile_program(parse_motif(code6), 'main')
        notes6 = sorted([ev for ev in struct6.events if isinstance(ev, NoteEvent)], key=lambda e: (e.start_time, e.pitch))
        # 8# (C#5=73), 9@5 (D6=86), 10b@3 (Eb4=63), 12#@3/8. (G#4=68, dur=3/4), chord <C3=48, G3=55, C#4=61, D6=86>
        self.assertEqual([n.pitch for n in notes6[:4]], [73, 86, 63, 68])
        self.assertEqual(notes6[3].duration, Fraction(3, 4))
        self.assertEqual([n.pitch for n in notes6[4:]], [48, 55, 61, 86])

        # 7. Bare single-digit integers parse as LiteralNode and work via numeric variable references
        from motif.ast import LiteralNode
        ast7 = parse_motif("steps = 2\nmain = C4 | transpose(steps)")
        self.assertIsInstance(ast7.statements[0].expression, LiteralNode)
        self.assertEqual(ast7.statements[0].expression.value, 2)
        struct7, _ = compile_program(ast7, 'main')
        notes7 = [ev for ev in struct7.events if isinstance(ev, NoteEvent)]
        self.assertEqual([n.pitch for n in notes7], [62])  # D4

    def test_standalone_fraction_note_events(self):
        code = "main = [1/8, 2, 3, 4, 5, 6, 7, 8]"
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'main')
        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
        self.assertEqual(len(notes), 8)
        # Check first note: scale degree 1 (resolved to C4=60 under default C major), duration Fraction(1, 8) of a whole note = 0.5 beats
        self.assertEqual(notes[0].pitch, 60)
        self.assertEqual(notes[0].duration, Fraction(1, 2))
        self.assertEqual(notes[0].start_time, Fraction(0))
        # Check second note: scale degree 2, inherits duration Fraction(1, 8) of a whole note = 0.5 beats
        self.assertEqual(notes[1].pitch, 62)
        self.assertEqual(notes[1].duration, Fraction(1, 2))
        self.assertEqual(notes[1].start_time, Fraction(1, 2))

        # Test fraction simplification bug (e.g. 6/8 must not simplify to 3/4 in note context)
        code1 = "main = [6:1/8, 5, 3, 1]"
        code2 = "main = [6/8, 5, 3, 1]"

        struct1, _ = compile_program(parse_motif(code1), 'main')
        struct2, _ = compile_program(parse_motif(code2), 'main')

        notes1 = [ev for ev in struct1.events if isinstance(ev, NoteEvent)]
        notes2 = [ev for ev in struct2.events if isinstance(ev, NoteEvent)]

        self.assertEqual(len(notes1), 4)
        self.assertEqual(len(notes2), 4)

        # In C major (key of C):
        # Scale degree 6 is A4 (MIDI 69)
        # Scale degree 5 is G4 (MIDI 67)
        # Scale degree 3 is E4 (MIDI 64)
        # Scale degree 1 is C4 (MIDI 60)
        # All durations should be 1/8 of a whole note (0.5 beats)
        for i in range(4):
            self.assertEqual(notes1[i].pitch, notes2[i].pitch)
            self.assertEqual(notes1[i].duration, notes2[i].duration)
            self.assertEqual(notes1[i].start_time, notes2[i].start_time)

        self.assertEqual(notes2[0].pitch, 69)
        self.assertEqual(notes2[0].duration, Fraction(1, 2))

    def test_dynamic_repeats(self):
        # Test the user's trill template example using variables and parameter substitution in repeat counts
        code = """
        trill(note, dur, subdiv) = [[note:(dur / (subdiv * 2)), note:(dur / (subdiv * 2)) | transpose(2)] * subdiv]
        main = trill(C5, 1/2, 8)
        """
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'main')
        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
        # We expect 2 * 8 = 16 notes
        self.assertEqual(len(notes), 16)

        # Total duration should be 1/2 whole note = 2 beats
        self.assertEqual(struct.duration, Fraction(2))

        # Check individual note durations:
        # Each note dur is 1/2 / (8 * 2) = 1/32 whole note = 1/32 * 4 = 1/8 beat.
        for note in notes:
            self.assertEqual(note.duration, Fraction(1, 8))

        # Alternating pitches: C5 (72) and D5 (74)
        for i, note in enumerate(notes):
            if i % 2 == 0:
                self.assertEqual(note.pitch, 72)
            else:
                self.assertEqual(note.pitch, 74)

        # Test with subdiv = 4 (bare integer parses cleanly as LiteralNode)
        code2 = """
        trill(note, dur, subdiv) = [[note:(dur / (subdiv * 2)), note:(dur / (subdiv * 2)) | transpose(2)] * subdiv]
        main = trill(C5, 1/2, 4)
        """
        ast2 = parse_motif(code2)
        struct2, _ = compile_program(ast2, 'main')
        notes2 = [ev for ev in struct2.events if isinstance(ev, NoteEvent)]
        self.assertEqual(len(notes2), 8)
        self.assertEqual(struct2.duration, Fraction(2))
        for note in notes2:
            self.assertEqual(note.duration, Fraction(1, 4))

    def test_expression_level_repetition(self):
        # 1. Test sequence repetition at expression level
        code1 = "main = [C4, D4] * 3"
        ast1 = parse_motif(code1)
        struct1, _ = compile_program(ast1, 'main')
        notes1 = [ev for ev in struct1.events if isinstance(ev, NoteEvent)]
        self.assertEqual(len(notes1), 6)
        self.assertEqual([n.pitch for n in notes1], [60, 62, 60, 62, 60, 62])
        self.assertEqual(struct1.duration, Fraction(6))

        # 2. Test repetition combined with pipeline functions at expression level
        code2 = "main = [C4, D4] * 2 | transpose(2) | part(\"melody\")"
        ast2 = parse_motif(code2)
        struct2, _ = compile_program(ast2, 'main')
        notes2 = [ev for ev in struct2.events if isinstance(ev, NoteEvent)]
        self.assertEqual(len(notes2), 4)
        self.assertEqual([n.pitch for n in notes2], [62, 64, 62, 64])
        self.assertTrue(all(n.part == "melody" for n in notes2))

        # 3. Test note repetition at expression level
        code3 = "main = C4 * 4"
        ast3 = parse_motif(code3)
        struct3, _ = compile_program(ast3, 'main')
        notes3 = [ev for ev in struct3.events if isinstance(ev, NoteEvent)]
        self.assertEqual(len(notes3), 4)
        self.assertEqual([n.pitch for n in notes3], [60] * 4)

    def test_scoped_key_and_scale_modulation(self):
        import io
        import mido
        from motif.backends.midi import write_midi_file
        from motif.ir import KeyChangeEvent

        # 1. Sequential modulations (tonic only, parallel minor via kwarg, tonic+scale, restore)
        code1 = """
        metadata: { key: "C", scale: "major" }
        motif = [1/4, 3, 5]
        main = [
            motif,
            motif | key("G"),
            motif | key(scale="minor"),
            motif | key("D", "minor"),
            motif
        ]
        """
        struct1, _ = compile_program(parse_motif(code1), "main")
        notes1 = sorted([ev for ev in struct1.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual([n.pitch for n in notes1], [
            60, 64, 67,  # C major
            67, 71, 74,  # G major
            60, 63, 67,  # C minor
            62, 65, 69,  # D minor
            60, 64, 67,  # C major restored
        ])
        kcs1 = [(ev.start_time, ev.key, ev.scale) for ev in struct1.events if isinstance(ev, KeyChangeEvent)]
        self.assertEqual(kcs1, [
            (Fraction(0), "C", "major"),
            (Fraction(3), "G", "major"),
            (Fraction(6), "C", "minor"),
            (Fraction(9), "D", "minor"),
            (Fraction(12), "C", "major"),
        ])

        buf1 = io.BytesIO()
        write_midi_file(struct1, buf1)
        mid1 = mido.MidiFile(file=io.BytesIO(buf1.getvalue()))
        midi_keys = [m.key for m in mid1.tracks[0] if m.type == "key_signature"]
        self.assertEqual(midi_keys, ["C", "G", "Cm", "Dm", "C"])

        # 2. Final-section modulation drops phantom post-song restore; consecutive identical keys collapse
        struct2, _ = compile_program(parse_motif('metadata: { key: "C", scale: "major" }\nmain = [[1/4, 3], [1/4, 3] | key("Eb")]'), "main")
        kcs2 = [(ev.start_time, ev.key, ev.scale) for ev in struct2.events if isinstance(ev, KeyChangeEvent)]
        self.assertEqual(kcs2, [(Fraction(0), "C", "major"), (Fraction(2), "Eb", "major")])

        struct_same, _ = compile_program(parse_motif('metadata: { key: "C", scale: "major" }\nmain = [[1/4] | key("G"), [3/4] | key("G")]'), "main")
        kcs_same = [(ev.start_time, ev.key, ev.scale) for ev in struct_same.events if isinstance(ev, KeyChangeEvent)]
        self.assertEqual(kcs_same, [(Fraction(0), "G", "major")])

        # 3. Modulating a multi-part variable with internal post-eval transforms modulates all voices in sync
        code3 = """
        metadata: { key: "C", scale: "major" }
        chorus = {
            [1/4, 3] | part("lead") | volume("ff"),
            [1@3/2] | part("bass")
        }
        main = [chorus, chorus | key("Eb")]
        """
        struct3, _ = compile_program(parse_motif(code3), "main")
        lead_pitches = [ev.pitch for ev in sorted(struct3.events, key=lambda e: e.start_time) if isinstance(ev, NoteEvent) and ev.part == "lead"]
        bass_pitches = [ev.pitch for ev in sorted(struct3.events, key=lambda e: e.start_time) if isinstance(ev, NoteEvent) and ev.part == "bass"]
        self.assertEqual(lead_pitches, [60, 64, 63, 67])  # C4, E4 then Eb4, G4
        self.assertEqual(bass_pitches, [48, 51])          # C3 then Eb3

        # 4. Nested key() scopes override lexically and restore cleanly on exit
        code4 = """
        metadata: { key: "C", scale: "major" }
        inner = [1/4, 3] | key("D", "minor")
        main = [1/4, inner, 1/4] | key("G")
        """
        struct4, _ = compile_program(parse_motif(code4), "main")
        notes4 = sorted([ev for ev in struct4.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual([n.pitch for n in notes4], [67, 62, 65, 67])
        kcs4 = [(ev.start_time, ev.key, ev.scale) for ev in struct4.events if isinstance(ev, KeyChangeEvent)]
        self.assertEqual(kcs4, [
            (Fraction(0), "G", "major"),
            (Fraction(1), "D", "minor"),
            (Fraction(3), "G", "major"),
        ])

        # 5. Chained key(), key() + each(), variable key() + each(), and key() + fermata()
        struct_chain, _ = compile_program(parse_motif('main = [1/4, 3] | key("G") | key(scale="minor")'), "main")
        self.assertEqual([ev.pitch for ev in sorted(struct_chain.events, key=lambda e: e.start_time) if isinstance(ev, NoteEvent)], [67, 70])

        code_each = """
        minor_chords = [<1, 3, 5>/4, <4, 6, 8>/4] | key("D", "minor")
        a = minor_chords | each(arpeggiate, 1/8)
        b = [1/4, 3/4] | each(key, "G")
        """
        ast_each = parse_motif(code_each)
        sa, _ = compile_program(ast_each, "a")
        self.assertEqual([ev.pitch for ev in sorted(sa.events, key=lambda e: e.start_time) if isinstance(ev, NoteEvent)], [62, 65, 69, 67, 70, 74])
        sb, _ = compile_program(ast_each, "b")
        self.assertEqual([ev.pitch for ev in sorted(sb.events, key=lambda e: e.start_time) if isinstance(ev, NoteEvent)], [67, 71])

        struct_ferm, _ = compile_program(parse_motif('metadata: { key: "C", scale: "major" }\nmain = [[1/4, 3] | key("G") | fermata(2), [1/4]]'), "main")
        kcs_ferm = [(ev.start_time, ev.key, ev.scale) for ev in struct_ferm.events if isinstance(ev, KeyChangeEvent)]
        self.assertEqual(kcs_ferm, [(Fraction(0), "G", "major"), (Fraction(3), "C", "major")])

        # 6. Strict rejections: key() after post-eval transform, empty args, invalid tonic/scale, non-string tonic
        for bad_code, expected in [
            ('main = [1, 3, 5] | transpose(2) | key("G")', "start of a pipeline"),
            ('main = [1] | key()', "requires at least one argument"),
            ('main = [1] | key("H")', "Unrecognized key name"),
            ('main = [1] | key(scale="bogus")', "Unrecognized scale name"),
            ('main = [1] | key(2)', "must be a string"),
        ]:
            with self.assertRaises(MotifCompilerError) as ctx:
                compile_program(parse_motif(bad_code), "main")
            self.assertIn(expected, str(ctx.exception))


class TestCachingAndImmutability(unittest.TestCase):
    def test_caching_mutation_bug(self):
        code = """
        note = C4/16
        main_1 = [note * 12] | each(transpose, -1)
        main_2 = [C4/16 * 12] | each(transpose, -1)
        main_3 = [{note} * 12] | each(transpose, -1)
        """
        ast = parse_motif(code)

        # Compile main_1
        struct_1, _ = compile_program(ast, 'main_1')
        pitches_1 = [ev.pitch for ev in struct_1.events if isinstance(ev, NoteEvent)]

        # Compile main_2
        struct_2, _ = compile_program(ast, 'main_2')
        pitches_2 = [ev.pitch for ev in struct_2.events if isinstance(ev, NoteEvent)]

        # Compile main_3
        struct_3, _ = compile_program(ast, 'main_3')
        pitches_3 = [ev.pitch for ev in struct_3.events if isinstance(ev, NoteEvent)]

        expected = [59] * 12 # C4 (60) transposed by -1
        self.assertEqual(pitches_1, expected)
        self.assertEqual(pitches_2, expected)
        self.assertEqual(pitches_3, expected)

    def test_pipeline_immutability(self):
        # Verify that running a pipeline transformation does not mutate the original cached variable's structure
        code = """
        original_seq = [C4:1/4, E4:1/4]
        part1 = original_seq | transpose(12)
        part2 = original_seq
        """
        ast = parse_motif(code)
        struct1, state = compile_program(ast, 'part1')
        struct2, _ = compile_program(ast, 'part2')

        # part1 notes should be transposed (60 + 12 = 72, 64 + 12 = 76)
        notes1 = [ev.pitch for ev in struct1.events if isinstance(ev, NoteEvent)]
        self.assertEqual(notes1, [72, 76])

        # part2 notes (original_seq) should NOT be transposed (60, 64)
        notes2 = [ev.pitch for ev in struct2.events if isinstance(ev, NoteEvent)]
        self.assertEqual(notes2, [60, 64])

    def test_dynamic_evaluation_caching_and_context(self):
        # Verify that variables evaluate dynamically against the active octave and duration
        # rather than hitting a stale cache.
        code = """
        metadata: { key: "C", scale: "major" }
        foo = 1
        main = [
            foo/4.,           // 1.5 beats in octave 4 (C4)
            C5/4,             // switches active octave to 5
            foo/4             // 1.0 beats in octave 5 (C5)
        ]
        """
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)

        self.assertEqual(len(notes), 3)
        # Note 1: foo/4. in octave 4 (pitch 60), duration 1.5 beats (3/2)
        self.assertEqual(notes[0].start_time, Fraction(0))
        self.assertEqual(notes[0].pitch, 60)
        self.assertEqual(notes[0].duration, Fraction(3, 2))

        # Note 2: C5/4 (pitch 72), duration 1.0 beats (1)
        self.assertEqual(notes[1].start_time, Fraction(3, 2))
        self.assertEqual(notes[1].pitch, 72)
        self.assertEqual(notes[1].duration, Fraction(1))

        # Note 3: foo/4 in octave 5 (pitch 72), duration 1.0 beats (1)
        self.assertEqual(notes[2].start_time, Fraction(5, 2))
        self.assertEqual(notes[2].pitch, 72)
        self.assertEqual(notes[2].duration, Fraction(1))


class TestEventDeduplication(unittest.TestCase):
    def test_basic_collapsing(self):
        # A superposition of duplicate notes collapses to a single note
        code = "main = { C4, C4 }"
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'main')
        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0].pitch, 60)

    def test_chord_overlap_collapsing(self):
        # Overlapping chords collapse duplicates
        code = "main = { <C4, E, G>, <E4, G, C5> }"
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.pitch)
        self.assertEqual(len(notes), 4)
        # Pitches: C4 (60), E4 (64), G4 (67), C5 (72)
        self.assertEqual([n.pitch for n in notes], [60, 64, 67, 72])

    def test_overlapping_chord_arpeggio(self):
        # Overlapping chords arpeggiated play exactly 4 notes (C4, E4, G4, C5)
        code = """
        import "standard_chords.mtf" as chords
        main = { chords.Cmaj, chords.Cmaj | inversion(1) } | arpeggiate(1/4)
        """
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual(len(notes), 4)
        # pitches sorted by start time: C4 (60), E4 (64), G4 (67), C5 (72)
        self.assertEqual([n.pitch for n in notes], [60, 64, 67, 72])
        # times: 0.0, 1.0, 2.0, 3.0 beats
        self.assertEqual([n.start_time for n in notes], [Fraction(0), Fraction(1), Fraction(2), Fraction(3)])
        self.assertEqual([n.duration for n in notes], [Fraction(1)] * 4)


class TestEvaluationBoundaries(unittest.TestCase):
    def test_division_by_zero_duration(self):
        # Division by zero in duration expression should raise MotifCompilerError wrapping ZeroDivisionError
        code = "main = C4:(1 / 0)"
        ast = parse_motif(code)
        with self.assertRaises(MotifCompilerError) as ctx:
            compile_program(ast, 'main')
        self.assertIn("Division by zero", str(ctx.exception))

    def test_out_of_bounds_pitch_clamping(self):
        # Pitches exceeding MIDI boundaries [0, 127] should be safely clamped
        code = "main = [C0 | transpose(-24), G9 | transpose(24)]"
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'main')
        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
        self.assertEqual(notes[0].pitch, 0)   # clamped to 0
        self.assertEqual(notes[1].pitch, 127) # clamped to 127

    def test_invalid_scale_metadata(self):
        # Invalid scale name in metadata block should raise MotifCompilerError wrapping ValueError
        code = """
        metadata: {
            scale: "majr"
        }
        main = C4
        """
        ast = parse_motif(code)
        with self.assertRaises(MotifCompilerError) as ctx:
            compile_program(ast, 'main')
        self.assertIn("Unrecognized scale name", str(ctx.exception))

    def test_file_error_traceability(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tests_subdir = os.path.join(tmpdir, "tests")
            os.makedirs(tests_subdir, exist_ok=True)
            mock_import_path = os.path.join(tests_subdir, "mock_error_import.mtf")
            with open(mock_import_path, "w", encoding="utf-8") as f:
                f.write("error_var = [ C4, undefined_var ]\n")

            code = """
            import "mock_error_import.mtf" as mock
            main = mock.error_var
            """

            main_path = os.path.join(tests_subdir, "main_test.mtf")
            ast = parse_motif(code, filepath=main_path)
            with self.assertRaises(MotifCompilerError) as ctx:
                compile_program(ast, 'main')
            e = ctx.exception
            self.assertIsNotNone(e.filepath)
            self.assertIn("mock_error_import.mtf", e.filepath)
            self.assertIn("mock_error_import.mtf", str(e))

    def test_std_chords_diminished_roman_numerals_and_enharmonic_chords(self):
        # 1. Diminished Roman numerals io-viio resolve to diminished triads on degrees 1-7 in C major
        code_rn = """
        import std.chords as c
        main = [ c.io/4, c.iio/4, c.iiio/4, c.ivo/4, c.vo/4, c.vio/4, c.viio/4 ]
        """
        struct_rn, _ = compile_program(parse_motif(code_rn), "main")
        notes_by_beat = {}
        for ev in struct_rn.events:
            if isinstance(ev, NoteEvent):
                notes_by_beat.setdefault(ev.start_time, []).append(ev.pitch)
        self.assertEqual(
            [sorted(notes_by_beat[Fraction(i)]) for i in range(7)],
            [
                [60, 63, 66],  # io
                [62, 65, 68],  # iio
                [64, 67, 70],  # iiio
                [65, 68, 71],  # ivo
                [67, 70, 73],  # vo
                [69, 72, 75],  # vio
                [71, 74, 77],  # viio
            ],
        )

        # 2. Dominant-7th <Root>dom7 chords and corrected enharmonic spellings produce exact MIDI pitches
        expected = {
            "Cm": [60, 63, 67],
            "Cdim": [60, 63, 66],
            "Cdom7": [60, 64, 67, 70],
            "Csharpmaj7": [61, 65, 68, 72],
            "Dbdom7": [61, 65, 68, 71],
            "Fdim": [65, 68, 71],
            "Gbdom7": [66, 70, 73, 76],
            "Gsharpmaj": [68, 72, 75],
            "Bbdim": [70, 73, 76],
            "Bbaug": [70, 74, 78],
        }
        lines = ["import std.chords as c"]
        for name in expected:
            lines.append(f"t_{name} = c.{name}")
        ast = parse_motif("\n".join(lines))
        for name, exp_pitches in expected.items():
            st, _ = compile_program(ast, f"t_{name}")
            actual = sorted(ev.pitch for ev in st.events if isinstance(ev, NoteEvent))
            self.assertEqual(actual, exp_pitches, f"Mismatch for c.{name}")


if __name__ == "__main__":
    unittest.main()
