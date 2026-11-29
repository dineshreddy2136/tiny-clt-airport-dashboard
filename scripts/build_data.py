"""Convert the Overpass dump of KCLT into compact local-metre geometry for the client.

x = metres east of the reference point, y = metres north.
"""
import json
import math

LAT0 = 35.2137
LON0 = -80.9500
KX = 111320.0 * math.cos(math.radians(LAT0))
KY = 110574.0


def proj(p):
    return (round((p['lon'] - LON0) * KX, 1), round((p['lat'] - LAT0) * KY, 1))


def dp(points, tol):
    if len(points) < 3:
        return points
    (x1, y1), (x2, y2) = points[0], points[-1]
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy) or 1e-9
    best, idx = -1, 0
    for i in range(1, len(points) - 1):
        px, py = points[i]
        d = abs(dy * px - dx * py + x2 * y1 - y2 * x1) / L
        if d > best:
            best, idx = d, i
    if best > tol:
        a = dp(points[: idx + 1], tol)
        b = dp(points[idx:], tol)
        return a[:-1] + b
    return [points[0], points[-1]]


def flat(points):
    out = []
    for x, y in points:
        out.extend([x, y])
    return out


def length(points):
    return sum(math.hypot(points[i + 1][0] - points[i][0], points[i + 1][1] - points[i][1]) for i in range(len(points) - 1))


d = json.load(open('/tmp/osm1.json'))
data = {
    'ref': [LAT0, LON0],
    'runways': [], 'taxiways': [], 'taxilanes': [], 'aprons': [], 'terminals': [],
    'hangars': [], 'buildings': [], 'gates': [], 'stands': [], 'rail': [], 'spurs': [],
    'roads': [], 'overlook': None, 'museum': None,
}

main_rail = []
for e in d['elements']:
    t = e.get('tags', {})
    aw = t.get('aeroway')
    if e['type'] == 'node':
        if aw in ('gate', 'parking_position') and t.get('ref'):
            x, y = proj(e)
            (data['gates'] if aw == 'gate' else data['stands']).append([t['ref'], x, y])
        continue
    if e['type'] == 'relation':
        if t.get('tourism') == 'museum':
            members = [m for m in e.get('members', []) if m.get('geometry')]
            if members:
                pts = [proj(p) for p in members[0]['geometry']]
                data['museum'] = {'name': t.get('name'), 'poly': flat(dp(pts, 0.6))}
        continue
    geom = e.get('geometry')
    if not geom:
        continue
    pts = [proj(p) for p in geom]
    closed = len(pts) > 3 and pts[0] == pts[-1]
    if aw == 'runway':
        if length(pts) < 400:
            continue
        data['runways'].append({'ref': t.get('ref'), 'w': float(t.get('width') or 46), 'surface': t.get('surface'), 'line': flat([pts[0], pts[-1]])})
    elif aw == 'taxiway':
        w = t.get('width')
        try:
            w = float(w)
        except (TypeError, ValueError):
            w = 23.0
        if closed:
            data['aprons'].append(flat(dp(pts, 0.6)))
        else:
            data['taxiways'].append({'ref': t.get('ref'), 'w': w, 'line': flat(dp(pts, 0.6))})
    elif aw == 'taxilane':
        if not closed:
            data['taxilanes'].append(flat(dp(pts, 0.6)))
    elif aw == 'apron':
        data['aprons'].append(flat(dp(pts, 0.8)))
    elif aw == 'terminal':
        data['terminals'].append({'name': t.get('name'), 'poly': flat(dp(pts, 0.4))})
    elif aw == 'hangar':
        data['hangars'].append(flat(dp(pts, 0.4)))
    elif t.get('railway') == 'rail':
        if t.get('usage') == 'main':
            main_rail.append(pts)
        else:
            data['spurs'].append(flat(dp(pts, 0.8)))
    elif t.get('highway') in ('motorway', 'trunk', 'motorway_link', 'trunk_link'):
        if length(pts) < 120:
            continue
        data['roads'].append({'k': t.get('highway'), 'line': flat(dp(pts, 1.0))})
    elif t.get('name') == 'Airport Overlook' and closed:
        data['overlook'] = {'name': 'Airport Overlook', 'poly': flat(dp(pts, 0.5))}
    elif t.get('building'):
        if closed:
            data['buildings'].append({'h': t.get('building:levels') or t.get('height'), 'poly': flat(dp(pts, 0.4))})

# Join main line rail segments end-to-end into the longest chain.
segs = [list(s) for s in main_rail]
chains = []
while segs:
    chain = segs.pop(0)
    changed = True
    while changed:
        changed = False
        for i, s in enumerate(segs):
            if math.dist(chain[-1], s[0]) < 1.5:
                chain += s[1:]
            elif math.dist(chain[-1], s[-1]) < 1.5:
                chain += s[::-1][1:]
            elif math.dist(chain[0], s[-1]) < 1.5:
                chain = s[:-1] + chain
            elif math.dist(chain[0], s[0]) < 1.5:
                chain = s[::-1][:-1] + chain
            else:
                continue
            segs.pop(i)
            changed = True
            break
    chains.append(chain)
chains.sort(key=length, reverse=True)
for c in chains[:2]:
    data['rail'].append(flat(dp(c, 0.8)))

json.dump(data, open('src/data/clt.json', 'w'), separators=(',', ':'))
print({k: (len(v) if isinstance(v, list) else bool(v)) for k, v in data.items()})
print('rail chain lengths', [round(length(c)) for c in chains[:4]])
for r in data['runways']:
    print(r)
