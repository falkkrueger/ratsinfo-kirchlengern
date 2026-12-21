#!/usr/bin/env python3
"""Fuehrt Scan-Ergebnisse (targets, sites, systems, listed) zu scan_result.json je Regionalschluessel zusammen.

Status: 4 OParl antwortet, 3 gelistet aber ungeprueft/nicht erreichbar, 2 ueber Verband/Kreis,
        1 Ratsinfo gefunden ohne OParl, 0 nichts gefunden.
"""
import json, os, re, collections, unicodedata, urllib.parse

W = os.path.expanduser("~/work")
S = f"{W}/scan"
base = json.load(open(f"{W}/base.json"))

def jl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8")] if os.path.exists(p) else []

targets = json.load(open(f"{S}/targets.json"))
sites = {r["id"]: r for r in jl(f"{S}/sites.jsonl")}
systems = {r["ris"]: r for r in jl(f"{S}/systems.jsonl")}
listed = {r["ris"]: r for r in jl(f"{S}/listed.jsonl")}

def norm_ris(u):
    sp = urllib.parse.urlsplit(u)
    p = re.sub(r"/[^/]*\.(asp|aspx|php|html?)$", "/", sp.path, flags=re.I)
    return f"{sp.scheme}://{sp.netloc}{p}"
sys_by_norm = {}
for u, r in systems.items():
    sys_by_norm.setdefault(norm_ris(u), r)

# Basis-Entitaeten
gem = {r[0]: r for r in base["Gemeinden"][1:]}
ags2ars = {a[:5] + a[9:]: a for a in gem}
verb = {r[0]: r for r in base["Gemeindeverbände"][1:]}
kreis = {r[0]: r for r in base["Kreise"][1:]}

def ent_of(t):
    out = set()
    for k in t["keys"]:
        typ, v = k.split(":")
        if typ == "rs" and len(v) == 12:
            if v in gem:
                out.add(v)
            elif v.endswith("000") and v[:9] in verb:
                out.add(v[:9])
            elif v.endswith("0000000") and v[:5] in kreis:
                out.add(v[:5])
        elif typ == "ags" and len(v) == 8:
            if v in ags2ars:
                out.add(ags2ars[v])
            elif v.endswith("000") and v[:5] in kreis and kreis[v[:5]][2] not in ("Kreisfreie Stadt", "Stadtkreis"):
                out.add(v[:5])
        elif typ == "ks" and v in kreis and kreis[v][2] not in ("Kreisfreie Stadt", "Stadtkreis"):
            out.add(v)
    return out

def norm_name(s):
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c)).replace("ß", "ss")
    s = re.sub(r",.*$", "", s)
    s = re.sub(r"\b(stadt|gemeinde|landkreis|kreis|hansestadt|samtgemeinde|verbandsgemeinde|amt|markt|flecken|landeshauptstadt|kreisstadt|universitatsstadt|der|die|das|bad)\b", " ", s)
    return re.sub(r"[^a-z0-9]+", "", s)

def guess(u, v=""):
    if v and v != "unbekannt":
        return v
    u = (u or "").lower()
    if re.search(r"ratsinfomanagement|sdnet|ekom21|webservice/oparl|/rim\d", u): return "Sternberg SD.NET"
    if re.search(r"system\.asp|sitzung-online|sessionnet|/bi/|/oi/|info\.asp|digitalfabrix", u): return "Somacos SessionNet"
    if "gremien.info" in u: return "Somacos SessionNet (gremien.info)"
    if "allris" in u: return "CC e-gov ALLRIS"
    if "more-rubin" in u: return "more!rubin"
    return "sonstige"

res = {}
def put(key, rec):
    old = res.get(key)
    if not old or rec["s"] > old["s"]:
        res[key] = rec

sysinfo = []  # (oparl, vendor, bodies, origin key)
unknown_sites = 0
for t in targets:
    keys = ent_of(t)
    if not keys:
        continue
    r = sites.get(t["id"])
    if not r:
        continue
    best = None
    for x in (r.get("ris") or [])[:3]:
        s = systems.get(x["u"]) or sys_by_norm.get(norm_ris(x["u"]))
        if not s:
            continue
        if s.get("oparl"):
            best = {"s": 4, "o": s["oparl"], "v": s.get("vendor") if s.get("vendor") != "unbekannt" else "", "r": s.get("ris_final") or x["u"]}
            sysinfo.append((s["oparl"], best["v"], s.get("bodies") or [], keys))
            break
        if s.get("ris_status") == 200 and (s.get("vendor") != "unbekannt" or x["s"] >= 4):
            cand = {"s": 1, "v": s.get("vendor") if s.get("vendor") != "unbekannt" else "", "r": s.get("ris_final") or x["u"]}
            if not best:
                best = cand
    if best:
        for k in keys:
            put(k, dict(best))

# Gelistete Endpunkte: gepruefte Antworten
for row in base["Gemeinden"][1:] + base["Gemeindeverbände"][1:] + base["Kreise"][1:]:
    key, ep = row[0], row[-1]
    if not ep or row[-2] != "OParl gelistet":
        continue
    l = listed.get(ep)
    if l and l.get("oparl"):
        put(key, {"s": 4, "o": ep, "v": l.get("vendor") or ""})
        sysinfo.append((ep, l.get("vendor") or "", l.get("bodies") or [], {key}))
    else:
        put(key, {"s": 3, "o": ep})

# Koerperschaften eines Systems auf Gemeinden abbilden (Kreis- oder Dienstleister-Systeme)
name_idx = collections.defaultdict(list)
for a, r in gem.items():
    name_idx[norm_name(r[1])].append(a)
via_body = 0
for ep, v, bodies, keys in sysinfo:
    kreise_ctx = {k[:5] for k in keys}
    for b in bodies:
        hit = None
        for f in ("ags", "rgs"):
            val = re.sub(r"\D", "", str(b.get(f) or ""))
            if len(val) == 8 and val in ags2ars:
                hit = ags2ars[val]
            elif len(val) == 12 and val in gem:
                hit = val
        if not hit and b.get("name"):
            c = name_idx.get(norm_name(b["name"]), [])
            c2 = [a for a in c if a[:5] in kreise_ctx] or (c if len(c) == 1 else [])
            if len(c2) == 1:
                hit = c2[0]
        if hit and (hit not in res or res[hit]["s"] < 4):
            res[hit] = {"s": 4, "o": ep, "v": v, "via": "k" if hit not in keys else ""}
            via_body += 1

for k, v in res.items():
    if len(k) == 12 and v["s"] == 4 and not v.get("via"):
        vb = res.get(k[:9])
        if vb and vb.get("o") == v.get("o"):
            v["via"] = "v"
VN = {"gremien.info / SessionNet-Hosting": "Somacos SessionNet (gremien.info)", "sonstiges": "sonstige"}
for v in res.values():
    if v.get("v") in VN:
        v["v"] = VN[v["v"]]
    if v["s"] in (1, 3, 4):
        v["v"] = guess(v.get("o") or v.get("r"), v.get("v"))
json.dump(res, open(f"{W}/scan_result.json", "w"), ensure_ascii=False)
c = collections.Counter((("G" if len(k) == 12 else "V" if len(k) == 9 else "K"), v["s"]) for k, v in res.items())
print("Ergebnisse", len(res), "ueber Koerperschaften", via_body)
for k in sorted(c):
    print(k, c[k])
vend = collections.Counter(v.get("v") or "?" for v in res.values() if v["s"] == 4)
print(vend.most_common(12))
vend1 = collections.Counter(v.get("v") or "?" for v in res.values() if v["s"] == 1)
print(vend1.most_common(12))
