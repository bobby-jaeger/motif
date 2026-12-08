"""Built-in pipeline transformations operating on MusicalStructures."""

from fractions import Fraction
from typing import Any, Callable, Dict, List, Optional, Tuple

from motif.ast import ArgNode, LiteralNode, VariableRefNode
from motif.errors import MotifCompilerError, describe_ast_node
from motif.expressions import evaluate_duration
from motif.ir import (
    DynamicEvent,
    FermataEvent,
    KeyChangeEvent,
    MusicalStructure,
    NoteEvent,
    SustainEvent,
    TempoEvent,
)
from motif.state import State
from motif.theory import (
    GM_INSTRUMENTS,
    PITCH_OFFSETS,
    SCALES,
    normalize_instrument_name,
    parse_dynamic_marking,
    parse_part,
)

VariableEvaluator = Callable[[str, State], Tuple[MusicalStructure, State]]


def coerce_arg_to_val(
    arg: ArgNode,
    state: State,
    variable_evaluator: Optional[VariableEvaluator] = None,
) -> Any:
    """Coerce function arguments (which are expressions) into Python literal values."""
    node = arg.value
    seen: set = set()
    while isinstance(node, VariableRefNode):
        name = node.name
        if name in state.evaluating or name in seen:
            raise ValueError(f"Circular reference detected for variable: {name}")
        if name not in state.env:
            raise NameError(f"Variable '{name}' is not defined.")
        seen.add(name)
        node = state.env[name]
    if isinstance(node, LiteralNode):
        return node.value
    raise ValueError(f"Expected a literal value, but got {describe_ast_node(node)}.")


def _split_pos_and_kw_args(
    func_name: str,
    args: List[ArgNode],
    allowed_params: Tuple[str, ...],
) -> Tuple[List[ArgNode], Dict[str, ArgNode]]:
    """Split call args into (positional, keyword) enforcing positional-before-keyword and valid names."""
    pos_args: List[ArgNode] = []
    kw_args: Dict[str, ArgNode] = {}
    allowed_set = set(allowed_params)
    seen_keyword = False

    for arg in args:
        if arg.name is None:
            if seen_keyword:
                raise ValueError(f"Positional argument cannot follow keyword argument in call to '{func_name}()'.")
            pos_args.append(arg)
        else:
            seen_keyword = True
            if arg.name not in allowed_set:
                raise ValueError(
                    f"{func_name}() got an unexpected keyword argument '{arg.name}'. "
                    f"Expected: {', '.join(allowed_params)}"
                )
            if arg.name in kw_args:
                raise ValueError(f"{func_name}() got multiple values for argument '{arg.name}'.")
            kw_args[arg.name] = arg

    return pos_args, kw_args


def bind_builtin_args(
    func_name: str,
    args: List[ArgNode],
    param_names: Tuple[str, ...],
    required_count: int,
) -> Dict[str, Optional[ArgNode]]:
    """Bind positional and keyword arguments for standard built-in pipeline functions."""
    pos_args, kw_args = _split_pos_and_kw_args(func_name, args, param_names)

    if len(pos_args) > len(param_names):
        raise ValueError(
            f"{func_name}() accepts at most {len(param_names)} argument(s), got {len(pos_args)} positional."
        )

    bound: Dict[str, Optional[ArgNode]] = {p: None for p in param_names}
    for i, pos_arg in enumerate(pos_args):
        bound[param_names[i]] = pos_arg

    for kw_name, kw_arg in kw_args.items():
        if bound[kw_name] is not None:
            raise ValueError(f"{func_name}() got multiple values for argument '{kw_name}'.")
        bound[kw_name] = kw_arg

    missing = [p for p in param_names[:required_count] if bound[p] is None]
    if missing:
        raise ValueError(f"{func_name}() missing required argument(s): {', '.join(missing)}.")

    return bound


