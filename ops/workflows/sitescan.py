"""Website scanner for the building-company package (Jim, 20 Dec 2026).

Finds small building companies around Eindhoven whose website looks outdated, so Jim knows whom to offer a new
one-page site (+ AI help with mail, quotes and posts). Nothing is sent to anyone: the scanner only reads public
homepages and makes a list for Jim.

Where the companies come from: OpenStreetMap (free Overpass API), building trades with a website tag inside the
Eindhoven region box (Eindhoven, Veldhoven, Best, Son, Nuenen, Geldrop, Waalre). Jim can also check his own list:
/sitescan https://site1.nl https://site2.nl

What counts as outdated (higher score = more outdated): no https, not made for phones (no viewport tag), newest year
on the page 3+ years old, Flash, old WordPress, no contact/quote form. B.V. and public e-mail address are noted,
because only B.V.'s may be e-mailed without asking first (ACM); one-man businesses are marked so Jim skips them.

Costs: €0 (no paid API). Polite: one request per second, robots.txt respected, at most MAX_SITES sites per scan.
Run with /sitescan in Telegram or `python -m ops.run sitescan [urls]`."""
import csv
import datetime as dt
import html as htmllib
import re
import time
import urllib.robotparser
from urllib.parse import urljoin, urlparse

import requests

from ops.workflows import config

OUT_DIR = config.DATA / "sitescan"
OVERPASS = "https://overpass-api.de/api/interpreter"
BBOX = (51.36, 5.30, 51.53, 5.66)  # south, west, north, east: Eindhoven + Veldhoven, Best, Son, Nuenen, Geldrop, Waalre
CRAFTS = "builder|carpenter|joiner|roofer|plasterer|tiler|window_construction|floorer|insulation|stonemason|glaziery"
MAX_SITES = 300
UA = "Mozilla/5.0 (compatible; AIKantoorSiteCheck/1.0)"
TIMEOUT = 15
PAUSE = 1.0

YEAR_RE = re.compile(r"(?:©|&copy;|copyright)\s*(?:[^<\d]{0,40})?((?:19|20)\d\d)(?:\s*[-–]\s*((?:19|20)\d\d))?", re.I)
ANY_YEAR_RE = re.compile(r"\b(20[0-3]\d)\b")
BV_RE = re.compile(r"\bB\.\s?V\.?|\bBV\b", re.I)
ONE_MAN_RE = re.compile(r"\beenmanszaak\b|\bv\.?\s?o\.?\s?f\.?\b|\bvof\b", re.I)
MAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
KVK_RE = re.compile(r"\bk\.?v\.?k\.?\s*(?:nummer|nr\.?)?\s*[:.]?\s*(\d{8})\b", re.I)
WP_RE = re.compile(r'<meta[^>]+name=["\']generator["\'][^>]+content=["\']WordPress\s*(\d+)(?:\.(\d+))?', re.I)
GEN_RE = re.compile(r'<meta[^>]+name=["\']generator["\'][^>]+content=["\']([^"\']+)', re.I)


def _text(page: str) -> str:
    page = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", page)
    return htmllib.unescape(re.sub(r"(?s)<[^>]+>", " ", page))


def analyse(url: str, page: str, today: dt.date | None = None) -> dict:
    """Look at one homepage (final url + html) and give the signs of an old site. Pure: no network."""
    today = today or dt.date.today()
    low = page.lower()
    text = _text(page)
    years = [int(b or a) for a, b in YEAR_RE.findall(text)]
    if not years:
        years = [int(y) for y in ANY_YEAR_RE.findall(text) if int(y) <= today.year]
    year = max(years) if years else None
    wp = WP_RE.search(page)
    gen = GEN_RE.search(page)
    mails = sorted({m.lower() for m in MAIL_RE.findall(page)
                    if not m.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"))
                    and "sentry" not in m.lower() and "example" not in m.lower() and "wixpress" not in m.lower()})
    kvk = KVK_RE.search(text)
    signs, score = [], 0
    if not url.lower().startswith("https://"):
        signs.append("geen https")
        score += 2
    if 'name="viewport"' not in low and "name='viewport'" not in low and "name=viewport" not in low:
        signs.append("niet gemaakt voor telefoon")
        score += 3
    if year is None:
        signs.append("geen jaartal gevonden")
        score += 1
    elif year <= today.year - 3:
        signs.append(f"jaartal {year}")
        score += 3
    elif year <= today.year - 2:
        signs.append(f"jaartal {year}")
        score += 1
    if ".swf" in low or "shockwave-flash" in low:
        signs.append("Flash")
        score += 2
    if wp and int(wp.group(1)) < 5:
        signs.append(f"oude WordPress {wp.group(1)}")
        score += 1
    if "<form" not in low:
        signs.append("geen formulier")
        score += 1
    if low.count("<table") >= 4 and "display:flex" not in low.replace(" ", "") and "grid" not in low:
        signs.append("opmaak met tabellen")
        score += 1
    bv = bool(BV_RE.search(text))
    one_man = bool(ONE_MAN_RE.search(text)) and not bv
    return {"url": url, "score": score, "signs": ", ".join(signs), "year": year or "",
            "bv": "ja" if bv else ("nee (eenmanszaak/vof)" if one_man else "onbekend"),
            "email": ", ".join(mails[:3]), "kvk": kvk.group(1) if kvk else "",
            "generator": gen.group(1)[:40] if gen else "",
            "title": re.sub(r"\s+", " ", htmllib.unescape((re.search(r"(?is)<title[^>]*>(.*?)</title>", page) or
                                                           [None, ""])[1])).strip()[:80]}


