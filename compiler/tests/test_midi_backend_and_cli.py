"""Unit tests for the Motif MIDI backend, custom BaseBackend implementations, and CLI."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

from _helpers import cli_env

from motif.compiler import compile_program
from motif.parser import parse_motif


class TestBackends(unittest.TestCase):
    def test_mock_backend(self):
        from motif.compiler import BaseBackend, MusicalStructure, NoteEvent, TempoEvent, KeyChangeEvent

        # 1. Define a Mock Text-based Compiler Backend
        class TextBackend(BaseBackend):
            def compile(self, struct: MusicalStructure, filepath: str, **kwargs):
                lines = []
                for ev in struct.events:
                    if isinstance(ev, NoteEvent):
                        lines.append(f"NOTE t={ev.start_time} pitch={ev.pitch} dur={ev.duration} vol={ev.volume}")
                    elif isinstance(ev, TempoEvent):
                        lines.append(f"TEMPO t={ev.start_time} bpm={ev.bpm}")
                    elif isinstance(ev, KeyChangeEvent):
                        lines.append(f"KEY t={ev.start_time} signature={ev.key} {ev.scale}")

                with open(filepath, 'w', encoding='utf-8') as f:
                    f.write("\n".join(lines))

        # 2. Compile structure
        ast = parse_motif("""
        metadata: { tempo: 100, key: "D" }
        main = [1:1/4, 2]
        """)
        struct, _ = compile_program(ast, 'main')

        with tempfile.TemporaryDirectory() as tmpdir:
            out_file = os.path.join(tmpdir, "song.txt")
            backend = TextBackend()
            backend.compile(struct, out_file)

            with open(out_file, 'r', encoding='utf-8') as f:
                content = f.read().splitlines()

            self.assertEqual(len(content), 4) # initial tempo, initial key change, and 2 notes
            self.assertEqual(content[0], "TEMPO t=0 bpm=100.0")
            self.assertEqual(content[1], "KEY t=0 signature=D major")
            self.assertEqual(content[2], "NOTE t=0 pitch=62 dur=1 vol=80")  # degree 1 of D major is D4 (62)
            self.assertEqual(content[3], "NOTE t=1 pitch=64 dur=1 vol=80")  # degree 2 of D major is E4 (64)

    def test_midi_channel_routing_deconfliction(self):
        # Assert that channel 9 is reserved for drums, all 15 melodic channels are assigned uniquely,
        # and exceeding 15 non-drum parts raises a clear ValueError instead of silently wrapping.
        import io
        from motif.backends.midi import MidiBackend, write_midi_file
        backend = MidiBackend()

        # First 15 non-drum parts receive all 15 unique channels excluding channel 9
        channels = [backend._get_channel(f"part_{i}") for i in range(15)]
        self.assertEqual(len(set(channels)), 15)
        self.assertNotIn(9, channels)

        # Drum part still maps cleanly to channel 9 alongside 15 melodic parts
        self.assertEqual(backend._get_channel("drums"), 9)

        # 16th distinct non-drum part raises a clear error
        with self.assertRaises(ValueError) as ctx:
            backend._get_channel("part_15")
        self.assertIn("at most 15 non-drum parts", str(ctx.exception))

        # Verify end-to-end compilation fails cleanly on 16 non-drum parts
        parts_code = ", ".join(f'C4/4 | part("p{i}")' for i in range(16))
        struct_16, _ = compile_program(parse_motif(f"main = {{ {parts_code} }}"), "main")
        with self.assertRaises(ValueError) as ctx_compile:
            write_midi_file(struct_16, io.BytesIO())
        self.assertIn("at most 15 non-drum parts", str(ctx_compile.exception))

        # Verify explicit integer part(0) and named part("melody") do not collide on channel 0
        struct_mix, _ = compile_program(
            parse_motif('main = { C4/4 | part(0), E4/4 | part("melody") }'),
            "main",
        )
        buf_mix = io.BytesIO()
        write_midi_file(struct_mix, buf_mix)
        import mido
        mid_mix = mido.MidiFile(file=io.BytesIO(buf_mix.getvalue()))
        note_channels = {
            (msg.note, msg.channel)
            for t in mid_mix.tracks
            for msg in t
            if msg.type == "note_on" and msg.velocity > 0
        }
        self.assertEqual(note_channels, {(60, 0), (64, 1)})

    def test_midi_backend_bytesio_stream(self):
        import io
        import mido
        from motif.backends.midi import write_midi_file

        ast = parse_motif("main = [C4/4, E4/4, G4/4]")
        struct, _ = compile_program(ast, "main")

        buf = io.BytesIO()
        write_midi_file(struct, buf, default_tempo_bpm=120)
        raw = buf.getvalue()
        self.assertTrue(raw.startswith(b"MThd"))

        mid = mido.MidiFile(file=io.BytesIO(raw))
        note_ons = [msg for track in mid.tracks for msg in track if msg.type == "note_on" and msg.velocity > 0]
        self.assertEqual([msg.note for msg in note_ons], [60, 64, 67])

    def test_midi_dynamic_sweep_cc11_reset_and_velocity_compensation(self):
        import io
        import mido
        from motif.backends.midi import write_midi_file

        def collect_timed_events(track):
            t = 0
            out = []
            for msg in track:
                t += msg.time
                out.append((t, msg))
            return out

        # 1. Multi-note decrescendo followed by normal passage: per-cluster normalized CC11 preserves
        # natural onset velocities (no velocity=127 inflation) and resets cleanly before the next note.
        code1 = 'main = [ [C4/4, D4/4] | decrescendo(100, 30), E4/4 ]'
        struct1, _ = compile_program(parse_motif(code1), 'main')
        buf1 = io.BytesIO()
        write_midi_file(struct1, buf1)
        mid1 = mido.MidiFile(file=io.BytesIO(buf1.getvalue()))

        part_track = mid1.tracks[1]
        timed1 = collect_timed_events(part_track)
        cc11_events = [(t, m.value) for t, m in timed1 if m.type == "control_change" and m.control == 11]
        note_ons = [(t, m.note, m.velocity) for t, m in timed1 if m.type == "note_on" and m.velocity > 0]

        # Notes keep natural onset velocities (100, 65, 80) instead of being slammed to 127
        self.assertEqual(note_ons, [(0, 60, 100), (480, 62, 65), (960, 64, 80)])

        # Cluster 1 (C4: 100->65) ramps CC11 down from 127 to round(127 * 65 / 100) = 83
        c1_cc11 = [(t, v) for t, v in cc11_events if t < 480]
        self.assertGreater(len(c1_cc11), 5)
        self.assertEqual(c1_cc11[-1][1], 83)

        # Cluster 2 (D4: 65->30) starts at CC11=127, ramps down to round(127 * 30 / 65) = 59, then resets at 960
        c2_cc11 = [(t, v) for t, v in cc11_events if 480 <= t < 960]
        self.assertEqual(c2_cc11[0], (480, 127))
        self.assertEqual(c2_cc11[-1][1], 59)
        self.assertEqual(cc11_events[-1], (960, 127))

        # At tick 960, order must be: D4 note_off -> CC11=127 reset -> E4 note_on
        at_960 = [m for t, m in timed1 if t == 960]
        types_960 = [m.type for m in at_960]
        self.assertEqual(types_960, ["note_off", "control_change", "note_on"])
        self.assertEqual(at_960[1].control, 11)
        self.assertEqual(at_960[1].value, 127)

        # 2. Single held whole note crescendo swells smoothly from round(127*40/100)=51 up to 127 at vel=100
        code2 = 'main = C4:1 | crescendo(40, 100)'
        struct2, _ = compile_program(parse_motif(code2), 'main')
        buf2 = io.BytesIO()
        write_midi_file(struct2, buf2)
        mid2 = mido.MidiFile(file=io.BytesIO(buf2.getvalue()))
        timed2 = collect_timed_events(mid2.tracks[1])
        cc11_2 = [(t, m.value) for t, m in timed2 if m.type == "control_change" and m.control == 11]
        note_ons_2 = [(t, m.note, m.velocity) for t, m in timed2 if m.type == "note_on" and m.velocity > 0]
        self.assertEqual(note_ons_2, [(0, 60, 100)])
        self.assertGreater(len(cc11_2), 20)  # Smooth curve across 4-beat held note
        self.assertEqual(cc11_2[0], (0, 51))
        self.assertEqual(cc11_2[-1][1], 127)

        # 3. Single held decrescendo at end of song emits NO trailing CC11=127 blast after note_off
        code3 = 'main = C4:1 | decrescendo(100, 30)'
        struct3, _ = compile_program(parse_motif(code3), 'main')
        buf3 = io.BytesIO()
        write_midi_file(struct3, buf3)
        mid3 = mido.MidiFile(file=io.BytesIO(buf3.getvalue()))
        timed3 = collect_timed_events(mid3.tracks[1])
        cc11_3 = [(t, m.value) for t, m in timed3 if m.type == "control_change" and m.control == 11]
        self.assertEqual(cc11_3[-1][1], 38)  # round(127 * 30 / 100) = 38, no trailing reset to 127
        self.assertLess(cc11_3[-1][0], 1920)

        # 4. Decrescendo followed by a rest defers CC11=127 reset until the next note_on (tick 2400)
        code4 = 'main = [ C4:1 | decrescendo(100, 30), ~/4, D4/4 ]'
        struct4, _ = compile_program(parse_motif(code4), 'main')
        buf4 = io.BytesIO()
        write_midi_file(struct4, buf4)
        mid4 = mido.MidiFile(file=io.BytesIO(buf4.getvalue()))
        timed4 = collect_timed_events(mid4.tracks[1])
        cc11_4 = [(t, m.value) for t, m in timed4 if m.type == "control_change" and m.control == 11]
        self.assertEqual([v for t, v in cc11_4 if t == 1920], [])
        self.assertEqual(cc11_4[-1], (2400, 127))

        # 5. Back-to-back crescendo -> decrescendo avoids redundant blip between sweeps, then resets before E4
        code5 = 'main = [ [C4/4] | crescendo(40, 100), [D4/4] | decrescendo(100, 30), E4/4 ]'
        struct5, _ = compile_program(parse_motif(code5), 'main')
        buf5 = io.BytesIO()
        write_midi_file(struct5, buf5)
        mid5 = mido.MidiFile(file=io.BytesIO(buf5.getvalue()))
        timed5 = collect_timed_events(mid5.tracks[1])
        cc11_at_480 = [m.value for t, m in timed5 if t == 480 and m.type == "control_change" and m.control == 11]
        cc11_at_960 = [m.value for t, m in timed5 if t == 960 and m.type == "control_change" and m.control == 11]
        self.assertEqual(cc11_at_480, [])  # Already at 127 at end of crescendo
        self.assertEqual(cc11_at_960, [127])

        # 6. Sustained chords under decrescendo lift CC64=0 before CC11=127 reset and stay isolated per chord
        code6 = 'main = [ [ <C4, E4, G4>/2, <D4, F#4, A4>/2 ] | each(sustain) | decrescendo(80, 64), <E4, G4, B4>/2 ]'
        struct6, _ = compile_program(parse_motif(code6), 'main')
        buf6 = io.BytesIO()
        write_midi_file(struct6, buf6)
        mid6 = mido.MidiFile(file=io.BytesIO(buf6.getvalue()))
        timed6 = collect_timed_events(mid6.tracks[1])
        at_1920_cc = [(m.control, m.value) for t, m in timed6 if t == 1920 and m.type == "control_change"]
        self.assertEqual(at_1920_cc, [(64, 0), (11, 127)])
        # Second chord starts at tick 960 with onset volume 72 (not merged into first chord's peak 80)
        note_ons_6 = [(t, m.velocity) for t, m in timed6 if m.type == "note_on" and m.velocity > 0]
        self.assertEqual(note_ons_6[0], (0, 80))
        self.assertEqual(note_ons_6[3], (960, 72))

    def test_midi_multitrack_output(self):
        import io
        import mido
        from motif.backends.midi import write_midi_file

        code = """
        metadata: { tempo: 110, key: "G", scale: "major" }
        import std.drums
        mel = [G4/4, B4/4] | part("melody") | instrument("violin")
        bas = [G2/2] | part("bass") | instrument("cello")
        drm = [drums.kick/4, drums.snare/4] | drums("powerkit")
        main = { mel, bas, drm }
        """
        struct, _ = compile_program(parse_motif(code), 'main')
        buf = io.BytesIO()
        write_midi_file(struct, buf)
        mid = mido.MidiFile(file=io.BytesIO(buf.getvalue()))

        # SMF Type 1 with Track 0 (meta) + 3 part tracks
        self.assertEqual(mid.type, 1)
        self.assertEqual(len(mid.tracks), 4)

        # Track 0 contains tempo & key signature meta messages and no channel notes
        meta_types = [m.type for m in mid.tracks[0]]
        self.assertIn("set_tempo", meta_types)
        self.assertIn("key_signature", meta_types)
        self.assertFalse(any(m.type == "note_on" for m in mid.tracks[0]))

        # Part tracks are named and isolated by part/channel
        track_info = {}
        for trk in mid.tracks[1:]:
            t_name = next(m.name for m in trk if m.type == "track_name")
            notes = [(m.note, m.channel) for m in trk if m.type == "note_on" and m.velocity > 0]
            progs = [(m.program, m.channel) for m in trk if m.type == "program_change"]
            track_info[t_name] = (notes, progs)

        self.assertEqual(set(track_info.keys()), {"melody", "bass", "drums"})
        self.assertEqual(track_info["melody"], ([(67, 0), (71, 0)], [(40, 0)]))
        self.assertEqual(track_info["bass"], ([(43, 1)], [(42, 1)]))
        self.assertEqual(track_info["drums"], ([(35, 9), (38, 9)], [(16, 9)]))


class TestCLI(unittest.TestCase):
    def test_cli_options(self):
        python_exe = sys.executable
        env = cli_env()
        cli_cmd = [python_exe, "-m", "motif"]

        # 1. Test version flag (-V / --version)
        res = subprocess.run([*cli_cmd, "-V"], capture_output=True, text=True, env=env)
        self.assertEqual(res.returncode, 0)
        self.assertIn("Motif Compiler v0.8.0", res.stdout if res.stdout else res.stderr)

        # Create a temp motif file to run test compilations
        with tempfile.TemporaryDirectory() as tmpdir:
            temp_mtf = os.path.join(tmpdir, "test.mtf")
            with open(temp_mtf, "w", encoding="utf-8") as f:
                f.write("main = [C4:1/4, D4:1/4]")

            # 2. Test check flag (-c / --check)
            res = subprocess.run([*cli_cmd, temp_mtf, "-c", "-v"], capture_output=True, text=True, env=env)
            self.assertEqual(res.returncode, 0)
            self.assertIn("Check successful", res.stdout if res.stdout else res.stderr)

            # 3. Test dump-ast flag (--dump-ast)
            res = subprocess.run([*cli_cmd, temp_mtf, "--dump-ast"], capture_output=True, text=True, env=env)
            self.assertEqual(res.returncode, 0)
            ast_dict = json.loads(res.stdout)
            self.assertEqual(ast_dict["type"], "ProgramNode")

            # 4. Test output format text (-f text) and output to stdout (-)
            res = subprocess.run([*cli_cmd, temp_mtf, "-f", "text", "-o", "-"], capture_output=True, text=True, env=env)
            self.assertEqual(res.returncode, 0)
            events = res.stdout.splitlines()
            self.assertEqual(len(events), 4)
            self.assertIn("NOTE", events[2])
            self.assertIn("NOTE", events[3])

            # 5. Test output format text write to file
            temp_txt = os.path.join(tmpdir, "out.txt")
            res = subprocess.run([*cli_cmd, temp_mtf, "-f", "text", "-o", temp_txt], capture_output=True, text=True, env=env)
            self.assertEqual(res.returncode, 0)
            with open(temp_txt, "r", encoding="utf-8") as f:
                content = f.read().splitlines()
            self.assertEqual(len(content), 4)
            self.assertIn("NOTE", content[2])

            # 6. Test --check --json (success)
            res = subprocess.run([*cli_cmd, temp_mtf, "-c", "--json"], capture_output=True, text=True, env=env)
            self.assertEqual(res.returncode, 0)
            diags = json.loads(res.stdout)
            self.assertEqual(diags, [])

            # 7. Test --check --json (failure)
            with open(temp_mtf, "w", encoding="utf-8") as f:
                f.write("main = undefined_var")
            res = subprocess.run([*cli_cmd, temp_mtf, "-c", "--json"], capture_output=True, text=True, env=env)
            self.assertEqual(res.returncode, 1)
            diags = json.loads(res.stdout)
            self.assertEqual(len(diags), 1)
            self.assertEqual(diags[0]["severity"], "error")
            self.assertIn("undefined_var", diags[0]["message"])

            # 8. Test --analyze
            with open(temp_mtf, "w", encoding="utf-8") as f:
                f.write("import \"std.mtf\" as std\nt(x) = x\nmain = C4")
            res = subprocess.run([*cli_cmd, temp_mtf, "--analyze"], capture_output=True, text=True, env=env)
            self.assertEqual(res.returncode, 0)
            analysis = json.loads(res.stdout)
            self.assertEqual(len(analysis["imports"]), 1)
            self.assertEqual(analysis["imports"][0]["alias"], "std")
            self.assertEqual(len(analysis["definitions"]), 2)
            self.assertEqual(analysis["definitions"][0]["name"], "t")
            self.assertEqual(analysis["definitions"][0]["type"], "template")
            self.assertEqual(analysis["definitions"][1]["name"], "main")
            self.assertEqual(analysis["definitions"][1]["type"], "variable")

            # 9. Test MIDI output format to stdout (-)
            with open(temp_mtf, "w", encoding="utf-8") as f:
                f.write("main = [C4:1/4, D4:1/4]")
            res = subprocess.run([*cli_cmd, temp_mtf, "-f", "midi", "-o", "-"], capture_output=True, env=env)
            self.assertEqual(res.returncode, 0)
            self.assertTrue(res.stdout.startswith(b"MThd"))

    def test_linter_unused_variables_warning_length(self):
        # Unused variable linter check should produce warnings with exact name lengths
        python_exe = sys.executable
        env = cli_env()

        with tempfile.TemporaryDirectory() as tmpdir:
            temp_mtf = os.path.join(tmpdir, "test.mtf")
            with open(temp_mtf, "w", encoding="utf-8") as f:
                f.write("unused_var = C4\nmain = G3\n")

            res = subprocess.run([python_exe, "-m", "motif", temp_mtf, "-c", "--json"], capture_output=True, text=True, env=env)
            self.assertEqual(res.returncode, 1) # warning output still returns 1 since warnings exist
            diags = json.loads(res.stdout)

            # Find the unused warning diagnostic
            unused_diag = next((d for d in diags if "never used" in d["message"]), None)
            self.assertIsNotNone(unused_diag)
            self.assertEqual(unused_diag["severity"], "warning")
            self.assertEqual(unused_diag["length"], len("unused_var"))

    def test_cli_stdin_mode_and_midi_stdout_streaming(self):
        import io
        import mido

        python_exe = sys.executable
        env = cli_env()

        with tempfile.TemporaryDirectory() as tmpdir:
            helper_mtf = os.path.join(tmpdir, "helper.mtf")
            with open(helper_mtf, "w", encoding="utf-8") as f:
                f.write("motif_a = [C4/4, G4/4]\n")

            # Disk file has different (invalid) content than what we pipe via '-'
            song_mtf = os.path.join(tmpdir, "song.mtf")
            with open(song_mtf, "w", encoding="utf-8") as f:
                f.write("main = nonexistent_disk_var\n")

            live_code = '// UTF-8 comment: café ♪\nimport "helper.mtf" as h\nmelody = h.motif_a\nmain = melody\n'

            # 1. '-' + --filepath -c --json succeeds using live buffer + relative import
            res_check = subprocess.run(
                [python_exe, "-m", "motif", "-", "--filepath", song_mtf, "-c", "--json"],
                input=live_code.encode("utf-8"),
                capture_output=True,
                env=env,
            )
            self.assertEqual(res_check.returncode, 0, res_check.stderr.decode("utf-8", errors="replace"))
            self.assertEqual(json.loads(res_check.stdout.decode("utf-8")), [])

            # 2. '-' + --filepath -c --json reports logical filepath on errors
            res_err = subprocess.run(
                [python_exe, "-m", "motif", "-", "--filepath", song_mtf, "-c", "--json"],
                input=b"main = missing_live_var\n",
                capture_output=True,
                env=env,
            )
            self.assertEqual(res_err.returncode, 1)
            diags = json.loads(res_err.stdout.decode("utf-8"))
            self.assertEqual(len(diags), 1)
            self.assertEqual(diags[0]["filepath"], song_mtf)
            self.assertIn("missing_live_var", diags[0]["message"])

            # 3. '-' + --filepath --analyze returns live definitions and imports
            res_analyze = subprocess.run(
                [python_exe, "-m", "motif", "-", "--filepath", song_mtf, "--analyze"],
                input=live_code.encode("utf-8"),
                capture_output=True,
                env=env,
            )
            self.assertEqual(res_analyze.returncode, 0)
            analysis = json.loads(res_analyze.stdout.decode("utf-8"))
            def_names = [d["name"] for d in analysis["definitions"]]
            self.assertEqual(def_names, ["melody", "main"])
            self.assertEqual(analysis["imports"][0]["module_path"], "helper.mtf")

            # 4. '-' + --filepath -f midi -o - streams valid MIDI bytes directly from memory
            res_midi = subprocess.run(
                [python_exe, "-m", "motif", "-", "--filepath", song_mtf, "-f", "midi", "-o", "-"],
                input=live_code.encode("utf-8"),
                capture_output=True,
                env=env,
            )
            self.assertEqual(res_midi.returncode, 0, res_midi.stderr.decode("utf-8", errors="replace"))
            self.assertTrue(res_midi.stdout.startswith(b"MThd"))
            mid = mido.MidiFile(file=io.BytesIO(res_midi.stdout))
            note_ons = [msg for track in mid.tracks for msg in track if msg.type == "note_on" and msg.velocity > 0]
            self.assertEqual([msg.note for msg in note_ons], [60, 67])

            # 5. '-' without --filepath compiles untitled buffer to stdout
            res_dash = subprocess.run(
                [python_exe, "-m", "motif", "-", "-f", "midi", "-o", "-"],
                input=b"main = D4/4\n",
                capture_output=True,
                env=env,
            )
            self.assertEqual(res_dash.returncode, 0)
            self.assertTrue(res_dash.stdout.startswith(b"MThd"))

            # 6. '-' without -o or --filepath fails cleanly when compiling to file
            res_no_out = subprocess.run(
                [python_exe, "-m", "motif", "-"],
                input=b"main = C4\n",
                capture_output=True,
                env=env,
            )
            self.assertEqual(res_no_out.returncode, 1)
            self.assertIn("--output", res_no_out.stderr.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
