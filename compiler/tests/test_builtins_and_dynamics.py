"""Unit tests for Motif built-in pipeline functions, dynamics, tempo curves, and each()."""

from fractions import Fraction
import unittest

import _helpers  # noqa: F401 - ensures compiler/src is on sys.path

from motif.compiler import MotifCompilerError, NoteEvent, TempoEvent, compile_program
from motif.parser import parse_motif


class TestPipelineBuiltins(unittest.TestCase):
    def test_pipeline_transformations(self):
        code = "bass = [C3:1/4, G3, C4] | transpose(5) | volume(100) | part(1) | instrument(33)"
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'bass')
        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]

        self.assertEqual(len(notes), 3)
        # Transposed by +5: C3 (48 -> 53), G3 (55 -> 60), C4 (60 -> 65)
        self.assertEqual([n.pitch for n in notes], [53, 60, 65])
        self.assertTrue(all(n.volume == 100 for n in notes))
        self.assertTrue(all(n.part == 1 for n in notes))
        self.assertTrue(all(n.instrument == 33 for n in notes))

    def test_chords_and_inversions(self):
        code = """
        import "standard_chords.mtf" as chords

        // Test explicit inversions
        chord_base = <C4, E, G>
        chord_inv1 = chord_base | inversion(1)
        chord_inv_neg1 = chord_base | inversion(-1)

        // Test stdlib named chords & relative octave transpositions
        c_maj_o3 = chords.Cmaj | shift_octave(-1)
        g_maj_o3 = chords.Gmaj | shift_octave(-1)

        // Test imported aliases
        c_m_o3 = chords.CM | shift_octave(-1)
        d_m_o3 = chords.Dm | shift_octave(-1)

        // Test variable durations
        chord_dur_simple = chords.Dmin/2
        chord_dur_complex = chords.Fmaj:2/1

        // Test sequence of chords and mapping each
        prog = [ chords.Cmaj, chords.Fmaj, chords.Gmaj ] | each(inversion, 1) | shift_octave(-1)
        """
        ast = parse_motif(code, filepath="tests/test_chords.mtf")

        # 1. Verify standard inversion(1)
        struct, _ = compile_program(ast, 'chord_inv1')
        pitches = [ev.pitch for ev in struct.events if isinstance(ev, NoteEvent)]
        self.assertEqual(pitches, [64, 67, 72])

        # 2. Verify negative inversion(-1)
        struct, _ = compile_program(ast, 'chord_inv_neg1')
        pitches = [ev.pitch for ev in struct.events if isinstance(ev, NoteEvent)]
        self.assertEqual(pitches, [55, 60, 64])

        # 3. Verify octave shifting on standard chords
        struct, _ = compile_program(ast, 'c_maj_o3')
        pitches = [ev.pitch for ev in struct.events if isinstance(ev, NoteEvent)]
        self.assertEqual(pitches, [48, 52, 55])

        # 4. Verify octave shifting on non-C chords
        struct, _ = compile_program(ast, 'g_maj_o3')
        pitches = [ev.pitch for ev in struct.events if isinstance(ev, NoteEvent)]
        self.assertEqual(pitches, [55, 59, 62])

        # 5. Verify imported aliases
        struct_alias, _ = compile_program(ast, 'c_m_o3')
        pitches_alias = [ev.pitch for ev in struct_alias.events if isinstance(ev, NoteEvent)]
        self.assertEqual(pitches_alias, [48, 52, 55])

        struct_alias2, _ = compile_program(ast, 'd_m_o3')
        pitches_alias2 = [ev.pitch for ev in struct_alias2.events if isinstance(ev, NoteEvent)]
        self.assertEqual(pitches_alias2, [50, 53, 57])

        # 6. Verify variable durations
        struct_dur1, _ = compile_program(ast, 'chord_dur_simple')
        self.assertEqual(struct_dur1.duration, 2)

        struct_dur2, _ = compile_program(ast, 'chord_dur_complex')
        self.assertEqual(struct_dur2.duration, 8)

        # 7. Verify sequence of chords with mapped inversions and octave shifting
        struct_prog, _ = compile_program(ast, 'prog')
        events = sorted([ev for ev in struct_prog.events if isinstance(ev, NoteEvent)], key=lambda e: (e.start_time, e.pitch))
        times_and_pitches = [(float(e.start_time), e.pitch) for e in events]
        expected = [
            (0.0, 52), (0.0, 55), (0.0, 60),  # Cmaj inv 1 (E3, G3, C4)
            (1.0, 57), (1.0, 60), (1.0, 65),  # Fmaj inv 1 (A3, C4, F4)
            (2.0, 59), (2.0, 62), (2.0, 67)   # Gmaj inv 1 (B3, D4, G4)
        ]
        self.assertEqual(times_and_pitches, expected)

    def test_shift_octave_and_removed_octave(self):
        # 1. Positive, negative, and zero relative shifts on mixed-octave passages
        code = """
        phrase = [B3, C4, E4]
        up1 = phrase | shift_octave(1)
        down2 = phrase | shift_octave(-2)
        same = phrase | shift_octave(0)
        via_each = [C4, G4] | each(shift_octave, -1)
        delta = 2
        via_var = C3 | shift_octave(delta)
        clamped_high = G9 | shift_octave(2)
        clamped_low = C0 | shift_octave(-2)
        """
        ast = parse_motif(code)

        struct_up1, _ = compile_program(ast, 'up1')
        self.assertEqual([ev.pitch for ev in struct_up1.events if isinstance(ev, NoteEvent)], [71, 72, 76])

        struct_down2, _ = compile_program(ast, 'down2')
        self.assertEqual([ev.pitch for ev in struct_down2.events if isinstance(ev, NoteEvent)], [35, 36, 40])

        struct_same, _ = compile_program(ast, 'same')
        self.assertEqual([ev.pitch for ev in struct_same.events if isinstance(ev, NoteEvent)], [59, 60, 64])

        struct_each, _ = compile_program(ast, 'via_each')
        self.assertEqual([ev.pitch for ev in struct_each.events if isinstance(ev, NoteEvent)], [48, 55])

        struct_var, _ = compile_program(ast, 'via_var')
        self.assertEqual([ev.pitch for ev in struct_var.events if isinstance(ev, NoteEvent)], [72])

        struct_hi, _ = compile_program(ast, 'clamped_high')
        self.assertEqual([ev.pitch for ev in struct_hi.events if isinstance(ev, NoteEvent)], [127])

        struct_lo, _ = compile_program(ast, 'clamped_low')
        self.assertEqual([ev.pitch for ev in struct_lo.events if isinstance(ev, NoteEvent)], [0])

        # 2. Legacy octave() pipeline built-in is removed
        with self.assertRaises(MotifCompilerError) as ctx:
            compile_program(parse_motif("main = C4 | octave(3)"), 'main')
        self.assertIn("Unsupported function call: 'octave'", str(ctx.exception))

    def test_removed_midi_aliases(self):
        from motif.compiler import MotifCompilerError

        # Legacy MIDI-specific pipeline functions should raise unknown function errors
        with self.assertRaises(MotifCompilerError):
            compile_program(parse_motif("main = [C4] | velocity(100)"), 'main')

        with self.assertRaises(MotifCompilerError):
            compile_program(parse_motif("main = [C4] | channel(1)"), 'main')

        # Legacy MIDI-specific metadata keys should not affect volume or part
        code = """
        metadata: {
            velocity: 120,
            channel: 3
        }
        main = [C4]
        """
        struct, _ = compile_program(parse_motif(code), 'main')
        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
        self.assertEqual(notes[0].volume, 80)
        self.assertEqual(notes[0].part, 0)

    def test_string_parts_mapping(self):
        code = """
        metadata: { key: "C", scale: "major" }
        melody_part = [C4:1/4, E4, G4] | part("melody")
        backing_part = [C3:1/2, G3] | part("backing")
        main = {melody_part, backing_part}
        """
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'main')

        # Verify note parts are preserved as strings
        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
        melody_notes = [n for n in notes if n.pitch >= 60]
        backing_notes = [n for n in notes if n.pitch < 60]

        self.assertTrue(all(n.part == "melody" for n in melody_notes))
        self.assertTrue(all(n.part == "backing" for n in backing_notes))

        # Verify MIDI backend assigns them to different channels
        from motif.backends.midi import MidiBackend
        backend = MidiBackend()

        melody_chan = backend._get_channel("melody")
        backing_chan = backend._get_channel("backing")

        self.assertNotEqual(melody_chan, backing_chan)
        self.assertEqual(melody_chan, 0)
        self.assertEqual(backing_chan, 1)

    def test_percussion_support(self):
        # Test 1: Compile drums part mapping to channel 9 (0-indexed)
        code = """
        import "midi_drums.mtf" as d

        drum_pattern = [d.kick:1/4, d.snare/4, d.kick/4, d.snare/4] | part("drums") | instrument("powerkit")
        main = drum_pattern
        """
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'main')
        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]

        self.assertEqual(len(notes), 4)
        # Check MIDI pitch values resolved from midi_drums.mtf
        # d.kick is B1 (35), d.snare is D2 (38)
        self.assertEqual([n.pitch for n in notes], [35, 38, 35, 38])
        self.assertTrue(all(n.part == "drums" for n in notes))
        self.assertTrue(all(n.instrument == "powerkit" for n in notes))

        # Test 2: Verify channel assignment and program change resolved via MidiBackend
        from motif.backends.midi import MidiBackend
        backend = MidiBackend()

        # Resolve channel for "drums"
        chan = backend._get_channel("drums")
        self.assertEqual(chan, 9)

        # Check program number resolution in GM_INSTRUMENTS
        from motif.backends.midi import GM_INSTRUMENTS
        self.assertEqual(GM_INSTRUMENTS['powerkit'], 16)
        self.assertEqual(GM_INSTRUMENTS['jazzkit'], 32)

    def test_drums_builtin_shorthand(self):
        import io
        import mido
        from motif.backends.midi import write_midi_file
        from motif.ir import DynamicEvent, SustainEvent

        # 1. drums() with no argument sets part="drums" on notes, sustain, and dynamics without overriding instrument
        code_no_arg = """
        import "midi_drums.mtf" as d
        main = [d.kick/4, d.snare/4] | sustain() | crescendo(110) | drums()
        """
        struct_no_arg, _ = compile_program(parse_motif(code_no_arg), 'main')
        notes = [ev for ev in struct_no_arg.events if isinstance(ev, NoteEvent)]
        sustains = [ev for ev in struct_no_arg.events if isinstance(ev, SustainEvent)]
        dynamics = [ev for ev in struct_no_arg.events if isinstance(ev, DynamicEvent)]
        self.assertEqual([n.pitch for n in notes], [35, 38])
        self.assertTrue(all(n.part == "drums" and n.instrument is None for n in notes))
        self.assertTrue(sustains and all(s.part == "drums" for s in sustains))
        self.assertTrue(dynamics and all(d.part == "drums" for d in dynamics))

        # 2. drums(kit) sets part="drums" and instrument=kit, routing to MIDI channel 9 with program change
        code_with_kit = """
        import "midi_drums.mtf" as d
        main = [d.kick/4, d.snare/4] | drums("powerkit")
        """
        struct_kit, _ = compile_program(parse_motif(code_with_kit), 'main')
        kit_notes = [ev for ev in struct_kit.events if isinstance(ev, NoteEvent)]
        self.assertTrue(all(n.part == "drums" and n.instrument == "powerkit" for n in kit_notes))

        buf = io.BytesIO()
        write_midi_file(struct_kit, buf)
        mid = mido.MidiFile(file=io.BytesIO(buf.getvalue()))
        prog_msgs = [m for t in mid.tracks for m in t if m.type == "program_change"]
        note_msgs = [m for t in mid.tracks for m in t if m.type == "note_on" and m.velocity > 0]
        self.assertEqual(len(prog_msgs), 1)
        self.assertEqual(prog_msgs[0].channel, 9)
        self.assertEqual(prog_msgs[0].program, 16)
        self.assertTrue(all(m.channel == 9 for m in note_msgs))

        # 3. drums() accepts integer program number and works inside each()
        code_int_each = """
        import "midi_drums.mtf" as d
        main = [d.kick/4, d.snare/4] | each(drums, 32)
        """
        struct_each, _ = compile_program(parse_motif(code_int_each), 'main')
        each_notes = [ev for ev in struct_each.events if isinstance(ev, NoteEvent)]
        self.assertEqual(len(each_notes), 2)
        self.assertTrue(all(n.part == "drums" and n.instrument == 32 for n in each_notes))

        # 4. Too many arguments raises an error
        with self.assertRaises(MotifCompilerError):
            compile_program(parse_motif('main = C4 | drums("powerkit", "extra")'), 'main')

    def test_extended_gm2_gs_midi_drums(self):
        code = """
        import std.drums
        main = [
            drums.high_q/8,
            drums.slap,
            drums.scratch_push,
            drums.scratch_pull,
            drums.sticks,
            drums.square_click,
            drums.metronome_click,
            drums.metronome_bell,
            drums.kick,
            drums.open_triangle,
            drums.shaker,
            drums.jingle_bell,
            drums.bell_tree,
            drums.chimes,
            drums.castanets,
            drums.mute_surdo,
            drums.open_surdo
        ] | drums()
        """
        struct, _ = compile_program(parse_motif(code), "main")
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual(
            [n.pitch for n in notes],
            [27, 28, 29, 30, 31, 32, 33, 34, 35, 81, 82, 83, 84, 84, 85, 86, 87],
        )
        self.assertTrue(all(n.part == "drums" for n in notes))


