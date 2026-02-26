"""
SCL Abstract Syntax Tree - Node definitions for the SCL parser.

All nodes are dataclasses for clean construction and repr.
Every executable node carries line/col for error reporting.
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


@dataclass
class MultiDimArrayType:
    """Multi-dimensional array: ARRAY[l1..u1, l2..u2] OF elem_type."""
    dims: list  # list of (lower, upper) tuples
    element_type: TypeRef


@dataclass
class EnumDecl:
    """ENUM type declaration: TYPE "Name" : (Val1, Val2, ...) := Default; END_TYPE."""
    name: str
    members: list  # list of str (member names in order)
    default_value: str = ""  # name of default member (or "")
    version: str = ""
    comment: str = ""
    line: int = 0
    col: int = 0


class PlcArray(list):
    """Array with declared lower-bound offset.

    Subclasses list so isinstance(v, list) remains True everywhere.
    Indexing uses the declared lower bound automatically.
    """
    def __init__(self, lower: int, data: list):
        super().__init__(data)
        self._lower = lower

    def __getitem__(self, idx):
        if isinstance(idx, tuple):
            # Multi-dim: (i, j) → flattened index (handled by MultiDimPlcArray)
            raise IndexError("Use MultiDimPlcArray for multi-dimensional access")
        return super().__getitem__(idx - self._lower)

    def __setitem__(self, idx, value):
        if isinstance(idx, tuple):
            raise IndexError("Use MultiDimPlcArray for multi-dimensional access")
        super().__setitem__(idx - self._lower, value)

    def in_bounds(self, idx: int) -> bool:
        raw = idx - self._lower
        return 0 <= raw < len(self)

    @property
    def lower(self) -> int:
        return self._lower

    @property
    def upper(self) -> int:
        return self._lower + len(self) - 1

    def __repr__(self) -> str:
        return f"PlcArray({self._lower}..{self.upper}, {list(self)})"


class MultiDimPlcArray(list):
    """Flattened multi-dimensional array with per-dimension lower bounds."""
    def __init__(self, dims: list, data: list):
        super().__init__(data)
        self._dims = dims  # list of (lower, upper)
        self._strides = self._compute_strides()

    def _compute_strides(self):
        strides = []
        stride = 1
        for lo, hi in reversed(self._dims):
            strides.insert(0, stride)
            stride *= (hi - lo + 1)
        return strides

    def _flat_index(self, indices):
        if len(indices) != len(self._dims):
            raise IndexError(f"Expected {len(self._dims)} indices, got {len(indices)}")
        flat = 0
        for (lo, _hi), stride, idx in zip(self._dims, self._strides, indices):
            flat += (idx - lo) * stride
        return flat

    def __getitem__(self, idx):
        if isinstance(idx, tuple):
            return super().__getitem__(self._flat_index(idx))
        return super().__getitem__(idx)

    def __setitem__(self, idx, value):
        if isinstance(idx, tuple):
            super().__setitem__(self._flat_index(idx), value)
        else:
            super().__setitem__(idx, value)

    def in_bounds(self, *indices) -> bool:
        try:
            self._flat_index(indices)
            return True
        except (IndexError, ValueError):
            return False

    @property
    def dims(self):
        return self._dims

    def __repr__(self) -> str:
        dim_str = ", ".join(f"{lo}..{hi}" for lo, hi in self._dims)
        return f"MultiDimPlcArray([{dim_str}], {list(self)})"


# ─── Variable Declarations ──────────────────────────────────────────────────

@dataclass
class VarDecl:
    """Single variable declaration."""
    name: str
    data_type: Any  # TypeRef or ArrayType
    initial_value: Any = None  # Literal expression or None
    comment: str = ""
    line: int = 0
    col: int = 0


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
    line: int = 0
    col: int = 0


@dataclass
class VarRef:
    """Variable reference: #VarName or plain VarName."""
    name: str
    has_hash: bool = False  # True if written as #Name
    line: int = 0
    col: int = 0


@dataclass
class QualifiedRef:
    """Quoted block reference: "BlockName"."""
    name: str
    line: int = 0
    col: int = 0


@dataclass
class MemberAccess:
    """Member access: expr.member."""
    object: Any  # Expression
    member: str
    line: int = 0
    col: int = 0


@dataclass
class ArrayAccess:
    """Array indexing: expr[index]."""
    array: Any  # Expression
    index: Any  # Expression
    line: int = 0
    col: int = 0


@dataclass
class BinaryExpr:
    """Binary operation: left op right."""
    op: str  # +, -, *, /, MOD, AND, OR, XOR, =, <>, <, >, <=, >=
    left: Any
    right: Any
    line: int = 0
    col: int = 0


@dataclass
class UnaryExpr:
    """Unary operation: NOT expr, -expr."""
    op: str  # NOT, -
    operand: Any
    line: int = 0
    col: int = 0


@dataclass
class FunctionCall:
    """Built-in function call: INT_TO_REAL(expr)."""
    name: str
    args: list[Any] = field(default_factory=list)  # positional args
    line: int = 0
    col: int = 0


