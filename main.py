"""
TIA-SIM - Python PLC Simulator for SCL.

CLI entry point: load SCL files and run with optional Web HMI.
"""

import argparse
import sys
import os

from tia_sim.plc_runtime import PlcRuntime


def main():
    parser = argparse.ArgumentParser(
        description="TIA-SIM - Python PLC Simulator for SCL",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
Examples:
  python main.py demo.scl                    Load and run with Web HMI
  python main.py --dir ./scl_sources         Load all .scl from directory
  python main.py --port 8080 --cycle 50      Custom port and cycle time
  python main.py --no-hmi demo.scl           Run without Web HMI
""",
    )
    parser.add_argument(
        "files", nargs="*", help="SCL source files to load"
    )
    parser.add_argument(
        "--dir", "-d", help="Load all .scl files from directory"
    )
    parser.add_argument(
        "--port", "-p", type=int, default=5000, help="Web HMI port (default: 5000)"
    )
    parser.add_argument(
        "--host", default="0.0.0.0", help="Web HMI host (default: 0.0.0.0)"
    )
    parser.add_argument(
        "--cycle", "-c", type=int, default=100,
        help="Scan cycle time in ms (default: 100)",
    )
    parser.add_argument(
        "--no-hmi", action="store_true", help="Run without Web HMI"
    )
    parser.add_argument(
        "--step", action="store_true", help="Start in STEP mode (single-step)"
    )

    args = parser.parse_args()

    if not args.files and not args.dir:
        parser.print_help()
        sys.exit(1)

    # Create runtime
    runtime = PlcRuntime()
    runtime.cycle_time_ms = args.cycle

    # Load SCL files
    loaded = 0
    if args.dir:
        loaded += runtime.load_directory(args.dir)
    for filepath in (args.files or []):
        filepath = os.path.abspath(filepath)
        if not os.path.isfile(filepath):
            print(f"Error: File not found: {filepath}")
            sys.exit(1)
        n = runtime.load_scl(filepath)
        loaded += n

    if loaded == 0:
        print("Error: No blocks loaded.")
        sys.exit(1)

    print(f"TIA-SIM: {loaded} blocks loaded.")

    # Show loaded blocks
    for info in runtime.get_block_info():
        print(f"  {info['type']:20s} {info['name']}")

    if args.no_hmi:
        # Run without Web HMI
        print(f"\nStarting PLC runtime (cycle: {args.cycle}ms, no HMI)...")
        runtime.start()
        try:
            print("Press Ctrl+C to stop.")
            import time
            while True:
                time.sleep(1)
                stats = runtime.get_status()
                print(
                    f"\r  Cycle: {stats['stats']['cycle_count']:>6d}  "
                    f"Avg: {stats['stats']['avg_cycle_ms']:.1f}ms  "
                    f"State: {stats['state']}",
                    end="",
                    flush=True,
                )
        except KeyboardInterrupt:
            print("\nStopping...")
            runtime.stop()
    else:
        # Run with Web HMI
        from tia_sim.web_hmi import create_app

        app, socketio = create_app(runtime)

        if not args.step:
            runtime.start()

        print(f"\nWeb HMI: http://localhost:{args.port}")
        print("Press Ctrl+C to stop.\n")

        try:
            socketio.run(app, host=args.host, port=args.port, allow_unsafe_werkzeug=True)
        except KeyboardInterrupt:
            runtime.stop()
            print("\nStopped.")


if __name__ == "__main__":
    main()
