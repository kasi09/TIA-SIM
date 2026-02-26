"""
PLC Type System and Memory Model.

Provides S7-compatible data types, default values, type conversions,
and memory area access (I/Q/M with bit/byte/word addressing).
"""

import struct
from typing import Any, Optional


# ─── Default Values ──────────────────────────────────────────────────────────

DEFAULT_VALUES = {
    "Bool": False,
    "Byte": 0,
    "Char": "",
    "WChar": "",
    "SInt": 0,
    "USInt": 0,
    "Int": 0,
    "UInt": 0,
    "DInt": 0,
    "UDInt": 0,
    "LInt": 0,
    "ULInt": 0,
    "Word": 0,
    "DWord": 0,
    "LWord": 0,
    "Real": 0.0,
    "LReal": 0.0,
    "String": "",
    "WString": "",
    "Time": 0,  # ms
    "LTime": 0,
    "S5Time": 0,
    "Date": 0,
    "Date_And_Time": 0,
    "DTL": 0,
    "Time_Of_Day": 0,
    "Void": None,
    "Any": None,
}

# Case-insensitive lookup
_DEFAULTS_UPPER = {k.upper(): v for k, v in DEFAULT_VALUES.items()}


def default_value(type_name: str) -> Any:
    """Get default value for a data type."""
    upper = type_name.upper().strip('"')
    return _DEFAULTS_UPPER.get(upper, None)


def is_numeric_type(type_name: str) -> bool:
    """Check if type is numeric (int or real)."""
    upper = type_name.upper()
    return upper in {"INT", "DINT", "SINT", "USINT", "UINT", "UDINT",
                     "LINT", "ULINT", "REAL", "LREAL", "WORD", "DWORD",
                     "LWORD", "BYTE"}


def is_bool_type(type_name: str) -> bool:
    return type_name.upper() == "BOOL"


def is_time_type(type_name: str) -> bool:
    return type_name.upper() in {"TIME", "LTIME", "S5TIME"}


# ─── Time Parsing ────────────────────────────────────────────────────────────

def parse_time_literal(s: str) -> int:
    """Parse a TIME literal (e.g. T#5s, T#100ms, T#1m30s) to milliseconds."""
    s = s.strip()
    if s.upper().startswith("T#"):
        s = s[2:]
    elif s.upper().startswith("LT#"):
        s = s[3:]

    total_ms = 0
    current = ""

    for ch in s:
        if ch.isdigit() or ch == '.':
            current += ch
        elif ch in ('d', 'D'):
            total_ms += float(current) * 86400000
            current = ""
        elif ch in ('h', 'H'):
            total_ms += float(current) * 3600000
            current = ""
        elif ch in ('m', 'M'):
            # Check if next is 's' (ms)
            pass  # handled below
        elif ch in ('s', 'S'):
            if current:
                total_ms += float(current) * 1000
                current = ""
        else:
            current += ch

    # Handle remaining (could be plain number = ms)
    if current:
        total_ms += float(current)

    # Re-parse with regex for accuracy
    import re
    s_orig = s
    s = s_orig.lower()

    ms_match = re.findall(r'([\d.]+)\s*ms', s)
    s_match = re.findall(r'([\d.]+)\s*s(?![\w])', s)  # s not followed by ms
    m_match = re.findall(r'([\d.]+)\s*m(?!s)', s)
    h_match = re.findall(r'([\d.]+)\s*h', s)
    d_match = re.findall(r'([\d.]+)\s*d', s)

    total_ms = 0
    for v in d_match:
        total_ms += float(v) * 86400000
    for v in h_match:
        total_ms += float(v) * 3600000
    for v in m_match:
        total_ms += float(v) * 60000
    for v in s_match:
        total_ms += float(v) * 1000
    for v in ms_match:
        total_ms += float(v)

    # If nothing matched, try plain number
    if total_ms == 0 and s_orig:
        try:
            total_ms = float(s_orig) * 1000  # Assume seconds
        except ValueError:
            pass

    return int(total_ms)


def format_time(ms: int) -> str:
    """Format milliseconds as TIME literal."""
    if ms == 0:
        return "T#0s"
    parts = []
    if ms >= 60000:
        mins = ms // 60000
        ms %= 60000
        parts.append(f"{mins}m")
    if ms >= 1000:
        secs = ms // 1000
        ms %= 1000
        parts.append(f"{secs}s")
    if ms > 0:
        parts.append(f"{ms}ms")
    return "T#" + "".join(parts)


# ─── Type Conversions ────────────────────────────────────────────────────────

