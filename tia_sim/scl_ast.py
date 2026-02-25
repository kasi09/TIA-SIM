"""
SCL Abstract Syntax Tree - Node definitions for the SCL parser.

All nodes are dataclasses for clean construction and repr.
"""

from dataclasses import dataclass, field
from typing import Any, Optional


# ─── Type Nodes ──────────────────────────────────────────────────────────────

@dataclass
class TypeRef:
    """Reference to a data type (e.g. 'Bool', 'Int', '"UDT_Motor"')."""
    name: str
    is_quoted: bool = False  # True for "UDT_Name" references


@dataclass
class ArrayType:
    """Array type: Array[lower..upper] of element_type."""
    lower: int
    upper: int
    element_type: TypeRef


# ─── Variable Declarations ──────────────────────────────────────────────────

@dataclass
class VarDecl:
    """Single variable declaration."""
    name: str
    data_type: Any  # TypeRef or ArrayType
    initial_value: Any = None  # Literal expression or None
    comment: str = ""


@dataclass
class VarSection:
    """A variable section (VAR_INPUT, VAR_OUTPUT, etc.)."""
    section_type: str  # "Input", "Output", "InOut", "Static", "Temp", "Constant"
    members: list[VarDecl] = field(default_factory=list)


# ─── Expressions ─────────────────────────────────────────────────────────────

@dataclass
class Literal:
    """Literal value: TRUE, 42, 3.14, T#5s, 16#FF, 'hello'."""
    value: Any
    type_hint: str = ""  # "bool", "int", "real", "time", "hex", "string"


@dataclass
class VarRef:
    """Variable reference: #VarName or plain VarName."""
    name: str
    has_hash: bool = False  # True if written as #Name


@dataclass
class QualifiedRef:
    """Quoted block reference: "BlockName"."""
    name: str


@dataclass
class MemberAccess:
    """Member access: expr.member."""
    object: Any  # Expression
    member: str


@dataclass
class ArrayAccess:
    """Array indexing: expr[index]."""
    array: Any  # Expression
    index: Any  # Expression


@dataclass
class BinaryExpr:
    """Binary operation: left op right."""
    op: str  # +, -, *, /, MOD, AND, OR, XOR, =, <>, <, >, <=, >=
    left: Any
    right: Any


@dataclass
class UnaryExpr:
    """Unary operation: NOT expr, -expr."""
    op: str  # NOT, -
    operand: Any


@dataclass
class FunctionCall:
    """Built-in function call: INT_TO_REAL(expr)."""
    name: str
    args: list[Any] = field(default_factory=list)  # positional args


@dataclass
class ParamAssign:
    """Named parameter: Name := expr or Name => expr."""
    name: str
    value: Any  # Expression
    is_output: bool = False  # True for => (output pin)


# ─── Statements ──────────────────────────────────────────────────────────────

@dataclass
class AssignStmt:
    """Assignment: target := value."""
    target: Any  # Expression (VarRef, MemberAccess, ArrayAccess)
    value: Any  # Expression


@dataclass
class FBCallStmt:
    """FB instance call: #Instance(Param := val, ...) or "DB"(...)."""
    instance: Any  # Expression (VarRef or QualifiedRef)
    params: list[ParamAssign] = field(default_factory=list)


@dataclass
class IfStmt:
    """IF condition THEN body [ELSIF ...] [ELSE body] END_IF."""
    condition: Any  # Expression
    then_body: list = field(default_factory=list)
    elsif_list: list = field(default_factory=list)  # list of (condition, body)
    else_body: list = field(default_factory=list)


@dataclass
class ElsIfClause:
    """ELSIF condition THEN body."""
    condition: Any
    body: list = field(default_factory=list)


@dataclass
class CaseStmt:
    """CASE expr OF ... END_CASE."""
    expr: Any  # Expression
    cases: list = field(default_factory=list)  # list of CaseBranch
    else_body: list = field(default_factory=list)


@dataclass
class CaseBranch:
    """Single CASE branch: label1, label2: body."""
    labels: list = field(default_factory=list)  # list of int/ranges
    body: list = field(default_factory=list)


@dataclass
class ForStmt:
    """FOR var := start TO end [BY step] DO body END_FOR."""
    var: str
    start: Any  # Expression
    end: Any  # Expression
    step: Any = None  # Expression or None (default 1)
    body: list = field(default_factory=list)


@dataclass
class WhileStmt:
    """WHILE condition DO body END_WHILE."""
    condition: Any
    body: list = field(default_factory=list)


@dataclass
class RepeatStmt:
    """REPEAT body UNTIL condition END_REPEAT."""
    body: list = field(default_factory=list)
    condition: Any = None


@dataclass
class ReturnStmt:
    """RETURN statement."""
    pass


@dataclass
class ExitStmt:
    """EXIT statement (break from loop)."""
    pass


@dataclass
class ContinueStmt:
    """CONTINUE statement (next loop iteration)."""
    pass


@dataclass
class EmptyStmt:
    """Empty statement (just a semicolon)."""
    pass


# ─── Block Declarations ─────────────────────────────────────────────────────

@dataclass
class FunctionBlockDecl:
    """FUNCTION_BLOCK "Name" ... END_FUNCTION_BLOCK."""
    name: str
    var_sections: list[VarSection] = field(default_factory=list)
    body: list = field(default_factory=list)  # statements
    version: str = ""
    comment: str = ""


@dataclass
class FunctionDecl:
    """FUNCTION "Name" : ReturnType ... END_FUNCTION."""
    name: str
    return_type: Any = None  # TypeRef
    var_sections: list[VarSection] = field(default_factory=list)
    body: list = field(default_factory=list)
    version: str = ""
    comment: str = ""


@dataclass
class OrgBlockDecl:
    """ORGANIZATION_BLOCK "Name" ... END_ORGANIZATION_BLOCK."""
    name: str
    var_sections: list[VarSection] = field(default_factory=list)
    body: list = field(default_factory=list)
    version: str = ""
    comment: str = ""


@dataclass
class DataBlockDecl:
    """DATA_BLOCK "Name" ... END_DATA_BLOCK."""
    name: str
    fb_type: str = ""  # Non-empty for instance DBs (e.g. "FB_MotorControl")
    var_sections: list[VarSection] = field(default_factory=list)
    body: list = field(default_factory=list)  # initial value assignments
    version: str = ""
    comment: str = ""


@dataclass
class TypeDecl:
    """TYPE "Name" STRUCT ... END_STRUCT END_TYPE."""
    name: str
    members: list[VarDecl] = field(default_factory=list)
    version: str = ""
    comment: str = ""


@dataclass
class Program:
    """Top-level: collection of all blocks."""
    blocks: list = field(default_factory=list)  # list of *Decl nodes
