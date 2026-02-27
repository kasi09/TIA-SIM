"""
PLC Runtime - Scan cycle engine, block management, and variable access.

Provides the core PLC simulation loop:
  1. Read inputs (process image)
  2. Execute OB1 (and all called blocks)
  3. Write outputs (process image)
  4. Update timers
  5. Record trends
"""

import math
import random
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import re

from .scl_ast import *
from .scl_parser import parse_scl
from .scl_interpreter import Interpreter, SclRuntimeError, DebugContext
from .plc_types import MemoryAreas, default_value
from .plc_builtins import BuiltinFB, is_builtin_fb, create_builtin_fb


@dataclass
class SclError:
    """Structured error from SCL execution."""
    block_name: str = ""
    line: int = 0
    col: int = 0
    message: str = ""
    cycle: int = 0


@dataclass
class SignalConfig:
    """Signal generator configuration for hardware-free I/O simulation."""
    address: str = ""        # e.g. %I0.0, %IW64
    waveform: str = "sine"   # sine | square | ramp | random
    amplitude: float = 1.0
    offset: float = 0.0
    frequency: float = 1.0   # Hz
    enabled: bool = True


@dataclass
class ScanStats:
    """Scan cycle statistics."""
    cycle_count: int = 0
    last_cycle_ms: float = 0.0
    min_cycle_ms: float = float('inf')
    max_cycle_ms: float = 0.0
    avg_cycle_ms: float = 0.0
    _total_ms: float = 0.0

    def update(self, cycle_ms: float):
        self.cycle_count += 1
        self.last_cycle_ms = cycle_ms
        self.min_cycle_ms = min(self.min_cycle_ms, cycle_ms)
        self.max_cycle_ms = max(self.max_cycle_ms, cycle_ms)
        self._total_ms += cycle_ms
        self.avg_cycle_ms = self._total_ms / self.cycle_count

    def to_dict(self) -> dict:
        return {
            "cycle_count": self.cycle_count,
            "last_cycle_ms": round(self.last_cycle_ms, 3),
            "min_cycle_ms": round(self.min_cycle_ms, 3) if self.min_cycle_ms != float('inf') else 0,
            "max_cycle_ms": round(self.max_cycle_ms, 3),
            "avg_cycle_ms": round(self.avg_cycle_ms, 3),
        }


