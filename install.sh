#!/usr/bin/env bash
# install.sh — set up venv, install deps, install and start the systemd unit.
set -euo pipefail

INSTALL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$INSTALL_DIR/venv"
SERVICE_NAME="claude-consultant"
SERVICE_FILE="$INSTALL_DIR/claude-consultant.service"
SYSTEMD_DIR="/etc/systemd/system"

echo "==> Install dir: $INSTALL_DIR"

# ------------------------------------------------------------------ #
# 1. Check prerequisites                                              #
# ------------------------------------------------------------------ #
if ! command -v python3.12 &>/dev/null; then
    echo "ERROR: python3.12 not found. Install it first." >&2
    exit 1
fi

if [[ ! -f "$INSTALL_DIR/.env" ]]; then
    echo "==> .env not found; copying .env.example"
    cp "$INSTALL_DIR/.env.example" "$INSTALL_DIR/.env"
    echo "    IMPORTANT: edit $INSTALL_DIR/.env and choose the backend and configure the service account"
fi

# ------------------------------------------------------------------ #
# 2. Create venv and install package                                  #
# ------------------------------------------------------------------ #
echo "==> Creating Python virtual environment"
python3.12 -m venv "$VENV"
"$VENV/bin/pip" install --quiet --upgrade pip

echo "==> Installing claude-consultant"
"$VENV/bin/pip" install --quiet -e "$INSTALL_DIR[dev]" 2>/dev/null || \
"$VENV/bin/pip" install --quiet -e "$INSTALL_DIR"

# Install test dependencies if available
"$VENV/bin/pip" install --quiet pytest pytest-asyncio httpx 2>/dev/null || true

# ------------------------------------------------------------------ #
# 3. Create log directory                                             #
# ------------------------------------------------------------------ #
LOG_DIR="${LOG_DIR:-$INSTALL_DIR/logs}"
mkdir -p "$LOG_DIR"
echo "==> Log directory: $LOG_DIR"

# ------------------------------------------------------------------ #
# 4. Install systemd unit (requires sudo)                             #
# ------------------------------------------------------------------ #
if [[ $EUID -ne 0 ]]; then
    echo "==> Installing systemd unit (requires sudo)"
    sudo cp "$SERVICE_FILE" "$SYSTEMD_DIR/$SERVICE_NAME.service"
    sudo systemctl daemon-reload
    sudo systemctl enable "$SERVICE_NAME"
    sudo systemctl restart "$SERVICE_NAME"
else
    cp "$SERVICE_FILE" "$SYSTEMD_DIR/$SERVICE_NAME.service"
    systemctl daemon-reload
    systemctl enable "$SERVICE_NAME"
    systemctl restart "$SERVICE_NAME"
fi

echo ""
echo "==> Done! Service status:"
systemctl status "$SERVICE_NAME" --no-pager || true
echo ""
echo "    Test with:"
echo "    source $INSTALL_DIR/.env"
echo '    curl -s -X POST http://localhost:8765/consult \'
echo '         -H "Authorization: Bearer $CONSULTANT_API_TOKEN" \'
echo '         -H "Content-Type: application/json" \'
echo '         -d '"'"'{"problem": "BGP session not establishing"}'"'"
