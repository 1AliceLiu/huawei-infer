#!/usr/bin/env python3
"""Temporary preview + calibration editor for huawei-traffic-infer (cam2760).

Reads the *production* preview MJPEG (no extra camera/RTSP connection), overlays
the sandbox calibration (ROI, finish line(s), direction, class ROI), and serves
the project's calibration editors (`/calibrate/0`, `/class-roi/0`). Saves go to
the sandbox calibration JSON only, never to production.

Exits automatically 20 s after the last browser viewer disconnects, so the
temporary port is released when the page is closed.
"""
import argparse
import hashlib
import json
import math
import os
import select
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2
import numpy as np

from region_calibration import validate_calibration

STOP = threading.Event()
AUTO_EXIT_IDLE_S = 20.0
FPS_WINDOW = 20
WEB_DIR = Path("/app/web")


# ---------------------------------------------------------------- calibration
def calibration_matches_frame(calibration, frame_size):
    return bool(calibration and calibration.get("roi") and math.isclose(
        calibration["frame_size"][0] / calibration["frame_size"][1],
        frame_size[0] / frame_size[1], rel_tol=0.002))


def camera_key(source):
    return hashlib.sha256(json.dumps([source, None], separators=(",", ":")).encode()).hexdigest()


class CalibrationStore:
    """One camera's geometry, atomically saved into the sandbox JSON file."""

    def __init__(self, path, key):
        self.path = Path(path)
        self.key = key
        self.lock = threading.Lock()
        self.data = self._read()

    def _read(self):
        try:
            return json.loads(self.path.read_text(encoding="utf-8")).get(self.key)
        except (OSError, ValueError):
            return None

    def get(self):
        with self.lock:
            return self.data

    def save(self, value):
        validate_calibration(value)
        with self.lock:
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            data[self.key] = value
            fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(data, handle, ensure_ascii=False, allow_nan=False)
                os.replace(tmp, self.path)
            finally:
                if os.path.exists(tmp):
                    os.unlink(tmp)
            self.data = value


# ---------------------------------------------------------------- overlays
def draw_calibration(frame, calibration):
    h, w = frame.shape[:2]
    if not calibration_matches_frame(calibration, [w, h]):
        return
    scale = max(1, w / 960)
    stroke = max(2, round(2 * scale))
    points = lambda values: np.rint(np.asarray(values) * [w - 1, h - 1]).astype(np.int32)

    roi = points(calibration["roi"])
    cv2.polylines(frame, [roi], True, (110, 231, 183), stroke, cv2.LINE_AA)
    cv2.putText(frame, "ROI", tuple(roi[0]), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                (110, 231, 183), 2, cv2.LINE_AA)

    lines = calibration.get("lines") or ([calibration["line"]] if calibration.get("line") else [])
    if lines:
        line_stroke = max(3, round(3 * scale))
        font_scale = .6 * scale
        for index, line in enumerate(lines):
            a, b = points(line)
            cv2.line(frame, tuple(a), tuple(b), (0, 0, 0), line_stroke + 2 * stroke, cv2.LINE_AA)
            cv2.line(frame, tuple(a), tuple(b), (36, 191, 251), line_stroke, cv2.LINE_AA)
            label = "FINISH" if len(lines) == 1 else f"L{index + 1}"
            (tw, th), baseline = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, stroke)
            tx = max(0, min(w - tw - 1, int((a[0] + b[0]) / 2 - tw / 2)))
            ty = max(th + baseline, min(h - baseline - 1, int((a[1] + b[1]) / 2 - 10 * scale)))
            cv2.rectangle(frame, (tx, ty - th - baseline), (tx + tw, ty + baseline), (0, 0, 0), -1)
            cv2.putText(frame, label, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX,
                        font_scale, (36, 191, 251), stroke, cv2.LINE_AA)
            for name, point in zip(("A", "B"), (a, b)):
                cv2.circle(frame, tuple(point), round(4 * scale), (36, 191, 251), -1)
                if len(lines) == 1:
                    cv2.putText(frame, name, tuple(point), cv2.FONT_HERSHEY_SIMPLEX,
                                font_scale, (36, 191, 251), stroke, cv2.LINE_AA)

    directions = calibration.get("directions") or (
        [calibration["direction"]] if calibration.get("direction") else [])
    palette = [(249, 232, 103), (255, 0, 255), (0, 255, 255), (255, 128, 0), (180, 105, 255)]
    font_scale = .6 * scale
    for index, direction in enumerate(directions):
        a, b = points(direction)
        color = palette[index % len(palette)] if len(directions) > 1 else (249, 232, 103)
        cv2.arrowedLine(frame, tuple(a), tuple(b), color, stroke, cv2.LINE_AA, tipLength=0.2)
        if len(directions) > 1:
            cv2.putText(frame, f"D{index + 1}", (int(a[0]) + 6, int(a[1]) - 8),
                        cv2.FONT_HERSHEY_SIMPLEX, font_scale, color, stroke, cv2.LINE_AA)

    class_roi = calibration.get("class_roi") or []
    if len(class_roi) >= 3:
        polygon = points(class_roi)
        overlay = frame.copy()
        cv2.fillPoly(overlay, [polygon], (255, 0, 255))
        cv2.addWeighted(overlay, 0.12, frame, 0.88, 0, frame)
        cv2.polylines(frame, [polygon], True, (255, 0, 255), stroke, cv2.LINE_AA)
        at = (max(0, int(polygon[0][0]) + 6), max(20, int(polygon[0][1]) - 10))
        cv2.putText(frame, "CLASS ROI", at, cv2.FONT_HERSHEY_SIMPLEX,
                    .6 * scale, (255, 0, 255), max(1, round(2 * scale)), cv2.LINE_AA)


