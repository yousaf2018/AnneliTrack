#!/bin/bash
# AnneliTrack launcher for macOS — double-click this file to open the GUI.
# (It simply forwards to run.sh in the same folder.)
cd "$(dirname "$0")" || exit 1
exec bash ./run.sh "$@"
