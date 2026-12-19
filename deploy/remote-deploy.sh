#!/usr/bin/env bash
# Runs on the VPS after the program files are copied. Installs dependencies when they change,
# updates the systemd unit, restarts the service and waits for it to answer.
set -euo pipefail
app=${1:-/opt/bandung-vps}
version=${2:-unknown}
cd "$app"

if [ ! -x .venv/bin/python ]; then python3 -m venv .venv; fi
want=$(sha256sum requirements-vps.txt | cut -d' ' -f1)
have=$(cat .venv/.requirements 2>/dev/null || true)
if [ "$want" != "$have" ]; then
  .venv/bin/python -m pip install --no-cache-dir -q -r requirements-vps.txt
  echo "$want" > .venv/.requirements
fi

if ! cmp -s bandung-vps.service /etc/systemd/system/bandung-vps.service; then
  sudo -n install -m 644 bandung-vps.service /etc/systemd/system/bandung-vps.service
  sudo -n systemctl daemon-reload
fi
if [ ! -e /etc/bandung-vps.conf ]; then
  sudo -n install -m 644 bandung-vps.conf.example /etc/bandung-vps.conf
fi
sudo -n systemctl enable bandung-vps >/dev/null 2>&1 || true
sudo -n systemctl restart bandung-vps

for _ in $(seq 1 30); do
  if curl -fsS -o /dev/null http://127.0.0.1:8765/status; then
    echo "Bandung Traffic Atlas $version is running"
    exit 0
  fi
  sleep 2
done
echo "The service did not answer within 60 seconds" >&2
sudo -n journalctl -u bandung-vps -n 40 --no-pager >&2 || true
exit 1
