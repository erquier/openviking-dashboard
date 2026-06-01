#!/usr/bin/env python3
"""
Multi-threaded OpenViking Dashboard — proxy server.

Injects API key server-side (avoids CORS preflight), serves a dashboard UI,
and proxies all /api/*, /health, /docs calls to the OpenViking backend.

Configuration via environment variables:
  OV_ENDPOINT   — OpenViking backend URL (default: http://127.0.0.1:1933)
  OV_PORT       — Dashboard listen port  (default: 1934)
  OV_HOST       — Dashboard bind address (default: 0.0.0.0)
  OV_API_KEY    — API key for OpenViking auth (required)
  OV_DASHBOARD  — Path to dashboard HTML file (default: ./dashboard.html)
  OV_WORKSPACE  — OpenViking workspace path for viking:// resolution (default: ./workspace/viking)
"""

import http.server
import urllib.request
import urllib.error
import json
import socketserver
import os
import pathlib
import datetime
import urllib.parse

# ─── Configuration ────────────────────────────────────────────────────────────
OPENVIKING = os.environ.get("OV_ENDPOINT", "http://127.0.0.1:1933")
PORT = int(os.environ.get("OV_PORT", "1934"))
HOST = os.environ.get("OV_HOST", "0.0.0.0")
DASHBOARD = os.environ.get("OV_DASHBOARD", os.path.join(os.path.dirname(__file__), "dashboard.html"))
API_KEY = os.environ.get("OV_API_KEY", "Bearer CHANGE_ME")
if API_KEY == "Bearer CHANGE_ME":
    print("⚠️  WARNING: OV_API_KEY is not set. The dashboard will fail to authenticate.")

# Directories the built-in MD reader can browse (relative or absolute)
MD_ROOTS = os.environ.get("OV_MD_ROOTS", "/home/").split(",")

# Filesystem base for viking:// URI resolution
# viking://{scope}/{...} → workspace/viking/default/{scope}/{...}
VIKING_WORKSPACE = os.environ.get("OV_WORKSPACE", os.path.join(os.path.dirname(__file__), "workspace", "viking"))


# ─── Markdown Helpers ─────────────────────────────────────────────────────────

def _md_list(dir_path):
    """List directories and .md files in dir_path."""
    p = pathlib.Path(dir_path).resolve()
    if not p.is_dir():
        return {"status": "error", "error": {"message": "Not a directory"}}, 400
    entries = []
    try:
        for entry in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
            if entry.name.startswith("."):
                continue
            is_dir = entry.is_dir()
            is_md = entry.suffix.lower() in (".md", ".markdown")
            if not is_dir and not is_md:
                continue
            entries.append({
                "name": entry.name,
                "path": str(entry.resolve()),
                "is_dir": is_dir,
                "size": entry.stat().st_size if not is_dir else 0,
            })
        return {"status": "ok", "result": {"path": str(p), "entries": entries}}, 200
    except PermissionError:
        return {"status": "error", "error": {"message": "Permission denied"}}, 403
    except Exception as e:
        return {"status": "error", "error": {"message": str(e)}}, 500


def _md_read(file_path):
    """Read and return a .md file."""
    p = pathlib.Path(file_path).resolve()
    if not p.is_file():
        return {"status": "error", "error": {"message": "Not a file"}}, 400
    ext = p.suffix.lower()
    if ext not in (".md", ".markdown"):
        return {"status": "error", "error": {"message": "Not a markdown file"}}, 400
    try:
        content = p.read_text(encoding="utf-8", errors="replace")
        return {"status": "ok", "result": {
            "path": str(p),
            "name": p.name,
            "content": content,
            "size": len(content),
        }}, 200
    except PermissionError:
        return {"status": "error", "error": {"message": "Permission denied"}}, 403
    except Exception as e:
        return {"status": "error", "error": {"message": str(e)}}, 500


def _viking_to_path(viking_uri):
    """Convert viking:// URI to filesystem path."""
    rel = viking_uri.replace("viking://", "", 1)
    return os.path.join(VIKING_WORKSPACE, "default", rel)


def _md_viking_read(viking_uri):
    """Read a file via its viking:// URI."""
    p = pathlib.Path(_viking_to_path(viking_uri)).resolve()
    if not p.is_file():
        return {"status": "error", "error": {"message": f"Not found: {viking_uri}"}}, 404
    ext = p.suffix.lower()
    if ext not in (".md", ".markdown"):
        return {"status": "error", "error": {"message": "Not a markdown file"}}, 400
    try:
        content = p.read_text(encoding="utf-8", errors="replace")
        return {"status": "ok", "result": {
            "path": str(p),
            "uri": viking_uri,
            "name": p.name,
            "content": content,
            "size": len(content),
        }}, 200
    except PermissionError:
        return {"status": "error", "error": {"message": "Permission denied"}}, 403
    except Exception as e:
        return {"status": "error", "error": {"message": str(e)}}, 500


def _enrich_tree(tree_data):
    """Enrich /api/v1/fs/tree response with full modFull from filesystem stat."""
    if not isinstance(tree_data, dict) or tree_data.get("status") != "ok":
        return tree_data
    results = tree_data.get("result")
    if not isinstance(results, list):
        return tree_data
    for item in results:
        if item.get("isDir"):
            continue
        uri = item.get("uri", "")
        if not uri:
            continue
        fpath = _viking_to_path(uri)
        try:
            st = os.stat(fpath)
            ts = datetime.datetime.fromtimestamp(st.st_mtime)
            item["modFull"] = ts.strftime("%Y-%m-%d %H:%M:%S")
        except (OSError, ValueError):
            pass
    return tree_data


