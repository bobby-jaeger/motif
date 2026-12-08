"""Template validation, AST substitution, call-site octave freezing, and expansion."""

from dataclasses import fields, replace
from fractions import Fraction
from typing import Any, Dict, List, Tuple

from motif.ast import (
    ASTNode,
    ArgNode,
    ChordNode,
    DurationExprNode,
    EventNode,
    FunctionCallNode,
    LiteralNode,
    NoteEventNode,
    PipelineNode,
    RelativeRestNode,
    RestEventNode,
    SuperpositionNode,
    TemplateDefinitionNode,
    VariableEventNode,
    VariableRefNode,
)
from motif.errors import MotifCompilerError
from motif.state import State
from motif.theory import PITCH_PATTERN, parse_pitch_string, parse_scale_degree_string


def validate_template_params(stmt: TemplateDefinitionNode):
    seen: set = set()
    seen_default = False
    for param in stmt.params:
        if '.' in param:
            raise MotifCompilerError(
                f"Parameter name '{param}' in template '{stmt.name}' cannot contain dots.",
                line=getattr(stmt, 'line', None),
                column=getattr(stmt, 'column', None),
                filepath=getattr(stmt, 'filepath', None),
            )
        if PITCH_PATTERN.match(param):
            raise MotifCompilerError(
                f"Parameter name '{param}' in template '{stmt.name}' is invalid because it conflicts with pitch literals.",
                line=getattr(stmt, 'line', None),
                column=getattr(stmt, 'column', None),
                filepath=getattr(stmt, 'filepath', None),
            )
        if param in seen:
            raise MotifCompilerError(
                f"Duplicate parameter name '{param}' in template '{stmt.name}'.",
                line=getattr(stmt, 'line', None),
                column=getattr(stmt, 'column', None),
                filepath=getattr(stmt, 'filepath', None),
            )
        seen.add(param)
        if param in stmt.defaults:
            seen_default = True
        elif seen_default:
            raise MotifCompilerError(
                f"Non-default parameter '{param}' cannot follow a default parameter in template '{stmt.name}'.",
                line=getattr(stmt, 'line', None),
                column=getattr(stmt, 'column', None),
                filepath=getattr(stmt, 'filepath', None),
            )


def resolve_argument_octaves_in_list(arg_values: List[ASTNode], start_octave: int) -> int:
    current_octave = start_octave

    def traverse_and_rewrite(node: Any):
        nonlocal current_octave
        if isinstance(node, NoteEventNode):
            if isinstance(node.pitch, str):
                if node.pitch[0].isdigit():
                    # Scale degree string (e.g. 1#, 1@5)
                    degree, accidental, octave = parse_scale_degree_string(node.pitch, current_octave)
                    if '@' in node.pitch:
                        current_octave = octave
                    else:
                        node.pitch = f"{degree}{accidental}@{current_octave}"
                else:
                    # Absolute pitch string (e.g. C, C4)
                    letter, accidental, octave = parse_pitch_string(node.pitch, current_octave)
                    has_octave = any(c.isdigit() for c in node.pitch)
                    if has_octave:
                        current_octave = octave
                    else:
                        node.pitch = f"{letter}{accidental}{current_octave}"
            elif isinstance(node.pitch, int):
                # Scale degree integer (e.g. 5) -> freeze it!
                node.pitch = f"{node.pitch}@{current_octave}"
        elif isinstance(node, ChordNode):
            new_pitches = []
            for pitch in node.pitches:
                if isinstance(pitch, str):
                    if pitch[0].isdigit():
                        degree, accidental, octave = parse_scale_degree_string(pitch, current_octave)
                        if '@' in pitch:
                            current_octave = octave
                            new_pitches.append(pitch)
                        else:
                            new_pitches.append(f"{degree}{accidental}@{current_octave}")
                    else:
                        letter, accidental, octave = parse_pitch_string(pitch, current_octave)
                        has_octave = any(c.isdigit() for c in pitch)
                        if has_octave:
                            current_octave = octave
                            new_pitches.append(pitch)
                        else:
                            new_pitches.append(f"{letter}{accidental}{current_octave}")
                elif isinstance(pitch, int):
                    new_pitches.append(f"{pitch}@{current_octave}")
                else:
                    new_pitches.append(pitch)
            node.pitches = new_pitches
        elif isinstance(node, LiteralNode):
            if isinstance(node.value, (int, Fraction)) and node.frozen_octave is None:
                node.frozen_octave = current_octave
        elif isinstance(node, (DurationExprNode, RestEventNode, VariableEventNode)):
            return
        elif isinstance(node, EventNode):
            traverse_and_rewrite(node.expression)
        elif isinstance(node, SuperpositionNode):
            branch_start_octave = current_octave
            for ev in node.events:
                current_octave = branch_start_octave
                traverse_and_rewrite(ev)
            current_octave = branch_start_octave
        elif isinstance(node, list):
            for item in node:
                traverse_and_rewrite(item)
        elif isinstance(node, dict):
            for val in node.values():
                traverse_and_rewrite(val)
        elif isinstance(node, ASTNode):
            for f in fields(node):
                val = getattr(node, f.name)
                traverse_and_rewrite(val)

    for val in arg_values:
        traverse_and_rewrite(val)
    return current_octave


