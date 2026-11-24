#!/usr/bin/env bash
# One-time Google Flow sign-in for the image lane, on a headless box.
#
#   bash tools/flow_login.sh start     # starts a private X session + loopback VNC
#   bash tools/flow_login.sh stop      # tears everything down
#
# While it is running, from your own machine:
#   ssh -L 5901:127.0.0.1:5901 <this-host>
# then point a VNC client at 127.0.0.1:5901 and sign in to Google in the window that opens.
#
# x11vnc binds to loopback only. Nothing is exposed publicly; the SSH tunnel is the only way in.
set -euo pipefail

DISPLAY_NUM=":91"
VNC_PORT="5901"
HOME_DIR="${GFLOW_CLI_HOME:-$HOME/.gflow}"
export PATH="$HOME/.local/bin:$PATH"

stop_all() {
  pkill -f "x11vnc .*-rfbport ${VNC_PORT}" 2>/dev/null || true
  pkill -f "Xvfb ${DISPLAY_NUM}" 2>/dev/null || true
  pkill -f "gflow auth login" 2>/dev/null || true
  echo "stopped"
}

case "${1:-start}" in
  stop) stop_all ;;
  start)
    stop_all >/dev/null 2>&1 || true
    command -v Xvfb >/dev/null || { echo "Xvfb missing"; exit 1; }
    command -v x11vnc >/dev/null || { echo "x11vnc missing"; exit 1; }
    Xvfb "${DISPLAY_NUM}" -screen 0 1440x900x24 >/tmp/flow-xvfb.log 2>&1 &
    sleep 2
    x11vnc -display "${DISPLAY_NUM}" -rfbport "${VNC_PORT}" -localhost -forever -shared \
           -nopw -quiet >/tmp/flow-x11vnc.log 2>&1 &
    sleep 1
    echo "VNC up on 127.0.0.1:${VNC_PORT} (loopback only)."
    echo "Tunnel:  ssh -L ${VNC_PORT}:127.0.0.1:${VNC_PORT} <user>@<this-host>"
    echo "Opening the Flow sign-in window..."
    DISPLAY="${DISPLAY_NUM}" GFLOW_CLI_HOME="${HOME_DIR}" \
      nohup gflow auth login --browser internal >/tmp/flow-login.log 2>&1 &
    sleep 4
    tail -5 /tmp/flow-login.log || true
    echo
    echo "When the sign-in finishes:  bash $0 stop   then  gflow auth status"
    ;;
  *) echo "usage: $0 [start|stop]"; exit 2 ;;
esac