@dataclass
class ParamAssign:
    """Named parameter: Name := expr or Name => expr."""
    name: str
    value: Any  # Expression
    is_output: bool = False  # True for => (output pin)
    line: int = 0
    col: int = 0


# ─── Statements ──────────────────────────────────────────────────────────────

@dataclass
class AssignStmt:
    """Assignment: target := value."""
    target: Any  # Expression (VarRef, MemberAccess, ArrayAccess)
    value: Any  # Expression
    line: int = 0
    col: int = 0


@dataclass
class FBCallStmt:
    """FB instance call: #Instance(Param := val, ...) or "DB"(...)."""
    instance: Any  # Expression (VarRef or QualifiedRef)
    params: list[ParamAssign] = field(default_factory=list)
    line: int = 0
    col: int = 0


@dataclass
class IfStmt:
    """IF condition THEN body [ELSIF ...] [ELSE body] END_IF."""
    condition: Any  # Expression
    then_body: list = field(default_factory=list)
    elsif_list: list = field(default_factory=list)  # list of ElsIfClause
    else_body: list = field(default_factory=list)
    line: int = 0
    col: int = 0


@dataclass
class ElsIfClause:
    """ELSIF condition THEN body."""
    condition: Any
    body: list = field(default_factory=list)
    line: int = 0
    col: int = 0


@dataclass
class CaseStmt:
    """CASE expr OF ... END_CASE."""
    expr: Any  # Expression
    cases: list = field(default_factory=list)  # list of CaseBranch
    else_body: list = field(default_factory=list)
    line: int = 0
    col: int = 0


@dataclass
class CaseBranch:
    """Single CASE branch: label1, label2: body."""
    labels: list = field(default_factory=list)  # list of int/ranges
    body: list = field(default_factory=list)
    line: int = 0
    col: int = 0


@dataclass
class ForStmt:
    """FOR var := start TO end [BY step] DO body END_FOR."""
    var: str
    start: Any  # Expression
    end: Any  # Expression
    step: Any = None  # Expression or None (default 1)
    body: list = field(default_factory=list)
    line: int = 0
    col: int = 0


@dataclass
class WhileStmt:
    """WHILE condition DO body END_WHILE."""
    condition: Any
    body: list = field(default_factory=list)
    line: int = 0
    col: int = 0


@dataclass
class RepeatStmt:
    """REPEAT body UNTIL condition END_REPEAT."""
    body: list = field(default_factory=list)
    condition: Any = None
    line: int = 0
    col: int = 0


@dataclass
class ReturnStmt:
    """RETURN statement."""
    line: int = 0
    col: int = 0


@dataclass
class ExitStmt:
    """EXIT statement (break from loop)."""
    line: int = 0
    col: int = 0


@dataclass
class ContinueStmt:
    """CONTINUE statement (next loop iteration)."""
    line: int = 0
    col: int = 0


@dataclass
class EmptyStmt:
    """Empty statement (just a semicolon)."""
    line: int = 0
    col: int = 0


# ─── Block Declarations ─────────────────────────────────────────────────────

@dataclass
class FunctionBlockDecl:
    """FUNCTION_BLOCK "Name" ... END_FUNCTION_BLOCK."""
    name: str
    var_sections: list[VarSection] = field(default_factory=list)
    body: list = field(default_factory=list)  # statements
    version: str = ""
    comment: str = ""
    line: int = 0
    col: int = 0


@dataclass
class FunctionDecl:
    """FUNCTION "Name" : ReturnType ... END_FUNCTION."""
    name: str
    return_type: Any = None  # TypeRef
    var_sections: list[VarSection] = field(default_factory=list)
    body: list = field(default_factory=list)
    version: str = ""
    comment: str = ""
    line: int = 0
    col: int = 0


@dataclass
class OrgBlockDecl:
    """ORGANIZATION_BLOCK "Name" ... END_ORGANIZATION_BLOCK."""
    name: str
    var_sections: list[VarSection] = field(default_factory=list)
    body: list = field(default_factory=list)
    version: str = ""
    comment: str = ""
    line: int = 0
    col: int = 0


@dataclass
class DataBlockDecl:
    """DATA_BLOCK "Name" ... END_DATA_BLOCK."""
    name: str
    fb_type: str = ""  # Non-empty for instance DBs (e.g. "FB_MotorControl")
    var_sections: list[VarSection] = field(default_factory=list)
    body: list = field(default_factory=list)  # initial value assignments
    version: str = ""
    comment: str = ""
    line: int = 0
    col: int = 0


@dataclass
class TypeDecl:
    """TYPE "Name" STRUCT ... END_STRUCT END_TYPE."""
    name: str
    members: list[VarDecl] = field(default_factory=list)
    version: str = ""
    comment: str = ""
    line: int = 0
    col: int = 0


@dataclass
class Program:
    """Top-level: collection of all blocks."""
    blocks: list = field(default_factory=list)  # list of *Decl nodes