CONVERSIONS = {}


def _register(name: str):
    def decorator(fn):
        CONVERSIONS[name.upper()] = fn
        return fn
    return decorator


@_register("INT_TO_REAL")
def _int_to_real(v):
    return float(int(v))

@_register("REAL_TO_INT")
def _real_to_int(v):
    return int(round(float(v)))

@_register("DINT_TO_REAL")
def _dint_to_real(v):
    return float(int(v))

@_register("REAL_TO_DINT")
def _real_to_dint(v):
    return int(round(float(v)))

@_register("INT_TO_DINT")
def _int_to_dint(v):
    return int(v)

@_register("DINT_TO_INT")
def _dint_to_int(v):
    return int(v) & 0xFFFF

@_register("BOOL_TO_INT")
def _bool_to_int(v):
    return 1 if v else 0

@_register("INT_TO_BOOL")
def _int_to_bool(v):
    return bool(v)

@_register("TIME_TO_REAL")
def _time_to_real(v):
    return float(int(v))  # ms as float

@_register("TIME_TO_DINT")
def _time_to_dint(v):
    return int(v)

@_register("REAL_TO_LREAL")
def _real_to_lreal(v):
    return float(v)

@_register("LREAL_TO_REAL")
def _lreal_to_real(v):
    return float(v)

@_register("WORD_TO_INT")
def _word_to_int(v):
    w = int(v) & 0xFFFF
    if w >= 0x8000:
        w -= 0x10000
    return w

@_register("INT_TO_WORD")
def _int_to_word(v):
    return int(v) & 0xFFFF

@_register("DWORD_TO_DINT")
def _dword_to_dint(v):
    return int(v)

@_register("DINT_TO_DWORD")
def _dint_to_dword(v):
    return int(v) & 0xFFFFFFFF

# ── Additional Byte/Word/DWord conversions ──

@_register("BYTE_TO_INT")
def _byte_to_int(v):
    return int(v) & 0xFF

@_register("INT_TO_BYTE")
def _int_to_byte(v):
    return int(v) & 0xFF

@_register("BYTE_TO_WORD")
def _byte_to_word(v):
    return int(v) & 0xFF

@_register("WORD_TO_BYTE")
def _word_to_byte(v):
    return int(v) & 0xFF

@_register("BYTE_TO_DINT")
def _byte_to_dint(v):
    return int(v) & 0xFF

@_register("DINT_TO_BYTE")
def _dint_to_byte(v):
    return int(v) & 0xFF

@_register("WORD_TO_DINT")
def _word_to_dint(v):
    w = int(v) & 0xFFFF
    if w >= 0x8000:
        w -= 0x10000
    return w

@_register("DINT_TO_WORD")
def _dint_to_word(v):
    return int(v) & 0xFFFF

@_register("UINT_TO_INT")
def _uint_to_int(v):
    w = int(v) & 0xFFFF
    if w >= 0x8000:
        w -= 0x10000
    return w

@_register("INT_TO_UINT")
def _int_to_uint(v):
    return int(v) & 0xFFFF

@_register("UDINT_TO_DINT")
def _udint_to_dint(v):
    d = int(v) & 0xFFFFFFFF
    if d >= 0x80000000:
        d -= 0x100000000
    return d

@_register("DINT_TO_UDINT")
def _dint_to_udint(v):
    return int(v) & 0xFFFFFFFF

# ── Bool conversions ──

@_register("BOOL_TO_BYTE")
def _bool_to_byte(v):
    return 1 if v else 0

@_register("BOOL_TO_WORD")
def _bool_to_word(v):
    return 1 if v else 0

@_register("BOOL_TO_DINT")
def _bool_to_dint(v):
    return 1 if v else 0

@_register("BYTE_TO_BOOL")
def _byte_to_bool(v):
    return bool(int(v) & 1)

@_register("WORD_TO_BOOL")
def _word_to_bool(v):
    return bool(int(v) & 1)

# ── String conversions ──

@_register("INT_TO_STRING")
def _int_to_string(v):
    return str(int(v))

@_register("DINT_TO_STRING")
def _dint_to_string(v):
    return str(int(v))

@_register("REAL_TO_STRING")
def _real_to_string(v):
    return f"{float(v):.6g}"

@_register("STRING_TO_INT")
def _string_to_int(v):
    try:
        return int(str(v).strip())
    except (ValueError, TypeError):
        return 0

@_register("STRING_TO_REAL")
def _string_to_real(v):
    try:
        return float(str(v).strip())
    except (ValueError, TypeError):
        return 0.0

