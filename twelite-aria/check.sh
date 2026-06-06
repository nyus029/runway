#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

PORT="${TWELITE_PORT:-/dev/serial/by-id/usb-MONOWIRELESS_TWELITE-STICK_S1ADTEHO-if00-port0}"
SECONDS_TO_WAIT="${1:-30}"

echo "== Host =="
hostname
uname -a

echo
echo "== USB =="
lsusb | grep -iE 'MONOWIRELESS|TWELITE|0403:6015' || true
ls -l "$PORT" /dev/ttyUSB* 2>/dev/null || true

echo
echo "== Python =="
. .venv/bin/activate
python --version
python -m pip show mwings pyserial | sed -n '1,80p'

echo
echo "== Serial ports =="
python list_ports.py || true

echo
echo "== Receive test (${SECONDS_TO_WAIT}s) =="
timeout "${SECONDS_TO_WAIT}s" python receive_aria.py --json-only --no-log || {
  status=$?
  if [[ "$status" -eq 124 ]]; then
    echo "No ARIA packet received within ${SECONDS_TO_WAIT}s."
  else
    exit "$status"
  fi
}
