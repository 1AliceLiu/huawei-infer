"""Loopback annotation editor for one verified camera frame."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
from threading import Lock

if __package__:
    from .capture import DATA, ROOT, camera_directory, checked_camera_id, checked_time, read_image, timestamp
else:
    from capture import DATA, ROOT, camera_directory, checked_camera_id, checked_time, read_image, timestamp

sys.path.insert(0, str(ROOT.parent))
from region_calibration import _intersects


def fields(obj, names):
    if not isinstance(obj, dict) or set(obj) != set(names.split()):
        raise ValueError("记录字段不完整或含未知字段")


def validate_annotations(data, size):
    fields(data, "lanes points")

    def unique(value, seen):
        if (not isinstance(value, str) or not 1 <= len(value) <= 80 or value != value.strip()
                or not value.isprintable() or value in seen):
            raise ValueError("名称或编号为空、重复或格式无效")
        seen.add(value)

    def pixel(p):
        if (not isinstance(p, list) or len(p) != 2 or
                any(type(v) not in (int, float) or not 0 <= v < limit for v, limit in zip(p, size))):
            raise ValueError("坐标须为原图范围内的有限像素")

    lanes, points = data["lanes"], data["points"]
    if not isinstance(lanes, list) or not isinstance(points, list):
        raise ValueError("车道及标定点必须为数组")
    ids, names = set(), set()
    for lane in lanes:
        fields(lane, "id name polygon")
        unique(lane["id"], ids)
        unique(lane["name"], names)
        poly = lane["polygon"]
        if not isinstance(poly, list) or not 3 <= len(poly) <= 64:
            raise ValueError("每个车道多边形须包含 3 至 64 个不同顶点")
        for p in poly:
            pixel(p)
        edges = list(zip(poly, poly[1:] + poly[:1]))
        area2 = sum(a[0]*b[1] - b[0]*a[1] for a, b in edges)
        if area2 == 0 or len(set(map(tuple, poly))) != len(poly):
            raise ValueError("车道面积必须大于零，顶点不能重复")
        for i, (a, b) in enumerate(edges):
            for j in range(i + 2, len(edges)):
                if (i != 0 or j != len(edges) - 1) and _intersects(a, b, *edges[j]):
                    raise ValueError("车道边界不能自交")
    ids.clear()
    for point in points:
        fields(point, "id x y")
        unique(point["id"], ids)
        pixel([point["x"], point["y"]])


class Conflict(ValueError):
    pass


class Session:
    def __init__(self, frame, metadata, destination=DATA):
        with Path(frame).open("rb") as stream:
            self.image, size, mime, digest = read_image(stream)
        self.meta = json.loads(Path(metadata).read_text(encoding="utf-8-sig"))
        fields(self.meta, "camera_id frame_size image_sha256 content_type captured_at fetched_at "
                          "source_kind source_ref source_geometry source_crs target_crs")
        camera_id = checked_camera_id(self.meta["camera_id"])
        capture_dir = Path(metadata).resolve().parent
        frame_dir = Path(frame).resolve().parent
        if capture_dir.name.startswith("capture-") or frame_dir.name.startswith("capture-"):
            if capture_dir != frame_dir:
                raise ValueError("不能混用两个采集目录中的原图和元数据")
            if capture_dir.is_relative_to(DATA.parent) and capture_dir.parent.name != camera_id:
                raise ValueError("相机编号与采集目录不匹配")
        expected = dict(frame_size=size, image_sha256=digest, content_type=mime,
                        source_crs="EPSG:2326", target_crs="EPSG:4326")
        if (any(self.meta[k] != v for k, v in expected.items())
                or any(type(v) is not int for v in self.meta["frame_size"])):
            raise ValueError("原图、相机或坐标系与元数据不匹配")
        if (self.meta["source_kind"] not in ("local_image", "http_original_frame") or
                any(not isinstance(self.meta[k], str) or not self.meta[k].strip()
                    for k in ("source_geometry", "source_ref"))):
            raise ValueError("原图来源或画面几何缺失")
        checked_time(self.meta["fetched_at"])
        if self.meta["captured_at"] is not None:
            checked_time(self.meta["captured_at"])
        self.directory = camera_directory(camera_id, destination) / "annotations" / digest
        if self.directory.resolve() != self.directory.absolute():
            raise ValueError("相机标注目录不能通过链接重定向")
        self.directory.mkdir(parents=True, exist_ok=True)
        self.lock = Lock()

    def current(self):
        files = sorted(self.directory.glob("revision-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9].json"))
        if not files:
            return dict(self.meta, annotations={"lanes": [], "points": []}, revision=0, saved_at=None)
        record = json.loads(files[-1].read_text(encoding="utf-8"))
        if (record["image_sha256"] != self.meta["image_sha256"] or record["camera_id"] != self.meta["camera_id"]
                or record["frame_size"] != self.meta["frame_size"]
                or record["revision"] != int(files[-1].stem.split("-")[1])):
            raise ValueError("已保存版本与原图不匹配")
        validate_annotations(record["annotations"], self.meta["frame_size"])
        return dict(self.meta, annotations=record["annotations"], revision=record["revision"], saved_at=record["saved_at"])

    def save(self, request):
        fields(request, "image_sha256 revision annotations")
        if request["image_sha256"] != self.meta["image_sha256"]:
            raise Conflict("底图已变化，请刷新并核对当前原图")
        if type(request["revision"]) is not int:
            raise ValueError("版本号无效")
        validate_annotations(request["annotations"], self.meta["frame_size"])
        with self.lock:
            old = self.current()
            if request["revision"] != old["revision"]:
                raise Conflict("已有更新的标注版本，请先刷新核对")
            revision = old["revision"] + 1
            saved_at = timestamp()
            record = dict(self.meta, annotations=request["annotations"], revision=revision, saved_at=saved_at)
            dest = self.directory / f"revision-{revision:08d}.json"
            with tempfile.NamedTemporaryFile(dir=self.directory, delete=False) as tmp:
                path = Path(tmp.name)
            try:
                path.write_text(json.dumps(record, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf-8")
                # Publish only a complete revision. A second process cannot replace it.
                os.link(path, dest)
            except FileExistsError:
                raise Conflict("另一个编辑器已保存，请先刷新核对") from None
            finally:
                path.unlink(missing_ok=True)
            return {"revision": revision, "saved_at": saved_at}


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, body, mime="application/json; charset=utf-8"):
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def local(self, write=False):
        host = self.headers.get("Host", "")
        port = self.server.server_port
        if (host not in (f"127.0.0.1:{port}", f"localhost:{port}")
                or (write and self.headers.get("Origin") != f"http://{host}")):
            self.reply(403, {"error": "仅允许当前本机标注页面访问"})
            return False
        return True

    def do_GET(self):
        if not self.local():
            return
        path = self.path.partition("?")[0]
        session = self.server.session
        if path == "/api/session":
            try:
                self.reply(200, session.current())
            except (OSError, ValueError, KeyError):
                self.reply(500, {"error": "读取历史标注失败，请检查当前版本文件"})
        elif path == "/frame.jpg":
            self.reply(200, session.image, session.meta["content_type"])
        elif path in ("/", "/index.html", "/style.css", "/app.js"):
            filename = path[1:] or "index.html"
            mime = {"index.html": "text/html", "style.css": "text/css", "app.js": "text/javascript"}[filename]
            try:
                body = (ROOT / filename).read_bytes()
            except OSError:
                return self.reply(404, {"error": "页面文件不存在"})
            self.reply(200, body, mime + "; charset=utf-8")
        else:
            self.reply(404, {"error": "没有这个资源"})

    def do_POST(self):
        if not self.local(write=True):
            return
        if self.path != "/api/annotations":
            return self.reply(404, {"error": "没有这个资源"})
        # Older 3149 clients predate the camera header.
        if self.headers.get("X-Calibration-Camera", "3149") != self.server.session.meta["camera_id"]:
            return self.reply(409, {"error": "相机身份不匹配，请刷新并核对当前相机"})
        if self.headers.get_content_type() != "application/json":
            return self.reply(415, {"error": "需要 application/json"})
        try:
            length = int(self.headers.get("Content-Length", ""))
            if not 0 < length <= 256 * 1024:
                return self.reply(413, {"error": "标注数据为空或过大"})
            request = json.loads(self.rfile.read(length))
            result = self.server.session.save(request)
        except Conflict as error:
            return self.reply(409, {"error": str(error)})
        except (ValueError, RecursionError) as error:
            return self.reply(400, {"error": str(error)})
        except OSError:
            return self.reply(500, {"error": "保存失败，请检查数据目录"})
        self.reply(200, result)


def make_server(session, port):
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.session = session
    return httpd


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frame", required=True, type=Path)
    parser.add_argument("--metadata", required=True, type=Path)
    parser.add_argument("--port", required=True, type=int)
    args = parser.parse_args()
    with make_server(Session(args.frame, args.metadata), args.port) as httpd:
        print(f"http://127.0.0.1:{httpd.server_port}/", flush=True)
        httpd.serve_forever()


if __name__ == "__main__":
    main()
