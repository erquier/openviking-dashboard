#!/usr/bin/env python3
"""Quick installer for the OpenViking Dashboard."""

import os
import sys
import subprocess
import shutil

DEST = os.environ.get("OV_HOME", "/opt/openviking-dashboard")

def run(cmd, **kw):
    print(f"$ {cmd}")
    subprocess.check_call(cmd, shell=True, **kw)

def main():
    print(f"📦 Installing OpenViking Dashboard to {DEST}")

    # 1. Create destination
    os.makedirs(DEST, exist_ok=True)

    # 2. Copy files
    src = os.path.dirname(os.path.abspath(__file__))
    for f in ["dashboard_server.py", "dashboard.html", "ov-logo.svg"]:
        shutil.copy2(os.path.join(src, f), os.path.join(DEST, f))
        print(f"   ✓ {f}")

    # 3. Create systemd service (optional)
    svc = f"""[Unit]
Description=OpenViking Dashboard Web UI
After=network.target openviking.service

[Service]
Type=simple
User={os.environ.get("USER", "root")}
ExecStart={sys.executable} {DEST}/dashboard_server.py
WorkingDirectory={DEST}
Restart=on-failure
RestartSec=5
Environment=OV_API_KEY=your_api_key_here

[Install]
WantedBy=multi-user.target
"""
    svc_path = "/etc/systemd/system/openviking-dashboard.service"
    print(f"\n📝 systemd service ready at {svc_path}")
    print("   ⚠️  Edit OV_API_KEY in the service file before starting")
    print(f"\n▶️  Start with: sudo systemctl enable --now openviking-dashboard")
    print(f"🌐 Open http://localhost:1934 in your browser")
    print(f"\n📖 Configuration (edit /etc/systemd/system/openviking-dashboard.service):")
    print(f"   OV_ENDPOINT  — OpenViking URL (default: http://127.0.0.1:1933)")
    print(f"   OV_PORT      — Dashboard port (default: 1934)")
    print(f"   OV_HOST      — Bind address (default: 0.0.0.0)")
    print(f"   OV_API_KEY   — Your OpenViking API key (REQUIRED)")
    print(f"   OV_WORKSPACE — Viking workspace path (default: {DEST}/workspace/viking)")

if __name__ == "__main__":
    main()