def _bind_sweep_args(func_name: str, args: List[ArgNode]) -> Tuple[Optional[ArgNode], ArgNode]:
    """Bind ([start,] end) positional and keyword arguments for dynamic and tempo sweeps."""
    pos_args, kw_args = _split_pos_and_kw_args(func_name, args, ('start', 'end'))

    if len(pos_args) > 2:
        raise ValueError(f"{func_name}() expects 1 or 2 arguments, got {len(pos_args)} positional.")

    start_arg: Optional[ArgNode] = None
    end_arg: Optional[ArgNode] = None

    if len(pos_args) == 2:
        if kw_args:
            dup = next(iter(kw_args))
            raise ValueError(f"{func_name}() got multiple values for argument '{dup}'.")
        start_arg, end_arg = pos_args[0], pos_args[1]
    elif len(pos_args) == 1:
        if 'end' in kw_args:
            if 'start' in kw_args:
                raise ValueError(f"{func_name}() got multiple values for argument 'start'.")
            start_arg = pos_args[0]
            end_arg = kw_args['end']
        elif 'start' in kw_args:
            raise ValueError(f"{func_name}() got multiple values for argument 'start'.")
        else:
            end_arg = pos_args[0]
    else:
        start_arg = kw_args.get('start')
        end_arg = kw_args.get('end')

    if end_arg is None:
        raise ValueError(f"{func_name}() missing required argument: 'end'.")

    return start_arg, end_arg


def _bind_arpeggiate_args(args: List[ArgNode]) -> Tuple[Optional[ArgNode], Optional[ArgNode]]:
    """Bind ([step][, direction]) positional and keyword arguments for arpeggiate()."""
    pos_args, kw_args = _split_pos_and_kw_args('arpeggiate', args, ('step', 'direction'))

    if len(pos_args) > 2:
        raise ValueError(f"arpeggiate() accepts at most 2 arguments, got {len(pos_args)} positional.")

    step_arg: Optional[ArgNode] = None
    dir_arg: Optional[ArgNode] = None

    if len(pos_args) == 2:
        if kw_args:
            dup = next(iter(kw_args))
            raise ValueError(f"arpeggiate() got multiple values for argument '{dup}'.")
        step_arg, dir_arg = pos_args[0], pos_args[1]
    elif len(pos_args) == 1:
        val = pos_args[0].value
        is_str_lit = isinstance(val, LiteralNode) and isinstance(val.value, str)
        if 'direction' in kw_args:
            if 'step' in kw_args:
                raise ValueError("arpeggiate() got multiple values for argument 'step'.")
            step_arg = pos_args[0]
            dir_arg = kw_args['direction']
        elif 'step' in kw_args:
            raise ValueError("arpeggiate() got multiple values for argument 'step'.")
        elif is_str_lit:
            dir_arg = pos_args[0]
        else:
            step_arg = pos_args[0]
    else:
        step_arg = kw_args.get('step')
        dir_arg = kw_args.get('direction')

    return step_arg, dir_arg


def _builtin_transpose(
    name: str,
    args: List[ArgNode],
    struct: MusicalStructure,
    state: State,
    variable_evaluator: Optional[VariableEvaluator],
) -> MusicalStructure:
    bound = bind_builtin_args(name, args, ('steps',), 1)
    steps = int(coerce_arg_to_val(bound['steps'], state, variable_evaluator))
    for ev in struct.events:
        if isinstance(ev, NoteEvent):
            ev.pitch = max(0, min(127, ev.pitch + steps))
    return struct


def _builtin_volume(
    name: str,
    args: List[ArgNode],
    struct: MusicalStructure,
    state: State,
    variable_evaluator: Optional[VariableEvaluator],
) -> MusicalStructure:
    bound = bind_builtin_args(name, args, ('value',), 1)
    raw_val = coerce_arg_to_val(bound['value'], state, variable_evaluator)
    vol = parse_dynamic_marking(raw_val)
    for ev in struct.events:
        if isinstance(ev, NoteEvent):
            ev.volume = max(0, min(127, vol))
    return struct


def _builtin_part(
    name: str,
    args: List[ArgNode],
    struct: MusicalStructure,
    state: State,
    variable_evaluator: Optional[VariableEvaluator],
) -> MusicalStructure:
    bound = bind_builtin_args(name, args, ('name',), 1)
    raw_val = coerce_arg_to_val(bound['name'], state, variable_evaluator)
    part_val = parse_part(raw_val)
    for ev in struct.events:
        if isinstance(ev, NoteEvent):
            ev.part = part_val
        elif isinstance(ev, SustainEvent):
            ev.part = part_val
        elif isinstance(ev, DynamicEvent):
            ev.part = part_val
    return struct


