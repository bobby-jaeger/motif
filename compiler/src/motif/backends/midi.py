from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import mido
from mido import MetaMessage, MidiFile, MidiTrack, Message

from motif.ir import (
    BaseBackend,
    DynamicEvent,
    KeyChangeEvent,
    MusicalStructure,
    NoteEvent,
    SustainEvent,
    TempoEvent,
)
from motif.theory import GM_INSTRUMENTS, normalize_instrument_name

VALID_MIDI_KEYS = {
    'C', 'G', 'D', 'A', 'E', 'B', 'F#', 'C#', 'F', 'Bb', 'Eb', 'Ab', 'Db', 'Gb', 'Cb',
    'Am', 'Em', 'Bm', 'F#m', 'C#m', 'G#m', 'D#m', 'A#m', 'Dm', 'Gm', 'Cm', 'Fm', 'Bbm', 'Ebm', 'Abm'
}

ENHARMONIC_MAP = {
    'A#': 'Bb', 'D#': 'Eb', 'G#': 'Ab',
    'Dbm': 'C#m', 'Gbm': 'F#m',
}


def to_midi_key(key: str, scale: str) -> str:
    """Helper to convert key and scale names into valid MIDI key signatures."""
    is_minor = any(m in scale.lower() for m in ('minor', 'dorian', 'phrygian', 'locrian'))
    suffix = 'm' if is_minor else ''

    key_formatted = key[0].upper() + key[1:] if len(key) > 1 else key.upper()
    midi_key = key_formatted + suffix

    if midi_key in VALID_MIDI_KEYS:
        return midi_key

    if midi_key in ENHARMONIC_MAP:
        midi_key = ENHARMONIC_MAP[midi_key]

    if midi_key not in VALID_MIDI_KEYS:
        return 'Am' if suffix == 'm' else 'C'

    return midi_key

DRUM_PART_NAMES = ('drums', 'drum', 'percussion')
MELODIC_CHANNELS = [ch for ch in range(16) if ch != 9]


def _resolve_program_number(instrument: Any) -> int:
    if isinstance(instrument, str):
        return GM_INSTRUMENTS.get(normalize_instrument_name(instrument), 0)
    return max(0, min(127, int(instrument)))


@dataclass(frozen=True)
class DynamicCluster:
    """Contiguous active-sound interval within a dynamic sweep used for normalized CC11 curves."""

    start_tick: int
    end_tick: int
    sweep_start: int
    sweep_end: int
    vol_start: int
    vol_end: int
    peak_vol: float

    def cc11_at_tick(self, tick: int) -> int:
        target = self.vol_start + ((tick - self.sweep_start) / (self.sweep_end - self.sweep_start)) * (
            self.vol_end - self.vol_start
        )
        return max(0, min(127, int(round(127.0 * target / self.peak_vol))))


def _find_active_cluster(
    tick: int,
    clusters: List[DynamicCluster],
    cluster_starts: List[int],
    has_overlap: bool,
) -> Optional[DynamicCluster]:
    if not clusters:
        return None
    if has_overlap:
        for cluster in clusters:
            if cluster.start_tick <= tick < cluster.end_tick:
                return cluster
        return None
    idx = bisect_right(cluster_starts, tick) - 1
    if idx >= 0:
        cluster = clusters[idx]
        if cluster.start_tick <= tick < cluster.end_tick:
            return cluster
    return None


