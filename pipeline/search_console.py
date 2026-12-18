"""Henter Google Search Console-tal for ikigaiguide.dk og skriver dem til results/.

Brug: python3 pipeline/search_console.py
Kører dagligt i GitHub Actions, så CEO-økten ikke er afhængig af Christians Mac. Læser kun.

Kræver hemmeligheden GSC_SERVICE_ACCOUNT_JSON: JSON-nøglen til en servicekonto i Google Cloud,
som er tilføjet som bruger på en eller begge ejendomme (EJENDOMME) i Search Console. Den med flest eksponeringer bruges.
Mangler den, skrives ingenting, og kørslen lykkes alligevel.

Kun standardbiblioteket og openssl (findes på GitHub Actions' ubuntu): JWT'en signeres med openssl.

Skriver:
- results/soegning.json   rå tal (totaler, forespørgsler, sider, lande, indeksstatus pr. adresse)
- results/SOEGNING.md     læsbar oversigt til CEO-økten
"""
import base64
import http.client
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RESULTS = REPO / "results"
SITE = "https://ikigaiguide.dk/"  # vælges om ved kørsel ud fra de ejendomme, servicekontoen har adgang til
EJENDOMME = ["sc-domain:ikigaiguide.dk", "https://ikigaiguide.dk/"]  # domæneejendommen dækker alt og foretrækkes
SITEMAP = "https://ikigaiguide.dk/sitemap.xml"
SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
API = "https://searchconsole.googleapis.com"
LAG_DAGE = 3          # Search Console-data er først nogenlunde færdige efter 2 til 3 dage
TOP = 25
MAX_INSPEKTIONER = 120  # Googles grænse er 2.000 om dagen pr. ejendom
INSPEKTION_SEKUNDER = 240  # samlet tidsbudget for inspektionerne, så jobbet ikke løber tør for tid
NETFEJL = (OSError, http.client.HTTPException, ValueError)  # URLError, TimeoutError og afbrudte forbindelser
UA = {"User-Agent": "ikiguiden-autopilot/1.0 (+https://ikigaiguide.dk)"}


def log(msg):
    print(f"[search_console] {msg}", flush=True)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def adgangsnoegle(konto: dict) -> str:
    """Bytter servicekontoens nøgle til et kortlivet adgangstoken (OAuth 2.0 JWT bearer)."""
    nu = int(time.time())
    hoved = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    krav = _b64(json.dumps({
        "iss": konto["client_email"], "scope": SCOPE, "aud": konto["token_uri"],
        "iat": nu, "exp": nu + 3600,
    }).encode())
    usigneret = f"{hoved}.{krav}".encode()
    noegle = konto["private_key"]
    with tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False) as f:
        os.chmod(f.name, 0o600)
        sti = f.name
        f.write(noegle)
    try:
        signatur = subprocess.run(["openssl", "dgst", "-sha256", "-sign", sti], input=usigneret,
                                  capture_output=True, check=True).stdout
    finally:
        os.unlink(sti)
    jwt = f"{hoved}.{krav}.{_b64(signatur)}"
    data = urllib.parse.urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                   "assertion": jwt}).encode()
    with urllib.request.urlopen(urllib.request.Request(konto["token_uri"], data=data), timeout=30) as r:
        return json.load(r)["access_token"]


