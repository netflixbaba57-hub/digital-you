#!/usr/bin/env bash
# Digital You — make the backend permanent on Ubuntu (VM 20).
# Moves the venv out of /tmp, installs a systemd service so the backend
# auto-starts on every boot, and verifies /health.
# Run as the normal user (NOT sudo):  bash make-permanent-ubuntu.sh
# Optional local AI brain:            bash make-permanent-ubuntu.sh --with-ollama
set -euo pipefail

APP_DIR="${APP_DIR:-$HOME/digital-you}"
BACKEND="$APP_DIR/backend"
VENV="$BACKEND/.venv"
SERVICE="digital-you"
WITH_OLLAMA=0
[ "${1:-}" = "--with-ollama" ] && WITH_OLLAMA=1

[ -f "$BACKEND/main.py" ] || { echo "ERROR: $BACKEND/main.py not found. Clone the repo first."; exit 1; }

echo "== 1/5 Python venv (permanent, not /tmp) =="
if ! python3 -m venv --help >/dev/null 2>&1; then
  sudo apt-get update -qq && sudo apt-get install -y python3-venv
fi
[ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
"$VENV/bin/pip" install -q --upgrade pip
"$VENV/bin/pip" install -q -r "$BACKEND/requirements.txt"
# Voice deps live in a separate file; keep them so a reinstall never loses voice.
[ -f "$BACKEND/requirements-voice.txt" ] && "$VENV/bin/pip" install -q -r "$BACKEND/requirements-voice.txt"
[ -f "$BACKEND/.env" ] || cp "$BACKEND/.env.example" "$BACKEND/.env"
echo "venv OK: $VENV"

if [ "$WITH_OLLAMA" = "1" ]; then
  echo "== Ollama + small model (VM has 4 GB RAM; llama3.1:8b will NOT fit) =="
  command -v ollama >/dev/null 2>&1 || curl -fsSL https://ollama.com/install.sh | sh
  sudo systemctl enable --now ollama
  ollama pull qwen2.5:1.5b
  sed -i 's/^OLLAMA_MODEL=.*/OLLAMA_MODEL=qwen2.5:1.5b/' "$BACKEND/.env"
  echo "Ollama OK: qwen2.5:1.5b (slow on 4 CPU, but real replies instead of fallback)"
fi

echo "== 2/5 Stop old backends (system service on 8000 + temporary one on 1123) =="
# The old system unit may still be running on port 8000. If it stays up,
# "enable --now" below is a no-op (already active) and the new 1123 unit
# never starts -- so stop it explicitly first. Its unit file is backed up
# in step 3 before being overwritten.
sudo systemctl stop "$SERVICE" 2>/dev/null || true
OLD_PID="$(ss -ltnp 2>/dev/null | awk '/:1123 /{print $NF}' | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2 || true)"
if [ -n "${OLD_PID:-}" ]; then
  # If the temporary 1123 backend runs as a user service with
  # Restart=on-failure, killing its PID alone makes systemd restart it and
  # fight the new service for the port. Stop its unit instead when known.
  OLD_UNIT="$(grep -o '[A-Za-z0-9_.@-]*\.service' "/proc/$OLD_PID/cgroup" 2>/dev/null | tail -1 || true)"
  # Only a user-slice unit is stopped this way; the system unit was already
  # stopped above, even when both share the name digital-you.service.
  if [ -n "${OLD_UNIT:-}" ] && grep -q 'user\.slice' "/proc/$OLD_PID/cgroup" 2>/dev/null; then
    systemctl --user stop "$OLD_UNIT" 2>/dev/null || true
    systemctl --user disable "$OLD_UNIT" 2>/dev/null || true
    echo "stopped temporary user service $OLD_UNIT"
  fi
  kill "$OLD_PID" 2>/dev/null || true; sleep 2; echo "stopped old PID $OLD_PID"
fi

echo "== 3/5 systemd service (auto-start on boot, auto-restart on crash) =="
if [ -f "/etc/systemd/system/$SERVICE.service" ]; then
  BACKUP="/etc/systemd/system/$SERVICE.service.bak-$(date +%Y%m%d-%H%M%S)"
  sudo cp -a "/etc/systemd/system/$SERVICE.service" "$BACKUP"
  echo "old unit backed up: $BACKUP"
fi
sudo tee "/etc/systemd/system/$SERVICE.service" >/dev/null <<EOF
[Unit]
Description=Digital You backend
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$BACKEND
ExecStart=$VENV/bin/python -m uvicorn main:app --host 0.0.0.0 --port 1123
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

echo "== 4/5 Enable + start =="
sudo systemctl daemon-reload
sudo systemctl enable "$SERVICE"
sudo systemctl restart "$SERVICE"

echo "== 5/5 Health check =="
for i in $(seq 1 15); do
  if curl -fsS http://localhost:1123/health; then echo; break; fi
  [ "$i" = "15" ] && { echo "FAILED — check: sudo journalctl -u $SERVICE -n 50"; exit 1; }
  sleep 2
done
echo "enabled: $(systemctl is-enabled "$SERVICE")  active: $(systemctl is-active "$SERVICE")"
AUTH_CODE="$(curl -s -o /dev/null -w '%{http_code}' http://localhost:1123/api/memory || true)"
echo "unauthenticated /api/memory: HTTP $AUTH_CODE (401 expected -- login gate on)"
if ss -ltn 2>/dev/null | grep -q ':8000 '; then
  echo "WARNING: something still listens on port 8000 -- check: ss -ltnp | grep 8000"
fi
LAN_IP="$(hostname -I | awk '{print $1}')"
echo "DONE. Backend permanent hai — reboot ke baad khud start hoga."
echo "LAN: http://$LAN_IP:1123/health   |   Status: systemctl status $SERVICE"
