# TIA-SIM

Python PLC Simulator for SCL (Structured Control Language).

Loads and executes SCL source files exported from TIA Portal with a real-time Web HMI for monitoring, forcing variables and trend visualization.

## Features

- **SCL Parser** - Recursive descent parser for TIA Portal SCL syntax
- **Tree-Walking Interpreter** - Executes FB, FC, OB, DB blocks with correct S7 semantics
- **PLC Scan Cycle** - Realistic scan cycle engine with configurable cycle time
- **IEC 61131-3 Builtins** - TON, TOF, TP, TONR, R_TRIG, F_TRIG, CTU, CTD, CTUD
- **S7 Memory Model** - I/Q/M memory areas with bit/byte/word/dword addressing
- **UDT Support** - User-defined types (STRUCT) with nested member access
- **Instance DB Semantics** - Persistent FB instance data across scan cycles
- **Web HMI** - Real-time browser dashboard with dark theme
- **Variable Monitor** - View all DB, I/Q/M variables with live values
- **Force Table** - Force any variable to a specific value
- **Trend Charts** - Canvas-based real-time trend visualization
- **Start/Stop/Step** - Full scan cycle control from browser

## Architecture

```
.scl File --> Lexer --> Tokens --> Parser --> AST
                                              |
                        PLC Runtime (Scan Cycle)
                        +---------------------+
                        | 1. Apply Forces     |
                        | 2. Execute OB1      | <-- Interpreter
                        | 3. Record Trends    |
                        | 4. Update Stats     |
                        +----------+----------+
                                   | WebSocket
                        +----------v----------+
                        | Web HMI (Browser)   |
                        | - Variable Monitor  |
                        | - Force Table       |
                        | - Trend Charts      |
                        | - Start/Stop/Step   |
                        +---------------------+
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

# Custom port and cycle time
python main.py --port 8080 --cycle 50 demo.scl

# Run without Web HMI (console only)
python main.py --no-hmi demo.scl

# Start in single-step mode
python main.py --step demo.scl
```

Open `http://localhost:5000` in your browser to access the Web HMI.

## Supported SCL Constructs

| Category | Constructs |
|----------|-----------|
| Blocks | FUNCTION_BLOCK, FUNCTION, ORGANIZATION_BLOCK, DATA_BLOCK, TYPE |
| Variables | VAR_INPUT, VAR_OUTPUT, VAR_IN_OUT, VAR_TEMP, VAR, CONSTANT |
| Statements | IF/ELSIF/ELSE, CASE, FOR, WHILE, REPEAT, RETURN, EXIT, CONTINUE |
| Expressions | +, -, *, /, MOD, AND, OR, XOR, NOT, =, <>, <, >, <=, >= |
| Types | Bool, Int, DInt, Real, LReal, Word, DWord, Time, String, Array, Struct |
| Literals | TRUE/FALSE, integers, reals, T#5s, 16#FF, 'strings' |
| Addressing | %I0.0, %QW10, %MD20 (bit/byte/word/dword) |
| FB Calls | #Instance(IN := val, PT := T#5s), "DB".Member |

## Project Structure

```
TIA-SIM/
├── tia_sim/
│   ├── __init__.py           # Package init
│   ├── scl_ast.py            # AST node definitions
│   ├── scl_lexer.py          # Tokenizer (SCL -> Tokens)
│   ├── scl_parser.py         # Recursive descent parser
│   ├── scl_interpreter.py    # Tree-walking interpreter
│   ├── plc_types.py          # S7 data types + memory model
│   ├── plc_runtime.py        # Scan cycle engine
│   ├── plc_builtins.py       # TON, TOF, TP, R_TRIG, CTU, ...
│   └── web_hmi.py            # Flask Web HMI + WebSocket
├── main.py                   # CLI entry point
├── requirements.txt
└── README.md
```

## Dependencies

- Python 3.10+
- Flask >= 3.0
- flask-socketio >= 5.0

## License

MIT
