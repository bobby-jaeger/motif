"""Compiler error types and human-readable diagnostic formatting for Motif."""

from fractions import Fraction
from typing import Any, Optional

from lark.exceptions import UnexpectedCharacters, UnexpectedInput, UnexpectedToken

from motif.ast import (
    ASTNode,
    ChordNode,
    DurationExprNode,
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

_TOKEN_LABELS = {
    "$END": "end of file",
    "LPAR": "'('",
    "RPAR": "')'",
    "LSQB": "'['",
    "RSQB": "']'",
    "LBRACE": "'{'",
    "RBRACE": "'}'",
    "LESSTHAN": "'<'",
    "MORETHAN": "'>'",
    "EQUAL": "'='",
    "COMMA": "','",
    "COLON": "':'",
    "SLASH": "'/'",
    "STAR": "'*'",
    "VBAR": "'|'",
    "ADD": "'+'",
    "SUB": "'-'",
    "MUL": "'*'",
    "DIV": "'/'",
    "PITCH": "a pitch",
    "SCALE_DEGREE": "a scale degree",
    "FRACTION": "a fraction",
    "REST": "'~'",
    "REL_REST": "'~/'",
    "NUMBER": "a number",
    "STRING": "a string",
    "IDENTIFIER": "an identifier",
    "DOTS": "'.'",
    "IMPORT": "'import'",
    "AS": "'as'",
    "METADATA": "'metadata'",
}

_EXPR_STARTERS = frozenset({
    "LSQB",
    "LBRACE",
    "LESSTHAN",
    "PITCH",
    "SCALE_DEGREE",
    "REST",
    "REL_REST",
    "IDENTIFIER",
    "NUMBER",
    "STRING",
    "FRACTION",
})

_EXPR_CORE_SUBSET = frozenset({"LSQB", "LBRACE", "PITCH", "IDENTIFIER"})


def describe_ast_node(node: Any) -> str:
    """Return a concise, plain-English description of an AST node or value."""
    if isinstance(node, SequenceNode):
        return "a sequence"
    if isinstance(node, SuperpositionNode):
        return "a superposition"
    if isinstance(node, ChordNode):
        return "a chord"
    if isinstance(node, NoteEventNode):
        return "a note"
    if isinstance(node, (RestEventNode, RelativeRestNode)):
        return "a rest"
    if isinstance(node, PipelineNode):
        return "a pipeline expression"
    if isinstance(node, FunctionCallNode):
        return f"a call to '{node.name}()'"
    if isinstance(node, TemplateDefinitionNode):
        return f"template '{node.name}'"
    if isinstance(node, DurationExprNode):
        return "a duration expression"
    if isinstance(node, VariableRefNode):
        return f"variable '{node.name}'"
    if isinstance(node, VariableEventNode):
        return f"variable '{node.name}' with duration"
    if isinstance(node, LiteralNode):
        val = node.value
        if isinstance(val, Fraction):
            orig_num = getattr(val, "orig_num", val.numerator)
            orig_den = getattr(val, "orig_den", val.denominator)
            return f"fraction {orig_num}/{orig_den}"
        return repr(val)
    if isinstance(node, ASTNode):
        return type(node).__name__
    return type(node).__name__


def _format_expected_tokens(expected_tokens: Any) -> str:
    if not expected_tokens:
        return ""
    expected_set = set(expected_tokens)
    labels = []
    if _EXPR_CORE_SUBSET.issubset(expected_set):
        labels.append("an expression")
        remaining = sorted(t for t in expected_set if t not in _EXPR_STARTERS)
    else:
        remaining = sorted(expected_set)

    for tok in remaining:
        label = _TOKEN_LABELS.get(tok, tok.lower())
        if label not in labels:
            labels.append(label)

    if not labels:
        return ""
    if len(labels) == 1:
        return f" Expected {labels[0]}."
    if len(labels) <= 6:
        return f" Expected {', '.join(labels[:-1])}, or {labels[-1]}."
    return f" Expected {', '.join(labels[:6])}, ..."


def format_parse_error(exc: Exception) -> str:
    """Format a Lark parse exception into a concise, readable syntax error message."""
    if isinstance(exc, UnexpectedToken):
        token = getattr(exc, "token", None)
        tok_type = getattr(token, "type", "")
        tok_val = str(token) if token is not None else ""
        line = getattr(exc, "line", None)
        col = getattr(exc, "column", None)
        loc = f" at line {line}, column {col}" if line is not None and col is not None else ""

        if tok_type == "$END" or not tok_val:
            head = f"Unexpected end of input{loc}."
        else:
            head = f"Unexpected token '{tok_val}'{loc}."

        expected = getattr(exc, "accepts", None) or getattr(exc, "expected", None)
        return head + _format_expected_tokens(expected)

    if isinstance(exc, UnexpectedCharacters):
        ch = getattr(exc, "char", "")
        line = getattr(exc, "line", None)
        col = getattr(exc, "column", None)
        loc = f" at line {line}, column {col}" if line is not None and col is not None else ""
        msg = f"Unexpected character '{ch}'{loc}."
        if ch == "#":
            msg += " Note: '#' is only valid for sharp accidentals; use '//' for comments."
        return msg

    if isinstance(exc, UnexpectedInput):
        line = getattr(exc, "line", None)
        col = getattr(exc, "column", None)
        loc = f" at line {line}, column {col}" if line is not None and col is not None else ""
        return f"Syntax error{loc}."

    return str(exc)


class MotifCompilerError(Exception):
    def __init__(
        self,
        message: str,
        line: Optional[int] = None,
        column: Optional[int] = None,
        filepath: Optional[str] = None,
        length: Optional[int] = None,
        severity: str = "error",
    ):
        super().__init__(message)
        self.message = message
        self.line = line
        self.column = column
        self.filepath = filepath
        self.length = length
        self.severity = severity

    def __str__(self):
        loc = []
        if self.filepath is not None:
            loc.append(f"File '{self.filepath}'")
        if self.line is not None:
            loc.append(f"Line {self.line}")
        if self.column is not None:
            loc.append(f"Column {self.column}")
        if loc:
            return f"{', '.join(loc)}: {self.message}"
        return self.message
