# TIA-SIM

Python PLC Simulator for SCL (Structured Control Language / IEC 61131-3).

Loads and executes SCL source files exported from TIA Portal with a real-time Web HMI for monitoring, forcing variables, trend visualization, interactive I/O simulation, source view with breakpoint debugger, signal generator, and project file support.

## Features

### Language & Execution
- **SCL Parser** — Recursive descent parser for TIA Portal SCL syntax
- **Tree-Walking Interpreter** — Executes FB, FC, OB, DB blocks with correct S7 semantics
- **PLC Scan Cycle** — Realistic scan cycle engine with configurable cycle time
- **IEC 61131-3 Builtins** — TON, TOF, TP, TONR, R_TRIG, F_TRIG, CTU, CTD, CTUD
- **S7 Memory Model** — I/Q/M areas with bit/byte/word/dword addressing (`%I0.0`, `%QW10`, `%MD20`)
- **UDT Support** — User-defined types (STRUCT) with nested member access
- **Instance DB Semantics** — Persistent FB instance data across scan cycles
- **Built-in Functions** — String (CONCAT, LEN, FIND, LEFT, RIGHT, MID...), Math (ABS, MIN, MAX, LIMIT, SQRT, SIN, COS...), Misc (MOVE, SEL, MUX)
- **Type Conversions** — INT_TO_REAL, REAL_TO_INT, BOOL_TO_INT, INT_TO_STRING, and 30+ more

### TIA Portal Import
- **XML Import** — GlobalDB, FB, FC from TIA Portal Openness V14 XML export
- **CSV Tag Import** — TIA Portal tag table CSV as DATA_BLOCKs
- **Drag & Drop** — Import XML/CSV directly from the Web HMI

### Web HMI
- **Variable Monitor** — All DB/I/Q/M variables with live values, filter, type display
- **Force Table** — Force any variable to a fixed value
- **Trend Charts** — Canvas-based real-time multi-variable trend
- **I/O Simulation** — Toggle switches for digital inputs, sliders for analog inputs, LED indicators for outputs
- **SCL Source View** — Syntax-highlighted source with active-line tracking and error highlighting
- **Breakpoint Debugger** — Set breakpoints by clicking gutter, call stack panel, Resume/Step buttons
- **Signal Generator** — Sine, square, ramp, random waveforms on any I/O address
- **Project Save/Load** — Save/restore breakpoints, trend vars, and signals as JSON
- **Error Panel** — Structured errors with block name, line, and cycle number
- **Start / Stop / Step** — Full scan cycle control from browser

## Architecture

```
.scl / .xml / .csv
        │
        ▼
  Lexer → Tokens → Parser → AST
                              │
              ┌───────────────┘
              ▼
    PlcRuntime (Scan Cycle)
    ┌────────────────────────┐
    │ 1. Apply Signals       │ ← SignalConfig (sine/square/ramp/random)
    │ 2. Apply Forces        │
    │ 3. Execute OB1         │ ← Interpreter (FB/FC/OB calls)
    │ 4. Record Trends       │
    │ 5. Update Stats        │
    └──────────┬─────────────┘
               │ WebSocket (200ms)
    ┌──────────▼─────────────┐
    │     Web HMI (Browser)  │
    │  ┌─────────────────┐   │
    │  │ Variable Monitor│   │
    │  │ I/O Simulation  │   │
    │  │ Trend Chart     │   │
    │  │ SCL Source View │   │
    │  │ Debugger / Stack│   │
    │  │ Signal Generator│   │
    │  │ Project Save/Load│  │
    │  └─────────────────┘   │
    └────────────────────────┘
```

## Installation

```bash
pip install -r requirements.txt
```

## Usage

```bash
# Load a single SCL file and start Web HMI
python main.py demo.scl

# Load all .scl files from a directory
python main.py --dir ./scl_sources

# Import TIA Portal XML export
python main.py --xml GlobalDB.xml --xml MotorFB.xml demo.scl

# Import TIA Portal CSV tag table
python main.py --tags tags.csv demo.scl

# Custom port and cycle time
python main.py --port 8080 --cycle 50 demo.scl

# Run without Web HMI (console only)
python main.py --no-hmi demo.scl

# Start in single-step mode
python main.py --step demo.scl

# Load project file (breakpoints, signals, trend vars)
python main.py --project myproject.json demo.scl
```

Open `http://localhost:5000` in your browser to access the Web HMI.

## Supported SCL Constructs

