"""
PLC Built-in Function Blocks - IEC 61131-3 standard timers, counters, triggers.

Each block is a class with update() method that takes named inputs and dt_ms.
"""

from typing import Any


class BuiltinFB:
    """Base class for built-in function blocks."""

    def __init__(self):
        self._state: dict[str, Any] = {}

    def update(self, inputs: dict[str, Any], dt_ms: float):
        """Update the block with new inputs. Override in subclasses."""
        raise NotImplementedError

    def read(self, name: str) -> Any:
        """Read an output or internal value."""
        return self._state.get(name, None)

    def get_state(self) -> dict:
        """Get all state variables for display."""
        return dict(self._state)


class TON(BuiltinFB):
    """Timer ON-Delay.

    When IN rises to TRUE, starts counting.
    Q goes TRUE after PT milliseconds.
    ET shows elapsed time.
    When IN goes FALSE, Q=FALSE and ET=0.
    """

    def __init__(self):
        super().__init__()
        self._state = {"Q": False, "ET": 0, "_running": False}

    def update(self, inputs: dict[str, Any], dt_ms: float):
        in_val = bool(inputs.get("IN", False))
        pt = int(inputs.get("PT", 0))

        if in_val:
            if not self._state["_running"]:
                self._state["_running"] = True
                self._state["ET"] = 0
                self._state["Q"] = False

            if not self._state["Q"]:
                self._state["ET"] = min(self._state["ET"] + int(dt_ms), pt)
                if self._state["ET"] >= pt:
                    self._state["Q"] = True
        else:
            self._state["_running"] = False
            self._state["Q"] = False
            self._state["ET"] = 0


class TOF(BuiltinFB):
    """Timer OFF-Delay.

    Q goes TRUE immediately when IN goes TRUE.
    When IN goes FALSE, Q stays TRUE for PT milliseconds, then goes FALSE.
    """

    def __init__(self):
        super().__init__()
        self._state = {"Q": False, "ET": 0, "_prev_in": False}

    def update(self, inputs: dict[str, Any], dt_ms: float):
        in_val = bool(inputs.get("IN", False))
        pt = int(inputs.get("PT", 0))

        if in_val:
            self._state["Q"] = True
            self._state["ET"] = 0
        else:
            if self._state["_prev_in"] and not in_val:
                # Falling edge - start timing
                self._state["ET"] = 0

            if self._state["Q"] and not in_val:
                self._state["ET"] = min(self._state["ET"] + int(dt_ms), pt)
                if self._state["ET"] >= pt:
                    self._state["Q"] = False

        self._state["_prev_in"] = in_val


class TP(BuiltinFB):
    """Pulse Timer.

    On rising edge of IN, Q goes TRUE for PT milliseconds.
    IN changes during pulse have no effect.
    """

    def __init__(self):
        super().__init__()
        self._state = {"Q": False, "ET": 0, "_pulsing": False, "_prev_in": False}

    def update(self, inputs: dict[str, Any], dt_ms: float):
        in_val = bool(inputs.get("IN", False))
        pt = int(inputs.get("PT", 0))

        # Rising edge triggers pulse
        if in_val and not self._state["_prev_in"] and not self._state["_pulsing"]:
            self._state["_pulsing"] = True
            self._state["Q"] = True
            self._state["ET"] = 0

        if self._state["_pulsing"]:
            self._state["ET"] = min(self._state["ET"] + int(dt_ms), pt)
            if self._state["ET"] >= pt:
                self._state["_pulsing"] = False
                self._state["Q"] = False
                self._state["ET"] = 0

        self._state["_prev_in"] = in_val


class TONR(BuiltinFB):
    """Timer ON-Delay Retentive (accumulating timer).

    Like TON but ET is not reset when IN goes FALSE.
    R input resets ET to 0.
    """

    def __init__(self):
        super().__init__()
        self._state = {"Q": False, "ET": 0}

    def update(self, inputs: dict[str, Any], dt_ms: float):
        in_val = bool(inputs.get("IN", False))
        pt = int(inputs.get("PT", 0))
        reset = bool(inputs.get("R", False))

        if reset:
            self._state["ET"] = 0
            self._state["Q"] = False
            return

        if in_val and not self._state["Q"]:
            self._state["ET"] = min(self._state["ET"] + int(dt_ms), pt)
            if self._state["ET"] >= pt:
                self._state["Q"] = True