@_register("STRING_TO_DINT")
def _string_to_dint(v):
    try:
        return int(str(v).strip())
    except (ValueError, TypeError):
        return 0


def convert(func_name: str, value: Any) -> Any:
    """Execute a type conversion function."""
    fn = CONVERSIONS.get(func_name.upper())
    if fn:
        return fn(value)
    raise ValueError(f"Unknown conversion: {func_name}")


# ─── Memory Area ─────────────────────────────────────────────────────────────

class MemoryArea:
    """Byte-addressable memory area with bit access (like S7 I/Q/M)."""

    def __init__(self, size: int = 1024):
        self._data = bytearray(size)

    def read_bit(self, byte_addr: int, bit_addr: int) -> bool:
        return bool(self._data[byte_addr] & (1 << bit_addr))

    def write_bit(self, byte_addr: int, bit_addr: int, value: bool):
        if value:
            self._data[byte_addr] |= (1 << bit_addr)
        else:
            self._data[byte_addr] &= ~(1 << bit_addr)

    def read_byte(self, addr: int) -> int:
        return self._data[addr]

    def write_byte(self, addr: int, value: int):
        self._data[addr] = value & 0xFF

    def read_word(self, addr: int) -> int:
        return struct.unpack_from(">H", self._data, addr)[0]

    def write_word(self, addr: int, value: int):
        struct.pack_into(">H", self._data, addr, value & 0xFFFF)

    def read_int(self, addr: int) -> int:
        return struct.unpack_from(">h", self._data, addr)[0]

    def write_int(self, addr: int, value: int):
        struct.pack_into(">h", self._data, addr, value & 0xFFFF)

    def read_dword(self, addr: int) -> int:
        return struct.unpack_from(">I", self._data, addr)[0]

    def write_dword(self, addr: int, value: int):
        struct.pack_into(">I", self._data, addr, value & 0xFFFFFFFF)

    def read_dint(self, addr: int) -> int:
        return struct.unpack_from(">i", self._data, addr)[0]

    def write_dint(self, addr: int, value: int):
        struct.pack_into(">i", self._data, addr, value)

    def read_real(self, addr: int) -> float:
        return struct.unpack_from(">f", self._data, addr)[0]

    def write_real(self, addr: int, value: float):
        struct.pack_into(">f", self._data, addr, value)

    def clear(self):
        self._data = bytearray(len(self._data))


class MemoryAreas:
    """PLC memory areas: I (inputs), Q (outputs), M (markers)."""

    def __init__(self, size: int = 1024):
        self.I = MemoryArea(size)
        self.Q = MemoryArea(size)
        self.M = MemoryArea(size)

    def parse_address(self, addr: str) -> tuple:
        """Parse address like %I0.0, %QW10, %MD20.

        Returns: (area, access_type, byte_addr, bit_addr)
        """
        addr = addr.strip().lstrip('%')

        area_char = addr[0].upper()
        rest = addr[1:]

        # Determine access type
        access = "bit"
        if rest and rest[0].upper() in ('B', 'W', 'D'):
            access = {"B": "byte", "W": "word", "D": "dword"}[rest[0].upper()]
            rest = rest[1:]

        # Parse address
        byte_addr = 0
        bit_addr = 0
        if '.' in rest:
            parts = rest.split('.')
            byte_addr = int(parts[0])
            bit_addr = int(parts[1])
        else:
            byte_addr = int(rest) if rest else 0

        area = {"I": self.I, "Q": self.Q, "M": self.M}.get(area_char)
        if not area:
            raise ValueError(f"Unknown memory area: {area_char}")

        return area, access, byte_addr, bit_addr

    def read_address(self, addr: str) -> Any:
        """Read value from a PLC address (e.g. %I0.0, %QW10)."""
        area, access, byte_addr, bit_addr = self.parse_address(addr)
        if access == "bit":
            return area.read_bit(byte_addr, bit_addr)
        elif access == "byte":
            return area.read_byte(byte_addr)
        elif access == "word":
            return area.read_int(byte_addr)
        elif access == "dword":
            return area.read_dint(byte_addr)

    def write_address(self, addr: str, value: Any):
        """Write value to a PLC address."""
        area, access, byte_addr, bit_addr = self.parse_address(addr)
        if access == "bit":
            area.write_bit(byte_addr, bit_addr, bool(value))
        elif access == "byte":
            area.write_byte(byte_addr, int(value))
        elif access == "word":
            area.write_int(byte_addr, int(value))
        elif access == "dword":
            area.write_dint(byte_addr, int(value))
