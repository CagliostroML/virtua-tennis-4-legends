#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -f "$SCRIPT_DIR/tools/install_full_84.py" ]; then
    TOOLS_DIR="$SCRIPT_DIR/tools"
    if [ -f "$SCRIPT_DIR/resource.bin" ]; then
        GAME_DIR="$SCRIPT_DIR"
    elif [ -f "$SCRIPT_DIR/game/resource.bin" ]; then
        GAME_DIR="$SCRIPT_DIR/game"
    else
        GAME_DIR="$SCRIPT_DIR"
    fi
else
    TOOLS_DIR="$SCRIPT_DIR"
    PARENT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
    if [ -f "$PARENT_DIR/game/resource.bin" ]; then
        GAME_DIR="$PARENT_DIR/game"
    else
        GAME_DIR="$PARENT_DIR"
    fi
fi

PY_BIN=""
for cand in python3 python; do
    if command -v "$cand" >/dev/null 2>&1; then
        PY_BIN="$cand"
        break
    fi
done

if [ -z "$PY_BIN" ]; then
    echo "[ERROR] Python 3 not found. Please install python3." >&2
    exit 1
fi

# Handle PEP 668 / SteamOS / Debian/Ubuntu managed environments seamlessly via local .vt4_venv
if ! "$PY_BIN" -c "import PIL, numpy" >/dev/null 2>&1; then
    VENV_DIR="$GAME_DIR/.vt4_venv"
    if [ ! -x "$VENV_DIR/bin/python" ]; then
        echo "[Setup] Creating local Python venv ($VENV_DIR) for Pillow + NumPy..."
        "$PY_BIN" -m venv "$VENV_DIR" || true
    fi
    if [ -x "$VENV_DIR/bin/python" ]; then
        if ! "$VENV_DIR/bin/python" -c "import PIL, numpy" >/dev/null 2>&1; then
            "$VENV_DIR/bin/pip" install --quiet pillow numpy
        fi
        PY_BIN="$VENV_DIR/bin/python"
    fi
fi

echo "=== Virtua Tennis 4: Legends & Next-Gen — Linux/SteamOS 1-Click Installer ==="
echo "Target VT4 folder: $GAME_DIR"
exec "$PY_BIN" -u "$TOOLS_DIR/install_full_84.py" --game-dir "$GAME_DIR" --auto-pip "$@"
