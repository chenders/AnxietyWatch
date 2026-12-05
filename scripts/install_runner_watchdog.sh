#!/bin/bash
# macOS Bash 3.2 compatible entry point. All validation and plist encoding is Python.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
exec python3 "$SCRIPT_DIR/install_runner_watchdog.py" "$@"
