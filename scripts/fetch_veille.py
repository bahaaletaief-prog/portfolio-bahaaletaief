#!/usr/bin/env python3
"""Lit les flux RSS de veille et écrit veille.json (liste d'articles triés du plus récent au plus ancien)."""
import json, re, sys, hashlib, html, urllib.request
from email.utils import parsedate_to_datetime
from datetime import datetime, timedelta, timezone
import xml.etree.ElementTree as ET

FEEDS = [
    ("CERT-FR · alertes", "https://www.cert.ssi.gouv.fr/alerte/feed/"),
    ("CERT-FR · actualités", "https://www.cert.ssi.gouv.fr/actualite/feed/"),
    ("CNIL", "https://www.cnil.fr/fr/rss.xml"),
    ("LeMagIT", "https://www.lemagit.fr/rss/ContentSyndication.xml"),
    ("IT-Connect", "https://www.it-connect.fr/feed/"),
    ("ZDNet", "https://www.zdnet.fr/feeds/rss/actualites/"),
    ("Le Monde Informatique", "https://www.lemondeinformatique.fr/flux-rss/thematique/securite/rss.xml"),
]
PER_FEED = 6
KEEP = 50
MAX_AGE = timedelta(days=120)   # on ignore les articles plus anciens
# sources généralistes : on ne garde que les articles dont le titre parle de sécurité
GENERAL = ("ZDNet", "IT-Connect", "LeMagIT", "Le Monde Informatique")
# mots entiers (\b) pour éviter les faux positifs, par exemple « nis » au milieu d'un mot
LOCAL = re.compile(r"\b(collectivit|mairie|communes?\b|territori|h[oô]pita|services? publics?|secteur public|administrations? publiques?|pouvoirs publics|minist[eè]re|DGFi?P|ran[çc]ongiciel|ransomware|NIS ?2\b)", re.I)
CYBER = re.compile(r"\b(s[ée]curit|cyber|vuln[ée]rab|failles?\b|attaques?\b|ran[çc]ongiciel|ransomware|phishing|hame[çc]onnage|pirat|fuites? de donn|CVE-|malware|logiciel malveillant|RGPD|NIS ?2\b|ANSSI|CERT-FR|patch tuesday|mises? à jour de sécurité)", re.I)
SKIP = re.compile(r"^ZDNET Morning", re.I)   # revues de presse quotidiennes, hors sujet

def text(s, n):
    s = html.unescape(html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).replace("\xa0", " ")
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"

def parse_date(s):
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "portfolio-veille/1.0 (+RSS)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()

def items_of(raw):
    root = ET.fromstring(raw)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    out = []
    for it in root.iter("item"):
        out.append((it.findtext("title"), it.findtext("link"), it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date"), it.findtext("description")))
    for it in root.findall(".//a:entry", ns):
        link = it.find("a:link", ns)
        out.append((it.findtext("a:title", namespaces=ns), link.get("href") if link is not None else None, it.findtext("a:updated", namespaces=ns) or it.findtext("a:published", namespaces=ns), it.findtext("a:summary", namespaces=ns)))
    return out

now = datetime.now(timezone.utc)
articles, failed = [], []
for source, url in FEEDS:
    try:
        found = []
        for title, link, date, desc in items_of(fetch(url)):
            link = (link or "").strip()
            d = parse_date(date)
            if not title or not link.startswith("https://") or d is None or now - d > MAX_AGE:
                continue
            t, s = text(title, 180), text(desc, 240)
            if SKIP.search(t) or (source in GENERAL and not CYBER.search(t)):
                continue
            found.append({
                "id": hashlib.sha1(link.encode()).hexdigest()[:16],
                "source": source, "title": t, "link": link, "summary": s,
                "date": d.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "local": bool(LOCAL.search(t + " " + s)),
            })
        # les flux ne sont pas toujours dans l'ordre : on garde les plus récents de chaque source
        articles += sorted(found, key=lambda a: a["date"], reverse=True)[:PER_FEED]
    except Exception as e:
        failed.append(f"{source}: {type(e).__name__}")

seen, uniq = set(), []
for a in sorted(articles, key=lambda a: a["date"] or "", reverse=True):
    if a["id"] not in seen:
        seen.add(a["id"]); uniq.append(a)
out = {"updatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "articles": uniq[:KEEP], "failed": failed}
path = sys.argv[1] if len(sys.argv) > 1 else "veille.json"
if not out["articles"]:
    sys.exit("aucun article récupéré : fichier conservé")
try:
    old = json.load(open(path, encoding="utf-8"))
    if [x["id"] for x in old.get("articles", [])] == [x["id"] for x in out["articles"]]:
        print("aucun nouvel article : fichier conservé"); sys.exit(0)
except (OSError, ValueError):
    pass
json.dump(out, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(len(out["articles"]), "articles ;", "échecs :", failed or "aucun")
