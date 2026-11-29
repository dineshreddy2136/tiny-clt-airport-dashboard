"""Fetch Esri World Imagery around KCLT, paint it, and cut it into chunks for the client.

Output (public/map/):
  overview.webp   - whole extent at ~4 m/px
  t_{col}_{row}.webp - 512 px chunks at ~1 m/px (zoom 17)
  meta.json       - extent in local metres + chunk grid
"""
import io
import json
import math
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

Image.MAX_IMAGE_PIXELS = None
LAT0, LON0 = 35.2137, -80.9500
KX = 111320.0 * math.cos(math.radians(LAT0))
KY = 110574.0
Z = 17
HALF_W, HALF_H = 2900.0, 2600.0
CACHE = '/tmp/clt_tiles'
OUT = 'public/map'
os.makedirs(CACHE, exist_ok=True)
os.makedirs(OUT, exist_ok=True)


def lonlat_to_px(lon, lat, z):
    n = 256 * 2 ** z
    x = (lon + 180) / 360 * n
    s = math.sin(math.radians(lat))
    y = (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n
    return x, y


lon_w, lon_e = LON0 - HALF_W / KX, LON0 + HALF_W / KX
lat_s, lat_n = LAT0 - HALF_H / KY, LAT0 + HALF_H / KY
px0, py0 = lonlat_to_px(lon_w, lat_n, Z)
px1, py1 = lonlat_to_px(lon_e, lat_s, Z)
tx0, ty0, tx1, ty1 = int(px0 // 256), int(py0 // 256), int(px1 // 256), int(py1 // 256)
jobs = [(tx, ty) for ty in range(ty0, ty1 + 1) for tx in range(tx0, tx1 + 1)]
print('tiles', len(jobs), flush=True)


def fetch(job):
    tx, ty = job
    path = f'{CACHE}/{Z}_{tx}_{ty}.jpg'
    if os.path.exists(path) and os.path.getsize(path) > 500:
        return
    url = f'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{Z}/{ty}/{tx}'
    for _ in range(4):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'TinyCLT/1.0'})
            with urllib.request.urlopen(req, timeout=20) as r:
                open(path, 'wb').write(r.read())
            return
        except Exception as exc:  # noqa: BLE001
            err = exc
    print('fail', job, err, flush=True)


with ThreadPoolExecutor(24) as ex:
    list(ex.map(fetch, jobs))
print('fetched', flush=True)
if len(sys.argv) > 1 and sys.argv[1] == 'fetch':
    sys.exit(0)

W = (tx1 - tx0 + 1) * 256
H = (ty1 - ty0 + 1) * 256
mosaic = Image.new('RGB', (W, H))
for tx, ty in jobs:
    try:
        im = Image.open(f'{CACHE}/{Z}_{tx}_{ty}.jpg').convert('RGB')
    except Exception:  # noqa: BLE001
        continue
    mosaic.paste(im, ((tx - tx0) * 256, (ty - ty0) * 256))
crop = (int(px0 - tx0 * 256), int(py0 - ty0 * 256), int(px1 - tx0 * 256), int(py1 - ty0 * 256))
img = mosaic.crop(crop)
print('mosaic', img.size, flush=True)

# --- paint ---------------------------------------------------------------
# Smooth photographic noise into flat shapes, then grade toward a soft, sunlit miniature palette.
small = img.resize((img.width // 2, img.height // 2), Image.LANCZOS)
small = small.filter(ImageFilter.ModeFilter(3)).filter(ImageFilter.MedianFilter(3))
painted = small.resize(img.size, Image.LANCZOS)
painted = Image.blend(painted, img.filter(ImageFilter.MedianFilter(3)), 0.35)

a = np.asarray(painted).astype(np.float32) / 255.0
# lift shadows, compress highlights (tilt-shift toy look)
a = 0.06 + a * 0.94
a = np.clip(a, 0, 1) ** 0.86
lum = a @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
lum = lum[..., None]
# saturation boost
a = lum + (a - lum) * 1.38
r, g, b = a[..., 0], a[..., 1], a[..., 2]
# vegetation: push greens toward a fresh olive-sage
veg = np.clip((g - np.maximum(r, b)) * 6.0, 0, 1)
r = r + veg * 0.03
g = g + veg * 0.05
b = b - veg * 0.02
# bare earth / red clay (Carolina clay) -> warm terracotta
clay = np.clip((r - g) * 5.0, 0, 1) * np.clip((r - b) * 4.0, 0, 1)
r = r + clay * 0.05
g = g - clay * 0.01
# concrete -> warm cream
grey = np.clip(1 - np.abs(r - b) * 8, 0, 1) * np.clip((lum[..., 0] - 0.45) * 3, 0, 1)
r = r + grey * 0.035
g = g + grey * 0.02
b = b - grey * 0.02
a = np.stack([r, g, b], -1)
a = np.clip(a, 0, 1)
# gentle posterize for an illustrated feel
levels = 22.0
a = np.round(a * levels) / levels * 0.55 + a * 0.45
out = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8))
out = ImageEnhance.Contrast(out).enhance(1.04)
out = out.filter(ImageFilter.UnsharpMask(radius=1.4, percent=60, threshold=2))
print('painted', flush=True)

# metres per pixel along each axis
mpp_x = (2 * HALF_W) / out.width
mpp_y = (2 * HALF_H) / out.height

CH = 512
cols = math.ceil(out.width / CH)
rows = math.ceil(out.height / CH)
for row in range(rows):
    for col in range(cols):
        box = (col * CH, row * CH, min(out.width, (col + 1) * CH), min(out.height, (row + 1) * CH))
        out.crop(box).save(f'{OUT}/t_{col}_{row}.webp', 'WEBP', quality=74, method=5)
ov = out.resize((out.width // 4, out.height // 4), Image.LANCZOS)
ov.save(f'{OUT}/overview.webp', 'WEBP', quality=80, method=5)
mid = out.resize((out.width // 2, out.height // 2), Image.LANCZOS)
for row in range(math.ceil(mid.height / CH)):
    for col in range(math.ceil(mid.width / CH)):
        box = (col * CH, row * CH, min(mid.width, (col + 1) * CH), min(mid.height, (row + 1) * CH))
        mid.crop(box).save(f'{OUT}/m_{col}_{row}.webp', 'WEBP', quality=76, method=5)

meta = {
    'halfW': HALF_W, 'halfH': HALF_H, 'width': out.width, 'height': out.height,
    'mppX': mpp_x, 'mppY': mpp_y, 'chunk': CH, 'cols': cols, 'rows': rows,
    'midCols': math.ceil(mid.width / CH), 'midRows': math.ceil(mid.height / CH),
    'midWidth': mid.width, 'midHeight': mid.height,
}
json.dump(meta, open(f'{OUT}/meta.json', 'w'))
print(meta, flush=True)
