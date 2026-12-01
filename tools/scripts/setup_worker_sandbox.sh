#!/usr/bin/env bash
set -euo pipefail

# Provision unprivileged worker isolation for non-owner SaaS builds.
# Review with --dry-run before running during a scheduled maintenance window.

DRY_RUN=0
if [[ "${1:-}" == "--dry-run" ]]; then
  DRY_RUN=1
fi

run() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "[dry-run] $*"
  else
    eval "$@"
  fi
}

WORKER_USER="tpt-worker"
OWNER_ROOT="/opt/tpt/TPT"
DATA_DIR="/opt/tpt/data"
WS_BASE="/opt/tpt/workspaces"
DROPIN_DIR="/etc/systemd/system/tpt-control-center.service.d"

if ! id "$WORKER_USER" >/dev/null 2>&1; then
  run "useradd --system --no-create-home --shell /usr/sbin/nologin $WORKER_USER"
fi

run "chown root:root $DATA_DIR && chmod 700 $DATA_DIR"
for dir in tools shared stages brand-vault .venv; do
  if [[ -e "$OWNER_ROOT/$dir" ]]; then
    run "chmod -R go-w $OWNER_ROOT/$dir"
  fi
done
run "chmod go-w $OWNER_ROOT/HERMES_PLAYBOOK.md"

if [[ -d "$WS_BASE" ]]; then
  run "chown -R $WORKER_USER:$WORKER_USER $WS_BASE"
fi

run "mkdir -p $DROPIN_DIR"
if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "[dry-run] write $DROPIN_DIR/20-worker-sandbox.conf with Environment=TPT_WORKER_USER=$WORKER_USER"
else
  cat >"$DROPIN_DIR/20-worker-sandbox.conf" <<EOF
[Service]
Environment=TPT_WORKER_USER=$WORKER_USER
EOF
  echo "Wrote $DROPIN_DIR/20-worker-sandbox.conf. Reload systemd and restart tpt-control-center when no builds are running."
fi
