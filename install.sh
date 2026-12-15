#!/usr/bin/env bash
# AnneliTrack installer for Linux and macOS.
#
#   ./install.sh          (or: bash install.sh)
#
# Finds a Python >= 3.10, creates .venv/ in this folder, installs all
# dependencies + AnneliTrack itself (editable), and verifies the install.
# Safe to re-run: an existing healthy .venv is reused, a broken one is rebuilt.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
cd "$SCRIPT_DIR"
VENV_DIR="$SCRIPT_DIR/.venv"
VENV_PY="$VENV_DIR/bin/python"

if [ -t 1 ]; then
  BOLD=$'\033[1m'; GREEN=$'\033[32m'; YELLOW=$'\033[33m'; RED=$'\033[31m'; RESET=$'\033[0m'
else
  BOLD=''; GREEN=''; YELLOW=''; RED=''; RESET=''
fi

info() { printf '%s\n' "$*"; }
ok()   { printf '%s✓%s %s\n' "$GREEN" "$RESET" "$*"; }
warn() { printf '%s!%s %s\n' "$YELLOW" "$RESET" "$*" >&2; }
die()  { printf '%s✗ ERROR:%s %b\n' "$RED" "$RESET" "$*" >&2; exit 1; }

is_supported_python() {
  # $1 = python executable; succeeds if it is Python >= 3.10
  [ -n "$1" ] && "$1" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1
}

python_hint() {
  case "$(uname -s)" in
    Darwin)
      info "  Install Python 3.11+ from https://www.python.org/downloads/"
      info "  or, with Homebrew:  brew install python@3.12"
      ;;
    Linux)
      info "  Install Python 3.10+ with your package manager, e.g.:"
      info "    Debian/Ubuntu:  sudo apt update && sudo apt install python3 python3-venv python3-tk"
      info "    Fedora:         sudo dnf install python3"
      info "    Arch:           sudo pacman -S python"
      info "  or download it from https://www.python.org/downloads/"
      ;;
    *)
      info "  Download Python 3.10+ from https://www.python.org/downloads/"
      ;;
  esac
}

find_python() {
  local candidates=()
  [ -n "${PYTHON:-}" ] && candidates+=("$PYTHON")
  candidates+=(/usr/bin/python3.13 python3.13 /usr/bin/python3.12 python3.12
               /usr/bin/python3.11 python3.11 /usr/bin/python3.10 python3.10
               python3 /usr/bin/python3 python)
  local cand path first_supported=""
  for cand in "${candidates[@]}"; do
    if [ -x "$cand" ]; then
      path="$cand"
    else
      path="$(command -v "$cand" 2>/dev/null || true)"
    fi
    [ -n "$path" ] || continue
    is_supported_python "$path" || continue
    [ -z "$first_supported" ] && first_supported="$path"
    # Prefer an interpreter that can actually create venvs (some minimal
    # builds lack venv/ensurepip and fail later with a confusing error).
    if "$path" -c 'import venv, ensurepip' >/dev/null 2>&1; then
      printf '%s' "$path"
      return 0
    fi
  done
  if [ -n "$first_supported" ]; then
    printf '%s' "$first_supported"
    return 0
  fi
  return 1
}

printf '%sAnneliTrack installer%s\n\n' "$BOLD" "$RESET"

# ---------------------------------------------------------------- Python
PYTHON_BIN="${PYTHON:-}"
if [ -n "$PYTHON_BIN" ] && ! is_supported_python "$(command -v "$PYTHON_BIN" 2>/dev/null || echo "$PYTHON_BIN")"; then
  warn "PYTHON='$PYTHON_BIN' is not Python >= 3.10 — ignoring it and searching PATH."
  PYTHON_BIN=""
fi
if [ -z "$PYTHON_BIN" ]; then
  if ! PYTHON_BIN="$(find_python)"; then
    die "No Python >= 3.10 found on this machine.\nAnneliTrack requires Python 3.10 or newer.\n$(python_hint)"
  fi
fi
ok "Found Python: $("$PYTHON_BIN" --version 2>&1)  ($PYTHON_BIN)"

# Better hint if the interpreter cannot create venvs (common on Debian/Ubuntu)
if ! "$PYTHON_BIN" -c 'import venv, ensurepip' >/dev/null 2>&1; then
  warn "This Python may lack venv support. If creation below fails, install it with:"
  case "$(uname -s)" in
    Linux) info "    sudo apt install python3-venv python3-tk   # Debian/Ubuntu (package name follows your python3.x version)" ;;
  esac
