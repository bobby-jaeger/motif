"""AST semantic evaluation engine for Motif."""

from fractions import Fraction
from typing import List, Tuple

from motif.ast import (
    ASTNode,
    ArgNode,
    ChordNode,
    EventNode,
    FunctionCallNode,
    LiteralNode,
    NoteEventNode,
    PipelineNode,
    RelativeRestNode,
    RestEventNode,
    SequenceNode,
    SuperpositionNode,
    TemplateDefinitionNode,
    VariableEventNode,
    VariableRefNode,
)
from motif.builtins import apply_function, resolve_key_call_args
from motif.errors import MotifCompilerError, describe_ast_node
from motif.expressions import evaluate_duration, evaluate_repeat
from motif.ir import KeyChangeEvent, MusicalStructure, NoteEvent
from motif.state import State
from motif.templates import (
    bind_template_arguments,
    copy_and_substitute,
    copy_location,
    expand_template_call,
    expand_template_call_fully,
    resolve_argument_octaves_in_list,
)
from motif.theory import (
    parse_pitch_string,
    parse_scale_degree_string,
    pitch_to_semitones,
    scale_degree_to_semitones,
)


MAX_TEMPLATE_DEPTH = 64


def _eval_positive_duration_beats(dur_node: ASTNode, state: State, label: str) -> Fraction:
    dur_whole = evaluate_duration(dur_node, state)
    if dur_whole <= 0:
        raise ValueError(f"{label} duration must be positive, got {dur_whole}")
    return dur_whole * 4


def evaluate_variable(name: str, state: State) -> Tuple[MusicalStructure, State]:
    """Retrieve and evaluate a defined variable expression from the state environment."""
    if name in state.evaluating:
        raise ValueError(f"Circular reference detected for variable: {name}")

    if name not in state.env:
        raise NameError(f"Variable '{name}' is not defined.")

    state.evaluating.add(name)
    # Evaluate variables in a sub-state copy to keep side effects scoped
    var_state = state.copy()
    expr = state.env[name]
    if isinstance(expr, TemplateDefinitionNode):
        state.evaluating.remove(name)
        raise MotifCompilerError(
            f"Cannot compile template '{name}' directly. Only variables (which resolve to musical structures) can be compiled.",
            line=getattr(expr, 'line', None),
            column=getattr(expr, 'column', None),
            filepath=getattr(expr, 'filepath', None),
        )
    try:
        struct, _ = evaluate_node(expr, var_state)
    except MotifCompilerError:
        state.evaluating.remove(name)
        raise
    except Exception as e:
        state.evaluating.remove(name)
        raise MotifCompilerError(
            f"Error evaluating definition '{name}': {e}",
            line=getattr(expr, 'line', None),
            column=getattr(expr, 'column', None),
        ) from e
    state.evaluating.remove(name)

    return struct.copy(), state


def _apply_head_key_calls(
    key_calls: List[FunctionCallNode],
    state: State,
) -> Tuple[str, str, str, str]:
    """Validate and apply leading key() pipeline calls to state, returning (prev_key, prev_scale, new_key, new_scale)."""
    prev_key, prev_scale = state.key, state.scale
    new_key, new_scale = prev_key, prev_scale
    for call in key_calls:
        try:
            state.key, state.scale = new_key, new_scale
            new_key, new_scale = resolve_key_call_args(call.args, state, variable_evaluator=evaluate_variable)
        except MotifCompilerError:
            state.key, state.scale = prev_key, prev_scale
            raise
        except Exception as e:
            state.key, state.scale = prev_key, prev_scale
            raise MotifCompilerError(
                str(e),
                line=getattr(call, 'line', None),
                column=getattr(call, 'column', None),
                filepath=getattr(call, 'filepath', None),
            ) from e
    state.key, state.scale = new_key, new_scale
    return prev_key, prev_scale, new_key, new_scale


