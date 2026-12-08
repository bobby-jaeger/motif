from lark import Lark, Transformer
from fractions import Fraction
from typing import List, Union, Dict, Any

from motif.ast import (
    ProgramNode, ImportNode, DefinitionNode, PipelineNode, EventNode,
    SequenceNode, SuperpositionNode, ChordNode, NoteEventNode,
    RestEventNode, RelativeRestNode, MetadataNode, VariableRefNode,
    FunctionCallNode, ArgNode, LiteralNode, ASTNode, VariableEventNode,
    TemplateDefinitionNode, DurationExprNode
)

class MotifFraction(Fraction):
    def __new__(cls, numerator=0, denominator=None, *, dots: int = 0):
        if isinstance(numerator, str):
            parts = numerator.split('/')
            orig_num = int(parts[0])
            orig_den = int(parts[1]) if len(parts) > 1 else 1
            base = Fraction(orig_num, orig_den)
            if dots > 0:
                val = base * Fraction(2**(dots + 1) - 1, 2**dots)
            else:
                val = base
            self = super().__new__(cls, val.numerator, val.denominator)
            self.orig_num = orig_num
            self.orig_den = orig_den
            self.dots = dots
            return self
        else:
            self = super().__new__(cls, numerator, denominator)
            self.orig_num = self.numerator
            self.orig_den = self.denominator
            self.dots = dots
            return self

# Lark Grammar for the Motif Language
MOTIF_GRAMMAR = """
program        : statement*

?statement     : import_stmt | definition | metadata_block
import_stmt    : "import" STRING "as" IDENTIFIER
               | "import" IDENTIFIER [ "as" IDENTIFIER ]
definition     : IDENTIFIER "=" expression
               | IDENTIFIER "(" [ param_list ] ")" "=" expression
param_list     : param_def ( "," param_def )*
param_def      : IDENTIFIER [ "=" expression ]

expression     : repeat_expr ( "|" function_call )*
?repeat_expr   : base_expr [ "*" repeat_count ]

?base_expr     : sequence
               | superposition
               | chord
               | note_event
               | rest_event
               | variable_event
               | function_call
               | IDENTIFIER -> variable_ref
               | NUMBER -> number_lit
               | STRING -> string_lit
               | FRACTION [ DOTS ] -> fraction_lit

variable_event : IDENTIFIER duration

function_call  : IDENTIFIER "(" [ arg_list ] ")"
arg_list       : call_arg ( "," call_arg )*
call_arg       : IDENTIFIER "=" expression -> kw_arg
               | expression                -> pos_arg

sequence       : "[" [ event_list ] "]"
superposition  : "{" [ event_list ] "}"
chord          : "<" pitch_list ">" [ duration ]

event_list     : event ( "," event )*
event          : expression
?repeat_count  : duration_value

pitch_list     : chord_pitch ( "," chord_pitch )*
chord_pitch    : PITCH | SCALE_DEGREE | NUMBER

pitch_type     : PITCH | SCALE_DEGREE
note_event     : pitch_type [ duration ]
               | NUMBER duration

rest_event     : REST [duration]
               | REL_REST IDENTIFIER

?duration      : dotted_dur
dotted_dur     : (complex_dur | simple_dur) [DOTS]
complex_dur    : ":" duration_value
simple_dur     : "/" duration_value

?duration_value : IDENTIFIER -> variable_ref
                | FRACTION -> fraction_lit
                | NUMBER -> number_lit
                | "(" duration_expr ")"

?duration_expr  : duration_term ( (ADD | SUB) duration_term )*
?duration_term  : duration_factor ( (MUL | DIV) duration_factor )*
?duration_factor : IDENTIFIER -> variable_ref
                 | FRACTION [ DOTS ] -> fraction_lit
                 | NUMBER -> number_lit
                 | "(" duration_expr ")"

ADD : "+"
SUB : "-"
MUL : "*"
DIV : "/"

metadata_block : "metadata" ":" "{" [ meta_list ] "}"
meta_list      : meta_items [ "," ]
meta_items     : meta_item
               | meta_items "," meta_item
meta_item      : IDENTIFIER ":" ( STRING | NUMBER | FRACTION )

// Terminal tokens with priorities to resolve ambiguities
PITCH.2        : /[A-G][#b]?[0-9]?(?![a-zA-Z_])/
SCALE_DEGREE.2 : /[1-9][0-9]*(?:[#b](?:@-?[0-9]+)?|@-?[0-9]+)(?![a-zA-Z0-9_])/
FRACTION.3     : /[0-9]+\\/[0-9]+/
REST.2         : /~/
REL_REST.3     : /~\\/(?=[a-zA-Z_])/
NUMBER         : /-?[0-9]+/
STRING         : /"[^"]*"/
IDENTIFIER     : /[a-zA-Z_][a-zA-Z0-9_]*(?:\\.[a-zA-Z_][a-zA-Z0-9_]*)*/
DOTS           : /\\.+/

%import common.WS
%ignore WS

// Comments support
COMMENT        : /\\/\\/.*/
%ignore COMMENT
"""

