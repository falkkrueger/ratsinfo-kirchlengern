#!/usr/bin/env python3
"""Bundesweiter OParl-Suchlauf.

Stufe 1: Websites aller Gemeinden/Verbaende/Kreise aus Wikidata (AGS/RS/Kreisschluessel).
Stufe 2: Startseite (und ggf. eine Ebene tiefer) nach Ratsinfo-Links durchsuchen.
Stufe 3: Je Ratsinfo-System Hersteller erkennen, OParl-Einstieg pruefen, Koerperschaften lesen.

Hoefliches Verhalten: pro Host strikt seriell, Pause zwischen Anfragen, wenige Anfragen je System.
Alle Stufen sind wiederaufnehmbar (JSON-Lines).
"""
import json, re, sys, time, threading, html, os, ssl, gzip, zlib
import urllib.request, urllib.parse, urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed

UA = "Mozilla/5.0 (compatible; OParl-Verzeichnis-Scan/1.0; einmalige Bestandsaufnahme)"
TIMEOUT = 12
HOST_PAUSE = 1.0
SKIP_HOSTS = {"kirchlengern.ratsinfomanagement.net"}  # bekannt, nicht erneut abfragen

W = os.path.dirname(os.path.abspath(__file__))
D = sys.argv[2] if len(sys.argv) > 2 else os.path.join(W, "data")
os.makedirs(D, exist_ok=True)

_ctx = ssl.create_default_context()
_ctx_noverify = ssl.create_default_context(); _ctx_noverify.check_hostname = False; _ctx_noverify.verify_mode = ssl.CERT_NONE
_hostlocks = {}; _hl = threading.Lock(); _last = {}


def hostlock(h):
    with _hl:
        if h not in _hostlocks:
            _hostlocks[h] = threading.Lock()
        return _hostlocks[h]


def fetch(url, accept="text/html,*/*", maxbytes=3_000_000):
    """GET mit Host-Lock und Pause. Gibt (final_url, status, ctype, text) zurueck."""
    h = urllib.parse.urlsplit(url).hostname or ""
    if h in SKIP_HOSTS:
        return url, -2, "", ""
    with hostlock(h):
        dt = time.time() - _last.get(h, 0)
        if dt < HOST_PAUSE:
            time.sleep(HOST_PAUSE - dt)
        try:
            for ctx in (_ctx, _ctx_noverify):
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept, "Accept-Encoding": "gzip, deflate", "Accept-Language": "de"})
                    with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as r:
                        raw = r.read(maxbytes)
                        enc = r.headers.get("Content-Encoding", "")
                        if enc == "gzip":
                            raw = gzip.decompress(raw)
                        elif enc == "deflate":
                            raw = zlib.decompress(raw)
                        ct = r.headers.get("Content-Type", "")
                        cs = r.headers.get_content_charset() or "utf-8"
                        try:
                            txt = raw.decode(cs, "replace")
                        except LookupError:
                            txt = raw.decode("utf-8", "replace")
                        return r.geturl(), r.status, ct, txt
                except ssl.SSLError:
                    continue
                except urllib.error.URLError as e:
                    if isinstance(getattr(e, "reason", None), ssl.SSLError):
                        continue
                    raise
            return url, -1, "", "ssl"
        except urllib.error.HTTPError as e:
            return url, e.code, "", ""
        except Exception as e:
            return url, -1, "", type(e).__name__
        finally:
            _last[h] = time.time()


def jl_done(path, key):
    done = set()
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            try:
                done.add(json.loads(line)[key])
            except Exception:
                pass
    return done

# ---------------------------------------------------------------- Stufe 1
SPARQL = """PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?item ?itemLabel ?ags ?rs ?ks ?site WHERE {
  { ?item wdt:P439 ?ags } UNION { ?item wdt:P1388 ?rs } UNION { ?item wdt:P440 ?ks }
  ?item wdt:P856 ?site .
  FILTER NOT EXISTS { ?item wdt:P576 ?end }
  OPTIONAL { ?item rdfs:label ?itemLabel FILTER(LANG(?itemLabel)="de") }
}"""


def stage1():
    url = "https://qlever.dev/api/wikidata?query=" + urllib.parse.quote(SPARQL)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/sparql-results+json"})
    data = json.load(urllib.request.urlopen(req, timeout=300))
    rows = []
    for b in data["results"]["bindings"]:
        g = lambda k: b.get(k, {}).get("value")
        rows.append({"wd": g("item").rsplit("/", 1)[-1], "label": g("itemLabel"), "ags": g("ags"), "rs": g("rs"), "ks": g("ks"), "site": g("site")})
    json.dump(rows, open(os.path.join(D, "wikidata.json"), "w"), ensure_ascii=False)
    print("wikidata rows", len(rows))

