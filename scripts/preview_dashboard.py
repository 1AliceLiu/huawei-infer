#!/usr/bin/env python3
"""Live preview dashboard for the huawei-infer worker.

Shows every camera's MJPEG (already carrying ROI / finish overlays) with the
cumulative per-class and total vehicle counts underneath. It only proxies the
worker's existing HTTP endpoints, so it adds no camera/RTSP connections and no
inference load.

Ports:
  18195  page + /api proxy
  18190-18192  stream groups (separate origins so browsers do not cap the
               number of simultaneous MJPEG connections at six)
"""
import argparse
import json
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

GROUP_SIZE = 5
STREAM_PORTS = (18190, 18191, 18192)
PAGE_PORT = 18195


class Upstream:
    def __init__(self, base):
        self.base = base.rstrip("/")

    def json(self, path, timeout=5):
        with urllib.request.urlopen(self.base + path, timeout=timeout) as response:
            return json.load(response)

    def open(self, path, timeout=15):
        request = urllib.request.Request(self.base + path, headers={
            "User-Agent": "huawei-infer-preview-dashboard"})
        return urllib.request.urlopen(request, timeout=timeout)


class Handler(BaseHTTPRequestHandler):
    upstream = None
    stream_group = None       # (start, end) for stream-only ports, None = page port
    page = ""

    def log_message(self, *args):
        pass

    def _send(self, code, body, content_type):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path.startswith("/stream/"):
            self._stream(path)
        elif self.stream_group is not None:
            self.send_error(404)
        elif path in ("/", "/index.html"):
            self._send(200, self.page, "text/html; charset=utf-8")
        elif path == "/health":
            self._send(200, json.dumps({"ok": True}), "application/json")
        elif path == "/api/traffic/counts":
            self._proxy_json("/api/traffic/counts")
        elif path == "/api/traffic/cameras":
            self._proxy_json("/api/traffic/cameras")
        else:
            self.send_error(404)

    def _proxy_json(self, path):
        try:
            data = self.upstream.json(path)
            self._send(200, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")
        except Exception as error:  # noqa: BLE001
            self._send(502, json.dumps({"error": f"{type(error).__name__}: {error}"}),
                       "application/json; charset=utf-8")

    def _stream(self, path):
        try:
            index = int(path.rsplit("/", 1)[1])
        except ValueError:
            self.send_error(404)
            return
        if not 0 <= index < 14:
            self.send_error(404)
            return
        if self.stream_group is not None and not (
                self.stream_group[0] <= index < self.stream_group[1]):
            self.send_error(404)
            return
        try:
            upstream = self.upstream.open(f"/stream/{index}")
        except Exception:
            self.send_error(503)
            return
        self.send_response(200)
        self.send_header("Age", "0")
        self.send_header("Cache-Control", "no-cache, private")
        self.send_header("Pragma", "no-cache")
        self.send_header("Content-Type", upstream.headers.get(
            "Content-Type", "multipart/x-mixed-replace; boundary=frame"))
        self.end_headers()
        try:
            while True:
                chunk = upstream.read(16384)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        finally:
            upstream.close()


PAGE = """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>huawei-infer 实时预览</title>
<style>
:root{color-scheme:dark}
body{margin:0;background:#0b0f14;color:#e5edf7;font:13px/1.4 system-ui,-apple-system,"Segoe UI",sans-serif}
header{position:sticky;top:0;z-index:5;display:flex;align-items:center;gap:16px;padding:10px 16px;
  background:#111823;border-bottom:1px solid #223047}
header h1{margin:0;font-size:15px;font-weight:600}
header .muted{color:#8fa3bd}
header .ok{color:#4ade80}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(430px,1fr));gap:8px;padding:8px}
.cam{background:#0f151f;border:1px solid #1e2a3d;border-radius:8px;overflow:hidden;display:flex;flex-direction:column}
.head{display:flex;align-items:center;gap:10px;padding:7px 10px;background:#16202e}
.head .name{font-weight:600;font-size:13px}
.head .status{margin-left:auto;font-size:11px;color:#8fa3bd}
.head .dot{width:8px;height:8px;border-radius:50%;background:#ef4444}
.head .dot.on{background:#22c55e}
img{display:block;width:100%;aspect-ratio:16/9;object-fit:contain;background:#000}
.stats{padding:8px 10px 10px;display:flex;flex-direction:column;gap:6px}
.totals{display:flex;align-items:baseline;gap:8px}
.totals .num{font-size:22px;font-weight:700;color:#7dd3fc;font-variant-numeric:tabular-nums}
.totals .label{color:#8fa3bd;font-size:12px}
.chips{display:flex;flex-wrap:wrap;gap:4px}
.chip{background:#1b2637;border:1px solid #2a3a52;border-radius:999px;padding:1px 8px;font-size:11px;color:#c7d5e8;white-space:nowrap}
.chip b{color:#fbbf24;font-weight:600;margin-left:4px}
.chip.muted{color:#5f7189;border-color:#243146}
.none{color:#5f7189;font-size:12px}
</style></head><body>
<header><h1>huawei-infer · 实时预览</h1>
<span class="muted" id="summary">加载中…</span>
<span class="muted" id="updated"></span>
<span class="ok" id="live">● LIVE</span></header>
<div class="grid" id="grid"></div>
<script>
const PORTS = %PORTS%;
const GROUP = %GROUP%;
const tiles = new Map();

function portFor(i) { return PORTS[Math.min(PORTS.length - 1, Math.floor(i / GROUP))]; }

function build(cameras) {
  const grid = document.getElementById('grid');
  grid.innerHTML = '';
  tiles.clear();
  cameras.forEach((camera, i) => {
    const section = document.createElement('section');
    section.className = 'cam';
    section.innerHTML = `
      <div class="head"><span class="dot"></span><span class="name">${camera.camera_name}</span>
        <span class="status">${camera.status || ''}</span></div>
      <img alt="${camera.camera_name}" src="//${location.hostname}:${portFor(i)}/stream/${i}">
      <div class="stats">
        <div class="totals"><span class="num">0</span><span class="label">车流累计</span></div>
        <div class="chips"><span class="none">暂无过线</span></div>
      </div>`;
    grid.appendChild(section);
    tiles.set(camera.camera_name, {
      dot: section.querySelector('.dot'),
      status: section.querySelector('.status'),
      num: section.querySelector('.num'),
      chips: section.querySelector('.chips'),
    });
  });
}

function renderCounts(data) {
  for (const camera of data.cameras || []) {
    const tile = tiles.get(camera.camera_name);
    if (!tile) continue;
    tile.num.textContent = camera.total.toLocaleString();
    const items = (camera.counts || []).filter(item => item.count > 0)
      .sort((a, b) => b.count - a.count);
    if (!items.length) {
      tile.chips.innerHTML = '<span class="none">暂无过线</span>';
    } else {
      tile.chips.innerHTML = items.map(item =>
        `<span class="chip">${item.class_name}<b>${item.count}</b></span>`).join('');
    }
  }
  const total = (data.cameras || []).reduce((sum, camera) => sum + camera.total, 0);
  document.getElementById('summary').textContent =
    `${(data.cameras || []).length} 路 · 全场合计 ${total.toLocaleString()} 辆`;
  document.getElementById('updated').textContent =
    '更新 ' + new Date().toLocaleTimeString('zh-CN', {hour12: false});
}

function renderStatus(data) {
  for (const camera of data.cameras || []) {
    const tile = tiles.get(camera.camera_name);
    if (!tile) continue;
    const active = camera.status === 'active';
    tile.dot.classList.toggle('on', active);
    const fps = camera.fps ? ` · ${camera.fps.toFixed(1)} fps` : '';
    tile.status.textContent = `${camera.status}${fps}`;
  }
}

async function pollCounts() {
  try {
    const response = await fetch('/api/traffic/counts', {cache: 'no-store'});
    if (response.ok) renderCounts(await response.json());
  } catch (error) { /* keep the page alive */ }
}

async function pollStatus() {
  try {
    const response = await fetch('/api/traffic/cameras', {cache: 'no-store'});
    if (response.ok) renderStatus(await response.json());
  } catch (error) { /* keep the page alive */ }
}

async function boot() {
  try {
    const response = await fetch('/api/traffic/cameras', {cache: 'no-store'});
    const data = await response.json();
    build(data.cameras || []);
    renderStatus(data);
    await pollCounts();
  } catch (error) {
    document.getElementById('summary').textContent = '无法连接 worker：' + error;
  }
  setInterval(pollCounts, 2000);
  setInterval(pollStatus, 5000);
}
boot();
</script></body></html>"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream", default="http://192.168.1.25:18196")
    parser.add_argument("--page-port", type=int, default=PAGE_PORT)
    args = parser.parse_args()

    upstream = Upstream(args.upstream)
    Handler.upstream = upstream

    servers = []
    page_handler = type("PageHandler", (Handler,), {"stream_group": None})
    servers.append(ThreadingHTTPServer(("0.0.0.0", args.page_port), page_handler))
    for offset, port in enumerate(STREAM_PORTS):
        start, end = offset * GROUP_SIZE, (offset + 1) * GROUP_SIZE
        handler = type(f"StreamHandler{port}", (Handler,), {"stream_group": (start, end)})
        servers.append(ThreadingHTTPServer(("0.0.0.0", port), handler))
        print(f"[stream] {port} -> cams {start}-{end - 1}", flush=True)

    Handler.page = PAGE.replace("%PORTS%", json.dumps(list(STREAM_PORTS))).replace(
        "%GROUP%", str(GROUP_SIZE))

    for server in servers:
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"[ready] http://0.0.0.0:{args.page_port}/ upstream={args.upstream}", flush=True)
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