def _post(token: str, sti: str, body: dict, timeout=60) -> dict:
    req = urllib.request.Request(f"{API}{sti}", data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json", **UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def fejltekst(e) -> str:
    """Kort fejltekst til loggen: HTTP-kode og Googles egen begrundelse. Aldrig nøglen eller adgangsnøglen."""
    if not isinstance(e, urllib.error.HTTPError):
        return type(e).__name__
    try:
        fejl = json.loads(e.read().decode("utf-8", "replace") or "{}").get("error", {})
        if not isinstance(fejl, dict):
            fejl = {}
        detaljer = fejl.get("details")
        grunde = [str(d.get("reason")) for d in (detaljer if isinstance(detaljer, list) else [])
                  if isinstance(d, dict) and d.get("reason")]
        dele = [f"HTTP {e.code}", str(fejl.get("status") or ""), ",".join(grunde)]
        besked = " ".join(str(fejl.get("message") or "").split())[:300]
        return " ".join(d for d in dele if d) + (f": {besked}" if besked else "")
    except Exception:  # noqa: BLE001 - fejlteksten må aldrig vælte kørslen
        return f"HTTP {e.code}"


def synlige_ejendomme(token: str) -> list:
    """Ejendommene i EJENDOMME, som servicekontoen kan se, i EJENDOMME's rækkefølge."""
    req = urllib.request.Request(f"{API}/webmasters/v3/sites", headers={"Authorization": f"Bearer {token}", **UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        synlige = {e.get("siteUrl") for e in json.load(r).get("siteEntry", [])
                   if e.get("permissionLevel") != "siteUnverifiedUser"}
    return [e for e in EJENDOMME if e in synlige]


def bedste_ejendom(maalt: dict):
    """Ejendommen med flest eksponeringer i de to perioder tilsammen. Ved lighed vinder den første.

    En nyoprettet ejendom kan mangle historik, så domæneejendommen er ikke altid den mest komplette."""
    bedst = None
    for ejendom, (nu, foer) in maalt.items():
        if bedst is None or nu["eksponeringer"] + foer["eksponeringer"] > sum(
                t["eksponeringer"] for t in maalt[bedst]):
            bedst = ejendom
    return bedst


def _site_sti() -> str:
    return "/webmasters/v3/sites/" + urllib.parse.quote(SITE, safe="") + "/searchAnalytics/query"


def perioder(i_dag: date):
    slut = i_dag - timedelta(days=LAG_DAGE)
    start = slut - timedelta(days=6)
    return (start, slut), (start - timedelta(days=7), start - timedelta(days=1))


def _rund(r: dict) -> dict:
    return {"klik": int(r.get("clicks", 0)), "eksponeringer": int(r.get("impressions", 0)),
            "ctr": round(float(r.get("ctr", 0)) * 100, 1), "placering": round(float(r.get("position", 0)), 1)}


def sti_af(url: str) -> str:
    p = urllib.parse.urlparse(url)
    return (p.path or "/") + (f"?{p.query}" if p.query else "")


def analyse(token: str, periode, dimension=None, limit=TOP) -> list:
    body = {"startDate": periode[0].isoformat(), "endDate": periode[1].isoformat(), "rowLimit": limit}
    if dimension:
        body["dimensions"] = [dimension]
    rows = _post(token, _site_sti(), body).get("rows", [])
    ud = []
    for r in rows:
        rad = _rund(r)
        if dimension:
            noegle = r["keys"][0]
            rad[dimension] = sti_af(noegle) if dimension == "page" else noegle
        ud.append(rad)
    return ud


def sitemap_adresser(url=SITEMAP) -> list:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        rod = ET.fromstring(r.read())
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    return [loc.text.strip() for loc in rod.findall("s:url/s:loc", ns) if loc.text]


def _rens(tekst: str) -> str:
    """Googles danske statustekster kan indeholde tankestreger; de erstattes med bindestreg."""
    return str(tekst).replace("\u2013", "-").replace("\u2014", "-")


def prioriter(adresser, forrige):
    """Fortsæt efter sidste succes. Gamle målinger tælles aldrig i dagens resultat."""
    unikke = list(dict.fromkeys(adresser))
    if not isinstance(forrige, dict) or forrige.get("ejendom") != SITE:
        return unikke
    seneste = forrige.get("indeks") or []
    if not isinstance(seneste, list):
        return unikke
    positioner = {sti_af(url): i for i, url in enumerate(unikke)}
    for side in reversed(seneste):
        if isinstance(side, dict) and isinstance(side.get("sti"), str) and side["sti"] in positioner:
            start = positioner[side["sti"]] + 1
            return unikke[start:] + unikke[:start]
    return unikke


def inspicer(token: str, adresser: list) -> tuple:
    status, fejl = [], []
    frist = time.monotonic() + INSPEKTION_SEKUNDER
    for url in adresser[:MAX_INSPEKTIONER]:
        if time.monotonic() > frist:
            fejl.append(f"Tidsbudgettet for inspektion blev brugt op efter {len(status)} adresser.")
            break
        try:
            svar = _post(token, "/v1/urlInspection/index:inspect",
                         {"inspectionUrl": url, "siteUrl": SITE, "languageCode": "da"}, timeout=20)
            idx = svar.get("inspectionResult", {}).get("indexStatusResult", {})
            status.append({"sti": sti_af(url), "dom": idx.get("verdict", ""),
                           "daekning": _rens(idx.get("coverageState", "")), "sidst_crawlet": idx.get("lastCrawlTime", "")})
        except urllib.error.HTTPError as e:
            fejl.append(f"{sti_af(url)}: HTTP {e.code}")
            if e.code in (403, 429):
                fejl.append("Inspektionen stoppede (ingen adgang eller kvote brugt op).")
                break
        except NETFEJL as e:
            fejl.append(f"{sti_af(url)}: {type(e).__name__}")
    return status, fejl


def _tal(n) -> str:
    return f"{n:,}".replace(",", ".") if isinstance(n, int) else str(n).replace(".", ",")


def oversigt(data: dict) -> str:
    nu, foer = data["periode"], data["forrige_periode"]
    t, tf = data["total"], data["forrige_total"]
    linjer = [f"# Search Console for ikigaiguide.dk (hentet {data['hentet']})", "",
              f"Seneste 7 dage med færdige data: {nu[0]} til {nu[1]}. Forrige 7 dage: {foer[0]} til {foer[1]}.", ""]
    ejendomme = data.get("ejendomme") or {}
    if len(ejendomme) > 1:
        andre = [f"{e} ({v['eksponeringer']} eksponeringer, forrige uge {v['forrige_eksponeringer']})"
                 for e, v in ejendomme.items() if e != data.get("ejendom")]
        linjer += [f"Ejendom: {data.get('ejendom')} (den med flest eksponeringer i de to uger; ved lighed den første)."
                   + (f" Øvrige: {', '.join(andre)}." if andre else ""), ""]
    linjer += ["| | Seneste 7 dage | Forrige 7 dage |", "| --- | --- | --- |"]
    for navn, k in (("Klik", "klik"), ("Eksponeringer", "eksponeringer"), ("CTR (%)", "ctr"), ("Gns. placering", "placering")):
        linjer.append(f"| {navn} | {_tal(t.get(k, 0))} | {_tal(tf.get(k, 0))} |")
    for titel, ental, noegle, kol in (("Forespørgsler", "Forespørgsel", "forespoergsler", "query"),
                                      ("Sider", "Side", "sider", "page"), ("Lande", "Land", "lande", "country")):
        rows = data.get(noegle) or []
        linjer += ["", f"## {titel}, seneste 7 dage (top {TOP})", ""]
        if not rows:
            linjer.append("Ingen rækker i perioden.")
            continue
        linjer += [f"| {ental} | Klik | Eksponeringer | Placering |",
                   "| --- | --- | --- | --- |"]
        linjer += [f"| {_rens(r[kol]).replace('|', '/')} | {r['klik']} | {r['eksponeringer']} | {_tal(r['placering'])} |" for r in rows]
    idx = data.get("indeks") or []
    linjer += ["", "## Indeksering (URL-inspektion af adresserne i sitemap)", ""]
    if "sitemap_antal" in data:
        linjer.append(f"Ejendom {data['ejendom']}. Kontrolleret {len(idx)} af {data['sitemap_antal']} adresser. "
                      "Manglende inspektion siger intet om indeksering.")
    if idx:
        taelling = Counter(r["daekning"] or "ukendt" for r in idx)
        indekseret = sum(1 for r in idx if r["dom"] == "PASS")
        linjer.append(f"{indekseret} af {len(idx)} kontrollerede adresser er indekseret.")
        linjer += ["", "| Status | Antal |", "| --- | --- |"]
        linjer += [f"| {k} | {v} |" for k, v in taelling.most_common()]
        ikke = [r for r in idx if r["dom"] != "PASS"]
        if ikke:
            linjer += ["", "Ikke indekseret:", ""] + [f"- {r['sti']} ({r['daekning'] or 'ukendt'})" for r in ikke]
    else:
        linjer.append("Indeksstatus kunne ikke hentes i denne kørsel.")
    if data.get("fejl"):
        linjer += ["", "## Fejl", ""] + [f"- {f}" for f in data["fejl"]]
    return "\n".join(linjer) + "\n"


def main():
    raw = os.environ.get("GSC_SERVICE_ACCOUNT_JSON", "").strip()
    if not raw:
        log("GSC_SERVICE_ACCOUNT_JSON er ikke sat. Der hentes ingen Search Console-tal.")
        return 0
    try:
        konto = json.loads(raw)
        token = adgangsnoegle(konto)
    except Exception as e:  # noqa: BLE001 - må aldrig vælte den daglige kørsel, og nøglen må aldrig logges
        log(f"Kunne ikke logge servicekontoen på ({type(e).__name__}). Tjek hemmeligheden og at kontoen er tilføjet i Search Console.")
        return 0
    global SITE
    try:
        kandidater = synlige_ejendomme(token) or [SITE]
    except NETFEJL as e:
        kandidater = [SITE]
        log(f"Kunne ikke liste ejendomme ({fejltekst(e)}); bruger {SITE}.")
    nu, foer = perioder(datetime.now(timezone.utc).date())
    maalt, sidste_fejl, ejendomsfejl = {}, None, []
    for ejendom in kandidater:
        SITE = ejendom
        try:
            maalt[ejendom] = ((analyse(token, nu) or [_rund({})])[0], (analyse(token, foer) or [_rund({})])[0])
            log(f"{ejendom}: {maalt[ejendom][0]['eksponeringer']} eksponeringer, forrige uge {maalt[ejendom][1]['eksponeringer']}.")
        except urllib.error.HTTPError as e:
            sidste_fejl = e
            ejendomsfejl.append(f"{ejendom} kunne ikke læses (HTTP {e.code}).")
            log(f"Search Console svarede {e.code} for {ejendom} ({fejltekst(e)}). Er servicekontoen tilføjet som bruger på ejendommen?")
        except NETFEJL as e:
            sidste_fejl = e
            ejendomsfejl.append(f"{ejendom} kunne ikke nås ({type(e).__name__}).")
            log(f"Search Console kunne ikke nås for {ejendom} ({type(e).__name__}).")
    if not maalt:
        log(f"Ingen ejendom kunne læses ({type(sidste_fejl).__name__}). Der gemmes ingen nye tal.")
        return 0
    SITE = bedste_ejendom(maalt)
    data = {"hentet": datetime.now(timezone.utc).isoformat(timespec="minutes"), "ejendom": SITE,
            "periode": [nu[0].isoformat(), nu[1].isoformat()],
            "forrige_periode": [foer[0].isoformat(), foer[1].isoformat()], "fejl": ejendomsfejl,
            "ejendomme": {e: {"eksponeringer": t[0]["eksponeringer"], "forrige_eksponeringer": t[1]["eksponeringer"]}
                          for e, t in maalt.items()}}
    try:
        data["total"], data["forrige_total"] = maalt[SITE]
        data["forespoergsler"] = analyse(token, nu, "query")
        data["sider"] = analyse(token, nu, "page")
        data["lande"] = analyse(token, nu, "country", 10)
    except urllib.error.HTTPError as e:
        log(f"Search Console svarede {e.code} for {SITE} ({fejltekst(e)}). Er servicekontoen tilføjet som bruger på ejendommen?")
        return 0
    except NETFEJL as e:
        log(f"Search Console kunne ikke nås ({type(e).__name__}).")
        return 0
    try:
        try:
            forrige = json.loads((RESULTS / "soegning.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            forrige = {}
        adresser = prioriter(sitemap_adresser(), forrige)
        data["sitemap_antal"] = len(adresser)
        data["indeks"], fejl = inspicer(token, adresser)
        data["fejl"] += fejl
    except (*NETFEJL, ET.ParseError) as e:
        data["indeks"] = []
        data["fejl"].append(f"Sitemap eller inspektion: {type(e).__name__}")
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "soegning.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (RESULTS / "SOEGNING.md").write_text(oversigt(data), encoding="utf-8")
    log(f"Gemte Search Console-tal: {data['total']['klik']} klik, {data['total']['eksponeringer']} eksponeringer.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
