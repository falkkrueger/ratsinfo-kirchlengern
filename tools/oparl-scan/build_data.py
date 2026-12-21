#!/usr/bin/env python3
"""Baut daten.json fuer die OParl-Karte aus base.json, Kartenpfaden und optional Scan-Ergebnissen."""
import json, os, sys, collections

W = os.path.expanduser("~/work")
base = json.load(open(f"{W}/base.json"))
geo = f"{W}/dl/kreisgrenzen/data"
de = json.load(open(f"{geo}/deutschland.json"))
kk = json.load(open(f"{geo}/kreis-karte.json"))
kinfo = {k["id"]: k for k in json.load(open(f"{geo}/kreise.json"))}
scan = {}
sp = f"{W}/scan_result.json"
if os.path.exists(sp):
    scan = json.load(open(sp))  # id -> {s, o, v, r}
gemgeo = {}
gp = f"{W}/gem_paths.json"
if os.path.exists(gp):
    gemgeo = json.load(open(gp))  # kreisId -> {ars: path}, plus viewBox

# Status: 4 OParl antwortet (geprueft), 3 OParl gelistet (ungeprueft), 2 ueber Verband/Kreis,
#         1 Ratsinfo gefunden, kein OParl, 0 nichts gefunden / nicht geprueft
LISTED = {"OParl gelistet": 3}
VIA = {"über Verbandsgemeinde gelistet", "über Amt gelistet", "über Samtgemeinde gelistet"}

def st_from(row_status, ep, key):
    s = scan.get(key)
    if s:
        return s
    if row_status in LISTED:
        return {"s": 3, "o": ep}
    if row_status in VIA:
        return {"s": 2, "o": ep}
    return {"s": 0}

verb = {}
for r in base["Gemeindeverbände"][1:]:
    rs, name, art, land, kreis, n, ew, stt, ep = r
    x = st_from(stt, ep, rs)
    verb[rs] = [rs, name, art, ew, n, x.get("s", 0), x.get("o") or "", x.get("v") or "", x.get("r") or ""]

gem = []
for r in base["Gemeinden"][1:]:
    ars, name, art, ew, kreis, vb, land, stt, ep = r
    x = st_from(stt, ep, ars)
    s = x.get("s", 0)
    # Kirchlengern: eigener Sync laeuft, OParl 1.1 bestaetigt
    if ars == "057580020020":
        s, x = 4, {"s": 4, "o": ep, "v": "Sternberg SD.NET"}
    # Erbt vom Verband, wenn dort OParl gefunden
    v = verb.get(ars[:9])
    if s < 2 and v and v[5] >= 3:
        s = 2; x = {"s": 2, "o": v[6], "v": v[7], "via": "v"}
    elif s < 1 and v and v[5] == 1:
        s = 1; x = {"s": 1, "v": v[7], "r": v[8], "via": "v"}
    gem.append([ars, name, art, int(ew or 0), s, x.get("o") or "", x.get("v") or "", x.get("r") or "", x.get("via", "")])

kt = {}
kart = {r[0]: r[2] for r in base["Kreise"][1:]}
for r in base["Kreise"][1:]:
    kid, name, art, land, n, ew, ng, stt, ep = r
    x = st_from(stt, ep, kid)
    kt[kid] = [x.get("s", 0), x.get("o") or "", x.get("v") or "", x.get("r") or ""]

# Gemeinden ohne eigenes Ergebnis, deren Kreis OParl hat und die Kreis-Koerperschaft fuehrt -> scan liefert "via k"

agg = collections.defaultdict(lambda: [0, 0, 0, 0, 0, 0, 0])  # n, n_oparl(>=2), ew, ew_oparl, n_ris, n4, n3
for g in gem:
    for key in (g[0][:5], g[0][:2], "DE"):
        a = agg[key]
        a[0] += 1; a[2] += g[3]
        if g[4] >= 2:
            a[1] += 1; a[3] += g[3]
        if g[4] == 1:
            a[4] += 1
        if g[4] == 4:
            a[5] += 1
        if g[4] == 3:
            a[6] += 1

kreise = []
for kid, d in kk["kreise"].items():
    i = kinfo[kid]
    kreise.append({"id": kid, "n": i["name"], "b": kart.get(kid, i["bez"]), "bl": i["bl"], "d": d, "x": i["x"], "y": i["y"], "a": agg[kid], "kt": kt.get(kid, [0, "", "", ""])})
laender = [{"id": l["id"], "n": l["name"], "d": l["d"], "a": agg[l["id"]]} for l in de["laender"]]

parl = [r for r in base["Land-Bund-EU"][1:]]
lt_by_land = {}
landnames = {l["n"]: l["id"] for l in laender}
LT = {"Landtag Schleswig-Holstein": "01", "Hamburgische Bürgerschaft": "02", "Niedersächsischer Landtag": "03", "Bremische Bürgerschaft": "04", "Landtag Nordrhein-Westfalen": "05", "Hessischer Landtag": "06", "Landtag Rheinland-Pfalz": "07", "Landtag von Baden-Württemberg": "08", "Bayerischer Landtag": "09", "Landtag des Saarlandes": "10", "Abgeordnetenhaus Berlin": "11", "Landtag Brandenburg": "12", "Landtag Mecklenburg-Vorpommern": "13", "Sächsischer Landtag": "14", "Landtag von Sachsen-Anhalt": "15", "Thüringer Landtag": "16"}
for r in parl:
    if r[0] == "Land":
        lt_by_land[LT[r[1]]] = r[1:]

out = {
    "w": de["width"], "h": de["height"],
    "laender": laender, "kreise": kreise,
    "gem": gem, "verb": list(verb.values()),
    "lt": lt_by_land, "bund": [r for r in parl if r[0] != "Land"],
    "sonder": base["OParl-Sonderfälle"][1:],
    "de": agg["DE"],
    "scan": bool(scan),
    "note": os.environ.get("NOTE", ""),
    "gemgeo": bool(gemgeo),
}
od = sys.argv[1] if len(sys.argv) > 1 else f"{W}/site"
os.makedirs(od, exist_ok=True)
json.dump(out, open(f"{od}/daten.json", "w"), ensure_ascii=False, separators=(",", ":"))
if gemgeo:
    os.makedirs(f"{od}/gem", exist_ok=True)
    import shutil
    shutil.rmtree(f"{od}/gem"); os.makedirs(f"{od}/gem")
    byl = collections.defaultdict(dict)
    for kid, paths in gemgeo.items():
        byl[kid[:2]][kid] = paths
    for bl, m in byl.items():
        json.dump(m, open(f"{od}/gem/{bl}.json", "w"), separators=(",", ":"))
print("ok", os.path.getsize(f"{od}/daten.json"), agg["DE"])
