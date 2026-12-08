import json, sys
import cv2, numpy as np
sys.path.insert(0, '/app')
from realtime_web import draw_calibration
cal = json.load(open('/config/calibration.json'))
def key(src):
    import hashlib
    return hashlib.sha256(json.dumps([src, None], separators=(',', ':')).encode()).hexdigest()
srcs = {'1': 'rtsp://123.136.1.10:8554/dahua/14258', '8': 'rtsp://123.136.1.10:8554/dahua/14245'}
for idx, src in srcs.items():
    img = cv2.imread(f'/frames/prod_{idx}.jpg')
    if img is None: print('missing', idx); continue
    draw_calibration(img, cal.get(key(src)))
    cv2.imwrite(f'/frames/annotated_{idx}.jpg', img)
    print('wrote', idx, img.shape)
