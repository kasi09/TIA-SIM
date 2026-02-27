"""
SCL Interpreter - Tree-walking interpreter that executes AST nodes.

Handles variable scoping, FB/FC call semantics, built-in function blocks,
type conversions, and all SCL control flow constructs.
"""

import math
from typing import Any, Optional
from .scl_ast import *
from .plc_types import default_value, parse_time_literal, convert, CONVERSIONS
from .plc_builtins import is_builtin_fb, create_builtin_fb, BuiltinFB


# ─── Built-in SCL Functions ──────────────────────────────────────────────────

def _bf_concat(args):
    return str(args[0]) + str(args[1]) if len(args) >= 2 else str(args[0]) if args else ""

def _bf_len(args):
    return len(str(args[0])) if args else 0

def _bf_find(args):
    if len(args) >= 2:
        pos = str(args[0]).find(str(args[1]))
        return pos + 1 if pos >= 0 else 0  # SCL: 1-based, 0 = not found
    return 0

def _bf_left(args):
    return str(args[0])[:int(args[1])] if len(args) >= 2 else ""

def _bf_right(args):
    return str(args[0])[-int(args[1]):] if len(args) >= 2 else ""

def _bf_mid(args):
    if len(args) >= 3:
        s = str(args[0])
        pos = int(args[1]) - 1  # 1-based
        length = int(args[2])
        return s[pos:pos + length]
    return ""

def _bf_replace(args):
    if len(args) >= 4:
        s = str(args[0])
        pos = int(args[1]) - 1
        length = int(args[2])
        replacement = str(args[3])
        return s[:pos] + replacement + s[pos + length:]
    return str(args[0]) if args else ""

def _bf_delete(args):
    if len(args) >= 3:
        s = str(args[0])
        pos = int(args[1]) - 1
        length = int(args[2])
        return s[:pos] + s[pos + length:]
    return str(args[0]) if args else ""

def _bf_insert(args):
    if len(args) >= 3:
        s = str(args[0])
        pos = int(args[1]) - 1
        ins = str(args[2])
        return s[:pos] + ins + s[pos:]
    return str(args[0]) if args else ""

BUILTIN_FUNCTIONS = {
    # String functions
    "CONCAT": _bf_concat,
    "LEN": _bf_len,
    "FIND": _bf_find,
    "LEFT": _bf_left,
    "RIGHT": _bf_right,
    "MID": _bf_mid,
    "REPLACE": _bf_replace,
    "DELETE": _bf_delete,
    "INSERT": _bf_insert,
    "CHAR_TO_INT": lambda a: ord(str(a[0])[0]) if a and str(a[0]) else 0,
    # Math functions
    "ABS": lambda a: abs(a[0]) if a else 0,
    "MIN": lambda a: min(a[0], a[1]) if len(a) >= 2 else (a[0] if a else 0),
    "MAX": lambda a: max(a[0], a[1]) if len(a) >= 2 else (a[0] if a else 0),
    "LIMIT": lambda a: max(a[0], min(a[1], a[2])) if len(a) >= 3 else (a[0] if a else 0),
    "SQRT": lambda a: math.sqrt(float(a[0])) if a else 0.0,
    "SQR": lambda a: float(a[0]) ** 2 if a else 0.0,
    "TRUNC": lambda a: int(float(a[0])) if a else 0,
    "ROUND": lambda a: int(round(float(a[0]))) if a else 0,
    "CEIL": lambda a: int(math.ceil(float(a[0]))) if a else 0,
    "FLOOR": lambda a: int(math.floor(float(a[0]))) if a else 0,
    "SIN": lambda a: math.sin(float(a[0])) if a else 0.0,
    "COS": lambda a: math.cos(float(a[0])) if a else 0.0,
    "TAN": lambda a: math.tan(float(a[0])) if a else 0.0,
    "ASIN": lambda a: math.asin(float(a[0])) if a else 0.0,
    "ACOS": lambda a: math.acos(float(a[0])) if a else 0.0,
    "ATAN": lambda a: math.atan(float(a[0])) if a else 0.0,
    "LN": lambda a: math.log(float(a[0])) if a else 0.0,
    "EXP": lambda a: math.exp(float(a[0])) if a else 0.0,
    # Misc functions
    "MOVE": lambda a: a[0] if a else 0,
    "SEL": lambda a: a[2] if (len(a) >= 3 and a[0]) else (a[1] if len(a) >= 2 else 0),
    "MUX": lambda a: a[int(a[0]) + 1] if (a and 0 <= int(a[0]) < len(a) - 1) else 0,
}


