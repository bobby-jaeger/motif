"""Program front-end loading, metadata validation, and module import resolution."""

from dataclasses import fields
from fractions import Fraction
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

from motif.ast import (
    ASTNode,
    DefinitionNode,
    FunctionCallNode,
    ImportNode,
    MetadataNode,
    ProgramNode,
    RelativeRestNode,
    TemplateDefinitionNode,
    VariableEventNode,
    VariableRefNode,
)
from motif.errors import MotifCompilerError
from motif.ir import KeyChangeEvent, TempoEvent
from motif.parser import parse_motif
from motif.state import State
from motif.templates import validate_template_params
from motif.theory import PITCH_PATTERN

# Canonical bundled standard library module registry for `import std.<name> [as <alias>]`
STDLIB_MODULES: Dict[str, str] = {
    "std.chords": "standard_chords.mtf",
    "std.drums": "midi_drums.mtf",
}


def validate_metadata_blocks(program_node: ProgramNode) -> List[MotifCompilerError]:
    """Validate top-level metadata placement, uniqueness, and duplicate keys."""
    errors: List[MotifCompilerError] = []
    seen_metadata = False

    for idx, stmt in enumerate(program_node.statements):
        if isinstance(stmt, MetadataNode):
            if seen_metadata:
                errors.append(
                    MotifCompilerError(
                        "A Motif file can define at most one metadata block.",
                        line=getattr(stmt, 'line', None),
                        column=getattr(stmt, 'column', None),
                        filepath=getattr(stmt, 'filepath', None),
                        length=len("metadata"),
                    )
                )
            else:
                seen_metadata = True
                if idx != 0:
                    errors.append(
                        MotifCompilerError(
                            "Metadata block must appear at the top of the file.",
                            line=getattr(stmt, 'line', None),
                            column=getattr(stmt, 'column', None),
                            filepath=getattr(stmt, 'filepath', None),
                            length=len("metadata"),
                        )
                    )

            for dup_key, dup_line, dup_col in getattr(stmt, 'duplicate_keys', []):
                errors.append(
                    MotifCompilerError(
                        f"Duplicate metadata key '{dup_key}'.",
                        line=dup_line,
                        column=dup_col,
                        filepath=getattr(stmt, 'filepath', None),
                        length=len(dup_key),
                    )
                )

    return errors


def prefix_variable_references(
    node: Any,
    local_env_keys: set,
    prefix: str,
    exclude_keys: Optional[set] = None,
):
    """Recursively prefix any node references whose name exists in local_env_keys."""
    if exclude_keys is None:
        exclude_keys = set()
    if isinstance(node, VariableRefNode):
        if node.name in local_env_keys and node.name not in exclude_keys:
            node.name = f"{prefix}.{node.name}"
    elif isinstance(node, VariableEventNode):
        if node.name in local_env_keys and node.name not in exclude_keys:
            node.name = f"{prefix}.{node.name}"
        prefix_variable_references(node.duration, local_env_keys, prefix, exclude_keys)
    elif isinstance(node, FunctionCallNode):
        if node.name in local_env_keys and node.name not in exclude_keys:
            node.name = f"{prefix}.{node.name}"
        prefix_variable_references(node.args, local_env_keys, prefix, exclude_keys)
    elif isinstance(node, RelativeRestNode):
        if node.ref_variable in local_env_keys and node.ref_variable not in exclude_keys:
            node.ref_variable = f"{prefix}.{node.ref_variable}"
    elif isinstance(node, list):
        for item in node:
            prefix_variable_references(item, local_env_keys, prefix, exclude_keys)
    elif isinstance(node, dict):
        for val in node.values():
            prefix_variable_references(val, local_env_keys, prefix, exclude_keys)
    elif isinstance(node, TemplateDefinitionNode):
        for default_expr in node.defaults.values():
            prefix_variable_references(default_expr, local_env_keys, prefix, exclude_keys)
        new_exclude = exclude_keys | set(node.params)
        prefix_variable_references(node.expression, local_env_keys, prefix, new_exclude)
    elif isinstance(node, ASTNode):
        for f in fields(node):
            val = getattr(node, f.name)
            prefix_variable_references(val, local_env_keys, prefix, exclude_keys)


def _resolve_bundled_stdlib_file(filename: str) -> Optional[str]:
    """Locate a bundled standard library file inside frozen or package directories."""
    if getattr(sys, 'frozen', False):
        if hasattr(sys, '_MEIPASS'):
            for candidate in (
                os.path.join(sys._MEIPASS, "stdlib", filename),
                os.path.join(sys._MEIPASS, filename),
            ):
                if os.path.exists(candidate):
                    return candidate

        exe_dir = os.path.dirname(sys.executable)
        for candidate in (
            os.path.join(exe_dir, "stdlib", filename),
            os.path.join(exe_dir, filename),
        ):
            if os.path.exists(candidate):
                return candidate
        return None

    package_dir = os.path.dirname(os.path.abspath(__file__))
    for candidate in (
        os.path.join(package_dir, "stdlib", filename),
        os.path.join(package_dir, filename),
    ):
        if os.path.exists(candidate):
            return candidate
    return None


