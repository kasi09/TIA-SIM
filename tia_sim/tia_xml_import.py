"""
TIA Portal XML Import - Convert TIA Portal Openness XML exports to SCL source.

Supports:
  - SW.Blocks.GlobalDB  → DATA_BLOCK "Name" ... END_DATA_BLOCK
  - SW.Blocks.FB        → FUNCTION_BLOCK "Name" ... END_FUNCTION_BLOCK (stub)
  - SW.Blocks.FC        → FUNCTION "Name" : Void ... END_FUNCTION (stub)
  - CSV tag table       → DATA_BLOCK per block group

Usage:
  from tia_sim.tia_xml_import import xml_to_scl, csv_to_scl
  scl_text = xml_to_scl("path/to/block.xml")
  scl_text = csv_to_scl("path/to/tags.csv")
"""

import xml.etree.ElementTree as ET
import csv
import re
from pathlib import Path

# ─── TIA → SCL Datatype Mapping ──────────────────────────────────────────────

# Known TIA datatypes → SCL equivalents
_TYPE_MAP = {
    "Bool":   "Bool",
    "Byte":   "Byte",
    "Word":   "Word",
    "DWord":  "DWord",
    "SInt":   "SInt",
    "USInt":  "USInt",
    "Int":    "Int",
    "UInt":   "UInt",
    "DInt":   "DInt",
    "UDInt":  "UDInt",
    "LInt":   "DInt",    # 64-bit → stub as DInt
    "ULInt":  "UDInt",
    "Real":   "Real",
    "LReal":  "LReal",
    "String": "String",
    "WString":"String",  # Wide string → String
    "Char":   "Char",
    "Time":   "Time",
    "Date":   "Date",
    "DTL":    "DInt",    # Date/Time Long → stub as DInt
    "TOD":    "DInt",
    "LDT":    "DInt",
    "HW_IO":  "UInt",    # Hardware address → UInt
    "HW_ANY": "UInt",
    "HW_DEVICE": "UInt",
    "PORT":   "UInt",
    "OB_ANY": "Int",
    "EVENT_ANY": "DInt",
    "VARIANT": "DInt",   # VARIANT → stub
}

# Known unknown types to map as DInt with a comment
_STRUCT_TYPES_AS_DINT = {"DTL", "HW_IO", "HW_ANY", "HW_DEVICE", "PORT",
                          "OB_ANY", "EVENT_ANY", "VARIANT", "LDT", "TOD"}

_NS = "http://www.siemens.com/automation/Openness/SW/Interface/v3"


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _map_type(tia_type: str) -> tuple[str, str]:
    """Map TIA datatype string to SCL type + optional comment.

    Handles:
      - Simple types: "Bool", "Int", ...
      - Array types:  "Array[0..9] of Int"
      - Unknown UDTs: mapped to DInt with comment

    Returns (scl_type, comment_str).
    """
    t = tia_type.strip()

    # Array type: "Array[l..u] of ElementType" (case-insensitive)
    arr_match = re.match(r"Array\[(.+?)\.\.(.+?)\]\s+of\s+(.+)", t, re.IGNORECASE)
    if arr_match:
        lo, hi, elem = arr_match.group(1).strip(), arr_match.group(2).strip(), arr_match.group(3).strip()
        elem_scl, elem_cmt = _map_type(elem)
        cmt = f"Array[{lo}..{hi}] of {elem}" + (f" // {elem_cmt}" if elem_cmt else "")
        return f"ARRAY[{lo}..{hi}] OF {elem_scl}", ""

    # Multi-dim array: "Array[0..1, 0..9] of Int"
    mdim_match = re.match(r"Array\[(.+?)\]\s+of\s+(.+)", t, re.IGNORECASE)
    if mdim_match:
        dims_str, elem = mdim_match.group(1).strip(), mdim_match.group(2).strip()
        elem_scl, _ = _map_type(elem)
        return f"ARRAY[{dims_str}] OF {elem_scl}", ""

    # Direct mapping
    if t in _TYPE_MAP:
        original = t
        mapped = _TYPE_MAP[t]
        cmt = f"// was: {original}" if mapped != original else ""
        return mapped, cmt

    # Unknown type (UDT, etc.) → DInt with comment
    return "DInt", f"// stub: {t}"


def _section_to_scl_keyword(section_name: str) -> str:
    mapping = {
        "Static":   "VAR",
        "Input":    "VAR_INPUT",
        "Output":   "VAR_OUTPUT",
        "InOut":    "VAR_IN_OUT",
        "Temp":     "VAR_TEMP",
        "Constant": "VAR",
        "Return":   "VAR",
    }
    return mapping.get(section_name, "VAR")