def _append_sorted_messages(track: MidiTrack, messages: List[Dict[str, Any]]):
    """Sort messages by (tick, priority) and append delta-timed mido messages to track."""
    def get_priority(m_type: str) -> int:
        if m_type in ('track_name', 'tempo', 'key_signature'):
            return 0
        if m_type == 'note_off':
            return 1
        if m_type == 'sustain_off':
            return 2
        if m_type == 'cc_reset':
            return 3
        if m_type in ('program_change', 'cc_set'):
            return 4
        return 5

    messages.sort(key=lambda m: (m['time'], get_priority(m['type'])))

    current_tick = 0
    for msg in messages:
        delta = msg['time'] - current_tick
        current_tick = msg['time']

        m_type = msg['type']
        if m_type == 'track_name':
            track.append(MetaMessage('track_name', name=msg['name'], time=delta))
        elif m_type == 'tempo':
            track.append(MetaMessage('set_tempo', tempo=msg['tempo'], time=delta))
        elif m_type == 'key_signature':
            track.append(MetaMessage('key_signature', key=msg['key'], time=delta))
        elif m_type == 'program_change':
            track.append(Message('program_change', program=msg['program'], channel=msg['channel'], time=delta))
        elif m_type in ('sustain_off', 'cc_set', 'cc_reset'):
            track.append(Message('control_change', control=msg['control'], value=msg['value'], channel=msg['channel'], time=delta))
        elif m_type == 'note_on':
            track.append(Message('note_on', note=msg['pitch'], velocity=msg['velocity'], channel=msg['channel'], time=delta))
        elif m_type == 'note_off':
            track.append(Message('note_off', note=msg['pitch'], velocity=0, channel=msg['channel'], time=delta))