def resolve_import_path(module_path: str, current_dir: str, *, is_stdlib: bool = False) -> str:
    """Resolve an import path relative to current_dir or the bundled standard library."""
    if is_stdlib:
        filename = STDLIB_MODULES.get(module_path)
        if filename is None:
            available = ", ".join(sorted(STDLIB_MODULES.keys()))
            raise FileNotFoundError(
                f"Unknown standard library module '{module_path}'. "
                f"Available standard library modules: {available}"
            )
        stdlib_resolved = _resolve_bundled_stdlib_file(filename)
        if stdlib_resolved is None:
            raise FileNotFoundError(
                f"Bundled standard library file '{filename}' for module '{module_path}' was not found."
            )
        return stdlib_resolved

    path = module_path
    if not os.path.isabs(path):
        rel_path = os.path.join(current_dir, path)
        if os.path.exists(rel_path):
            path = rel_path
        else:
            stdlib_resolved = _resolve_bundled_stdlib_file(path)
            if stdlib_resolved is not None:
                path = stdlib_resolved

    if not os.path.exists(path):
        raise FileNotFoundError(
            f"Imported file not found in current directory '{current_dir}' or stdlib: {module_path}"
        )

    return path


def _canonical_import_path(filepath: str) -> str:
    return os.path.normcase(os.path.realpath(filepath))


def _is_bundled_stdlib_path(filepath: str) -> bool:
    canon = _canonical_import_path(filepath)
    for filename in STDLIB_MODULES.values():
        resolved = _resolve_bundled_stdlib_file(filename)
        if resolved is not None and _canonical_import_path(resolved) == canon:
            return True
    return False


def _resolve_template_ref(
    expr: Any,
    env: Dict[str, Any],
) -> Tuple[Optional[str], Optional[TemplateDefinitionNode]]:
    """Follow an acyclic VariableRefNode chain to see if it resolves to a TemplateDefinitionNode."""
    seen: set = set()
    curr = expr
    while isinstance(curr, VariableRefNode):
        if curr.name in seen:
            return None, None
        seen.add(curr.name)
        target = env.get(curr.name)
        if isinstance(target, TemplateDefinitionNode):
            return curr.name, target
        curr = target
    return None, None


