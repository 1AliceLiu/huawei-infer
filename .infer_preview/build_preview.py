#!/usr/bin/env python3
"""Build the sandbox-only patched preview modules for huawei-traffic-infer.

Changes (intentionally NOT applied to the project repo):
1. realtime_web.draw_calibration also draws ``class_roi`` (magenta polygon).
2. deepstream_worker exits once the preview page has had viewers and then
   stays closed for 20 s, so the temporary port is released automatically.
"""
from pathlib import Path
import shutil

R = Path("/home/pzq/projects/huawei")
S = Path("/home/pzq/huawei-infer/.infer_preview")

web = (R / "realtime_web.py").read_text(encoding="utf-8")
anchor = "\n\ndef parse_crop(s):"
assert web.count(anchor) == 1, "draw_calibration anchor not found"
class_roi_block = '''

    class_roi = calibration.get("class_roi") or []
    if len(class_roi) >= 3:
        polygon = points(class_roi)
        overlay = frame.copy()
        cv2.fillPoly(overlay, [polygon], (255, 0, 255))
        cv2.addWeighted(overlay, 0.12, frame, 0.88, 0, frame)
        cv2.polylines(frame, [polygon], True, (255, 0, 255), stroke, cv2.LINE_AA)
        anchor = (max(0, int(polygon[0][0]) + 6), max(20, int(polygon[0][1]) - 10))
        cv2.putText(frame, "CLASS ROI", anchor, cv2.FONT_HERSHEY_SIMPLEX,
                    .6 * scale, (255, 0, 255), max(1, round(2 * scale)), cv2.LINE_AA)
'''
web = web.replace(anchor, class_roi_block + anchor, 1)
(S / "realtime_web.py").write_text(web, encoding="utf-8")

worker = (R / "deepstream_worker.py").read_text(encoding="utf-8")
assert "import os\n" not in worker
worker = worker.replace("import json\n", "import json\nimport os\n", 1)
hook = '    print(f"[preview] groups 0-6 on {args.port + 1}, 7-13 on {args.port + 2}", flush=True)\n'
assert worker.count(hook) == 1, "preview hook anchor not found"
watcher = '''

    def _auto_exit_watch():
        seen = False
        idle_since = None
        while True:
            time.sleep(2.0)
            viewers = sum(st["hub"].viewers for st in streams)
            if viewers > 0:
                seen, idle_since = True, None
            elif seen:
                idle_since = idle_since or time.monotonic()
                if time.monotonic() - idle_since >= 20:
                    print("[preview] 页面已关闭 20s，释放端口并退出", flush=True)
                    os._exit(0)

    threading.Thread(target=_auto_exit_watch, daemon=True).start()
'''
worker = worker.replace(hook, hook + watcher, 1)
(S / "deepstream_worker.py").write_text(worker, encoding="utf-8")

for name in ("realtime_web.py", "deepstream_worker.py"):
    shutil.copymode(R / name, S / name)
    (S / name).chmod(0o644)
print("patched:", *(f"{S / n}" for n in ("realtime_web.py", "deepstream_worker.py")), sep="\n")
