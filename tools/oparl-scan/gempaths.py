import json, math, collections, sys
import numpy as np
W='/root/work'
ks=json.load(open(f'{W}/dl/kreisgrenzen/data/kreise.json'))
lam=np.array([math.radians(k['lon']) for k in ks]); mer=np.array([math.log(math.tan(math.pi/4+math.radians(k['lat'])/2)) for k in ks])
X=np.array([k['x'] for k in ks]); Y=np.array([k['y'] for k in ks])
sx,tx=np.polyfit(lam,X,1); sy,ty=np.polyfit(mer,Y,1)
print('fit',sx,tx,sy,ty, np.abs(sx*lam+tx-X).max(), np.abs(sy*mer+ty-Y).max())
def P(lon,lat): return sx*math.radians(lon)+tx, sy*math.log(math.tan(math.pi/4+math.radians(lat)/2))+ty
g=json.load(open(f'{W}/geo/gem.json'))
out=collections.defaultdict(dict)
def ring(r):
    pts=[P(*c) for c in r]; s=''; last=None
    for i,(x,y) in enumerate(pts):
        t=(round(x,2),round(y,2))
        if t==last: continue
        s+=('M' if i==0 else 'L')+f'{t[0]:g},{t[1]:g}'; last=t
    return s+'Z'
for f in g['features']:
    ars=f['properties']['ARS']; geom=f['geometry']
    if not geom: continue
    polys=geom['coordinates'] if geom['type']=='MultiPolygon' else [geom['coordinates']]
    d=''.join(ring(r) for p in polys for r in p)
    k=ars[:5]
    out[k][ars]=out[k].get(ars,'')+d
json.dump(out,open(f'{W}/gem_paths.json','w'),separators=(',',':'))
print(len(out), sum(len(v) for v in out.values()))