class R_TRIG(BuiltinFB):
    """Rising Edge Trigger.

    Q is TRUE for one cycle when CLK changes from FALSE to TRUE.
    """

    def __init__(self):
        super().__init__()
        self._state = {"Q": False, "_prev": False}

    def update(self, inputs: dict[str, Any], dt_ms: float):
        clk = bool(inputs.get("CLK", False))
        self._state["Q"] = clk and not self._state["_prev"]
        self._state["_prev"] = clk


class F_TRIG(BuiltinFB):
    """Falling Edge Trigger.

    Q is TRUE for one cycle when CLK changes from TRUE to FALSE.
    """

    def __init__(self):
        super().__init__()
        self._state = {"Q": False, "_prev": True}

    def update(self, inputs: dict[str, Any], dt_ms: float):
        clk = bool(inputs.get("CLK", False))
        self._state["Q"] = not clk and self._state["_prev"]
        self._state["_prev"] = clk


class CTU(BuiltinFB):
    """Count Up.

    On rising edge of CU, CV increments.
    Q is TRUE when CV >= PV.
    R resets CV to 0.
    """

    def __init__(self):
        super().__init__()
        self._state = {"Q": False, "CV": 0, "_prev_cu": False}

    def update(self, inputs: dict[str, Any], dt_ms: float):
        cu = bool(inputs.get("CU", False))
        r = bool(inputs.get("R", False))
        pv = int(inputs.get("PV", 0))

        if r:
            self._state["CV"] = 0
        elif cu and not self._state["_prev_cu"]:
            self._state["CV"] += 1

        self._state["Q"] = self._state["CV"] >= pv
        self._state["_prev_cu"] = cu


class CTD(BuiltinFB):
    """Count Down.

    On rising edge of CD, CV decrements.
    Q is TRUE when CV <= 0.
    LD loads PV into CV.
    """

    def __init__(self):
        super().__init__()
        self._state = {"Q": False, "CV": 0, "_prev_cd": False}

    def update(self, inputs: dict[str, Any], dt_ms: float):
        cd = bool(inputs.get("CD", False))
        ld = bool(inputs.get("LD", False))
        pv = int(inputs.get("PV", 0))

        if ld:
            self._state["CV"] = pv
        elif cd and not self._state["_prev_cd"]:
            self._state["CV"] -= 1

        self._state["Q"] = self._state["CV"] <= 0
        self._state["_prev_cd"] = cd


class CTUD(BuiltinFB):
    """Count Up/Down.

    CU rising edge: CV++, CD rising edge: CV--.
    R resets to 0, LD loads PV.
    QU = CV >= PV, QD = CV <= 0.
    """

    def __init__(self):
        super().__init__()
        self._state = {"QU": False, "QD": False, "CV": 0,
                       "_prev_cu": False, "_prev_cd": False}

    def update(self, inputs: dict[str, Any], dt_ms: float):
        cu = bool(inputs.get("CU", False))
        cd = bool(inputs.get("CD", False))
        r = bool(inputs.get("R", False))
        ld = bool(inputs.get("LD", False))
        pv = int(inputs.get("PV", 0))

        if r:
            self._state["CV"] = 0
        elif ld:
            self._state["CV"] = pv
        else:
            if cu and not self._state["_prev_cu"]:
                self._state["CV"] += 1
            if cd and not self._state["_prev_cd"]:
                self._state["CV"] -= 1

        self._state["QU"] = self._state["CV"] >= pv
        self._state["QD"] = self._state["CV"] <= 0
        self._state["_prev_cu"] = cu
        self._state["_prev_cd"] = cd


# ─── Registry ────────────────────────────────────────────────────────────────

BUILTIN_FB_TYPES: dict[str, type] = {
    "TON": TON,
    "TOF": TOF,
    "TP": TP,
    "TONR": TONR,
    "R_TRIG": R_TRIG,
    "F_TRIG": F_TRIG,
    "CTU": CTU,
    "CTD": CTD,
    "CTUD": CTUD,
}


def is_builtin_fb(type_name: str) -> bool:
    """Check if a type name is a built-in function block."""
    return type_name.upper() in {k.upper() for k in BUILTIN_FB_TYPES}


def create_builtin_fb(type_name: str) -> BuiltinFB:
    """Create a new instance of a built-in function block."""
    for name, cls in BUILTIN_FB_TYPES.items():
        if name.upper() == type_name.upper():
            return cls()
    raise ValueError(f"Unknown built-in FB: {type_name}")