# ─── HTTP Handler ─────────────────────────────────────────────────────────────

class Handler(http.server.BaseHTTPRequestHandler):

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _proxy(self, method, path, body=None):
        url = f"{OPENVIKING}{path}"
        req = urllib.request.Request(url, data=body, method=method)
        req.add_header("Authorization", API_KEY)
        req.add_header("X-OpenViking-Account", "default")
        req.add_header("X-OpenViking-User", "default")
        if body:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = resp.read()
                ct = resp.headers.get("Content-Type", "application/json")
                self.send_response(resp.status)
                self._cors()
                self.send_header("Content-Type", ct)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                self.wfile.flush()
        except urllib.error.HTTPError as e:
            data = e.read()
            self.send_response(e.code)
            self._cors()
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            self.wfile.flush()
        except Exception as e:
            err = json.dumps({"error": str(e)}).encode()
            self.send_response(502)
            self._cors()
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(err)))
            self.end_headers()
            self.wfile.write(err)
            self.wfile.flush()

    def _proxy_enriched(self, method, path, body=None):
        """Proxy request and enrich response with filesystem stat data."""
        url = f"{OPENVIKING}{path}"
        req = urllib.request.Request(url, data=body, method=method)
        req.add_header("Authorization", API_KEY)
        req.add_header("X-OpenViking-Account", "default")
        req.add_header("X-OpenViking-User", "default")
        if body:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = resp.read()
                try:
                    decoded = json.loads(data)
                    enriched = _enrich_tree(decoded)
                    data = json.dumps(enriched).encode()
                except (json.JSONDecodeError, Exception):
                    pass
                self.send_response(resp.status)
                self._cors()
                ct = resp.headers.get("Content-Type", "application/json")
                self.send_header("Content-Type", ct)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                self.wfile.flush()
        except urllib.error.HTTPError as e:
            data = e.read()
            self.send_response(e.code)
            self._cors()
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            self.wfile.flush()
        except Exception as e:
            err = json.dumps({"error": str(e)}).encode()
            self.send_response(502)
            self._cors()
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(err)))
            self.end_headers()
            self.wfile.write(err)
            self.wfile.flush()

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def _json_response(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self._cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        self.wfile.flush()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)

        if parsed.path.startswith("/md/list"):
            dir_path = params.get("path", [MD_ROOTS[0] if MD_ROOTS else "/"])[0]
            data, code = _md_list(dir_path)
            self._json_response(data, code)
        elif parsed.path.startswith("/md/read"):
            file_path = params.get("path", [""])[0]
            if not file_path:
                self._json_response({"status": "error", "error": {"message": "Missing path"}}, 400)
            else:
                data, code = _md_read(file_path)
                self._json_response(data, code)
        elif parsed.path.startswith("/md/viking-read"):
            uri = params.get("uri", [""])[0]
            if not uri:
                self._json_response({"status": "error", "error": {"message": "Missing uri"}}, 400)
            else:
                data, code = _md_viking_read(uri)
                self._json_response(data, code)
        elif self.path in ("/", "/index.html"):
            try:
                with open(DASHBOARD, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self._cors()
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(data)
                self.wfile.flush()
            except Exception as e:
                err = json.dumps({"error": str(e)}).encode()
                self.send_response(500)
                self._cors()
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(err)))
                self.end_headers()
                self.wfile.write(err)
        elif parsed.path.startswith("/api/v1/fs/tree"):
            self._proxy_enriched("GET", self.path)
        elif parsed.path.startswith("/api/") or parsed.path in ("/health", "/ready", "/metrics", "/docs"):
            self._proxy("GET", self.path)
        elif parsed.path == "/ov-logo.svg":
            logo_path = os.path.join(os.path.dirname(DASHBOARD), "ov-logo.svg")
            try:
                with open(logo_path, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self._cors()
                self.send_header("Content-Type", "image/svg+xml")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "max-age=86400")
                self.end_headers()
                self.wfile.write(data)
                self.wfile.flush()
            except Exception as e:
                err = json.dumps({"error": str(e)}).encode()
                self.send_response(500)
                self._cors()
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(err)))
                self.end_headers()
                self.wfile.write(err)
        else:
            err = json.dumps({"error": self.path}).encode()
            self.send_response(404)
            self._cors()
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(err)))
            self.end_headers()
            self.wfile.write(err)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length) if length > 0 else None
        self._proxy("POST", self.path, body)

    def do_DELETE(self):
        self._proxy("DELETE", self.path)

    def log_message(self, fmt, *args):
        pass


class ThreadedServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    srv = ThreadedServer((HOST, PORT), Handler)
    print(f"🌐 OpenViking Dashboard → http://{HOST}:{PORT}")
    print(f"   Backend: {OPENVIKING}")
    print(f"   HTML:    {DASHBOARD}")
    print(f"   Key set: {'✅' if API_KEY != 'Bearer CHANGE_ME' else '❌ — set OV_API_KEY'}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        srv.server_close()
