"""High-level Motif compiler orchestration, checker, and public compatibility facade."""

from dataclasses import fields
from typing import Any, List, Optional, Tuple

from motif.ast import (
    ASTNode,
    DefinitionNode,
    FunctionCallNode,
    LiteralNode,
    ProgramNode,
    RelativeRestNode,
    TemplateDefinitionNode,
    VariableEventNode,
    VariableRefNode,
)
from motif.builtins import BUILTIN_HANDLERS, apply_function, bind_builtin_args, coerce_arg_to_val
from motif.errors import MotifCompilerError
from motif.evaluator import (
    evaluate_each_pipeline,
    evaluate_node,
    evaluate_variable,
    parse_each_call,
)
from motif.expressions import evaluate_duration, evaluate_repeat
from motif.importer import (
    STDLIB_MODULES,
    evaluate_import,
    load_program,
    prefix_variable_references,
    resolve_import_path,
    validate_metadata_blocks,
)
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
from motif.state import State
from motif.templates import (
    apply_duration_to_node,
    bind_template_arguments,
    copy_and_substitute,
    copy_location,
    expand_template_call,
    expand_template_call_fully,
    resolve_argument_octaves_in_list,
    validate_template_params,
)
from motif.theory import (
    DYNAMIC_MARKINGS,
    GM_INSTRUMENTS,
    PITCH_OFFSETS,
    PITCH_PATTERN,
    SCALES,
    parse_dynamic_marking,
    parse_part,
    parse_pitch_string,
    parse_scale_degree_string,
    pitch_to_semitones,
    scale_degree_to_semitones,
)


def collect_references(node: Any, exclude_keys: Optional[set] = None) -> set:
    """Collect all variable, template, and function names referenced inside an AST subtree."""
    refs: set = set()
    if node is None:
        return refs
    if exclude_keys is None:
        exclude_keys = set()
    if isinstance(node, list):
        for item in node:
            refs.update(collect_references(item, exclude_keys))
        return refs
    if isinstance(node, dict):
        for item in node.values():
            refs.update(collect_references(item, exclude_keys))
        return refs

    if isinstance(node, VariableRefNode):
        if node.name not in exclude_keys:
            refs.add(node.name)
        return refs
    if isinstance(node, VariableEventNode):
        if node.name not in exclude_keys:
            refs.add(node.name)
        refs.update(collect_references(node.duration, exclude_keys))
        return refs
    if isinstance(node, RelativeRestNode):
        if node.ref_variable not in exclude_keys:
            refs.add(node.ref_variable)
        return refs
    if isinstance(node, FunctionCallNode):
        if node.name not in exclude_keys:
            refs.add(node.name)
        refs.update(collect_references(node.args, exclude_keys))
        return refs
    if isinstance(node, TemplateDefinitionNode):
        refs.update(collect_references(node.defaults, exclude_keys))
        refs.update(collect_references(node.expression, exclude_keys | set(node.params)))
        return refs
    if isinstance(node, DefinitionNode):
        refs.update(collect_references(node.expression, exclude_keys))
        return refs
    if isinstance(node, ASTNode):
        for f in fields(node):
            refs.update(collect_references(getattr(node, f.name), exclude_keys))
    return refs


def _is_scalar_literal_def(var_name: str, state: State) -> bool:
    """Return True if var_name resolves via an acyclic VariableRefNode chain to a LiteralNode."""
    node = state.env.get(var_name)
    seen = {var_name}
    while isinstance(node, VariableRefNode):
        if node.name in seen:
            return False
        seen.add(node.name)
        node = state.env.get(node.name)
    return isinstance(node, LiteralNode)


def _is_template_alias_def(var_name: str, state: State) -> bool:
    """Return True if var_name resolves via an acyclic VariableRefNode chain to a TemplateDefinitionNode."""
    node = state.env.get(var_name)
    seen = {var_name}
    while isinstance(node, VariableRefNode):
        if node.name in seen:
            return False
        seen.add(node.name)
        node = state.env.get(node.name)
    return isinstance(node, TemplateDefinitionNode)


