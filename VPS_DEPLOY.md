# Deploy the Oak & Wonder TpT Control Center on a VPS (public, password protected)

Hermes on the VPS: follow these steps in order. Run as root unless noted. Domain is optional; without one, use the server IP with port 8443.

## 1. Unpack
```bash
mkdir -p /opt/tpt && cd /opt/tpt
unzip ~/oak-wonder-tpt.zip -d /opt/tpt   # the zip contains a folder TPT/
cd /opt/tpt/TPT
```

## 2. Python environment
```bash
apt-get update && apt-get install -y python3 python3-venv python3-pip unzip fonts-dejavu-core
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install --with-deps chromium
chmod +x tools/py tools/ow 2>/dev/null || true
```

## 3. Secrets (not included in the zip)
Create `/opt/tpt/TPT/.env` with:
```
GEMINI_API_KEY=<ask the owner; never paste it in chat or logs>
```
`chmod 600 .env`

## 4. Point the dashboard at this server's Hermes
Edit `control-center/config.json` and set `hermes.bin` to the output of `which hermes` on this VPS (for example `/root/.local/bin/hermes`). Keep the other args. Copy the Hermes skill:
```bash
mkdir -p ~/.hermes/skills && cp -r hermes-skills/* ~/.hermes/skills/
```
Hermes must read `HERMES_PLAYBOOK.md` in the project folder for builds.

## 5. Run the dashboard as a service (stays on 127.0.0.1:8766, never exposed directly)
```bash
cat > /etc/systemd/system/tpt-control-center.service <<'UNIT'
[Unit]
Description=Oak & Wonder TpT Control Center
After=network.target
[Service]
WorkingDirectory=/opt/tpt/TPT/control-center
ExecStart=/opt/tpt/TPT/.venv/bin/python server.py
Restart=always
Environment=PATH=/root/.local/bin:/opt/tpt/TPT/.venv/bin:/usr/local/bin:/usr/bin:/bin
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload && systemctl enable --now tpt-control-center
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8766/   # expect 200
```

## 6. Public access with a password (Caddy: HTTPS + login prompt)
```bash
apt-get install -y caddy
caddy hash-password        # owner types the password here; copy the $2a$... hash it prints
```
Write `/etc/caddy/Caddyfile` (use the domain if one points at this server, else `:8443` and a self-signed cert via `tls internal`):
```
your-domain.com {
    basic_auth {
        yassine <PASTE_HASH_HERE>
    }
    reverse_proxy 127.0.0.1:8766
}
```
```bash
systemctl reload caddy
ufw allow 80,443/tcp 2>/dev/null || true   # or 8443/tcp if using the IP
```
Never open port 8766 in the firewall. Everything must go through Caddy so the password is always required.

## 7. Check
- Open the address in a browser: it must ask for username and password, then show the dashboard.
- Without the password it must return 401.
- Search Terms, Orders and Products tabs load; "Build with Hermes" starts this VPS's Hermes.

## Limits on the VPS
- **Upload to TpT** drives the owner's own signed-in Chrome on his Mac (remote debugging port 9222). On the VPS there is no such Chrome, so keep doing uploads from the Mac copy of the dashboard. Do not try to log into TpT from the VPS or bypass TpT's bot protection.
- Products built on the VPS live in `/opt/tpt/TPT/products/`; sync them to the Mac (rsync/scp) before uploading.
- Rules in `HERMES_PLAYBOOK.md` still apply: never publish or activate a TpT listing.