# ---------------------------------------------------------------- Stufe 2
RIS_HREF = re.compile(r"ratsinfo|ratsinformation|sessionnet|sitzungsdienst|sitzung-online|buergerinfo|b%c3%bcrgerinfo|bürgerinfo|allris|more-rubin|ratsinfomanagement|gremien\.info|sdnet|rim\.ekom21|/rim\d|si0040|si0057|si0046|si010|to010|kp0040|//ris\.|/ris/|gremieninfo|ratsportal|kommunalinfo|sitzungskalender|/bi/|/oi/|oparl|ris-|-ris\.|regisafe|session\.|sitzungen\.|gremien\.|ratsinfo-online|ekom21|krz\.de|kdvz|citkomm|kdo\.de|komuna|civento|cc-egov|rim\.|/buergerinfo|politik\.|cms-ris|ratsdoc|rathausinfo", re.I)
RIS_TEXT = re.compile(r"ratsinfo|rats-?informations|bürger-?informations|buergerinformations|sitzungskalender|sitzungsdienst|gremieninfo|gremien-?info|sitzungstermine|\bris\b|ratsinformation|kreistagsinfo|sitzungen und beschlüsse|bürgerinfo|sessionnet|allris|oparl", re.I)
NAV = re.compile(r"politik|rathaus|gemeinderat|stadtrat|kreistag|gremien|sitzung|verwaltung|kommunalpolitik|rat\b|ratsarbeit|bürger|buerger|amt\b|verbandsgemeinde|samtgemeinde", re.I)
BAD = re.compile(r"facebook|twitter|instagram|youtube|linkedin|xing|whatsapp|mailto:|tel:|\.pdf($|\?)|\.jpe?g|\.png|\.docx?|maps\.google|wikipedia|tiktok|mastodon", re.I)
A_RE = re.compile(r"<a\b[^>]*?href\s*=\s*[\"']([^\"'#>]+)[\"'][^>]*>(.*?)</a>", re.I | re.S)
TAG = re.compile(r"<[^>]+>")


def links(base, txt):
    out = []
    for href, inner in A_RE.findall(txt):
        href = html.unescape(href.strip())
        if BAD.search(href) or href.startswith("javascript"):
            continue
        t = html.unescape(TAG.sub(" ", inner))
        t = re.sub(r"\s+", " ", t).strip()[:120]
        m = re.search(r"title\s*=\s*[\"']([^\"']+)", inner)
        try:
            u = urllib.parse.urljoin(base, href)
        except Exception:
            continue
        if u.startswith("http"):
            out.append((u, t))
    # auch iframes / Weiterleitungen per JS
    for u in re.findall(r"(?:src|location\.href|window\.open\()\s*=?\s*\(?[\"'](https?://[^\"']+)", txt, re.I):
        out.append((u, ""))
    return out


def ris_candidates(base, txt):
    host = urllib.parse.urlsplit(base).hostname or ""
    c = []
    for u, t in links(base, txt):
        uh = urllib.parse.urlsplit(u).hostname or ""
        path = urllib.parse.urlsplit(u).path.lower()
        score = 0
        if RIS_HREF.search(u.replace(host, "", 1) if uh == host else u):
            score += 2
        if RIS_TEXT.search(t):
            score += 2
        if score >= 2:
            # reine Unterseiten der Gemeindeseite ohne RIS-Hinweis in URL zaehlen weniger
            c.append((score + (1 if uh != host else 0), u, t))
    c.sort(key=lambda x: -x[0])
    seen = set(); res = []
    for s, u, t in c:
        if u not in seen:
            seen.add(u); res.append({"u": u, "t": t, "s": s})
    return res[:8]


def scan_site(ent):
    site = ent["site"]
    r = {"id": ent["id"], "site": site}
    fu, st, ct, txt = fetch(site)
    r["status"] = st; r["final"] = fu
    if st != 200:
        return r
    cand = ris_candidates(fu, txt)
    if not any(x["s"] >= 3 for x in cand):
        host = urllib.parse.urlsplit(fu).hostname
        nav = []
        for u, t in links(fu, txt):
            if urllib.parse.urlsplit(u).hostname == host and (NAV.search(t) or NAV.search(urllib.parse.urlsplit(u).path)):
                if u not in nav and u.rstrip("/") != fu.rstrip("/"):
                    nav.append(u)
        for u in nav[:4]:
            fu2, st2, _, txt2 = fetch(u)
            if st2 == 200:
                cand += ris_candidates(fu2, txt2)
            if any(x["s"] >= 3 for x in cand):
                break
        r["depth"] = 2
    seen = set(); out = []
    for x in sorted(cand, key=lambda x: -x["s"]):
        if x["u"] not in seen:
            seen.add(x["u"]); out.append(x)
    r["ris"] = out[:8]
    return r


