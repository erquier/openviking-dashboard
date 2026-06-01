# 🏗️ OpenViking Dashboard

Web UI for [OpenViking](https://github.com/nousresearch/openviking) — a memory provider and context database for AI agents.

## Features

- **📊 Dashboard** — memory stats, agent activity, session overview
- **🔍 Búsqueda** — semantic search across all memories
- **📂 Filesystem Explorer** — browse viking:// trees
- **📝 Markdown Reader** — browse and read local .md files
- **🌡️ Memory Heatmap** — hot/warm/cold distribution, clickable per temperature
- **🕐 Timestamps** — every memory entry shows creation/modification time, sorted newest first
- **🔌 No external deps** — pure Python stdlib + vanilla JS, no npm/npx needed

## Requirements

- Python 3.9+
- OpenViking server running (v0.3.22+)
- OpenViking API key

## Quick Start

```bash
# 1. Clone and go
git clone https://github.com/YOUR_USER/openviking-dashboard.git
cd openviking-dashboard

# 2. Run (set your API key)
OV_API_KEY="Bearer your_key_here" python3 dashboard_server.py

# 3. Open http://localhost:1934
```

## Configuration (Environment Variables)

| Variable | Default | Description |
|---|---|---|
| `OV_ENDPOINT` | `http://127.0.0.1:1933` | OpenViking backend URL |
| `OV_PORT` | `1934` | Dashboard listen port |
| `OV_HOST` | `0.0.0.0` | Dashboard bind address |
| `OV_API_KEY` | *(required)* | `Bearer <your-key>` |
| `OV_DASHBOARD` | `./dashboard.html` | Path to the HTML file |
| `OV_WORKSPACE` | `./workspace/viking` | Viking workspace path |
| `OV_MD_ROOTS` | `/home/` | Comma-separated roots for the MD reader |

## systemd Service

```bash
sudo tee /etc/systemd/system/openviking-dashboard.service <<'SVC'
[Unit]
Description=OpenViking Dashboard Web UI
After=network.target openviking.service

[Service]
Type=simple
User=your_user
WorkingDirectory=/opt/openviking-dashboard
ExecStart=/usr/bin/python3 /opt/openviking-dashboard/dashboard_server.py
Restart=on-failure
RestartSec=5
Environment=OV_ENDPOINT=http://127.0.0.1:1933
Environment=OV_PORT=1934
Environment=OV_HOST=0.0.0.0
Environment=OV_API_KEY=Bearer your_api_key_here
Environment=OV_DASHBOARD=/opt/openviking-dashboard/dashboard.html
SVC

sudo systemctl daemon-reload
sudo systemctl enable --now openviking-dashboard
```

## Architecture

```
Browser ──→ Proxy (port 1934) ──→ OpenViking (port 1933)
                │
                ├── Serves dashboard.html at /
                ├── Proxies /api/* , /health, /docs to OpenViking
                ├── Injects API key server-side (no CORS preflight)
                ├── Adds /md/list and /md/read for local .md files
                └── Enriches /api/v1/fs/tree with file timestamps
```

## Why a Proxy?

OpenViking has no built-in web UI (only Swagger docs). This proxy:

1. **Serves a dashboard** at the root URL
2. **Injects auth server-side** — the JS never sends `Authorization` headers, avoiding CORS preflight
3. **Enriches responses** — adds full file timestamps to the filesystem tree
4. **Adds MD reader** — browse and read local markdown files

## License

MIT