class SclRuntimeError(Exception):
    """Runtime error with source location information."""
    def __init__(self, block_name: str = "", line: int = 0, col: int = 0, message: str = ""):
        self.block_name = block_name
        self.line = line
        self.col = col
        self.message = message
        super().__init__(f"{message} [{block_name}:{line}:{col}]")


class BreakSignal(Exception):
    """Signal for EXIT (break from loop)."""
    pass


class ContinueSignal(Exception):
    """Signal for CONTINUE (next loop iteration)."""
    pass


class ReturnSignal(Exception):
    """Signal for RETURN statement."""
    def __init__(self, value: Any = None):
        self.value = value


class Scope:
    """Variable scope for a block execution."""

    def __init__(self, name: str = "", parent=None):
        self.name = name
        self.parent = parent  # For nested scopes (not used currently)
        self.variables: dict[str, Any] = {}

    def get(self, name: str) -> Any:
        if name in self.variables:
            return self.variables[name]
        if self.parent:
            return self.parent.get(name)
        return None

    def set(self, name: str, value: Any):
        self.variables[name] = value

    def has(self, name: str) -> bool:
        return name in self.variables or (self.parent and self.parent.has(name))


class DebugContext:
    """Debugger state shared between interpreter and runtime."""

    def __init__(self):
        self.breakpoints: dict[str, set] = {}  # block_name -> {line, ...}
        self.call_stack: list[dict] = []        # [{"block": name, "line": n}, ...]
        self.step_mode: str = "run"             # "run" | "step_over" | "step_into"
        self.halted: bool = False
        self._step_depth: int = 0              # call depth at step-over trigger

    def set_breakpoint(self, block: str, line: int):
        self.breakpoints.setdefault(block, set()).add(line)

    def clear_breakpoint(self, block: str, line: int):
        if block in self.breakpoints:
            self.breakpoints[block].discard(line)

    def clear_all(self):
        self.breakpoints.clear()

    def is_breakpoint(self, block: str, line: int) -> bool:
        return line in self.breakpoints.get(block, set())

    def push_frame(self, block: str, line: int = 0):
        self.call_stack.append({"block": block, "line": line})

    def pop_frame(self):
        if self.call_stack:
            self.call_stack.pop()

    def update_frame_line(self, line: int):
        if self.call_stack:
            self.call_stack[-1]["line"] = line

    def to_dict(self) -> dict:
        return {
            "halted": self.halted,
            "step_mode": self.step_mode,
            "call_stack": list(self.call_stack),
            "breakpoints": {k: sorted(v) for k, v in self.breakpoints.items()},
        }