def load_program(
    program_node: ProgramNode,
    *,
    collect_errors: bool = False,
    record_initial_events: bool = False,
    _importing_paths: Optional[set] = None,
) -> Tuple[State, List[Exception]]:
    """Load top-level metadata, imports, definitions, and templates into a State.

    Shared front-end pass used by compile_program(), check_program(), and evaluate_import().
    When collect_errors is False (default), raises the first error immediately.
    When collect_errors is True, accumulates errors and continues processing statements.
    """
    state = State()
    if program_node.filepath:
        state.current_dir = os.path.dirname(os.path.abspath(program_node.filepath))

    if _importing_paths is None:
        _importing_paths = set()

    canon_self = None
    added_self = False
    if program_node.filepath and not program_node.filepath.startswith("<"):
        canon_self = _canonical_import_path(program_node.filepath)
        if canon_self not in _importing_paths:
            _importing_paths.add(canon_self)
            added_self = True

    errors: List[Exception] = []

    try:
        meta_errors = validate_metadata_blocks(program_node)
        if meta_errors:
            if collect_errors:
                errors.extend(meta_errors)
            else:
                raise meta_errors[0]

        loaded_defs: List[DefinitionNode] = []
        for stmt in program_node.statements:
            try:
                if isinstance(stmt, ImportNode):
                    if PITCH_PATTERN.match(stmt.alias):
                        err = MotifCompilerError(
                            f"Import alias '{stmt.alias}' is invalid because it conflicts with pitch literals.",
                            line=getattr(stmt, 'line', None),
                            column=getattr(stmt, 'column', None),
                            filepath=getattr(stmt, 'filepath', None),
                            length=len(stmt.alias),
                        )
                        if collect_errors:
                            errors.append(err)
                        else:
                            raise err
                    else:
                        evaluate_import(stmt, state, state.current_dir, _importing_paths=_importing_paths)
                elif isinstance(stmt, DefinitionNode):
                    if PITCH_PATTERN.match(stmt.name):
                        err = MotifCompilerError(
                            f"Variable name '{stmt.name}' is invalid because it conflicts with pitch literals.",
                            line=getattr(stmt, 'line', None),
                            column=getattr(stmt, 'column', None),
                            filepath=getattr(stmt, 'filepath', None),
                            length=len(stmt.name),
                        )
                        if collect_errors:
                            errors.append(err)
                        else:
                            raise err
                    elif stmt.name in state.env:
                        err = MotifCompilerError(
                            f"Variable '{stmt.name}' is already defined.",
                            line=getattr(stmt, 'line', None),
                            column=getattr(stmt, 'column', None),
                            filepath=getattr(stmt, 'filepath', None),
                            length=len(stmt.name),
                        )
                        if collect_errors:
                            errors.append(err)
                        else:
                            raise err
                    else:
                        state.env[stmt.name] = stmt.expression
                        loaded_defs.append(stmt)
                elif isinstance(stmt, TemplateDefinitionNode):
                    if PITCH_PATTERN.match(stmt.name):
                        err = MotifCompilerError(
                            f"Template name '{stmt.name}' is invalid because it conflicts with pitch literals.",
                            line=getattr(stmt, 'line', None),
                            column=getattr(stmt, 'column', None),
                            filepath=getattr(stmt, 'filepath', None),
                            length=len(stmt.name),
                        )
                        if collect_errors:
                            errors.append(err)
                        else:
                            raise err
                    elif stmt.name in state.env:
                        err = MotifCompilerError(
                            f"Variable/Template '{stmt.name}' is already defined.",
                            line=getattr(stmt, 'line', None),
                            column=getattr(stmt, 'column', None),
                            filepath=getattr(stmt, 'filepath', None),
                            length=len(stmt.name),
                        )
                        if collect_errors:
                            errors.append(err)
                        else:
                            raise err
                    else:
                        validate_template_params(stmt)
                        state.env[stmt.name] = stmt
                elif isinstance(stmt, MetadataNode):
                    state.apply_metadata(stmt.items)
                    if record_initial_events:
                        if 'tempo' in stmt.items:
                            bpm = float(stmt.items['tempo'])
                            state.initial_events.append(TempoEvent(start_time=Fraction(0), bpm=bpm))
                        if 'key' in stmt.items or 'scale' in stmt.items:
                            state.initial_events.append(
                                KeyChangeEvent(start_time=Fraction(0), key=state.key, scale=state.scale)
                            )
            except MotifCompilerError as e:
                if collect_errors:
                    errors.append(e)
                else:
                    raise
            except Exception as e:
                wrapped = MotifCompilerError(
                    str(e),
                    line=getattr(stmt, 'line', None),
                    column=getattr(stmt, 'column', None),
                    filepath=getattr(stmt, 'filepath', None),
                )
                if collect_errors:
                    errors.append(wrapped)
                else:
                    raise wrapped from e

        for def_stmt in loaded_defs:
            target_name, tmpl = _resolve_template_ref(def_stmt.expression, state.env)
            if tmpl is not None and target_name is not None:
                params_str = ", ".join(tmpl.params)
                err = MotifCompilerError(
                    f"Cannot assign template '{target_name}' to variable '{def_stmt.name}'. "
                    f"Define a wrapper template instead: {def_stmt.name}({params_str}) = {target_name}({params_str})",
                    line=getattr(def_stmt, 'line', None),
                    column=getattr(def_stmt, 'column', None),
                    filepath=getattr(def_stmt, 'filepath', None),
                    length=len(def_stmt.name),
                )
                if collect_errors:
                    errors.append(err)
                else:
                    raise err
    finally:
        if added_self and canon_self is not None:
            _importing_paths.discard(canon_self)

    return state, errors


def evaluate_import(
    node: ImportNode,
    state: State,
    current_dir: str,
    *,
    _importing_paths: Optional[set] = None,
):
    """Parse an imported module and load its definitions into state.env with namespace prefixing."""
    path = resolve_import_path(node.module_path, current_dir, is_stdlib=node.is_stdlib)
    if _importing_paths is None:
        _importing_paths = set()

    canon_path = _canonical_import_path(path)
    if canon_path in _importing_paths:
        raise MotifCompilerError(
            f"Circular import detected: '{node.module_path}'",
            line=getattr(node, 'line', None),
            column=getattr(node, 'column', None),
            filepath=getattr(node, 'filepath', None),
        )

    _importing_paths.add(canon_path)
    try:
        with open(path, 'r', encoding='utf-8') as f:
            code = f.read()

        imported_program = parse_motif(code, filepath=path)
        sandbox_state, _ = load_program(
            imported_program,
            collect_errors=False,
            record_initial_events=False,
            _importing_paths=_importing_paths,
        )
    finally:
        _importing_paths.discard(canon_path)

    is_bundled = node.is_stdlib or _is_bundled_stdlib_path(path)
    local_keys = set(sandbox_state.env.keys())
    for name, expr in sandbox_state.env.items():
        prefixed_name = f"{node.alias}.{name}"
        prefix_variable_references(expr, local_keys, node.alias)
        if prefixed_name in state.env:
            raise MotifCompilerError(
                f"Variable/Template '{prefixed_name}' is already defined.",
                line=getattr(node, 'line', None),
                column=getattr(node, 'column', None),
                filepath=getattr(node, 'filepath', None),
            )
        state.env[prefixed_name] = expr
        if is_bundled or name in sandbox_state.stdlib_keys:
            state.stdlib_keys.add(prefixed_name)