def stage2(targets_path, workers=48):
    ents = json.load(open(targets_path))
    outp = os.path.join(D, "sites.jsonl")
    done = jl_done(outp, "id")
    todo = [e for e in ents if e["id"] not in done and e.get("site")]
    print("stage2 todo", len(todo), flush=True)
    lock = threading.Lock(); n = 0
    with open(outp, "a", encoding="utf-8") as f, ThreadPoolExecutor(workers) as ex:
        futs = [ex.submit(scan_site, e) for e in todo]
        for fu in as_completed(futs):
            try:
                r = fu.result()
            except Exception as e:
                continue
            with lock:
                f.write(json.dumps(r, ensure_ascii=False) + "\n"); f.flush(); n += 1
                if n % 200 == 0:
                    print("stage2", n, time.strftime("%H:%M:%S"), flush=True)

# ---------------------------------------------------------------- Stufe 3

def is_oparl(txt):
    try:
        j = json.loads(txt)
    except Exception:
        return None
    if isinstance(j, dict):
        t = str(j.get("type", ""))
        if "oparl.org" in t and "schema" in t:
            return j
        if "data" in j and isinstance(j["data"], list) and j["data"] and "oparl.org" in str(j["data"][0].get("type", "")):
            return j
    return None


def vendor_of(u, page=""):
    l = (u + " " + page[:20000]).lower()
    if "ratsinfomanagement" in l or "sdnet" in l or "rim.ekom21" in l or "/rim" in u.lower() or "sternberg" in l:
        return "Sternberg SD.NET"
    if "allris" in l or "to010" in l or "si010_" in l or "cc e-gov" in l or "cc-egov" in l:
        return "CC e-gov ALLRIS"
    if "info.asp" in u.lower() or "/bi/" in u.lower() or "digitalfabrix" in l or "sessionnet" in l or "somacos" in l or "si0040" in l or "si0057" in l or "sitzung-online" in l or "si0046" in l:
        return "Somacos SessionNet"
    if "more-rubin" in l or "more!rubin" in l or "more rubin" in l:
        return "more!rubin"
    if "gremien.info" in l or "ratsinfo-online" in l:
        return "gremien.info / SessionNet-Hosting"
    if "regisafe" in l:
        return "regisafe"
    if "ris-portal" in l or "politik-bei-uns" in l:
        return "sonstiges"
    return "unbekannt"


def candidates_for(u, vendor, page):
    sp = urllib.parse.urlsplit(u)
    root = f"{sp.scheme}://{sp.netloc}"
    path = sp.path
    d = path.rsplit("/", 1)[0] + "/" if "/" in path else "/"
    segs = [s for s in path.split("/") if s]
    first = root + "/" + segs[0] + "/" if segs else root + "/"
    c = []
    # 1) direkter OParl-Link auf der Seite
    for m in re.findall(r"[\"'](https?://[^\"']*oparl[^\"']*|/[^\"']*oparl[^\"']*)[\"']", page, re.I):
        c.append(urllib.parse.urljoin(u, html.unescape(m)))
    if vendor.startswith("Sternberg"):
        b = root
        m = re.match(r"(/(?:sdnetrim|rim\d+|[a-z0-9_-]+)/)", path, re.I) if ("ekom21" in root or "kdvz" in root or "sdnetrim" in path or re.match(r"/rim\d", path)) else None
        bases = []
        mm = re.match(r"(.*?)/(?:sdnetrim/[^/]+/)?(?:Default|Meeting|Calendar|Pages|Meetings|Members|Organization|Index|Startseite|Gremien|Sitzungen)", path, re.I)
        if mm and mm.group(1):
            bases.append(root + mm.group(1))
        if m:
            bases.append(root + m.group(1).rstrip("/"))
        bases.append(root)
        for b in dict.fromkeys(bases):
            c += [b + "/webservice/oparl/v1.1/system", b + "/webservice/oparl/v1.0/system"]
    elif vendor.startswith("Somacos") or vendor.startswith("gremien"):
        c += [root + d + "oparl/1.0/system.asp", root + d + "oparl/1.1/system.asp", root + d + "oparl/system", root + "/public/oparl/system", root + "/oparl/system", first + "oparl/1.0/system.asp"]
    elif vendor.startswith("CC e-gov"):
        m = re.match(r"(.*?allris[^/]*/)", path, re.I)
        b = root + (m.group(1) if m else d)
        c += [b + "oparl/system", root + "/oparl/system", b + "oparl", root + d + "oparl/system"]
    elif vendor == "more!rubin":
        c += [root + "/oparl/system", root + "/oparl/v1/system", root + "/oparl"]
    else:
        c += [root + "/oparl/system", root + d + "oparl/1.0/system.asp", root + "/webservice/oparl/v1.1/system", root + d + "oparl/system", root + "/oparl", root + "/bi/oparl/1.0/system.asp"]
    return list(dict.fromkeys(c))[:9]