class MotifASTTransformer(Transformer):
    def __init__(self, filepath: str = "<string>"):
        super().__init__()
        self.filepath = filepath

    def program(self, statements: list) -> ProgramNode:
        return ProgramNode(statements=statements)

    def import_stmt(self, children) -> ImportNode:
        first = children[0]
        if first.type == 'STRING':
            module_path = str(first)[1:-1]
            alias = str(children[1])
            return ImportNode(module_path=module_path, alias=alias, is_stdlib=False)
        module_name = str(first)
        alias = str(children[1]) if len(children) > 1 and children[1] is not None else module_name.split('.')[-1]
        return ImportNode(module_path=module_name, alias=alias, is_stdlib=True)

    def definition(self, children) -> Union[DefinitionNode, TemplateDefinitionNode]:
        if len(children) == 2:
            name = str(children[0])
            expression = children[1]
            return DefinitionNode(name=name, expression=expression)
        else:
            name = str(children[0])
            param_defs = children[1] if children[1] is not None else []
            params: List[str] = []
            defaults: Dict[str, ASTNode] = {}
            for p_name, p_default in param_defs:
                params.append(p_name)
                if p_default is not None:
                    defaults[p_name] = p_default
            expression = children[2]
            return TemplateDefinitionNode(name=name, params=params, expression=expression, defaults=defaults)

    def param_list(self, children) -> List[tuple]:
        return list(children)

    def param_def(self, children) -> tuple:
        p_name = str(children[0])
        p_default = children[1] if len(children) > 1 else None
        return (p_name, p_default)

    def expression(self, children) -> Union[ASTNode, PipelineNode]:
        if len(children) == 1:
            return children[0]
        return PipelineNode(base_expr=children[0], calls=children[1:])

    def variable_ref(self, children) -> VariableRefNode:
        return VariableRefNode(name=str(children[0]))

    def function_call(self, children) -> FunctionCallNode:
        name = str(children[0])
        args = children[1] if len(children) > 1 and children[1] is not None else []
        return FunctionCallNode(name=name, args=args)

    def arg_list(self, children) -> List[ArgNode]:
        return list(children)

    def kw_arg(self, children) -> ArgNode:
        return ArgNode(name=str(children[0]), value=children[1])

    def pos_arg(self, children) -> ArgNode:
        return ArgNode(name=None, value=children[0])

    def sequence(self, children) -> SequenceNode:
        events = children[0] if children and children[0] is not None else []
        return SequenceNode(events=events)

    def superposition(self, children) -> SuperpositionNode:
        events = children[0] if children and children[0] is not None else []
        return SuperpositionNode(events=events)

    def event_list(self, children) -> List[EventNode]:
        return children

    def repeat_expr(self, children) -> Union[ASTNode, EventNode]:
        expr = children[0]
        if len(children) > 1 and children[1] is not None:
            repeat = children[1]
            if isinstance(repeat, LiteralNode) and isinstance(repeat.value, int):
                repeat = repeat.value
            return EventNode(expression=expr, repeat=repeat)
        return expr

    def event(self, children) -> EventNode:
        expr = children[0]
        if isinstance(expr, EventNode):
            return expr
        return EventNode(expression=expr, repeat=None)

    def chord(self, children) -> ChordNode:
        pitches = children[0]
        duration = children[1] if len(children) > 1 else None
        return ChordNode(pitches=pitches, duration=duration)

    def pitch_list(self, children) -> List[Union[str, int]]:
        return children

    def chord_pitch(self, children) -> Union[str, int]:
        token = children[0]
        val = str(token)
        if token.type == 'PITCH':
            return val
        try:
            return int(val)
        except ValueError:
            return val

    def pitch_type(self, children) -> Union[str, int]:
        token = children[0]
        val = str(token)
        if token.type == 'PITCH':
            return val
        try:
            return int(val)
        except ValueError:
            return val

    def note_event(self, children) -> NoteEventNode:
        pitch = children[0]
        if hasattr(pitch, 'type') and pitch.type == 'NUMBER':
            pitch = int(pitch)
        duration = children[1] if len(children) > 1 else None
        return NoteEventNode(pitch=pitch, duration=duration)

    def rest_event(self, children) -> Union[RestEventNode, RelativeRestNode]:
        first = children[0]
        if first.type == 'REL_REST':
            ref = str(children[1])
            return RelativeRestNode(ref_variable=ref)
        else:
            duration = children[1] if len(children) > 1 else None
            return RestEventNode(duration=duration)

    def complex_dur(self, children) -> ASTNode:
        return children[0]

    def simple_dur(self, children) -> ASTNode:
        return DurationExprNode(op='/', left=LiteralNode(value=1), right=children[0])

    def dotted_dur(self, children) -> ASTNode:
        base = children[0]
        if len(children) > 1 and children[1] is not None:
            dots = len(str(children[1]))
            multiplier = Fraction(2**(dots + 1) - 1, 2**dots)
            return DurationExprNode(op='*', left=base, right=LiteralNode(value=multiplier))
        return base



    def duration_expr(self, children) -> ASTNode:
        if len(children) == 1:
            return children[0]
        node = children[0]
        for i in range(1, len(children), 2):
            node = DurationExprNode(op=str(children[i]), left=node, right=children[i+1])
        return node

    def duration_term(self, children) -> ASTNode:
        if len(children) == 1:
            return children[0]
        node = children[0]
        for i in range(1, len(children), 2):
            node = DurationExprNode(op=str(children[i]), left=node, right=children[i+1])
        return node

    def metadata_block(self, children) -> MetadataNode:
        entries = children[0] if children and children[0] is not None else []
        items: Dict[str, Any] = {}
        duplicates: List[tuple] = []
        for key, val, line, col in entries:
            if key in items:
                duplicates.append((key, line, col))
            else:
                items[key] = val
        node = MetadataNode(items=items)
        node.duplicate_keys = duplicates
        return node

    def meta_list(self, children) -> List[tuple]:
        return children[0] if children and children[0] is not None else []

    def meta_items(self, children) -> List[tuple]:
        if len(children) == 1:
            return [children[0]]
        return children[0] + [children[1]]

    def number_lit(self, children) -> LiteralNode:
        return LiteralNode(value=int(children[0]))

    def string_lit(self, children) -> LiteralNode:
        return LiteralNode(value=str(children[0])[1:-1])

    def fraction_lit(self, children) -> LiteralNode:
        frac_str = str(children[0])
        dots = len(str(children[1])) if len(children) > 1 and children[1] is not None else 0
        return LiteralNode(value=MotifFraction(frac_str, dots=dots))

    def meta_item(self, children) -> tuple:
        key_token = children[0]
        key = str(key_token)
        val_token = children[1]
        if val_token.type == 'STRING':
            val = str(val_token)[1:-1]
        elif val_token.type == 'NUMBER':
            val = int(val_token)
        elif val_token.type == 'FRACTION':
            val = MotifFraction(str(val_token))
        else:
            val = str(val_token)
        return (key, val, getattr(key_token, 'line', None), getattr(key_token, 'column', None))

    def variable_event(self, children) -> VariableEventNode:
        name = str(children[0])
        duration = children[1]
        return VariableEventNode(name=name, duration=duration)

    def _transform_tree(self, tree):
        res = super()._transform_tree(tree)
        if isinstance(res, ASTNode):
            res.filepath = self.filepath
            if not getattr(tree.meta, 'empty', True):
                res.line = getattr(tree.meta, 'line', None)
                res.column = getattr(tree.meta, 'column', None)
        return res

# Create the parser instance
motif_parser = Lark(MOTIF_GRAMMAR, start='program', parser='lalr', propagate_positions=True)

def parse_motif(code: str, filepath: str = "<string>") -> ProgramNode:
    """Parse Motif code and return the abstract syntax tree."""
    parse_tree = motif_parser.parse(code)
    transformer = MotifASTTransformer(filepath=filepath)
    return transformer.transform(parse_tree)
