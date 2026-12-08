from dataclasses import dataclass, field, fields
from typing import List, Optional, Tuple, Union, Dict, Any
from fractions import Fraction

class ASTNode:
    line: Optional[int] = None
    column: Optional[int] = None
    filepath: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Recursively convert the AST node to a JSON-serializable dictionary for display."""
        result = {"type": self.__class__.__name__}
        for f in fields(self):
            val = getattr(self, f.name)
            result[f.name] = self._serialize_value(val)
        return result

    def _serialize_value(self, val: Any) -> Any:
        if isinstance(val, ASTNode):
            return val.to_dict()
        elif isinstance(val, list):
            return [self._serialize_value(item) for item in val]
        elif isinstance(val, dict):
            return {k: self._serialize_value(v) for k, v in val.items()}
        elif isinstance(val, Fraction):
            return f"{val.numerator}/{val.denominator}"
        return val

@dataclass
class ProgramNode(ASTNode):
    statements: List[ASTNode]

@dataclass
class ImportNode(ASTNode):
    module_path: str
    alias: str
    is_stdlib: bool = False

@dataclass
class DefinitionNode(ASTNode):
    name: str
    expression: ASTNode

@dataclass
class PipelineNode(ASTNode):
    base_expr: ASTNode
    calls: List['FunctionCallNode'] = field(default_factory=list)

@dataclass
class EventNode(ASTNode):
    expression: ASTNode
    repeat: Optional[Union[int, ASTNode]] = None

@dataclass
class SequenceNode(ASTNode):
    events: List[EventNode]

@dataclass
class SuperpositionNode(ASTNode):
    events: List[EventNode]

@dataclass
class ChordNode(ASTNode):
    pitches: List[Union[str, int]]  # PITCH (str) or SCALE_DEGREE (int)
    duration: Optional[Union[Fraction, ASTNode]] = None

@dataclass
class NoteEventNode(ASTNode):
    pitch: Union[str, int]  # PITCH (str) or SCALE_DEGREE (int)
    duration: Optional[Union[Fraction, ASTNode]] = None

@dataclass
class RestEventNode(ASTNode):
    duration: Optional[Union[Fraction, ASTNode]] = None

@dataclass
class RelativeRestNode(ASTNode):
    ref_variable: str

@dataclass
class MetadataNode(ASTNode):
    items: Dict[str, Any]

    def __post_init__(self):
        self.duplicate_keys: List[Tuple[str, Optional[int], Optional[int]]] = []

@dataclass
class VariableRefNode(ASTNode):
    name: str

@dataclass
class FunctionCallNode(ASTNode):
    name: str
    args: List['ArgNode']

@dataclass
class ArgNode(ASTNode):
    name: Optional[str]
    value: ASTNode

@dataclass
class LiteralNode(ASTNode):
    value: Union[int, str, Fraction]
    frozen_octave: Optional[int] = None

@dataclass
class VariableEventNode(ASTNode):
    name: str
    duration: Union[Fraction, ASTNode]


@dataclass
class TemplateDefinitionNode(ASTNode):
    name: str
    params: List[str]
    expression: ASTNode
    defaults: Dict[str, ASTNode] = field(default_factory=dict)


@dataclass
class DurationExprNode(ASTNode):
    op: str
    left: Union[Fraction, int, ASTNode]
    right: Union[Fraction, int, ASTNode]