| Category | Constructs |
|----------|-----------|
| Blocks | `FUNCTION_BLOCK`, `FUNCTION`, `ORGANIZATION_BLOCK`, `DATA_BLOCK`, `TYPE` |
| Variables | `VAR_INPUT`, `VAR_OUTPUT`, `VAR_IN_OUT`, `VAR_TEMP`, `VAR`, `VAR_RETAIN`, `CONSTANT` |
| Statements | `IF`/`ELSIF`/`ELSE`, `CASE` (incl. negative labels), `FOR`, `WHILE`, `REPEAT`, `RETURN`, `EXIT`, `CONTINUE`, `REGION` |
| Expressions | `+`, `-`, `*`, `/`, `MOD`, `**`, `AND`, `OR`, `XOR`, `NOT`, `=`, `<>`, `<`, `>`, `<=`, `>=` |
| Types | `Bool`, `Int`, `UInt`, `DInt`, `UDInt`, `SInt`, `Byte`, `Word`, `DWord`, `Real`, `LReal`, `Time`, `String`, `String[n]`, `Array`, `Struct` |
| Literals | `TRUE`/`FALSE`, integers, reals, `T#5s`, `16#FF`, `'strings'` |
| Addressing | `%I0.0`, `%QW10`, `%MD20` (bit/byte/word/dword) |
| FB Calls | `#Instance(IN := val, PT := T#5s)`, `"DB".Member` |
| Arrays | `ARRAY[0..9] OF INT`, multi-dimensional, negative lower bounds |

## Signal Generator

Add synthetic waveforms to any I/O address for hardware-free testing:

| Waveform | Description |
|----------|-------------|
| `sine` | Continuous sine wave |
| `square` | On/Off square wave |
| `ramp` | Linear sawtooth ramp |
| `random` | Random noise |

Configure via the Signal Generator panel in the HMI or `--project` JSON file.

## Project File Format

```json
{
  "version": 1,
  "cycle_time_ms": 100,
  "trend_vars": ["DB1.Temperature", "DB1.MotorSpeed"],
  "breakpoints": { "FC_Control": [42, 67] },
  "signals": [
    {
      "address": "%IW64",
      "waveform": "sine",
      "amplitude": 13824,
      "offset": 13824,
      "frequency": 0.5,
      "enabled": true
    }
  ]
}
```

## Project Structure

```
TIA-SIM/
├── tia_sim/
│   ├── __init__.py           # Package init
│   ├── scl_ast.py            # AST node definitions (with line/col)
│   ├── scl_lexer.py          # Tokenizer (SCL → Tokens)
│   ├── scl_parser.py         # Recursive descent parser
│   ├── scl_interpreter.py    # Tree-walking interpreter + debugger
│   ├── plc_types.py          # S7 data types + memory model + conversions
│   ├── plc_runtime.py        # Scan cycle engine + signal gen + project I/O
│   ├── plc_builtins.py       # TON, TOF, TP, R_TRIG, CTU, ...
│   ├── tia_xml_import.py     # TIA Portal XML/CSV import
│   └── web_hmi.py            # Flask Web HMI + WebSocket + REST API
├── main.py                   # CLI entry point
├── demo.scl                  # Example SCL program
├── requirements.txt
└── README.md
```

## REST API

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/status` | Runtime status and cycle stats |
| GET | `/api/variables` | All variable values |
| GET | `/api/blocks` | Loaded block info |
| POST | `/api/control` | `{action: start\|stop\|step}` |
| POST | `/api/force` | `{path, value}` — force variable |
| POST | `/api/unforce` | `{path}` — remove force |
| POST | `/api/trend` | `{path, action: add\|remove}` |
| GET | `/api/io/config` | Detected I/O addresses |
| POST | `/api/io` | `{address, value}` — write I/O |
| GET | `/api/source` | SCL source texts + execution position |
| GET/POST | `/api/signals` | List / add signal generators |
| DELETE | `/api/signals/<idx>` | Remove signal generator |
| GET | `/api/project` | Download project JSON |
| POST | `/api/project` | Upload / restore project JSON |
| POST | `/api/debug/breakpoint` | Set breakpoint `{block, line}` |
| DELETE | `/api/debug/breakpoint` | Clear breakpoint `{block, line}` |
| POST | `/api/debug/resume` | Resume after halt |
| POST | `/api/debug/step` | Single-step |
| POST | `/api/import/xml` | Upload XML/CSV for import |

## Dependencies

- Python 3.10+
- Flask >= 3.0
- flask-socketio >= 5.0

## License

MIT
