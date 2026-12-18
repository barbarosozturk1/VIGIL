"""VIGIL 1.0 · monitor a small, trusted local directory."""
import argparse
import sqlite3
import sys
import webbrowser
from pathlib import Path

from src import __version__, dashboard, integrity
from src.monitor import Monitor

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version="VIGIL " + __version__)
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="Save initial hashes once")
    init.add_argument("--sample", action="store_true", help="Create five lab files in an empty folder")
    commands.add_parser("check", help="Compare to the baseline without updating the log")
    run = commands.add_parser("run", help="Start the monitor and local dashboard")
    run.add_argument("--no-browser", action="store_true")
    run.add_argument("--port", type=int, default=8766, help="HTTP port, or 0 for a free port")
    args = parser.parse_args()
    if args.command == "init":
        print(f"Baseline created for {integrity.init(ROOT, args.sample)} files.")
        return 0
    if args.command == "check":
        rows = integrity.compare(integrity.load(ROOT), integrity.scan(ROOT / "monitored"))
        for kind, name in rows:
            print(f"[{kind}] {name!r}")
        return int(any(kind != "VERIFIED" for kind, _ in rows))
    if not 0 <= args.port <= 65535:
        parser.error("Port must be between 0 and 65535")
    with dashboard.create_server(None, args.port) as server:
        with Monitor(ROOT) as monitor:
            server.monitor = monitor
            url = f"http://127.0.0.1:{server.server_port}/"
            print(f"VIGIL {__version__}  |  {url}  |  Ctrl+C to stop", flush=True)
            if not args.no_browser:
                try:
                    webbrowser.open(url)
                except (OSError, webbrowser.Error):
                    print("Open the address above in your browser.")
            server.serve_forever()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nVIGIL stopped.")
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(f"VIGIL: {exc}", file=sys.stderr)
        sys.exit(2)