def read_bodies(sysj, sys_url):
    bodies = []
    burl = sysj.get("body") if isinstance(sysj.get("body"), str) else None
    if not burl and "body" in str(sysj.get("type", "")).lower():
        burl = None; lst = [sysj]
    pages = 0
    lst = []
    while burl and pages < 6:
        _, st, _, txt = fetch(burl, accept="application/json")
        pages += 1
        if st != 200:
            break
        try:
            j = json.loads(txt)
        except Exception:
            break
        data = j.get("data", j if isinstance(j, list) else [])
        lst += data if isinstance(data, list) else []
        burl = (j.get("links") or {}).get("next") if isinstance(j, dict) else None
    for b in lst:
        if isinstance(b, dict):
            bodies.append({k: b.get(k) for k in ("id", "name", "shortName", "ags", "rgs", "website", "classification", "modified") if b.get(k)})
    return bodies


def probe_system(u, hop=0):
    r = {"ris": u}
    fu, st, ct, page = fetch(u)
    r["ris_status"] = st; r["ris_final"] = fu
    page = page if st == 200 else ""
    v = vendor_of(fu, page)
    r["vendor"] = v
    # Zwischenseite der Gemeinde: einmal weiter zum eigentlichen System springen
    if v == "unbekannt" and page and hop == 0 and "oparl" not in page.lower():
        h0 = urllib.parse.urlsplit(fu).hostname
        for c in ris_candidates(fu, page):
            cu = c["u"]
            if norm_ris(cu) == norm_ris(fu):
                continue
            if vendor_of(cu) != "unbekannt" or urllib.parse.urlsplit(cu).hostname != h0:
                r2 = probe_system(cu, 1)
                r2["via_page"] = u
                r2["ris"] = u
                return r2
    fails = 0
    for c in candidates_for(fu, v, page):
        if fails >= 2:
            break
        cu, cst, cct, ctxt = fetch(c, accept="application/json")
        r.setdefault("tried", []).append([c, cst])
        if cst == -1:
            fails += 1
        if cst == 200:
            j = is_oparl(ctxt)
            if j:
                r["oparl"] = cu
                r["oparl_type"] = j.get("type")
                r["oparl_version"] = j.get("oparlVersion") or ("1.1" if "/1.1/" in str(j.get("type")) else "1.0")
                r["vendor_api"] = j.get("vendor") or j.get("product")
                if "System" in str(j.get("type")):
                    r["bodies"] = read_bodies(j, cu)
                else:
                    r["bodies"] = [{k: j.get(k) for k in ("id", "name", "shortName", "ags", "rgs") if j.get(k)}]
                break
    return r


def verify_one(u):
    r = {"ris": u, "listed": True}
    cu, st, ct, txt = fetch(u, accept="application/json")
    r["tried"] = [[u, st]]
    j = is_oparl(txt) if st == 200 else None
    if j:
        r["oparl"] = cu
        r["oparl_version"] = j.get("oparlVersion") or ("1.1" if "/1.1/" in str(j.get("type")) else "1.0")
        r["vendor_api"] = j.get("vendor") or j.get("product")
        r["vendor"] = vendor_of(u)
        r["bodies"] = read_bodies(j, cu) if "System" in str(j.get("type")) else [{k: j.get(k) for k in ("id", "name", "shortName", "ags", "rgs") if j.get(k)}]
    return r