class MidiBackend(BaseBackend):
    """MidiBackend compiles a resolved MusicalStructure into a Standard MIDI Type 1 file using mido."""
    def __init__(self, default_tempo_bpm: int = 120, PPQ: int = 480):
        if default_tempo_bpm <= 0:
            raise ValueError(f"Default tempo BPM must be positive, got {default_tempo_bpm}")
        self.default_tempo_bpm = default_tempo_bpm
        self.PPQ = PPQ
        self.part_map: Dict[Any, int] = {}
        self.used_melodic_channels: set = set()

    def _get_channel(self, part: Any) -> int:
        if isinstance(part, str) and part.lower() in DRUM_PART_NAMES:
            return 9
        if isinstance(part, int):
            if part < 0 or part > 15:
                raise ValueError(f"MIDI part index {part} out of range (expected 0-15).")
            if part != 9:
                self.used_melodic_channels.add(part)
            return part
        if part not in self.part_map:
            available = next((ch for ch in MELODIC_CHANNELS if ch not in self.used_melodic_channels), None)
            if available is None:
                raise ValueError(
                    "MIDI backend supports at most 15 non-drum parts (channel 9 is reserved for percussion); "
                    f"cannot assign channel for part '{part}'."
                )
            self.part_map[part] = available
            self.used_melodic_channels.add(available)
        return self.part_map[part]

    def compile(self, struct: MusicalStructure, filepath: str, **kwargs):
        self.part_map = {}
        self.used_melodic_channels = set()

        mid = MidiFile(type=1, ticks_per_beat=self.PPQ)
        PPQ = self.PPQ

        # 1. Partition global meta events vs. per-part channel events (preserving first-seen part order)
        meta_messages: List[Dict[str, Any]] = []
        part_events: Dict[Any, List[Any]] = {}

        has_initial_tempo = any(
            isinstance(ev, TempoEvent) and ev.start_time == 0 for ev in struct.events
        )
        if not has_initial_tempo:
            meta_messages.append({
                'time': 0,
                'type': 'tempo',
                'tempo': mido.bpm2tempo(self.default_tempo_bpm),
            })

        for ev in struct.events:
            start_tick = int(ev.start_time * PPQ)
            if isinstance(ev, TempoEvent):
                meta_messages.append({
                    'time': start_tick,
                    'type': 'tempo',
                    'tempo': mido.bpm2tempo(ev.bpm),
                })
            elif isinstance(ev, KeyChangeEvent):
                meta_messages.append({
                    'time': start_tick,
                    'type': 'key_signature',
                    'key': to_midi_key(ev.key, ev.scale),
                })
            elif isinstance(ev, (NoteEvent, SustainEvent, DynamicEvent)):
                part_events.setdefault(ev.part, []).append(ev)

        # Track 0: Global Tempo / Key Signature Meta Track
        meta_track = MidiTrack()
        _append_sorted_messages(meta_track, meta_messages)
        mid.tracks.append(meta_track)

        # Pre-claim explicit integer parts before auto-assigning named string parts
        for part in part_events:
            if isinstance(part, int):
                self._get_channel(part)

        # Track last program set per channel across tracks to avoid redundant program changes
        last_program_per_channel: Dict[int, int] = {}
        cc_step_ticks = max(1, PPQ // 16)

        # 2. Emit one named MidiTrack per distinct part
        for part, events in part_events.items():
            chan = self._get_channel(part)
            track_name = part if isinstance(part, str) else f"Part {part}"
            track_messages: List[Dict[str, Any]] = [{
                'time': 0,
                'type': 'track_name',
                'name': track_name,
            }]

            # Build dynamic sweep intervals and note/sustain spans for per-cluster normalized CC11
            sweeps: List[Tuple[int, int, int, int]] = []
            note_spans: List[Tuple[int, int]] = []
            sustain_spans: List[Tuple[int, int]] = []
            for ev in events:
                ev_start = int(ev.start_time * PPQ)
                if isinstance(ev, DynamicEvent) and ev.duration > 0:
                    s_end = int((ev.start_time + ev.duration) * PPQ)
                    if s_end > ev_start:
                        sweeps.append((ev_start, s_end, ev.volume, ev.end_volume))
                elif isinstance(ev, NoteEvent):
                    note_spans.append((ev_start, int((ev.start_time + ev.duration) * PPQ)))
                elif isinstance(ev, SustainEvent) and ev.duration > 0:
                    sustain_spans.append((ev_start, int((ev.start_time + ev.duration) * PPQ)))
            sweeps.sort(key=lambda s: s[0])
            note_start_ticks = sorted({n[0] for n in note_spans})

            # Partition each dynamic sweep into non-overlapping active sound clusters (respecting
            # polyphonic chords and active sustain pedals). Normalizing CC11 to peak at 127 per
            # cluster preserves natural note velocities (avoiding velocity=127 inflation) and
            # minimizes channel-wide CC11 jump artifacts on releasing note tails.
            clusters: List[DynamicCluster] = []
            for sweep_start, sweep_end, vol_start, vol_end in sweeps:
                sweep_span = sweep_end - sweep_start
                active_spans: List[Tuple[int, int]] = []
                for note_start, note_end in note_spans:
                    if note_end <= sweep_start or note_start >= sweep_end:
                        continue
                    eff_end = note_end
                    for sus_start, sus_end in sustain_spans:
                        if sus_start < note_end < sus_end:
                            eff_end = max(eff_end, sus_end)
                    clipped_start = max(note_start, sweep_start)
                    clipped_end = min(eff_end, sweep_end)
                    if clipped_end > clipped_start:
                        active_spans.append((clipped_start, clipped_end))

                if active_spans:
                    active_spans.sort(key=lambda sp: (sp[0], sp[1]))
                    merged: List[Tuple[int, int]] = [active_spans[0]]
                    for span_start, span_end in active_spans[1:]:
                        prev_start, prev_end = merged[-1]
                        if span_start < prev_end:
                            merged[-1] = (prev_start, max(prev_end, span_end))
                        else:
                            merged.append((span_start, span_end))
                else:
                    merged = [(sweep_start, sweep_end)]

                for cluster_start, cluster_end in merged:
                    start_vol_at_cluster = vol_start + ((cluster_start - sweep_start) / sweep_span) * (
                        vol_end - vol_start
                    )
                    end_vol_at_cluster = vol_start + ((cluster_end - sweep_start) / sweep_span) * (
                        vol_end - vol_start
                    )
                    peak_vol = max(start_vol_at_cluster, end_vol_at_cluster, 1.0)
                    clusters.append(
                        DynamicCluster(
                            start_tick=cluster_start,
                            end_tick=cluster_end,
                            sweep_start=sweep_start,
                            sweep_end=sweep_end,
                            vol_start=vol_start,
                            vol_end=vol_end,
                            peak_vol=peak_vol,
                        )
                    )

            clusters.sort(key=lambda c: c.start_tick)
            cluster_starts = [c.start_tick for c in clusters]
            has_overlap = any(clusters[i].start_tick < clusters[i - 1].end_tick for i in range(1, len(clusters)))

            # Emit smooth per-cluster CC11 expression curves and defer CC11=127 resets to the
            # next non-sweep note onset (avoiding release-tail gain spikes into rests or song end).
            current_cc11 = 127
            for idx, cluster in enumerate(clusters):
                start_cc = cluster.cc11_at_tick(cluster.start_tick)
                if start_cc != current_cc11:
                    track_messages.append({
                        'time': cluster.start_tick,
                        'type': 'cc_set',
                        'control': 11,
                        'value': start_cc,
                        'channel': chan,
                    })
                    current_cc11 = start_cc

                if cluster.vol_end != cluster.vol_start:
                    final_tick = max(cluster.start_tick, cluster.end_tick - 1)
                    t = cluster.start_tick + cc_step_ticks
                    while t < final_tick:
                        val = cluster.cc11_at_tick(t)
                        if val != current_cc11:
                            track_messages.append({
                                'time': t,
                                'type': 'cc_set',
                                'control': 11,
                                'value': val,
                                'channel': chan,
                            })
                            current_cc11 = val
                        t += cc_step_ticks

                    end_cc = cluster.cc11_at_tick(cluster.end_tick)
                    if end_cc != current_cc11:
                        track_messages.append({
                            'time': final_tick,
                            'type': 'cc_set',
                            'control': 11,
                            'value': end_cc,
                            'channel': chan,
                        })
                        current_cc11 = end_cc

                # If the next event on this channel is a non-sweep note, reset CC11 to 127 right
                # at that note's onset (never emitting a trailing reset after the final note).
                if current_cc11 != 127:
                    next_cluster_start = clusters[idx + 1].start_tick if idx + 1 < len(clusters) else None
                    note_idx = bisect_left(note_start_ticks, cluster.end_tick)
                    next_note_tick = note_start_ticks[note_idx] if note_idx < len(note_start_ticks) else None
                    if next_note_tick is not None and (
                        next_cluster_start is None or next_note_tick < next_cluster_start
                    ):
                        track_messages.append({
                            'time': next_note_tick,
                            'type': 'cc_reset',
                            'control': 11,
                            'value': 127,
                            'channel': chan,
                        })
                        current_cc11 = 127

            # Emit NoteEvents and SustainEvents for this part
            for ev in events:
                start_tick = int(ev.start_time * PPQ)

                if isinstance(ev, NoteEvent):
                    end_tick = int((ev.start_time + ev.duration) * PPQ)

                    if ev.instrument is not None:
                        prog = _resolve_program_number(ev.instrument)
                        if last_program_per_channel.get(chan) != prog:
                            track_messages.append({
                                'time': start_tick,
                                'type': 'program_change',
                                'program': prog,
                                'channel': chan,
                            })
                            last_program_per_channel[chan] = prog

                    active_cluster = _find_active_cluster(start_tick, clusters, cluster_starts, has_overlap)
                    if active_cluster is not None:
                        active_cc11 = active_cluster.cc11_at_tick(start_tick)
                        if active_cc11 > 0:
                            velocity = max(1, min(127, int(round(ev.volume * 127 / active_cc11))))
                        else:
                            velocity = max(1, min(127, int(round(active_cluster.peak_vol))))
                    else:
                        velocity = ev.volume

                    track_messages.append({
                        'time': start_tick,
                        'type': 'note_on',
                        'pitch': ev.pitch,
                        'velocity': velocity,
                        'channel': chan,
                    })
                    track_messages.append({
                        'time': end_tick,
                        'type': 'note_off',
                        'pitch': ev.pitch,
                        'channel': chan,
                    })

                elif isinstance(ev, SustainEvent):
                    track_messages.append({
                        'time': start_tick,
                        'type': 'cc_set',
                        'control': 64,
                        'value': 127,
                        'channel': chan,
                    })
                    end_tick = int((ev.start_time + ev.duration) * PPQ)
                    track_messages.append({
                        'time': end_tick,
                        'type': 'sustain_off',
                        'control': 64,
                        'value': 0,
                        'channel': chan,
                    })

            part_track = MidiTrack()
            _append_sorted_messages(part_track, track_messages)
            mid.tracks.append(part_track)

        if hasattr(filepath, "write"):
            mid.save(file=filepath)
        else:
            mid.save(filepath)

def write_midi_file(struct: MusicalStructure, filepath: Any, default_tempo_bpm: int = 120):
    """Write out the MIDI file (or binary file-like stream) utilizing MidiBackend."""
    backend = MidiBackend(default_tempo_bpm=default_tempo_bpm)
    backend.compile(struct, filepath)