def _wrap_scoped_key_events(
    struct: MusicalStructure,
    prev_key: str,
    prev_scale: str,
    new_key: str,
    new_scale: str,
) -> MusicalStructure:
    """Wrap a modulated MusicalStructure with entry and scope-exit restoration KeyChangeEvents."""
    if (new_key, new_scale) == (prev_key, prev_scale) or struct.duration <= 0:
        return struct
    entry_ev = KeyChangeEvent(start_time=Fraction(0), key=new_key, scale=new_scale)
    restore_ev = KeyChangeEvent(start_time=struct.duration, key=prev_key, scale=prev_scale)
    return MusicalStructure([entry_ev] + struct.events + [restore_ev], struct.duration)


def parse_each_call(call: FunctionCallNode, state: State) -> Tuple[str, List[ArgNode]]:
    """Parse the sub-function name and arguments from an each() call."""
    if not call.args:
        raise ValueError("each() requires a function name argument, e.g. each(sustain)")
    if call.args[0].name is not None:
        raise ValueError("First argument to each() must be a positional function or template name")
    func_arg = call.args[0].value
    if not isinstance(func_arg, VariableRefNode):
        raise ValueError("each() argument must be a function name")
    sub_func_name = func_arg.name
    sub_func_args = call.args[1:]
    return sub_func_name, sub_func_args


def _apply_each_stage_to_events(events: List[EventNode], call: FunctionCallNode, state: State) -> List[EventNode]:
    """Apply a single each() stage to a list of EventNodes via staged AST expansion (unrolling EventNode repeats)."""
    try:
        sub_name, sub_args = parse_each_call(call, state)
    except MotifCompilerError:
        raise
    except Exception as e:
        raise MotifCompilerError(
            str(e),
            line=getattr(call, 'line', None),
            column=getattr(call, 'column', None),
            filepath=getattr(call, 'filepath', None),
        ) from e

    is_template = sub_name in state.env and isinstance(state.env[sub_name], TemplateDefinitionNode)
    if is_template:
        template = state.env[sub_name]
        dummy_elem = ArgNode(name=None, value=LiteralNode(value=0))
        try:
            bind_template_arguments(template, [dummy_elem] + sub_args, sub_name)
        except Exception as e:
            raise MotifCompilerError(
                str(e),
                line=getattr(call, 'line', None),
                column=getattr(call, 'column', None),
                filepath=getattr(call, 'filepath', None),
            ) from e

    next_events: List[EventNode] = []
    for event in events:
        repeat = evaluate_repeat(event.repeat, state)
        for _ in range(repeat):
            elem_expr = copy_and_substitute(event.expression, {})
            if is_template:
                elem_arg = copy_location(ArgNode(name=None, value=elem_expr), event.expression)
                call_node = copy_location(
                    FunctionCallNode(name=sub_name, args=[elem_arg] + sub_args),
                    call,
                )
                try:
                    expanded = expand_template_call_fully(call_node, state, advance_octave=False)
                except MotifCompilerError:
                    raise
                except Exception as e:
                    raise MotifCompilerError(
                        str(e),
                        line=getattr(call, 'line', None),
                        column=getattr(call, 'column', None),
                        filepath=getattr(call, 'filepath', None),
                    ) from e

                if isinstance(expanded, EventNode):
                    next_events.append(expanded)
                else:
                    next_events.append(copy_location(EventNode(expression=expanded, repeat=None), expanded))
            else:
                fn_call = copy_location(
                    FunctionCallNode(name=sub_name, args=copy_and_substitute(sub_args, {})),
                    call,
                )
                if isinstance(elem_expr, PipelineNode):
                    wrapped = PipelineNode(
                        base_expr=elem_expr.base_expr,
                        calls=list(elem_expr.calls) + [fn_call],
                    )
                else:
                    wrapped = PipelineNode(base_expr=elem_expr, calls=[fn_call])
                copy_location(wrapped, call)
                next_events.append(copy_location(EventNode(expression=wrapped, repeat=None), call))

    return next_events