class Interpreter:
    """Executes SCL AST against a PLC runtime."""

    def __init__(self, runtime):
        """
        Args:
            runtime: PlcRuntime instance providing blocks, DBs, memory
        """
        self.runtime = runtime
        self.debug: DebugContext | None = None  # set by runtime when debugger active

    # ── Block Execution ──────────────────────────────────────────────────────

    def execute_ob(self, ob_name: str):
        """Execute an Organization Block (main program entry)."""
        block = self.runtime.get_block(ob_name)
        if not block or not isinstance(block, OrgBlockDecl):
            return

        scope = Scope(name=ob_name)
        self._init_temp_vars(block.var_sections, scope)

        if self.debug:
            self.debug.call_stack.clear()
            self.debug.push_frame(ob_name, 0)
        try:
            self._execute_body(block.body, scope)
        except ReturnSignal:
            pass
        finally:
            if self.debug:
                self.debug.pop_frame()

    def execute_fb(self, fb_name: str, instance_name: str,
                   input_params: dict, output_refs: dict = None) -> dict:
        """Execute a Function Block with an instance DB.

        Args:
            fb_name: FB definition name
            instance_name: Instance DB name
            input_params: Input parameter values
            output_refs: Output parameter references (for => syntax)

        Returns:
            Dict of output values
        """
        block = self.runtime.get_block(fb_name)
        if not block or not isinstance(block, FunctionBlockDecl):
            return {}

        # Get or create instance data
        instance = self.runtime.get_db(instance_name)
        if instance is None:
            instance = self._create_instance(block)
            self.runtime.set_db(instance_name, instance)

        # Create scope from instance data
        scope = Scope(name=instance_name)
        scope.variables = dict(instance)

        # Apply input parameters
        for name, value in input_params.items():
            scope.set(name, value)

        # Init temp vars
        self._init_temp_vars(block.var_sections, scope, only_temp=True)

        # Execute
        if self.debug:
            self.debug.push_frame(instance_name, 0)
        try:
            self._execute_body(block.body, scope)
        except ReturnSignal:
            pass
        finally:
            if self.debug:
                self.debug.pop_frame()

        # Save instance data back (exclude temp vars)
        temp_names = set()
        for section in block.var_sections:
            if section.section_type == "Temp":
                for v in section.members:
                    temp_names.add(v.name)

        for key, val in scope.variables.items():
            if key not in temp_names:
                instance[key] = val

        self.runtime.set_db(instance_name, instance)

        # Collect outputs
        outputs = {}
        for section in block.var_sections:
            if section.section_type in ("Output", "InOut"):
                for v in section.members:
                    outputs[v.name] = scope.get(v.name)

        return outputs

    def execute_fc(self, fc_name: str, input_params: dict) -> Any:
        """Execute a Function (no persistent state).

        Returns:
            Return value (or None for Void)
        """
        block = self.runtime.get_block(fc_name)
        if not block or not isinstance(block, FunctionDecl):
            return None

        scope = Scope(name=fc_name)
        self._init_vars(block.var_sections, scope)

        # Apply input parameters
        for name, value in input_params.items():
            scope.set(name, value)

        # Initialize return value variable
        if block.return_type:
            type_name = block.return_type.name if isinstance(block.return_type, TypeRef) else str(block.return_type)
            scope.set(fc_name, default_value(type_name) or 0)

        if self.debug:
            self.debug.push_frame(fc_name, 0)
        try:
            self._execute_body(block.body, scope)
        except ReturnSignal:
            pass
        finally:
            if self.debug:
                self.debug.pop_frame()

        return scope.get(fc_name)

    # ── Variable Initialization ──────────────────────────────────────────────

    def _create_instance(self, block: FunctionBlockDecl) -> dict:
        """Create initial instance data for an FB."""
        data = {}
        for section in block.var_sections:
            if section.section_type == "Temp":
                continue
            for v in section.members:
                if isinstance(v.data_type, ArrayType):
                    size = v.data_type.upper - v.data_type.lower + 1
                    elem_default = default_value(v.data_type.element_type.name) or 0
                    data[v.name] = PlcArray(v.data_type.lower, [elem_default] * size)
                elif isinstance(v.data_type, MultiDimArrayType):
                    total = 1
                    for lo, hi in v.data_type.dims:
                        total *= (hi - lo + 1)
                    elem_default = default_value(v.data_type.element_type.name) or 0
                    data[v.name] = MultiDimPlcArray(v.data_type.dims, [elem_default] * total)
                else:
                    type_name = v.data_type.name if isinstance(v.data_type, TypeRef) else str(v.data_type)
                    if is_builtin_fb(type_name):
                        data[v.name] = create_builtin_fb(type_name)
                    elif v.initial_value is not None:
                        data[v.name] = self._eval_literal(v.initial_value)
                    else:
                        data[v.name] = default_value(type_name) or 0
        return data

    def _init_vars(self, sections: list[VarSection], scope: Scope):
        """Initialize all variables from var sections."""
        for section in sections:
            for v in section.members:
                if scope.has(v.name):
                    continue
                if isinstance(v.data_type, ArrayType):
                    size = v.data_type.upper - v.data_type.lower + 1
                    elem_default = default_value(v.data_type.element_type.name) or 0
                    scope.set(v.name, PlcArray(v.data_type.lower, [elem_default] * size))
                elif isinstance(v.data_type, MultiDimArrayType):
                    total = 1
                    for lo, hi in v.data_type.dims:
                        total *= (hi - lo + 1)
                    elem_default = default_value(v.data_type.element_type.name) or 0
                    scope.set(v.name, MultiDimPlcArray(v.data_type.dims, [elem_default] * total))
                else:
                    type_name = v.data_type.name if isinstance(v.data_type, TypeRef) else str(v.data_type)
                    if is_builtin_fb(type_name):
                        scope.set(v.name, create_builtin_fb(type_name))
                    elif v.initial_value is not None:
                        scope.set(v.name, self._eval_literal(v.initial_value))
                    else:
                        scope.set(v.name, default_value(type_name) or 0)

    def _init_temp_vars(self, sections: list[VarSection], scope: Scope,
                        only_temp: bool = False):
        """Initialize temp variables (and optionally all)."""
        for section in sections:
            if only_temp and section.section_type != "Temp":
                continue
            for v in section.members:
                if isinstance(v.data_type, ArrayType):
                    size = v.data_type.upper - v.data_type.lower + 1
                    elem_default = default_value(v.data_type.element_type.name) or 0
                    scope.set(v.name, PlcArray(v.data_type.lower, [elem_default] * size))
                elif isinstance(v.data_type, MultiDimArrayType):
                    total = 1
                    for lo, hi in v.data_type.dims:
                        total *= (hi - lo + 1)
                    elem_default = default_value(v.data_type.element_type.name) or 0
                    scope.set(v.name, MultiDimPlcArray(v.data_type.dims, [elem_default] * total))
                else:
                    type_name = v.data_type.name if isinstance(v.data_type, TypeRef) else str(v.data_type)
                    scope.set(v.name, default_value(type_name) or 0)

    # ── Body Execution ───────────────────────────────────────────────────────

    def _execute_body(self, stmts: list, scope: Scope):
        for stmt in stmts:
            if isinstance(stmt, list):
                # From REGION blocks that return lists
                self._execute_body(stmt, scope)
            else:
                self._execute_stmt(stmt, scope)

    def _execute_stmt(self, stmt, scope: Scope):
        if stmt is None or isinstance(stmt, EmptyStmt):
            return

        # Track current execution position
        line = getattr(stmt, 'line', 0)
        if line and hasattr(self.runtime, 'current_line'):
            self.runtime.current_line = line
            self.runtime.current_block = scope.name

        # ── Debugger: update call-stack frame line + check breakpoint ────────
        if self.debug and line:
            self.debug.update_frame_line(line)
            should_halt = (
                self.debug.is_breakpoint(scope.name, line)
                or self.debug.step_mode in ("step_over", "step_into")
            )
            if should_halt:
                self.debug.step_mode = "run"  # single step consumed
                self.runtime._debug_halt(scope.name, line)

        try:
            if isinstance(stmt, AssignStmt):
                value = self._evaluate(stmt.value, scope)
                self._assign(stmt.target, value, scope)

            elif isinstance(stmt, FBCallStmt):
                self._execute_fb_call(stmt, scope)

            elif isinstance(stmt, IfStmt):
                self._execute_if(stmt, scope)

            elif isinstance(stmt, CaseStmt):
                self._execute_case(stmt, scope)

            elif isinstance(stmt, ForStmt):
                self._execute_for(stmt, scope)

            elif isinstance(stmt, WhileStmt):
                self._execute_while(stmt, scope)

            elif isinstance(stmt, RepeatStmt):
                self._execute_repeat(stmt, scope)

            elif isinstance(stmt, ReturnStmt):
                raise ReturnSignal()

            elif isinstance(stmt, ExitStmt):
                raise BreakSignal()

            elif isinstance(stmt, ContinueStmt):
                raise ContinueSignal()

            elif isinstance(stmt, FunctionCall):
                self._evaluate(stmt, scope)

        except (BreakSignal, ContinueSignal, ReturnSignal, SclRuntimeError):
            raise
        except Exception as e:
            raise SclRuntimeError(
                block_name=scope.name,
                line=getattr(stmt, 'line', 0),
                col=getattr(stmt, 'col', 0),
                message=f"{type(e).__name__}: {e}"
            ) from e

    # ── Control Flow ─────────────────────────────────────────────────────────

    def _execute_if(self, stmt: IfStmt, scope: Scope):
        if self._truthy(self._evaluate(stmt.condition, scope)):
            self._execute_body(stmt.then_body, scope)
            return

        for elsif in stmt.elsif_list:
            if self._truthy(self._evaluate(elsif.condition, scope)):
                self._execute_body(elsif.body, scope)
                return

        if stmt.else_body:
            self._execute_body(stmt.else_body, scope)

    def _execute_case(self, stmt: CaseStmt, scope: Scope):
        value = self._evaluate(stmt.expr, scope)

        for branch in stmt.cases:
            for label in branch.labels:
                if isinstance(label, tuple):
                    # Range
                    if label[0] <= value <= label[1]:
                        self._execute_body(branch.body, scope)
                        return
                elif value == label:
                    self._execute_body(branch.body, scope)
                    return

        if stmt.else_body:
            self._execute_body(stmt.else_body, scope)

    def _execute_for(self, stmt: ForStmt, scope: Scope):
        start = int(self._evaluate(stmt.start, scope))
        end = int(self._evaluate(stmt.end, scope))
        step = int(self._evaluate(stmt.step, scope)) if stmt.step else 1

        if step == 0:
            return

        i = start
        while (step > 0 and i <= end) or (step < 0 and i >= end):
            scope.set(stmt.var, i)
            try:
                self._execute_body(stmt.body, scope)
            except BreakSignal:
                break
            except ContinueSignal:
                pass
            i += step

    def _execute_while(self, stmt: WhileStmt, scope: Scope):
        max_iter = 100000
        count = 0
        while self._truthy(self._evaluate(stmt.condition, scope)):
            try:
                self._execute_body(stmt.body, scope)
            except BreakSignal:
                break
            except ContinueSignal:
                pass
            count += 1
            if count > max_iter:
                break

    def _execute_repeat(self, stmt: RepeatStmt, scope: Scope):
        max_iter = 100000
        count = 0
        while True:
            try:
                self._execute_body(stmt.body, scope)
            except BreakSignal:
                break
            except ContinueSignal:
                pass
            if self._truthy(self._evaluate(stmt.condition, scope)):
                break
            count += 1
            if count > max_iter:
                break

    # ── FB/FC Call Execution ─────────────────────────────────────────────────

    def _execute_fb_call(self, stmt: FBCallStmt, scope: Scope):
        """Execute an FB instance call or FC call."""
        instance = stmt.instance

        # Collect input params
        input_params = {}
        output_refs = {}
        for p in stmt.params:
            val = self._evaluate(p.value, scope)
            if p.is_output:
                output_refs[p.name] = p.value
            else:
                input_params[p.name] = val

        # Determine what we're calling
        if isinstance(instance, VarRef):
            name = instance.name
            # Check if it's a local built-in FB instance
            fb_inst = scope.get(name)
            if isinstance(fb_inst, BuiltinFB):
                fb_inst.update(input_params, self.runtime.dt_ms)
                # Write output params back
                for out_name, out_ref in output_refs.items():
                    val = fb_inst.read(out_name)
                    if val is not None:
                        self._assign(out_ref, val, scope)
                return

            # Check if it's a known FB type
            block = self.runtime.get_block(name)
            if block and isinstance(block, FunctionBlockDecl):
                # FB call without instance DB - use variable name as instance
                outputs = self.execute_fb(name, f"_inst_{name}", input_params)
                for out_name, out_ref in output_refs.items():
                    if out_name in outputs:
                        self._assign(out_ref, outputs[out_name], scope)
                return

            if block and isinstance(block, FunctionDecl):
                result = self.execute_fc(name, input_params)
                return result

        elif isinstance(instance, QualifiedRef):
            db_name = instance.name
            # Check if it's an instance DB call
            db_data = self.runtime.get_db(db_name)
            # Find the FB type from DB declaration
            db_decl = self.runtime.get_block(db_name)
            if db_decl and isinstance(db_decl, DataBlockDecl) and db_decl.fb_type:
                outputs = self.execute_fb(db_decl.fb_type, db_name, input_params)
                for out_name, out_ref in output_refs.items():
                    if out_name in outputs:
                        self._assign(out_ref, outputs[out_name], scope)
                return

            # Try as FC call
            block = self.runtime.get_block(db_name)
            if block and isinstance(block, FunctionDecl):
                result = self.execute_fc(db_name, input_params)
                return result

        elif isinstance(instance, MemberAccess):
            # e.g. #Instance.Method - not standard SCL, skip
            pass

    # ── Expression Evaluation ────────────────────────────────────────────────

    def _evaluate(self, expr, scope: Scope) -> Any:
        if expr is None:
            return None

        if isinstance(expr, Literal):
            return expr.value

        if isinstance(expr, VarRef):
            name = expr.name
            # Check for address (%I0.0 etc)
            if name.startswith("%") or name.startswith("I") or name.startswith("Q") or name.startswith("M"):
                if "%" in name or (len(name) > 1 and name[0] in "IQM" and name[1:2].isdigit()):
                    addr = name if name.startswith("%") else "%" + name
                    return self.runtime.memory.read_address(addr)
            # Local scope
            val = scope.get(name)
            if val is not None:
                return val
            # Try enum member lookup
            enum_val = self.runtime.resolve_enum(name)
            if enum_val is not None:
                return enum_val
            return 0

        if isinstance(expr, QualifiedRef):
            # "BlockName" - return DB data or block reference
            db = self.runtime.get_db(expr.name)
            if db is not None:
                return db
            return expr.name

        if isinstance(expr, MemberAccess):
            obj = self._evaluate(expr.object, scope)
            if isinstance(obj, dict):
                return obj.get(expr.member, 0)
            if isinstance(obj, BuiltinFB):
                return obj.read(expr.member)
            # Try as "DB".member
            if isinstance(expr.object, QualifiedRef):
                db = self.runtime.get_db(expr.object.name)
                if db and isinstance(db, dict):
                    return db.get(expr.member, 0)
            return 0

        if isinstance(expr, ArrayAccess):
            arr = self._evaluate(expr.array, scope)
            if isinstance(expr.index, list):
                # Multi-dimensional access: arr[i, j, ...]
                indices = tuple(int(self._evaluate(i, scope)) for i in expr.index)
                if isinstance(arr, MultiDimPlcArray):
                    try:
                        return arr[indices]
                    except (IndexError, ValueError):
                        return 0
                return 0
            idx = int(self._evaluate(expr.index, scope))
            if isinstance(arr, PlcArray):
                return arr[idx] if arr.in_bounds(idx) else 0
            if isinstance(arr, list):
                return arr[idx] if 0 <= idx < len(arr) else 0
            return 0

        if isinstance(expr, BinaryExpr):
            return self._eval_binary(expr, scope)

        if isinstance(expr, UnaryExpr):
            val = self._evaluate(expr.operand, scope)
            if expr.op == "NOT":
                return not self._truthy(val)
            elif expr.op == "-":
                return -val
            return val

        if isinstance(expr, FunctionCall):
            return self._eval_function_call(expr, scope)

        if isinstance(expr, FBCallStmt):
            # FB call as expression (e.g. FC call returning value)
            result = self._execute_fb_call(expr, scope)
            if result is not None:
                return result
            return 0

        if isinstance(expr, ParamAssign):
            return self._evaluate(expr.value, scope)

        return 0

    def _eval_binary(self, expr: BinaryExpr, scope: Scope) -> Any:
        left = self._evaluate(expr.left, scope)
        right = self._evaluate(expr.right, scope)

        op = expr.op
        try:
            if op == "+":
                return left + right
            elif op == "-":
                return left - right
            elif op == "*":
                return left * right
            elif op == "/":
                if right == 0:
                    return 0
                if isinstance(left, int) and isinstance(right, int):
                    return left // right if left % right == 0 else left / right
                return left / right
            elif op == "MOD":
                return left % right if right != 0 else 0
            elif op == "**":
                return left ** right
            elif op == "=":
                return left == right
            elif op == "<>":
                return left != right
            elif op == "<":
                return left < right
            elif op == ">":
                return left > right
            elif op == "<=":
                return left <= right
            elif op == ">=":
                return left >= right
            elif op == "AND":
                return self._truthy(left) and self._truthy(right)
            elif op == "OR":
                return self._truthy(left) or self._truthy(right)
            elif op == "XOR":
                return self._truthy(left) != self._truthy(right)
        except TypeError:
            return 0
        return 0

    def _eval_function_call(self, expr: FunctionCall, scope: Scope) -> Any:
        name_upper = expr.name.upper()

        # Type conversions
        if name_upper in CONVERSIONS:
            if expr.args:
                arg = self._evaluate(expr.args[0], scope)
                return convert(expr.name, arg)
            return 0

        # Built-in functions (String, Math, Misc)
        if name_upper in BUILTIN_FUNCTIONS:
            args = [self._evaluate(a, scope) for a in expr.args]
            return BUILTIN_FUNCTIONS[name_upper](args)

        # Try as FC call
        block = self.runtime.get_block(expr.name)
        if block and isinstance(block, FunctionDecl):
            params = {}
            # Map positional args to input params
            input_params = []
            for s in block.var_sections:
                if s.section_type == "Input":
                    input_params.extend(s.members)
            for i, arg in enumerate(expr.args):
                if i < len(input_params):
                    params[input_params[i].name] = self._evaluate(arg, scope)
            return self.execute_fc(expr.name, params)

        return 0

    # ── Assignment ───────────────────────────────────────────────────────────

    def _assign(self, target, value: Any, scope: Scope):
        """Assign value to a target expression."""
        if isinstance(target, VarRef):
            name = target.name
            if name.startswith("%") or (len(name) > 1 and name[0] in "IQM" and name[1:2].isdigit()):
                addr = name if name.startswith("%") else "%" + name
                self.runtime.memory.write_address(addr, value)
            else:
                scope.set(name, value)

        elif isinstance(target, MemberAccess):
            if isinstance(target.object, QualifiedRef):
                # "DB".member := value
                db = self.runtime.get_db(target.object.name)
                if db is None:
                    db = {}
                    self.runtime.set_db(target.object.name, db)
                db[target.member] = value
            elif isinstance(target.object, VarRef):
                obj = scope.get(target.object.name)
                if isinstance(obj, dict):
                    obj[target.member] = value
                elif isinstance(obj, BuiltinFB):
                    obj._state[target.member] = value
                else:
                    # Create dict for struct-like access
                    scope.set(target.object.name, {target.member: value})
            else:
                # Nested member access
                obj = self._evaluate(target.object, scope)
                if isinstance(obj, dict):
                    obj[target.member] = value

        elif isinstance(target, ArrayAccess):
            arr = self._evaluate(target.array, scope)
            if isinstance(target.index, list):
                # Multi-dimensional assignment: arr[i, j, ...] := value
                indices = tuple(int(self._evaluate(i, scope)) for i in target.index)
                if isinstance(arr, MultiDimPlcArray):
                    try:
                        arr[indices] = value
                    except (IndexError, ValueError):
                        pass
            else:
                idx = int(self._evaluate(target.index, scope))
                if isinstance(arr, PlcArray):
                    if arr.in_bounds(idx):
                        arr[idx] = value
                elif isinstance(arr, list) and 0 <= idx < len(arr):
                    arr[idx] = value

    # ── Helpers ──────────────────────────────────────────────────────────────

    @staticmethod
    def _truthy(val: Any) -> bool:
        """Check truthiness (like S7: 0/false = false, else true)."""
        if val is None:
            return False
        if isinstance(val, bool):
            return val
        if isinstance(val, (int, float)):
            return val != 0
        if isinstance(val, str):
            return len(val) > 0
        return bool(val)

    def _eval_literal(self, expr) -> Any:
        """Evaluate a literal expression (for initial values)."""
        if isinstance(expr, Literal):
            return expr.value
        if isinstance(expr, UnaryExpr) and expr.op == "-":
            return -self._eval_literal(expr.operand)
        return 0
