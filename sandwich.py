#!/usr/bin/env python3
"""
sandwich.py - Cross-platform root launcher for the sandwich music theory CLI.

Zero third-party dependencies required (100% Python standard library).
Works identically on Windows (cmd / PowerShell), macOS, and Linux:
    python sandwich.py subs "g b d f" --target c
    python3 sandwich.py modulate "C major" "g# minor" --all-24
    python3 sandwich.py cycle --preset kapustin
"""

import importlib.util
import os
import sys

_ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
_SRC_DIR = os.path.join(_ROOT_DIR, "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

# Load src/sandwich.py directly by path so importing `sandwich` from the repo root never loops
_spec = importlib.util.spec_from_file_location(
    "_sandwich_cli",
    os.path.join(_SRC_DIR, "sandwich.py"),
)
if _spec is None or _spec.loader is None:
    raise RuntimeError("Could not locate src/sandwich.py")
_cli = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_cli)

ALLOWED_SUBCOMMANDS = _cli.ALLOWED_SUBCOMMANDS
MAX_COMMAND_LENGTH = _cli.MAX_COMMAND_LENGTH
MAX_COMMAND_TOKENS = _cli.MAX_COMMAND_TOKENS
build_parser = _cli.build_parser
dispatch = _cli.dispatch
execute_command = _cli.execute_command
normalize_cli_string = _cli.normalize_cli_string
main = _cli.main

if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if hasattr(sys.stderr, "reconfigure"):
        try:
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    sys.exit(main())
