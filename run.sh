#!/bin/sh
# Mac / Linux: start the program. The project data is reset on every start.
cd "$(dirname "$0")"
RESET_ON_START=1 python3 app.py