fi

# ---------------------------------------------------------------- Py venv
if [ -x "$VENV_PY" ] && is_supported_python "$VENV_PY" && "$VENV_PY" -c 'import venv' >/dev/null 2>&1; then
  ok "Reusing existing virtual environment: .venv/"
else
  if [ -e "$VENV_DIR" ]; then
    warn "Existing .venv/ is missing or unusable — recreating it."
    [ "$VENV_DIR" = "$SCRIPT_DIR/.venv" ] || die "Refusing to delete unexpected path: $VENV_DIR"
    rm -rf "$VENV_DIR"
  fi
  info "Creating virtual environment in .venv/ ..."
  if ! "$PYTHON_BIN" -m venv "$VENV_DIR"; then
    warn "venv creation failed — retrying with --copies (some Python builds/filesystems need it) ..."
    rm -rf "$VENV_DIR"
    if ! "$PYTHON_BIN" -m venv --copies "$VENV_DIR"; then
      warn "Still failing — retrying with a pre-created lib64/ directory (works around filesystems without symlink support, e.g. exFAT) ..."
      rm -rf "$VENV_DIR"
      mkdir -p "$VENV_DIR/lib64"
      if ! "$PYTHON_BIN" -m venv --copies "$VENV_DIR"; then
        die "Failed to create the virtual environment.\nCommon causes:\n  * venv support is not installed. On Debian/Ubuntu: sudo apt install python3-venv python3-tk (version-specific, e.g. python3.12-venv python3.12-tk)\n  * this folder is on a filesystem without symlink support (exFAT/FAT32, some external/NTFS drives) — clone/move the project to your internal drive and re-run ./install.sh\n  * your default Python cannot build venvs — point PYTHON at a system Python, e.g.:  PYTHON=/usr/bin/python3 ./install.sh\nThen re-run ./install.sh"
      fi
    fi
  fi
  ok "Virtual environment created."
fi

# ---------------------------------------------------------------- Packages
info "Upgrading pip ..."
"$VENV_PY" -m pip install --upgrade pip >/dev/null || die "pip upgrade failed (check your internet connection)."

info "Installing AnneliTrack dependencies (this can take a few minutes) ..."
"$VENV_PY" -m pip install -r requirements.txt || die "Installing requirements.txt failed."
"$VENV_PY" -m pip install -e ".[gui]" || die "Installing AnneliTrack itself (pip install -e .) failed."
ok "Dependencies installed."

# ---------------------------------------------------------------- Verify
info "Verifying installation ..."
if ! "$VENV_PY" -c 'import annelitrack, cv2, matplotlib, numpy, openpyxl, pandas, yaml' >/dev/null 2>&1; then
  die "Verification failed: a required package could not be imported.\nTry re-running ./install.sh, or check the pip output above."
fi
"$VENV_PY" -m annelitrack --help >/dev/null 2>&1 || die "Verification failed: 'python -m annelitrack --help' did not run."
ok "AnneliTrack imports and the CLI runs."

if "$VENV_PY" -c 'import tkinter' >/dev/null 2>&1; then
  ok "Tkinter available — the GUI will launch."
else
  warn "Tkinter not found in this Python, so the GUI window cannot open (the CLI still works)."
  case "$(uname -s)" in
    Darwin) info "  Fix: install a python.org / Homebrew Python, which bundles Tkinter:  brew install python@3.12" ;;
    Linux)  info "  Fix (Debian/Ubuntu):  sudo apt install python3-tk   # use the package matching your Python, e.g. python3.12-tk" ;;
  esac
fi

# Make the launchers executable (needed when downloaded as a .zip)
chmod +x "$SCRIPT_DIR/run.sh" "$SCRIPT_DIR/install.sh" 2>/dev/null || true
[ -f "$SCRIPT_DIR/run.command" ] && chmod +x "$SCRIPT_DIR/run.command" 2>/dev/null || true

printf '\n%sInstallation complete!%s\n\n' "$GREEN" "$RESET"
printf '  Launch the GUI:        %s./run.sh%s\n' "$BOLD" "$RESET"
printf '  Run via CLI:           %s./run.sh --cli run --config config/experiment.yaml%s\n' "$BOLD" "$RESET"
printf '  Or activate the venv:  %ssource .venv/bin/activate%s  then  %sannelitrack gui%s\n\n' "$BOLD" "$RESET" "$BOLD" "$RESET"