def evaluate_each_pipeline(
    node: ASTNode,
    each_calls: List[FunctionCallNode],
    state: State,
) -> Tuple[MusicalStructure, State]:
    """Evaluate a collection node (Sequence/Superposition) by applying a chain of each() calls via staged AST expansion."""
    if not each_calls:
        return evaluate_node(node, state)

    if isinstance(node, SequenceNode):
        # Deep copy to avoid mutating global AST definitions, then freeze element octaves left-to-right
        copied_node = copy_and_substitute(node, {})
        resolve_argument_octaves_in_list(copied_node.events, state.octave)

        current_events = copied_node.events
        for call in each_calls:
            current_events = _apply_each_stage_to_events(current_events, call, state)

        expanded_seq = copy_location(SequenceNode(events=current_events), node)
        return evaluate_node(expanded_seq, state)

    elif isinstance(node, SuperpositionNode):
        # Deep copy to avoid mutating global AST definitions; freeze each branch independently against caller octave
        copied_node = copy_and_substitute(node, {})
        for ev in copied_node.events:
            resolve_argument_octaves_in_list([ev], state.octave)

        final_branch_events: List[EventNode] = []
        for ev in copied_node.events:
            branch_state = state.copy()
            branch_events = [ev]
            for call in each_calls:
                branch_events = _apply_each_stage_to_events(branch_events, call, branch_state)

            if len(branch_events) == 1:
                final_branch_events.append(branch_events[0])
            else:
                branch_seq = copy_location(SequenceNode(events=branch_events), ev)
                final_branch_events.append(copy_location(EventNode(expression=branch_seq, repeat=None), ev))

        expanded_super = copy_location(SuperpositionNode(events=final_branch_events), node)
        return evaluate_node(expanded_super, state)

    elif isinstance(node, VariableRefNode):
        if node.name not in state.env:
            raise NameError(f"Variable '{node.name}' is not defined.")
        if node.name in state.evaluating:
            raise ValueError(f"Circular reference detected for variable: {node.name}")
        target_expr = state.env[node.name]
        if isinstance(target_expr, TemplateDefinitionNode):
            raise MotifCompilerError(
                f"Cannot compile template '{node.name}' directly. Only variables (which resolve to musical structures) can be compiled.",
                line=getattr(node, 'line', None),
                column=getattr(node, 'column', None),
                filepath=getattr(node, 'filepath', None),
            )
        state.evaluating.add(node.name)
        try:
            struct, _ = evaluate_each_pipeline(target_expr, each_calls, state.copy())
        except MotifCompilerError:
            state.evaluating.remove(node.name)
            raise
        except Exception as e:
            state.evaluating.remove(node.name)
            raise MotifCompilerError(
                str(e),
                line=getattr(node, 'line', None),
                column=getattr(node, 'column', None),
                filepath=getattr(node, 'filepath', None),
            ) from e
        state.evaluating.remove(node.name)
        return struct, state

    elif isinstance(node, FunctionCallNode):
        if state.template_depth >= MAX_TEMPLATE_DEPTH:
            raise MotifCompilerError(
                f"Maximum template expansion depth ({MAX_TEMPLATE_DEPTH}) exceeded "
                f"(possible circular template recursion in '{node.name}')",
                line=getattr(node, 'line', None),
                column=getattr(node, 'column', None),
                filepath=getattr(node, 'filepath', None),
            )
        try:
            expanded = expand_template_call_fully(node, state, advance_octave=True)
        except MotifCompilerError:
            raise
        except Exception as e:
            raise MotifCompilerError(
                str(e),
                line=getattr(node, 'line', None),
                column=getattr(node, 'column', None),
                filepath=getattr(node, 'filepath', None),
            ) from e
        state.template_depth += 1
        try:
            return evaluate_each_pipeline(expanded, each_calls, state)
        finally:
            state.template_depth -= 1

    elif isinstance(node, EventNode):
        repeat = evaluate_repeat(node.repeat, state)
        if repeat <= 0:
            # Validate that the underlying expression is a valid collection for each()
            evaluate_each_pipeline(node.expression, each_calls, state.copy())
            return MusicalStructure([], Fraction(0)), state
        sequence_events = []
        current_offset = Fraction(0)
        for _ in range(repeat):
            expr_struct, state = evaluate_each_pipeline(node.expression, each_calls, state)
            for ev in expr_struct.events:
                shifted_ev = ev.copy()
                shifted_ev.start_time += current_offset
                sequence_events.append(shifted_ev)
            current_offset += expr_struct.duration
        return MusicalStructure(sequence_events, current_offset), state

    elif isinstance(node, PipelineNode):
        inner_key_calls = []
        inner_each_calls = []
        inner_remaining_calls = []
        for call in node.calls:
            if call.name == 'key' and not inner_remaining_calls:
                inner_key_calls.append(call)
            elif call.name == 'each' and not inner_remaining_calls:
                inner_each_calls.append(call)
            else:
                inner_remaining_calls.append(call)

        if not inner_remaining_calls:
            combined_each_calls = inner_each_calls + each_calls
            if inner_key_calls:
                prev_key, prev_scale, new_key, new_scale = _apply_head_key_calls(inner_key_calls, state)
                try:
                    struct, state = evaluate_each_pipeline(node.base_expr, combined_each_calls, state)
                finally:
                    state.key, state.scale = prev_key, prev_scale
                struct = _wrap_scoped_key_events(struct, prev_key, prev_scale, new_key, new_scale)
                return struct, state
            return evaluate_each_pipeline(node.base_expr, combined_each_calls, state)

        first_each = each_calls[0]
        raise MotifCompilerError(
            f"each() can only be applied to sequences or superpositions, not after non-each pipeline transform '{inner_remaining_calls[0].name}'.",
            line=getattr(first_each, 'line', None),
            column=getattr(first_each, 'column', None),
            filepath=getattr(first_each, 'filepath', None),
        )

    else:
        first_each = each_calls[0]
        raise MotifCompilerError(
            "each() can only be applied to sequences or superpositions.",
            line=getattr(first_each, 'line', None),
            column=getattr(first_each, 'column', None),
            filepath=getattr(first_each, 'filepath', None),
        )


