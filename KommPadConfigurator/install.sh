#!/usr/bin/env bash
set -euo pipefail

GREEN='\033[0;32m'
RED='\033[0;31m'
NC='\033[0m'

info()  { echo -e "${GREEN}$1${NC}"; }
error() { echo -e "${RED}$1${NC}" >&2; }

# --- Check Python version ---
PYTHON_CMD=""
if command -v python3 &>/dev/null; then
    PYTHON_CMD=python3
elif command -v python &>/dev/null; then
    PYTHON_CMD=python
else
    error "Error: Python 3 not found. Please install Python >=3.12 first."
    exit 1
fi

PY_VERSION=$($PYTHON_CMD -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
PY_MAJOR=$(echo "$PY_VERSION" | cut -d. -f1)
PY_MINOR=$(echo "$PY_VERSION" | cut -d. -f2)

if [ "$PY_MAJOR" -lt 3 ] || { [ "$PY_MAJOR" -eq 3 ] && [ "$PY_MINOR" -lt 12 ]; }; then
    error "Error: Python $PY_VERSION detected, but >=3.12 is required."
    exit 1
fi
info "Python $PY_VERSION detected."

# --- Check/install uv ---
if command -v uv &>/dev/null; then
    info "uv is already installed."
else
    if ! command -v curl &>/dev/null; then
        error "Error: curl is required to install uv. Please install curl first."
        exit 1
    fi
    info "Installing uv..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
    if ! command -v uv &>/dev/null; then
        error "Error: uv installation failed."
        exit 1
    fi
    info "uv installed successfully."
fi

# --- Sync dependencies ---
info "Syncing dependencies..."
uv sync

info ""
info "Install complete! Run with: ./run.sh"
