import sys
from motif.ir import (
    BaseBackend,
    DynamicEvent,
    FermataEvent,
    KeyChangeEvent,
    MusicalStructure,
    NoteEvent,
    SustainEvent,
    TempoEvent,
)

def semitone_to_pitch_string(semitones: int) -> str:
    pitch_names = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
    octave = (semitones // 12) - 1
    name = pitch_names[semitones % 12]
    return f"{name}{octave}"

class TextBackend(BaseBackend):
    """TextBackend formats a resolved MusicalStructure into a human-readable text table."""
    def compile(self, struct: MusicalStructure, filepath: str, **kwargs):
        lines = []
        lines.append(f"{'Time (Beats)':<15} {'Part':<15} {'Event Type':<15} {'Details'}")
        lines.append("-" * 85)

        for ev in struct.events:
            t_float = float(ev.start_time)
            t_str = f"{t_float:.3f}"
            if ev.start_time.denominator != 1:
                t_str += f" ({ev.start_time})"

            part_str = str(getattr(ev, 'part', '-'))
            # Format event name cleanly (e.g. NoteEvent -> NOTE, KeyChangeEvent -> KEY)
            event_type = ev.__class__.__name__.replace('Event', '').upper()

            details = ""
            if isinstance(ev, NoteEvent):
                pitch_str = semitone_to_pitch_string(ev.pitch)
                dur_float = float(ev.duration)
                dur_str = f"{dur_float:.3f}"
                if ev.duration.denominator != 1:
                    dur_str += f" ({ev.duration})"
                details = f"pitch={ev.pitch} ({pitch_str}) dur={dur_str} vol={ev.volume}"
                if ev.instrument is not None:
                    details += f" inst={ev.instrument}"
            elif isinstance(ev, TempoEvent):
                details = f"bpm={ev.bpm:.1f}"
            elif isinstance(ev, KeyChangeEvent):
                details = f"key={ev.key} scale={ev.scale}"
            elif isinstance(ev, FermataEvent):
                dur_float = float(ev.duration)
                dur_str = f"{dur_float:.3f}"
                if ev.duration.denominator != 1:
                    dur_str += f" ({ev.duration})"
                details = f"dur={dur_str}"
            elif isinstance(ev, SustainEvent):
                dur_float = float(ev.duration)
                dur_str = f"{dur_float:.3f}"
                if ev.duration.denominator != 1:
                    dur_str += f" ({ev.duration})"
                details = f"dur={dur_str}"
            elif isinstance(ev, DynamicEvent):
                if ev.duration > 0 or ev.end_volume != ev.volume:
                    dur_float = float(ev.duration)
                    dur_str = f"{dur_float:.3f}"
                    if ev.duration.denominator != 1:
                        dur_str += f" ({ev.duration})"
                    details = f"vol={ev.volume}->{ev.end_volume} dur={dur_str}"
                else:
                    details = f"vol={ev.volume}"
            else:
                details = repr(ev)

            lines.append(f"{t_str:<15} {part_str:<15} {event_type:<15} {details}")

        output_text = "\n".join(lines) + "\n"

        if filepath == "-":
            sys.stdout.write(output_text)
        else:
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(output_text)