def check_program(program_node: ProgramNode) -> List[Exception]:
    """Validate a Motif program and return all semantic errors and unused-definition warnings."""
    state, errors = load_program(
        program_node,
        collect_errors=True,
        record_initial_events=False,
    )

    defined_vars = []
    defined_var_names = []
    var_nodes = {}
    for stmt in program_node.statements:
        if isinstance(stmt, DefinitionNode):
            defined_vars.append(stmt.name)
            defined_var_names.append(stmt.name)
            var_nodes[stmt.name] = stmt
        elif isinstance(stmt, TemplateDefinitionNode):
            defined_vars.append(stmt.name)
            var_nodes[stmt.name] = stmt

    if 'main' in defined_var_names:
        entry_target = 'main'
    elif defined_var_names:
        entry_target = defined_var_names[-1]
    elif defined_vars:
        entry_target = defined_vars[-1]
    else:
        entry_target = None

    for var_name in list(state.env.keys()):
        if var_name in state.stdlib_keys:
            continue
        if isinstance(state.env[var_name], TemplateDefinitionNode):
            continue
        if var_name != entry_target and _is_scalar_literal_def(var_name, state):
            continue
        if _is_template_alias_def(var_name, state):
            continue
        try:
            evaluate_variable(var_name, state)
        except Exception as e:
            if not hasattr(e, 'length') or e.length is None:
                try:
                    e.length = len(var_name)
                except Exception:
                    pass
            errors.append(e)

    errors.extend(state.warnings)

    referenced = collect_references(program_node)
    for name in defined_vars:
        if name != entry_target and name not in referenced and not PITCH_PATTERN.match(name):
            node = var_nodes[name]
            errors.append(
                MotifCompilerError(
                    f"Variable '{name}' is defined but never used.",
                    line=getattr(node, 'line', None),
                    column=getattr(node, 'column', None),
                    filepath=getattr(node, 'filepath', None),
                    length=len(name),
                    severity='warning',
                )
            )

    return errors


def compile_program(
    program_node: ProgramNode,
    target_var: Optional[str] = None,
) -> Tuple[MusicalStructure, State]:
    """Compile a Motif program into a backend-agnostic MusicalStructure and final State."""
    # 1. Load metadata, imports, definitions, and templates via shared front-end loader
    state, _ = load_program(
        program_node,
        collect_errors=False,
        record_initial_events=True,
    )

    # 2. Select target variable to compile
    defined_vars = [stmt.name for stmt in program_node.statements if isinstance(stmt, DefinitionNode)]
    if not defined_vars:
        raise MotifCompilerError(
            "No definitions found to compile.",
            line=getattr(program_node, 'line', None),
            column=getattr(program_node, 'column', None),
            filepath=getattr(program_node, 'filepath', None),
        )

    if target_var is None:
        if 'main' in defined_vars:
            target_var = 'main'
        else:
            target_var = defined_vars[-1]

    # 3. Evaluate the target variable structure
    struct, final_state = evaluate_variable(target_var, state)

    # Insert initial top-level key and tempo events at time 0 if declared in metadata
    if state.initial_events:
        struct = MusicalStructure(
            [ev.copy() for ev in state.initial_events] + struct.events,
            struct.duration,
        )

    # Normalize KeyChangeEvents: drop phantom trailing restores at/after song end and collapse consecutive duplicates
    normalized_events = []
    last_key_sig = None
    for ev in struct.events:
        if isinstance(ev, KeyChangeEvent):
            if struct.duration > 0 and ev.start_time >= struct.duration:
                continue
            sig = (ev.key, ev.scale)
            if sig == last_key_sig:
                continue
            last_key_sig = sig
        normalized_events.append(ev)
    if len(normalized_events) != len(struct.events):
        struct = MusicalStructure(normalized_events, struct.duration)

    return struct, final_state


__all__ = [
    "BUILTIN_HANDLERS",
    "BaseBackend",
    "DYNAMIC_MARKINGS",
    "DynamicEvent",
    "FermataEvent",
    "GM_INSTRUMENTS",
    "KeyChangeEvent",
    "MotifCompilerError",
    "MusicalEvent",
    "MusicalStructure",
    "NoteEvent",
    "PITCH_OFFSETS",
    "PITCH_PATTERN",
    "SCALES",
    "STDLIB_MODULES",
    "State",
    "SustainEvent",
    "TempoEvent",
    "apply_duration_to_node",
    "apply_function",
    "bind_builtin_args",
    "bind_template_arguments",
    "check_program",
    "coerce_arg_to_val",
    "collect_references",
    "compile_program",
    "copy_and_substitute",
    "copy_location",
    "evaluate_duration",
    "evaluate_each_pipeline",
    "evaluate_import",
    "evaluate_node",
    "evaluate_repeat",
    "evaluate_variable",
    "expand_template_call",
    "expand_template_call_fully",
    "load_program",
    "parse_dynamic_marking",
    "parse_each_call",
    "parse_part",
    "parse_pitch_string",
    "parse_scale_degree_string",
    "pitch_to_semitones",
    "prefix_variable_references",
    "resolve_argument_octaves_in_list",
    "resolve_import_path",
    "scale_degree_to_semitones",
    "validate_metadata_blocks",
    "validate_template_params",
]