def _warn_if_unknown_instrument(
    raw_val: Any,
    arg_node: ArgNode,
    state: State,
    *,
    is_drums: bool = False,
) -> None:
    """Record a compiler warning when a string instrument or drum kit name is not in GM_INSTRUMENTS."""
    if not isinstance(raw_val, str) or normalize_instrument_name(raw_val) in GM_INSTRUMENTS:
        return
    val_node = arg_node.value
    length: Optional[int] = None
    if isinstance(val_node, LiteralNode) and isinstance(val_node.value, str):
        length = len(raw_val) + 2
    elif isinstance(val_node, VariableRefNode):
        length = len(val_node.name)

    if is_drums:
        msg = f"Unknown drum kit '{raw_val}'; falling back to Standard Kit (program 0)."
    else:
        msg = f"Unknown instrument '{raw_val}'; falling back to Acoustic Grand Piano (program 0)."

    state.add_warning(
        MotifCompilerError(
            msg,
            line=getattr(val_node, 'line', None),
            column=getattr(val_node, 'column', None),
            filepath=getattr(val_node, 'filepath', None),
            length=length,
            severity="warning",
        )
    )


def _builtin_instrument(
    name: str,
    args: List[ArgNode],
    struct: MusicalStructure,
    state: State,
    variable_evaluator: Optional[VariableEvaluator],
) -> MusicalStructure:
    bound = bind_builtin_args(name, args, ('name',), 1)
    arg_node = bound['name']
    raw_val = coerce_arg_to_val(arg_node, state, variable_evaluator)
    _warn_if_unknown_instrument(raw_val, arg_node, state, is_drums=False)
    for ev in struct.events:
        if isinstance(ev, NoteEvent):
            ev.instrument = raw_val
    return struct


def _builtin_drums(
    name: str,
    args: List[ArgNode],
    struct: MusicalStructure,
    state: State,
    variable_evaluator: Optional[VariableEvaluator],
) -> MusicalStructure:
    bound = bind_builtin_args(name, args, ('kit',), 0)
    kit_arg = bound['kit']
    kit_val = coerce_arg_to_val(kit_arg, state, variable_evaluator) if kit_arg is not None else None
    if kit_arg is not None:
        _warn_if_unknown_instrument(kit_val, kit_arg, state, is_drums=True)
    for ev in struct.events:
        if isinstance(ev, NoteEvent):
            ev.part = "drums"
            if kit_val is not None:
                ev.instrument = kit_val
        elif isinstance(ev, SustainEvent):
            ev.part = "drums"
        elif isinstance(ev, DynamicEvent):
            ev.part = "drums"
    return struct


def _builtin_sustain(
    name: str,
    args: List[ArgNode],
    struct: MusicalStructure,
    state: State,
    variable_evaluator: Optional[VariableEvaluator],
) -> MusicalStructure:
    bound = bind_builtin_args(name, args, ('enabled',), 0)
    enabled = True
    if bound['enabled'] is not None:
        raw_val = coerce_arg_to_val(bound['enabled'], state, variable_evaluator)
        if isinstance(raw_val, (bool, int)):
            enabled = bool(raw_val)
        else:
            raise ValueError(f"sustain() 'enabled' argument must be 0 or 1, got {raw_val!r}")
    if enabled:
        parts = set()
        for ev in struct.events:
            if isinstance(ev, NoteEvent):
                parts.add(ev.part)
        if not parts:
            parts.add(state.part)
        sustain_events = [
            SustainEvent(start_time=Fraction(0), duration=struct.duration, part=part_val)
            for part_val in parts
        ]
        struct.events = sustain_events + struct.events
    return struct