def _render_members(members: list[tuple[str, str, str]]) -> list[str]:
    """Render a list of (name, scl_type, comment) to SCL variable lines."""
    lines = []
    for name, scl_type, comment in members:
        cmt_part = f"  {comment}" if comment else ""
        lines.append(f"    {name} : {scl_type};{cmt_part}")
    return lines


# ─── XML Parsing ─────────────────────────────────────────────────────────────

def _parse_member(elem, ns: str) -> tuple[str, str, str]:
    """Parse a <Member> element → (name, scl_type, comment)."""
    name = elem.get("Name", "Unknown")
    tia_type = elem.get("Datatype", "DInt")
    scl_type, comment = _map_type(tia_type)
    return name, scl_type, comment


def _parse_sections(interface_elem, ns: str) -> dict[str, list]:
    """Parse all <Section> elements → dict of section_name → [(name, type, cmt)]."""
    sections = {}
    ns_prefix = f"{{{ns}}}" if ns else ""
    for section in interface_elem.iter(f"{ns_prefix}Section"):
        sec_name = section.get("Name", "Static")
        members = []
        for member in section.findall(f"{ns_prefix}Member"):
            members.append(_parse_member(member, ns))
        sections[sec_name] = members
    return sections


def _find_interface(block_elem) -> ET.Element | None:
    """Find the Interface element in a block."""
    # Try AttributeList/Interface
    attr = block_elem.find("AttributeList")
    if attr is not None:
        iface = attr.find("Interface")
        if iface is not None:
            return iface
    # Fallback: direct
    return block_elem.find("Interface")


def _parse_block_name(block_elem) -> str:
    attr = block_elem.find("AttributeList")
    if attr is not None:
        name_el = attr.find("Name")
        if name_el is not None and name_el.text:
            return name_el.text.strip()
    return "Unknown"


# ─── SCL Generators ──────────────────────────────────────────────────────────

def _global_db_to_scl(block_elem) -> str:
    """Convert SW.Blocks.GlobalDB to DATA_BLOCK SCL."""
    name = _parse_block_name(block_elem)
    iface = _find_interface(block_elem)
    lines = [f'DATA_BLOCK "{name}"']

    if iface is not None:
        sections = _parse_sections(iface, _NS)
        static_members = sections.get("Static", [])
        if static_members:
            lines.append("  VAR")
            lines.extend(_render_members(static_members))
            lines.append("  END_VAR")
        else:
            lines.append("  VAR")
            lines.append("  END_VAR")
    else:
        lines.append("  VAR")
        lines.append("  END_VAR")

    lines.append("END_DATA_BLOCK")
    return "\n".join(lines)


def _fb_to_scl(block_elem) -> str:
    """Convert SW.Blocks.FB to FUNCTION_BLOCK SCL stub."""
    name = _parse_block_name(block_elem)
    iface = _find_interface(block_elem)
    lines = [f'FUNCTION_BLOCK "{name}"']

    if iface is not None:
        sections = _parse_sections(iface, _NS)
        order = ["Input", "Output", "InOut", "Static", "Temp"]
        for sec_name in order:
            members = sections.get(sec_name, [])
            if not members:
                continue
            kw = _section_to_scl_keyword(sec_name)
            lines.append(f"  {kw}")
            lines.extend(_render_members(members))
            lines.append("  END_VAR")

    lines.append("BEGIN")
    lines.append("  // (imported stub - add SCL body here)")
    lines.append("END_FUNCTION_BLOCK")
    return "\n".join(lines)


def _fc_to_scl(block_elem) -> str:
    """Convert SW.Blocks.FC to FUNCTION SCL stub."""
    name = _parse_block_name(block_elem)
    iface = _find_interface(block_elem)
    lines = [f'FUNCTION "{name}" : Void']

    if iface is not None:
        sections = _parse_sections(iface, _NS)
        for sec_name in ["Input", "Output", "InOut", "Temp"]:
            members = sections.get(sec_name, [])
            if not members:
                continue
            kw = _section_to_scl_keyword(sec_name)
            lines.append(f"  {kw}")
            lines.extend(_render_members(members))
            lines.append("  END_VAR")

    lines.append("BEGIN")
    lines.append("  // (imported stub - add SCL body here)")
    lines.append("END_FUNCTION")
    return "\n".join(lines)


# ─── Public API ──────────────────────────────────────────────────────────────