def stage4(workers=32):
    """Endpunkte der offiziellen Liste je einmal pruefen."""
    outp = os.path.join(D, "listed.jsonl")
    done = jl_done(outp, "ris")
    todo = [l.strip() for l in open(os.path.join(D, "listed.txt")) if l.strip() and l.strip() not in done]
    with open(outp, "a", encoding="utf-8") as f, ThreadPoolExecutor(workers) as ex:
        for fu in as_completed([ex.submit(verify_one, u) for u in todo]):
            try:
                f.write(json.dumps(fu.result(), ensure_ascii=False) + "\n"); f.flush()
            except Exception:
                pass


def norm_ris(u):
    sp = urllib.parse.urlsplit(u)
    p = sp.path
    # auf das System-Verzeichnis kuerzen
    p = re.sub(r"/[^/]*\.(asp|aspx|php|html?)$", "/", p, flags=re.I)
    return f"{sp.scheme}://{sp.netloc}{p}"


def stage3(workers=96):
    outp = os.path.join(D, "systems.jsonl")
    done = jl_done(outp, "ris")
    seen = {}
    for line in open(os.path.join(D, "sites.jsonl"), encoding="utf-8"):
        r = json.loads(line)
        for x in (r.get("ris") or [])[:3]:
            if x["s"] >= 3 or (x["s"] >= 2 and len(r["ris"]) <= 2):
                seen.setdefault(norm_ris(x["u"]), x["u"])
    extra = os.path.join(D, "extra_ris.txt")
    if os.path.exists(extra):
        for l in open(extra):
            l = l.strip()
            if l:
                seen.setdefault(norm_ris(l), l)
    todo = [u for u in seen.values() if u not in done]
    print("stage3 todo", len(todo), flush=True)
    lock = threading.Lock(); n = 0
    with open(outp, "a", encoding="utf-8") as f, ThreadPoolExecutor(workers) as ex:
        futs = [ex.submit(probe_system, u) for u in todo]
        for fu in as_completed(futs):
            try:
                r = fu.result()
            except Exception:
                continue
            with lock:
                f.write(json.dumps(r, ensure_ascii=False) + "\n"); f.flush(); n += 1
                if n % 200 == 0:
                    print("stage3", n, time.strftime("%H:%M:%S"), flush=True)


def build_targets():
    base = json.load(open(os.path.join(D, "base.json")))
    wd = json.load(open(os.path.join(D, "wikidata.json")))
    by = {}
    for w in wd:
        for k in ("ags", "rs", "ks"):
            if w.get(k):
                by.setdefault(re.sub(r"\D", "", w[k]), []).append(w["site"])
    t = []
    def add(i, name, typ, keys, land):
        sites = []
        for k in keys:
            sites += by.get(k, [])
        site = sites[0] if sites else None
        t.append({"id": i, "name": name, "typ": typ, "land": land, "site": site, "wd_sites": list(dict.fromkeys(sites))[:3]})
    for r in base["Gemeinden"][1:]:
        ars = r[0]; ags = ars[:5] + ars[9:]
        add(ars, r[1], "G", [ars, ags], r[6])
    for r in base["Gemeindeverbände"][1:]:
        add(r[0], r[1], "V", [r[0], r[0] + "000"], r[3])
    for r in base["Kreise"][1:]:
        if r[2] != "Kreisfreie Stadt":
            add(r[0], r[1], "K", [r[0], r[0] + "000", r[0] + "0000000"], r[3])
    json.dump(t, open(os.path.join(D, "targets.json"), "w"), ensure_ascii=False)
    print("targets", len(t), "mit site", sum(1 for x in t if x["site"]))
    import collections
    print(collections.Counter((x["typ"], bool(x["site"])) for x in t))


def targets_from_wd():
    wd = json.load(open(os.path.join(D, "wikidata.json")))
    by = {}
    for w in wd:
        e = by.setdefault(w["wd"], {"id": w["wd"], "name": w["label"], "keys": set(), "sites": []})
        for k in ("ags", "rs", "ks"):
            if w.get(k):
                e["keys"].add(k + ":" + re.sub(r"\D", "", w[k]))
        if w["site"] not in e["sites"]:
            e["sites"].append(w["site"])
    t = []
    for e in by.values():
        e["keys"] = sorted(e["keys"]); e["site"] = e["sites"][0]
        t.append(e)
    json.dump(t, open(os.path.join(D, "targets.json"), "w"), ensure_ascii=False)
    print("targets", len(t))


if __name__ == "__main__":
    st = sys.argv[1]
    if st == "tw":
        targets_from_wd()
    if st == "t":
        build_targets()
    if st == "1":
        stage1()
    elif st == "2":
        stage2(os.path.join(D, "targets.json"))
    elif st == "3":
        stage3()
    elif st == "4":
        stage4()