def _builtin_dynamic_sweep(
    name: str,
    args: List[ArgNode],
    struct: MusicalStructure,
    state: State,
    variable_evaluator: Optional[VariableEvaluator],
) -> MusicalStructure:
    start_arg, end_arg = _bind_sweep_args(name, args)
    note_events = [ev for ev in struct.events if isinstance(ev, NoteEvent)]

    # Resolve start and end volume values
    if start_arg is None:
        if note_events:
            first_note = min(note_events, key=lambda e: e.start_time)
            start_vol = first_note.volume
        else:
            start_vol = state.volume
    else:
        start_vol = parse_dynamic_marking(coerce_arg_to_val(start_arg, state, variable_evaluator))
    end_vol = parse_dynamic_marking(coerce_arg_to_val(end_arg, state, variable_evaluator))

    # 1. Linearly interpolate existing note volumes
    duration = struct.duration

    for ev in note_events:
        if duration > 0:
            ratio = ev.start_time / duration
        else:
            ratio = Fraction(0)
        vol = start_vol + ratio * (end_vol - start_vol)
        ev.volume = max(0, min(127, int(round(vol))))

    # 2. Record one semantic DynamicEvent span per part (replacing any nested sweeps on those parts)
    parts = {ev.part for ev in note_events}
    if not parts:
        parts.add(state.part)

    start_vol_clamped = max(0, min(127, int(round(start_vol))))
    end_vol_clamped = max(0, min(127, int(round(end_vol))))

    remaining_events = [
        ev for ev in struct.events
        if not (isinstance(ev, DynamicEvent) and ev.part in parts)
    ]
    dynamic_events = [
        DynamicEvent(
            start_time=Fraction(0),
            volume=start_vol_clamped,
            end_volume=end_vol_clamped,
            duration=duration,
            part=part_val,
        )
        for part_val in parts
    ]

    struct.events = dynamic_events + remaining_events
    return struct


def _builtin_tempo(
    name: str,
    args: List[ArgNode],
    struct: MusicalStructure,
    state: State,
    variable_evaluator: Optional[VariableEvaluator],
) -> MusicalStructure:
    bound = bind_builtin_args(name, args, ('bpm',), 1)
    bpm = float(coerce_arg_to_val(bound['bpm'], state, variable_evaluator))
    if bpm <= 0:
        raise ValueError(f"tempo() BPM must be positive, got {bpm}")
    state.bpm = bpm
    tempo_event = TempoEvent(start_time=Fraction(0), bpm=bpm)
    struct.events = [tempo_event] + struct.events
    return struct


def _builtin_tempo_sweep(
    name: str,
    args: List[ArgNode],
    struct: MusicalStructure,
    state: State,
    variable_evaluator: Optional[VariableEvaluator],
) -> MusicalStructure:
    start_arg, end_arg = _bind_sweep_args(name, args)
    if start_arg is None:
        start_bpm = None
        for ev in struct.events:
            if isinstance(ev, TempoEvent) and ev.start_time == Fraction(0):
                start_bpm = ev.bpm
                break
        if start_bpm is None:
            start_bpm = state.bpm
    else:
        start_bpm = float(coerce_arg_to_val(start_arg, state, variable_evaluator))
    end_bpm = float(coerce_arg_to_val(end_arg, state, variable_evaluator))
    if start_bpm <= 0:
        raise ValueError(f"{name}() start BPM must be positive, got {start_bpm}")
    if end_bpm <= 0:
        raise ValueError(f"{name}() end BPM must be positive, got {end_bpm}")

    state.bpm = end_bpm

    # Remove existing TempoEvents since we are sweeping the tempo of this passage
    struct.events = [ev for ev in struct.events if not isinstance(ev, TempoEvent)]

    duration = struct.duration
    if duration <= 0:
        tempo_event = TempoEvent(start_time=Fraction(0), bpm=end_bpm)
        struct.events = [tempo_event] + struct.events
        return struct

    # Gather all event start times (especially note onsets)
    times = {Fraction(0), duration}
    for ev in struct.events:
        times.add(ev.start_time)

    sorted_times = sorted(list(times))
    tempo_events = []
    for t in sorted_times:
        ratio = t / duration
        bpm = start_bpm + ratio * (end_bpm - start_bpm)
        tempo_events.append(TempoEvent(start_time=t, bpm=float(bpm)))

    struct.events = tempo_events + struct.events
    return struct


