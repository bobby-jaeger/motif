"""Motif language parser, semantic compiler, and backend framework."""

__version__ = "0.8.0"

from motif.compiler import check_program, compile_program
from motif.errors import MotifCompilerError
from motif.importer import load_program
from motif.ir import (
    BaseBackend,
    DynamicEvent,
    FermataEvent,
    KeyChangeEvent,
    MusicalEvent,
    MusicalStructure,
    NoteEvent,
    SustainEvent,
    TempoEvent,
)
from motif.parser import parse_motif
from motif.state import State

__all__ = [
    "__version__",
    "BaseBackend",
    "DynamicEvent",
    "FermataEvent",
    "KeyChangeEvent",
    "MotifCompilerError",
    "MusicalEvent",
    "MusicalStructure",
    "NoteEvent",
    "State",
    "SustainEvent",
    "TempoEvent",
    "check_program",
    "compile_program",
    "load_program",
    "parse_motif",
]
