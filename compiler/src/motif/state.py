"""Evaluation state and file metadata application."""

from fractions import Fraction
from typing import Any, Dict, List, Union

from motif.ast import ASTNode
from motif.errors import MotifCompilerError
from motif.ir import MusicalEvent
from motif.theory import PITCH_OFFSETS, SCALES, parse_dynamic_marking, parse_part


class State:
    def __init__(
        self,
        octave: int = 4,
        duration: Fraction = Fraction(1, 1),
        volume: int = 80,
        part: Union[str, int] = 0,
        key: str = "C",
        scale: str = "major",
        bpm: float = 120.0,
    ):
        self.octave = octave
        self.duration = duration  # active duration in BEATS (defaults to 1.0 = Fraction(1,1))
        self.volume = volume
        self.part = part
        self.key = key
        self.scale = scale
        self.bpm = bpm
        self.env: Dict[str, ASTNode] = {}
        self.initial_events: List[MusicalEvent] = []
        self.warnings: List[MotifCompilerError] = []
        self._warning_keys: set = set()
        self.evaluating: set = set()
        self.stdlib_keys: set = set()
        self.template_depth: int = 0
        self.current_dir: str = "."

    def add_warning(self, warning: MotifCompilerError) -> None:
        """Record a non-fatal compiler warning, deduplicated by location and message."""
        key = (warning.filepath, warning.message, warning.line, warning.column)
        if key not in self._warning_keys:
            self._warning_keys.add(key)
            self.warnings.append(warning)

    def copy(self) -> 'State':
        new_state = State(
            octave=self.octave,
            duration=self.duration,
            volume=self.volume,
            part=self.part,
            key=self.key,
            scale=self.scale,
            bpm=self.bpm,
        )
        new_state.env = self.env
        new_state.initial_events = self.initial_events
        new_state.warnings = self.warnings
        new_state._warning_keys = self._warning_keys
        new_state.evaluating = self.evaluating
        new_state.stdlib_keys = self.stdlib_keys
        new_state.template_depth = self.template_depth
        new_state.current_dir = self.current_dir
        return new_state

    def apply_metadata(self, items: Dict[str, Any]):
        if 'key' in items:
            key_name = str(items['key'])
            if key_name not in PITCH_OFFSETS:
                raise ValueError(
                    f"Unrecognized key name: '{key_name}'. "
                    f"Supported keys: {', '.join(sorted(PITCH_OFFSETS.keys()))}"
                )
            self.key = key_name
        if 'scale' in items:
            scale_name = str(items['scale'])
            if scale_name not in SCALES:
                raise ValueError(
                    f"Unrecognized scale name: '{scale_name}'. "
                    f"Supported scales: {', '.join(sorted(SCALES.keys()))}"
                )
            self.scale = scale_name
        if 'octave' in items:
            self.octave = int(items['octave'])
        if 'duration' in items:
            val = items['duration']
            if isinstance(val, Fraction):
                dur = val
            else:
                dur = Fraction(int(val), 1)
            if dur <= 0:
                raise ValueError(f"Metadata 'duration' must be positive, got {val}")
            self.duration = dur * 4  # fraction of a whole note -> beats
        if 'volume' in items:
            self.volume = parse_dynamic_marking(items['volume'])
        if 'part' in items:
            self.part = parse_part(items['part'])
        if 'tempo' in items:
            bpm = float(items['tempo'])
            if bpm <= 0:
                raise ValueError(f"Metadata 'tempo' must be positive, got {bpm}")
            self.bpm = bpm