# ---------------------------------------------------------------- MJPEG input
def iter_mjpeg(url):
    req = urllib.request.Request(url, headers={"User-Agent": "huawei-preview-relay"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        buf = b""
        while not STOP.is_set():
            chunk = resp.read(16384)
            if not chunk:
                break
            buf += chunk
            while True:
                start = buf.find(b"\xff\xd8")
                if start < 0:
                    if len(buf) > 2_000_000:
                        buf = buf[-1_000_000:]
                    break
                end = buf.find(b"\xff\xd9", start + 2)
                if end < 0:
                    if start:
                        buf = buf[start:]
                    break
                yield buf[start:end + 2]
                buf = buf[end + 2:]


class Feed(threading.Thread):
    def __init__(self, name, index, url, store, quality=80):
        super().__init__(daemon=True)
        self.name = name
        self.index = index
        self.url = url
        self.store = store
        self.quality = quality
        self.lock = threading.Lock()
        self.jpeg = None          # annotated, served on /stream
        self.raw_jpeg = None      # last upstream frame, editor fallback
        self.seq = 0
        self.frames = 0
        self.stamps = []
        self.last_frame = 0.0
        self.error = None
        self.viewers = 0

    def run(self):
        while not STOP.is_set():
            try:
                for jpg in iter_mjpeg(self.url):
                    with self.lock:
                        self.raw_jpeg = jpg
                    image = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
                    if image is None:
                        continue
                    draw_calibration(image, self.store.get())
                    ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, self.quality])
                    if not ok:
                        continue
                    now = time.time()
                    with self.lock:
                        self.jpeg = buf.tobytes()
                        self.seq += 1
                        self.frames += 1
                        self.last_frame = now
                        self.stamps.append(now)
                        del self.stamps[:-FPS_WINDOW]
                        self.error = None
                if not STOP.is_set():
                    self.error = "production stream ended"
                    time.sleep(1.0)
            except Exception as error:  # noqa: BLE001 - keep the relay alive
                self.error = f"{type(error).__name__}: {error}"
                time.sleep(2.0)

    def snapshot(self):
        with self.lock:
            return self.seq, self.jpeg, list(self.stamps), self.frames, self.last_frame, self.error

    def raw(self):
        with self.lock:
            return self.raw_jpeg

    def fps(self):
        with self.lock:
            stamps = list(self.stamps)
        if len(stamps) < 2:
            return 0.0
        return max(0.0, (len(stamps) - 1) / max(1e-6, stamps[-1] - stamps[0]))


