"""Unit tests for the human-readable TextBackend and CLI text output."""

import contextlib
from fractions import Fraction
import io
import os
import tempfile
import unittest

from _helpers import run_cli

from motif.backends.text import TextBackend, semitone_to_pitch_string
from motif.ir import (
    DynamicEvent,
    FermataEvent,
    KeyChangeEvent,
    MusicalEvent,
    MusicalStructure,
    NoteEvent,
    SustainEvent,
    TempoEvent,
)


class _CustomEvent(MusicalEvent):
    def copy(self) -> "_CustomEvent":
        return _CustomEvent(start_time=self.start_time)

    def __repr__(self) -> str:
        return f"_CustomEvent(start={self.start_time})"


class TestTextBackend(unittest.TestCase):
    def test_semitone_to_pitch_string_boundaries(self):
        expected = {
            0: "C-1",
            12: "C0",
            60: "C4",
            61: "C#4",
            69: "A4",
            127: "G9",
        }
        for semitone, pitch_label in expected.items():
            with self.subTest(semitone=semitone):
                self.assertEqual(semitone_to_pitch_string(semitone), pitch_label)

    def test_all_event_types_and_fractional_formatting(self):
        struct = MusicalStructure(
            events=[
                TempoEvent(start_time=Fraction(0), bpm=132.5),
                KeyChangeEvent(start_time=Fraction(1), key="F#", scale="minor"),
                SustainEvent(start_time=Fraction(0), duration=Fraction(2), part="piano"),
                DynamicEvent(start_time=Fraction(0), volume=80, part="piano"),
                DynamicEvent(
                    start_time=Fraction(1),
                    volume=40,
                    end_volume=112,
                    duration=Fraction(3, 2),
                    part=1,
                ),
                NoteEvent(
                    start_time=Fraction(0),
                    pitch=60,
                    duration=Fraction(1),
                    volume=90,
                    part="piano",
                    instrument="violin",
                ),
                NoteEvent(
                    start_time=Fraction(1, 3),
                    pitch=61,
                    duration=Fraction(2, 3),
                    volume=75,
                    part=1,
                    instrument=None,
                ),
                FermataEvent(start_time=Fraction(2), duration=Fraction(1, 2)),
                _CustomEvent(start_time=Fraction(3)),
            ],
            duration=Fraction(4),
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = os.path.join(tmpdir, "out.txt")
            TextBackend().compile(struct, out_path)
            with open(out_path, "r", encoding="utf-8") as f:
                output = f.read()

        self.assertTrue(output.endswith("\n"))
        lines = output.splitlines()
        self.assertIn("Time (Beats)", lines[0])
        self.assertIn("Event Type", lines[0])
        self.assertEqual(lines[1], "-" * 85)

        body = "\n".join(lines[2:])
        self.assertIn("TEMPO", body)
        self.assertIn("bpm=132.5", body)
        self.assertIn("KEYCHANGE", body)
        self.assertIn("key=F# scale=minor", body)
        self.assertIn("SUSTAIN", body)
        self.assertIn("dur=2.000", body)
        self.assertIn("vol=80", body)
        self.assertIn("vol=40->112 dur=1.500 (3/2)", body)
        self.assertIn("pitch=60 (C4) dur=1.000 vol=90 inst=violin", body)
        self.assertIn("0.333 (1/3)", body)
        self.assertIn("pitch=61 (C#4) dur=0.667 (2/3) vol=75", body)
        self.assertNotIn("inst=None", body)
        self.assertIn("FERMATA", body)
        self.assertIn("dur=0.500 (1/2)", body)
        self.assertIn("_CUSTOM", body)
        self.assertIn("_CustomEvent(start=3)", body)

    def test_stdout_dash_and_cli_text_output(self):
        struct = MusicalStructure(
            events=[
                TempoEvent(start_time=Fraction(0), bpm=120.0),
                NoteEvent(start_time=Fraction(0), pitch=69, duration=Fraction(1), volume=80),
            ],
            duration=Fraction(1),
        )
        stdout_buf = io.StringIO()
        with contextlib.redirect_stdout(stdout_buf):
            TextBackend().compile(struct, "-")
        text_out = stdout_buf.getvalue()
        self.assertIn("bpm=120.0", text_out)
        self.assertIn("pitch=69 (A4)", text_out)

        res = run_cli(
            ["-", "-f", "text", "-o", "-"],
            input_data='metadata: { tempo: 100 }\nmain = [C4/4, E4/8] | instrument("flute")\n',
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("bpm=100.0", res.stdout)
        self.assertIn("pitch=60 (C4)", res.stdout)
        self.assertIn("pitch=64 (E4)", res.stdout)
        self.assertIn("inst=flute", res.stdout)


if __name__ == "__main__":
    unittest.main()