class TestArpeggiateAndRoll(unittest.TestCase):
    def test_arpeggiate_without_args(self):
        # plays C4, E4, G4, C5 sequentially dividing chord duration (2 beats total / 4 notes = 0.5 beats each)
        ast = parse_motif("main = <C4, E, G, C5>/2 | arpeggiate()")
        struct, _ = compile_program(ast, 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual(len(notes), 4)
        self.assertEqual([n.pitch for n in notes], [60, 64, 67, 72])
        self.assertEqual([n.duration for n in notes], [Fraction(1, 2)] * 4)
        self.assertEqual([n.start_time for n in notes], [Fraction(0), Fraction(1, 2), Fraction(1, 1), Fraction(3, 2)])
        self.assertEqual(struct.duration, Fraction(2, 1))

    def test_arpeggiate_with_args(self):
        # plays C4, E4, G4, C5 sequentially with 1/4 whole note (1 beat) duration each
        ast = parse_motif("main = <C4, E, G, C5> | arpeggiate(1/4)")
        struct, _ = compile_program(ast, 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual(len(notes), 4)
        self.assertEqual([n.duration for n in notes], [Fraction(1, 1)] * 4)
        self.assertEqual([n.start_time for n in notes], [Fraction(0), Fraction(1, 1), Fraction(2, 1), Fraction(3, 1)])
        self.assertEqual(struct.duration, Fraction(4, 1))

    def test_roll(self):
        # D4, F#4, A4, D5 (pitches 62, 66, 69, 74) starting at 0, delayed by 1/32 whole note (0.125 beats) successively
        ast = parse_motif("main = <D4, F#, A, D5>/2 | roll(1/32)")
        struct, _ = compile_program(ast, 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual(len(notes), 4)
        self.assertEqual([n.pitch for n in notes], [62, 66, 69, 74])
        self.assertEqual(notes[0].start_time, Fraction(0))
        self.assertEqual(notes[0].duration, Fraction(2, 1))
        self.assertEqual(notes[1].start_time, Fraction(1, 8))
        self.assertEqual(notes[1].duration, Fraction(15, 8))
        self.assertEqual(notes[2].start_time, Fraction(2, 8))
        self.assertEqual(notes[2].duration, Fraction(14, 8))
        self.assertEqual(notes[3].start_time, Fraction(3, 8))
        self.assertEqual(notes[3].duration, Fraction(13, 8))

    def test_arpeggiate_descending(self):
        # plays C5, G4, E4, C4 sequentially dividing chord duration (2 beats total / 4 notes = 0.5 beats each)
        ast = parse_motif("main = <C4, E, G, C5>/2 | arpeggiate(\"desc\")")
        struct, _ = compile_program(ast, 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual(len(notes), 4)
        self.assertEqual([n.pitch for n in notes], [72, 67, 64, 60])
        self.assertEqual([n.duration for n in notes], [Fraction(1, 2)] * 4)
        self.assertEqual([n.start_time for n in notes], [Fraction(0), Fraction(1, 2), Fraction(1, 1), Fraction(3, 2)])
        self.assertEqual(struct.duration, Fraction(2, 1))

        # Test arpeggiate with 2 arguments: duration and direction
        ast2 = parse_motif("main = <C4, E, G, C5> | arpeggiate(1/4, \"descending\")")
        struct2, _ = compile_program(ast2, 'main')
        notes2 = sorted([ev for ev in struct2.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual(len(notes2), 4)
        self.assertEqual([n.pitch for n in notes2], [72, 67, 64, 60])
        self.assertEqual([n.duration for n in notes2], [Fraction(1, 1)] * 4)
        self.assertEqual([n.start_time for n in notes2], [Fraction(0), Fraction(1, 1), Fraction(2, 1), Fraction(3, 1)])
        self.assertEqual(struct2.duration, Fraction(4, 1))

    def test_roll_descending(self):
        # D5, A4, F#4, D4 (pitches 74, 69, 66, 62) starting at 0, delayed by 1/32 whole note (0.125 beats) successively
        ast = parse_motif("main = <D4, F#, A, D5>/2 | roll(1/32, \"descending\")")
        struct, _ = compile_program(ast, 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual(len(notes), 4)
        self.assertEqual([n.pitch for n in notes], [74, 69, 66, 62])
        self.assertEqual(notes[0].start_time, Fraction(0))
        self.assertEqual(notes[0].duration, Fraction(2, 1))
        self.assertEqual(notes[1].start_time, Fraction(1, 8))
        self.assertEqual(notes[1].duration, Fraction(15, 8))
        self.assertEqual(notes[2].start_time, Fraction(2, 8))
        self.assertEqual(notes[2].duration, Fraction(14, 8))
        self.assertEqual(notes[3].start_time, Fraction(3, 8))
        self.assertEqual(notes[3].duration, Fraction(13, 8))


class TestDynamicsTempoAndArticulation(unittest.TestCase):
    def test_dynamic_markings(self):
        from motif.compiler import NoteEvent

        # Test direct volume marking lookup
        ast = parse_motif("main = [C4] | volume(\"f\")")
        struct, _ = compile_program(ast, 'main')
        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
        self.assertEqual(notes[0].volume, 96) # f -> 96

        ast2 = parse_motif("main = [C4] | volume(\"ppp\")")
        struct2, _ = compile_program(ast2, 'main')
        notes2 = [ev for ev in struct2.events if isinstance(ev, NoteEvent)]
        self.assertEqual(notes2[0].volume, 16) # ppp -> 16

    def test_crescendo_interpolation_and_events(self):
        from motif.compiler import NoteEvent, DynamicEvent

        # Linear interpolation from 40 to 100 over a 4-note, 4-beat sequence
        ast = parse_motif("main = [C4:1/4, D4, E4, F4] | crescendo(40, 100)")
        struct, _ = compile_program(ast, 'main')

        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        self.assertEqual(len(notes), 4)
        self.assertEqual(notes[0].volume, 40)  # C4 at start_time 0
        self.assertEqual(notes[1].volume, 55)  # D4 at start_time 1 (ratio 0.25)
        self.assertEqual(notes[2].volume, 70)  # E4 at start_time 2 (ratio 0.5)
        self.assertEqual(notes[3].volume, 85)  # F4 at start_time 3 (ratio 0.75)

        # Verify one semantic DynamicEvent sweep span is recorded for the part
        dyns = sorted([ev for ev in struct.events if isinstance(ev, DynamicEvent)], key=lambda e: e.start_time)
        self.assertEqual(len(dyns), 1)
        self.assertEqual(dyns[0].start_time, Fraction(0))
        self.assertEqual(dyns[0].duration, Fraction(4))
        self.assertEqual(dyns[0].volume, 40)
        self.assertEqual(dyns[0].end_volume, 100)

        # Verify fermata stretches trailing DynamicEvent sweep duration too
        ast_ferm = parse_motif("main = [C4:1/4, D4, E4, F4] | crescendo(40, 100) | fermata(2)")
        struct_ferm, _ = compile_program(ast_ferm, 'main')
        dyns_ferm = [ev for ev in struct_ferm.events if isinstance(ev, DynamicEvent)]
        self.assertEqual(len(dyns_ferm), 1)
        self.assertEqual(dyns_ferm[0].duration, Fraction(5))

    def test_tempo_and_key_change_events(self):
        from motif.compiler import TempoEvent, KeyChangeEvent

        # Top-level metadata emits initial tempo/key events and pipeline tempo() emits mid-song TempoEvent
        code = """
        metadata: { tempo: 120, key: "C", scale: "major" }
        song = [
            C4:1/4,
            [D4/4] | tempo(140)
        ]
        """
        ast = parse_motif(code)
        struct, _ = compile_program(ast, 'song')

        tempos = sorted([ev for ev in struct.events if isinstance(ev, TempoEvent)], key=lambda e: e.start_time)
        key_changes = sorted([ev for ev in struct.events if isinstance(ev, KeyChangeEvent)], key=lambda e: e.start_time)

        self.assertEqual(len(tempos), 2)
        self.assertEqual(tempos[0].start_time, Fraction(0))
        self.assertEqual(tempos[0].bpm, 120.0)
        self.assertEqual(tempos[1].start_time, Fraction(1))  # after the 1-beat note (1/4 * 4)
        self.assertEqual(tempos[1].bpm, 140.0)

        self.assertEqual(len(key_changes), 1)
        self.assertEqual(key_changes[0].start_time, Fraction(0))
        self.assertEqual(key_changes[0].key, "C")
        self.assertEqual(key_changes[0].scale, "major")

    def test_sustain_semantic_event(self):
        from motif.compiler import SustainEvent

        ast = parse_motif("main = [C4:1/2] | sustain()")
        struct, _ = compile_program(ast, 'main')

        sustains = [ev for ev in struct.events if isinstance(ev, SustainEvent)]
        self.assertEqual(len(sustains), 1)
        self.assertEqual(sustains[0].start_time, Fraction(0))
        self.assertEqual(sustains[0].duration, Fraction(2))  # 1/2 * 4 = 2 beats
        self.assertEqual(sustains[0].part, 0)

    def test_tempo_sweeps(self):
        # 1. 2-argument form accelerando
        ast = parse_motif("main = [C4:1/4, D4:1/4] | accelerando(120, 160)")
        struct, _ = compile_program(ast, 'main')
        tempos = [ev for ev in struct.events if isinstance(ev, TempoEvent)]
        # We expect tempo events at times 0, 1, and 2
        self.assertEqual(len(tempos), 3)
        self.assertEqual(tempos[0].start_time, Fraction(0))
        self.assertEqual(tempos[0].bpm, 120.0)
        self.assertEqual(tempos[1].start_time, Fraction(1))
        self.assertEqual(tempos[1].bpm, 140.0)
        self.assertEqual(tempos[2].start_time, Fraction(2))
        self.assertEqual(tempos[2].bpm, 160.0)

        # 2. 1-argument form inheriting start BPM
        ast = parse_motif("""
        metadata: { tempo: 100 }
        main = [C4:1/2, D4:1/2] | rit(80)
        """)
        struct, _ = compile_program(ast, 'main')
        # rit(80) will use 100.0 as start_bpm.
        tempos = [ev for ev in struct.events if isinstance(ev, TempoEvent)]
        self.assertEqual(len(tempos), 3)
        self.assertEqual(tempos[0].start_time, Fraction(0))
        self.assertEqual(tempos[0].bpm, 100.0)
        self.assertEqual(tempos[1].start_time, Fraction(2))
        self.assertEqual(tempos[1].bpm, 90.0)
        self.assertEqual(tempos[2].start_time, Fraction(4))
        self.assertEqual(tempos[2].bpm, 80.0)

        # 3. Sequence state threading for tempo
        ast = parse_motif("""
        main = [C4:1/4 | tempo(140), D4:1/4 | accelerando(160)]
        """)
        struct, _ = compile_program(ast, 'main')
        tempos = [ev for ev in struct.events if isinstance(ev, TempoEvent)]
        # We expect:
        # tempo(140) at start time 0.0
        # accelerando(160) starts at start time 1.0 (inheriting 140.0 starting BPM from state) and ends at 2.0.
        # Tempo events at:
        # 0.0 (140.0) from tempo(140)
        # 1.0 (140.0) from accelerando(140, 160)
        # 2.0 (160.0) from accelerando(140, 160)
        self.assertEqual(len(tempos), 3)
        self.assertEqual(tempos[0].start_time, Fraction(0))
        self.assertEqual(tempos[0].bpm, 140.0)
        self.assertEqual(tempos[1].start_time, Fraction(1))
        self.assertEqual(tempos[1].bpm, 140.0)
        self.assertEqual(tempos[2].start_time, Fraction(2))
        self.assertEqual(tempos[2].bpm, 160.0)

    def test_fermatas(self):
        from motif.compiler import FermataEvent, MotifCompilerError, SustainEvent

        # 1. Simple fermata on a single note (default multiplier Fraction(2))
        ast = parse_motif("main = C4:1/4 | fermata()")
        struct, _ = compile_program(ast, 'main')
        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
        fermatas = [ev for ev in struct.events if isinstance(ev, FermataEvent)]

        self.assertIsInstance(struct.duration, Fraction)
        self.assertEqual(struct.duration, Fraction(2))  # 1/4 whole note = 1 beat * 2 = 2 beats
        self.assertEqual(len(notes), 1)
        self.assertIsInstance(notes[0].duration, Fraction)
        self.assertEqual(notes[0].duration, Fraction(2))
        self.assertEqual(len(fermatas), 1)
        self.assertIsInstance(fermatas[0].start_time, Fraction)
        self.assertIsInstance(fermatas[0].duration, Fraction)
        self.assertEqual(fermatas[0].start_time, Fraction(0))
        self.assertEqual(fermatas[0].duration, Fraction(1))

        # 2. Fermata on a sequence (multiplier 3/2)
        ast = parse_motif("main = [C4:1/4, D4:1/4] | fermata(3/2)")
        struct, _ = compile_program(ast, 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        fermatas = [ev for ev in struct.events if isinstance(ev, FermataEvent)]

        # C4: start 0, dur 1 (untouched because it's not at the end of the sequence)
        # D4: start 1, dur 1 * 3/2 = 3/2
        # Total duration = 1 + 3/2 = 5/2
        self.assertIsInstance(struct.duration, Fraction)
        self.assertEqual(struct.duration, Fraction(5, 2))
        self.assertEqual(len(notes), 2)
        self.assertEqual(notes[0].start_time, Fraction(0))
        self.assertEqual(notes[0].duration, Fraction(1))
        self.assertEqual(notes[1].start_time, Fraction(1))
        self.assertIsInstance(notes[1].duration, Fraction)
        self.assertEqual(notes[1].duration, Fraction(3, 2))
        self.assertEqual(len(fermatas), 1)
        self.assertEqual(fermatas[0].start_time, Fraction(1))
        self.assertEqual(fermatas[0].duration, Fraction(1))

        # 3. Fermata on a superposition with different start times (multiplier 3/2)
        # { C4:1/2, [E4:1/4, G4:1/4] }
        ast = parse_motif("main = { C4:1/2, [E4:1/4, G4:1/4] } | fermata(3/2)")
        struct, _ = compile_program(ast, 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: (e.start_time, e.pitch))
        fermatas = sorted([ev for ev in struct.events if isinstance(ev, FermataEvent)], key=lambda e: e.start_time)

        # Original end time was 2 (beats).
        # C4: starts at 0, original dur 2. Ending at 2. Stretched: T_new = 2 + max_ext.
        # G4: starts at 1, original dur 1. Ending at 2.
        # Extensions:
        # C4 ext = 2 * (3/2 - 1) = 1
        # G4 ext = 1 * (3/2 - 1) = 1/2
        # max_ext = 1. T_new = 2 + 1 = 3.
        # C4 new dur = 3 - 0 = 3
        # G4 new dur = 3 - 1 = 2
        # E4 starts at 0, dur 1. (Ends at 1, not at the end of the passage. Untouched)
        self.assertIsInstance(struct.duration, Fraction)
        self.assertEqual(struct.duration, Fraction(3))
        self.assertEqual(len(notes), 3)

        # E4:
        self.assertEqual(notes[1].pitch, 64) # E4 is middle pitch
        self.assertEqual(notes[1].start_time, Fraction(0))
        self.assertIsInstance(notes[1].duration, Fraction)
        self.assertEqual(notes[1].duration, Fraction(1))

        # C4:
        self.assertEqual(notes[0].pitch, 60) # C4 is lowest pitch
        self.assertEqual(notes[0].start_time, Fraction(0))
        self.assertIsInstance(notes[0].duration, Fraction)
        self.assertEqual(notes[0].duration, Fraction(3))

        # G4:
        self.assertEqual(notes[2].pitch, 67) # G4 is highest pitch
        self.assertEqual(notes[2].start_time, Fraction(1))
        self.assertIsInstance(notes[2].duration, Fraction)
        self.assertEqual(notes[2].duration, Fraction(2))

        # FermataEvents: one at 0 (dur 2) and one at 1 (dur 1)
        self.assertEqual(len(fermatas), 2)
        self.assertEqual(fermatas[0].start_time, Fraction(0))
        self.assertEqual(fermatas[0].duration, Fraction(2))
        self.assertEqual(fermatas[1].start_time, Fraction(1))
        self.assertEqual(fermatas[1].duration, Fraction(1))

        # 4. Fermata on trailing rest
        ast = parse_motif("main = [C4:1/4, ~:1/4] | fermata(2)")
        struct, _ = compile_program(ast, 'main')
        notes = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
        fermatas = [ev for ev in struct.events if isinstance(ev, FermataEvent)]

        # C4: start 0, dur 1. Rest from 1 to 2 (duration 1).
        # Rest stretches by 2 -> new rest duration = 2. Total duration becomes 1 + 2 = 3.
        # C4 note is untouched (duration remains 1).
        self.assertIsInstance(struct.duration, Fraction)
        self.assertEqual(struct.duration, Fraction(3))
        self.assertEqual(len(notes), 1)
        self.assertIsInstance(notes[0].duration, Fraction)
        self.assertEqual(notes[0].duration, Fraction(1))
        self.assertEqual(len(fermatas), 1)
        self.assertEqual(fermatas[0].start_time, Fraction(1))
        self.assertEqual(fermatas[0].duration, Fraction(1))

        # 5. Non-dyadic exact rational multiplier with sustain (no float drift)
        ast = parse_motif("mult = 4/3\nmain = [C4:1/4, D4:1/4] | sustain() | fermata(mult)")
        struct, _ = compile_program(ast, 'main')
        notes = sorted([ev for ev in struct.events if isinstance(ev, NoteEvent)], key=lambda e: e.start_time)
        sustains = [ev for ev in struct.events if isinstance(ev, SustainEvent)]

        self.assertIsInstance(struct.duration, Fraction)
        self.assertEqual(struct.duration, Fraction(7, 3))
        self.assertIsInstance(notes[1].duration, Fraction)
        self.assertEqual(notes[1].duration, Fraction(4, 3))
        self.assertEqual(len(sustains), 1)
        self.assertIsInstance(sustains[0].duration, Fraction)
        self.assertEqual(sustains[0].duration, Fraction(7, 3))

        # 6. Non-positive multiplier is rejected
        with self.assertRaises(MotifCompilerError):
            compile_program(parse_motif("main = C4:1/4 | fermata(0)"), 'main')
        with self.assertRaises(MotifCompilerError):
            compile_program(parse_motif("main = C4:1/4 | fermata(-2)"), 'main')


class TestEach(unittest.TestCase):
    def test_each_chain(self):
        code = """
        chords = [ <C4, E, G>/2, <D4, F#, A> ]
        chords_sus = chords | each(sustain)
        chords_sus_trans = chords_sus | each(transpose, 12)
        chords_trans_sus = chords | each(transpose, 12) | each(sustain)
        """
        ast = parse_motif(code)

        struct_1, _ = compile_program(ast, 'chords_sus_trans')
        struct_2, _ = compile_program(ast, 'chords_trans_sus')

        pitches_1 = [ev.pitch for ev in struct_1.events if isinstance(ev, NoteEvent)]
        pitches_2 = [ev.pitch for ev in struct_2.events if isinstance(ev, NoteEvent)]

        expected = [72, 76, 79, 74, 78, 81]
        self.assertEqual(pitches_1, expected)
        self.assertEqual(pitches_2, expected)

    def test_compiler_error_location(self):
        code = """
        main = [ C4, E4 ] | each(unsupported_function)
        """
        ast = parse_motif(code)
        with self.assertRaises(MotifCompilerError) as ctx:
            compile_program(ast, 'main')
        e = ctx.exception
        self.assertEqual(e.line, 2)
        self.assertEqual(e.column, 29)

    def test_chained_each_templates_staged_expansion(self):
        # Chained templates with repeat unrolling via staged AST expansion
        code = """
        double(x) = x * 2
        double_wrap(x) = double(x)
        foo(ch) = [ ch | arpeggiate(1/8, "asc"), ch | inversion(1) | arpeggiate(1/8, "desc") ]

        a = [ <1, 3, 5> * 2, <1, 3, 6> * 2 ] | each(foo)
        b = [ <1, 3, 5>, <1, 3, 6> ] | each(double) | each(foo)
        c_step = [ <1, 3, 5>, <1, 3, 6> ] | each(double)
        c = c_step | each(foo)
        d = [ <1, 3, 5>, <1, 3, 6> ] | each(double_wrap) | each(foo)
        """
        ast = parse_motif(code)
        struct_a, _ = compile_program(ast, 'a')
        struct_b, _ = compile_program(ast, 'b')
        struct_c, _ = compile_program(ast, 'c')
        struct_d, _ = compile_program(ast, 'd')

        def note_tuples(s):
            return [(e.start_time, e.pitch, e.duration) for e in s.events if isinstance(e, NoteEvent)]

        expected_pitches = (
            [60, 64, 67, 72, 67, 64] * 2 +  # <1,3,5>: (asc, desc) x2
            [60, 64, 69, 72, 69, 64] * 2    # <1,3,6>: (asc, desc) x2
        )
        self.assertEqual([n[1] for n in note_tuples(struct_a)], expected_pitches)
        self.assertEqual(note_tuples(struct_b), note_tuples(struct_a))
        self.assertEqual(note_tuples(struct_c), note_tuples(struct_a))
        self.assertEqual(note_tuples(struct_d), note_tuples(struct_a))
        self.assertEqual(struct_b.duration, struct_a.duration)

    def test_chained_each_builtins_and_templates_mixed(self):
        # Built-in -> template (including AST duration attachment), plus imported template chain
        code = """
        import "standard_chords.mtf" as chords
        with_dur(x, d) = x:d
        double(x) = x * 2

        mixed = [ C4, D4 ] | each(transpose, 2) | each(with_dur, 1/8) | each(double) | each(transpose, 12)
        imported_chain = [ C4, D4 ] | each(chords.major) | each(chords.add_octave)
        """
        ast = parse_motif(code)

        struct_mixed, _ = compile_program(ast, 'mixed')
        notes_mixed = [ev for ev in struct_mixed.events if isinstance(ev, NoteEvent)]
        # C4->D4->D4/8 x2 -> D5/8 x2 (74, 74); D4->E4->E4/8 x2 -> E5/8 x2 (76, 76)
        self.assertEqual([n.pitch for n in notes_mixed], [74, 74, 76, 76])
        self.assertEqual([n.duration for n in notes_mixed], [Fraction(1, 2)] * 4)

        struct_imp, _ = compile_program(ast, 'imported_chain')
        notes_imp = sorted([ev for ev in struct_imp.events if isinstance(ev, NoteEvent)], key=lambda e: (e.start_time, e.pitch))
        self.assertEqual([(n.start_time, n.pitch) for n in notes_imp], [
            (Fraction(0), 60), (Fraction(0), 64), (Fraction(0), 67), (Fraction(0), 72),
            (Fraction(1), 62), (Fraction(1), 66), (Fraction(1), 69), (Fraction(1), 74),
        ])

    def test_each_superposition_repeats_and_octave_isolation(self):
        code = """
        double(x) = x * 2
        foo(ch) = [ ch | arpeggiate(1/8, "asc"), ch | inversion(1) | arpeggiate(1/8, "desc") ]

        sup_a = { <1, 3, 5> * 2, <1, 3, 6> * 2 } | each(foo)
        sup_b = { <1, 3, 5>, <1, 3, 6> } | each(double) | each(foo)
        sup_oct = { C2, D } | each(transpose, 0)
        """
        ast = parse_motif(code)
        struct_a, _ = compile_program(ast, 'sup_a')
        struct_b, _ = compile_program(ast, 'sup_b')

        def note_tuples(s):
            return sorted([(e.start_time, e.pitch, e.duration) for e in s.events if isinstance(e, NoteEvent)])

        self.assertEqual(note_tuples(struct_b), note_tuples(struct_a))
        self.assertEqual(struct_b.duration, Fraction(6))  # 12 eighth notes per branch = 6 beats

        # Superposition branches must not leak octave from C2 into D (stays D4 = 62)
        struct_oct, _ = compile_program(ast, 'sup_oct')
        pitches_oct = sorted(e.pitch for e in struct_oct.events if isinstance(e, NoteEvent))
        self.assertEqual(pitches_oct, [36, 62])

    def test_each_on_template_call_repeated_collection_and_nested_each(self):
        from motif.compiler import SustainEvent

        code = """
        make_prog(x) = [ x, x | transpose(5) ]
        from_tmpl = make_prog(C4) | each(sustain)
        from_rep = [ C4, D4 ] * 2 | each(sustain)
        nested = [ [C4, D4], [E4, F4] ] | each(each, sustain)
        """
        ast = parse_motif(code)

        s_tmpl, _ = compile_program(ast, 'from_tmpl')
        sustains_tmpl = [(e.start_time, e.duration) for e in s_tmpl.events if isinstance(e, SustainEvent)]
        self.assertEqual(sustains_tmpl, [(Fraction(0), Fraction(1)), (Fraction(1), Fraction(1))])

        s_rep, _ = compile_program(ast, 'from_rep')
        sustains_rep = [(e.start_time, e.duration) for e in s_rep.events if isinstance(e, SustainEvent)]
        self.assertEqual(sustains_rep, [
            (Fraction(0), Fraction(1)), (Fraction(1), Fraction(1)),
            (Fraction(2), Fraction(1)), (Fraction(3), Fraction(1)),
        ])

        s_nested, _ = compile_program(ast, 'nested')
        sustains_nested = [(e.start_time, e.duration) for e in s_nested.events if isinstance(e, SustainEvent)]
        self.assertEqual(sustains_nested, [
            (Fraction(0), Fraction(1)), (Fraction(1), Fraction(1)),
            (Fraction(2), Fraction(1)), (Fraction(3), Fraction(1)),
        ])

    def test_each_strict_rejections(self):
        # 1. Inline non-each stage before each()
        with self.assertRaises(MotifCompilerError):
            compile_program(parse_motif("main = [C4, D4] | transpose(2) | each(sustain)"), 'main')

        # 2. Variable with non-each stage before each() (built-in)
        code_var_builtin = """
        inner = [C4, D4] | transpose(2)
        main = inner | each(sustain)
        """
        with self.assertRaises(MotifCompilerError) as ctx:
            compile_program(parse_motif(code_var_builtin), 'main')
        self.assertIn("transpose", str(ctx.exception))

        # 3. Variable with non-each stage before each() (template)
        code_var_tmpl = """
        double(x) = x * 2
        inner = [C4, D4] | transpose(2)
        main = inner | each(double)
        """
        with self.assertRaises(MotifCompilerError) as ctx2:
            compile_program(parse_motif(code_var_tmpl), 'main')
        self.assertIn("transpose", str(ctx2.exception))

        # 4. Non-collection targets (literal note, chord variable, repeated note)
        with self.assertRaises(MotifCompilerError):
            compile_program(parse_motif("main = C4 | each(sustain)"), 'main')

        with self.assertRaises(MotifCompilerError):
            compile_program(parse_motif("c = <C4, E4, G4>\nmain = c | each(sustain)"), 'main')

        with self.assertRaises(MotifCompilerError):
            compile_program(parse_motif("main = C4 * 2 | each(sustain)"), 'main')

        # 5. Template arity mismatch inside each()
        with self.assertRaises(MotifCompilerError) as ctx3:
            compile_program(parse_motif("pair(x, y) = [x, y]\nmain = [C4, D4] | each(pair)"), 'main')
        self.assertIn("missing required argument(s): y", str(ctx3.exception))

    def test_arpeggiate_and_roll_up_down_directions(self):
        code = """
        arp_asc = <C4, E4, G4>/4 | arpeggiate(1/8, "asc")
        arp_up = <C4, E4, G4>/4 | arpeggiate(1/8, "up")
        arp_up_kw = <C4, E4, G4>/4 | arpeggiate(1/8, direction="up")
        arp_desc = <C4, E4, G4>/4 | arpeggiate(1/8, "desc")
        arp_down = <C4, E4, G4>/4 | arpeggiate(1/8, "down")
        arp_down_kw = <C4, E4, G4>/4 | arpeggiate(direction="down")

        roll_asc = <C4, E4, G4>/2 | roll(1/16, "asc")
        roll_up = <C4, E4, G4>/2 | roll(1/16, "up")
        roll_desc = <C4, E4, G4>/2 | roll(1/16, "desc")
        roll_down = <C4, E4, G4>/2 | roll(1/16, direction="down")
        """
        ast = parse_motif(code)

        def note_sig(target):
            st, _ = compile_program(ast, target)
            return [(e.start_time, e.pitch, e.duration) for e in st.events if isinstance(e, NoteEvent)]

        self.assertEqual(note_sig("arp_up"), note_sig("arp_asc"))
        self.assertEqual(note_sig("arp_up_kw"), note_sig("arp_asc"))
        self.assertEqual(note_sig("arp_down"), note_sig("arp_desc"))
        self.assertEqual([n[1] for n in note_sig("arp_down_kw")], [67, 64, 60])

        self.assertEqual(note_sig("roll_up"), note_sig("roll_asc"))
        self.assertEqual(note_sig("roll_down"), note_sig("roll_desc"))

    def test_friendly_ast_error_messages(self):
        # Built-in argument expecting literal should describe AST node in plain English
        with self.assertRaises(MotifCompilerError) as ctx_lit:
            compile_program(parse_motif("main = C4 | transpose([1])"), "main")
        msg_lit = str(ctx_lit.exception)
        self.assertIn("Expected a literal value, but got a sequence", msg_lit)
        self.assertNotIn("SequenceNode", msg_lit)

        # Duration expression receiving a sequence should not dump raw Python class repr
        with self.assertRaises(MotifCompilerError) as ctx_dur:
            compile_program(parse_motif("bad = [1]\nmain = C4:bad"), "main")
        msg_dur = str(ctx_dur.exception)
        self.assertIn("Expected a duration value", msg_dur)
        self.assertIn("a sequence", msg_dur)
        self.assertNotIn("<class", msg_dur)

        # Repeat expression receiving a sequence should not dump raw Python class repr
        with self.assertRaises(MotifCompilerError) as ctx_rep:
            compile_program(parse_motif("bad = [1]\nmain = C4 * bad"), "main")
        msg_rep = str(ctx_rep.exception)
        self.assertIn("Expected an integer repeat count", msg_rep)
        self.assertIn("a sequence", msg_rep)
        self.assertNotIn("<class", msg_rep)


if __name__ == "__main__":
    unittest.main()
