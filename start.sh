#!/bin/sh
# Start autodep from this folder without installing anything by hand first.
# Usage: ./start.sh                open the interactive session
#        ./start.sh ~/my-project   look at one project
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd) || exit 1
if ! command -v python3 >/dev/null 2>&1; then
    echo "Python 3 was not found. On Ubuntu: sudo apt install python3 python3-venv" >&2
    exit 1
fi
exec python3 "$here/scripts/venv_setup.py" "$@"