def _builtin_fermata(
    name: str,
    args: List[ArgNode],
    struct: MusicalStructure,
    state: State,
    variable_evaluator: Optional[VariableEvaluator],
) -> MusicalStructure:
    bound = bind_builtin_args(name, args, ('multiplier',), 0)
    multiplier = Fraction(2)
    if bound['multiplier'] is not None:
        multiplier = Fraction(evaluate_duration(bound['multiplier'].value, state))
    if multiplier <= 0:
        raise ValueError(f"fermata() multiplier must be positive, got {multiplier}")

    t_end = struct.duration

    # Find all NoteEvents and SustainEvents ending at t_end
    notes_to_stretch = [
        ev for ev in struct.events if isinstance(ev, NoteEvent) and ev.start_time + ev.duration == t_end
    ]
    sustain_to_stretch = [
        ev for ev in struct.events if isinstance(ev, SustainEvent) and ev.start_time + ev.duration == t_end
    ]
    dynamics_to_stretch = [
        ev for ev in struct.events
        if isinstance(ev, DynamicEvent) and ev.duration > 0 and ev.start_time + ev.duration == t_end
    ]
    trailing_key_changes = [
        ev for ev in struct.events
        if isinstance(ev, KeyChangeEvent) and ev.start_time == t_end and t_end > 0
    ]

    if notes_to_stretch:
        # Calculate maximum extension: max_ext = max(dur * (multiplier - 1))
        max_ext = max(ev.duration * (multiplier - 1) for ev in notes_to_stretch)
        t_new = t_end + max_ext

        # Stretch each note to end at t_new: new_dur = t_new - start_time
        for ev in notes_to_stretch:
            ev.duration = t_new - ev.start_time

        # Stretch sustain and dynamic sweep events if any to end at t_new
        for ev in sustain_to_stretch:
            ev.duration = t_new - ev.start_time
        for ev in dynamics_to_stretch:
            ev.duration = t_new - ev.start_time
        for ev in trailing_key_changes:
            ev.start_time = t_new

        struct.duration = t_new

        # Place a FermataEvent for each unique start time among the stretched notes
        unique_starts = sorted(list({ev.start_time for ev in notes_to_stretch}))
        for start in unique_starts:
            orig_dur = t_end - start
            fermata_event = FermataEvent(start_time=start, duration=orig_dur)
            struct.events.append(fermata_event)
    else:
        # Trailing rest case
        note_events = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
        max_note_end = max((ev.start_time + ev.duration for ev in note_events), default=Fraction(0))
        if max_note_end < t_end:
            rest_dur = t_end - max_note_end
            new_rest_dur = rest_dur * multiplier
            ext = new_rest_dur - rest_dur
            t_new = t_end + ext

            # Stretch sustain and dynamic sweep events if any to end at t_new
            for ev in sustain_to_stretch:
                ev.duration = t_new - ev.start_time
            for ev in dynamics_to_stretch:
                ev.duration = t_new - ev.start_time
            for ev in trailing_key_changes:
                ev.start_time = t_new

            struct.duration = t_new

            # Place a FermataEvent at the start of the rest
            fermata_event = FermataEvent(start_time=max_note_end, duration=rest_dur)
            struct.events.append(fermata_event)

    struct.events.sort(key=MusicalStructure.event_sort_key)
    return struct


def resolve_key_call_args(
    args: List[ArgNode],
    state: State,
    variable_evaluator: Optional[VariableEvaluator] = None,
) -> Tuple[str, str]:
    """Resolve and validate key([tonic][, scale]) arguments against PITCH_OFFSETS and SCALES."""
    bound = bind_builtin_args('key', args, ('tonic', 'scale'), 0)
    if bound['tonic'] is None and bound['scale'] is None:
        raise ValueError("key() requires at least one argument: 'tonic' and/or 'scale'.")

    new_key = state.key
    if bound['tonic'] is not None:
        raw_key = coerce_arg_to_val(bound['tonic'], state, variable_evaluator)
        if not isinstance(raw_key, str):
            raise ValueError(f"key() 'tonic' argument must be a string, got {type(raw_key).__name__}.")
        if raw_key not in PITCH_OFFSETS:
            raise ValueError(
                f"Unrecognized key name: '{raw_key}'. "
                f"Supported keys: {', '.join(sorted(PITCH_OFFSETS.keys()))}"
            )
        new_key = raw_key

    new_scale = state.scale
    if bound['scale'] is not None:
        raw_scale = coerce_arg_to_val(bound['scale'], state, variable_evaluator)
        if not isinstance(raw_scale, str):
            raise ValueError(f"key() 'scale' argument must be a string, got {type(raw_scale).__name__}.")
        if raw_scale not in SCALES:
            raise ValueError(
                f"Unrecognized scale name: '{raw_scale}'. "
                f"Supported scales: {', '.join(sorted(SCALES.keys()))}"
            )
        new_scale = raw_scale

    return new_key, new_scale


