#!/usr/bin/env bash
# AnneliTrack launcher for Linux and macOS.
#
#   ./run.sh                      Open the GUI (default)
#   ./run.sh gui                  Open the GUI
#   ./run.sh cli run --config config/experiment.yaml
#   ./run.sh --cli run --config config/experiment.yaml
#   ./run.sh run --config config/experiment.yaml   (any other args go to the CLI)
#   ./run.sh --help
#
# Requires a virtual environment created by ./install.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
cd "$SCRIPT_DIR"
VENV_PY="$SCRIPT_DIR/.venv/bin/python"

if [ ! -x "$VENV_PY" ]; then
  echo "AnneliTrack is not installed yet (no .venv/ found)." >&2
  echo "Run ./install.sh first, then re-run ./run.sh" >&2
  exit 1
fi

usage() {
  cat <<'EOF'
AnneliTrack launcher

  ./run.sh                 Open the GUI (default)
  ./run.sh gui             Open the GUI
  ./run.sh cli <args...>   Run the command-line interface, e.g.:
                             ./run.sh cli run --config config/experiment.yaml
                             ./run.sh cli make-sample --output data/raw_videos/sample_worm.mp4
  ./run.sh <args...>       Any other arguments are passed to the CLI.
EOF
}

case "${1:-}" in
  -h|--help|help)
    usage
    exit 0
    ;;
  --cli|cli)
    shift
    exec "$VENV_PY" -m annelitrack "$@"
    ;;
  gui)
    shift
    exec "$VENV_PY" -m annelitrack.gui "$@"
    ;;
  "")
    exec "$VENV_PY" -m annelitrack.gui
    ;;
  *)
    exec "$VENV_PY" -m annelitrack "$@"
    ;;
esac