def xml_to_scl(filepath: str) -> str:
    """Parse a TIA Portal XML export and return SCL source text.

    Supports GlobalDB, FB, FC blocks. Multiple blocks in one XML are supported.

    Args:
        filepath: Path to the .xml file.

    Returns:
        SCL source text (one or more block definitions).

    Raises:
        FileNotFoundError, ET.ParseError
    """
    path = Path(filepath)
    if not path.exists():
        raise FileNotFoundError(f"XML file not found: {filepath}")

    tree = ET.parse(str(path))
    root = tree.getroot()

    blocks_scl = []

    # Find all block elements anywhere in the tree
    for block_type, handler in [
        ("SW.Blocks.GlobalDB", _global_db_to_scl),
        ("SW.Blocks.FB",       _fb_to_scl),
        ("SW.Blocks.FC",       _fc_to_scl),
        ("SW.Blocks.OB",       _fc_to_scl),  # OB treated as FC stub
    ]:
        for block_elem in root.iter(block_type):
            try:
                blocks_scl.append(handler(block_elem))
            except Exception as e:
                name = _parse_block_name(block_elem)
                blocks_scl.append(f"// Error importing {block_type} '{name}': {e}")

    if not blocks_scl:
        raise ValueError(f"No supported blocks (GlobalDB/FB/FC) found in: {filepath}")

    return "\n\n".join(blocks_scl)


def csv_to_scl(filepath: str, delimiter: str = ";") -> str:
    """Parse a TIA Portal tag table CSV export and return SCL source text.

    CSV columns (semicolon-delimited):
      Block;Section;Name;DataType;Address;Offset;InitialValue;Comment;Group

    Each unique Block name becomes one DATA_BLOCK.

    Args:
        filepath: Path to the .csv file.
        delimiter: Column delimiter (default: ';').

    Returns:
        SCL source text with one DATA_BLOCK per block.
    """
    path = Path(filepath)
    if not path.exists():
        raise FileNotFoundError(f"CSV file not found: {filepath}")

    # Group rows by block name
    from collections import OrderedDict
    blocks: dict[str, list] = OrderedDict()

    with open(str(path), encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        for row in reader:
            raw_block = row.get("Block", "").strip()
            # Strip parenthetical descriptions: "F_CTRL_DB (Safety Data)" → "F_CTRL_DB"
            block_name = re.sub(r"\s*\(.*\)\s*$", "", raw_block).strip()
            if not block_name:
                continue

            var_name = row.get("Name", "").strip()
            datatype  = row.get("DataType", "DInt").strip()
            initial   = row.get("InitialValue", "").strip()
            comment   = row.get("Comment", "").strip()

            if not var_name:
                continue

            scl_type, type_cmt = _map_type(datatype)
            cmt_parts = []
            if type_cmt:
                cmt_parts.append(type_cmt.lstrip("/ "))
            if comment:
                cmt_parts.append(comment)
            full_comment = "// " + " | ".join(cmt_parts) if cmt_parts else ""

            blocks.setdefault(block_name, []).append(
                (var_name, scl_type, initial, full_comment)
            )

    if not blocks:
        raise ValueError(f"No data rows found in CSV: {filepath}")

    result = []
    for block_name, members in blocks.items():
        lines = [f'DATA_BLOCK "{block_name}"', "  VAR"]
        for var_name, scl_type, initial, comment in members:
            init_part = f" := {initial}" if initial else ""
            cmt_part = f"  {comment}" if comment else ""
            lines.append(f"    {var_name} : {scl_type}{init_part};{cmt_part}")
        lines.append("  END_VAR")
        lines.append("END_DATA_BLOCK")
        result.append("\n".join(lines))

    return "\n\n".join(result)


def describe_xml(filepath: str) -> list[dict]:
    """Return a list of block info dicts from an XML file without generating SCL.

    Useful for previewing what would be imported.
    """
    path = Path(filepath)
    tree = ET.parse(str(path))
    root = tree.getroot()

    info = []
    for block_type in ["SW.Blocks.GlobalDB", "SW.Blocks.FB", "SW.Blocks.FC", "SW.Blocks.OB"]:
        short = block_type.split(".")[-1]
        for block_elem in root.iter(block_type):
            name = _parse_block_name(block_elem)
            iface = _find_interface(block_elem)
            member_count = 0
            if iface:
                ns_prefix = f"{{{_NS}}}"
                for m in iface.iter(f"{ns_prefix}Member"):
                    member_count += 1
            info.append({"type": short, "name": name, "members": member_count})
    return info