def _builtin_key(
    name: str,
    args: List[ArgNode],
    struct: MusicalStructure,
    state: State,
    variable_evaluator: Optional[VariableEvaluator],
) -> MusicalStructure:
    raise ValueError(
        "key() must appear at the start of a pipeline before post-evaluation transforms."
    )


def _builtin_each(
    name: str,
    args: List[ArgNode],
    struct: MusicalStructure,
    state: State,
    variable_evaluator: Optional[VariableEvaluator],
) -> MusicalStructure:
    raise ValueError(
        "each() can only be applied to sequences or superpositions, not after non-each pipeline transforms."
    )


def _builtin_inversion(
    name: str,
    args: List[ArgNode],
    struct: MusicalStructure,
    state: State,
    variable_evaluator: Optional[VariableEvaluator],
) -> MusicalStructure:
    bound = bind_builtin_args(name, args, ('inversions',), 1)
    n = int(coerce_arg_to_val(bound['inversions'], state, variable_evaluator))

    # Group note events by (part, start_time) so independent parts don't invert each other
    events_by_part_time: Dict[Tuple[Any, Fraction], List[NoteEvent]] = {}
    for ev in struct.events:
        if isinstance(ev, NoteEvent):
            events_by_part_time.setdefault((ev.part, ev.start_time), []).append(ev)

    for evs in events_by_part_time.values():
        if len(evs) > 1:
            evs_sorted = sorted(evs, key=lambda e: e.pitch)
            if n > 0:
                for _ in range(n):
                    lowest = evs_sorted[0]
                    lowest.pitch = max(0, min(127, lowest.pitch + 12))
                    evs_sorted = sorted(evs, key=lambda e: e.pitch)
            elif n < 0:
                for _ in range(-n):
                    highest = evs_sorted[-1]
                    highest.pitch = max(0, min(127, highest.pitch - 12))
                    evs_sorted = sorted(evs, key=lambda e: e.pitch)

    struct.events.sort(
        key=lambda ev: (*MusicalStructure.event_sort_key(ev), ev.pitch if isinstance(ev, NoteEvent) else 0)
    )
    return struct


def _builtin_shift_octave(
    name: str,
    args: List[ArgNode],
    struct: MusicalStructure,
    state: State,
    variable_evaluator: Optional[VariableEvaluator],
) -> MusicalStructure:
    bound = bind_builtin_args(name, args, ('octaves',), 1)
    octaves = int(coerce_arg_to_val(bound['octaves'], state, variable_evaluator))
    semitone_shift = octaves * 12
    for ev in struct.events:
        if isinstance(ev, NoteEvent):
            ev.pitch = max(0, min(127, ev.pitch + semitone_shift))
    return struct


def _builtin_arpeggiate(
    name: str,
    args: List[ArgNode],
    struct: MusicalStructure,
    state: State,
    variable_evaluator: Optional[VariableEvaluator],
) -> MusicalStructure:
    step_arg, dir_arg = _bind_arpeggiate_args(args)
    step_duration = evaluate_duration(step_arg.value, state) if step_arg is not None else None
    if step_duration is not None and step_duration <= 0:
        raise ValueError(f"arpeggiate() step duration must be positive, got {step_duration}")
    direction = "asc"
    if dir_arg is not None:
        raw_dir = coerce_arg_to_val(dir_arg, state, variable_evaluator)
        if isinstance(raw_dir, str):
            direction = raw_dir
        else:
            raise ValueError("arpeggiate() 'direction' argument must be a string ('asc', 'desc', 'up', or 'down')")

    direction = direction.lower()
    if direction not in ("asc", "ascending", "up", "desc", "descending", "down"):
        raise ValueError(
            f"Invalid direction '{direction}' for arpeggiate(). Expected 'asc', 'desc', 'up', or 'down'."
        )

    note_events = [ev for ev in struct.events if isinstance(ev, NoteEvent)]
    if not note_events:
        return struct

    descending = direction in ("desc", "descending", "down")
    note_events.sort(key=lambda e: (e.start_time, -e.pitch if descending else e.pitch))

    if step_duration is not None:
        note_dur_beats = step_duration * 4
    else:
        note_dur_beats = struct.duration / len(note_events)

    new_events = []
    current_time = Fraction(0)
    for ev in note_events:
        new_ev = ev.copy()
        new_ev.start_time = current_time
        new_ev.duration = note_dur_beats
        new_events.append(new_ev)
        current_time += note_dur_beats

    old_duration = struct.duration
    for ev in struct.events:
        if not isinstance(ev, NoteEvent):
            if isinstance(ev, KeyChangeEvent) and old_duration > 0 and ev.start_time == old_duration:
                ev.start_time = current_time
            new_events.append(ev)

    struct.events = new_events
    struct.events.sort(key=MusicalStructure.event_sort_key)
    struct.duration = current_time
    return struct


