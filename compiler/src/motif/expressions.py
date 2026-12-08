"""Scalar expression evaluators for durations and repeat counts."""

from fractions import Fraction
from typing import Any

from motif.ast import DurationExprNode, LiteralNode, VariableRefNode
from motif.errors import describe_ast_node
from motif.state import State


def evaluate_duration(dur_node: Any, state: State) -> Fraction:
    if dur_node is None:
        return state.duration
    if isinstance(dur_node, Fraction):
        return dur_node
    if isinstance(dur_node, LiteralNode):
        val = dur_node.value
        if isinstance(val, (int, Fraction)):
            return Fraction(val)
        raise ValueError(f"Invalid duration literal value: {val}")
    if isinstance(dur_node, VariableRefNode):
        if dur_node.name in state.evaluating:
            raise ValueError(f"Circular reference detected for variable: {dur_node.name}")
        if dur_node.name not in state.env:
            raise NameError(f"Duration variable '{dur_node.name}' is not defined.")
        val_expr = state.env[dur_node.name]
        state.evaluating.add(dur_node.name)
        try:
            return evaluate_duration(val_expr, state)
        finally:
            state.evaluating.remove(dur_node.name)
    if isinstance(dur_node, DurationExprNode):
        left_val = evaluate_duration(dur_node.left, state)
        right_val = evaluate_duration(dur_node.right, state)
        if dur_node.op == '+':
            return left_val + right_val
        elif dur_node.op == '-':
            return left_val - right_val
        elif dur_node.op == '*':
            return left_val * right_val
        elif dur_node.op == '/':
            if right_val == 0:
                raise ZeroDivisionError("Division by zero in duration expression")
            return left_val / right_val
        else:
            raise ValueError(f"Unknown duration operator: {dur_node.op}")
    raise TypeError(
        f"Expected a duration value (number, fraction, or duration expression), but got {describe_ast_node(dur_node)}."
    )


def _evaluate_repeat_expr(repeat_node: Any, state: State) -> int:
    if repeat_node is None:
        return 1
    if isinstance(repeat_node, int):
        return repeat_node
    if isinstance(repeat_node, LiteralNode):
        val = repeat_node.value
        if isinstance(val, int):
            return val
        if isinstance(val, Fraction) and val.denominator == 1:
            return val.numerator
        raise ValueError(f"Invalid repeat literal value: {val}")
    if isinstance(repeat_node, VariableRefNode):
        if repeat_node.name in state.evaluating:
            raise ValueError(f"Circular reference detected for variable: {repeat_node.name}")
        if repeat_node.name not in state.env:
            raise NameError(f"Variable/parameter '{repeat_node.name}' is not defined.")
        val_expr = state.env[repeat_node.name]
        state.evaluating.add(repeat_node.name)
        try:
            return _evaluate_repeat_expr(val_expr, state)
        finally:
            state.evaluating.remove(repeat_node.name)
    if isinstance(repeat_node, DurationExprNode):
        left_val = _evaluate_repeat_expr(repeat_node.left, state)
        right_val = _evaluate_repeat_expr(repeat_node.right, state)
        if repeat_node.op == '+':
            return left_val + right_val
        elif repeat_node.op == '-':
            return left_val - right_val
        elif repeat_node.op == '*':
            return left_val * right_val
        elif repeat_node.op == '/':
            if right_val == 0:
                raise ZeroDivisionError("Division by zero in repeat expression")
            return left_val // right_val
        else:
            raise ValueError(f"Unknown repeat operator: {repeat_node.op}")
    raise TypeError(
        f"Expected an integer repeat count, but got {describe_ast_node(repeat_node)}."
    )


def evaluate_repeat(repeat_node: Any, state: State) -> int:
    result = _evaluate_repeat_expr(repeat_node, state)
    if result < 0:
        raise ValueError(f"Repeat count must be non-negative, got {result}")
    return result