def overpass_query() -> str:
    s, w, n, e = BBOX
    box = f"({s},{w},{n},{e})"
    sel = [f'nwr["craft"~"^({CRAFTS})$"]["website"]{box};', f'nwr["craft"~"^({CRAFTS})$"]["contact:website"]{box};',
           f'nwr["office"~"^(construction_company|builder)$"]["website"]{box};',
           f'nwr["office"~"^(construction_company|builder)$"]["contact:website"]{box};']
    return "[out:json][timeout:60];(" + "".join(sel) + ");out tags;"


def find_companies() -> list[dict]:
    """Building trades with a website in the Eindhoven box, from OpenStreetMap."""
    r = requests.post(OVERPASS, data={"data": overpass_query()}, headers={"User-Agent": UA}, timeout=90)
    r.raise_for_status()
    return companies_from_overpass(r.json())


def companies_from_overpass(data: dict) -> list[dict]:
    seen, out = set(), []
    for el in data.get("elements", []):
        t = el.get("tags", {})
        site = (t.get("website") or t.get("contact:website") or "").strip()
        if not site:
            continue
        if not site.startswith("http"):
            site = "http://" + site
        host = urlparse(site).netloc.lower().removeprefix("www.")
        if not host or host in seen:
            continue
        seen.add(host)
        out.append({"name": t.get("name", ""), "place": t.get("addr:city", ""), "site": site,
                    "trade": t.get("craft") or t.get("office", "")})
    return out[:MAX_SITES]


def _allowed(url: str, cache: dict) -> bool:
    root = "{0.scheme}://{0.netloc}".format(urlparse(url))
    if root not in cache:
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = requests.get(root + "/robots.txt", headers={"User-Agent": UA}, timeout=TIMEOUT)
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except requests.RequestException:
            rp.parse([])
        cache[root] = rp
    return cache[root].can_fetch(UA, url)


def check_site(company: dict, robots: dict) -> dict:
    row = {"name": company.get("name", ""), "place": company.get("place", ""), "trade": company.get("trade", "")}
    url = company["site"]
    try:
        if not _allowed(url, robots):
            return row | {"url": url, "score": -1, "signs": "robots.txt staat lezen niet toe"}
        r = requests.get(url, headers={"User-Agent": UA}, timeout=TIMEOUT, allow_redirects=True)
        if r.status_code >= 400:
            return row | {"url": url, "score": -1, "signs": f"site geeft fout {r.status_code}"}
        res = analyse(r.url, r.text[:600_000])
        if not res["email"] or res["bv"] == "onbekend":  # the contact page usually holds e-mail and legal form
            for path in ("/contact", "/contact/"):
                time.sleep(PAUSE)
                c_url = urljoin(r.url, path)
                if not _allowed(c_url, robots):
                    break
                try:
                    c = requests.get(c_url, headers={"User-Agent": UA}, timeout=TIMEOUT)
                except requests.RequestException:
                    continue
                if c.status_code < 400:
                    extra = analyse(c.url, c.text[:600_000])
                    res["email"] = res["email"] or extra["email"]
                    res["kvk"] = res["kvk"] or extra["kvk"]
                    if res["bv"] == "onbekend":
                        res["bv"] = extra["bv"]
                    break
        return row | res
    except requests.RequestException as e:
        return row | {"url": url, "score": -1, "signs": f"niet bereikbaar ({type(e).__name__})"}


def write_csv(rows: list[dict], when: dt.date | None = None) -> "config.Path":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"sitescan-{(when or dt.date.today()).isoformat()}.csv"
    cols = ["score", "name", "place", "trade", "url", "signs", "year", "bv", "email", "kvk", "generator", "title"]
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore", delimiter=";")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    return path


def rank(rows: list[dict]) -> list[dict]:
    """Most outdated first; B.V.'s before unknown, one-man businesses last (may not be e-mailed)."""
    order = {"ja": 0, "onbekend": 1}
    return sorted(rows, key=lambda r: (-int(r.get("score", -1)), order.get(r.get("bv", ""), 2), r.get("name", "")))


def summary(rows: list[dict], path) -> str:
    ok = [r for r in rows if int(r.get("score", -1)) >= 0]
    old = [r for r in ok if int(r["score"]) >= 4]
    lines = [f"🏗️ <b>Websitescan bouwbedrijven</b>: {len(rows)} sites bekeken, {len(old)} zien er verouderd uit.",
             "Alleen B.V.'s mag je ongevraagd mailen (met afmeldlink). Eenmanszaken en vof's niet.", ""]
    for r in [r for r in old if r.get("bv") != "nee (eenmanszaak/vof)"][:12]:
        name = r.get("name") or r.get("title") or urlparse(r["url"]).netloc
        lines.append(f"• <b>{htmllib.escape(name)}</b> ({htmllib.escape(r.get('place') or '?')}), score {r['score']}: "
                     f"{htmllib.escape(r['signs'])}. B.V.: {r['bv']}. {htmllib.escape(r.get('email') or 'geen mail gevonden')}")
    if not old:
        lines.append("Geen duidelijk verouderde sites gevonden.")
    lines += ["", f"De hele lijst staat in het bestand hieronder ({path.name}). Er is niemand gemaild."]
    return "\n".join(lines)


def run(urls: list[str] | None = None) -> tuple[str, "config.Path"]:
    companies = [{"site": u if u.startswith("http") else "http://" + u} for u in urls] if urls else find_companies()
    robots: dict = {}
    rows = []
    for c in companies[:MAX_SITES]:
        rows.append(check_site(c, robots))
        time.sleep(PAUSE)
    rows = rank(rows)
    path = write_csv(rows)
    return summary(rows, path), path