# ---------------------------------------------------------------- HTTP output
class Handler(BaseHTTPRequestHandler):
    feeds = []
    stores = []
    started = time.monotonic()
    production = "http://192.168.1.25:18096"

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

    def _index(self, path, prefix):
        try:
            index = int(path[len(prefix):].strip("/"))
        except (TypeError, ValueError):
            return None
        return index if 0 <= index < len(self.feeds) else None

    def _asset(self, name, mime):
        try:
            self._send(200, (WEB_DIR / name).read_bytes(), mime)
        except OSError:
            self.send_error(404)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            self._send(200, self._page().encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/health":
            self._send(200, json.dumps(self._health()).encode("utf-8"), "application/json")
        elif path == "/calibration.js":
            self._asset("calibration.js", "text/javascript; charset=utf-8")
        elif path == "/class-roi.js":
            self._asset("class_roi.js", "text/javascript; charset=utf-8")
        elif path.startswith("/calibrate/"):
            self._asset("calibration.html", "text/html; charset=utf-8")
        elif path.startswith("/class-roi/"):
            self._asset("class_roi.html", "text/html; charset=utf-8")
        elif path.startswith("/api/calibration/"):
            index = self._index(path, "/api/calibration/")
            if index is None:
                self.send_error(404)
                return
            self._send(200, json.dumps({
                "camera": self.feeds[index].name,
                "calibration": self.stores[index].get(),
            }).encode("utf-8"), "application/json; charset=utf-8")
        elif path.startswith("/calibration-frame/"):
            index = self._index(path, "/calibration-frame/")
            if index is None:
                self.send_error(404)
                return
            self._frame(self.feeds[index])
        elif path.startswith("/stream/"):
            self._stream(path)
        else:
            self.send_error(404)

    def do_POST(self):
        path = self.path.split("?")[0]
        if path.startswith("/api/calibration/"):
            index = self._index(path, "/api/calibration/")
            if index is None:
                self.send_error(404)
                return
            self._save_calibration(index)
        elif path.startswith("/api/class-roi/"):
            index = self._index(path, "/api/class-roi/")
            if index is None:
                self.send_error(404)
                return
            self._save_class_roi(index)
        else:
            self.send_error(404)

    # ---- editor API
    def _body(self):
        if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
            raise ValueError("请使用 JSON 数据保存")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= 32768:
            raise ValueError("标定请求大小无效")
        return json.loads(self.rfile.read(length))

    def _reply(self, code, payload):
        self._send(code, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _save_calibration(self, index):
        origin = self.headers.get("Origin")
        if origin and origin.split("//", 1)[-1] != self.headers.get("Host"):
            self._reply(403, {"error": "不允许跨站保存标定"})
            return
        try:
            self.stores[index].save(self._body())
        except (ValueError, UnicodeDecodeError) as error:
            self._reply(400, {"error": str(error)})
        except OSError:
            self._reply(500, {"error": "保存失败，请检查标定文件的写入权限和磁盘空间"})
        else:
            self._reply(200, {"saved": True})

    def _save_class_roi(self, index):
        origin = self.headers.get("Origin")
        if origin and origin.split("//", 1)[-1] != self.headers.get("Host"):
            self._reply(403, {"error": "不允许跨站保存标定"})
            return
        try:
            data = self._body()
            current = self.stores[index].get()
            if current is None:
                raise ValueError("当前摄像头还没有计数标定")
            if not isinstance(data, dict) or set(data) != {"class_roi"}:
                raise ValueError("分类 ROI 请求需要只包含 class_roi")
            updated = dict(current, class_roi=data["class_roi"])
            self.stores[index].save(updated)
        except (ValueError, UnicodeDecodeError) as error:
            self._reply(400, {"error": str(error)})
        except OSError:
            self._reply(500, {"error": "保存失败，请检查标定文件的写入权限和磁盘空间"})
        else:
            self._reply(200, {"saved": True})

    def _frame(self, feed):
        # full-resolution raw frame from production keeps the editor background clean
        try:
            url = f"{self.production.rstrip('/')}/snapshot/{feed.index}"
            with urllib.request.urlopen(url, timeout=5) as resp:
                data = resp.read()
            if data:
                self._send(200, data, "image/jpeg")
                return
        except Exception:  # noqa: BLE001 - fall back to the relayed frame
            pass
        data = feed.raw()
        if data:
            self._send(200, data, "image/jpeg")
        else:
            self._send(503, json.dumps({"error": "尚无有效视频帧，请稍后刷新底图"}),
                       "application/json; charset=utf-8")

    # ---- pages
    def _page(self):
        cards = "".join(
            f'<section><div class="bar"><h2>{feed.name}</h2>'
            f'<a href="/calibrate/{i}" target="_blank" rel="noopener">标定 ROI / finish / 方向</a>'
            f'<a href="/class-roi/{i}" target="_blank" rel="noopener">标定分类 ROI</a></div>'
            f'<img alt="{feed.name}" src="/stream/{i}"></section>'
            for i, feed in enumerate(self.feeds))
        return f"""<!doctype html><html><head><meta charset="utf-8">
<title>huawei-traffic-infer cam2760</title><style>
body{{margin:0;background:#0b0f14;color:#e5edf7;font:14px system-ui}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(520px,1fr));gap:6px;padding:6px}}
section{{background:#000;border-radius:6px;overflow:hidden}}
.bar{{display:flex;align-items:center;gap:10px;padding:8px 12px;background:#1b2533}}
.bar h2{{margin:0;font-size:14px;font-weight:600;margin-right:auto}}
.bar a{{color:#bfdbfe;text-decoration:none;border:1px solid #52647e;border-radius:5px;padding:4px 10px;white-space:nowrap}}
img{{display:block;width:100%;aspect-ratio:16/9;object-fit:contain}}
</style></head><body><div class="grid">{cards}</div></body></html>"""

    def _health(self):
        cameras = []
        for feed in self.feeds:
            _, _, _, frames, last, error = feed.snapshot()
            cameras.append({
                "camera_name": feed.name,
                "frames": frames,
                "fps": round(feed.fps(), 1),
                "age_s": None if not last else round(time.time() - last, 3),
                "viewers": feed.viewers,
                "error": error,
            })
        ok = all(c["age_s"] is not None and c["age_s"] < 5 for c in cameras)
        return {"healthy": ok, "uptime_s": round(time.monotonic() - self.started, 1),
                "source": "production-preview-relay", "cameras": cameras}

    def _stream(self, path):
        index = self._index(path, "/stream/")
        if index is None:
            self.send_error(404)
            return
        feed = self.feeds[index]
        self.send_response(200)
        self.send_header("Age", "0")
        self.send_header("Cache-Control", "no-cache, private")
        self.send_header("Pragma", "no-cache")
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.end_headers()
        feed.viewers += 1
        try:
            last_seq, last_sent = -1, 0.0
            while not STOP.is_set():
                try:
                    readable, _, _ = select.select([self.connection], [], [], 0)
                    if readable and not self.connection.recv(1):
                        break
                except OSError:
                    break
                seq, data, _, _, _, _ = feed.snapshot()
                if data is None or seq == last_seq:
                    time.sleep(0.02)
                    continue
                now = time.time()
                if now - last_sent < 1 / 15:
                    time.sleep(0.005)
                    continue
                last_seq, last_sent = seq, now
                self.wfile.write(b"--frame\r\n")
                self.wfile.write(b"Content-Type: image/jpeg\r\n")
                self.wfile.write(b"Content-Length: %d\r\n\r\n" % len(data))
                self.wfile.write(data)
                self.wfile.write(b"\r\n")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        finally:
            feed.viewers -= 1


def resolve_indices(production, names):
    try:
        with urllib.request.urlopen(production.rstrip("/") + "/health", timeout=5) as resp:
            data = json.load(resp)
        return {camera["camera_name"]: i for i, camera in enumerate(data.get("cameras", []))}
    except Exception as error:  # noqa: BLE001 - fall back to configured index
        print(f"[warn] cannot read production health: {error}", flush=True)
        return {}


def watch_viewers(feeds):
    seen = False
    idle_since = None
    while True:
        time.sleep(2.0)
        viewers = sum(feed.viewers for feed in feeds)
        if viewers > 0:
            seen, idle_since = True, None
        elif seen:
            idle_since = idle_since or time.monotonic()
            if time.monotonic() - idle_since >= AUTO_EXIT_IDLE_S:
                print("[preview] 页面已关闭，释放端口并退出", flush=True)
                os._exit(0)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--production", default="http://192.168.1.25:18096")
    parser.add_argument("--cameras", default="/config/cameras.json")
    parser.add_argument("--calibration", default="/config/calibration.json")
    args = parser.parse_args()

    cameras = json.load(open(args.cameras, encoding="utf-8"))
    indices = resolve_indices(args.production, [c["name"] for c in cameras])

    feeds, stores = [], []
    for camera in cameras:
        index = indices.get(camera["name"], camera.get("index"))
        if index is None:
            print(f"[warn] no production index for {camera['name']}, skipping", flush=True)
            continue
        store = CalibrationStore(args.calibration, camera_key(camera["source"]))
        url = f"{args.production.rstrip('/')}/stream/{int(index)}"
        print(f"[feed] idx={index} name={camera['name']} <- {url}", flush=True)
        feeds.append(Feed(camera["name"], int(index), url, store))
        stores.append(store)

    Handler.feeds = feeds
    Handler.stores = stores
    Handler.production = args.production
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    for feed in feeds:
        feed.start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=watch_viewers, args=(feeds,), daemon=True).start()
    print(f"[ready] http://{args.host}:{args.port}/", flush=True)
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
