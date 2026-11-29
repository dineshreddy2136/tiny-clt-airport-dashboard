import json
from collections import Counter

d = json.load(open('/tmp/osm1.json'))
c = Counter()
for e in d['elements']:
    t = e.get('tags', {})
    k = t.get('aeroway') or ('rail:' + t['railway'] if t.get('railway') else None) or ('bldg' if t.get('building') else None) or t.get('highway') or t.get('tourism') or t.get('name')
    c[(e['type'], k)] += 1
print(c)
for e in d['elements']:
    t = e.get('tags', {})
    if t.get('aeroway') == 'runway':
        print('RWY', t.get('ref'), t.get('width'), t.get('surface'), [(round(p['lat'], 5), round(p['lon'], 5)) for p in e['geometry']])
    if t.get('aeroway') == 'terminal' or t.get('tourism') == 'museum' or 'Overlook' in t.get('name', ''):
        print(e['type'], t.get('name'), t.get('aeroway'), e.get('lat'), e.get('lon'), e.get('bounds'))
gates = [e for e in d['elements'] if e.get('tags', {}).get('aeroway') in ('gate', 'parking_position') and e['type'] == 'node']
print(len(gates), [(g['tags'].get('ref'), g['tags'].get('aeroway')) for g in gates][:80])
rails = [e for e in d['elements'] if e.get('tags', {}).get('railway')]
for r in rails[:10]:
    print('RAIL', r['tags'].get('name'), r['tags'].get('service'), r['tags'].get('usage'), len(r['geometry']))