def apply_duration_to_node(node: ASTNode, duration: Any) -> ASTNode:
    if isinstance(node, NoteEventNode):
        return copy_location(replace(node, duration=duration), node)
    elif isinstance(node, ChordNode):
        return copy_location(replace(node, duration=duration), node)
    elif isinstance(node, RestEventNode):
        return copy_location(replace(node, duration=duration), node)
    elif isinstance(node, LiteralNode):
        if isinstance(node.value, int):
            pitch = f"{node.value}@{node.frozen_octave}" if node.frozen_octave is not None else node.value
            return copy_location(NoteEventNode(pitch=pitch, duration=duration), node)
        elif isinstance(node.value, Fraction):
            num = getattr(node.value, 'orig_num', node.value.numerator)
            pitch = f"{num}@{node.frozen_octave}" if node.frozen_octave is not None else num
            return copy_location(NoteEventNode(pitch=pitch, duration=duration), node)
    elif isinstance(node, VariableRefNode):
        return copy_location(VariableEventNode(name=node.name, duration=duration), node)
    elif isinstance(node, VariableEventNode):
        return copy_location(replace(node, duration=duration), node)
    elif isinstance(node, PipelineNode):
        return copy_location(replace(node, base_expr=apply_duration_to_node(node.base_expr, duration)), node)
    return node


def copy_and_substitute(node: Any, bindings: Dict[str, ASTNode]) -> Any:
    if isinstance(node, VariableRefNode):
        if node.name in bindings:
            return copy_and_substitute(bindings[node.name], {})
    elif isinstance(node, VariableEventNode):
        if node.name in bindings:
            bound = copy_and_substitute(bindings[node.name], {})
            subbed_dur = copy_and_substitute(node.duration, bindings)
            return apply_duration_to_node(bound, subbed_dur)
    elif isinstance(node, RelativeRestNode):
        if node.ref_variable in bindings:
            bound = copy_and_substitute(bindings[node.ref_variable], {})
            if isinstance(bound, VariableRefNode):
                return copy_location(RelativeRestNode(ref_variable=bound.name), node)
            raise ValueError(f"Relative rest '~/{node.ref_variable}' requires a variable reference argument.")
        return copy_location(RelativeRestNode(ref_variable=node.ref_variable), node)
    if isinstance(node, list):
        return [copy_and_substitute(item, bindings) for item in node]
    elif isinstance(node, dict):
        return {k: copy_and_substitute(v, bindings) for k, v in node.items()}
    elif isinstance(node, ASTNode):
        kwargs = {}
        for f in fields(node):
            val = getattr(node, f.name)
            kwargs[f.name] = copy_and_substitute(val, bindings)
        return copy_location(replace(node, **kwargs), node)
    return node


def copy_location(target: ASTNode, source: ASTNode) -> ASTNode:
    target.line = getattr(source, 'line', None)
    target.column = getattr(source, 'column', None)
    target.filepath = getattr(source, 'filepath', None)
    return target


