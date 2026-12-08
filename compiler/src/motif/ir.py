"""Backend-agnostic Intermediate Representation (IR) and backend interface."""

from fractions import Fraction
from typing import List, Optional, Union


class BaseBackend:
    """Abstract base class for compiler backends."""

    def compile(self, struct: 'MusicalStructure', filepath: str, **kwargs):
        raise NotImplementedError("Backends must implement compile()")


class MusicalEvent:
    def __init__(self, start_time: Fraction):
        self.start_time = start_time


class NoteEvent(MusicalEvent):
    def __init__(
        self,
        start_time: Fraction,
        pitch: int,
        duration: Fraction,
        volume: int = 80,
        part: Union[str, int] = 0,
        instrument: Optional[Union[str, int]] = None,
    ):
        super().__init__(start_time)
        self.pitch = pitch
        self.duration = duration
        self.volume = volume
        self.part = part
        self.instrument = instrument

    def copy(self) -> 'NoteEvent':
        return NoteEvent(
            start_time=self.start_time,
            pitch=self.pitch,
            duration=self.duration,
            volume=self.volume,
            part=self.part,
            instrument=self.instrument,
        )

    def __repr__(self):
        return (
            f"NoteEvent(pitch={self.pitch}, start={self.start_time}, dur={self.duration}, "
            f"part={self.part}, vol={self.volume}, inst={self.instrument})"
        )


class TempoEvent(MusicalEvent):
    def __init__(self, start_time: Fraction, bpm: float = 120.0):
        super().__init__(start_time)
        self.bpm = bpm

    def copy(self) -> 'TempoEvent':
        return TempoEvent(start_time=self.start_time, bpm=self.bpm)

    def __repr__(self):
        return f"TempoEvent(bpm={self.bpm}, start={self.start_time})"


class SustainEvent(MusicalEvent):
    def __init__(self, start_time: Fraction, duration: Fraction, part: Union[str, int] = 0):
        super().__init__(start_time)
        self.duration = duration
        self.part = part

    def copy(self) -> 'SustainEvent':
        return SustainEvent(start_time=self.start_time, duration=self.duration, part=self.part)

    def __repr__(self):
        return f"SustainEvent(start={self.start_time}, dur={self.duration}, part={self.part})"


class DynamicEvent(MusicalEvent):
    def __init__(
        self,
        start_time: Fraction,
        volume: int,
        part: Union[str, int] = 0,
        end_volume: Optional[int] = None,
        duration: Fraction = Fraction(0),
    ):
        super().__init__(start_time)
        self.volume = volume
        self.end_volume = volume if end_volume is None else end_volume
        self.duration = duration
        self.part = part

    def copy(self) -> 'DynamicEvent':
        return DynamicEvent(
            start_time=self.start_time,
            volume=self.volume,
            part=self.part,
            end_volume=self.end_volume,
            duration=self.duration,
        )

    def __repr__(self):
        if self.duration > 0 or self.end_volume != self.volume:
            return (
                f"DynamicEvent(volume={self.volume}->{self.end_volume}, "
                f"start={self.start_time}, dur={self.duration}, part={self.part})"
            )
        return f"DynamicEvent(volume={self.volume}, start={self.start_time}, part={self.part})"


class KeyChangeEvent(MusicalEvent):
    def __init__(self, start_time: Fraction, key: str, scale: str):
        super().__init__(start_time)
        self.key = key
        self.scale = scale

    def copy(self) -> 'KeyChangeEvent':
        return KeyChangeEvent(start_time=self.start_time, key=self.key, scale=self.scale)

    def __repr__(self):
        return f"KeyChangeEvent(key={self.key}, scale={self.scale}, start={self.start_time})"


class FermataEvent(MusicalEvent):
    def __init__(self, start_time: Fraction, duration: Fraction):
        super().__init__(start_time)
        self.duration = duration

    def copy(self) -> 'FermataEvent':
        return FermataEvent(start_time=self.start_time, duration=self.duration)

    def __repr__(self):
        return f"FermataEvent(start={self.start_time}, dur={self.duration})"


class MusicalStructure:
    def __init__(self, events: List[MusicalEvent], duration: Fraction):
        self.events = self._deduplicate_events(events)
        self.duration = duration

    def _deduplicate_events(self, events: List[MusicalEvent]) -> List[MusicalEvent]:
        note_dict = {}
        tempo_dict = {}
        sustain_dict = {}
        dynamic_dict = {}
        key_change_dict = {}
        fermata_dict = {}
        other_events = []

        for ev in events:
            if isinstance(ev, NoteEvent):
                key = (ev.start_time, ev.pitch, ev.part)
                if key in note_dict:
                    existing = note_dict[key]
                    existing.duration = max(existing.duration, ev.duration)
                    existing.volume = max(existing.volume, ev.volume)
                    if existing.instrument is None:
                        existing.instrument = ev.instrument
                else:
                    note_dict[key] = ev.copy()
            elif isinstance(ev, TempoEvent):
                tempo_dict[ev.start_time] = ev.copy()
            elif isinstance(ev, SustainEvent):
                key = (ev.start_time, ev.duration, ev.part)
                if key not in sustain_dict:
                    sustain_dict[key] = ev.copy()
            elif isinstance(ev, DynamicEvent):
                key = (ev.start_time, ev.duration, ev.part)
                dynamic_dict[key] = ev.copy()
            elif isinstance(ev, KeyChangeEvent):
                key = ev.start_time
                key_change_dict[key] = ev.copy()
            elif isinstance(ev, FermataEvent):
                key = (ev.start_time, ev.duration)
                if key not in fermata_dict:
                    fermata_dict[key] = ev.copy()
            else:
                other_events.append(ev.copy())

        merged = (
            list(note_dict.values())
            + list(tempo_dict.values())
            + list(sustain_dict.values())
            + list(dynamic_dict.values())
            + list(key_change_dict.values())
            + list(fermata_dict.values())
            + other_events
        )

        merged.sort(key=self.event_sort_key)
        return merged

    @staticmethod
    def event_sort_key(ev: MusicalEvent):
        if isinstance(ev, (KeyChangeEvent, TempoEvent, FermataEvent, DynamicEvent)):
            pri = 0
        elif isinstance(ev, SustainEvent):
            pri = 1
        elif isinstance(ev, NoteEvent):
            pri = 2
        else:
            pri = 3
        return (ev.start_time, pri)

    def copy(self) -> 'MusicalStructure':
        return MusicalStructure(
            events=[ev.copy() for ev in self.events],
            duration=self.duration,
        )

    def __repr__(self):
        return f"MusicalStructure(duration={self.duration}, events_count={len(self.events)})"
