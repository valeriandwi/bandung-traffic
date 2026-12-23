#!/bin/bash
set -eu
cd "$(dirname "$0")"
export PATH="/usr/local/bin:/opt/homebrew/bin:$PATH"
if curl -fsS --max-time 2 http://127.0.0.1:8765/status 2>/dev/null | grep '"states"' >/dev/null; then
  open http://127.0.0.1:8765/atlas
  exit 0
fi
if python3 -c "import cv2, requests, scipy, numpy, onnxruntime, psutil; assert tuple(map(int,cv2.__version__.split('.')[:2])) >= (4,10)" 2>/dev/null; then
  exec python3 traffic.py --open
fi
if [ ! -x .venv/bin/python ]; then python3 -m venv .venv; fi
if ! .venv/bin/python -c "import cv2, requests, scipy, numpy, onnxruntime, psutil" 2>/dev/null; then
  .venv/bin/python -m pip install --disable-pip-version-check --no-cache-dir -r requirements.txt
fi
exec .venv/bin/python traffic.py --open