def _evaluate_pitch(pitch, state: State, *, invalid_type_label: str) -> int:
    """Resolve an AST note/chord pitch into a MIDI semitone, updating state.octave when explicit."""
    if isinstance(pitch, str):
        if pitch[0].isdigit():
            degree, accidental, octave = parse_scale_degree_string(pitch, state.octave)
            if degree <= 0:
                raise ValueError(f"Scale degree must be a positive integer, got {degree}")
            if '@' in pitch:
                state.octave = octave
            semitones = scale_degree_to_semitones(degree, state.key, state.scale, octave)
            if accidental == '#':
                semitones = max(0, min(127, semitones + 1))
            elif accidental == 'b':
                semitones = max(0, min(127, semitones - 1))
            return semitones
        letter, accidental, octave = parse_pitch_string(pitch, state.octave)
        if any(c.isdigit() for c in pitch):
            state.octave = octave
        return pitch_to_semitones(letter, accidental, octave)
    elif isinstance(pitch, int):
        if pitch <= 0:
            raise ValueError(f"Scale degree must be a positive integer, got {pitch}")
        return scale_degree_to_semitones(pitch, state.key, state.scale, state.octave)
    raise TypeError(
        f"Invalid {invalid_type_label}: expected a pitch or scale degree, got {describe_ast_node(pitch)}."
    )


