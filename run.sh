#!/bin/bash
# STM32 Memory Map Visualizer Launcher (Linux / macOS)
# Double-click this script or run: ./run.sh
#
# You can also pass arguments for CLI mode:
#   ./run.sh path/to/file.map
#   ./run.sh path/to/file.map --htm path/to/file.htm

cd "$(dirname "$0")"

if command -v python3 &> /dev/null; then
    exec python3 parse_map.py "$@"
elif command -v python &> /dev/null; then
    exec python parse_map.py "$@"
else
    echo "Error: Python not found. Please install Python 3."
    echo "Download: https://www.python.org/downloads/"
    read -p "Press Enter to exit..."
    exit 1
fi