def _builtin_roll(
    name: str,
    args: List[ArgNode],
    struct: MusicalStructure,
    state: State,
    variable_evaluator: Optional[VariableEvaluator],
) -> MusicalStructure:
    bound = bind_builtin_args(name, args, ('delay', 'direction'), 1)
    delay_val = evaluate_duration(bound['delay'].value, state)
    if delay_val < 0:
        raise ValueError(f"roll() delay must be non-negative, got {delay_val}")
    delay_beats = delay_val * 4

    direction = "asc"
    if bound['direction'] is not None:
        raw_dir = coerce_arg_to_val(bound['direction'], state, variable_evaluator)
        if isinstance(raw_dir, str):
            direction = raw_dir
        else:
            raise ValueError("roll() 'direction' argument must be a string ('asc', 'desc', 'up', or 'down')")

    direction = direction.lower()
    if direction not in ("asc", "ascending", "up", "desc", "descending", "down"):
        raise ValueError(
            f"Invalid direction '{direction}' for roll(). Expected 'asc', 'desc', 'up', or 'down'."
        )

    descending = direction in ("desc", "descending", "down")

    events_by_part_time: Dict[Tuple[Any, Fraction], List[NoteEvent]] = {}
    for ev in struct.events:
        if isinstance(ev, NoteEvent):
            events_by_part_time.setdefault((ev.part, ev.start_time), []).append(ev)

    rolled_events = []
    for (_, t), evs in events_by_part_time.items():
        evs_sorted = sorted(evs, key=lambda e: e.pitch, reverse=descending)
        for i, ev in enumerate(evs_sorted):
            new_ev = ev.copy()
            shift = i * delay_beats
            new_ev.start_time = t + shift
            new_ev.duration = max(Fraction(0), ev.duration - shift)
            if new_ev.duration > 0:
                rolled_events.append(new_ev)

    for ev in struct.events:
        if not isinstance(ev, NoteEvent):
            rolled_events.append(ev)

    struct.events = rolled_events
    struct.events.sort(key=MusicalStructure.event_sort_key)
    return struct


BuiltinHandler = Callable[
    [str, List[ArgNode], MusicalStructure, State, Optional[VariableEvaluator]],
    MusicalStructure,
]

BUILTIN_HANDLERS: Dict[str, BuiltinHandler] = {
    'transpose': _builtin_transpose,
    'volume': _builtin_volume,
    'part': _builtin_part,
    'instrument': _builtin_instrument,
    'drums': _builtin_drums,
    'sustain': _builtin_sustain,
    'crescendo': _builtin_dynamic_sweep,
    'decrescendo': _builtin_dynamic_sweep,
    'diminuendo': _builtin_dynamic_sweep,
    'tempo': _builtin_tempo,
    'accelerando': _builtin_tempo_sweep,
    'ritardando': _builtin_tempo_sweep,
    'rit': _builtin_tempo_sweep,
    'fermata': _builtin_fermata,
    'key': _builtin_key,
    'each': _builtin_each,
    'inversion': _builtin_inversion,
    'shift_octave': _builtin_shift_octave,
    'arpeggiate': _builtin_arpeggiate,
    'roll': _builtin_roll,
}


def apply_function(
    name: str,
    args: List[ArgNode],
    struct: MusicalStructure,
    state: State,
    *,
    variable_evaluator: Optional[VariableEvaluator] = None,
) -> MusicalStructure:
    """Apply a built-in functional transformation to a copy of a MusicalStructure."""
    handler = BUILTIN_HANDLERS.get(name)
    if handler is None:
        raise NameError(f"Unsupported function call: '{name}'")
    return handler(name, args, struct.copy(), state, variable_evaluator)