class PlcRuntime:
    """PLC Runtime simulation engine."""

    def __init__(self, cycle_time_ms: float = 100):
        # Block registry
        self.blocks: dict[str, Any] = {}  # name -> AST block declaration
        self.types: dict[str, TypeDecl] = {}  # name -> UDT definition
        self.data_blocks: dict[str, dict] = {}  # name -> variable dict

        # Memory areas
        self.memory = MemoryAreas()

        # Force table
        self.force_table: dict[str, Any] = {}

        # Trend recording
        self.trend_data: dict[str, deque] = {}
        self.trend_max_points = 200
        self.trend_vars: set[str] = set()

        # Scan cycle
        self.cycle_time_ms = cycle_time_ms
        self.dt_ms = cycle_time_ms  # Time delta for timers
        self.stats = ScanStats()
        self.state = "STOP"  # STOP, RUN, STEP

        # Threading
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._step_event = threading.Event()
        self._lock = threading.Lock()
        self._debug_cond = threading.Condition(self._lock)  # for breakpoint halt

        # Interpreter
        self._interpreter = Interpreter(self)

        # Debugger (None = disabled)
        self._debug: DebugContext | None = None

        # Error tracking
        self.last_error: str = ""
        self.error_count: int = 0
        self.errors: list[SclError] = []

        # Source texts (for Feature 4: Source View)
        self.source_texts: dict[str, str] = {}

        # Current execution position (for Feature 4: active line highlight)
        self.current_line: int = 0
        self.current_block: str = ""

        # I/O config cache (for Feature 3: I/O Simulation)
        self._io_config: Optional[dict] = None

        # Block-to-source-file mapping (for debugger breakpoint gutter)
        self._block_source_file: dict[str, str] = {}

        # Signal generators (Feature B)
        self.signals: list[SignalConfig] = []
        self._signal_start: float = time.time()

    # ── Loading SCL ──────────────────────────────────────────────────────────

    def load_scl(self, filepath: str) -> int:
        """Load and parse an SCL file. Returns number of blocks loaded."""
        path = Path(filepath)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {filepath}")
        source = path.read_text(encoding="utf-8")
        return self.load_scl_source(source, path.name)

    def load_xml(self, filepath: str) -> int:
        """Import a TIA Portal XML export (GlobalDB/FB/FC) as SCL. Returns block count."""
        from .tia_xml_import import xml_to_scl
        source = xml_to_scl(filepath)
        return self.load_scl_source(source, Path(filepath).name)

    def load_csv_tags(self, filepath: str, delimiter: str = ";") -> int:
        """Import a TIA Portal CSV tag table as DATA_BLOCKs. Returns block count."""
        from .tia_xml_import import csv_to_scl
        source = csv_to_scl(filepath, delimiter)
        return self.load_scl_source(source, Path(filepath).name)

    def load_scl_source(self, source: str, name: str = "<inline>") -> int:
        """Load and parse SCL source text directly. Returns number of blocks."""
        self.source_texts[name] = source
        program = parse_scl(source)
        count = 0
        for block in program.blocks:
            self._register_block(block)
            if hasattr(block, 'name'):
                self._block_source_file[block.name] = name
            count += 1
        self._io_config = None
        return count

    def load_directory(self, directory: str) -> int:
        """Load all .scl files from a directory. Returns total blocks."""
        path = Path(directory)
        if not path.exists():
            raise FileNotFoundError(f"Directory not found: {directory}")

        total = 0
        for scl_file in sorted(path.glob("**/*.scl")):
            try:
                total += self.load_scl(str(scl_file))
            except Exception as e:
                print(f"Warning: Failed to load {scl_file}: {e}")

        return total

    def _register_block(self, block):
        """Register a parsed block in the runtime."""
        if isinstance(block, (TypeDecl, EnumDecl)):
            self.types[block.name] = block
        elif isinstance(block, DataBlockDecl):
            self.blocks[block.name] = block
            # Initialize DB data
            if block.name not in self.data_blocks:
                self.data_blocks[block.name] = self._init_db(block)
        else:
            self.blocks[block.name] = block

    def _init_db(self, db: DataBlockDecl) -> dict:
        """Initialize a data block with default/initial values."""
        data = {}

        # If instance DB, get vars from FB definition
        if db.fb_type:
            fb = self.blocks.get(db.fb_type)
            if fb and isinstance(fb, FunctionBlockDecl):
                for section in fb.var_sections:
                    if section.section_type == "Temp":
                        continue
                    for v in section.members:
                        type_name = v.data_type.name if isinstance(v.data_type, TypeRef) else str(v.data_type)
                        if is_builtin_fb(type_name):
                            data[v.name] = create_builtin_fb(type_name)
                        elif v.initial_value:
                            data[v.name] = self._eval_init(v.initial_value)
                        else:
                            data[v.name] = default_value(type_name) or 0

        # DB's own var sections
        for section in db.var_sections:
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
                    elif v.initial_value:
                        data[v.name] = self._eval_init(v.initial_value)
                    else:
                        data[v.name] = default_value(type_name) or 0

        # Apply BEGIN section overrides
        if db.body:
            for stmt in db.body:
                if isinstance(stmt, AssignStmt):
                    if isinstance(stmt.target, VarRef):
                        data[stmt.target.name] = self._eval_init(stmt.value)

        return data

    @staticmethod
    def _eval_init(expr) -> Any:
        """Evaluate a simple initial value expression."""
        if isinstance(expr, Literal):
            return expr.value
        if isinstance(expr, UnaryExpr) and expr.op == "-":
            inner = PlcRuntime._eval_init(expr.operand)
            return -inner if inner is not None else 0
        return 0

    # ── Block/DB Access ──────────────────────────────────────────────────────

    def get_block(self, name: str):
        """Get a block definition by name."""
        return self.blocks.get(name)

    def get_db(self, name: str) -> Optional[dict]:
        """Get data block contents."""
        return self.data_blocks.get(name)

    def set_db(self, name: str, data: dict):
        """Set data block contents."""
        self.data_blocks[name] = data

    def enable_debugger(self) -> DebugContext:
        """Enable the debugger and return the DebugContext."""
        if self._debug is None:
            self._debug = DebugContext()
            self._interpreter.debug = self._debug
        return self._debug

    def disable_debugger(self):
        """Disable the debugger."""
        self._debug = None
        self._interpreter.debug = None

    def set_breakpoint(self, block: str, line: int):
        """Set a breakpoint at a specific block and line."""
        ctx = self.enable_debugger()
        ctx.set_breakpoint(block, line)

    def clear_breakpoint(self, block: str, line: int):
        """Remove a breakpoint."""
        if self._debug:
            self._debug.clear_breakpoint(block, line)

    def clear_all_breakpoints(self):
        """Remove all breakpoints (but keep debugger enabled)."""
        if self._debug:
            self._debug.clear_all()

    def debug_resume(self):
        """Resume execution after a breakpoint halt."""
        with self._debug_cond:
            if self._debug:
                self._debug.halted = False
                self._debug.step_mode = "run"
            self._debug_cond.notify_all()

    def debug_step(self):
        """Resume for one statement, then halt again (step-over)."""
        with self._debug_cond:
            if self._debug:
                self._debug.halted = False
                self._debug.step_mode = "step_over"
            self._debug_cond.notify_all()

    def get_debug_state(self) -> dict:
        """Return current debugger state for the HMI."""
        if self._debug:
            return self._debug.to_dict()
        return {"halted": False, "step_mode": "run",
                "call_stack": [], "breakpoints": {}}

    def _debug_halt(self, block: str, line: int):
        """Called by interpreter to halt at a breakpoint.

        We already hold self._lock (via _scan_cycle's with self._lock:).
        Condition.wait() atomically releases self._lock while blocking,
        allowing the HMI thread to read variables.  On notify it
        re-acquires the lock before returning.
        """
        if self._debug is None:
            return
        self._debug.halted = True
        self._debug.update_frame_line(line)
        # Do NOT use 'with self._debug_cond:' here — we already hold the lock.
        # wait() releases _lock, blocks, then re-acquires _lock before returning.
        while self._debug and self._debug.halted and not self._stop_event.is_set():
            self._debug_cond.wait(timeout=0.5)

    def resolve_enum(self, member_name: str):
        """Resolve an enum member name to its integer value across all enums."""
        for typ in self.types.values():
            if isinstance(typ, EnumDecl):
                if member_name in typ.members:
                    return typ.members.index(member_name)
        return None

    # ── Scan Cycle Control ───────────────────────────────────────────────────

    def start(self):
        """Start continuous scan cycle."""
        if self.state == "RUN":
            return
        self.state = "RUN"
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self):
        """Stop the scan cycle."""
        self.state = "STOP"
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

    def single_step(self):
        """Execute a single scan cycle."""
        self.state = "STEP"
        self._scan_cycle()
        self.state = "STOP"

    def _run_loop(self):
        """Main scan cycle loop (runs in thread)."""
        while not self._stop_event.is_set():
            cycle_start = time.perf_counter()

            self._scan_cycle()

            # Sleep for remaining cycle time
            elapsed_ms = (time.perf_counter() - cycle_start) * 1000
            sleep_ms = self.cycle_time_ms - elapsed_ms
            if sleep_ms > 0:
                self._stop_event.wait(sleep_ms / 1000)

    def _scan_cycle(self):
        """Execute one complete PLC scan cycle."""
        cycle_start = time.perf_counter()

        with self._lock:
            try:
                # Apply signal generators, then forces
                self._apply_signals()
                self._apply_forces()

                # Find and execute OB1 (main program)
                ob1 = self._find_ob1()
                if ob1:
                    self._interpreter.execute_ob(ob1)

                # Record trends
                self._record_trends()

            except SclRuntimeError as e:
                self.add_error(e.block_name, e.line, e.col, e.message)
            except Exception as e:
                self.add_error("", 0, 0, str(e))

        elapsed_ms = (time.perf_counter() - cycle_start) * 1000
        self.dt_ms = max(elapsed_ms, self.cycle_time_ms)
        self.stats.update(elapsed_ms)

    def _find_ob1(self) -> Optional[str]:
        """Find the main OB (OB1 or first OB)."""
        for name, block in self.blocks.items():
            if isinstance(block, OrgBlockDecl):
                return name
        return None

    def _apply_forces(self):
        """Apply force table values."""
        for path, value in self.force_table.items():
            self.write_var(path, value, force=False)

    def _record_trends(self):
        """Record current values for trend display."""
        for var_path in self.trend_vars:
            val = self.read_var(var_path)
            if var_path not in self.trend_data:
                self.trend_data[var_path] = deque(maxlen=self.trend_max_points)
            try:
                self.trend_data[var_path].append(float(val) if val is not None else 0)
            except (TypeError, ValueError):
                self.trend_data[var_path].append(0)

    # ── Error Tracking ────────────────────────────────────────────────────────

    def add_error(self, block_name: str, line: int, col: int, message: str):
        """Add a structured error."""
        self.last_error = f"{message} [{block_name}:{line}:{col}]" if block_name else message
        self.error_count += 1
        self.errors.append(SclError(
            block_name=block_name, line=line, col=col,
            message=message, cycle=self.stats.cycle_count
        ))
        # Keep last 50 errors
        if len(self.errors) > 50:
            self.errors = self.errors[-50:]

    # ── I/O Configuration (Feature 3) ────────────────────────────────────────

    def get_io_config(self) -> dict:
        """Scan AST for %I/%Q addresses and return I/O configuration."""
        if self._io_config is not None:
            return self._io_config

        digital_inputs = set()
        analog_inputs = set()
        digital_outputs = set()
        analog_outputs = set()

        # Scan all source texts for addresses
        addr_pattern = re.compile(r'%([IQ])([BWD]?)(\d+(?:\.\d+)?)')
        for source in self.source_texts.values():
            for m in addr_pattern.finditer(source):
                area = m.group(1)
                size = m.group(2)
                addr = f"%{area}{size}{m.group(3)}"
                if area == "I":
                    if size in ("W", "D"):
                        analog_inputs.add(addr)
                    else:
                        digital_inputs.add(addr)
                else:  # Q
                    if size in ("W", "D"):
                        analog_outputs.add(addr)
                    else:
                        digital_outputs.add(addr)

        self._io_config = {
            "digital_inputs": sorted(digital_inputs),
            "analog_inputs": sorted(analog_inputs),
            "digital_outputs": sorted(digital_outputs),
            "analog_outputs": sorted(analog_outputs),
        }
        return self._io_config

    def get_io_state(self) -> dict:
        """Get current values of all I/O addresses."""
        config = self.get_io_config()
        state = {}
        for addr_list in config.values():
            for addr in addr_list:
                state[addr] = self.memory.read_address(addr)
        return state

    # ── Signal Generator (Feature B) ─────────────────────────────────────────

    def add_signal(self, config: SignalConfig):
        """Add a signal generator."""
        self.signals.append(config)

    def remove_signal(self, index: int):
        """Remove a signal generator by index."""
        if 0 <= index < len(self.signals):
            self.signals.pop(index)

    def get_signals(self) -> list[dict]:
        """Return all signal generator configs as dicts."""
        return [
            {"address": s.address, "waveform": s.waveform,
             "amplitude": s.amplitude, "offset": s.offset,
             "frequency": s.frequency, "enabled": s.enabled}
            for s in self.signals
        ]

    def _apply_signals(self):
        """Generate waveform values and write to memory addresses."""
        t = time.time() - self._signal_start
        for sig in self.signals:
            if not sig.enabled or not sig.address:
                continue
            phase = 2 * math.pi * sig.frequency * t
            if sig.waveform == "sine":
                val = sig.offset + sig.amplitude * math.sin(phase)
            elif sig.waveform == "square":
                val = sig.offset + sig.amplitude * (1.0 if math.sin(phase) >= 0 else -1.0)
            elif sig.waveform == "ramp":
                val = sig.offset + sig.amplitude * ((t * sig.frequency % 1.0) * 2 - 1)
            elif sig.waveform == "random":
                val = sig.offset + sig.amplitude * (random.random() * 2 - 1)
            else:
                continue
            # Bit addresses (%I0.0) have a '.' after the area/byte designator
            is_bit = len(sig.address) > 2 and "." in sig.address[2:]
            if is_bit:
                self.memory.write_address(sig.address, bool(val > 0))
            else:
                self.memory.write_address(sig.address, val)

    # ── Project Save / Load (Feature C) ──────────────────────────────────────

    def save_project(self) -> dict:
        """Serialize runtime configuration to a JSON-compatible dict."""
        return {
            "version": 1,
            "cycle_time_ms": self.cycle_time_ms,
            "trend_vars": sorted(self.trend_vars),
            "breakpoints": self.get_debug_state()["breakpoints"],
            "signals": self.get_signals(),
        }

    def load_project(self, data: dict):
        """Restore runtime configuration from a previously saved dict."""
        if "cycle_time_ms" in data:
            self.cycle_time_ms = float(data["cycle_time_ms"])
        if "trend_vars" in data:
            self.trend_vars = set(data["trend_vars"])
        self.signals.clear()
        for s in data.get("signals", []):
            cfg = SignalConfig()
            for k in ("address", "waveform", "amplitude", "offset", "frequency", "enabled"):
                if k in s:
                    setattr(cfg, k, s[k])
            self.signals.append(cfg)
        for block_name, lines in data.get("breakpoints", {}).items():
            for line in lines:
                self.set_breakpoint(block_name, int(line))

    # ── Source Info (Feature 4) ──────────────────────────────────────────────

    def get_source_info(self) -> dict:
        """Get source texts and current execution position."""
        error_lines = []
        for err in self.errors[-10:]:
            if err.line > 0:
                error_lines.append({"line": err.line, "block": err.block_name})
        # Build block start-line map per source file (for breakpoint gutter)
        block_ranges: dict[str, dict[str, int]] = {}
        for block_name, src_file in self._block_source_file.items():
            block = self.blocks.get(block_name)
            if block:
                bl = getattr(block, 'line', 0)
                if bl > 0:
                    block_ranges.setdefault(src_file, {})[block_name] = bl
        return {
            "files": self.source_texts,
            "current_line": self.current_line,
            "current_block": self.current_block,
            "error_lines": error_lines,
            "block_ranges": block_ranges,
        }

    # ── Variable Access ──────────────────────────────────────────────────────

    def read_var(self, path: str) -> Any:
        """Read a variable by path.

        Formats:
            "DB_Name.Member" - Data block member
            "%I0.0", "%QW10" - Hardware address
            "M0.0", "MW10"   - Marker
        """
        path = path.strip().strip('"')

        # Hardware address
        if path.startswith("%") or (len(path) > 1 and path[0] in "IQM" and
                                     (path[1].isdigit() or path[1] in "BWD")):
            addr = path if path.startswith("%") else "%" + path
            return self.memory.read_address(addr)

        # DB member
        if "." in path:
            parts = path.split(".", 1)
            db_name = parts[0].strip('"')
            member = parts[1]

            db = self.data_blocks.get(db_name)
            if db:
                # Nested member access
                if "." in member:
                    sub_parts = member.split(".")
                    val = db
                    for p in sub_parts:
                        if isinstance(val, dict):
                            val = val.get(p, 0)
                        elif hasattr(val, 'read'):
                            val = val.read(p)
                        else:
                            return 0
                    return val
                val = db.get(member)
                if isinstance(val, BuiltinFB):
                    return str(val.__class__.__name__)
                return val

        return None

    def write_var(self, path: str, value: Any, force: bool = True):
        """Write a variable by path. If force=True, adds to force table."""
        path = path.strip().strip('"')

        if force:
            self.force_table[path] = value

        # Hardware address
        if path.startswith("%") or (len(path) > 1 and path[0] in "IQM" and
                                     (path[1].isdigit() or path[1] in "BWD")):
            addr = path if path.startswith("%") else "%" + path
            self.memory.write_address(addr, value)
            return

        # DB member
        if "." in path:
            parts = path.split(".", 1)
            db_name = parts[0].strip('"')
            member = parts[1]

            if db_name not in self.data_blocks:
                self.data_blocks[db_name] = {}
            self.data_blocks[db_name][member] = value

    def unforce_var(self, path: str):
        """Remove a variable from the force table."""
        self.force_table.pop(path.strip().strip('"'), None)

    # ── Variable Enumeration ─────────────────────────────────────────────────

    def get_all_variables(self) -> dict:
        """Get all variables for HMI display.

        Returns dict of {path: {"value": val, "type": type, "forced": bool}}
        """
        result = {}

        # Data blocks
        for db_name, db_data in self.data_blocks.items():
            if isinstance(db_data, dict):
                for var_name, value in db_data.items():
                    if isinstance(value, BuiltinFB):
                        # Show builtin FB outputs
                        for k, v in value.get_state().items():
                            if not k.startswith("_"):
                                path = f"{db_name}.{var_name}.{k}"
                                result[path] = {
                                    "value": v,
                                    "type": type(v).__name__,
                                    "forced": path in self.force_table,
                                }
                    else:
                        path = f"{db_name}.{var_name}"
                        result[path] = {
                            "value": value,
                            "type": type(value).__name__,
                            "forced": path in self.force_table,
                        }

        return result

    def get_block_info(self) -> list[dict]:
        """Get info about all loaded blocks."""
        result = []
        for name, block in self.blocks.items():
            btype = type(block).__name__.replace("Decl", "")
            var_count = 0
            if hasattr(block, "var_sections"):
                var_count = sum(len(s.members) for s in block.var_sections)
            elif hasattr(block, "members"):
                var_count = len(block.members)

            result.append({
                "name": name,
                "type": btype,
                "variables": var_count,
                "version": getattr(block, "version", ""),
            })
        return result

    def get_status(self) -> dict:
        """Get runtime status for HMI."""
        return {
            "state": self.state,
            "cycle_time_ms": self.cycle_time_ms,
            "stats": self.stats.to_dict(),
            "blocks_loaded": len(self.blocks),
            "dbs_loaded": len(self.data_blocks),
            "forces_active": len(self.force_table),
            "last_error": self.last_error,
            "error_count": self.error_count,
            "errors": [
                {"block": e.block_name, "line": e.line, "col": e.col,
                 "message": e.message, "cycle": e.cycle}
                for e in self.errors[-10:]
            ],
        }