def _evaluate_node_inner(node: ASTNode, state: State) -> Tuple[MusicalStructure, State]:
    """Main evaluation dispatch function that resolves AST nodes into MusicalStructures."""
    if isinstance(node, NoteEventNode):
        if node.duration is not None:
            state.duration = _eval_positive_duration_beats(node.duration, state, "Note")
        dur_beats = state.duration

        pitch_semitones = _evaluate_pitch(node.pitch, state, invalid_type_label="pitch")
        event = NoteEvent(
            start_time=Fraction(0),
            pitch=pitch_semitones,
            duration=dur_beats,
            volume=state.volume,
            part=state.part,
        )
        return MusicalStructure([event], dur_beats), state

    elif isinstance(node, LiteralNode):
        # Numeric literals in note contexts act as scale degrees
        if isinstance(node.value, int):
            if node.value <= 0:
                raise ValueError(f"Scale degree must be a positive integer, got {node.value}")
            if node.frozen_octave is not None:
                state.octave = node.frozen_octave
            pitch_semitones = scale_degree_to_semitones(node.value, state.key, state.scale, state.octave)
            dur_beats = state.duration
            event = NoteEvent(
                start_time=Fraction(0),
                pitch=pitch_semitones,
                duration=dur_beats,
                volume=state.volume,
                part=state.part,
            )
            return MusicalStructure([event], dur_beats), state
        elif isinstance(node.value, Fraction):
            # A fraction literal (e.g. 1/8 or 1/4.) in note context acts as scale degree (orig_num) / duration (orig_den + dots)
            if node.frozen_octave is not None:
                state.octave = node.frozen_octave
            num = getattr(node.value, 'orig_num', node.value.numerator)
            den = getattr(node.value, 'orig_den', node.value.denominator)
            if num <= 0:
                raise ValueError(f"Scale degree must be a positive integer, got {num}")
            if den <= 0:
                raise ValueError(f"Note duration denominator must be positive, got {den}")
            dots = getattr(node.value, 'dots', 0)
            pitch_semitones = scale_degree_to_semitones(num, state.key, state.scale, state.octave)
            dur_whole = Fraction(1, den)
            if dots > 0:
                dur_whole *= Fraction(2**(dots + 1) - 1, 2**dots)
            state.duration = dur_whole * 4
            dur_beats = state.duration
            event = NoteEvent(
                start_time=Fraction(0),
                pitch=pitch_semitones,
                duration=dur_beats,
                volume=state.volume,
                part=state.part,
            )
            return MusicalStructure([event], dur_beats), state
        else:
            # String literals evaluated standalone produce nothing
            return MusicalStructure([], Fraction(0)), state

    elif isinstance(node, RestEventNode):
        if node.duration is not None:
            state.duration = _eval_positive_duration_beats(node.duration, state, "Rest")
        dur_beats = state.duration
        return MusicalStructure([], dur_beats), state

    elif isinstance(node, RelativeRestNode):
        ref_struct, _ = evaluate_variable(node.ref_variable, state)
        return MusicalStructure([], ref_struct.duration), state

    elif isinstance(node, ChordNode):
        if node.duration is not None:
            state.duration = _eval_positive_duration_beats(node.duration, state, "Chord")
        dur_beats = state.duration

        chord_events = []
        # Evaluate pitches in sequence so that octave changes propagate
        for pitch in node.pitches:
            semitones = _evaluate_pitch(pitch, state, invalid_type_label="chord pitch")
            chord_events.append(
                NoteEvent(
                    start_time=Fraction(0),
                    pitch=semitones,
                    duration=dur_beats,
                    volume=state.volume,
                    part=state.part,
                )
            )
        return MusicalStructure(chord_events, dur_beats), state

    elif isinstance(node, SequenceNode):
        sequence_events = []
        current_offset = Fraction(0)

        for event in node.events:
            repeat = evaluate_repeat(event.repeat, state)
            for _ in range(repeat):
                expr_struct, state = evaluate_node(event.expression, state)
                for ev in expr_struct.events:
                    shifted_ev = ev.copy()
                    shifted_ev.start_time += current_offset
                    sequence_events.append(shifted_ev)
                current_offset += expr_struct.duration

        return MusicalStructure(sequence_events, current_offset), state

    elif isinstance(node, EventNode):
        # Evaluate like a sequence with a single repeated event
        repeat = evaluate_repeat(node.repeat, state)
        sequence_events = []
        current_offset = Fraction(0)

        for _ in range(repeat):
            expr_struct, state = evaluate_node(node.expression, state)
            for ev in expr_struct.events:
                shifted_ev = ev.copy()
                shifted_ev.start_time += current_offset
                sequence_events.append(shifted_ev)
            current_offset += expr_struct.duration

        return MusicalStructure(sequence_events, current_offset), state

    elif isinstance(node, SuperpositionNode):
        super_events = []
        max_duration = Fraction(0)

        for event in node.events:
            # Evaluate each branch with its own scoped state copy
            branch_state = state.copy()
            repeat = evaluate_repeat(event.repeat, branch_state)
            branch_events = []
            branch_offset = Fraction(0)

            for _ in range(repeat):
                expr_struct, branch_state = evaluate_node(event.expression, branch_state)
                for ev in expr_struct.events:
                    shifted_ev = ev.copy()
                    shifted_ev.start_time += branch_offset
                    branch_events.append(shifted_ev)
                branch_offset += expr_struct.duration

            super_events.extend(branch_events)
            if branch_offset > max_duration:
                max_duration = branch_offset

        # State entering superposition does not leak updates outside
        return MusicalStructure(super_events, max_duration), state

    elif isinstance(node, VariableRefNode):
        return evaluate_variable(node.name, state)

    elif isinstance(node, VariableEventNode):
        state.duration = _eval_positive_duration_beats(node.duration, state, f"Variable '{node.name}'")
        return evaluate_variable(node.name, state)

    elif isinstance(node, FunctionCallNode):
        if state.template_depth >= MAX_TEMPLATE_DEPTH:
            raise ValueError(
                f"Maximum template expansion depth ({MAX_TEMPLATE_DEPTH}) exceeded "
                f"(possible circular template recursion in '{node.name}')"
            )
        substituted_expr = expand_template_call(node, state, advance_octave=True)
        state.template_depth += 1
        try:
            return evaluate_node(substituted_expr, state)
        finally:
            state.template_depth -= 1

    elif isinstance(node, PipelineNode):
        # Collect leading pre-evaluation stages ('key' and 'each') before post-evaluation transforms
        key_calls = []
        each_calls = []
        remaining_calls = []
        for call in node.calls:
            if call.name == 'key' and not remaining_calls:
                key_calls.append(call)
            elif call.name == 'each' and not remaining_calls:
                each_calls.append(call)
            else:
                remaining_calls.append(call)

        if key_calls:
            prev_key, prev_scale, new_key, new_scale = _apply_head_key_calls(key_calls, state)
            try:
                if each_calls:
                    struct, state = evaluate_each_pipeline(node.base_expr, each_calls, state)
                else:
                    struct, state = evaluate_node(node.base_expr, state)
            finally:
                state.key, state.scale = prev_key, prev_scale
        else:
            if each_calls:
                struct, state = evaluate_each_pipeline(node.base_expr, each_calls, state)
            else:
                struct, state = evaluate_node(node.base_expr, state)

        for call in remaining_calls:
            try:
                struct = apply_function(
                    call.name,
                    call.args,
                    struct,
                    state,
                    variable_evaluator=evaluate_variable,
                )
            except MotifCompilerError:
                raise
            except Exception as e:
                raise MotifCompilerError(
                    str(e),
                    line=getattr(call, 'line', None),
                    column=getattr(call, 'column', None),
                    filepath=getattr(call, 'filepath', None),
                ) from e

        if key_calls:
            struct = _wrap_scoped_key_events(struct, prev_key, prev_scale, new_key, new_scale)
        return struct, state

    raise TypeError(f"Unknown AST node type: {type(node)}")


def evaluate_node(node: ASTNode, state: State) -> Tuple[MusicalStructure, State]:
    """Main evaluation dispatch function that wraps _evaluate_node_inner with location-based error handling."""
    try:
        return _evaluate_node_inner(node, state)
    except MotifCompilerError:
        raise
    except Exception as e:
        raise MotifCompilerError(
            str(e),
            line=getattr(node, 'line', None),
            column=getattr(node, 'column', None),
            filepath=getattr(node, 'filepath', None),
        ) from e