def bind_template_arguments(
    template: TemplateDefinitionNode,
    args: List[ArgNode],
    call_name: str,
) -> Tuple[Dict[str, ASTNode], List[str], List[str]]:
    """Bind positional and keyword call arguments to template parameters, applying defaults.

    Returns (bound_raw_exprs, passed_param_order, defaulted_param_order).
    """
    param_set = set(template.params)
    bound: Dict[str, ASTNode] = {}
    passed_order: List[str] = []
    seen_keyword = False
    pos_index = 0

    for arg in args:
        if arg.name is None:
            if seen_keyword:
                raise ValueError(f"Positional argument cannot follow keyword argument in call to '{call_name}()'.")
            if pos_index >= len(template.params):
                raise ValueError(
                    f"Template '{call_name}' accepts at most {len(template.params)} argument(s), "
                    f"got {pos_index + 1} positional."
                )
            p_name = template.params[pos_index]
            bound[p_name] = arg.value
            passed_order.append(p_name)
            pos_index += 1
        else:
            seen_keyword = True
            if arg.name not in param_set:
                raise ValueError(f"Template '{call_name}' got an unexpected keyword argument '{arg.name}'.")
            if arg.name in bound:
                raise ValueError(f"Template '{call_name}' got multiple values for argument '{arg.name}'.")
            bound[arg.name] = arg.value
            passed_order.append(arg.name)

    defaulted_order: List[str] = []
    missing: List[str] = []
    for p_name in template.params:
        if p_name not in bound:
            if p_name in template.defaults:
                bound[p_name] = template.defaults[p_name]
                defaulted_order.append(p_name)
            else:
                missing.append(p_name)

    if missing:
        raise ValueError(
            f"Template '{call_name}' missing required argument(s): {', '.join(missing)}."
        )

    return bound, passed_order, defaulted_order


def expand_template_call(call_node: FunctionCallNode, state: State, advance_octave: bool = True) -> ASTNode:
    """Validate/bind arguments, freeze call-site octaves, and substitute a template call into its body AST."""
    if call_node.name not in state.env:
        raise NameError(f"Template '{call_node.name}' is not defined.")
    template = state.env[call_node.name]
    if not isinstance(template, TemplateDefinitionNode):
        raise TypeError(f"'{call_node.name}' is not a template function.")

    bound_raw, passed_order, defaulted_order = bind_template_arguments(template, call_node.args, call_node.name)

    # 1. Deep-copy and freeze explicitly passed arguments in call order; advance caller octave if requested
    bindings: Dict[str, ASTNode] = {}
    passed_copies = []
    for p_name in passed_order:
        copied = copy_and_substitute(bound_raw[p_name], {})
        bindings[p_name] = copied
        passed_copies.append(copied)

    post_passed_octave = resolve_argument_octaves_in_list(passed_copies, state.octave)
    if advance_octave:
        state.octave = post_passed_octave

    # 2. Deep-copy and freeze omitted default arguments against post_passed_octave without leaking octave to caller
    if defaulted_order:
        default_copies = []
        for p_name in defaulted_order:
            copied = copy_and_substitute(bound_raw[p_name], {})
            bindings[p_name] = copied
            default_copies.append(copied)
        resolve_argument_octaves_in_list(default_copies, post_passed_octave)

    return copy_and_substitute(template.expression, bindings)


def expand_template_call_fully(call_node: FunctionCallNode, state: State, advance_octave: bool = False) -> ASTNode:
    """Expand a top-level template call, unwrapping wrapper templates that directly return another template call."""
    seen: set = set()
    curr: ASTNode = call_node
    while (
        isinstance(curr, FunctionCallNode)
        and curr.name in state.env
        and isinstance(state.env[curr.name], TemplateDefinitionNode)
    ):
        if curr.name in seen:
            raise ValueError(f"Circular template recursion detected for template: '{curr.name}'")
        seen.add(curr.name)
        curr = expand_template_call(curr, state, advance_octave=advance_octave)
    return curr
