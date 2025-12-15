#!/bin/bash
# Autodep Linux/macOS Launcher
# This script opens a terminal window and runs the autodep tool

# Make the script executable if it's not already
if [ ! -x "$0" ]; then
    chmod +x "$0"
fi

# Get the directory where this script is located
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"

# Function to check if a command exists
command_exists() {
    command -v "$1" >/dev/null 2>&1
}

# Try to open a terminal window based on the available terminal emulator
if command_exists gnome-terminal; then
    gnome-terminal -- python3 "$SCRIPT_DIR/launch.py"
elif command_exists xterm; then
    xterm -e "python3 \"$SCRIPT_DIR/launch.py\"; read -p 'Press Enter to exit...'"
elif command_exists konsole; then
    konsole -e "python3 \"$SCRIPT_DIR/launch.py\"; read -p 'Press Enter to exit...'"
elif command_exists terminal; then
    terminal -e "python3 \"$SCRIPT_DIR/launch.py\"; read -p 'Press Enter to exit...'"
elif command_exists open && [[ "$OSTYPE" == "darwin"* ]]; then
    # macOS approach
    osascript -e "tell application \"Terminal\" to do script \"cd \\\"$SCRIPT_DIR\\\" && python3 launch.py && exit\""
else
    # Fallback: run directly in the current terminal
    echo "No supported terminal emulator found. Running directly..."
    python3 "$SCRIPT_DIR/launch.py"
fi