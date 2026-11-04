#!/bin/bash
cd "$(dirname "$0")"
PORT=$(python3 -c "import json;print(json.load(open('config.json')).get('port',8765))")
if curl -s "http://127.0.0.1:$PORT/" | grep -q "Oak & Wonder"; then open "http://localhost:$PORT"; exit 0; fi
if lsof -nP -iTCP:$PORT -sTCP:LISTEN >/dev/null 2>&1; then echo "Port $PORT is used by another app. Change \"port\" in config.json and try again."; read -n1; exit 1; fi
(sleep 1.5; open "http://localhost:$PORT") &
python3 server.py
