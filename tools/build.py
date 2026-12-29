#!/usr/bin/env python3
"""Bouwt de reconstructie van support.fasterforward.nl uit de bronbestanden in /bronnen.

Bronnen (alle lokaal, geen netwerk nodig):
  bronnen/offline-archief/   473 pagina's (tekst + screenshot) met kruimelpad/categorie
  bronnen/volledige-tekst.html  556 pagina's met volledige tekst (JSON in #pagedata)
  bronnen/inventaris.html    801 URL's met titel, samenvatting en Wayback-link
  bronnen/afbeeldingen.html  26 afbeeldingen (via Google Afbeeldingen) met bronpagina

Uitvoer: statische site in de repo-root met dezelfde paden als het origineel
(bijv. kennisbank/matching-adn-posten/index.html), zodat oude links blijven werken.

Gebruik:  python3 tools/build.py
"""
import glob, html, json, os, re, shutil, sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import htmlclean  # noqa: E402
import classify  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "bronnen")
TOOLS = os.path.join(ROOT, "tools")
BASE = "https://support.fasterforward.nl"

MONTHS = {m: i + 1 for i, m in enumerate(
    "januari februari maart april mei juni juli augustus september oktober november december".split())}

# Bovenste categorieën (tegels op de homepage) in de volgorde van het origineel.
TOP = [
    ("Basis", "list"), ("Hypotheken", "home"), ("Verzekeringen", "car"), ("Dossier", "folder"),
    ("Mijn omgeving", "desktop"), ("Communicatie", "comments"), ("E-mail", "envelope"),
    ("Boekhouding", "euro"), ("Facturatie", "file"), ("Koppelingen", "rss"),
]
# Supportkanalen per product (bron: verzekeringhypotheek.blinqx.tech/support via Adviesforum, okt 2026).
PRODUCT_SUPPORT = [
    ("eBlinqx Connect", "support-eblinqx@blinqx.tech", "1, dan 2"),
    ("eBlinqx Hypotheekadvies (Fastlane)", "support-hypotheekadvies@blinqx.tech", "1, dan 1"),
    ("Adviesbox", "support-adviesbox@blinqx.tech", "1, dan 1"),
    ("CRM (Finly)", "support-crm@blinqx.tech", "1, dan 3"),
    ("FinConnect", "support-finconnect@blinqx.tech", "1, dan 3"),
    ("Volmacht", "support-volmacht@blinqx.tech", "1, dan 6"),
]

# Webinar-replays op WebinarGeek die bij een bestaand artikel horen.
EBLINQX_SCHERMEN = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "eblinqx_schermen.json"), encoding="utf-8"))
REPLAYS = {
    "webinar-nieuwe-feature-mytp": "https://fasterforward.webinargeek.com/watch/replay/2652088/faaf06952e67e0ce558425566f97772a/",
}
# Pad waaronder de site draait (voor 404.html). GitHub Pages: /<repo>/; eigen domein: /
SITE_BASE = os.environ.get("SITE_BASE", "/")
WAYBACK_DIR = os.path.join(SRC, "wayback")      # uitvoer van tools/wayback-ophalen.py
# Dubbele artikelen: de oude versie verwijst door naar de nieuwe (oud pad -> nieuw pad)
VERVANGEN = {"kennisbank/handleiding-faster-forward-on-route": "kennisbank/handleiding-eblinqx-on-route"}
WPDB_DIR = os.path.join(SRC, "wpdb-2026-10-21")
# inhoudelijke correcties op artikelen uit de databaseback-up (slug -> [(oude tekst, nieuwe tekst)])
TEKST_CORRECTIES = {
    "two-factor-authentication": [("iedere 60 seconden", "iedere 30 seconden")],  # bevestigd door Blinqx, december 2026
}  # WordPress-databaseback-up (tools/wpdb_export.py)
HANDLEIDING_DATUM = "30 oktober 2026"  # datum waarop de handleidingteksten zijn toegevoegd
LIVE_DIR = os.path.join(SRC, "live-2026-10-20")  # pagina's van de live site, 20 oktober 2026
SKIP_PATH = re.compile(r"^(wp-content|wp-includes|wp-json|wp-admin|feed|comments|author|tag|tags|page|xmlrpc|"
                       r"search|\?|.*?/feed$|.*?/page/\d+$|.*?/amp$|.*?/embed$)")
FEEDS = {"Nieuws": "nieuws", "Tips": "tips", "Release notes": "releasenotes"}
OUTDIRS = ["tags", "tag", "releasenotes-hypotheekadvies", "elearning", "video", "kennisbank", "categorien", "category", "nieuws", "tips", "releasenotes", "zoeken",
           "contact", "trainingen", "assets"]


# ---------------------------------------------------------------- helpers

def esc(s):
    return html.escape(s or "", quote=True)


def norm(u):
    u = u.split("#")[0].split("?")[0].replace("http://", "https://").replace("://www.", "://")
    return u.rstrip("/") + "/"


def path_of(u):
    """Oorspronkelijke URL -> pad in de site ('' voor home)."""
    p = norm(u)[len(BASE):].strip("/")
    return p


def clean_title(t):
    t = html.unescape(t or "").strip()
    t = re.sub(r"\s*[-|–]\s*(Faster Forward Support|Support eBlinqx|Support|Blinqx Support)\s*\|?\s*$", "", t)
    t = re.sub(r"^\s*(Faster Forward Support|Support)\s*\|\s*", "", t)
    return t.strip(" |") or "Pagina"


def parse_date(s):
    m = re.search(r"(\d{1,2})\s+(" + "|".join(MONTHS) + r")\s+(\d{4})", s or "", re.I)
    if not m:
        return None
    try:
        return date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
    except ValueError:
        return None


def fmt_date(d):
    if not d:
        return ""
    return f"{d.day} {list(MONTHS)[d.month - 1]} {d.year}"


FOOTER_MARKERS = ("CONTACTGEGEVENS", "SCHERM DELEN", "Copyright ©", "Was deze informatie nuttig", "Op de hoogte blijven?",
                  "AANMELDEN NIEUWSBRIEVEN", "Gerelateerd:", "Gerelateerde artikelen")
NAV_JUNK = {"HOME", "NIEUWS", "TIPS", "RELEASE NOTES", "TRAININGEN", "CONTACT SUPPORT", "Zoek naar",
            "Zoeken", "Menu", "Home", "Nieuws & Tips", "Release notes", "Trainingen", "Contact support",
            "Supportbeleid", "Opdrachtenbeleid", "Klachtenbeleid", "Wensenbeleid", "Ja", "Nee", "Lees verder"}


def clean_text(raw, title):
    """Ruwe paginatekst -> (lijst van regels/lege regels, geplaatst, bijgewerkt)."""
    t = html.unescape(raw).replace("\xa0", " ").replace("\r", "")
    t = re.sub(r"\[Let op: dit is de nieuwste door de Wayback Machine[^\]]*\]", "", t)
    if re.match(r"\s*(Title:.*?\n---\n)?\s*Niet gearchiveerd:", t, re.S):
        return [], None, None
    if t.startswith("Title:") and "\n---\n" in t[:2000]:
        t = t.split("\n---\n", 1)[1]
    lines = [re.sub(r"[ \t]+", " ", l).strip() for l in t.split("\n")]
    # Begin na de titel als die vroeg in de tekst staat (navigatie/kruimelpad ervoor weg).
    tl = title.lower()
    for i, l in enumerate(lines[:60]):
        if l.lower() == tl:
            lines = lines[i + 1:]
            break
    out = []
    for l in lines:
        if any(l.startswith(m) for m in FOOTER_MARKERS):
            break
        out.append(l)
    posted = updated = None
    body = []
    for l in out:
        m1 = re.match(r"^Geplaatst op (.+?)(?:\s*\(Laatste update:\s*(.+?)\))?$", l)
        m2 = re.match(r"^Laatste update:?\s*(.+)$", l)
        if m1:
            posted = parse_date(m1.group(1)); updated = parse_date(m1.group(2) or "")
            continue
        if m2 and len(l) < 60:
            updated = parse_date(m2.group(1))
            continue
        if l.startswith("Kennisbank >") or l in NAV_JUNK or re.match(r"^\d{3} \d{3} \d{2} \d{2}", l):
            continue
        body.append(l)
    # Lege regels samenvoegen
    res = []
    for l in body:
        if not l and (not res or not res[-1]):
            continue
        res.append(l)
    while res and not res[-1]:
        res.pop()
    while res and not res[0]:
        res.pop(0)
    return res, posted, updated


LINK_RE = re.compile(r"(https?://[^\s<>()]+[^\s<>().,;:!?'\"])|([\w.+-]+@[\w-]+\.[\w.-]*\w)")


def linkify(s):
    out, pos = [], 0
    for m in LINK_RE.finditer(s):
        out.append(esc(s[pos:m.start()]))
        if m.group(1):
            u = m.group(1)
            out.append(f'<a href="{esc(u)}" target="_blank" rel="noopener">{esc(u)}</a>')
        else:
            out.append(f'<a href="mailto:{esc(m.group(2))}">{esc(m.group(2))}</a>')
        pos = m.end()
    out.append(esc(s[pos:]))
    return "".join(out)


def slugify(s):
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:60] or "sectie"


def is_heading(block, nxt):
    if len(block) != 1:
        return False
    l = block[0]
    if len(l) > 70 or l.endswith((".", ",", ":", ";", "?", "!")) and not re.match(r"^(Stap \d+|\d+\.)", l):
        return len(l) <= 70 and l.endswith("?") and nxt is not None
    return nxt is not None and not l.startswith(("•", "-", "–"))


def text_to_html(lines):
    """Regels -> HTML met koppen, alinea's en lijsten. Geeft (html, toc) terug."""
    blocks, cur = [], []
    for l in lines:
        if not l:
            if cur:
                blocks.append(cur); cur = []
        else:
            cur.append(l)
    if cur:
        blocks.append(cur)
    parts, toc, used = [], [], set()
    for i, b in enumerate(blocks):
        nxt = blocks[i + 1] if i + 1 < len(blocks) else None
        if len(b) > 1 and len(b[0]) < 80 and re.match(r"^(\d+\.|Stap \d+)\s", b[0]):
            sid = slugify(b[0])
            while sid in used:
                sid += "-2"
            used.add(sid)
            toc.append((sid, b[0]))
            parts.append(f'<h3 id="{sid}">{esc(b[0])}</h3><p>' + "<br>".join(linkify(l) for l in b[1:]) + "</p>")
        elif is_heading(b, nxt):
            sid = slugify(b[0]); n = 2
            while sid in used:
                sid = f"{slugify(b[0])}-{n}"; n += 1
            used.add(sid)
            toc.append((sid, b[0]))
            parts.append(f'<h2 id="{sid}">{esc(b[0])}</h2>')
        elif len(b) > 1 and all(len(l) < 110 and not l.endswith((".", "?", ":")) for l in b):
            items = "".join(f"<li>{linkify(re.sub(r'^[•\-–]\s*', '', l))}</li>" for l in b)
            parts.append(f"<ul>{items}</ul>")
        elif len(b) > 1 and all(re.match(r"^[•\-–]\s", l) for l in b):
            items = "".join(f"<li>{linkify(l[2:])}</li>" for l in b)
            parts.append(f"<ul>{items}</ul>")
        else:
            parts.append("<p>" + "<br>".join(linkify(l) for l in b) + "</p>")
    # De oorspronkelijke inhoudsopgave staat soms als één aaneengeplakte regel in de tekst: weghalen.
    heads = {t.lower() for _, t in toc}

    def is_toc_list(x):
        items = [html.unescape(re.sub(r"<[^>]+>", "", i)).strip().lower() for i in re.findall(r"<li>(.*?)</li>", x)]
        return len(items) >= 3 and sum(i in heads for i in items) >= 0.6 * len(items)
    if len(toc) >= 3:
        parts = [x for x in parts if not (x.startswith("<ul>") and is_toc_list(x))]
    glued = "".join(t for _, t in toc).replace(" ", "")
    if len(toc) >= 3:
        parts = [x for x in parts if not (x.startswith("<p>") and len(x) > 20
                 and glued.startswith(html.unescape(re.sub(r"<[^>]+>", "", x)).replace(" ", "")))]
    return "\n".join(parts), toc


# ---------------------------------------------------------------- bronnen inlezen

def load_sources():
    pages = {}  # key = genormaliseerde URL

    def get(u):
        k = norm(u)
        if k not in pages:
            pages[k] = {"u": k, "path": path_of(k), "t": None, "texts": [], "crumb": None,
                        "kind": None, "shot": None, "wayback": None, "summary": "", "c": None,
                        "imgs": []}
        return pages[k]

    # 0a. Live site 20 oktober 2026 (nieuwste versie, ruwe HTML)
    lj = os.path.join(LIVE_DIR, "paginas.json")
    if os.path.exists(lj):
        for d in json.load(open(lj, encoding="utf8")):
            f = os.path.join(LIVE_DIR, d["html"])
            if os.path.exists(f):
                p = get(d["u"] if "u" in d else d["url"])
                p["raw"] = htmlclean.extract(open(f, encoding="utf8", errors="replace").read())
                p["rawsrc"] = "live"
                if d.get("categorie") == "Release":
                    p["c"] = "release"
    # 0b. Wayback Machine (ruwe HTML via tools/wayback-ophalen.py), alleen als er geen nieuwere versie is
    for f in sorted(glob.glob(os.path.join(WAYBACK_DIR, "**", "index.html"), recursive=True)):
        rel = os.path.relpath(os.path.dirname(f), WAYBACK_DIR).replace(os.sep, "/")
        rel = "" if rel in (".", "index") else rel
        if rel and SKIP_PATH.match(rel):
            continue
        try:
            doc = open(f, encoding="utf8", errors="replace").read()
        except OSError:
            continue
        if "<html" not in doc[:3000].lower() or "<title" not in doc.lower():
            continue  # geen (volledige) HTML-pagina, bijvoorbeeld een omleiding of foutmelding van het archief
        p = get(BASE + "/" + rel + ("/" if rel else ""))
        if p.get("raw"):
            continue
        p["raw"] = htmlclean.extract(doc)
        p["rawsrc"] = "wayback"
        if rel.startswith("kennisbank/"):
            p["c"] = p["c"] or "kennisbank"

    # 0c. WordPress-databaseback-up van 21 oktober 2026 (tools/wpdb_export.py): de nieuwste versie van elke
    #     gepubliceerde pagina; gaat voor de live-extract en het Internet Archive.
    dj = os.path.join(WPDB_DIR, "paginas.json")
    if os.path.exists(dj):
        for d in json.load(open(dj, encoding="utf8")):
            if not d["html"].strip():
                continue
            p = get(BASE + "/" + d["pad"] + "/")
            for oud_, nieuw_ in TEKST_CORRECTIES.get(d["pad"].strip("/").split("/")[-1], []):
                d["html"] = d["html"].replace(oud_, nieuw_)
            doc = (f'<html><head><title>{html.escape(d["titel"])}</title></head><body><div id="content">'
                   f'<h1>{html.escape(d["titel"])}</h1><div class="hkb-article__content">{d["html"]}</div>'
                   f'<div class="clear"></div></div></body></html>')
            raw = htmlclean.extract(doc)
            raw["title"] = d["titel"]
            if d["type"] == "post":
                raw["posted"] = d["geplaatst"] + (f' (Laatste update: {d["gewijzigd"]})' if d["gewijzigd"] != d["geplaatst"] else "")
            else:
                raw["posted"], raw["updated"] = "", "Laatste update: " + d["gewijzigd"]
            if d.get("afbeelding"):
                raw["ogimg"] = d["afbeelding"]
            p["raw"], p["rawsrc"] = raw, "wpdb"
            p["t"] = p["t"] or d["titel"]
            p["kind"] = p["kind"] or "Artikel"
            p["dbtitel"] = d["titel"]
            if d["type"] == "ht_kb":
                p["c"] = p["c"] or "kennisbank"
                if d["crumbs"]:
                    p["dbcrumb"] = d["crumbs"]
            elif d["categorie"]:
                p["c"] = p["c"] or d["categorie"]
            if d["uittreksel"]:
                p["summary"] = p["summary"] or d["uittreksel"]

    # 1. Offline-archief (zip): kruimelpad, type, screenshot, tekst
    for f in sorted(glob.glob(os.path.join(SRC, "offline-archief/pages/*.html"))):
        s = open(f, encoding="utf8").read()
        u = re.search(r'Oorspronkelijke URL: <a href="([^"]+)"', s).group(1)
        p = get(u)
        p["t"] = clean_title(re.search(r"<h1>(.*?)</h1>", s, re.S).group(1))
        b = re.search(r'class="badge">([^<]*)', s)
        p["kind"] = b.group(1) if b else "Artikel"
        c = re.search(r"› ([^<]*)</div>", s)
        p["crumb"] = [x.strip() for x in html.unescape(c.group(1)).split("›")] if c else None
        w = re.search(r'Wayback-capture: <a href="([^"]+)"', s)
        if w:
            p["wayback"] = w.group(1)
        sh = re.search(r'class="shot" src="\.\./shots/([^"]+)"', s)
        if sh:
            p["shot"] = sh.group(1)
        tx = re.search(r'<div class="textbox">(.*?)</div>', s, re.S)
        if tx:
            p["texts"].append(("zip", tx.group(1)))

    for p in pages.values():
        if p.get("raw") and not p["t"]:
            p["t"] = clean_title(p["raw"]["title"])

    # 2. Volledige tekst (JSON)
    s = open(os.path.join(SRC, "volledige-tekst.html"), encoding="utf8").read()
    for d in json.loads(re.search(r'id="pagedata">(.*?)</script>', s, re.S).group(1)):
        p = get(d["u"])
        p["t"] = p["t"] or clean_title(d["t"])
        p["c"] = d["c"]
        p["texts"].append(("json", html.escape(d["x"])))

    # 3. Inventaris: Wayback-link + samenvatting; pagina's zonder tekst als 'stub'
    s = open(os.path.join(SRC, "inventaris.html"), encoding="utf8").read()
    inv = json.loads(re.search(r"const DATA = (\[.*?\]);\n", s, re.S).group(1))
    for d in inv:
        k = norm(d["u"])
        if k in pages:
            pages[k]["wayback"] = pages[k]["wayback"] or d["a"]
            pages[k]["summary"] = d["s"]
            for im in d.get("im", []):
                pages[k]["imgs"].append({"src": im.get("s"), "w": im.get("w"), "alt": im.get("a", "")})
        elif d["c"] in ("artikel", "webinar", "training") and "niet gearchiveerd" not in d["s"]:
            p = get(d["u"]); p["t"] = clean_title(d["t"]); p["wayback"] = d["a"]
            p["summary"] = d["s"]; p["stub"] = True
            p["c"] = "nieuws" if d["c"] in ("webinar", "training") else "kennisbank"

    # 4. Afbeeldingen via Google
    s = open(os.path.join(SRC, "afbeeldingen.html"), encoding="utf8").read()
    for img, page in re.findall(r'\{img:"([^"]+)", page:"([^"]+)"', s):
        k = norm(page)
        if k in pages:
            if not any(im["src"] == img for im in pages[k]["imgs"]):
                pages[k]["imgs"].append({"src": img, "w": None, "alt": ""})
    # Afbeeldingen die op veel pagina's staan zijn sjabloon (logo's, iconen): niet tonen.
    freq = {}
    for p in pages.values():
        for im in {im["src"] for im in p["imgs"]}:
            freq[im] = freq.get(im, 0) + 1
    for p in pages.values():
        seen = set()
        p["imgs"] = [im for im in p["imgs"] if freq[im["src"]] <= 3 and not (im["src"] in seen or seen.add(im["src"]))
                     and re.search(r"\.(png|jpe?g|gif|webp)$", im["src"], re.I)]
    # De databaseback-up is leidend voor titel en categorie (de oudere bronnen hierboven overschrijven die anders).
    for p in pages.values():
        if p.get("dbtitel"):
            p["t"] = clean_title(p["dbtitel"])
        if p.get("dbcrumb"):
            p["crumb"] = p["dbcrumb"]
    # 5. Nieuwe en aangevulde kennisbankartikelen (klantgerichte delen uit de supporthandleidingen, bronnen/handleidingen/)
    for f in sorted(glob.glob(os.path.join(SRC, "handleidingen", "*.json"))):
        d = json.load(open(f, encoding="utf8"))
        if d.get("type") == "nieuw":
            p = get(BASE + "/kennisbank/" + d["slug"] + "/")
            if p.get("raw"):
                continue  # bestaat al: originele tekst gaat voor
            p["t"], p["kind"], p["c"] = d["titel"], "Artikel", "kennisbank"
            p["crumb"] = [c.strip() for c in d["categorie"].split(">")]
            p["summary"] = d.get("samenvatting", "")
            p["raw"] = {"title": d["titel"], "html": d["html"], "posted": "", "updated": d.get("datum", HANDLEIDING_DATUM),
                        "hero": None, "ogimg": None, "crumbs": []}
            p["rawsrc"] = "handleiding"
        elif d.get("type") == "vervanging":  # bestaand artikel krijgt een nieuwe, volledige tekst (zelfde adres)
            p = pages.get(norm(BASE + "/kennisbank/" + d["doel"] + "/"))
            if p and p.get("raw"):
                p["raw"]["html"] = d["html"]
                p["raw"]["title"] = p["t"] = d["titel"]
                p["raw"]["updated"] = fmt_date(date.fromisoformat(d["datum"])) if d.get("datum") else HANDLEIDING_DATUM
                p["summary"] = d.get("samenvatting", p.get("summary", ""))
        elif d.get("type") == "aanvulling":
            p = pages.get(norm(BASE + "/kennisbank/" + d["doel"] + "/"))
            if p and p.get("raw"):
                p["raw"]["html"] += f'<h2>{html.escape(d["titel"])}</h2>' + d["html"]
                p["raw"]["updated"] = HANDLEIDING_DATUM
    return pages


# ---------------------------------------------------------------- structuur bepalen

def build_structure(pages):
    cats = {name: {"name": name, "icon": icon, "subs": {}, "page": None, "loose": []} for name, icon in TOP}
    cats["Overig"] = {"name": "Overig", "icon": None, "subs": {}, "page": None, "loose": []}
    feeds = {k: [] for k in FEEDS}
    excerpts = {}

    for p in pages.values():
        p["body"], p["posted"], p["updated"], p["toc"] = "", None, None, []
        best = None
        for src, raw in p["texts"]:
            lines, posted, updated = clean_text(raw, p["t"])
            p["posted"] = p["posted"] or posted
            p["updated"] = p["updated"] or updated
            n = sum(len(l) for l in lines)
            # De zip bevat de recentste (eBlinqx-)versie; alleen de oudere JSON-tekst nemen als de zip-tekst veel korter is.
            score = n * (2.5 if src == "zip" else 1)
            if not best or score > best[0]:
                best = (score, lines)
        p["lines"] = best[1] if best else []
        raw = p.get("raw")
        if raw and len(raw["html"]) > 150:
            txt = html.unescape(re.sub(r"<[^>]+>", "\n", re.sub(r"</(p|h\d|li|tr|figcaption)>", "\n\n", raw["html"])))
            lines = [re.sub(r"\s+", " ", l).strip() for l in txt.split("\n")]
            p["lines"] = [l for i, l in enumerate(lines) if l or (i and lines[i - 1])]
            p["rawhtml"] = raw["html"]
            m = re.match(r"(?:Geplaatst op )?(.+?)(?:\s*\(Laatste update:\s*(.+?)\))?$", raw["posted"] or "")
            if m and raw["posted"]:
                p["posted"] = parse_date(m.group(1)) or p["posted"]
                p["updated"] = parse_date(m.group(2) or "") or p["updated"]
            if raw.get("updated"):
                p["updated"] = parse_date(raw["updated"]) or p["updated"]
            if not p["crumb"] and raw["crumbs"]:
                cr = [c for c in raw["crumbs"] if c.lower() not in ("home", "kennisbank", "support")]
                if cr and cr[-1].lower() == (p["t"] or "").lower():
                    cr = cr[:-1]
                if cr:
                    p["crumb"] = cr[:2]
            p.pop("stub", None)

    # Uittreksels uit (sub)categoriepagina's: 'Titel\nOmschrijving'
    for p in pages.values():
        if p["kind"] in ("Subcategoriepagina", "Categoriepagina"):
            for _, raw in p["texts"]:
                ls = [l.strip() for l in html.unescape(raw).split("\n")]
                for i, l in enumerate(ls[:-1]):
                    if l and ls[i + 1] and len(ls[i + 1]) > 40 and len(l) < 120:
                        excerpts.setdefault(l.lower(), ls[i + 1])

    title_to_crumb = {}
    for p in pages.values():
        cr = p["crumb"]
        if p["kind"] == "Artikel" and cr:
            title_to_crumb.setdefault(p["t"].lower(), cr)

    # Titels uit subcategoriepagina's koppelen aan subcategorie (voor JSON-only pagina's)
    for p in pages.values():
        if p["kind"] == "Subcategoriepagina" and p["crumb"] and len(p["crumb"]) == 2:
            for _, raw in p["texts"]:
                for l in html.unescape(raw).split("\n"):
                    title_to_crumb.setdefault(l.strip().lower(), p["crumb"])

    for p in pages.values():
        if p["path"] == "":
            p["skip"] = True
            continue
        if p["path"] in VERVANGEN:
            p["skip"] = True  # oude dubbele versie: wordt een doorverwijzing (render_redirects)
            continue
        if p["path"] in ("kennisbank", "video", "zoeken", "categorien", "category"):
            p["skip"] = True  # overzichtspagina's maken we zelf
            continue
        if "/page/" in p["u"] or p["path"].startswith(("tag/", "tags/")) or re.search(r"/(embed|feed|amp)$", p["path"]):
            p["skip"] = True
            continue
        p["excerpt"] = excerpts.get(p["t"].lower()) or (p["summary"] if p.get("stub") else "") or first_sentence(p["lines"])
        cr = p["crumb"]
        if p["kind"] == "Categoriepagina":
            name = cr[0] if cr else p["t"]
            if name in cats and name != "Overig":
                cats[name]["page"] = p; p["role"] = "cat"; p["cat"] = name
            elif name in FEEDS or p["t"] in FEEDS:
                p["role"] = "feed"; p["feed"] = name if name in FEEDS else p["t"]
            else:
                p["role"] = "article"; p["crumb"] = ["Overig"]
            continue
        if p["kind"] == "Subcategoriepagina":
            if cr and len(cr) >= 2 and cr[0] in cats:
                sub = cats[cr[0]]["subs"].setdefault(cr[1], {"name": cr[1], "page": None, "items": []})
                sub["page"] = p; p["role"] = "sub"; p["cat"] = cr[0]; p["sub"] = cr[1]
            elif cr and cr[0] in cats:
                p["role"] = "sub"; p["cat"] = cr[0]; p["sub"] = p["t"]
                sub = cats[cr[0]]["subs"].setdefault(p["t"], {"name": p["t"], "page": None, "items": []})
                sub["page"] = p
            else:
                p["skip"] = True
            continue
        if p["path"].startswith(("categorien/", "category/")):
            p["skip"] = True  # categorie-URL zonder plek in de structuur (oude Elements-indeling)
            continue
        p["role"] = "article"
        if not cr:
            cr = title_to_crumb.get(p["t"].lower())
        if not cr and p["c"] == "release":
            cr = ["Release notes"]
        if not cr:
            if p["c"] == "beleid" or p["path"] in ("contact", "trainingen", "aanspreekvorm"):
                cr = ["Overig"]
            elif p["c"] == "nieuws":
                tl = p["t"].lower()
                if re.search(r"release|update|features|verbeter|optimalisat|aanpassingen|nieuw in", tl):
                    cr = ["Release notes"]
                elif re.search(r"\btips?\b", tl):
                    cr = ["Tips"]
                else:
                    cr = ["Nieuws"]
            else:
                cr = ["Overig", "Overige kennisbankartikelen"]
        p["crumb"] = cr
        top = cr[0]
        if top in FEEDS:
            feeds[top].append(p)
        elif top in cats:
            if len(cr) >= 2:
                for subname in cr[1].split(" / "):
                    sub = cats[top]["subs"].setdefault(subname.strip(), {"name": subname.strip(), "page": None, "items": []})
                    sub["items"].append(p)
            else:
                cats[top]["loose"].append(p)
        else:
            cats["Overig"]["loose"].append(p)

    # Kennisbankartikelen zonder categorie (niet in de gearchiveerde overzichten) alsnog indelen:
    # eerst duidelijke titelregels, daarna op inhoudelijke overeenkomst (tools/classify.py).
    ov = cats["Overig"]["subs"].get("Overige kennisbankartikelen")
    if ov and ov["items"]:
        subs = {(c, sn): sub["items"] for c, cat in cats.items() if c != "Overig" for sn, sub in cat["subs"].items()}
        auto = classify.indelen(subs, ov["items"], drempel=0.15)
        blijft = []
        for p in ov["items"]:
            doel = classify.regel(p["t"])
            if not doel or doel not in subs:
                doel = auto.get(id(p), (None,))[0]
            if doel:
                p["crumb"] = list(doel)
                cats[doel[0]]["subs"][doel[1]]["items"].append(p)
            else:
                blijft.append(p)
        ov["items"] = blijft

    # Productnaam in de kennisbank: 'Elements' heet nu eBlinqx (nieuws en releasenotes blijven ongemoeid: dat is geschiedenis).
    for c, cat in cats.items():
        for sub in list(cat["subs"].values()) + [{"items": cat["loose"]}]:
            for p in sub["items"]:
                p["t"] = elements_tekst(p["t"])
                p["lines"] = [elements_tekst(l) for l in p["lines"]]
                if p.get("excerpt"):
                    p["excerpt"] = elements_tekst(p["excerpt"])
                p["summary"] = elements_tekst(p.get("summary") or "")
                for im in p["imgs"]:
                    im["alt"] = elements_tekst(im.get("alt") or "")
                if p.get("rawhtml"):
                    parts = re.split(r"(<[^>]+>)", p["rawhtml"])
                    p["rawhtml"] = "".join(x if i % 2 else elements_tekst(x) for i, x in enumerate(parts))

    # Volgorde van subcategorieën en artikelen zoals op de oorspronkelijke site.
    idx = open(os.path.join(SRC, "offline-archief/index.html"), encoding="utf8").read()
    order, cur = {}, None
    for m in re.finditer(r"<h2>([^<]*?)\s*<span|<h3>([^<]*)</h3>", idx):
        if m.group(1):
            cur = html.unescape(m.group(1)).strip(); order[cur] = []
        elif cur:
            order[cur] += [x.strip() for x in html.unescape(m.group(2)).split(" / ")]
    for name, c in cats.items():
        o = order.get(name, [])
        c["subs"] = dict(sorted(c["subs"].items(), key=lambda kv: o.index(kv[0]) if kv[0] in o else 999))
        for sub in c["subs"].values():
            lines = []
            if sub["page"]:
                for _, raw in sub["page"]["texts"]:
                    lines += [l.strip().lower() for l in html.unescape(raw).split("\n")]
            pos = {l: i for i, l in reversed(list(enumerate(lines)))}
            sub["items"].sort(key=lambda x: (pos.get(x["t"].lower(), 10**6), x["t"].lower()))
    # Uitgelichte afbeelding per bericht (zoals in de nieuwsoverzichten van de oorspronkelijke site).
    for f in feeds.values():
        for p in f:
            raw = p.get("raw") or {}
            m = re.search(r'src="IMG:([^"]+)"', p.get("rawhtml") or "")
            p["thumb"] = raw.get("ogimg") or (m.group(1) if m else None) or (p["imgs"][0]["src"] if p["imgs"] else None)
    for f in feeds.values():
        f.sort(key=lambda p: (p["posted"] or p["updated"] or wb_date(p) or date(1900, 1, 1)), reverse=True)
    return cats, feeds


def elements_tekst(t):
    """Oude productnamen in de kennisbank -> eBlinqx Connect; Faster Forward als bedrijf -> Blinqx."""
    t = re.sub(r"\b(?:Faster Forward|FFWD) Elements\b", "eBlinqx Connect", t)
    t = re.sub(r"\bFaster Forward On Route\b", "eBlinqx Connect On Route", t)
    t = re.sub(r"(?<!eBlinqx Connect )\bElements\b", "eBlinqx Connect", t)
    t = re.sub(r"\bFaster Forward\b(?! (?:Support|support))", "Blinqx", t)
    return t


def wb_date(p):
    m = re.search(r"/web/(\d{4})(\d{2})(\d{2})", p.get("wayback") or "")
    return date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def first_sentence(lines):
    for l in lines:
        if len(l) > 60:
            return (l[:220] + "…") if len(l) > 220 else l
    return ""


def img_local(u):
    p = re.sub(r"^https?://[^/]+/", "", u.split("?")[0])
    return p if p.startswith("wp-content/") else None


def wayback_img(u):
    return "https://web.archive.org/web/2026im_/" + u


# ---------------------------------------------------------------- layout

ICONS = open(os.path.join(TOOLS, "icons.svg"), encoding="utf8").read()


class Page:
    def __init__(self, path):
        self.path = path  # '' of 'kennisbank/x'
        self.depth = 0 if path == "" else path.count("/") + 1

    def rel(self, target):
        """Link naar een sitepad ('' = home) of bestand."""
        pre = "../" * self.depth
        if re.search(r"\.[a-z0-9]{2,5}$", target.rsplit("/", 1)[-1], re.I):
            return pre + target
        return pre + (target + "/" if target else "") + "index.html"


NAV = [("Home", ""), ("Nieuws", "nieuws"), ("Tips", "tips"), ("E-learning", "elearning"),
       ("Releasenotes", "releasenotes"),
       ("Trainingen", "trainingen"), ("Contact support", "contact"),
       ("eBlinqx website", "https://verzekeringhypotheek.blinqx.tech/"),
       ("Overig support", "https://verzekeringhypotheek.blinqx.tech/support"),
       ("Overig contact", "https://verzekeringhypotheek.blinqx.tech/contact")]


# Openbaar adres van de site (voor de deelknoppen als JavaScript uit staat; met JavaScript wordt het echte adres gebruikt).
SITE_URL = os.environ.get("SITE_URL", "https://support-eblinqx-connect.nl/")


def share_block(pg, title, description):
    from urllib.parse import quote
    url = page_url(pg)
    t = title or "Alles over Blinqx Verzekering & Hypotheek - Support"
    d = re.sub(r"\s+", " ", description or "").strip()
    if len(d) > 200:
        d = d[:200].rsplit(" ", 1)[0] + "…"
    msg = f"Hoi, dit is misschien handig voor je: {t}" + (f" – {d}" if d else "")
    mail = f"mailto:?subject={quote(t + ' – Blinqx Support')}&body={quote(msg + chr(10) + chr(10) + url)}"
    wa = f"https://wa.me/?text={quote(msg + ' ' + url)}"
    return (f'<section class="share" aria-label="Deel deze pagina"><div class="wrap">'
            f'<span class="share-l">Deel dit met een collega:</span>'
            f'<a class="share-b mail" href="{esc(mail)}" data-msg="{esc(msg)}" data-t="{esc(t)}"><svg class="ic"><use href="#i-mail-o"/></svg>E-mail</a>'
            f'<a class="share-b wa" href="{esc(wa)}" target="_blank" rel="noopener" data-msg="{esc(msg)}"><svg class="ic"><use href="#i-wa"/></svg>WhatsApp</a>'
            f'</div></section>'
            '<script>(function(){var u=location.href.split("#")[0].replace(/index\\.html(?=$|\\?)/,"");'
            'document.querySelectorAll(".share-b").forEach(function(a){var m=a.dataset.msg;'
            'a.href=a.classList.contains("wa")?"https://wa.me/?text="+encodeURIComponent(m+" "+u)'
            ':"mailto:?subject="+encodeURIComponent(a.dataset.t+" – Blinqx Support")+"&body="+encodeURIComponent(m+"\\n\\n"+u);});})();</script>')


SITE_DESC = ("Support voor eBlinqx (Faster Forward / Elements): kennisbank, releasenotes, e-learning en video's "
             "van Blinqx Verzekering & Hypotheek.")


def page_url(pg):
    return SITE_URL + (pg.path + "/" if pg.path and not pg.path.endswith(".html") else "")


def head_meta(pg, title, description):
    """Beschrijving, canonical en Open Graph-tags (voorbeeldkaart bij delen via WhatsApp, Teams, mail)."""
    d = re.sub(r"\s+", " ", description or "").strip() or SITE_DESC
    if len(d) > 290:
        d = d[:290].rsplit(" ", 1)[0] + "…"
    t = title or "Alles over Blinqx Verzekering & Hypotheek - Support"
    u = page_url(pg)
    img = SITE_URL + "assets/og-blinqx-vh.png"
    return "\n".join([
        f'<meta name="description" content="{esc(d)}">',
        f'<link rel="canonical" href="{esc(u)}">',
        '<meta property="og:site_name" content="Blinqx Verzekering &amp; Hypotheek - Support">',
        '<meta property="og:locale" content="nl_NL">',
        f'<meta property="og:type" content="{"website" if not pg.path else "article"}">',
        f'<meta property="og:title" content="{esc(t)}">',
        f'<meta property="og:description" content="{esc(d)}">',
        f'<meta property="og:url" content="{esc(u)}">',
        f'<meta property="og:image" content="{img}">',
        f'<meta property="og:image:secure_url" content="{img}">',
        '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">',
        '<meta property="og:image:type" content="image/png">',
        '<meta property="og:image:alt" content="Blinqx Verzekering &amp; Hypotheek – Alles over Blinqx Verzekering &amp; Hypotheek - Support">',
        f'<meta name="twitter:image" content="{img}">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{esc(t)}">',
        f'<meta name="twitter:description" content="{esc(d)}">',
        f'<meta itemprop="image" content="{img}">',
    ])


_VERSIES = {}


def asset_versie(naam):
    """Korte hash van een bestand in tools/, zodat browsers na een wijziging direct de nieuwe versie laden."""
    if naam not in _VERSIES:
        import hashlib
        f = os.path.join(TOOLS, "assets", naam) if os.path.exists(os.path.join(TOOLS, "assets", naam)) else os.path.join(TOOLS, naam)
        _VERSIES[naam] = hashlib.md5(open(f, "rb").read()).hexdigest()[:8]
    return _VERSIES[naam]


OOK = [("wt", "websitetools", "Websitetools: rekentools voor je website"),
       ("mhz", "mijnhuiszaken", "MijnHuiszaken: het actuele woningaanbod voor jouw klanten"),
       ("coach", "adviescoach", "AdviesCoach: begeleid hypotheekadvies"),
       ("pv", "procesversneller", "Procesversneller: hypotheekdossiers compleet met brondata")]


def ook_interessant(pg, zelf):
    """Regel 'Ook interessant' onder een wisselblok: de drie andere thema's (pg=None: met {R} voor wistje.js)."""
    rel = (lambda u: pg.rel(u)) if pg else (lambda u: "{R}" + u + "/index.html")
    return '<p class="home-wt-ook">Ook interessant: ' + " · ".join(
        f'<a href="{rel(u)}">{esc(n)}</a>' for k, u, n in OOK if k != zelf) + "</p>"


def wistje(pg):
    """Blok 'Wist je dat:' boven de footer op elke pagina behalve de homepage: wisselt bij elk bezoek tussen Websitetools,
    MijnHuiszaken, AdviesCoach en de Procesversneller (inhoud in assets/wistje.js; zonder JavaScript drie gewone links)."""
    if not pg.path:
        return ""
    r = "../" * pg.depth
    zelf = pg.path.split("/")[0]
    links = " · ".join(f'<a href="{pg.rel(u)}">{n}</a>' for u, n in (("websitetools", "Websitetools: meer leads uit je eigen website"),
                       ("mijnhuiszaken", "MijnHuiszaken: het actuele woningaanbod voor jouw klanten"),
                       ("adviescoach", "AdviesCoach: een coach die met je meekijkt en meedenkt"),
                       ("procesversneller", "Besparen met brondata: de Procesversneller")) if u != zelf)
    return (f'<aside class="wistje" aria-labelledby="wistje-h" data-root="{r}" data-zelf="{esc(zelf)}"><div class="wrap">'
            f'<h2 id="wistje-h">Wist je dat:</h2><div class="wistje-in"><p>{links}</p></div></div></aside>'
            f'<script src="{r}assets/wistje.js?v={WISTJE_V}" defer></script>')


def wistje_js():
    """Schrijft assets/wistje.js met de drie blokken (zelfde inhoud als het wisselblok op de homepage)."""
    kaart = lambda lijst: "".join(f'<div class="wtwhy"><h3>{esc(t)}</h3><p>{esc(x)}</p></div>' for t, x in lijst)
    blokken = {
        "wt": ('<h3 class="wistje-t">Websitetools: meer leads uit je eigen website</h3>'
               "<p>Een hypotheek begint online. Met 22 rekentools op de website van je kantoor berekenen bezoekers zelf hun maximale hypotheek, maandlasten of de actuele rentes, en ben jij het kantoor dat ze als eerste verder helpt.</p>"
               f'<div class="wtwhys">{kaart(WT_KORT)}</div>'
               '<p class="home-wt-cta btn-row"><a class="btn-out cta" href="{R}websitetools/index.html">Bekijk de rekentools en lees meer »</a> '
               '<a class="btn-out" href="{R}websitetools/index.html#video">▶ Bekijk de video</a></p>'
               '<p class="home-wt-note">De uitkomsten van de rekentools zijn indicatief en geen advies.</p>', "websitetools"),
        "mhz": ('<h3 class="wistje-t">MijnHuiszaken: blijf in beeld vanaf de eerste zoekopdracht – het actuele woningaanbod voor jouw klanten</h3>'
                "<p>Meer dan de helft van de mensen die je website bezoeken, oriënteert zich al op de woningmarkt. Met MijnHuiszaken (Mijn Huiszaken) geef je ze realtime woningaanbod in een eigen omgeving met jouw naam, en bouw je een voorsprong op ten opzichte van andere hypotheekadviseurs.</p>"
                f'<div class="wtwhys">{kaart(MHZ_KORT)}</div>'
                '<p class="home-wt-cta btn-row"><a class="btn-out cta" href="{R}mijnhuiszaken/index.html">Bekijk MijnHuiszaken en lees meer »</a> '
                '<a class="btn-out" href="{R}mijnhuiszaken/index.html#video">▶ Bekijk de video</a></p>', "mijnhuiszaken"),
        "coach": ('<p class="badge-gratis">Tot 1-2-2027 gratis proberen</p><h3 class="wistje-t">AdviesCoach: een coach die met je meekijkt en meedenkt</h3>'
                  "<p>Meer overzicht, meer controle, minder uitzoek- en herstelwerk. AdviesCoach werkt automatisch mee in je dossier in eBlinqx Hypotheekadvies: het signaleert tijdens het gesprek mogelijke fouten, jij oordeelt, en aan het eind ligt de adviessamenvatting al klaar.</p>"
                  f'<div class="wtwhys">{kaart(COACH_KORT)}</div>'
                  '<p class="home-wt-cta btn-row"><a class="btn-out cta" href="{R}adviescoach/index.html">Bekijk AdviesCoach en lees meer »</a></p>'
                  '<p class="home-wt-note">Jij blijft eigenaar van het advies.</p>', "adviescoach"),
        "pv": ('<p class="badge-gratis">Besparen met brondata</p><h3 class="wistje-t">Start met besparen met de Procesversneller</h3>'
               '<p><strong>Hypotheekdossiers compleet met brondata, zonder handmatig werk.</strong></p>'
               "<p>Klanten leveren hun brongegevens digitaal aan via de Blinqx Ockto Proces\u00adversneller; jij laadt ze met een paar klikken in eBlinqx. "
               "Eén brondataleverancier, volledig geïntegreerd in je software.</p>"
               '<p class="home-wt-cta btn-row"><a class="btn-out cta" href="https://verzekeringhypotheek.blinqx.tech/oplossingen/procesversneller" target="_blank" rel="noopener">Bepaal snel jouw besparing »</a> '
               '<a class="btn-out" href="{R}procesversneller/index.html">Meer over de Procesversneller</a></p>', "procesversneller"),
    }
    blokken = {k: (h + ook_interessant(None, k), p) for k, (h, p) in blokken.items()}
    js = ("/* Blok 'Wist je dat:' boven de footer (gegenereerd door tools/build.py). Wisselt bij elk bezoek, samen met de homepage. */\n"
          "(function () {\n  var B = " + json.dumps({k: {"h": h, "p": p} for k, (h, p) in blokken.items()}, ensure_ascii=False) + ";\n"
          """  var el = document.querySelector("aside.wistje"); if (!el) return;
  var R = el.getAttribute("data-root") || "", zelf = el.getAttribute("data-zelf");
  var volg = ["wt", "mhz", "coach", "pv"].filter(function (k) { return B[k].p !== zelf; }), laatst = null, keus;
  try { laatst = localStorage.getItem("homeblok-laatst"); } catch (e) {}
  var kans = volg.filter(function (k) { return k !== laatst; });
  keus = kans[Math.floor(Math.random() * kans.length)];
  try { localStorage.setItem("homeblok-laatst", keus); } catch (e) {}
  el.querySelector(".wistje-in").innerHTML = B[keus].h.split("{R}").join(R);
})();
""")
    open(os.path.join(ROOT, "assets", "wistje.js"), "w", encoding="utf8").write(js)


WISTJE_V = "4"


def layout(pg, title, body, active=None, description=""):
    nav = "".join(
        (f'<li class="ext"><a href="{t}" target="_blank" rel="noopener">{esc(n)}</a></li>'
         if t.startswith("http") else
         f'<li><a href="{pg.rel(t)}"{" aria-current=\"page\"" if active == t else ""}>{esc(n)}</a></li>')
        for n, t in NAV)
    return f"""<!doctype html>
<html lang="nl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}{" - " if title else ""}Blinqx Support</title>
{head_meta(pg, title, description)}
<link rel="stylesheet" href="{pg.rel('assets/site.css')}?v={asset_versie('site.css')}">
<link rel="icon" href="{pg.rel('assets/favicon.png')}">
</head>
<body>
<a class="skip" href="#inhoud">Naar de inhoud</a>
{ICONS}
<div class="topbar">
  <div class="wrap">
    <span class="item"><svg class="ic"><use href="#i-phone"/></svg><a class="tel" href="tel:+31850180069">085 018 00 69</a></span>
    <span class="sep" aria-hidden="true"></span>
    <span class="item"><svg class="ic"><use href="#i-mail-o"/></svg><a class="mail" href="mailto:support-eblinqx@blinqx.tech">support-eblinqx@blinqx.tech</a></span>
    <a class="li" href="https://www.linkedin.com/company/blinqx/" target="_blank" rel="noopener" aria-label="Blinqx op LinkedIn">in</a>
  </div>
</div>
<header class="site">
  <div class="wrap">
    <div class="head-row">
      <a class="brand" href="{pg.rel('')}" aria-label="Blinqx support — home">
        <img src="{pg.rel('assets/logo-mark.png')}" alt="Blinqx" width="470" height="119">
        <span>Alles over Verzekering &amp; Hypotheek</span>
      </a>
      <nav class="main" aria-label="Hoofdmenu"><ul>{nav}</ul></nav>
    </div>
    <div class="search-row">
      <form class="search" action="{pg.rel('zoeken')}" method="get" role="search">
        <label class="field">
          <svg class="ic"><use href="#i-search"/></svg>
          <input type="search" name="q" placeholder="Zoek hier op onderwerp" aria-label="Zoek op onderwerp">
        </label>
        <button type="submit">Zoeken</button>
      </form>
      <div class="status">Mogelijke incidenten en de systeemstatus vind je op onze <a href="{pg.rel('status')}">statuspagina</a>.</div>
    </div>
  </div>
</header>
<div id="inhoud" tabindex="-1"></div>
{body}
{wistje(pg)}
{share_block(pg, title, description)}
<footer>
  <div class="wrap">
    <div class="voet-merk"><a href="https://verzekeringhypotheek.blinqx.tech/" target="_blank" rel="noopener"><img src="{pg.rel('assets/logo-blinqx-vh-wit.webp')}" alt="Blinqx Verzekering &amp; Hypotheek" width="180" height="31" loading="lazy"></a>
    <span>Copyright © {date.today().year} Blinqx Verzekering &amp; Hypotheek</span></div>
    <nav aria-label="Beleid">
      <a href="{pg.rel('supportbeleid')}">Supportbeleid</a>
      <a href="{pg.rel('opdrachtenbeleid')}">Opdrachtenbeleid</a>
      <a href="{pg.rel('klachtenbeleid')}">Klachtenbeleid</a>
      <a href="{pg.rel('wensenbeleid')}">Wensenbeleid</a>
      <a href="{pg.rel('video')}">Video's</a>
      <a href="{pg.rel('downloads')}">Downloads</a>
      <a href="{pg.rel('nieuwsbrief')}">Nieuwsbrief</a>
      <a href="{pg.rel('privacy')}">Privacy</a>
      <a href="{pg.rel('demo-kantoor')}">Demo-kantoor</a>
      <a href="{pg.rel('sites')}">Handige websites</a>
      <a href="{pg.rel('historie')}">Historie</a>
      <a href="{pg.rel('waar-kan-ik-terecht')}">Waar kan ik terecht?</a>
      <a href="{pg.rel('kennisbanken')}">Kennisbanken</a>
      <a href="{pg.rel('brochures')}">Brochures</a>
      <a href="https://verzekeringhypotheek.blinqx.tech/algemene-leveringsvoorwaarden-en-verwerkersovereenkomsten" target="_blank" rel="noopener">Leveringsvoorwaarden &amp; verwerkers</a>
      <a href="https://verzekeringhypotheek.blinqx.tech/" target="_blank" rel="noopener">eBlinqx website</a>
    </nav>
  </div>
</footer>
<script src="{pg.rel('assets/site.js')}?v={asset_versie('site.js')}" defer></script>
</body>
</html>
"""


def crumbs(pg, items):
    """items: lijst (label, pad of None)."""
    parts = []
    for i, (label, target) in enumerate(items):
        if target is not None and i < len(items) - 1:
            parts.append(f'<a href="{pg.rel(target)}">{esc(label)}</a>')
        else:
            parts.append(f'<span aria-current="page">{esc(label)}</span>')
    sep = '<span class="sep" aria-hidden="true">›</span>'
    return f'<div class="crumbs"><div class="wrap"><nav aria-label="Kruimelpad">{sep.join(parts)}</nav></div></div>'


def hero_url(url, title):
    return (f'<div class="hero" style="background-image:url(\'{esc(url)}\')">'
            f'<div class="wrap"><h1>{esc(title)}</h1></div></div>')


PAGES_BY_PATH = {}


def resolve_img(pg, url):
    url = htmlclean.unwrap_wayback(url)
    if url.startswith("/"):
        url = BASE + url
    rel = img_local(url)
    if rel:
        # eigen vervangende schermafbeeldingen (tools/vervanging_plaatsen.py) gaan voor de archiefversie
        for cand in ("bronnen/vervanging/" + rel, rel, "bronnen/wayback/" + rel):
            if os.path.exists(os.path.join(ROOT, cand)):
                return pg.rel(cand)
    return wayback_img(url)


def resolve_site(pg, path):
    path, _, frag = path.partition("#")
    key = path.split("?")[0].strip("/")
    p = PAGES_BY_PATH.get(key)
    if key == "":
        return pg.rel("") + (("#" + frag) if frag else "")
    if p:
        return pg.rel(p["path"]) + (("#" + frag) if frag else "")
    return "https://web.archive.org/web/2026/" + BASE + "/" + key + "/"


def raw_to_html(pg, h):
    h = re.sub(r'<img[^>]*src="IMG:"[^>]*>', "", h)  # afbeelding zonder bron
    h = re.sub(r'href="IMG:"', 'href="#"', h)
    h = re.sub(r'(href|src)="IMG:([^"]+)"', lambda m: f'{m.group(1)}="{esc(resolve_img(pg, html.unescape(m.group(2))))}"', h)
    h = re.sub(r'href="SITE:([^"]*)"', lambda m: f'href="{esc(resolve_site(pg, html.unescape(m.group(1))))}"', h)
    # Afbeeldingen die niet meer bestaan (niet lokaal, alleen nog een archiefadres): weglaten in plaats van een leeg vak
    h = re.sub(r'<a href="https://web\.archive\.org/[^"]*"[^>]*>(.*?)</a>', r"\1", h, flags=re.S)
    # (data-origineel bewaart het oude adres, zodat tools/vervanging_plaatsen.py een nieuw scherm kan koppelen)
    h = re.sub(r'<img[^>]*src="https://web\.archive\.org/web/[^/]+/([^"]*)"[^>]*>',
               lambda m: f'<span class="img-volgt" role="img" aria-label="Afbeelding volgt" data-origineel="{m.group(1)}">Afbeelding volgt</span>', h)
    for _ in range(2):
        h = re.sub(r"<(figure|p|figcaption)>\s*(<br>\s*)*</\1>", "", h)
    toc, used = [], set()

    def add_id(m):
        tag, attrs, inner = m.group(1), m.group(2) or "", m.group(3)
        text = html.unescape(re.sub(r"<[^>]+>", "", inner)).strip()
        idm = re.search(r'id="([^"]+)"', attrs)
        sid = idm.group(1) if idm else slugify(text)
        while sid in used:
            sid += "-2"
        used.add(sid)
        if tag == "h2" and text:
            toc.append((sid, text))
        return f'<{tag} id="{sid}">{inner}</{tag}>'
    h = re.sub(r"<(h[23])((?:\s[^>]*)?)>(.*?)</\1>", add_id, h, flags=re.S)
    return h, toc


def hero(pg, title, img):
    return (f'<div class="hero" style="background-image:url(\'{pg.rel("assets/" + img)}\')">'
            f'<div class="wrap"><h1>{esc(title)}</h1></div></div>')


# Productnaam: overal beide namen tonen ("UwKluis / Online klantportaal"). Alleen in zichtbare tekst,
# niet in links of bestandsnamen; samenstellingen (Uwkluis-koppeling) blijven ongemoeid.
KLUIS = "UwKluis / Online klantportaal"
KLUIS_RE = re.compile(r"(?<![\w/.-])[Uu]w\s?[Kk]luis(?![\w-])(?!\s*/\s*Online klantportaal)")


# Verouderde contactgegevens van Faster Forward -> huidige gegevens van Blinqx support (eBlinqx Connect).
OUD_CONTACT = [
    # alle oude adressen (support@, opdrachten@, sales@ …) -> support van eBlinqx
    (re.compile(r"[\w.+-]+@fasterforward\.nl", re.I), "support-eblinqx@blinqx.tech"),
    (re.compile(r"0164[\s-]?271[\s-]?281"), "085 018 00 69"),
]


def kluis_tekst(t):
    t = nieuw_domein(t)
    for pat, nieuw in OUD_CONTACT:
        t = pat.sub(nieuw, t)
    return KLUIS_RE.sub(KLUIS, t)


def kluis_html(doc):
    parts = re.split(r"(<script\b.*?</script>|<style\b.*?</style>|<[^>]+>)", doc, flags=re.S | re.I)
    for i in range(0, len(parts), 2):
        parts[i] = kluis_tekst(parts[i])
    # ook in de deeltekst (data-msg) en de beschrijving van de pagina
    out = "".join(parts)
    out = re.sub(r'((?:data-msg|data-t|content)=")([^"]*)"', lambda m: m.group(1) + kluis_tekst(m.group(2)) + '"', out)
    for pat, nieuw in OUD_CONTACT:  # ook in mailto:/tel:-links
        out = re.sub(r'(href="(?:mailto|tel):)([^"]*)"', lambda m: m.group(1) + pat.sub(nieuw, m.group(2)) + '"', out)
    return out


OUD_DOMEIN = re.compile(r'(?<![/\w.-])(?:https?://)?support\.fasterforward\.nl(/[^\s"\'<>)]*)?')


def nieuw_domein(t):
    """support.fasterforward.nl (de oude naam van deze site) -> support-eblinqx-connect.nl. Archieflinks
    (web.archive.org/.../support.fasterforward.nl) en de bronvermelding van afbeeldingen (data-origineel) blijven staan."""
    def vervang(m):
        pad = (m.group(1) or "/").lstrip("/")
        if m.group(0).startswith("http"):
            return SITE_URL + pad
        return "support-eblinqx-connect.nl" + ("/" + pad if pad else "")
    t = re.sub(r"https?://status\.fasterforward\.nl/?", SITE_URL + "status/", t)
    t = re.sub(r">\s*(?:https?://)?status\.fasterforward\.nl/?\s*<", ">statuspagina<", t)
    delen = re.split(r'(data-origineel="[^"]*")', t)
    return "".join(d if i % 2 else OUD_DOMEIN.sub(vervang, d) for i, d in enumerate(delen))


def kalender_bijwerken(t):
    """Rijen met data-tot="JJJJ-MM-DD" (opleidingen, events) verdwijnen na die datum.
    Zijn alle rijen van een tabel voorbij, dan komt de tekst uit data-leeg ervoor in de plaats."""
    if "data-tot=" not in t:
        return t
    vandaag = date.today().isoformat()
    t = re.sub(r'<tr data-tot="(\d{4}-\d{2}-\d{2})"[^>]*>.*?</tr>\s*',
               lambda m: "" if m.group(1) < vandaag else m.group(0), t, flags=re.S)
    def leeg(m):
        if "<tr data-tot=" in m.group(0):
            return m.group(0)
        return f'<p class="note">{m.group(1)}</p>'
    return re.sub(r'<table data-leeg="([^"]*)">.*?</table>', leeg, t, flags=re.S)


def write(path, content, kluis=True):
    full = os.path.join(ROOT, path) if path.endswith((".html", ".xml")) else os.path.join(ROOT, path, "index.html")
    if full.endswith(".html"):
        content = kalender_bijwerken(nieuw_domein(content))
    if full.endswith(".html") and kluis:
        content = kluis_html(content)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf8") as fh:
        fh.write(content)


# ---------------------------------------------------------------- pagina's

def cat_target(cats, name):
    c = cats.get(name)
    if c and c["page"]:
        return c["page"]["path"]
    return "kennisbank/" + slugify(name)


def sub_target(cats, catname, sub):
    if sub["page"]:
        return sub["page"]["path"]
    return cat_target(cats, catname) + "/" + slugify(sub["name"])


def crumb_items(cats, p):
    cr = p["crumb"] or []
    items = []
    if cr and cr[0] in FEEDS:
        items.append((FEED_LABEL.get(cr[0], cr[0]), FEEDS[cr[0]]))
    elif cr and cr[0] in cats:
        items.append(("Kennisbank", "kennisbank"))
        items.append((cr[0], cat_target(cats, cr[0])))
        if len(cr) > 1:
            subname = cr[1].split(" / ")[0].strip()
            sub = cats[cr[0]]["subs"].get(subname)
            if sub:
                items.append((subname, sub_target(cats, cr[0], sub)))
    items.append((p["t"], None))
    return items


def related(cats, feeds, p):
    cr = p["crumb"] or []
    pool = []
    if cr and cr[0] in FEEDS:
        pool = feeds[cr[0]]
    elif cr and cr[0] in cats and len(cr) > 1:
        sub = cats[cr[0]]["subs"].get(cr[1].split(" / ")[0].strip())
        pool = sub["items"] if sub else []
    elif cr and cr[0] in cats:
        pool = cats[cr[0]]["loose"]
    out = [x for x in pool if x is not p]
    if cr and cr[0] in FEEDS:
        i = pool.index(p) if p in pool else 0
        out = [x for x in pool[max(0, i - 3):i + 4] if x is not p]
    return out[:6]


VEROUDERD_VOOR = date(2023, 1, 1)
MAANDEN = list(MONTHS)


def verouderd(p):
    """(datumtekst) als dit een kennisbankartikel is dat vóór 2023 voor het laatst is bijgewerkt, anders None."""
    cr = p["crumb"] or []
    if not cr or cr[0] not in dict(TOP):
        return None
    d = p["updated"] or p["posted"]
    if d:
        return "op " + fmt_date(d) if d < VEROUDERD_VOOR else None
    w = wb_date(p)
    if w and w < VEROUDERD_VOOR and p.get("rawsrc") != "live":
        return f"in {MAANDEN[w.month - 1]} {w.year}"
    return None


def render_article(cats, feeds, p):
    pg = Page(p["path"])
    oud = verouderd(p)
    if p.get("rawhtml"):
        body_html, toc = raw_to_html(pg, p["rawhtml"])
    else:
        body_html, toc = text_to_html(p["lines"])
    p["toc"] = toc
    meta = []
    if p["posted"]:
        meta.append("Geplaatst op " + fmt_date(p["posted"]))
    if p["updated"]:
        meta.append("Laatste update: " + fmt_date(p["updated"]))
    toc_html = ""
    if len(toc) >= 3 and p["path"] != "contact":
        toc_html = '<nav class="toc" aria-label="Inhoud"><ul>' + "".join(
            f'<li><a href="#{sid}">{esc(t)}</a></li>' for sid, t in toc) + "</ul></nav>"
        # Inhoudsopgave na de eerste alinea plaatsen, zoals op het origineel.
        if "</p>" in body_html and body_html.index("</p>") < body_html.find("<h2"):
            i = body_html.index("</p>") + 4
            body_html = body_html[:i] + toc_html + body_html[i:]
        else:
            body_html = toc_html + body_html
    if (p.get("stub") or not p["lines"]) and not p.get("rawhtml"):
        body_html = (f'<p>{esc(p["summary"])}</p>' if p["summary"] else "") + \
            '<p class="note">De volledige tekst van deze pagina is nog niet teruggevonden.</p>'
    imgs = ""
    if p.get("rawhtml"):
        shown = set(re.findall(r'/wp-content/uploads/[^"\s]+', body_html))
        p["imgs"] = [im for im in p["imgs"] if not any(os.path.basename(im["src"]).split(".")[0][:20] in x for x in shown)]
    if p["imgs"]:
        figs = []
        for im in p["imgs"]:
            rel = img_local(im["src"])
            lokaal = [c for c in ("bronnen/vervanging/" + (rel or ""), rel or "", "bronnen/wayback/" + (rel or ""))
                      if rel and os.path.isfile(os.path.join(ROOT, c))]
            if not lokaal:
                continue  # afbeelding is verloren gegaan
            src = pg.rel(lokaal[0])
            figs.append(f'<figure><a href="{esc(src)}" target="_blank" rel="noopener"><img src="{esc(src)}" alt="{esc(im["alt"])}" loading="lazy" onerror="this.closest(\'figure\').remove()"></a>'
                        f'{f"<figcaption>{esc(im["alt"])}</figcaption>" if im["alt"] else ""}</figure>')
        if figs:
            imgs = '<section class="figs"><h2>Afbeeldingen bij dit artikel</h2>' + "".join(figs) + "</section>"
    nu = [("bronnen/eblinqx/" + n + ".webp", EBLINQX_SCHERMEN["schermen"][n])
          for n in EBLINQX_SCHERMEN["artikelen"].get(p["path"].strip("/"), [])]
    # extra actuele schermen per artikel (tools/vervanging_plaatsen.py)
    xmap = os.path.join("bronnen", "eblinqx-artikel", p["path"].strip("/").split("/")[-1])
    if os.path.isdir(os.path.join(ROOT, xmap)):
        bj = os.path.join(ROOT, xmap, "_bijschriften.json")
        bijschrift = json.load(open(bj, encoding="utf8")) if os.path.exists(bj) else {}
        nu += [(xmap + "/" + f, bijschrift.get(f, "")) for f in sorted(os.listdir(os.path.join(ROOT, xmap)))
               if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif"))]
    if nu:
        imgs = ('<section class="figs nu"><h2>Zo ziet het er nu uit in eBlinqx Connect</h2>' + "".join(
            f'<figure><a href="{pg.rel(src)}" target="_blank" rel="noopener">'
            f'<img src="{pg.rel(src)}" alt="{esc(cap)}" loading="lazy"></a>'
            + (f'<figcaption>{esc(cap)}</figcaption>' if cap else "") + '</figure>' for src, cap in nu) + "</section>") + imgs
    shot = ""  # screenshots van de Wayback-opname worden niet meer getoond; de echte afbeeldingen staan in het artikel
    if p["path"] not in ("contact",) and (p.get("rawhtml") or p["lines"]):
        imgs += ('<div class="feedback"><span class="fb-q">Was deze informatie nuttig?</span>'
                 '<button type="button" data-fb="ja">Ja</button><button type="button" data-fb="nee">Nee</button>'
                 '<p class="fb-out" role="status" hidden></p></div>')
    if p["path"] in REPLAYS:
        imgs = (f'<p class="replay"><a class="btn-out" href="{esc(REPLAYS[p["path"]])}" target="_blank" rel="noopener">'
                f'<svg class="ic"><use href="#i-play"/></svg> Bekijk de webinar-replay</a></p>') + imgs
    src = ""
    rel = related(cats, feeds, p)
    side = ""
    if rel:
        side = '<aside class="related"><h2>Gerelateerd:</h2><ul>' + "".join(
            f'<li><a href="{pg.rel(x["path"])}">{esc(x["t"])}</a></li>' for x in rel) + "</ul></aside>"
    cr = p["crumb"] or []
    active = FEEDS.get(cr[0]) if cr else None
    if p["path"] == "contact":
        active = "contact"
    if p["path"] == "trainingen":
        active = "trainingen"
    head = ""
    if p["path"] == "contact":
        head = hero(pg, "Contact", "hero-contact.jpg")
        side = ('<aside class="related contactbox"><h2>Contactgegevens</h2>'
                '<p>Blinqx Verzekering &amp; Hypotheek</p>'
                '<p>E-mail:<br><a href="mailto:support-eblinqx@blinqx.tech">support-eblinqx@blinqx.tech</a></p>'
                '<p>Telefoonnummer:<br><a href="tel:+31850180069">085 018 00 69</a></p>'
                '<p>Wij zijn bereikbaar op werkdagen van 8:30 tot 17:00</p>'
                f'<p><a class="btn-out" href="{pg.rel("waar-kan-ik-terecht")}">Waar kan ik terecht met mijn vraag? »</a></p>'
                '<h2 class="isl-h">Scherm delen</h2>'
                '<form id="isl-connect-form" class="isl" autocomplete="off"><label for="isl-code">Vul de sessiecode in die je van support hebt gekregen:</label>'
                '<input id="isl-code" name="code" type="text" inputmode="numeric" required>'
                '<button type="submit">Verbinden</button></form><p id="isl-feedback" role="status"></p></aside>')
    else:
        head = crumbs(pg, crumb_items(cats, p))
    raw = p.get("raw") or {}
    if raw.get("hero") and p["path"] != "contact":
        head = hero_url(resolve_img(pg, raw["hero"]), p["t"])
        h1 = ""
    else:
        h1 = "" if p["path"] == "contact" else f"<h1>{esc(p['t'])}</h1>"
    if p["path"] == "contact":
        rows = "".join(f"<tr><td>{esc(n)}</td><td><a href=\"mailto:{esc(m)}\">{esc(m)}</a></td><td>{esc(k)}</td></tr>" for n, m, k in PRODUCT_SUPPORT)
        body_html += ('<h2 id="andere-producten">Support voor andere Blinqx-producten</h2>'
                      '<p>Bel 085 018 00 69 en kies in het keuzemenu eerst 1 en daarna het nummer van het product.</p>'
                      f'<table class="ptable"><thead><tr><th>Product</th><th>E-mail</th><th>Keuzemenu</th></tr></thead><tbody>{rows}</tbody></table>'
                      '<p><a href="https://verzekeringhypotheek.blinqx.tech/support" target="_blank" rel="noopener">Supportoverzicht Blinqx Verzekering &amp; Hypotheek</a></p>')
    body = f"""{head}
<main class="article">
  <div class="wrap cols">
    <article>
      {h1}
      {f'<p class="meta">{" · ".join(meta)}</p>' if meta else ""}
      {f'<div class="oud" role="note"><strong>Let op: mogelijk verouderd.</strong> Dit artikel is voor het laatst bijgewerkt {esc(oud)} en beschrijft mogelijk een oudere versie van de software (Elements). Schermen en werkwijze kunnen in eBlinqx Connect afwijken. Twijfel je? <a href="{pg.rel("contact")}">Neem contact op met support</a>.</div>' if oud else ""}
      <div class="content">{body_html}</div>
      {imgs}
      {shot}
      {src}
    </article>
    {side}
  </div>
</main>"""
    write(p["path"], layout(pg, p["t"], body, active, p.get("excerpt", "")))


def render_category(cats, name):
    c = cats[name]
    path = cat_target(cats, name)
    pg = Page(path)
    blocks = []
    for sub in c["subs"].values():
        items = sub["items"]
        if not items:
            continue
        lis = "".join(f'<li><a href="{pg.rel(x["path"])}">{esc(x["t"])}</a></li>' for x in items[:5])
        more = f'<a class="more" href="{pg.rel(sub_target(cats, name, sub))}">Meer</a>'
        blocks.append(f'<section class="subcat"><h2>{esc(sub["name"])}</h2><ul>{lis}</ul>{more}</section>')
    if c["loose"]:
        lis = "".join(f'<li><a href="{pg.rel(x["path"])}">{esc(x["t"])}</a></li>' for x in c["loose"])
        blocks.append(f'<section class="subcat"><h2>{"Overige artikelen" if name != "Overig" else "Algemeen"}</h2><ul>{lis}</ul></section>')
    body = f"""{crumbs(pg, [("Kennisbank", "kennisbank"), (name, None)])}
<main class="catpage"><div class="wrap">
  <h1>{esc(name)}</h1>
  <div class="subgrid">{"".join(blocks)}</div>
</div></main>"""
    write(path, layout(pg, name, body))


def render_sub(cats, catname, sub):
    path = sub_target(cats, catname, sub)
    pg = Page(path)
    items = "".join(
        f'<article class="ex"><h2><a href="{pg.rel(x["path"])}">{esc(x["t"])}</a></h2>'
        f'{f"<p>{esc(x["excerpt"])}</p>" if x.get("excerpt") else ""}</article>' for x in sub["items"])
    body = f"""{crumbs(pg, [("Kennisbank", "kennisbank"), (catname, cat_target(cats, catname)), (sub["name"], None)])}
<main class="subpage"><div class="wrap">
  <h1>{esc(sub["name"])}</h1>
  <div class="exlist">{items or "<p>Geen artikelen gevonden.</p>"}</div>
</div></main>"""
    write(path, layout(pg, sub["name"], body))


FEED_LABEL = {"Release notes": "Releasenotes Connect"}
FEED_META = {
    "Nieuws": ("Laatste nieuws", "Hieronder vind je onze laatste nieuwsberichten.", "hero-nieuws.jpg"),
    "Tips": ("Laatste tips", "Hieronder vind je onze laatste tips.", "hero-tips.jpg"),
    "Release notes": ("Laatste releases", "Hieronder vind je de laatste updates.", "hero-releasenotes.jpg"),
}


def kort(t, n):
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(",.;:–-") + "…"


VH_TIPS = ("Kennisbank", "Toolkits")


def eigen_nieuws():
    """Eigen nieuwsberichten van de supportsite (bronnen/nieuws-eigen/*.json)."""
    uit = []
    for f in sorted(glob.glob(os.path.join(SRC, "nieuws-eigen", "*.json"))):
        d = json.load(open(f, encoding="utf8"))
        uit.append(dict(d, t=d["titel"], posted=date.fromisoformat(d["datum"]), updated=None, int=d["slug"],
                        bron="Blinqx Support", mini=d.get("afbeelding", ""), excerpt=d["samenvatting"]))
    return sorted(uit, key=lambda x: x["posted"], reverse=True)


def render_eigen_nieuws():
    for d in eigen_nieuws():
        pg = Page(d["slug"])
        einde = max((date.fromisoformat(e["eind"][:10]) for e in d.get("events", [])), default=None)
        if einde and date.today() > einde:
            # na de laatste bijeenkomst: geen aanmeldknop meer (de dagelijkse workflow bouwt de site elke dag opnieuw)
            d = dict(d, html=re.sub(r'<p class="btn-row aanmelden">.*?</p>',
                                    f'<p class="note"><strong>Deze bijeenkomsten hebben plaatsgevonden</strong> (laatste op {fmt_date(einde)}). Aanmelden is niet meer mogelijk.</p>',
                                    d["html"], flags=re.S))
            d["html"] = re.sub(r"<h2>Kosten en aanmelden</h2>\s*<p>.*?</p>", "", d["html"], flags=re.S)
        img = (f'<figure class="nieuws-fig{" klein" if d.get("afbeelding_klein") else ""}"><img src="{pg.rel(d["afbeelding"])}" alt="{esc(d.get("afbeelding_alt", d["titel"]))}"></figure>'
               if d.get("afbeelding") else "")
        lds = []  # het artikel zelf krijgt Article-gegevens via tools/seo.py
        for e in d.get("events", []):
            lds.append({"@context": "https://schema.org", "@type": "Event", "name": e["naam"], "startDate": e["start"], "endDate": e["eind"],
                        "eventStatus": "https://schema.org/EventScheduled",
                        "eventAttendanceMode": "https://schema.org/" + ("OnlineEventAttendanceMode" if e.get("online") else "OfflineEventAttendanceMode"),
                        "location": ({"@type": "VirtualLocation", "url": d.get("event_url")} if e.get("online") else
                                     {"@type": "Place", "name": e["locatie"], "address": {"@type": "PostalAddress", "streetAddress": e["adres"],
                                                                                          "addressLocality": e["plaats"], "addressCountry": "NL"}}),
                        "organizer": {"@type": "Organization", "name": d.get("organisator", "")},
                        "performer": [{"@type": "Person", "name": x} for x in d.get("sprekers", [])] or None,
                        "offers": {"@type": "Offer", "price": d.get("prijs"), "priceCurrency": "EUR", "url": d.get("event_url"), "availability": "https://schema.org/InStock"},
                        "description": d["samenvatting"], "url": d.get("event_url")})
        ld = "".join(f'<script type="application/ld+json">{json.dumps({k: v for k, v in x.items() if v is not None}, ensure_ascii=False).replace("</", "<\\/")}</script>' for x in lds)
        body = f"""{crumbs(pg, [("Nieuws", "nieuws"), (d["titel"], None)])}
<main class="article"><div class="wrap cols">
  <article>
    <h1>{esc(d["titel"])}</h1>
    <p class="meta">Geplaatst op {fmt_date(date.fromisoformat(d["datum"]))}</p>
    {img}
    <div class="content">{d["html"]}{video_fig(pg, d["video"]["mp4"], d["video"]["poster"], d["video"]["naam"], d["video"]["omschrijving"], d["video"]["duur"], d["video"]["bijschrift"]) if d.get("video") else ""}</div>
  </article>
  <aside class="related"><h2>Meer nieuws</h2><ul>{"".join(f'<li><a href="{esc(x["url"])}" target="_blank" rel="noopener">{esc(x["t"])}</a></li>' for x in vh_nieuws()[:5])}</ul><p><a href="{pg.rel("nieuws")}">Alle nieuwsberichten »</a></p></aside>
</div></main>
{ld}"""
        write(d["slug"], layout(pg, d["titel"], body, "nieuws", d["samenvatting"]))


def hc_tips():
    """Best practices uit de kennisbanken (Intercom-helpcenters) als tips."""
    uit = []
    for c in HELPCENTERS:
        for a in hc_artikelen(c):
            if any(re.search(r"best practice|tips", r, re.I) for r in a["rubriek"]) and a.get("bijgewerkt"):
                uit.append({"t": a["titel"], "posted": date.fromisoformat(a["bijgewerkt"][:10]), "updated": None, "int": c["pad"] + "/" + a["slug"],
                            "bron": hc_titel(c), "mini": "", "excerpt": kort(a["omschrijving"] or a["tekst"], 220)})
    return uit


def vh_nieuws(soorten=("Blogs & nieuws",)):
    """Blogs en nieuws (of met soorten=VH_TIPS: kennisbank en toolkits) van verzekeringhypotheek.blinqx.tech
    (bronnen/vh-site/index.json, dagelijks bijgewerkt door vh_sync.py)."""
    f = os.path.join(SRC, "vh-site", "index.json")
    if not os.path.exists(f):
        return []
    uit = []
    for v in json.load(open(f, encoding="utf8")):
        d = v.get("gepubliceerd") or v.get("datum") or ""
        if v.get("soort") not in soorten or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) or "/toolkits_categorie/" in v["url"]:
            continue
        mini = v.get("miniatuur") if v.get("miniatuur") and os.path.exists(os.path.join(ROOT, v["miniatuur"])) else ""
        uit.append({"t": html.unescape(v["titel"]), "posted": date.fromisoformat(d), "updated": None, "url": v["url"], "ext": 1,
                    "mini": mini, "excerpt": kort(html.unescape(v.get("omschrijving") or ""), 220)})
    uit.sort(key=lambda x: x["posted"], reverse=True)
    return uit


def render_feed(name, items):
    path = FEEDS[name]
    pg = Page(path)
    h2, intro, img = FEED_META[name]
    extern = connect_rn_extra(items) if name == "Release notes" else (vh_nieuws() + eigen_nieuws()) if name == "Nieuws" else (vh_nieuws(VH_TIPS) + hc_tips()) if name == "Tips" else []
    if extern:
        def dag(x):
            d = x["posted"] or x["updated"]
            return date.min if not d else d.date() if hasattr(d, "date") else d
        items = sorted(list(items) + extern, key=dag, reverse=True)

    def card(x):
        d = x["posted"] or x["updated"]
        if x.get("int"):
            u = pg.rel(x["int"])
            fig = (f'<a class="card-img" href="{u}" tabindex="-1" aria-hidden="true"><img src="{pg.rel(x["mini"])}" alt="" loading="lazy"></a>'
                   if x.get("mini") else "")
            return (f'<article class="card ext{" has-img" if fig else ""}">{fig}<div class="card-body"><p class="bron">{esc(x["bron"])}</p>'
                    f'<h3><a href="{u}">{esc(x["t"])}</a></h3><p class="date">{fmt_date(d)}</p>'
                    f'{f"<p>{esc(x["excerpt"])}</p>" if x["excerpt"] else ""}<a class="readmore" href="{u}">Lees verder</a></div></article>')
        if x.get("ext"):
            u = esc(x["url"])
            fig = (f'<a class="card-img" href="{u}" target="_blank" rel="noopener" tabindex="-1" aria-hidden="true">'
                   f'<img src="{pg.rel(x["mini"])}" alt="" loading="lazy" width="640" height="360"></a>') if x["mini"] else ""
            return (f'<article class="card ext{" has-img" if fig else ""}">{fig}<div class="card-body"><p class="bron">Blinqx Verzekering &amp; Hypotheek</p>'
                    f'<h3><a href="{u}" target="_blank" rel="noopener">{esc(x["t"])}</a></h3><p class="date">{fmt_date(d)}</p>'
                    f'{f"<p>{esc(x["excerpt"])}</p>" if x["excerpt"] else ""}'
                    f'<a class="readmore" href="{u}" target="_blank" rel="noopener">Lees verder<span class="sr-only"> (opent in nieuw tabblad)</span> ↗</a></div></article>')
        img = ""
        if x.get("thumb") and not resolve_img(pg, x["thumb"]).startswith("http"):
            img = (f'<a class="card-img" href="{pg.rel(x["path"])}" tabindex="-1" aria-hidden="true">'
                   f'<img src="{esc(resolve_img(pg, x["thumb"]))}" alt="" loading="lazy" '
                   f'onerror="this.closest(\'.card\').classList.remove(\'has-img\');this.parentNode.remove()"></a>')
        return (f'<article class="card{" has-img" if img else ""}">{img}<div class="card-body"><h3><a href="{pg.rel(x["path"])}">{esc(x["t"])}</a></h3>'
                f'{f"<p class=\"date\">{fmt_date(d)}</p>" if d else ""}'
                f'{f"<p>{esc(x["excerpt"])}</p>" if x.get("excerpt") else ""}'
                f'<a class="readmore" href="{pg.rel(x["path"])}">Lees verder</a></div></article>')

    # Per jaar groeperen (zoals bij de releasenotes van Hypotheekadvies); zonder datum onderaan.
    groups = {}
    for x in items:
        d = x["posted"] or x["updated"]
        groups.setdefault(str(d.year) if d else "Overige berichten", []).append(x)
    keys = sorted((k for k in groups if k.isdigit()), reverse=True) + [k for k in groups if not k.isdigit()]
    jump = " · ".join(f'<a href="#jaar-{slugify(k)}">{esc(k)}</a>' for k in keys)
    blocks = "".join(f'<h2 class="feed-h" id="jaar-{slugify(k)}">{esc(k)}</h2><div class="cards">{"".join(card(x) for x in groups[k])}</div>'
                     for k in keys)
    title = FEED_LABEL.get(name, name)
    body = f"""{hero(pg, title, img)}
<main class="feed"><div class="wrap">
  {rn_tabs(pg, "connect") if name == "Release notes" else ""}
  <h2 class="feed-h">{esc(h2)}</h2>
  <p>{esc(intro)} {len(items)} berichten{f", waarvan {sum(1 for x in extern if x.get('ext'))} van verzekeringhypotheek.blinqx.tech (dagelijks bijgewerkt; het nieuwste bericht is van {fmt_date(max(x['posted'] for x in extern))})" if extern else ""}.</p>
  {f'<p class="jump">Ga naar: {jump}</p>' if len(keys) > 1 else ""}
  {f'<p class="note">Oudere releasenotes uit 2016 en 2017 staan als pdf bij de <a href="{pg.rel("downloads")}">downloads</a>.</p>' if name == "Release notes" else ""}
  {blocks}
  <div class="nb-cta"><h2>Op de hoogte blijven?</h2><p>Meld je aan voor onze nieuwsbrief om regelmatig tips te ontvangen.</p>
  <p><a class="btn-out cta" href="{pg.rel("nieuwsbrief")}">Aanmelden nieuwsbrief</a></p></div>
</div></main>"""
    write(path, layout(pg, title, body, path, f"{title}: {intro}"))


def render_kennisbank(cats):
    pg = Page("kennisbank")
    blocks = []
    for name, _ in TOP + [("Overig", None)]:
        c = cats[name]
        n = sum(len(s["items"]) for s in c["subs"].values()) + len(c["loose"])
        subs = "".join(f'<li><a href="{pg.rel(sub_target(cats, name, s))}">{esc(s["name"])}</a> <span class="n">({len(s["items"])})</span></li>'
                       for s in c["subs"].values() if s["items"])
        loose = f'<li><a href="{pg.rel(cat_target(cats, name))}">Overige artikelen</a> <span class="n">({len(c["loose"])})</span></li>' if c["loose"] else ""
        blocks.append(f'<section class="subcat"><h2><a href="{pg.rel(cat_target(cats, name))}">{esc(name)}</a> <span class="n">({n})</span></h2><ul>{subs}{loose}</ul></section>')
    body = f"""{crumbs(pg, [("Kennisbank", None)])}
<main class="catpage"><div class="wrap">
  <h1>Kennisbank</h1>
  <p class="lead">Handleidingen voor eBlinqx Connect. Zoek je uitleg over FinRust, Adviesbox, eBlinqx Hypotheekadvies, FinConnect of Finly? Kijk dan bij de <a href="{pg.rel("kennisbanken")}">kennisbanken per product</a>.</p>
  <div class="subgrid">{"".join(blocks)}</div>
</div></main>"""
    write("kennisbank", layout(pg, "Kennisbank", body))


def search_kind(p):
    cr = p["crumb"] or []
    if cr and cr[0] in FEEDS:
        return {"Nieuws": "nieuws", "Tips": "tips", "Release notes": "release"}[cr[0]]
    if cr and cr[0] == "Overig":
        return "overig"
    return "kennisbank"


def render_search(pages, cats):
    pg = Page("zoeken")
    idx = []
    for p in pages.values():
        if p.get("skip") or p.get("role") != "article" or p["path"] == "trainingen":
            continue
        d = p["posted"] or p["updated"]
        idx.append({"t": p["t"], "h": p["path"] + "/index.html", "c": " › ".join(FEED_LABEL.get(c, c) for c in (p["crumb"] or [])),
                    "k": search_kind(p), "d": fmt_date(d) if d else "", "o": 1 if verouderd(p) else 0,
                    "x": re.sub(r"\s+", " ", " ".join(p["lines"]))[:200000]})
    for name, c in cats.items():
        if c["subs"] or c["loose"]:
            idx.append({"t": name, "h": cat_target(cats, name) + "/index.html", "c": "Kennisbank", "k": "categorie",
                        "x": " ".join(s_["name"] for s_ in c["subs"].values())})
        for sub in c["subs"].values():
            if sub["items"]:
                idx.append({"t": sub["name"], "h": sub_target(cats, name, sub) + "/index.html", "c": "Kennisbank › " + name,
                            "k": "categorie", "x": " ".join(x["t"] for x in sub["items"])})
    for t_, h_, x_ in [
            ("Home: Blinqx Support voor eBlinqx Connect", "index.html", "home start supportsite kennisbank releasenotes e-learning video's contact"),
            ("Kennisbank: alle handleidingen", "kennisbank/index.html", "kennisbank handleidingen artikelen uitleg instructies categorieën"),
            ("Nieuws", "nieuws/index.html", "nieuws nieuwsberichten actueel updates"),
            ("Tips", "tips/index.html", "tips handigheden trucs"),
            ("Releasenotes eBlinqx Connect", "releasenotes/index.html", "releasenotes release nieuwe versie updates wijzigingen eBlinqx Connect"),
            ("Releasenotes eBlinqx Hypotheekadvies (Fastlane)", "releasenotes-hypotheekadvies/index.html", "releasenotes hypotheekadvies fastlane updates"),
            ("E-learning: interactieve instructies", "elearning/index.html", "e-learning elearning interactieve demo instructies leren"),
            ("Video's", "video/index.html", "video's video instructievideo webinars youtube vimeo"),
            ("Trainingen (Blinqx Academy)", "trainingen/index.html", "trainingen training cursus academy opleiding"),
            ("Nieuwsbrief", "nieuwsbrief/index.html", "nieuwsbrief aanmelden inschrijven e-mail updates"),
            ("Privacy", "privacy/index.html", "privacy privacyverklaring cookies avg gegevens")]:
        if os.path.exists(os.path.join(ROOT, h_)) or h_ == "index.html":
            idx.append({"t": t_, "h": h_, "c": "Overzicht", "k": "overig", "x": x_})
    for v in video_lijst():
        idx.append({"t": v["t"], "h": "video/" + v["slug"] + "/index.html", "c": "Video's › " + v["groep"], "k": "video",
                    "d": fmt_date(date.fromisoformat(v["datum"])) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v["datum"]) else "",
                    "x": " ".join(x for x in (v.get("ch"), v["groep"], v.get("x"), v["tekst"]) if x)})
    brf = os.path.join(SRC, "brochures.json")
    if os.path.exists(brf):
        br = json.load(open(brf, encoding="utf8"))
        idx.append({"t": "Brochures 2026 Blinqx Verzekering & Hypotheek", "h": "brochures/index.html",
                    "c": "Brochures", "k": "kennisbank", "x": "brochure brochures folder productbrochure partnerbrochure pdf printen "
                    + " ".join(b["naam"] + " " + b["soort"] for b in br)})
        for b in br:
            idx.append({"t": f'Brochure {b["titel"]}', "h": "brochures/viewer/index.html#" + b["bestand"][:-5],
                        "c": "Brochures › " + (b.get("groep") or b["soort"]), "k": "kennisbank",
                        "x": "brochure " + b["soort"] + " " + b["naam"] + " " + b["tekst"]})
    hcs = [(c, hc_artikelen(c)) for c in HELPCENTERS]
    if any(a for _, a in hcs):
        idx.append({"t": "Kennisbanken van Blinqx Verzekering & Hypotheek", "h": "kennisbanken/index.html", "c": "Kennisbanken", "k": "kennisbank",
                    "x": "kennisbank kennisbanken helpcenter handleidingen " + " ".join(c["naam"] for c, _ in hcs)})
    for c, kb in hcs:
        if not kb:
            continue
        idx.append({"t": hc_titel(c), "h": c["pad"] + "/index.html", "c": "Kennisbanken", "k": "kennisbank",
                    "x": f'{c["naam"]} kennisbank helpcenter handleiding handleidingen uitleg support {c["over"]}'})
        for a in kb:
            idx.append({"t": a["titel"], "h": c["pad"] + "/" + a["slug"] + "/index.html", "c": c["naam"] + " › " + " › ".join(a["rubriek"]), "k": "kennisbank",
                        "d": fmt_date(date.fromisoformat(a["bijgewerkt"][:10])) if a.get("bijgewerkt") else "",
                        "x": (c["naam"] + " " + a["omschrijving"] + " " + a["tekst"])[:4000]})
    frf = os.path.join(TOOLS, "finrust_videos.json")
    if os.path.exists(frf):
        idx.append({"t": "FinRust-video's", "h": "video/finrust/index.html", "c": "Video's", "k": "video",
                    "x": "finrust video's instructievideo adviessoftware youtube kanaal"})
        for v in json.load(open(frf, encoding="utf8"))["videos"]:
            idx.append({"t": v["t"], "h": "video/finrust/index.html#v-" + v["id"], "c": "Video's › FinRust", "k": "video",
                        "x": "finrust " + v["t"]})
    pvf = os.path.join(SRC, "procesversneller.html")
    if os.path.exists(pvf):
        pv = pv_invullen(open(pvf, encoding="utf8").read())
        pv = re.sub(r"<script\b.*?</script>|<style\b.*?</style>", " ", pv, flags=re.S)
        idx.append({"t": "Procesversneller: alles op een rij", "h": "procesversneller/index.html", "c": "Procesversneller", "k": "kennisbank",
                    "x": re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", pv)))[:200000] + " procesversneller ockto brondata"})
    pvsf = os.path.join(SRC, "procesversneller-stukken.json")
    if os.path.exists(pvsf):
        pvs = json.load(open(pvsf, encoding="utf8"))
        idx.append({"t": "Zo haal je je gegevens op voor je hypotheekadviseur: UWV-verzekeringsbericht en pensioenoverzicht downloaden",
                    "h": "procesversneller/gegevens-zelf-downloaden/index.html", "c": "Procesversneller", "k": "kennisbank",
                    "x": "handleiding klant gegevens downloaden aanleveren uwv verzekeringsbericht mijn uwv loongegevens waarmerk "
                         "pensioenoverzicht mijnpensioenoverzicht xml pdf zonder bsn digid aow hypotheekadviseur bestanden versturen procesversneller ockto"})
        idx.append({"t": "Procesversneller: welke stukken vervallen per geldverstrekker", "h": "procesversneller/stukken-per-geldverstrekker/index.html",
                    "c": "Proces-versneller", "k": "kennisbank",
                    "x": "stukkenlijst stukkenoverzicht stukken vervallen brondata geldverstrekker hypotheekverstrekker procesversneller " + " ".join(g["partij"] for g in pvs["geldverstrekkers"])})
        for g in pvs["geldverstrekkers"]:
            sl = re.sub(r"[^a-z0-9]+", "-", g["partij"].lower()).strip("-")
            idx.append({"t": f'Procesversneller bij {g["partij"]}: welke stukken vervallen met brondata?', "h": f"procesversneller/stukken-per-geldverstrekker/index.html#{sl}",
                        "c": "Proces-versneller › Stukken per geldverstrekker", "k": "kennisbank", "p": 1,
                        "x": f'{g["partij"]} brondata stukken vervallen stukkenlijst procesversneller ' + " ".join(PV_DOC[x][0] for x in g["stukken"])})
    wtf = os.path.join(SRC, "websitetools.json")
    if os.path.exists(wtf):
        wt = json.load(open(wtf, encoding="utf8"))
        idx.append({"t": "Makelaar Software: Yes-co", "h": "yes-co/index.html", "c": "Makelaar Software", "k": "kennisbank",
                    "x": YES_INTRO + " yesco yes co makelaarssoftware makelaar software crm funda pararius publiceren nieuwbouw "
                    "projecten digitaal ondertekenen wwft ubo app market pro plus prijs demo tools voor vastgoed toolsvoorvastgoed "
                    "woningwaarderapport waarderapport vastgoed publiceren tiara startende makelaar hypotheek toolset"})
        idx.append({"t": "Tools voor vastgoed: slimme online tools voor vastgoedprofessionals", "h": "tools-voor-vastgoed/index.html",
                    "c": "Tools voor vastgoed", "k": "kennisbank", "x": TVV_INTRO + " toolsvoorvastgoed tools voor vastgoed makelaar "
                    "hypotheek toolset rekentools leads woningwaarderapport woningwaarde vastgoed publiceren online klantdossier "
                    "mijnhuiszaken yes-co tiara startende makelaar prijzen € 80 per maand " + " ".join(t for t, _ in TVV_TOOLS)})
        idx.append({"t": "Demo-kantoor: een website met alles van Blinqx", "h": "demo-kantoor/index.html", "c": "Demo-kantoor", "k": "kennisbank",
                    "x": "demo kantoor demokantoor demowebsite voorbeeld website Steen Hypotheken FierFinance rekentools actuele rentes "
                    "mijnhuiszaken uwkluis financiële kluis duurzaamheidsprofiel pakketvergelijker website laten maken alles van Blinqx"})
        dmf = os.path.join(SRC, "demo", "index.json")
        if os.path.exists(dmf):
            for v in json.load(open(dmf, encoding="utf8")):
                idx.append({"t": v["titel"] + " (" + v["site"] + ")", "h": v["url"], "ext": 1, "c": "Demo-kantoor › " + v["site"],
                            "k": "overig", "x": "demo demokantoor " + (v.get("omschrijving") or "") + " " + v["tekst"]})
        nhgf = os.path.join(SRC, "nhg", "pages.json")
        if os.path.exists(nhgf):
            for v in json.load(open(nhgf, encoding="utf8")):
                idx.append({"t": v["titel"] + " (NHG)", "h": v["url"], "ext": 1, "c": "NHG.nl", "k": "overig", "x": "nhg nationale hypotheek garantie " + v["tekst"]})
        for fn, label in (("site.json", "Adviesbox › Website"),):
            abf = os.path.join(SRC, "adviesbox", fn)
            if os.path.exists(abf):
                for v in json.load(open(abf, encoding="utf8")):
                    idx.append({"t": v["titel"] + (" (Adviesbox)" if "dviesbox" not in v["titel"] else ""), "h": v["url"], "ext": 1,
                                "c": label + (" › " + v["collectie"] if v.get("collectie") else ""), "k": "overig",
                                "x": "adviesbox " + (v.get("omschrijving") or "") + " " + v["tekst"] + " " + " ".join(b["naam"] for b in v.get("bijlagen", []))})
        idx.append({"t": "Algemene leveringsvoorwaarden en verwerkersovereenkomsten Blinqx Verzekering & Hypotheek",
                    "h": "https://verzekeringhypotheek.blinqx.tech/algemene-leveringsvoorwaarden-en-verwerkersovereenkomsten", "ext": 1,
                    "c": "eBlinqx website", "k": "overig",
                    "x": "algemene voorwaarden leveringsvoorwaarden alv verwerkersovereenkomst verwerkersovereenkomsten verwerkers subverwerkers "
                         "privacy avg privacy statement contract blinqx verzekering hypotheek adviesbox online findata access ockto hyarchis "
                         "amazon web services microsoft google cloud intercom ockto hippoline qlik snowflake salesforce sfdc twilio flowmailer mailgun brevo sendinblue "
                         "exact payt younium zoho oneflow signrequest stiply hosting facturatie emailverwerking digitaal ondertekenen"})
        idx.append({"t": "Storingen en status Blinqx software (statuspagina)", "h": "status/index.html",
                    "c": "Support", "k": "kennisbank", "b": 30,
                    "x": "storing storingen status statuspagina systeemstatus storingsmelding incident incidenten niet bereikbaar offline down uitval "
                         "bekende problemen status.fasterforward.nl"})
        idx.append({"t": "Propositieplaat: alle diensten van Blinqx Verzekering & Hypotheek op één plaat", "h": "brochures/propositieplaat/index.html",
                    "c": "Brochures", "k": "kennisbank",
                    "x": "propositieplaat propositie plaat overzicht alle diensten producten oplossingen adviescirkel eblinqx platform hypotheek verzekering crm makelaardij "
                         "websitetools mijnhuiszaken woonprijs procesversneller klantportaal adviescoach finrust acception hdn premievergelijk fitrex signalen campagnes ai quinn"})
        for st in sites_laden():
            if st.get("doorverwijzen"):
                idx.append({"t": f"{st['naam']}: {st['ondertitel']}", "h": st["doorverwijzen"], "ext": 1, "c": "Handige websites", "k": "overig",
                            "x": st["naam"] + " " + st.get("zoekwoorden", "") + " " + st["doorverwijzen"]})
                continue
            for n_, u_, o_, t_ in st.get("diensten", []):
                idx.append({"t": f"{n_} ({st['naam']})", "h": u_, "ext": 1, "c": f"Handige websites › {st['naam']} › Diensten", "k": "overig", "p": 1,
                            "x": f"{st['naam']} {n_} {u_.rstrip('/').rsplit('/', 1)[-1].replace('-', ' ')} {u_.rstrip('/').rsplit('/', 1)[-1]} {o_} {t_}"})
            idx.append({"t": f"{st['naam']}: {st['ondertitel']}", "h": f"sites/{st['slug']}/index.html", "c": "Handige websites", "k": "kennisbank",
                        "x": st["naam"] + " " + st["naam"].replace(".nl", "").replace(".net", "") + " " + st["url"] + " " + " ".join(st["tekst"])
                        + " " + " ".join(k + " " + " ".join(it) for k, it in st.get("secties", [])) + " " + st.get("zoekwoorden", "")})
            for c_ in (st["contact"] if isinstance(st.get("contact"), list) else [st["contact"]] if st.get("contact") else []):
                c_ = dict({"intro": st.get("contact_intro", "")}, **c_)
                idx.append({"t": f'{c_["naam"]} ({c_["rol"]}): contactpersoon {st["naam"]}', "h": f"sites/{st['slug']}/index.html#contact",
                            "c": "Handige websites › " + st["naam"], "k": "kennisbank", "p": 1,
                            "x": f'{c_["naam"]} {c_["naam"].split()[0]} {c_["naam"].split()[-1]} {c_["rol"]} {c_["intro"]} {c_["telefoon"]} {c_["email"]} contact contactpersoon {st.get("zoekwoorden", "")}'})
        for n_, r_, h_, m_, x_ in [
                ("Milan Akavia", "contactpersoon voor de websitetools, Actiefbeheerscan en partners", "websitetools/index.html", "milan.akavia@blinqx.tech",
                 "rekentools websitetools actiefbeheerscan demo-kantoor partners mijnhuiszaken yes-co"),
                ("Diana Blom", "contactpersoon voor MijnHuiszaken en Yes-co", "partners/mijnhuiszaken/index.html", "diana.blom@blinqx.tech",
                 "mijnhuiszaken mijn huiszaken yes-co makelaar partners")]:
            idx.append({"t": f"{n_} – {r_}", "h": h_, "c": "Contactpersonen", "k": "overig",
                        "x": f"{n_} {n_.split()[0]} {m_} {r_} {x_} contact Blinqx"})
        for n_, r_, f_, tel_, telt_, m_ in TEAM_BANKING:
            idx.append({"t": f"{n_} – {html.unescape(r_)}", "h": "banking-insurance/index.html#team", "c": "Banking & Insurance › Ons team", "k": "overig",
                        "x": f"{n_} {n_.split()[0]} {html.unescape(r_)} {telt_} {m_} team contact Blinqx banking insurance"})
        idx.append({"t": "Banking & Insurance: Hypotheekcijfer.nl en Pensioencijfer.nl", "h": "banking-insurance/index.html", "c": "Banking & Insurance",
                    "k": "kennisbank", "x": "banking insurance bank verzekeraar geldverstrekker hypotheekcijfer pensioencijfer hypotheekcheck pensioen cijfer renteadministratie rentetool rente publicatie analyse hypotheekrente api webservices hypotheekvoorwaarden api voorwaarden hypotheek validatie engine validatie validation engine orv api overlijdensrisicoverzekering premie financiële api's api"})
        hf = os.path.join(SRC, "historie-blinqx-vh.html")
        if os.path.exists(hf):
            ht = open(hf, encoding="utf8").read()
            ht = re.search(r'<main class="wrap">(.*?)</main>', ht, re.S).group(1)
            for n_, r_ in HISTORIE_PERSONEN:
                idx.append({"t": f"{n_} – {r_}", "h": "historie/index.html", "c": "Over Blinqx › Historie", "k": "overig",
                            "x": f"{n_} {n_.split()[0]} {n_.split()[-1]} {r_} historie blinqx"})
            idx.append({"t": "Historie van Blinqx Verzekering & Hypotheek", "h": "historie/index.html", "c": "Over Blinqx", "k": "overig",
                        "x": "historie geschiedenis bedrijfshistorie tijdlijn overnames oprichting " + re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", ht)))})
        idx.append({"t": "Waar kan ik terecht met mijn vraag? (wegwijzer)", "h": "waar-kan-ik-terecht/index.html", "c": "Contact", "k": "kennisbank",
                    "x": "wegwijzer contact loket wie waar vraag storing bellen datalek security wens productverbetering contract licentie facturatie "
                         "accountmanager inrichting implementatie wijziging opdrachten workflow project support conversie training academy e-learning fin quinn "
                         + " ".join(f"{r} {o} " + " ".join(re.sub(r"<[^>]+>", " ", f"{a} {b} {c}") for a, b, c in rij) for r, o, rij in WEGWIJZER)})
        for d in eigen_nieuws():
            idx.append({"t": d["titel"], "h": d["slug"] + "/index.html", "c": "Nieuws", "k": "nieuws", "d": fmt_date(d["posted"]),
                        "x": d["samenvatting"] + " " + re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", d["html"])))})
        for c in (support_vh() or {}).get("contacten", []):
            idx.append({"t": f'Support {c["product"]}: {", ".join(c["email"])}', "h": "waar-kan-ik-terecht/index.html#support-per-product",
                        "c": "Contact › Support per product", "k": "kennisbank",
                        "x": f'support contact helpdesk e-mail mailen bellen telefoon {c["product"]} {" ".join(c["email"])} {c["telefoon"]} {c["keuze"]} keuzemenu'})
        idx.append({"t": "Handige websites", "h": "sites/index.html", "c": "Handige websites", "k": "kennisbank",
                    "x": "websites domeinen links " + " ".join(st["naam"] for st in sites_laden())})
        idx.append({"t": "Finly CRM: klantgegevens, workflows en communicatie op één plek", "h": "finly-crm/index.html", "c": "Finly CRM",
                    "k": "kennisbank", "x": FINLY_INTRO + " finly crm customer relationship management dias anva dstny awi my tp adviesbox "
                    "rapportage dashboard csv workflows signalen instelbaarheid demo " + " ".join(t + " " + x for t, x in FINLY_TOOLS)})
        idx.append({"t": "Partners van Blinqx Verzekering & Hypotheek", "h": "partners/index.html", "c": "Partners", "k": "kennisbank",
                    "x": "partners partner samenwerking koppeling eblinqx " + " ".join(p["titel"] + " " + " ".join(p["tags"]) for p in partners_laden())})
        for p in partners_laden():
            idx.append({"t": p["titel"], "h": f"partners/{p['slug']}/index.html", "c": "Partners", "k": "kennisbank",
                        "x": " ".join(p["tags"]) + " " + p["kort"] + " " + re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", p["html"])))})
        idx.append({"t": "Woningwaarderapport: de waarde van de woning van je klant", "h": "woningwaarderapport/index.html",
                    "c": "Woningwaarderapport", "k": "kennisbank", "x": "woningwaarderapport woningwaarde rapport waardeschatting "
                    "woningwaarde berekenen waarde woning voorbeeldrapport tools voor vastgoed portefeuillesignalen verkopen verhuizen "
                    "hypotheek aanpassen leads geautomatiseerd overzicht taxatie"})
        idx.append({"t": "Hypotheekrente-app: alle actuele rentes bij de hand", "h": "hypotheekrente-app/index.html",
                    "c": "Hypotheekrente-app", "k": "kennisbank", "x": HRA_INTRO + " hypotheekrente app renteapp rentetarieven "
                    "rente overzicht geldverstrekkers app store google play android iphone eigen huisstijl white label hypotheekbond " +
                    " ".join(t for t, _ in HRA_TOOLS)})
        idx.append({"t": "AdviesCoach: een coach die met je meekijkt en meedenkt", "h": "adviescoach/index.html", "c": "AdviesCoach", "k": "kennisbank",
                    "x": COACH_INTRO + " adviescoach advies coach quinn compliancescan compliance scan adviessamenvatting adviesrapport klantprofiel "
                    "afm leidraad eBlinqx hypotheekadvies ai " + " ".join(t + " " + x for t, x in COACH_KORT)})
        idx.append({"t": "Actiefbeheerscan: digitale formulieren voor nazorg en beheer", "h": "actiefbeheerscan/index.html",
                    "c": "Actiefbeheerscan", "k": "kennisbank", "x": ABS_INTRO + " actief beheer scan actiefbeheerscan nazorg klantbeheer "
                    "digitale formulieren webformulieren uitnodigingsmail reminder leads tarieven demo dutch media lab " +
                    " ".join(t + " " + x for t, _, _, x in ABS_FORMULIEREN)})
        idx.append({"t": "MijnHuiszaken: blijf in beeld vanaf de eerste zoekopdracht – het actuele woningaanbod voor jouw klanten", "h": "mijnhuiszaken/index.html", "c": "MijnHuiszaken",
                    "k": "kennisbank", "x": MHZ_INTRO + " woningaanbod NVM makelaar e-mailalerts zoekprofiel woningwaarde woningaanbod op eigen website "
                    "leads tarieven demo mijn huiszaken mijnhuiszaken.nl video promovideo uitleg"})
        idx.append({"t": "Websitetools: rekentools voor op je website", "h": "websitetools/index.html", "c": "Websitetools", "k": "kennisbank",
                    "x": " ".join(g["g"] + " " + " ".join(t["t"] for t in g["tools"]) for g in wt["groepen"]) + " rekentool rekentools website hypotheekbond leads video uitleg"})
    vhf = os.path.join(SRC, "vh-site", "index.json")
    if os.path.exists(vhf):
        for v in json.load(open(vhf, encoding="utf8")):
            d = v.get("datum") or ""
            idx.append({"t": v["titel"], "h": v["url"], "ext": 1, "c": "eBlinqx website › " + v["soort"], "k": "website",
                        "d": fmt_date(date.fromisoformat(d)) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) else "",
                        "x": (v.get("omschrijving") or "") + " " + v.get("tekst", "")})
        idx.append({"t": "Vacatures bij Blinqx", "h": "https://careers.blinqx.tech/", "ext": 1, "c": "eBlinqx website › Over ons",
                    "k": "website", "x": "vacatures vacature werken bij blinqx carrière careers baan solliciteren"})
    for i in downloads_items():
        idx.append({"t": i["t"], "h": "downloads/index.html", "c": "Downloads › " + i["rub"], "k": "overig",
                    "d": i["datum"], "x": i["t"] + " pdf download " + i["rub"]})
    tf = os.path.join(SRC, "academy", "trainingen.json")
    if os.path.exists(tf):
        for t in json.load(open(tf, encoding="utf8"))["trainingen"]:
            idx.append({"t": t["t"], "h": t["url"], "ext": 1, "c": "Trainingen › Blinqx Academy", "k": "video",
                        "x": " ".join(t["meta"] + t["labels"]) + " training cursus opleiding"})
    for m in fastlane_months()[0]:
        for label, pad in FL_PDFS.get(m["slug"], []):
            idx.append({"t": label, "h": pad, "c": "Releasenotes › eBlinqx Hypotheekadvies", "k": "releasenotes",
                        "x": "vooraankondiging release pdf download hypotheekadvies fastlane " + m["label"]})
        idx.append({"t": f'Releasenotes eBlinqx Hypotheekadvies – {m["label"]}', "h": f'releasenotes-hypotheekadvies/{m["slug"]}/index.html',
                    "c": "Releasenotes Hypotheekadvies (Fastlane)", "k": "release", "d": m["label"], "x": m["text"]})
    for k, naam, pad, extern in RN_DIENSTEN:
        if k in ("connect", "hypotheekadvies"):
            continue
        idx.append({"t": f"Releasenotes {naam}", "h": pad + "/index.html", "c": f"Releasenotes {naam}", "k": "release",
                    "x": RN_INTRO.get(k, "") + " releasenotes release updates " + naam})
        for d in rn_overig().get(k, []):
            idx.append({"t": d["titel"], "h": f'{pad}/{d["slug"]}/index.html', "c": f"Releasenotes {naam}", "k": "release",
                        "d": d["datum"], "x": d["text"]})
    for it in elearning_items():
        idx.append({"t": it["t"], "h": "elearning/" + it["slug"] + "/index.html", "c": "E-learning › " + it["prod"], "k": "video",
                    "x": " ".join(st["h"] + " " + st["text"] for st in it["steps"])[:200000] or it["t"]})
    os.makedirs(os.path.join(ROOT, "zoeken"), exist_ok=True)
    with open(os.path.join(ROOT, "zoeken", "zoekindex.js"), "w", encoding="utf8") as fh:
        for r in idx:
            for k in ("t", "c", "x"):
                if r.get(k):
                    r[k] = kluis_tekst(r[k])
        for r_ in idx:
            r_["pr"] = zoek_product(r_)
        idx_js = "window.ZOEKINDEX=" + json.dumps(idx, ensure_ascii=False, separators=(",", ":")) + ";\n"
        synf = os.path.join(TOOLS, "synoniemen.json")
        if os.path.exists(synf):
            idx_js += "window.ZOEKSYN=" + json.dumps(json.load(open(synf, encoding="utf8"))["groepen"], ensure_ascii=False, separators=(",", ":")) + ";\n"
        fh.write(idx_js)
    import hashlib
    idx_v = hashlib.md5(idx_js.encode("utf8")).hexdigest()[:8]
    body = f"""{crumbs(pg, [("Zoeken", None)])}
<main class="subpage searchpage"><div class="wrap">
  <h1 id="sh">Zoeken</h1>
  <div class="sfilters" role="group" aria-label="Filter op soort">
    <button type="button" data-k="" aria-pressed="true">Alles</button>
    <button type="button" data-k="kennisbank" aria-pressed="false">Kennisbank</button>
    <button type="button" data-k="release" aria-pressed="false">Releasenotes</button>
    <button type="button" data-k="nieuws" aria-pressed="false">Nieuws &amp; tips</button>
    <button type="button" data-k="video" aria-pressed="false">Video's &amp; e-learning</button>
    <button type="button" data-k="website" aria-pressed="false">eBlinqx website</button>
  </div>
  <div class="sfilter2">
    <label>Product <select id="fprod"><option value="">Alle producten</option></select></label>
    <label>Datum <select id="fdatum"><option value="">Alle datums</option><option value="30">Afgelopen maand</option><option value="91">Afgelopen 3 maanden</option><option value="365">Afgelopen jaar</option></select></label>
    <label>Sorteren <select id="fsort"><option value="">Meest relevant</option><option value="nieuw">Nieuwste eerst</option></select></label>
  </div>
  <p id="scount" class="meta" aria-live="polite"></p>
  <div class="exlist" id="sres"></div>
  <p><button type="button" id="smore" class="smore" hidden>Toon meer resultaten</button></p>
</div></main>
<script src="zoekindex.js?v={idx_v}"></script>
<script src="zoeken.js?v={asset_versie('zoeken.js')}"></script>"""
    write("zoeken", layout(pg, "Zoeken", body))
    shutil.copy(os.path.join(TOOLS, "zoeken.js"), os.path.join(ROOT, "zoeken", "zoeken.js"))


# Korte versie van het verhaal op /websitetools/ voor de homepage
WT_KORT = [
    ("Meer en betere leads", "Aanvragen komen rechtstreeks in de leadinbox van eBlinqx Connect en/of je mail, inclusief de situatie van de klant."),
    ("Inzicht in je bezoekers", "Zie waar bezoekers mee bezig zijn: lenen, oversluiten, aflossen of verduurzamen."),
    ("Een professionele website", "Actuele rentes en betrouwbare berekeningen wekken vertrouwen."),
    ("Beter gevonden in Google", "Interactieve, actuele inhoud die aansluit op veelgezochte hypotheekvragen."),
    ("Zichtbaar in AI-zoekmachines", "ChatGPT, Gemini en Copilot noemen pagina’s met heldere uitleg en actuele cijfers als bron."),
    ("Klanten blijven betrokken", "Bespaarcheck, aflossen en verduurzamen: een natuurlijke aanleiding voor een vervolggesprek."),
]


MHZ_KORT = [
    ("Realtime woningaanbod", "Je klant ziet direct het nieuwste NVM-aanbod dat past bij zijn zoekwensen, met e-mailalerts."),
    ("Voortdurend in beeld", "Je logo en contactgegevens staan in de omgeving van de klant én in elke e-mailalert."),
    ("Inzicht in zoekgedrag", "Weet eerder dan de markt wie er in beweging komt en neem op het juiste moment contact op."),
    ("Het woningaanbod via je eigen website", "Toon het actuele woningaanbod op de website van je kantoor: woningzoekers zoeken bij jou en blijven bij jou in beeld."),
    ("Ook voor bestaande klanten", "Klanten zien de geschatte waarde van hun woning; wil iemand verhuizen, dan weet jij het als eerste."),
    ("Contact met één klik", "Worden de plannen concreet, dan neemt je klant met één klik contact met je op."),
]


def home_popup(pg):
    """Pop-up op de homepage, per bezoeker maximaal één keer per dag (bronnen/popup.json: inhoud en periode van/tot)."""
    f = os.path.join(SRC, "popup.json")
    if not os.path.exists(f):
        return ""
    c = json.load(open(f, encoding="utf8"))
    if not c.get("actief") or date.today() > date.fromisoformat(c["tot"]) or date.today() < date.fromisoformat(c.get("van", "2000-01-01")):
        return ""
    link = c["link"] if c["link"].startswith("http") else pg.rel(c["link"])
    ext = ' target="_blank" rel="noopener"' if c["link"].startswith("http") else ""
    img = f'<img src="{pg.rel(c["afbeelding"])}" alt="{esc(c.get("afbeelding_alt", ""))}">' if c.get("afbeelding") else ""
    return f"""
<dialog id="dagpopup" class="dagpopup" aria-labelledby="dagpopup-h">
  <button type="button" class="dagpopup-x" aria-label="Sluiten">×</button>
  {img}
  <div class="dagpopup-in">
    {f'<p class="badge-gratis">{esc(c["label"])}</p>' if c.get("label") else ""}
    <h2 id="dagpopup-h">{esc(c["titel"])}</h2>
    <p>{esc(c["tekst"])}</p>
    <p class="btn-row"><a class="btn-out cta" href="{link}"{ext}>{esc(c["knop"])} »</a> <button type="button" class="btn-out dagpopup-sluit">Sluiten</button></p>
  </div>
</dialog>
<script>
(function () {{
  var d = document.getElementById("dagpopup"); if (!d || !d.showModal) return;
  var vandaag = new Date().toISOString().slice(0, 10);
  if (vandaag > "{c["tot"]}" || vandaag < "{c.get("van", "2000-01-01")}") return;
  var sleutel = "dagpopup-gezien";
  try {{ if (localStorage.getItem(sleutel) === vandaag) return; }} catch (e) {{ return; }}
  function dicht() {{ d.close(); }}
  d.querySelector(".dagpopup-x").addEventListener("click", dicht);
  d.querySelector(".dagpopup-sluit").addEventListener("click", dicht);
  d.addEventListener("click", function (e) {{ if (e.target === d) dicht(); }});
  setTimeout(function () {{
    try {{ localStorage.setItem(sleutel, vandaag); }} catch (e) {{}}
    d.showModal();
  }}, 1200);
}})();
</script>"""


def render_home(cats, feeds, pages):
    pg = Page("")

    def link_for(path, fallback_label=None):
        k = norm(BASE + "/" + path + "/")
        p = pages.get(k)
        if p and not p.get("skip"):
            return pg.rel(p["path"]), p["t"]
        return None, fallback_label

    tiles = "".join(
        f'<a class="tile" href="{pg.rel(cat_target(cats, name))}"><svg class="ic"><use href="#i-{icon}"/></svg>{esc(name)}</a>'
        for name, icon in TOP)
    tiles += (f'<a class="tile" href="{pg.rel("elearning")}"><svg class="ic"><use href="#i-cap"/></svg>E-learning</a>'
              f'<a class="tile" href="{pg.rel("video")}"><svg class="ic"><use href="#i-video"/></svg>Video\'s</a>'
              f'<a class="tile" href="{pg.rel("websitetools")}"><svg class="ic"><use href="#i-calc"/></svg>Websitetools</a>'
              f'<a class="tile" href="{pg.rel("mijnhuiszaken")}"><svg class="ic"><use href="#i-home"/></svg>MijnHuiszaken</a>'
              f'<a class="tile" href="{pg.rel("yes-co")}"><svg class="ic"><use href="#i-desktop"/></svg>Makelaar Software</a>'
              f'<a class="tile" href="{pg.rel("tools-voor-vastgoed")}"><svg class="ic"><use href="#i-folder"/></svg>Tools voor vastgoed</a>'
              f'<a class="tile" href="{pg.rel("woningwaarderapport")}"><svg class="ic"><use href="#i-houseval"/></svg>Woningwaarde rapport</a>'
              f'<a class="tile" href="{pg.rel("actiefbeheerscan")}"><svg class="ic"><use href="#i-list"/></svg>Actiefbeheerscan</a>'
              f'<a class="tile" href="{pg.rel("hypotheekrente-app")}"><svg class="ic"><use href="#i-percent"/></svg>Hypotheekrente-app</a>'
              f'<a class="tile" href="{pg.rel("finly-crm")}"><svg class="ic"><use href="#i-crm"/></svg>Finly CRM</a>'
              f'<a class="tile" href="{pg.rel("banking-insurance")}"><svg class="ic"><use href="#i-bank"/></svg>Banking &amp; Insurance</a>'
              f'<a class="tile" href="https://verzekeringhypotheek.blinqx.tech/" target="_blank" rel="noopener"><svg class="ic"><use href="#i-globe"/></svg>Website Blinqx Verzekering &amp; Hypotheek ↗</a>'
              f'<a class="tile" href="{pg.rel("partners")}"><svg class="ic"><use href="#i-partners"/></svg>Partners</a>'
              f'<a class="tile" href="{pg.rel("procesversneller")}"><svg class="ic"><use href="#i-bolt"/></svg>Proces-versneller</a>'
              f'<a class="tile" href="{pg.rel("sites/hypotheekbos-nl")}"><svg class="ic"><use href="#i-tree"/></svg>Hypotheekbos</a>')

    def a(path, label):
        href, _ = link_for(path)
        return f'<a href="{href or "#"}">{label}</a>'

    def latest(feed, n=5):
        items = list(feeds[feed])
        if feed == "Release notes":  # ook nieuwe Connect-releasenotes uit het helpcenter (eigen pagina's)
            dag = lambda x: (x.get("posted") or x.get("updated") or date.min)
            dag2 = lambda x: dag(x).date() if hasattr(dag(x), "date") else dag(x)
            items = sorted(items + [x for x in connect_rn_extra(items) if x.get("int")], key=dag2, reverse=True)
        return "".join(f'<li><a href="{pg.rel(x.get("int") or x["path"])}">{esc(x["t"])} »</a></li>' for x in items[:n])

    nieuws_home = [
        ("webinar-efficient-risicos-inventariseren-met-finly-formulieren", "Webinar: efficiënt risico’s inventariseren met Finly formulieren"),
        ("abn-amro-deelt-hypotheekdata-met-adviseurs-via-hdn", "ABN AMRO deelt hypotheekdata met adviseurs via HDN"),
        ("webinar-haal-meer-uit-je-website-met-rekentools-en-actueel-nieuws", "Webinar: haal meer uit je website met rekentools en actueel nieuws"),
        ("webinar-nieuwe-feature-mytp", "Webinar: met één klik verzekeringen vergelijken met My TP"),
        ("september-terugblik-nieuwe-elements-features", "Webinar: september terugblik nieuwe Elements features"),
    ]
    fl_latest = "".join(f'<li><a href="{pg.rel("releasenotes-hypotheekadvies/" + m["slug"])}">Releasenotes {esc(m["label"])}'
                        f'{f" ({m["count"]} verbeteringen)" if m["count"] else ""} »</a></li>'
                        for m in fastlane_months()[0][:5])
    tips_li = "".join(f'<li><a href="{esc(x["url"])}" target="_blank" rel="noopener">{esc(x["t"])} <span class="date">({fmt_date(x["posted"])})</span> ↗</a></li>'
                      for x in vh_nieuws(VH_TIPS)[:5])
    nieuws_li = "".join((f'<li><a href="{pg.rel(x["int"])}">{esc(x["t"])} <span class="date">({fmt_date(x["posted"])})</span> »</a></li>' if x.get("int") else
                         f'<li><a href="{esc(x["url"])}" target="_blank" rel="noopener">{esc(x["t"])} <span class="date">({fmt_date(x["posted"])})</span> ↗</a></li>')
                        for x in sorted(vh_nieuws() + eigen_nieuws(), key=lambda x: x["posted"], reverse=True)[:5]) or "".join(f'<li>{a(p, esc(l) + " »")}</li>' for p, l in nieuws_home)

    body = f"""<main class="home">
  <div class="wrap">
    <div class="notice">
      <b>In een nieuw jasje - gezamenlijke look &amp; feel</b>
      De labels van Blinqx Verzekering &amp; Hypotheek krijgen steeds meer het Blinqx-jasje. Zo wordt ook visueel duidelijker dat we vanuit dezelfde organisatie werken, en dat al deze labels bij elkaar horen. Je merkt het al als je onze kantoren bezoekt, en nu ook op deze website.
    </div>

    <h2>Kennisbank</h2>
    <div class="btn-row">
      {a("kennisbank/nieuwe-gebruiker-aanvragen", "Nieuwe gebruiker aanvragen").replace("<a ", '<a class="btn-out" ', 1)}
      {a("kennisbank/gebruiker-opzeggen", "Gebruiker opzeggen").replace("<a ", '<a class="btn-out" ', 1)}
      <a class="btn-out" href="{pg.rel('elearning')}">E-learning</a>
    </div>
    <div class="tiles">{tiles}</div>

    {home_popup(pg)}
    <h2 class="home-wistje">Wist je dat:</h2>
    <section class="home-wt" aria-labelledby="home-wt-h">
      <h2 id="home-wt-h">Websitetools: meer leads uit je eigen website</h2>
      <p>Een hypotheek begint online. Met 22 rekentools op de website van je kantoor berekenen bezoekers zelf hun maximale hypotheek, maandlasten of de actuele rentes, en ben jij het kantoor dat ze als eerste verder helpt.</p>
      <div class="wtwhys">{"".join(f'<div class="wtwhy"><h3>{esc(t)}</h3><p>{esc(x)}</p></div>' for t, x in WT_KORT)}</div>
      <p class="home-wt-cta btn-row"><a class="btn-out cta" href="{pg.rel('websitetools')}">Bekijk de rekentools en lees meer »</a>
        <a class="btn-out" href="{pg.rel('websitetools')}#video">▶ Bekijk de video</a></p>
      <p class="home-wt-note">De uitkomsten van de rekentools zijn indicatief en geen advies.</p>
      {ook_interessant(pg, "wt")}
    </section>
    <section class="home-wt" id="home-mhz" aria-labelledby="home-mhz-h" hidden>
      <h2 id="home-mhz-h">MijnHuiszaken: blijf in beeld vanaf de eerste zoekopdracht – het actuele woningaanbod voor jouw klanten</h2>
      <p>Meer dan de helft van de mensen die je website bezoeken, oriënteert zich al op de woningmarkt. Met MijnHuiszaken (Mijn Huiszaken) geef je ze realtime woningaanbod in een eigen omgeving met jouw naam, en bouw je een voorsprong op ten opzichte van andere hypotheekadviseurs.</p>
      <div class="wtwhys">{"".join(f'<div class="wtwhy"><h3>{esc(t)}</h3><p>{esc(x)}</p></div>' for t, x in MHZ_KORT)}</div>
      <p class="home-wt-cta btn-row"><a class="btn-out cta" href="{pg.rel('mijnhuiszaken')}">Bekijk MijnHuiszaken en lees meer »</a>
        <a class="btn-out" href="{pg.rel('mijnhuiszaken')}#video">▶ Bekijk de video</a></p>
      {ook_interessant(pg, "mhz")}
    </section>
    <section class="home-wt" id="home-coach" aria-labelledby="home-coach-h" hidden>
      <p class="badge-gratis">Tot 1-2-2027 gratis proberen</p>
      <h2 id="home-coach-h">AdviesCoach: een coach die met je meekijkt en meedenkt</h2>
      <p>Meer overzicht, meer controle, minder uitzoek- en herstelwerk. AdviesCoach werkt automatisch mee in je dossier in eBlinqx Hypotheekadvies: het signaleert tijdens het gesprek mogelijke fouten, jij oordeelt, en aan het eind ligt de adviessamenvatting al klaar.</p>
      <div class="wtwhys">{"".join(f'<div class="wtwhy"><h3>{esc(t)}</h3><p>{esc(x)}</p></div>' for t, x in COACH_KORT)}</div>
      <p class="home-wt-cta btn-row"><a class="btn-out cta" href="{pg.rel('adviescoach')}">Bekijk AdviesCoach en lees meer »</a></p>
      <p class="home-wt-note">Jij blijft eigenaar van het advies.</p>
      {ook_interessant(pg, "coach")}
    </section>
    <section class="home-wt" id="home-pv" aria-labelledby="home-pv-h" hidden>
      <p class="badge-gratis">Besparen met brondata</p>
      <h2 id="home-pv-h">Start met besparen met de Procesversneller</h2>
      <p><strong>Hypotheekdossiers compleet met brondata, zonder handmatig werk.</strong></p>
      <p>Klanten leveren hun brongegevens digitaal aan via de Blinqx Ockto Proces&shy;versneller; jij laadt ze met een paar klikken in eBlinqx. Eén brondataleverancier, volledig geïntegreerd in je software.</p>
      <p class="home-wt-cta btn-row"><a class="btn-out cta" href="https://verzekeringhypotheek.blinqx.tech/oplossingen/procesversneller" target="_blank" rel="noopener">Bepaal snel jouw besparing »</a>
        <a class="btn-out" href="{pg.rel('procesversneller')}">Meer over de Procesversneller</a></p>
      {ook_interessant(pg, "pv")}
    </section>
    <script type="application/ld+json">{json.dumps({"@context": "https://schema.org", "@type": "ItemList", "name": "Uitgelichte oplossingen voor adviseurs",
        "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "url": SITE_URL + u, "description": o}
                            for i, (n, u, o) in enumerate([
                                ("Websitetools: rekentools voor je website", "websitetools/", "Rekentools op de website van je kantoor voor meer en betere leads."),
                                ("MijnHuiszaken: het actuele woningaanbod voor jouw klanten", "mijnhuiszaken/", MHZ_INTRO),
                                ("AdviesCoach: een coach die met je meekijkt en meedenkt", "adviescoach/", COACH_INTRO),
                                ("Procesversneller: hypotheekdossiers compleet met brondata", "procesversneller/",
                                 "Klanten leveren hun brongegevens digitaal aan via de Blinqx Ockto Procesversneller; jij laadt ze met een paar klikken in eBlinqx.")])]},
        ensure_ascii=False).replace("</", "<\\/")}</script>
    <script>
    /* Afwisselen bij elk bezoek aan de homepage: Websitetools, MijnHuiszaken, AdviesCoach en Procesversneller (zonder JavaScript: Websitetools). */
    (function () {{
      var volg = ["wt", "mhz", "coach", "pv"], laatst = null, keus;
      try {{ laatst = localStorage.getItem("homeblok-laatst"); }} catch (e) {{}}
      var kans = volg.filter(function (k) {{ return k !== laatst; }});
      keus = kans[Math.floor(Math.random() * kans.length)];
      try {{ localStorage.setItem("homeblok-laatst", keus); }} catch (e) {{}}
      if (keus !== "wt") {{
        var wt = document.querySelector('section.home-wt[aria-labelledby="home-wt-h"]'), ander = document.getElementById("home-" + keus);
        if (wt && ander) {{ wt.hidden = true; ander.hidden = false; }}
      }}
    }})();
    </script>

    <h2>Actualiteiten</h2>
    <div class="news-bars">
      {a("header-op-maat", "Meer informatie in de header van een dossier? Kan geregeld worden! »").replace("<a ", '<a class="bar" ', 1)}
      {a("maak-een-overzichtelijke-rapportage-met-deze-persoonlijke-filters", "Maak een overzichtelijke rapportage met deze persoonlijke filters »").replace("<a ", '<a class="bar" ', 1)}
      {a("aanspreekvorm", "Uw, jouw, jullie? Met deze instelling gaat het vanzelf goed »").replace("<a ", '<a class="bar" ', 1)}
    </div>

    <h2>Nieuws &amp; Tips</h2>
    <div class="nt">
      <div class="tabs" role="tablist" aria-label="Nieuws en tips">
        <button role="tab" id="tab-nieuws" aria-controls="p-nieuws" aria-selected="true">Nieuwsberichten</button>
        <button role="tab" id="tab-release" aria-controls="p-release" aria-selected="false" tabindex="-1">Releasenotes Connect</button>
        <button role="tab" id="tab-fl" aria-controls="p-fl" aria-selected="false" tabindex="-1">Releasenotes Hypotheekadvies</button>
        <button role="tab" id="tab-tips" aria-controls="p-tips" aria-selected="false" tabindex="-1">Tips</button>
      </div>
      <div>
        <section class="panel" id="p-nieuws" role="tabpanel" aria-labelledby="tab-nieuws">
          <h3>Laatste 5 nieuwsberichten</h3>
          <ul>{nieuws_li}<li class="all"><a href="{pg.rel('nieuws')}">Alle nieuwsberichten »</a></li></ul>
        </section>
        <section class="panel" id="p-release" role="tabpanel" aria-labelledby="tab-release" hidden>
          <h3>Laatste 5 releasenotes eBlinqx Connect</h3>
          <ul>{latest("Release notes")}<li class="all"><a href="{pg.rel('releasenotes')}">Alle releasenotes Connect »</a></li></ul>
        </section>
        <section class="panel" id="p-fl" role="tabpanel" aria-labelledby="tab-fl" hidden>
          <h3>Laatste 5 releasenotes eBlinqx Hypotheekadvies</h3>
          <ul>{fl_latest}<li class="all"><a href="{pg.rel('releasenotes-hypotheekadvies')}">Alle releasenotes Hypotheekadvies »</a></li></ul>
        </section>
        <section class="panel" id="p-tips" role="tabpanel" aria-labelledby="tab-tips" hidden>
          <h3>Laatste 5 tips</h3>
          <ul>{tips_li or latest("Tips")}<li class="all"><a href="{pg.rel('tips')}">Alle tips »</a></li></ul>
        </section>
      </div>
    </div>
  </div>
</main>
<script>
  const tabs = [...document.querySelectorAll('[role="tab"]')];
  function select(tab){{
    tabs.forEach(t => {{
      const on = t === tab;
      t.setAttribute("aria-selected", on);
      t.tabIndex = on ? 0 : -1;
      document.getElementById(t.getAttribute("aria-controls")).hidden = !on;
    }});
  }}
  tabs.forEach((t, i) => {{
    t.addEventListener("click", () => select(t));
    t.addEventListener("keydown", e => {{
      const d = {{ArrowDown:1, ArrowRight:1, ArrowUp:-1, ArrowLeft:-1}}[e.key];
      if (!d) return;
      e.preventDefault();
      const n = tabs[(i + d + tabs.length) % tabs.length];
      n.focus(); select(n);
    }});
  }});
</script>"""
    write("index.html", layout(pg, "", body, ""))


def fmt_dur(d):
    if not d:
        return ""
    d = int(d)
    return f"{d // 3600}:{d % 3600 // 60:02d}:{d % 60:02d}" if d >= 3600 else f"{d // 60}:{d % 60:02d}"


VIDEO_EXTRA = [  # eigen video's die op een productpagina staan
    {"id": "mijnhuiszaken-promo", "mp4": "bronnen/mijnhuiszaken/mijnhuiszaken-promo.mp4", "poster": "bronnen/mijnhuiszaken/mijnhuiszaken-promo.webp",
     "t": "MijnHuiszaken voor hypotheekadviseurs", "d": 186, "ch": "MijnHuiszaken", "groep": "Productvideo's", "pagina": ("mijnhuiszaken", "MijnHuiszaken"),
     "beschrijving": "Altijd in beeld vanaf de eerste zoekopdracht. In drie minuten zie je hoe MijnHuiszaken werkt voor hypotheekadviseurs: "
                     "één klantomgeving gekoppeld aan jouw naam, realtime NVM-woningaanbod voor je klanten, je eigen logo in hun omgeving en "
                     "in de e-mailalerts, de klantreis tijdens de oriëntatie en de tarieven (€ 79 per maand voor 1.000 klanten, € 350 eenmalig)."},
    {"id": "rekentools-video", "mp4": "bronnen/websitetools/rekentools-video.mp4", "poster": "bronnen/websitetools/rekentools-video.webp",
     "t": "Rekentools voor op de website van de adviseur", "d": 156, "ch": "Blinqx Verzekering & Hypotheek", "groep": "Productvideo's",
     "pagina": ("websitetools", "Websitetools"),
     "beschrijving": "Een compleet pakket rekentools van Blinqx voor de website van je kantoor, gekoppeld aan eBlinqx. De video laat per "
                     "categorie zien welke tools er zijn: hypotheek berekenen (maximale hypotheek, maandlasten, kan ik deze woning kopen?), "
                     "aflossen en besparen, woning en verduurzamen, en klantinzicht. De uitkomsten zijn indicatief en geen advies."},
]
VIDEO_BESCHRIJVING = {  # eigen omschrijving waar YouTube er geen (bruikbare) heeft
    "kassa-2016": "Fragment uit het consumentenprogramma Kassa (BNNVARA, 2016) over te dure premies voor overlijdensrisicoverzekeringen. "
                  "Namens de Nationale Hypotheekbond schuiven Jos van Driesum, Wouter Abbink en Jeroen Oversteegen aan.",
    "gouden-lotus-2018": "De Nationale Hypotheekbond won in 2018 de Gouden Lotus. Jos van Driesum nam de prijs in ontvangst en vertelt erover.",
    "quinn-mail-90s": "In 90 seconden zie je hoe je Quinn Mail gebruikt in eBlinqx: een e-mail openen, met AI een antwoord laten opstellen, "
                      "een taak aanmaken vanuit de mail en de mail koppelen aan het dossier.",
}
STOP = set("de het een en van in op met voor naar je jouw u uw hoe wat is bij aan te over of dat deze die zo ook als door om tot "
           "maak ik wij we elements faster forward eblinqx connect video uitleg nieuw nieuwe".split())


def video_lijst():
    """Alle video's met een eigen pagina: tools/videos.json (+ meta) en VIDEO_EXTRA. Slugs zijn stabiel en uniek."""
    meta_f = os.path.join(TOOLS, "video_meta.json")
    meta = json.load(open(meta_f, encoding="utf8")) if os.path.exists(meta_f) else {}
    uit, gezien = [], set()
    alle = [dict(v, groep=g["group"]) for g in json.load(open(os.path.join(TOOLS, "videos.json"), encoding="utf8")) for v in g["videos"]]
    for v in alle + [dict(v) for v in VIDEO_EXTRA]:
        m = meta.get(v["id"], {})
        import unicodedata
        slug = slugify(unicodedata.normalize("NFKD", v["t"]).encode("ascii", "ignore").decode())
        if slug in gezien:
            slug = (slug[:48] + "-" + slugify(v["id"]))[:60]
        gezien.add(slug)
        tekst = VIDEO_BESCHRIJVING.get(v["id"]) or v.get("beschrijving") or m.get("beschrijving", "")
        tekst = re.sub(r"https?://\S+", "", tekst)
        tekst = "\n".join(l.strip() for l in tekst.split("\n") if l.strip() and not re.match(r"^(#|Meer (info|informatie)|Kijk op|Bezoek|Volg ons)", l.strip(), re.I))
        tekst = re.sub(r"\s*#\w+", "", tekst).strip()
        if len(tekst) < 40:
            tekst = (f"{v['t']}: een video van {v.get('ch') or 'Blinqx'} uit de rubriek ‘{v['groep']}’ op de supportsite van "
                     "eBlinqx Connect (voorheen Faster Forward Elements).")
        uit.append(dict(v, slug=slug, tekst=tekst[:900], datum=m.get("datum") or v.get("datum") or "",
                        duur=m.get("duur") or v.get("d") or 0))
    return uit


def gerelateerd(v, artikelen):
    woorden = {w for w in re.findall(r"[a-zà-ÿ]{4,}", (v["t"] + " " + v.get("x", "")).lower()) if w not in STOP}
    if not woorden:
        return []
    score = []
    for p in artikelen:
        tw = {w for w in re.findall(r"[a-zà-ÿ]{4,}", p["t"].lower()) if w not in STOP}
        n = len(woorden & tw)
        if n >= 2 or (n == 1 and len(tw) <= 2):
            score.append((n, p))
    score.sort(key=lambda x: (-x[0], len(x[1]["t"])))
    return [p for _, p in score[:3]]


def render_videopaginas(pages):
    artikelen = [p for p in pages.values() if not p.get("skip") and p.get("role") == "article" and p["path"].startswith("kennisbank/")]
    for v in video_lijst():
        pg = Page("video/" + v["slug"])
        groot = f"bronnen/video/groot/{v['id']}.jpg"
        bron = v.get("poster") or (groot if os.path.exists(os.path.join(ROOT, groot)) else f"assets/video/{v['id']}.jpg")
        thumb, thumb_abs = pg.rel(bron), SITE_URL + bron
        if v.get("mp4"):
            speler = (f'<div class="vplayer"><video controls preload="none" playsinline poster="{thumb}" width="1280" height="720">'
                      f'<source src="{pg.rel(v["mp4"])}" type="video/mp4"></video></div>')
            ld_extra = {"contentUrl": SITE_URL + v["mp4"]}
            extern = ""
        elif v.get("vimeo"):
            speler = (f'<div class="vplayer frame" data-vimeo="{esc(v["vimeo"])}"><img src="{thumb}" alt="" loading="lazy">'
                      f'<button class="play" type="button" aria-label="Speel {esc(v["t"])} af"><svg class="ic"><use href="#i-play"/></svg></button></div>')
            ld_extra = {"embedUrl": f"https://player.vimeo.com/video/{v['vimeo']}"}
            extern = f'<a href="https://vimeo.com/{esc(v["vimeo"])}" target="_blank" rel="noopener">Bekijk op Vimeo ↗</a>'
        elif v.get("url"):
            speler = (f'<div class="vplayer frame"><a href="{esc(v["url"])}" target="_blank" rel="noopener"><img src="{thumb}" alt="" loading="lazy">'
                      f'<span class="play"><svg class="ic"><use href="#i-play"/></svg></span></a></div>')
            ld_extra = {"embedUrl": v["url"]}
            extern = f'<a href="{esc(v["url"])}" target="_blank" rel="noopener">Bekijk de replay op WebinarGeek ↗</a>'
        else:
            speler = (f'<div class="vplayer frame" data-yt="{esc(v["id"])}"><img src="{thumb}" alt="" loading="lazy">'
                      f'<button class="play" type="button" aria-label="Speel {esc(v["t"])} af"><svg class="ic"><use href="#i-play"/></svg></button></div>')
            ld_extra = {"embedUrl": f"https://www.youtube-nocookie.com/embed/{v['id']}"}
            extern = f'<a href="https://www.youtube.com/watch?v={esc(v["id"])}" target="_blank" rel="noopener">Bekijk op YouTube ↗</a>'
        meta = " · ".join(x for x in (v.get("ch"), fmt_dur(v["duur"]) if v["duur"] else "",
                                      fmt_date(date.fromisoformat(v["datum"])) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v["datum"]) else "") if x)
        alineas = "".join(f"<p>{esc(a)}</p>" for a in v["tekst"].split("\n") if a.strip())
        rel = gerelateerd(v, artikelen)
        lees = ""
        if v.get("pagina"):
            lees += f'<li><a href="{pg.rel(v["pagina"][0])}">{esc(v["pagina"][1])}</a></li>'
        lees += "".join(f'<li><a href="{pg.rel(p["path"])}">{esc(p["t"])}</a></li>' for p in rel)
        ld = {"@context": "https://schema.org", "@type": "VideoObject", "name": v["t"], "description": v["tekst"][:500],
              "thumbnailUrl": thumb_abs, "uploadDate": v["datum"] or "2026-11-04", "inLanguage": "nl-NL"}
        if v["duur"]:
            ld["duration"] = f"PT{int(v['duur']) // 60}M{int(v['duur']) % 60}S"
        ld.update(ld_extra)
        body = f"""{crumbs(pg, [("Video's", "video"), (v["t"], None)])}
<main class="subpage vpagina"><div class="wrap">
  <h1>{esc(v["t"])}</h1>
  <p class="meta">{esc(meta)}{" · " + extern if extern else ""}</p>
  {speler}
  <div class="vtekst">{alineas}</div>
  {f'<h2 class="wth">Lees ook</h2><ul>{lees}</ul>' if lees else ""}
  <p><a href="{pg.rel("video")}#v-{esc(v["id"])}">← Alle video's</a> · rubriek: {esc(v["groep"])}</p>
</div></main>
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False).replace("</", "<\\\\/")}</script>
<script>
document.addEventListener("click", e => {{
  const b = e.target.closest("[data-yt] .play, [data-vimeo] .play"); if (!b) return;
  const f = b.closest("[data-yt], [data-vimeo]");
  f.innerHTML = f.dataset.vimeo
    ? `<iframe src="https://player.vimeo.com/video/${{f.dataset.vimeo}}?autoplay=1&dnt=1" title="Video" allow="autoplay; fullscreen; picture-in-picture" allowfullscreen></iframe>`
    : `<iframe src="https://www.youtube-nocookie.com/embed/${{f.dataset.yt}}?autoplay=1&rel=0" title="Video" allow="autoplay; encrypted-media; picture-in-picture" allowfullscreen></iframe>`;
}});
</script>"""
        write("video/" + v["slug"], layout(pg, f"{v['t']} (video)", body, None, v["tekst"]))


def render_video():
    pg = Page("video")
    groups = json.load(open(os.path.join(TOOLS, "videos.json"), encoding="utf8"))
    vl = {v["id"]: v for v in video_lijst()}
    vslug = {k: v["slug"] for k, v in vl.items()}
    for g in groups:  # nieuwste eerst; video's zonder bekende datum achteraan
        g["videos"].sort(key=lambda v: vl[v["id"]]["datum"] or "0000", reverse=True)
    groups.sort(key=lambda g: max((vl[v["id"]]["datum"] or "0000") for v in g["videos"]), reverse=True)
    el = [l.rstrip("\n").split("|") for l in open(os.path.join(TOOLS, "elearning.txt"), encoding="utf8")
          if l.strip() and not l.startswith("#")]
    cards = []
    for label, url, title, pw in el:
        t = re.sub(r"^eBlinqx Connect:\s*", "", title).rstrip(".") or label
        t = t[:1].upper() + t[1:]
        prod = "eBlinqx Hypotheekadvies" if "Hypotheekadvies" in title else ("eBlinqx Connect" if title else "eBlinqx Advies")
        yt = re.search(r"youtu\.be/([\w-]+)", url)
        thumb = (f'<img src="{pg.rel("assets/video/" + yt.group(1) + ".jpg")}" alt="" loading="lazy">' if yt
                 else '<span class="el-ic"><svg class="ic"><use href="#i-desktop"/></svg></span>')
        cards.append(
            f'<div class="video el"><a class="frame" href="{esc(url)}" target="_blank" rel="noopener">{thumb}'
            f'<span class="play"><svg class="ic"><use href="#i-play"/></svg></span></a>'
            f'<h3><a href="{esc(url)}" target="_blank" rel="noopener">{esc(t)}</a></h3>'
            f'<p>{esc(prod)} · {"interactieve demo" if not yt else "video"}{f" · wachtwoord: <b>{esc(pw)}</b>" if pw else ""}</p></div>')
    sections = [f'<p class="note">Op zoek naar de interactieve instructies? Die staan op de pagina <a href="{pg.rel("elearning")}">E-learning</a>. '
                f'Alle instructievideo\'s van FinRust vind je op <a href="{pg.rel("video/finrust")}">FinRust-video\'s</a>.</p>']
    for g in groups:
        vs = []
        for v in g["videos"]:
            dt = vl[v["id"]]["datum"]
            meta = " · ".join(x for x in (v.get("ch"), fmt_dur(v.get("d") or vl[v["id"]]["duur"]),
                                          fmt_date(date.fromisoformat(dt)) if len(dt) == 10 else dt) if x)
            thumb = pg.rel(f'assets/video/{v["id"]}.jpg')
            if v.get("mp4"):
                vs.append(f'<div class="video" id="v-{esc(v["id"])}"><div class="frame"><video controls preload="none" playsinline poster="{thumb}" '
                          f'aria-label="{esc(v["t"])}"><source src="{pg.rel(v["mp4"])}" type="video/mp4"></video></div>'
                          f'<h3><a href="{pg.rel("video/" + vslug[v["id"]])}">{esc(v["t"])}</a></h3><p>{esc(meta)}</p></div>')
            elif v.get("vimeo"):
                vs.append(f'<div class="video" id="v-{esc(v["id"])}"><div class="frame" data-vimeo="{esc(v["vimeo"])}"><img src="{thumb}" alt="" loading="lazy">'
                          f'<button class="play" type="button" aria-label="Speel {esc(v["t"])} af"><svg class="ic"><use href="#i-play"/></svg></button></div>'
                          f'<h3><a href="{pg.rel("video/" + vslug[v["id"]])}">{esc(v["t"])}</a></h3><p>{esc(meta)}</p></div>')
            elif v.get("url"):
                vs.append(f'<div class="video" id="v-{esc(v["id"])}"><a class="frame" href="{esc(v["url"])}" target="_blank" rel="noopener"><img src="{thumb}" alt="" loading="lazy">'
                          f'<span class="play"><svg class="ic"><use href="#i-play"/></svg></span></a>'
                          f'<h3><a href="{pg.rel("video/" + vslug[v["id"]])}">{esc(v["t"])}</a></h3><p>{esc(meta)}</p></div>')
            else:
                vs.append(f'<div class="video" id="v-{esc(v["id"])}"><div class="frame" data-yt="{esc(v["id"])}"><img src="{thumb}" alt="" loading="lazy">'
                          f'<button class="play" type="button" aria-label="Speel {esc(v["t"])} af"><svg class="ic"><use href="#i-play"/></svg></button></div>'
                          f'<h3><a href="{pg.rel("video/" + vslug[v["id"]])}">{esc(v["t"])}</a></h3><p>{esc(meta)}</p></div>')
        sections.append(f'<section class="vgroup"><h2>{esc(g["group"])}</h2><div class="vgrid">{"".join(vs)}</div></section>')
    body = f"""{crumbs(pg, [("Video's", None)])}
<main class="subpage"><div class="wrap">
  <h1>Video's</h1>
  <nav class="kanalen" aria-label="Videokanalen">
    <p><strong>Onze kanalen:</strong></p>
    <div class="wtbtns">
      <a class="wtbtn" href="https://www.youtube.com/@BlinqxVerzekeringHypotheek" target="_blank" rel="noopener">YouTube: Blinqx Verzekering &amp; Hypotheek ↗</a>
      <a class="wtbtn" href="https://www.youtube.com/@Blinqx" target="_blank" rel="noopener">YouTube: Blinqx ↗</a>
      <a class="wtbtn" href="https://www.youtube.com/@FasterForwardTV" target="_blank" rel="noopener">YouTube: FasterForwardTV ↗</a>
      <a class="wtbtn" href="https://www.youtube.com/@FFWDelements" target="_blank" rel="noopener">YouTube: FFWD Elements ↗</a>
    </div>
    <p><strong>Partners:</strong></p>
    <div class="wtbtns">
      <a class="wtbtn" href="{pg.rel("video/finrust")}">FinRust: alle video's op deze site</a>
      <a class="wtbtn" href="https://www.youtube.com/@FinRust" target="_blank" rel="noopener">YouTube: FinRust ↗</a>
      <a class="wtbtn" href="https://www.youtube.com/@nationalehypotheekbond4615" target="_blank" rel="noopener">YouTube: Nationale Hypotheekbond ↗</a>
      <a class="wtbtn" href="https://vimeo.com/user93926830" target="_blank" rel="noopener">Vimeo: Nationale Hypotheekbond ↗</a>
    </div>
  </nav>
  <p class="lead">Instructievideo's, webinars en presentaties over Faster Forward Elements en eBlinqx. Video's worden pas van YouTube of Vimeo geladen als je op afspelen klikt.</p>
  {"".join(sections)}
</div></main>
<script>
document.addEventListener("click", e => {{
  const b = e.target.closest("[data-yt] .play, [data-vimeo] .play");
  if (!b) return;
  const f = b.closest("[data-yt], [data-vimeo]");
  f.innerHTML = f.dataset.vimeo
    ? `<iframe src="https://player.vimeo.com/video/${{f.dataset.vimeo}}?autoplay=1&dnt=1" title="Video" allow="autoplay; fullscreen; picture-in-picture" allowfullscreen></iframe>`
    : `<iframe src="https://www.youtube-nocookie.com/embed/${{f.dataset.yt}}?autoplay=1&rel=0" title="Video" allow="autoplay; encrypted-media; picture-in-picture" allowfullscreen></iframe>`;
}});
</script>"""
    write("video", layout(pg, "Video's", body))


ELEARN_DIR = os.path.join(SRC, "elearning")


def elearning_items():
    """E-learnings uit tools/elearning.txt, aangevuld met de uitgelezen stappen (bronnen/elearning/<id>/stappen.json)."""
    items = []
    for l in open(os.path.join(TOOLS, "elearning.txt"), encoding="utf8"):
        if not l.strip() or l.startswith("#"):
            continue
        label, url, title, pw = l.rstrip("\n").split("|")
        t = re.sub(r"^eBlinqx Connect:\s*", "", title).rstrip(".") or label
        t = t[:1].upper() + t[1:]
        yt = re.search(r"youtu\.be/([\w-]+)", url)
        sid = url.rstrip("/").split("/")[-1]
        prod = "eBlinqx Hypotheekadvies" if "Hypotheekadvies" in title else ("eBlinqx Connect" if title else "eBlinqx Advies")
        it = {"t": t, "url": url, "id": sid, "yt": yt.group(1) if yt else None, "prod": prod, "pw": pw,
              "slug": slugify(t), "steps": []}
        f = os.path.join(ELEARN_DIR, sid, "stappen.json")
        if os.path.exists(f):
            data = json.load(open(f, encoding="utf8"))
            prev = None
            for st in data["steps"]:
                img = None
                if st.get("page") and st["page"] != prev and os.path.exists(os.path.join(ELEARN_DIR, sid, st["page"] + ".webp")):
                    img = f'bronnen/elearning/{sid}/{st["page"]}.webp'
                prev = st.get("page") or prev
                it["steps"].append({"h": st.get("title", ""), "html": st.get("html", ""), "img": img,
                                    "flow": st.get("flow", ""), "text": html.unescape(re.sub(r"<[^>]+>", " ", st.get("html", "")))})
        items.append(it)
    return items


def render_elearning():
    items = elearning_items()
    pg = Page("elearning")
    cards = []
    for it in items:
        first_img = next((st["img"] for st in it["steps"] if st["img"]), None)
        thumb = (pg.rel(first_img) if first_img else
                 pg.rel(f'assets/video/{it["yt"]}.jpg') if it["yt"] else "")
        n = f'{len(it["steps"])} stappen' if it["steps"] else ("video" if it["yt"] else "interactieve demo")
        cards.append(
            f'<div class="video el"><a class="frame" href="{pg.rel("elearning/" + it["slug"])}">'
            f'{f"<img src=\"{thumb}\" alt=\"\" loading=\"lazy\">" if thumb else ""}'
            f'<span class="play"><svg class="ic"><use href="#i-play"/></svg></span></a>'
            f'<h3><a href="{pg.rel("elearning/" + it["slug"])}">{esc(it["t"])}</a></h3>'
            f'<p>{esc(it["prod"])} · {n}</p></div>')
    body = f"""{crumbs(pg, [("E-learning", None)])}
<main class="subpage"><div class="wrap">
  <h1>E-learning</h1>
  <p class="lead">Interactieve instructies per onderwerp: klik je stap voor stap door de software, of lees de stappen rustig na op de pagina van de e-learning. Zie ook de <a href="{pg.rel('video')}">video's</a>.</p>
  <div class="vgrid elgrid">{"".join(cards)}</div>
</div></main>"""
    write("elearning", layout(pg, "E-learning", body, "elearning", "Interactieve e-learnings voor eBlinqx Connect en eBlinqx Hypotheekadvies."))

    for it in items:
        path = "elearning/" + it["slug"]
        pg = Page(path)
        if it["yt"]:
            demo = (f'<div class="video demo"><div class="frame" data-yt="{esc(it["yt"])}"><img src="{pg.rel("assets/video/" + it["yt"] + ".jpg")}" alt="">'
                    f'<button class="play" type="button" aria-label="Video afspelen"><svg class="ic"><use href="#i-play"/></svg></button></div></div>')
        else:
            demo_url = f'https://blinqx.storylane.io/demo/{it["id"]}?embed=inline'
            fi = next((st["img"] for st in it["steps"] if st["img"]), None)
            first = pg.rel(fi) if fi else ""
            demo = (f'<div class="video demo"><div class="frame" data-sl="{esc(demo_url)}">'
                    f'{f"<img src=\"{first}\" alt=\"\">" if first else ""}'
                    f'<button class="play" type="button" aria-label="Start de interactieve e-learning"><svg class="ic"><use href="#i-play"/></svg><span>Start de interactieve e-learning</span></button></div>'
                    f'<p><a href="{esc(it["url"])}" target="_blank" rel="noopener">Open in een nieuw tabblad</a>'
                    f'{f" · wachtwoord: <b>{esc(it["pw"])}</b>" if it["pw"] else ""}</p></div>')
        steps = ""
        if it["steps"]:
            parts, flow = [], None
            flows = {st["flow"] for st in it["steps"]}
            for i, st in enumerate(it["steps"], 1):
                if len(flows) > 1 and st["flow"] != flow:
                    flow = st["flow"]
                    parts.append(f'<li class="sflow"><h2 id="{slugify(flow)}">{esc(flow)}</h2></li>')
                shot = (f'<a class="sshot" href="{pg.rel(st["img"])}" target="_blank" rel="noopener"><img src="{pg.rel(st["img"])}" alt="Scherm bij stap {i}" loading="lazy"></a>'
                        if st["img"] else "")
                parts.append(f'<li id="stap-{i}"><h3><span class="snum">Stap {i}</span>{esc(st["h"])}</h3>{st["html"]}{shot}</li>')
            steps = f'<h2 id="stappen">Alle stappen</h2><ol class="steps">{"".join(parts)}</ol>'
        others = "".join(f'<li><a href="{pg.rel("elearning/" + o["slug"])}">{esc(o["t"])}</a></li>' for o in items if o is not it)
        meta = f'{esc(it["prod"])} · {"video" if it["yt"] else "interactieve demo"}{f" · {len(it["steps"])} stappen" if it["steps"] else ""}'
        body = f"""{crumbs(pg, [("E-learning", "elearning"), (it["t"], None)])}
<main class="article"><div class="wrap cols">
  <article>
    <h1>{esc(it["t"])}</h1>
    <p class="meta">{meta}</p>
    {demo}
    <div class="content">{steps}</div>
  </article>
  <aside class="related"><h2>Andere e-learnings:</h2><ul>{others}</ul></aside>
</div></main>
<script>
document.addEventListener("click", e => {{
  const b = e.target.closest(".play");
  const f = b && b.closest("[data-sl],[data-yt]");
  if (!f) return;
  const src = f.dataset.sl || `https://www.youtube-nocookie.com/embed/${{f.dataset.yt}}?autoplay=1&rel=0`;
  f.innerHTML = `<iframe src="${{src}}" title="E-learning" allow="autoplay; fullscreen; clipboard-write; encrypted-media; picture-in-picture" allowfullscreen></iframe>`;
}});
</script>"""
        write(path, layout(pg, it["t"], body, "elearning", f'E-learning {it["prod"]}: {it["t"]}'))


FL_DIR = os.path.join(SRC, "fastlane")
FL_BASE = "https://fastlane.hypotheekbond.nl"
FL_TITLE = "Releasenotes eBlinqx Hypotheekadvies (Fastlane)"


def fastlane_months():
    """Releasenotes per maand uit bronnen/fastlane/releasenotes-<jaar>.html (fastlane.hypotheekbond.nl)."""
    from urllib.parse import urljoin
    out, intro = [], ""
    for f in sorted(glob.glob(os.path.join(FL_DIR, "releasenotes-20*.html")), reverse=True):
        year = re.search(r"(\d{4})", os.path.basename(f)).group(1)
        doc = open(f, encoding="utf8").read()
        if not intro:
            m = re.search(r'<div class="heading-1 dark">[^<]*</div>\s*<div class="text-3 dark">(.*?)</div>', doc, re.S)
            intro = html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip() if m else ""
        acc = doc[doc.find('<div class="accordion">'):]
        for head, box in re.findall(r'<article>\s*<div class="handler[^"]*">(.*?)</div>\s*<div class="box listener">(.*?)</article>', acc, re.S):
            head = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", head))).strip()
            mm = re.match(r"(\w+)\s+(\d{4})", head)
            month = MONTHS.get(mm.group(1).lower()) if mm else None
            cnt = re.search(r"\((\d+)\s*verbetering", head)
            box = re.sub(r'(href|src|srcset)="(/[^"]*)"', lambda m: f'{m.group(1)}="{urljoin(FL_BASE, m.group(2))}"', box)
            box = re.sub(r'<p class="heading-2[^"]*">\s*Releasenotes\s*</p>', "", box)
            box = re.sub(r"<(/?)h1\b", r"<\1h2", box)  # h1 in een release (soms met alleen een afbeelding) niet weggooien
            c = htmlclean.Cleaner()
            c.feed(box)
            c.close()
            body = "".join(c.out)
            body = re.sub(r"(<br>\s*){3,}", "<br><br>", body)
            body = re.sub(r"<p>\s*(<br>\s*)*</p>", "", body)
            text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body))).strip()
            label = f"{mm.group(1).capitalize()} {mm.group(2)}" if mm else head
            out.append({"label": label, "head": head, "year": year, "month": month or 0,
                        "count": int(cnt.group(1)) if cnt else None, "html": body, "text": text,
                        "slug": f"{mm.group(2)}-{month:02d}" if month else slugify(head),
                        "src": f"{FL_BASE}/hoe-het-werkt/releasenotes/releasenotes-{year}/"})
    # Losse releases uit het helpcenter (tools/fastlane_sync.py): per maand gebundeld, alleen voor maanden die
    # (nog) niet op fastlane.hypotheekbond.nl staan.
    bestaand = {x["slug"] for x in out}
    per_maand = {}
    for f in sorted(glob.glob(os.path.join(FL_DIR, "artikelen", "*.json")), reverse=True):
        d = json.load(open(f, encoding="utf8"))
        slug = f'{d["year"]}-{d["month"]:02d}'
        if slug not in bestaand:
            per_maand.setdefault(slug, []).append(d)
    for slug, rel in per_maand.items():
        delen = []
        for d in rel:  # nieuwste release eerst
            kop = f'Release {d["datum"]}' + (f' ({d["count"]} wijzigingen)' if d["count"] else "")
            delen.append(f'<h2>{html.escape(kop)}</h2>{d["html"]}<p><a href="{html.escape(d["src"])}">Bekijk deze release in het helpcenter</a></p>')
        c = htmlclean.Cleaner()
        c.feed("".join(delen))
        c.close()
        body = "".join(c.out)
        y, m = slug.split("-")
        totaal = sum(d["count"] or 0 for d in rel) or None
        out.append({"label": f"{[k for k, v in MONTHS.items() if v == int(m)][0].capitalize()} {y}", "head": rel[0]["titel"],
                    "year": y, "month": int(m), "count": totaal, "html": body,
                    "text": re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body))).strip(),
                    "slug": slug, "src": rel[0]["src"]})
    out.sort(key=lambda x: (x["year"], x["month"]), reverse=True)
    return out, intro


def fl_resolve(pg, h):
    def img(m):
        u = html.unescape(m.group(2))
        if u.startswith("/"):
            u = FL_BASE + u
        if u.startswith(FL_BASE + "/assets/"):
            stem = os.path.splitext(os.path.basename(u.split("?")[0]))[0]
            name = re.sub(r"\.\d+x\d+x\d+x\d+$", "", stem) + ".webp"  # verkleinde variant -> origineel
            if os.path.exists(os.path.join(FL_DIR, "img", name)):
                return f'{m.group(1)}="{pg.rel("bronnen/fastlane/img/" + name)}"'
        return f'{m.group(1)}="{esc(u)}"'
    h = re.sub(r'(src|href)="IMG:([^"]+)"', img, h)
    h = re.sub(r'href="SITE:([^"]*)"', lambda m: f'href="{esc(resolve_site(pg, html.unescape(m.group(1))))}"', h)
    return h


def fl_excerpt(t):
    t = re.sub(r"^📢\s*", "", t)
    t = re.sub(r"\[IT-\d+\]", "", t)
    return (t[:240].rsplit(" ", 1)[0] + "…") if len(t) > 240 else t


_flp = os.path.join(SRC, "fastlane", "pdfs.json")
FL_PDFS = json.load(open(_flp, encoding="utf8")) if os.path.exists(_flp) else {}  # maand-slug -> [(label, pad)]: pdf's bij een release


def render_fastlane():
    months, intro = fastlane_months()
    if not months:
        return
    pg = Page("releasenotes-hypotheekadvies")
    years = []
    for y in sorted({m["year"] for m in months}, reverse=True):
        cards = "".join(
            f'<article class="card"><h3><a href="{pg.rel("releasenotes-hypotheekadvies/" + m["slug"])}">Releasenotes {esc(m["label"])}</a></h3>'
            f'{f"<p class=\"date\">{m["count"]} verbeteringen</p>" if m["count"] else ""}'
            f'<p>{esc(fl_excerpt(m["text"]))}</p>'
            f'<a class="readmore" href="{pg.rel("releasenotes-hypotheekadvies/" + m["slug"])}">Lees verder</a></article>'
            for m in months if m["year"] == y)
        years.append(f'<h2 class="feed-h" id="jaar-{y}">{y}</h2><div class="cards">{cards}</div>')
    jump = " · ".join(f'<a href="#jaar-{y}">{y}</a>' for y in sorted({m["year"] for m in months}, reverse=True))
    body = f"""{crumbs(pg, [(FL_TITLE, None)])}
<main class="feed"><div class="wrap">
  {rn_tabs(pg, "hypotheekadvies")}
  <h1>{esc(FL_TITLE)}</h1>
  <p class="lead">{esc(intro)}</p>
  <p class="jump">Ga naar: {jump}</p>
  {"".join(years)}
  <p class="src">Bron: <a href="{FL_BASE}/hoe-het-werkt/releasenotes/" target="_blank" rel="noopener">fastlane.hypotheekbond.nl</a></p>
</div></main>"""
    write("releasenotes-hypotheekadvies", layout(pg, FL_TITLE, body, "releasenotes", intro))
    for i, m in enumerate(months):
        path = "releasenotes-hypotheekadvies/" + m["slug"]
        pg = Page(path)
        others = "".join(f'<li><a href="{pg.rel("releasenotes-hypotheekadvies/" + o["slug"])}">{esc(o["label"])}</a></li>'
                         for o in months[max(0, i - 4):i + 6] if o is not m)
        nav = []
        if i + 1 < len(months):
            nav.append(f'<a href="{pg.rel("releasenotes-hypotheekadvies/" + months[i + 1]["slug"])}">« {esc(months[i + 1]["label"])}</a>')
        if i > 0:
            nav.append(f'<a href="{pg.rel("releasenotes-hypotheekadvies/" + months[i - 1]["slug"])}">{esc(months[i - 1]["label"])} »</a>')
        body = f"""{crumbs(pg, [(FL_TITLE, "releasenotes-hypotheekadvies"), (m["label"], None)])}
<main class="article"><div class="wrap cols">
  <article>
    <h1>Releasenotes eBlinqx Hypotheekadvies – {esc(m["label"])}</h1>
    {f'<p class="meta">{m["count"]} verbeteringen</p>' if m["count"] else ""}
    {"".join(f'<p class="fl-pdf"><a class="btn-out cta" href="{pg.rel(pad)}" download>Download de vooraankondiging (pdf) ↓</a> <span>{esc(label)}</span></p>' for label, pad in FL_PDFS.get(m["slug"], []))}
    <div class="content flnotes">{fl_resolve(pg, m["html"])}</div>
    <p class="pager">{" &nbsp; ".join(nav)}</p>
    <p class="src">Bron: <a href="{esc(m["src"])}" target="_blank" rel="noopener">{"helpcenter eBlinqx Hypotheekadvies" if "support-fastlane" in m["src"] else "fastlane.hypotheekbond.nl"}</a></p>
  </article>
  <aside class="related"><h2>Andere maanden:</h2><ul>{others}</ul><p><a href="{pg.rel("releasenotes-hypotheekadvies")}">Alle releasenotes »</a></p></aside>
</div></main>"""
        write(path, layout(pg, f'Releasenotes {m["label"]} – eBlinqx Hypotheekadvies', body, "releasenotes", fl_excerpt(m["text"])))


# Releasenotes per dienst (zoals verzekeringhypotheek.blinqx.tech/releasenotes): tabjes bovenaan elke releasenotespagina
RN_DIENSTEN = [
    ("connect", "eBlinqx Connect", "releasenotes", None),
    ("hypotheekadvies", "Hypotheekadvies (Fastlane)", "releasenotes-hypotheekadvies", None),
    ("adviesbox", "Adviesbox", "releasenotes-adviesbox", "https://support.adviesbox.nl/portal/nl/kb/articles/releasenotes"),
    ("finconnect", "FinConnect", "releasenotes-finconnect", None),
    ("finly", "Finly", "releasenotes-finly", "https://blinqx.finly.nl/releases"),
    ("dias", "DIAS Assurantie", "releasenotes-dias", None),
]
RN_INTRO = {
    "adviesbox": ("De releasenotes van Adviesbox staan in het supportportaal van Adviesbox. Daar vind je per versie welke "
                  "verbeteringen en nieuwe functies zijn doorgevoerd."),
    "finly": ("De releasenotes van Finly (CRM) staan in Finly zelf. Je moet daarvoor eerst inloggen met je Blinqx-account "
              "(single sign-on)."),
    "finconnect": "Een overzicht met de meest recente updates binnen FinConnect (slimme formulieren en naverrekenen).",
    "dias": "Releasenotes van DIAS Assurantie en DIAS Cloud (volmacht en provinciaal).",
}
RN_OVERIG_DIR = os.path.join(SRC, "releasenotes-overig")


def rn_tabs(pg, actief):
    items = "".join(
        f'<a class="rn-tab{" actief" if k == actief else ""}" href="{pg.rel(pad)}"{" aria-current=\"page\"" if k == actief else ""}>{esc(naam)}</a>'
        for k, naam, pad, _ in RN_DIENSTEN)
    return f'<nav class="rn-tabs" aria-label="Releasenotes per dienst">{items}</nav>'


def rn_overig():
    """Releasenotes van FinConnect en DIAS (bronnen/releasenotes-overig/*.json), nieuwste eerst."""
    uit = {}
    for f in sorted(glob.glob(os.path.join(RN_OVERIG_DIR, "*.json"))):
        d = json.load(open(f, encoding="utf8"))
        c = htmlclean.Cleaner()
        c.feed(d["html"])
        c.close()
        d["body"] = "".join(c.out)
        d["text"] = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", d["body"]))).strip()
        uit.setdefault(d["dienst"], []).append(d)
    for v in uit.values():
        v.sort(key=lambda d: d["iso"], reverse=True)
    return uit


def render_releasenotes_overig():
    data = rn_overig()
    for k, naam, pad, extern in RN_DIENSTEN:
        if k in ("connect", "hypotheekadvies"):
            continue
        pg = Page(pad)
        titel = f"Releasenotes {naam}"
        items = data.get(k, [])
        if extern:
            inhoud = (f'<p class="lead">{esc(RN_INTRO[k])}</p>'
                      f'<p><a class="btn-out" href="{esc(extern)}" target="_blank" rel="noopener">Bekijk de releasenotes van {esc(naam)}</a></p>')
        else:
            cards = "".join(
                f'<article class="card"><h3><a href="{pg.rel(pad + "/" + d["slug"])}">{esc(d["titel"])}</a></h3>'
                f'<p class="date">{esc(d["datum"])}</p><p>{esc(fl_excerpt(d["text"]))}</p>'
                f'<a class="readmore" href="{pg.rel(pad + "/" + d["slug"])}">Lees verder</a></article>' for d in items)
            inhoud = f'<p class="lead">{esc(RN_INTRO.get(k, ""))}</p><div class="cards">{cards}</div>'
        body = f"""{crumbs(pg, [(titel, None)])}
<main class="feed"><div class="wrap">
  {rn_tabs(pg, k)}
  <h1>{esc(titel)}</h1>
  {inhoud}
  <p class="src">Overzicht van alle diensten: <a href="https://verzekeringhypotheek.blinqx.tech/releasenotes" target="_blank" rel="noopener">verzekeringhypotheek.blinqx.tech/releasenotes</a></p>
</div></main>"""
        write(pad, layout(pg, titel, body, "releasenotes", RN_INTRO.get(k, titel)))
        for d in items:
            ap = pad + "/" + d["slug"]
            pg = Page(ap)
            dl = (f'<p><a class="btn-out" href="{pg.rel(d["bestand"])}">Download het originele document</a></p>'
                  if d.get("bestand") else "")
            body = f"""{crumbs(pg, [(titel, pad), (d["datum"], None)])}
<main class="article"><div class="wrap cols">
  <article>
    {rn_tabs(pg, k)}
    <h1>{esc(d["titel"])}</h1>
    <p class="meta">{esc(d["datum"])}</p>
    <div class="content flnotes">{raw_to_html(pg, d["body"])[0]}</div>
    {dl}
    <p class="src">Bron: <a href="{esc(d["src"])}" target="_blank" rel="noopener">verzekeringhypotheek.blinqx.tech</a></p>
  </article>
  <aside class="related"><h2>Releasenotes {esc(naam)}</h2><ul>{"".join(f'<li><a href="{pg.rel(pad + "/" + o["slug"])}">{esc(o["titel"])}</a></li>' for o in items)}</ul></aside>
</div></main>"""
            write(ap, layout(pg, d["titel"], body, "releasenotes", fl_excerpt(d["text"])))


def render_trainingen():
    """Trainingen: actueel aanbod van de Blinqx Academy (bronnen/academy, via tools/academy_ophalen.py)."""
    f = os.path.join(SRC, "academy", "trainingen.json")
    if not os.path.exists(f):
        return
    data = json.load(open(f, encoding="utf8"))
    pg = Page("trainingen")
    d = date.fromisoformat(data["opgehaald"])
    cards = []
    for t in data["trainingen"]:
        chips = "".join(f'<span class="chip">{esc(m)}</span>' for m in t["meta"])
        labels = "".join(f'<span class="tlabel">{esc(l)}</span>' for l in t["labels"])
        img = f'<img src="{pg.rel("bronnen/academy/" + t["img"])}" alt="" loading="lazy">' if t["img"] else ""
        cards.append(f'<a class="training" href="{esc(t["url"])}" target="_blank" rel="noopener">'
                     f'<span class="timg">{img}{f"<span class=tlabels>{labels}</span>" if labels else ""}</span>'
                     f'<span class="tbody"><span class="ttitle">{esc(t["t"])}</span><span class="chips">{chips}</span>'
                     f'<span class="tmore">Bekijk en meld je aan ↗</span></span></a>')
    body = f"""{crumbs(pg, [("Trainingen", None)])}
<main class="subpage"><div class="wrap">
  <h1>Trainingen</h1>
  <p class="lead">Haal meer uit de software met een training van de Blinqx Academy: van een korte online kennismaking tot een volledige basistraining op locatie. Data, prijzen en aanmelden vind je in de Academy.</p>
  <p><a class="btn-out cta" href="{esc(data["bron"])}" target="_blank" rel="noopener">Naar de Blinqx Academy ↗</a></p>
  <div class="tgrid">{"".join(cards)}</div>
  <p class="note">Liever direct zelf aan de slag? Bekijk de <a href="{pg.rel("elearning")}">e-learnings</a> en <a href="{pg.rel("video")}">video's</a>.</p>
  <p class="src">Overzicht van het trainingsaanbod op {fmt_date(d)}; het actuele aanbod staat in de <a href="{esc(data["bron"])}" target="_blank" rel="noopener">Blinqx Academy</a>.</p>
</div></main>"""
    write("trainingen", layout(pg, "Trainingen", body, "trainingen",
                               "Trainingen voor eBlinqx, Adviesbox en Financiële Planner bij de Blinqx Academy."))


def pv_invullen(doc):
    """Vult in bronnen/procesversneller.html de versie en de tabel 'stukken per geldverstrekker' in uit
    bronnen/procesversneller-stukken.json (dagelijks bijgewerkt door tools/pv_stukken_sync.py)."""
    f = os.path.join(SRC, "procesversneller-stukken.json")
    if not os.path.exists(f):
        return doc
    d = json.load(open(f, encoding="utf8"))
    v = date.fromisoformat(d["versie"])
    kort = {"kopie paspoort of ID-kaart": "ID", "bewijs inschrijving beëindiging huwelijk/partnerschap": "scheidingsbewijs", "werkgeversverklaring": "WGV",
            "uitkeringsspecificatie": "uitkeringsspecificatie", "pensioenoverzicht": "pensioenoverzicht", "saldobiljet hypotheek": "saldobiljet hypotheek",
            "UWV verzekeringsbericht": "UWV-verzekeringsbericht", "WOZ-beschikking": "WOZ-beschikking", "overzicht DUO": "DUO", "recente IB-aangifte": "IB-aangifte",
            "saldo/bewijs eigen middelen": "eigen middelen", "salarisstrook": "salarisstrook", "taxatierapport": "taxatierapport"}
    rijen = []
    for g in d["geldverstrekkers"]:
        st = [kort[x] + ("*" if x in g["bestaande_klanten"] else "") + ("**" if x in g["eigen_bijdrage_pensioen"] else "") for x in g["stukken"]]
        st = ", ".join(st)
        st = st[:1].upper() + st[1:]
        if not g["procesversneller"]:
            st += " — <strong>geen brondata via de Procesversneller</strong>"
        n = len(g["stukken"])
        rijen.append(f' <tr><td>{esc(g["partij"])}</td><td class="num">{n}{" ⚠" if g["aantal_bron"] != n else ""}</td><td>{st}</td></tr>')
    return (doc.replace("{{PV_VERSIE}}", fmt_date(v)).replace("{{PV_VERSIE_KORT}}", v.strftime("%-d-%-m-%Y"))
            .replace("{{PV_TABEL}}", "\n".join(rijen)))


def zoek_product(r):
    """Product van een zoekresultaat, voor het productfilter in de zoeker."""
    c = r.get("c", "")
    c0 = c.split(" › ")[0]
    h = r.get("h", "")
    h0 = h.split("/")[2] if r.get("ext") and h.startswith("http") else h.split("/")[0]
    cl = c.lower()
    if c0.startswith("Adviesbox") or h0.startswith("adviesbox") or "adviesbox" in h0:
        return "Adviesbox"
    if "Hypotheekadvies" in c0 or h0 in ("hypotheekadvies-helpcenter", "releasenotes-hypotheekadvies") or "fastlane" in cl:
        return "eBlinqx Hypotheekadvies"
    if c0 == "Finly" or h0 in ("finly", "finly-crm") or "finly" in cl:
        return "Finly"
    if "FinConnect" in c0 or h0 in ("finconnect", "releasenotes-finconnect"):
        return "FinConnect"
    if "FinRust" in c or h0 == "finrust" or "finrust" in h:
        return "FinRust"
    if "DIAS" in c0 or h0 == "releasenotes-dias":
        return "DIAS"
    if h0 == "procesversneller" or "versneller" in cl:
        return "Procesversneller"
    if (r.get("k") in ("kennisbank", "categorie") and h0 in ("kennisbank", "categorien")) or c0.startswith(("Releasenotes Connect", "eBlinqx Connect", "Elements")) \
            or h0 == "eblinqx-helpcenter" or "connect" in cl or "elements" in cl:
        return "eBlinqx Connect"
    return "Overig"


STORING_RE = re.compile(r"storing|verstoring|offline|niet bereikbaar|onbereikbaar|niet beschikbaar|uitval|vertraagd|incident", re.I)


def storingsmeldingen():
    """Storingsmeldingen, statusoverzichten en bekende problemen uit de helpcenters (rubriek 'Storingen'), plus
    meldingen als 'Storing alle omgevingen' uit het helpcenter van eBlinqx Connect. Nieuwste eerst."""
    uit, gezien = [], set()
    for c in HELPCENTERS:
        f = os.path.join(SRC, "helpcenters", c["key"], "helpcenter.json")
        if not os.path.exists(f):
            continue
        eigen = {a["url"]: a for a in hc_artikelen(c)}
        for a in json.load(open(f, encoding="utf8")):
            r = a.get("rubriek") or []
            if isinstance(r, str):
                r = re.findall(r"'([^']*)'", r)
            if r and r[0] == "Storingen":
                soort = "bekend" if "Bekende problemen" in r else "status" if any(x in r for x in ("Statusoverzicht", "Statuspagina")) else "melding"
            elif c["key"] == "eblinqx" and STORING_RE.search(a["titel"]) and re.match(r"storing|onze systemen|software", a["titel"], re.I):
                soort = "melding"
            else:
                continue
            if soort == "melding" and not STORING_RE.search(a["titel"] + " " + (a.get("tekst") or "")[:400]):
                soort = "bekend"
            sleutel = (re.sub(r"\W+", "", a["titel"].lower()), c["naam"])
            if sleutel in gezien:
                continue
            gezien.add(sleutel)
            e = eigen.get(a["url"])
            pad = c["pad"] + "/" + e["slug"] if e and os.path.exists(os.path.join(ROOT, c["pad"], e["slug"], "index.html")) else None
            uit.append({"product": c["naam"], "titel": a["titel"], "datum": (a.get("bijgewerkt") or "")[:10], "soort": soort,
                        "pad": pad, "url": a["url"], "tekst": kort(a.get("tekst") or "", 240)})
    for v in vh_nieuws():
        if re.search(r"storing|verstoring|offline|niet bereikbaar|uitval", v["t"], re.I):
            uit.append({"product": "Blinqx", "titel": v["t"], "datum": v["posted"].isoformat(), "soort": "melding", "pad": None,
                        "url": v["url"], "tekst": v.get("excerpt", "")})
    return sorted(uit, key=lambda x: x["datum"], reverse=True)


def render_status():
    """Storingen en status van de Blinqx-software (vervangt status.fasterforward.nl). Live status uit bronnen/status.json
    (tools/status_sync.py, drie keer per dag) en de storingsmeldingen uit de helpcenters."""
    pg = Page("status")
    st = json.load(open(os.path.join(SRC, "status.json"), encoding="utf8")) if os.path.exists(os.path.join(SRC, "status.json")) else {"monitors": []}
    mon = st.get("monitors", [])
    tijd = ""
    if st.get("gecontroleerd"):
        from zoneinfo import ZoneInfo
        from datetime import datetime
        dt = datetime.strptime(st["gecontroleerd"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=ZoneInfo("UTC")).astimezone(ZoneInfo("Europe/Amsterdam"))
        tijd = f"{fmt_date(dt.date())} om {dt.strftime('%H:%M')} uur"
    meld = storingsmeldingen()
    vandaag = date.today()
    recent = [m for m in meld if m["soort"] == "melding" and m["datum"] and (vandaag - date.fromisoformat(m["datum"])).days <= 3]
    neer = [m for m in mon if m["status"] != "up"]
    if neer:
        banner = ("st-rood", "Verstoring gedetecteerd", "Niet bereikbaar bij de laatste controle: " + ", ".join(esc(m["onderdeel"]) for m in neer) + ".")
    elif recent:
        banner = ("st-oranje", "Recente storingsmelding", "Er is de afgelopen dagen een storing gemeld: " + ", ".join(f'{esc(m["titel"])} ({esc(m["product"])})' for m in recent[:3]) + ". Bekijk de melding voor de actuele stand.")
    else:
        banner = ("st-groen", "Alle gecontroleerde systemen zijn bereikbaar", "Er zijn de afgelopen dagen geen storingen gemeld.")
    li = lambda m: (f'<li class="st-m"><span class="st-dat">{fmt_date(date.fromisoformat(m["datum"])) if m["datum"] else ""}</span> '
                    f'<span class="st-prod">{esc(m["product"])}</span> '
                    + (f'<a href="{pg.rel(m["pad"])}">{esc(m["titel"])}</a>' if m["pad"] else f'<a href="{esc(m["url"])}" target="_blank" rel="noopener">{esc(m["titel"])} ↗</a>')
                    + (f'<br><small>{esc(m["tekst"])}</small>' if m["tekst"] else "") + "</li>")
    groepen = {}
    for m in mon:
        groepen.setdefault(m["product"], []).append(m)
    rijen = "".join(f'<tr><td>{esc(prod)}</td><td>{esc(m["onderdeel"])}</td><td class="{"st-ok" if m["status"] == "up" else "st-nok"}">{"● Bereikbaar" if m["status"] == "up" else "● Niet bereikbaar"}</td></tr>'
                    for prod, lijst in groepen.items() for m in lijst)
    meldingen = [m for m in meld if m["soort"] == "melding"]
    nieuw = [m for m in meldingen if m["datum"] and (vandaag - date.fromisoformat(m["datum"])).days <= 90]
    ouder = [m for m in meldingen if m not in nieuw]
    statusov = [m for m in meld if m["soort"] == "status"]
    bekend = {}
    for m in meld:
        if m["soort"] == "bekend":
            bekend.setdefault(m["product"], []).append(m)
    sup = json.load(open(os.path.join(SRC, "support-vh.json"), encoding="utf8")).get("contacten", []) if os.path.exists(os.path.join(SRC, "support-vh.json")) else []
    body = f"""{crumbs(pg, [("Storingen en status", None)])}
<main class="subpage statuspag"><div class="wrap">
  <h1>Storingen en status Blinqx software</h1>
  <p class="lead">Hier zie je of de software en diensten van Blinqx Verzekering &amp; Hypotheek bereikbaar zijn, en welke storingen er zijn gemeld. De pagina wordt drie keer per dag automatisch bijgewerkt.</p>
  <div class="st-banner {banner[0]}"><b>{banner[1]}</b><p>{banner[2]}</p><p class="st-tijd">Laatst gecontroleerd: {tijd or "onbekend"}</p></div>
  <h2 class="wth">Actuele status</h2>
  <div class="st-scroll"><table class="st-tabel"><thead><tr><th>Product</th><th>Onderdeel</th><th>Status</th></tr></thead><tbody>{rijen}</tbody></table></div>
  <p class="st-noot">Finly, schermdelen.nl, persoonlijkeomgeving.nl en UwKluis komen live van de <a href="https://status.finly.nl/" target="_blank" rel="noopener">statuspagina van Finly</a>. De andere onderdelen controleren we zelf: ‘bereikbaar’ betekent dat de server antwoordt. Een storing binnen de software zelf zie je bij de meldingen hieronder. Werkt iets niet terwijl hier alles groen is? Neem dan contact op met support.</p>
  <h2 class="wth">Storingsmeldingen</h2>
  {"<ul class='st-lijst'>" + "".join(li(m) for m in nieuw) + "</ul>" if nieuw else "<p>Geen storingsmeldingen in de afgelopen drie maanden.</p>"}
  {f'<details class="st-archief"><summary>Oudere meldingen ({len(ouder)})</summary><ul class="st-lijst">' + "".join(li(m) for m in ouder) + "</ul></details>" if ouder else ""}
  {("<h2 class='wth'>Statusoverzicht per product</h2><ul class='st-lijst'>" + "".join(li(m) for m in statusov) + "</ul>") if statusov else ""}
  <h2 class="wth">Bekende problemen</h2>
  <p>Problemen die bekend zijn, met de oplossing of een tijdelijke werkwijze:</p>
  {"".join(f'<details class="st-archief"><summary>{esc(prod)} ({len(l)})</summary><ul class="st-lijst">' + "".join(li(m) for m in l) + "</ul></details>" for prod, l in bekend.items())}
  <h2 class="wth">Storing melden of vraag stellen</h2>
  <p>Ervaar je een storing die hier nog niet staat? Neem contact op met support:</p>
  <ul>{"".join(f'<li><strong>{esc(c["product"])}</strong>: {", ".join(f"<a href=mailto:{esc(e)}>{esc(e)}</a>" for e in c["email"])} · {esc(c["telefoon"])}{(" (" + esc(c["keuze"]) + ")") if c.get("keuze") else ""}</li>' for c in sup)}</ul>
  <p>Zie ook <a href="{pg.rel("waar-kan-ik-terecht")}">Waar kan ik terecht?</a></p>
</div></main>"""
    write("status", layout(pg, "Storingen en status Blinqx software", body, None,
                           "Actuele status en storingsmeldingen van de software van Blinqx Verzekering & Hypotheek: eBlinqx Connect, "
                           "Hypotheekadvies, Adviesbox, Finly, FinRust, FinConnect en UwKluis. Drie keer per dag bijgewerkt."))


def render_procesversneller():
    """Procesversneller-uitleg (bronnen/procesversneller.html, eigen opmaak) als losse pagina met een terugbalk."""
    f = os.path.join(SRC, "procesversneller.html")
    if not os.path.exists(f):
        return
    pg = Page("procesversneller")
    doc = pv_invullen(open(f, encoding="utf8").read())
    # links naar de oude supportsite -> deze site (absoluut, zodat ze ook in de afgedrukte brochure werken)
    doc = re.sub(r"https://support\.fasterforward\.nl/((?:kennisbank/)?[a-z0-9-]+/)",
                 lambda m: SITE_URL + m.group(1) if os.path.isdir(os.path.join(ROOT, m.group(1))) else m.group(0), doc)
    bar = (f'<div class="pv-bar" style="background:#111;padding:8px 16px;font:14px/1.4 \'Open Sans\',system-ui,sans-serif">'
           f'<a href="{pg.rel("")}" style="color:#FFCD00;text-decoration:none;font-weight:600">← Blinqx Support</a>'
           f'<span style="color:#bbb"> &nbsp;·&nbsp; </span><a href="{pg.rel("kennisbank/ockto-koppeling")}" style="color:#fff">Ockto-koppeling in de kennisbank</a></div>')
    i = doc.rfind("</style>", 0, doc.find("<main")) + len("</style>")
    doc = doc[:i] + "\n" + bar + doc[i:]
    # alt-teksten voor de ingebedde afbeeldingen (niet de sjablonen in scripts)
    teller = [0]

    def alt(m):
        t = m.group(0)
        if re.search(r'\salt="[^"]+"', t) or "' +" in t:
            return t
        t = re.sub(r'\salt=""', "", t)
        teller[0] += 1
        a = ("Illustratie: brondata ophalen met de Procesversneller (Ockto) in eBlinqx" if "hero-art" in t else
             "Adviseur verwerkt brondata met de Procesversneller in eBlinqx" if "how-foto" in t else
             f"Procesversneller in eBlinqx, stap {teller[0]}: brongegevens digitaal aanleveren via Ockto")
        return t.replace("<img", f'<img alt="{a}"', 1)
    doc = re.sub(r"<img\b[^>]*>", alt, doc)
    title = "Procesversneller: alles op een rij"
    desc = "Hoe werkt de Procesversneller in eBlinqx: brondata ophalen via Ockto, wat het je kantoor oplevert en antwoorden op veelgestelde vragen."
    head = ('<!doctype html>\n<html lang="nl">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
            f'<link rel="icon" href="{pg.rel("assets/favicon.png")}">\n{head_meta(pg, title, desc)}\n'
            '<style>html,body{margin:0;padding:0}</style>\n')
    doc = re.sub(r"<title>[^<]*</title>", f"<title>{esc(title)} - Blinqx Support</title>\n</head>\n<body>", doc, count=1)
    # deze pagina noemt zelf al beide namen (Online klantportaal / UwKluis): niet automatisch aanvullen
    write("procesversneller", head + doc + "\n</body>\n</html>\n", kluis=False)


PV_DOC = {
    "kopie paspoort of ID-kaart": ("Kopie paspoort of Nederlandse identiteitskaart", "de klant identificeert zich digitaal"),
    "bewijs inschrijving beëindiging huwelijk/partnerschap": ("Bewijs van inschrijving van de beëindiging van een huwelijk of geregistreerd partnerschap", "uit de Basisregistratie Personen"),
    "werkgeversverklaring": ("Werkgeversverklaring", "inkomen uit loondienst komt uit de brondata"),
    "uitkeringsspecificatie": ("Uitkeringsspecificatie", "gegevens over de uitkering komen uit de brondata"),
    "pensioenoverzicht": ("Pensioenoverzicht", "uit Mijnpensioenoverzicht.nl"),
    "saldobiljet hypotheek": ("Saldobiljet van de huidige hypotheek", "de lopende hypotheek komt uit de brondata"),
    "UWV verzekeringsbericht": ("UWV-verzekeringsbericht", "het arbeidsverleden komt rechtstreeks van UWV"),
    "WOZ-beschikking": ("WOZ-beschikking", "de WOZ-waarde komt uit de brondata"),
    "overzicht DUO": ("Overzicht studieschuld van DUO", "de studieschuld komt rechtstreeks van DUO"),
    "recente IB-aangifte": ("Recente aangifte inkomstenbelasting", "uit de vooraf ingevulde gegevens van de Belastingdienst"),
    "saldo/bewijs eigen middelen": ("Saldo of bewijs van eigen middelen", "rekeningsaldi komen uit de brondata"),
    "salarisstrook": ("Salarisstrook", "het inkomen komt uit de brondata"),
    "taxatierapport": ("Taxatierapport", "volgens het stukkenoverzicht niet meer nodig bij deze geldverstrekker"),
}


def render_pv_stukken():
    """Procesversneller: welke stukken vervallen per geldverstrekker (bronnen/procesversneller-stukken.json), zonder de naam van de
    brondataleverancier. Overzichtstabel plus per geldverstrekker een uitgeschreven blok (ook los in de zoeker)."""
    f = os.path.join(SRC, "procesversneller-stukken.json")
    if not os.path.exists(f):
        return
    d = json.load(open(f, encoding="utf8"))
    pg = Page("procesversneller/stukken-per-geldverstrekker")
    versie = fmt_date(date.fromisoformat(d["versie"]))
    gv = d["geldverstrekkers"]
    docs = d["documenten"]
    ok = [g for g in gv if g["procesversneller"]]
    slug = lambda n: re.sub(r"[^a-z0-9]+", "-", n.lower()).strip("-")
    kort = {"kopie paspoort of ID-kaart": "Paspoort / ID-kaart", "bewijs inschrijving beëindiging huwelijk/partnerschap": "Bewijs einde huwelijk / partnerschap",
            "UWV verzekeringsbericht": "UWV-verzekerings&shy;bericht", "saldo/bewijs eigen middelen": "Eigen middelen", "recente IB-aangifte": "IB-aangifte",
            "saldobiljet hypotheek": "Saldobiljet hypotheek", "overzicht DUO": "DUO", "uitkeringsspecificatie": "Uitkerings&shy;specificatie",
            "werkgeversverklaring": "Werkgevers&shy;verklaring", "pensioenoverzicht": "Pensioen&shy;overzicht", "WOZ-beschikking": "WOZ-beschikking",
            "salarisstrook": "Salarisstrook", "taxatierapport": "Taxatie&shy;rapport"}
    kop = "".join(f'<th scope="col" title="{esc(PV_DOC[x][0])}">{kort[x]}</th>' for x in docs)

    def cel(g, x):
        if x not in g["stukken"]:
            return "<td></td>"
        t = "✓" + ("*" if x in g["bestaande_klanten"] else "") + ("**" if x in g["eigen_bijdrage_pensioen"] else "")
        return f'<td class="ja" title="{esc(PV_DOC[x][0])}">{t}</td>'
    rijen = "".join(f'<tr{"" if g["procesversneller"] else ' class="pvs-niet"'}><th scope="row"><a href="#{slug(g["partij"])}">{esc(g["partij"])}</a>{"" if g["procesversneller"] else " †"}</th><td class="num">{len(g["stukken"])}</td>'
                    + "".join(cel(g, x) for x in docs) + "</tr>" for g in gv)

    def blok(g):
        n = len(g["stukken"])
        items = "".join(f'<li><strong>{esc(PV_DOC[x][0])}</strong>'
                        + (" (alleen voor bestaande klanten)" if x in g["bestaande_klanten"] else "")
                        + (" (als de eigen bijdrage voor het pensioen niet nodig is)" if x in g["eigen_bijdrage_pensioen"] else "")
                        + f'<span class="pvs-uitleg">: {esc(PV_DOC[x][1])}</span></li>' for x in g["stukken"])
        if not g["procesversneller"]:
            tekst = (f'<p><strong>{esc(g["partij"])} accepteert (nog) geen brondata via de Procesversneller.</strong> In het stukkenoverzicht laat '
                     f'{esc(g["partij"])} alleen stukken vervallen op basis van brondata van een andere brondataleverancier. Voor aanvragen bij '
                     f'{esc(g["partij"])} levert de Procesversneller dus geen kortere stukkenlijst op; de klant levert de documenten zelf aan.</p>'
                     f'<p>Ter informatie, bij die andere leverancier vervallen {n} stukken:</p><ul>{items}</ul>')
        else:
            tekst = (f'<p>Levert je klant zijn gegevens aan via de Procesversneller, dan vervallen bij {esc(g["partij"])} '
                     f'<strong>{n} {"stuk" if n == 1 else "stukken"}</strong>. Die hoeft de klant niet meer zelf aan te leveren:</p><ul>{items}</ul>')
        if g["aantal_bron"] != n:
            tekst += (f'<p class="pvs-let">Let op: in het bronoverzicht staat bij {esc(g["partij"])} het aantal {g["aantal_bron"]}, terwijl er {n} stukken '
                      f'zijn aangevinkt. Controleer bij twijfel de acceptatievoorwaarden van {esc(g["partij"])}.</p>')
        return f'<section class="pvs-gv" id="{slug(g["partij"])}"><h3>{esc(g["partij"])}</h3>{tekst}</section>'
    tel = {x: sum(1 for g in ok if x in g["stukken"]) for x in docs}
    maxn = max(len(g["stukken"]) for g in ok)
    top9 = [g["partij"] for g in ok if len(g["stukken"]) == maxn]
    faq = [("Wat is de Procesversneller?",
            "De Procesversneller in eBlinqx laat je klant zijn gegevens digitaal aanleveren: hij logt in met DigiD, haalt zijn gegevens op bij officiële bronnen en deelt ze zelf. De brongegevens komen beveiligd in het klantportaal (UwKluis) en de adviseur laadt ze met een paar klikken in eBlinqx."),
           ("Welke geldverstrekkers accepteren brondata via de Procesversneller?",
            f"Volgens het stukkenoverzicht van {versie} accepteren {len(ok)} van de {len(gv)} geldverstrekkers brondata via de Procesversneller: " + ", ".join(g["partij"] for g in ok) + "."),
           ("Welk document vervalt het vaakst?",
            f"Het pensioenoverzicht ({tel['pensioenoverzicht']} geldverstrekkers), gevolgd door de werkgeversverklaring ({tel['werkgeversverklaring']}) en de kopie van het paspoort of de ID-kaart ({tel['kopie paspoort of ID-kaart']})."),
           ("Bij welke geldverstrekkers vervallen de meeste stukken?",
            f"Bij {', '.join(top9)}: daar vervallen {maxn} stukken."),
           ("Hoe actueel is dit overzicht?",
            f"Dit overzicht is gebaseerd op het stukkenoverzicht van {versie} en wordt bijgewerkt als er een nieuwe versie is. Er kunnen geen rechten aan worden ontleend; toets altijd de actuele acceptatievoorwaarden van de geldverstrekker.")]
    faq_gv = []
    for g in gv:
        namen = [PV_DOC[x][0].lower() if i else PV_DOC[x][0] for i, x in enumerate(g["stukken"])]
        lijst = ", ".join(namen[:-1]) + (" en " if len(namen) > 1 else "") + namen[-1]
        faq_gv.append((f'Welke stukken vervallen bij {g["partij"]} met de Procesversneller?',
                       (f'Bij {g["partij"]} vervallen {len(g["stukken"])} {"stuk" if len(g["stukken"]) == 1 else "stukken"} als de klant brondata aanlevert via de Procesversneller: {lijst}.'
                        if g["procesversneller"] else
                        f'{g["partij"]} accepteert volgens het stukkenoverzicht van {versie} (nog) geen brondata via de Procesversneller; de klant levert de documenten zelf aan.')))
    from html import escape as _e
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "Article", "@id": SITE_URL + "procesversneller/stukken-per-geldverstrekker/#artikel",
         "headline": "Procesversneller: welke stukken vervallen per geldverstrekker?",
         "description": f"Per geldverstrekker welke stukken vervallen met brondata via de Procesversneller in eBlinqx (stand {versie}).",
         "image": SITE_URL + "bronnen/procesversneller/stukken-overzicht.jpg", "inLanguage": "nl-NL",
         "datePublished": "2026-11-30", "dateModified": max(d["versie"], "2026-11-30"),
         "author": {"@type": "Organization", "name": "Blinqx Verzekering & Hypotheek", "url": "https://verzekeringhypotheek.blinqx.tech/"},
         "publisher": {"@type": "Organization", "name": "Blinqx Verzekering & Hypotheek", "logo": {"@type": "ImageObject", "url": SITE_URL + "assets/og-blinqx-vh.png"}},
         "about": [{"@type": "Thing", "name": "Brondata"}, {"@type": "Thing", "name": "Hypotheekaanvraag"}, {"@type": "SoftwareApplication", "name": "Procesversneller", "applicationCategory": "BusinessApplication"}],
         "mentions": [{"@type": "Organization", "name": g["partij"]} for g in gv],
         "mainEntityOfPage": SITE_URL + "procesversneller/stukken-per-geldverstrekker/"},
        {"@type": "FAQPage", "@id": SITE_URL + "procesversneller/stukken-per-geldverstrekker/#faq",
         "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq + faq_gv]}]}
    faq_html = "".join(f"<details class=\"pvs-faq\"><summary>{_e(q)}</summary><p>{_e(a)}</p></details>" for q, a in faq)
    top = sorted(docs, key=lambda x: -tel[x])[:4]
    body = f"""{crumbs(pg, [("Procesversneller", "procesversneller"), ("Stukken per geldverstrekker", None)])}
<main class="subpage pvs"><div class="wrap">
  <h1>Procesversneller: welke stukken vervallen per geldverstrekker?</h1>
  <p class="lead">Levert je klant zijn gegevens digitaal aan via de Procesversneller, dan laten de meeste geldverstrekkers documenten vervallen. Hier zie je per geldverstrekker welke stukken je klant niet meer zelf hoeft aan te leveren.</p>
  <p>Stand van het stukkenoverzicht van <strong>{versie}</strong>: {len(gv)} geldverstrekkers, waarvan {len(ok)} brondata via de Procesversneller accepteren.
  Het vaakst vervallen het pensioenoverzicht ({tel["pensioenoverzicht"]}×), de werkgeversverklaring ({tel["werkgeversverklaring"]}×) en de kopie van het paspoort of de ID-kaart ({tel["kopie paspoort of ID-kaart"]}×).</p>
  <p class="pvs-let">Aan dit overzicht kunnen geen rechten worden ontleend. Geldverstrekkers breiden het gebruik van brondata uit; het overzicht wordt maandelijks bijgewerkt. Toets altijd de actuele acceptatievoorwaarden van de geldverstrekker.</p>
  <div class="pvs-kort"><h2>In het kort</h2><ul>
    <li>{len(ok)} van de {len(gv)} geldverstrekkers in het overzicht accepteren brondata via de Procesversneller en laten daarop stukken vervallen; {", ".join(g["partij"] for g in gv if not g["procesversneller"]) or "geen"} (nog) niet.</li>
    <li>De meeste stukken vervallen bij {" en ".join(", ".join(top9[:-1]) and [", ".join(top9[:-1]), top9[-1]] or top9)} ({maxn} stukken).</li>
    <li>Het pensioenoverzicht vervalt bij {tel["pensioenoverzicht"]} geldverstrekkers, de werkgeversverklaring bij {tel["werkgeversverklaring"]} en de kopie van het paspoort of de ID-kaart bij {tel["kopie paspoort of ID-kaart"]}.</li>
    <li>Brondata blijft 90 dagen bruikbaar voor een aanvraag en gaat bij de HDN-aanvraag automatisch mee naar de geldverstrekker.</li>
  </ul><p class="pvs-bijgewerkt">Bijgewerkt op basis van het stukkenoverzicht van <time datetime="{d["versie"]}">{versie}</time>.</p></div>
  <figure class="pvs-fig"><img src="{pg.rel("bronnen/procesversneller/stukken-overzicht.webp")}" alt="Staafdiagram: aantal stukken dat per geldverstrekker vervalt met brondata via de Procesversneller, stand {versie}" width="1200" height="630" loading="lazy">
    <figcaption>Aantal stukken dat per geldverstrekker vervalt met brondata via de Procesversneller (stand {versie}).</figcaption></figure>
  <p class="btn-row"><a class="btn-out" href="{pg.rel("procesversneller")}">← Alles over de Procesversneller</a> <button type="button" class="btn-out" onclick="window.print()">Afdrukken</button></p>
  <h2 class="wth">Overzicht</h2>
  <div class="pvs-scroll"><table class="pvs-tabel">
    <thead><tr><th scope="col">Geldverstrekker</th><th scope="col">#</th>{kop}</tr></thead>
    <tbody>{rijen}</tbody></table></div>
  <p class="pvs-voet">✓ = vervalt bij gebruik van brondata &nbsp;·&nbsp; * alleen voor bestaande klanten &nbsp;·&nbsp; ** als de eigen bijdrage voor het pensioen niet nodig is &nbsp;·&nbsp; † accepteert (nog) geen brondata via de Procesversneller</p>
  <h2 class="wth">Per geldverstrekker</h2>
  <p class="pvs-snel">{" · ".join(f'<a href="#{slug(g["partij"])}">{esc(g["partij"])}</a>' for g in gv)}</p>
  {"".join(blok(g) for g in gv)}
  <h2 class="wth">Veelgestelde vragen</h2>
  {faq_html}
  <script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>
  <h2 class="wth">Vragen?</h2>
  <p>Wil je weten hoe de Procesversneller in jouw kantoor werkt? Neem contact op met je accountmanager of mail <a href="mailto:relatie-vh@blinqx.tech">relatie-vh@blinqx.tech</a>. Lees ook <a href="{pg.rel("procesversneller")}">Procesversneller: alles op een rij</a> en de <a href="{pg.rel("sites/uwkluis-nl")}">uitleg over UwKluis</a>.</p>
</div></main>"""
    write("procesversneller/stukken-per-geldverstrekker",
          layout(pg, "Procesversneller: welke stukken vervallen per geldverstrekker", body, None,
                 f"Per geldverstrekker welke stukken vervallen als je klant brondata aanlevert via de Procesversneller in eBlinqx. "
                 f"Stand {versie}: {len(gv)} geldverstrekkers."))


def render_pv_downloaden():
    """Handleiding voor de klant: UWV-verzekeringsbericht en pensioenoverzicht (pdf + xml) zelf downloaden
    (bron: handleiding Dennes Roes, 16 december 2026). Alternatief voor de Procesversneller."""
    pg = Page("procesversneller/gegevens-zelf-downloaden")
    img = lambda n: pg.rel(f"bronnen/procesversneller/downloaden-{n}.webp")
    faq = [("Welke bestanden heeft mijn hypotheekadviseur nodig?",
            "Drie bestanden: het UWV-verzekeringsbericht (pdf) van Mijn UWV, en je pensioenoverzicht van mijnpensioenoverzicht.nl, één keer als pdf en één keer als xml-bestand."),
           ("Wat heb ik nodig om mijn gegevens te downloaden?",
            "Je DigiD (het makkelijkst met de DigiD-app), een computer of laptop en een plek om de bestanden op te slaan, meestal de map Downloads."),
           ("Mag ik het UWV-verzekeringsbericht printen of scannen?",
            "Nee. Het bestand heeft een digitaal waarmerk van UWV. Print of scan je het, dan is het waarmerk weg. Verander ook de naam van het bestand niet en stuur het precies zoals je het hebt gedownload."),
           ("Waarom moet ik het pensioenoverzicht ook als XML downloaden?",
            "De software van je adviseur leest het xml-bestand automatisch in. Je adviseur hoeft dan niets over te typen en er komen geen typfouten in je advies. Open het xml-bestand niet en verander niets."),
           ("Kan het ook sneller?",
            "Ja. Werkt je adviseur met de Procesversneller, dan haal je je gegevens met DigiD in één keer op bij de officiële bronnen en deel je ze direct en beveiligd. Je hoeft dan geen losse bestanden te downloaden.")]
    from html import escape as _e
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "HowTo", "@id": SITE_URL + "procesversneller/gegevens-zelf-downloaden/#howto",
         "name": "Je inkomens- en pensioengegevens downloaden voor je hypotheekadviseur",
         "description": "Stap voor stap het UWV-verzekeringsbericht en je pensioenoverzicht (pdf en xml) downloaden en naar je hypotheekadviseur sturen.",
         "inLanguage": "nl-NL", "image": SITE_URL + "bronnen/procesversneller/downloaden-overzicht.webp",
         "supply": [{"@type": "HowToSupply", "name": "DigiD"}, {"@type": "HowToSupply", "name": "Computer of laptop"}],
         "step": [{"@type": "HowToStep", "name": n, "text": t} for n, t in [
             ("UWV-verzekeringsbericht downloaden", "Log in bij Mijn UWV met DigiD, open bij Persoonlijke gegevens je loongegevens, zet het vinkje bij Burgerservicenummer uit en bij Loongegevens aan, en klik op Download printversie (pdf)."),
             ("Pensioenoverzicht als pdf downloaden", "Log in op mijnpensioenoverzicht.nl met DigiD, beantwoord de vraag over je situatie, klik rechtsboven op de downloadknop en kies PDF (zonder BSN)."),
             ("Pensioenoverzicht als xml downloaden", "Klik nog een keer op de downloadknop en kies XML. Open het bestand niet."),
             ("Bestanden naar je adviseur sturen", "Stuur alle drie de bestanden in één keer via de veilige manier die je adviseur geeft, zoals een klantportaal. Niet printen, niet scannen, niet hernoemen.")]],
         "author": {"@type": "Person", "name": "Dennes Roes"}, "datePublished": "2026-12-16"},
        {"@type": "FAQPage", "@id": SITE_URL + "procesversneller/gegevens-zelf-downloaden/#faq",
         "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}]}
    faq_html = "".join(f"<details class=\"pvs-faq\"><summary>{_e(q)}</summary><p>{_e(a)}</p></details>" for q, a in faq)
    body = f"""{crumbs(pg, [("Procesversneller", "procesversneller"), ("Gegevens zelf downloaden", None)])}
<main class="subpage pvs pvd"><div class="wrap">
  <h1>Zo haal je je gegevens op voor je hypotheekadviseur</h1>
  <p class="pvs-bijgewerkt">16 december 2026 · Dennes Roes</p>
  <p class="lead">Je wilt een hypotheek. Je adviseur moet dan weten wat je verdient en hoeveel pensioen je later krijgt. Die gegevens haal je zelf op internet. Je hebt 3 bestanden nodig. Hier lees je stap voor stap hoe je dat doet.</p>
  <div class="pvs-kort"><h2>Sneller met de Procesversneller</h2>
    <p>Werkt je adviseur met de <a href="{pg.rel("procesversneller")}">Procesversneller</a>? Dan haal je je gegevens met DigiD in één keer op bij de officiële bronnen en deel je ze direct en beveiligd. Losse bestanden downloaden is dan niet nodig. Gebruik deze handleiding als je de bestanden zelf aanlevert.</p></div>
  <p class="btn-row"><a class="btn-out" href="{pg.rel("procesversneller")}">← Alles over de Procesversneller</a> <button type="button" class="btn-out" onclick="window.print()">Afdrukken</button></p>
  <figure class="pvs-fig wp-fig"><img src="{img("overzicht")}" alt="Drie bestanden van twee websites naar je adviseur: UWV-verzekeringsbericht (pdf) van Mijn UWV, pensioenoverzicht (pdf) en pensioenoverzicht (xml) van mijnpensioenoverzicht.nl" width="1344" height="466" loading="lazy">
    <figcaption>Overzicht: 3 bestanden van 2 websites.</figcaption></figure>

  <h2 class="wth">Wat heb je nodig?</h2>
  <ul>
    <li><strong>Je DigiD.</strong> Het makkelijkst is de DigiD-app op je telefoon. Heb je nog geen DigiD? Vraag die aan op <a href="https://www.digid.nl/" target="_blank" rel="noopener">digid.nl</a>. Dat duurt een paar dagen, want je krijgt een brief met een code.</li>
    <li><strong>Een computer of laptop.</strong> Het kan ook op je telefoon, maar op een computer gaat het makkelijker.</li>
    <li><strong>Een plek om de bestanden op te slaan.</strong> Meestal is dat de map Downloads.</li>
  </ul>
  <p class="pvs-let">Vraag je de hypotheek alleen aan? Dan heeft je adviseur 3 bestanden van jou nodig, en is alleen jouw DigiD genoeg. Vraag je de hypotheek samen aan, dan heeft je adviseur deze bestanden van jullie allebei nodig.</p>

  <h2 class="wth" id="uwv">Deel 1: Het UWV-verzekeringsbericht (pdf)</h2>
  <p><strong>Wat is het?</strong> Een overzicht van UWV. Hierop staat bij welke werkgevers je hebt gewerkt en hoeveel loon je kreeg. Je adviseur kan zo je inkomen controleren.</p>
  <figure class="pvs-fig wp-fig"><img src="{img("uwv-stappen")}" alt="Je UWV-verzekeringsbericht in 4 stappen: inloggen bij Mijn UWV, loongegevens openen, vinkjes goed zetten, pdf downloaden" width="1344" height="714" loading="lazy">
    <figcaption>Mijn UWV in 4 stappen.</figcaption></figure>
  <ol class="pvd-stap">
    <li><strong>Log in bij Mijn UWV.</strong> Ga naar <a href="https://www.uwv.nl/" target="_blank" rel="noopener">uwv.nl</a>, klik op <em>Inloggen</em>, kies <em>Mijn UWV</em> en log in met je DigiD.</li>
    <li><strong>Open je loongegevens.</strong> Kies in het menu voor <em>Persoonlijke gegevens</em>. Zoek het blok <em>Loongegevens</em> en klik op <em>Bekijken</em>.</li>
    <li><strong>Zet de vinkjes goed.</strong> Zoek het blok <em>Verzekeringsbericht</em>. Haal het vinkje bij <em>Burgerservicenummer</em> weg en zet het vinkje bij <em>Loongegevens</em> aan. Vraagt je adviseur om andere vinkjes? Volg dan wat je adviseur zegt.</li>
    <li><strong>Download de pdf.</strong> Klik op <em>Download printversie (pdf)</em>. Het bestand staat nu in je map Downloads. Open het en kijk of je werkgevers en je loon kloppen.</li>
  </ol>
  <p class="pvs-let"><strong>Let op: niet printen, niet scannen, naam niet veranderen.</strong> Het bestand heeft een digitaal stempel van UWV, een waarmerk. Zo weet je adviseur dat het bestand echt van UWV komt. Print of scan je het, dan is het waarmerk weg. Verander je de naam van het bestand, dan kan de software van je adviseur het soms niet lezen. Stuur het bestand dus precies zoals je het hebt gedownload.</p>
  <p><strong>Klopt er iets niet?</strong> Geef de juiste gegevens door aan UWV met het formulier <em>Correctieverzoek</em> op Mijn UWV. Vertel het ook aan je adviseur.</p>

  <h2 class="wth" id="pensioen">Deel 2: Je pensioenoverzicht (pdf)</h2>
  <p><strong>Wat is het?</strong> Een overzicht van al je pensioenen. Ook je AOW staat erop. Je adviseur ziet zo hoeveel inkomen je hebt als je met pensioen gaat. Dat is belangrijk, want je betaalt je hypotheek vaak ook nog als je met pensioen bent.</p>
  <figure class="pvs-fig wp-fig"><img src="{img("pensioen-stappen")}" alt="Eén route op mijnpensioenoverzicht.nl voor twee bestanden: inloggen, vraag beantwoorden, op Download klikken en dan PDF of XML kiezen" width="1344" height="734" loading="lazy">
    <figcaption>Mijnpensioenoverzicht: dezelfde route voor de pdf (deel 2) en het xml-bestand (deel 3).</figcaption></figure>
  <ol class="pvd-stap">
    <li><strong>Log in.</strong> Ga naar <a href="https://www.mijnpensioenoverzicht.nl/" target="_blank" rel="noopener">mijnpensioenoverzicht.nl</a>, klik op de knop om je pensioen te bekijken en log in met je DigiD.</li>
    <li><strong>Beantwoord de vraag.</strong> De website stelt een vraag over je situatie, bijvoorbeeld of je alleen woont of samenwoont. Vul de vraag in en klik door naar je pensioenoverzicht.</li>
    <li><strong>Klik op Download.</strong> Rechtsboven in het scherm staat een knop om je overzicht te downloaden, bijvoorbeeld <em>Download pensioenoverzicht</em>. Zit je op je telefoon of tablet? Klik dan eerst op het menu rechtsboven.</li>
    <li><strong>Kies PDF.</strong> Zie je de keuze <em>PDF zonder BSN</em>? Kies die dan. Sla het bestand op.</li>
  </ol>
  <p class="pvs-let"><strong>Let op:</strong> gebruik niet de knop <em>Print</em>. Dan krijg je niet het hele overzicht dat je adviseur nodig heeft.</p>

  <h2 class="wth" id="xml">Deel 3: Je pensioenoverzicht als xml-bestand</h2>
  <p><strong>Wat is het?</strong> Hetzelfde pensioenoverzicht, maar dan als computerbestand. Jij kunt het bijna niet lezen, de software van je adviseur wel. Je adviseur hoeft dan niets over te typen, zo komen er geen typfouten in je advies.</p>
  <ol class="pvd-stap">
    <li><strong>Stap 1 tot en met 3: hetzelfde als bij deel 2.</strong> Log in op mijnpensioenoverzicht.nl, beantwoord de vraag en klik rechtsboven op de knop om te downloaden. Tip: doe deel 2 en 3 in één keer. Download eerst de pdf, klik daarna nog een keer op de knop en kies XML.</li>
    <li><strong>Kies XML.</strong> Het bestand staat nu in je map Downloads. De naam eindigt op <em>.xml</em>.</li>
  </ol>
  <p class="pvs-let"><strong>Let op:</strong> open het xml-bestand niet en verander niets. Opent het toch, bijvoorbeeld in je browser? Sluit het dan zonder op te slaan. Sla je het op of verander je de naam, dan kan je adviseur het soms niet meer inlezen.</p>

  <h2 class="wth" id="versturen">Deel 4: Stuur de bestanden naar je adviseur</h2>
  <p>Controleer of je alle bestanden hebt:</p>
  <table class="hc"><thead><tr><th>Bestand</th><th>Waar haal je het?</th><th>Soort bestand</th></tr></thead><tbody>
    <tr><td>UWV-verzekeringsbericht</td><td>Mijn UWV</td><td>PDF</td></tr>
    <tr><td>Pensioenoverzicht</td><td>mijnpensioenoverzicht.nl</td><td>PDF</td></tr>
    <tr><td>Pensioenoverzicht</td><td>mijnpensioenoverzicht.nl</td><td>XML</td></tr></tbody></table>
  <ul>
    <li>Stuur de bestanden digitaal naar je adviseur.</li>
    <li>Gebruik de veilige manier die je adviseur je geeft, bijvoorbeeld een beveiligde uploadomgeving of een <a href="{pg.rel("sites/uwkluis-nl")}">klantportaal</a>.</li>
    <li>Stuur de bestanden zoals ze zijn: niet printen, niet scannen, niet hernoemen.</li>
    <li>Stuur alle 3 de bestanden in één keer. Dan kan je adviseur meteen verder.</li>
  </ul>

  <h2 class="wth" id="lukt-niet">Lukt het niet?</h2>
  <table class="hc"><thead><tr><th>Probleem</th><th>Wat kun je doen?</th></tr></thead><tbody>
    <tr><td>Ik heb geen DigiD</td><td>Vraag een DigiD aan op digid.nl. Je krijgt binnen een paar dagen een brief met een code.</td></tr>
    <tr><td>Ik kan het bestand niet vinden</td><td>Kijk in de map Downloads. Op een Apple-computer vind je die via Finder.</td></tr>
    <tr><td>De knop heet anders</td><td>Websites veranderen soms. Zoek naar het woord <em>Download</em>.</td></tr>
    <tr><td>De pdf opent in mijn browser</td><td>Klik op het pijltje of het download-icoontje om het bestand op te slaan.</td></tr>
    <tr><td>Het lukt echt niet</td><td>Neem contact op met je adviseur. Die helpt je verder.</td></tr></tbody></table>

  <h2 class="wth">Veelgestelde vragen</h2>
  {faq_html}
  <script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>
  <p>Lees ook <a href="{pg.rel("procesversneller")}">Procesversneller: alles op een rij</a> en <a href="{pg.rel("procesversneller/stukken-per-geldverstrekker")}">welke stukken per geldverstrekker vervallen</a> met brondata.</p>
</div></main>"""
    write("procesversneller/gegevens-zelf-downloaden",
          layout(pg, "Zo haal je je gegevens op voor je hypotheekadviseur (UWV en pensioenoverzicht)", body, None,
                 "Stap voor stap je UWV-verzekeringsbericht en je pensioenoverzicht (pdf en xml) downloaden met DigiD en veilig naar je hypotheekadviseur sturen."))


MHZ_URL = "https://aansluiten.mijnhuiszaken.nl/"
MHZ_INTRO = ("MijnHuiszaken is een online klantomgeving voor hypotheekadviseurs en makelaars. Je klant vindt er het actuele "
             "woningaanbod van NVM-makelaars, e-mailalerts, rekentools en de geschatte waarde van zijn eigen woning. "
             "De klant gaat zelf aan de slag, en jij blijft al vanaf de oriëntatie in beeld.")


YES_URL = "https://www.yes-co.nl/"
YES_INTRO = ("Yes-co is CRM-software voor makelaars: objecten en relaties beheren en woningen publiceren naar Funda en meer dan "
             "twintig andere woningsites, voor een vast en laag maandbedrag. Met koppelingen naar MijnHuiszaken, hypotheektools en "
             "digitaal ondertekenen werkt de makelaar nauw samen met de hypotheekadviseur.")


def render_yesco():
    """Yes-co: makelaarssoftware (bron: www.yes-co.nl, november 2026)."""
    pg = Page("yes-co")
    img = lambda f, alt: f'<img src="{pg.rel("bronnen/yes-co/" + f)}" alt="{esc(alt)}" loading="lazy">'
    voordelen = [
        ("Uitgebreid CRM voor makelaars", "Objecten en relaties beheren, overzichten, templates, exports, agenda en factuurregels, "
         "in de eigen huisstijl van je kantoor. Geschikt voor meerdere gebruikers en vestigingen met verschillende toegangsniveaus."),
        ("Publiceren naar 20+ kanalen", "Per object kies je naar welke kanalen je publiceert, of je publiceert in één keer naar alle "
         "gekoppelde kanalen: NVM/Funda, Funda in Business, Pararius, Huislijn, Huispedia, MijnHuiszaken, Woningbond en meer."),
        ("Samenwerken met de hypotheekadviseur", "Via MijnHuiszaken zoeken klanten woningen en delen ze documenten met makelaar en "
         "adviseur. Hypotheektools op de website laten bezoekers direct zien welke woningen financieel haalbaar zijn."),
        ("Digitaal ondertekenen en Wwft", "Koop- en huurakte wizard, digitaal ondertekenen, een digitaal opleveringsrapport en "
         "geïntegreerde Wwft- en UBO-checks."),
        ("Nieuwbouw en projecten", "Met de projectmodules beheren makelaars en projectontwikkelaars nieuwbouw- en uitpondprojecten "
         "van A tot Z, inclusief overzichten van geïnteresseerden, optanten en de status van bouwnummers."),
        ("Betalen wat je gebruikt", "Een volledig CRM voor een vast maandbedrag; extra functionaliteit en publicatiekanalen zet je "
         "aan via de App Market en betaal je alleen als je ze gebruikt."),
    ]
    blokken = "".join(f'<div class="wtwhy"><h3>{esc(t)}</h3><p>{esc(x)}</p></div>' for t, x in voordelen)
    voor_wie = [("Startende makelaars en zzp’ers", "startende-makelaars"), ("Grote makelaarskantoren", "grote-makelaarskantoren"),
                ("Projectontwikkelaars", "projectontwikkelaars"), ("Vastgoedbeheerders", "vastgoedbeheerders")]
    wie = "".join(f'<a class="wtbtn" href="{YES_URL}{u}/" target="_blank" rel="noopener">{esc(t)} <span aria-hidden="true">↗</span></a>' for t, u in voor_wie)
    pakket = ["Funda-koppeling", "Object- en relatiebeheer", "Overzichten", "Koop- en huurakte wizard", "Templates en snel printen",
              "Exports", "Digitaal opleveringsrapport", "Agenda", "Digitaal samenwerken via MijnHuiszaken.nl", "Factuurregels",
              "Gratis vermelding op Makelaarsbond.nl", "Gratis woningen publiceren op Woningbond.nl"]
    li = "".join(f"<li>{esc(x)}</li>" for x in pakket)
    faq = [
        ("Wat is Yes-co?", YES_INTRO),
        ("Wat heeft een hypotheekadviseur aan Yes-co?",
         "Werk je samen met een makelaar die Yes-co gebruikt, of heb je zelf makelaars in dienst, dan deel je klanten, woningen en "
         "documenten via MijnHuiszaken en de hypotheektools. Vanuit eBlinqx Connect kun je bovendien klantgegevens naar Yes-co exporteren."),
        ("Wat kost Yes-co?",
         "Er zijn twee abonnementen, Pro en Pro Plus, vanaf € 75 per maand (volgens yes-co.nl, november 2026). Extra functionaliteit en "
         "publicatiekanalen betaal je alleen als je ze gebruikt."),
        ("Wat kosten de hypotheektools van Yes-co?",
         "De volledige hypotheek toolset (zes rekentools) kost € 80 per maand en is per maand opzegbaar."),
    ]
    faq_html = "".join(f'<details class="wtfaq"><summary>{esc(q)}</summary><p>{esc(a)}</p></details>' for q, a in faq)
    faq_ld = json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]},
        ensure_ascii=False).replace("</", "<\\/")
    body = f"""{crumbs(pg, [("Makelaar Software: Yes-co", None)])}
<main class="subpage mhz"><div class="wrap">
  <h1>Makelaar Software: Yes-co</h1>
  <p class="lead">Hét CRM-systeem voor de makelaar: werk op jouw manier, met volledige vrijheid, voor een vast en laag maandbedrag.</p>
  <div class="mhz-intro"><div><p>{esc(YES_INTRO)}</p>
    <p class="btn-row"><a class="btn-out cta" href="{YES_URL}contact/" target="_blank" rel="noopener">Gratis demo aanvragen</a>
    <a class="btn-out" href="https://login.yes-co.com/" target="_blank" rel="noopener">Inloggen in Yes-co</a></p></div>
    <figure>{img("crm-apparaten.webp", "Yes-co op laptop, tablet en telefoon")}</figure></div>
  <h2 class="wth">Daarom kiezen kantoren voor Yes-co</h2>
  <div class="wtwhys">{blokken}</div>
  <div class="mhz-duo">
    <div><h2 class="wth">Publiceren naar alle kanalen</h2>
      <p>Via Yes-co publiceer je objecten naar diverse marketingkanalen, inclusief je eigen website. Per object kies je de kanalen, of je publiceert, trekt in of meldt af bij alle gekoppelde kanalen in één keer. Kanalen activeer en deactiveer je zelf, en er komen regelmatig nieuwe koppelingen bij.</p></div>
    <figure>{img("mcp-kanalen-new.webp", "Logo's van publicatiekanalen: Woningbond, MijnHuiszaken, Makelaarsbond, Huislijn, Funda, Pararius, Huispedia en meer")}</figure>
  </div>
  <div class="mhz-duo">
    <figure>{img("projecten.webp", "Schermen van de projectmodule in Yes-co")}</figure>
    <div><h2 class="wth">Projecten en nieuwbouw</h2>
      <p>Met de module Nieuwbouw Project beheer je als projectontwikkelaar of makelaar al je nieuwbouwprojecten en werk je geautomatiseerd samen met ontwikkelaar, makelaar en consument. Voor het uitponden van huurcomplexen gebruik je de module Bestaande Bouw Project. Dossier-, archief- en sleutelnummers worden automatisch toegekend.</p></div>
  </div>
  <div class="mhz-duo">
    <div><h2 class="wth">Digitaal ondertekenen</h2>
      <p>Maak koop- en huurcontracten met de wizard, altijd volgens de laatste regels, en laat ze met één druk op de knop digitaal ondertekenen. Met het digitaal opleveringsrapport en de geïntegreerde Wwft- en UBO-checks heb je alles in één systeem.</p></div>
    <figure>{img("tvv-ondertekenen.webp", "Digitaal ondertekenen op een tablet")}</figure>
  </div>
  <h2 class="wth">Voor wie?</h2>
  <div class="wtbtns">{wie}</div>
  <h2 class="wth">Abonnementen</h2>
  <div class="mhz-duo"><div class="mhz-prijs"><p class="mhz-bedrag">vanaf € 75,- <small>per maand</small></p>
    <p><strong>Yes-co Pro</strong> (max. 10 gebruikers) en <strong>Yes-co Pro Plus</strong> (onbeperkt aantal gebruikers, plus website-responseformulieren en Mailchimp-koppeling). Beide met:</p>
    <ul>{li}</ul>
    <p><a class="btn-out cta" href="{YES_URL}prijs/" target="_blank" rel="noopener">Bekijk de prijzen</a></p></div>
    <figure>{img("app-market.webp", "De Yes-co App Market met extra functionaliteiten")}<figcaption>Extra functies en kanalen zet je aan via de App Market.</figcaption></figure></div>
  <h2 class="wth" id="tools-voor-vastgoed">Tools voor vastgoed</h2>
  <p>Yes-co is samen met De Nationale Hypotheekbond het initiatief <a href="{pg.rel("tools-voor-vastgoed")}">Tools voor vastgoed</a>: vastgoed publiceren, een online klantdossier, rekentools voor je website en woningwaarderapporten. <a href="{pg.rel("tools-voor-vastgoed")}">Bekijk alle tools en prijzen</a>.</p>
  <p class="mhz-tip">Werk je als hypotheekadviseur samen met een makelaar? Combineer Yes-co met <a href="{pg.rel("mijnhuiszaken")}">MijnHuiszaken</a> en de <a href="{pg.rel("websitetools")}">websitetools</a>, en lees hoe je <a href="{pg.rel("kennisbank/gemakkelijk-klantgegevens-exporteren-naar-yes-co")}">klantgegevens vanuit eBlinqx Connect naar Yes-co exporteert</a>.</p>
  <h2 class="wth">Veelgestelde vragen</h2>
  {faq_html}
  <script type="application/ld+json">{faq_ld}</script>
  <h2 class="wth">Meer weten?</h2>
  <p>Vraag een vrijblijvende online demo aan via <a href="{YES_URL}contact/" target="_blank" rel="noopener">yes-co.nl</a>, mail <a href="mailto:info@yes-co.nl">info@yes-co.nl</a> of bel <a href="tel:+31365238455">036 523 84 55</a>.</p>
  <p class="src">Bron: <a href="{YES_URL}" target="_blank" rel="noopener">www.yes-co.nl</a> (stand 4 november 2026). Prijzen en voorwaarden kunnen wijzigen.</p>
</div></main>"""
    write("yes-co", layout(pg, "Makelaar Software: Yes-co", body, None,
                           "Yes-co: CRM-software voor makelaars. Objecten en relaties beheren, publiceren naar Funda en 20+ woningsites, "
                           "digitaal ondertekenen, Wwft-checks en samenwerken met de hypotheekadviseur via MijnHuiszaken."))


ABS_URL = "https://www.actiefbeheerscan.nl/"
ABS_INTRO = ("Actiefbeheerscan is een tool voor nazorg, klantbeheer en leads van Blinqx Verzekering & Hypotheek. Je stuurt je "
             "klant een uitnodiging voor een digitaal formulier, de klant vult zijn actuele situatie in en jij ziet direct waar "
             "verbeteringen of besparingen mogelijk zijn.")
ABS_FORMULIEREN = [
    ("Jaarlijkse nazorg", "yearly", "PzSDxcFYAsLw6jCq", "Periodieke check van de situatie van je klant."),
    ("Status hypotheek", "house", "GlYSvar7ShpvgOdk", "Past de hypotheek nog bij de situatie en wensen van je klant?"),
    ("Extra aflossen?", "aflossingsvrij", "bBPNYc7RHSPSaU9g", "Inventariseer of je klant wil of kan aflossen."),
    ("Gerust met pensioen?", "retirement", "dKQGiagOZA1wjcEl", "Breng de pensioenwensen en -situatie in kaart."),
    ("Overlijdensrisico", "orv", "YeGIdMf9qGpZvKtW", "Controleer of de dekking nog aansluit."),
    ("Uitvaartverzekering", "funeral", "EdvsaUPDAl10ANAi", "Check de uitvaartdekking van je klant."),
    ("Schadeverzekering", "injury", "C2X3Ldey3KEre5cV", "Actualiseer de gegevens voor de schadeverzekeringen."),
    ("Bedrijfsverzekering", "business-2", "AtfDGyjfOkO5mwAE", "Nazorg voor zakelijke klanten."),
    ("Autoverzekering", "car", "FmvJRpOQLjHWpCfP", "Klopt de autoverzekering nog met de situatie?"),
    ("Klanttevredenheid", "customer", "pmIZrVhGuf00mDkj", "Meet hoe tevreden je klanten zijn."),
]


def render_actiefbeheerscan():
    """Actiefbeheerscan: digitale formulieren voor nazorg en beheer (bron: www.actiefbeheerscan.nl, november 2026)."""
    pg = Page("actiefbeheerscan")
    img = lambda f, alt: f'<img src="{pg.rel("bronnen/actiefbeheerscan/" + f)}" alt="{esc(alt)}" loading="lazy">'
    voordelen = [
        ("Eenvoud", "Start met Actiefbeheerscan zonder enige technische kennis. De digitale formulieren worden volledig voor je "
         "ingericht en afgestemd op je kantoor."),
        ("Flexibiliteit", "Richt Actiefbeheerscan in zoals dat past binnen jouw organisatie. Pas de templates naar eigen inzicht "
         "aan of stel zelf nieuwe formulieren samen."),
        ("Veilig & zeker", "Ontvang en bewaar actuele klantgegevens op een veilige wijze."),
        ("Nazorg op de automatische piloot", "Verstuur uitnodigingen in één keer, eventueel met een automatische reminder. Zo "
         "voldoe je eenvoudig aan je periodieke nazorg en houd je meer tijd over voor het gesprek met je klant."),
        ("Leads uit je bestaande klanten", "Bestaande klanten zijn je meest waardevolle bezit. De antwoorden laten zien waar "
         "een hypotheek, pensioen of verzekering niet meer past: aanleiding voor een nieuw gesprek."),
        ("Ook op je website", "Je gebruikt de formulieren onbeperkt op je eigen website, zodat ook bezoekers hun situatie aan "
         "je doorgeven."),
    ]
    blokken = "".join(f'<div class="wtwhy"><h3>{esc(t)}</h3><p>{esc(x)}</p></div>' for t, x in voordelen)
    stappen = [
        ("Stuur een uitnodigingsmail", "Stuur via het systeem een uitnodigingsmail naar de klant met een toelichting op het "
         "formulier en het belang daarvan. Eventueel met automatische reminder."),
        ("De klant vult het digitale formulier in", "De klant doorloopt het formulier en vult actuele informatie in over zijn "
         "of haar situatie."),
        ("Vind verbeteringen of besparingen", "Je krijgt hiervan bericht en hebt direct inzicht in mogelijke verbeteringen "
         "of besparingen."),
    ]
    stap_html = "".join(f"<li><strong>{esc(t)}</strong><br>{esc(x)}</li>" for t, x in stappen)
    forms = "".join(
        f'<a class="abs-form" href="https://formulier.actiefbeheerscan.nl/s/{code}" target="_blank" rel="noopener">'
        f'<img src="{pg.rel("bronnen/actiefbeheerscan/" + ic + ".svg")}" alt="" loading="lazy">'
        f'<span><strong>{esc(t)}</strong><small>{esc(x)}</small><em>Bekijk formulier ›</em></span></a>'
        for t, ic, code, x in ABS_FORMULIEREN)
    faq = [
        ("Wat is Actiefbeheerscan?", ABS_INTRO),
        ("Welke digitale formulieren zijn er?",
         "Er zijn templates voor jaarlijkse nazorg, status hypotheek, extra aflossen, pensioen, overlijdensrisico, "
         "uitvaartverzekering, schadeverzekering, bedrijfsverzekering, autoverzekering en klanttevredenheid. Je past ze naar "
         "eigen inzicht aan en kunt ook eigen formulieren toevoegen."),
        ("Heb ik technische kennis nodig?",
         "Nee. De digitale formulieren worden volledig voor je ingericht en afgestemd op je kantoor."),
        ("Wat kost Actiefbeheerscan?",
         "€ 39,- per maand plus eenmalig € 159,- inrichtingskosten. Daarvoor verstuur je 1.000 formulieren per maand, gebruik je "
         "de formulieren onbeperkt op je website en stel je zelf formulieren samen (tarief volgens actiefbeheerscan.nl, "
         "november 2026)."),
        ("Bij wie kan ik terecht met vragen?",
         "Voor ondersteuning bij het maken of koppelen van formulieren: 085 401 16 71 (maandag t/m vrijdag 09:00–17:30) of "
         "service@dutchmedialab.nl. Voor informatie en een demo: relatie-vh@blinqx.tech of 020 758 21 11."),
    ]
    faq_html = "".join(f'<details class="wtfaq"><summary>{esc(q)}</summary><p>{esc(a)}</p></details>' for q, a in faq)
    faq_ld = json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]},
        ensure_ascii=False).replace("</", "<\\/")
    body = f"""{crumbs(pg, [("Actiefbeheerscan", None)])}
<main class="subpage mhz"><div class="wrap">
  <h1>Actiefbeheerscan</h1>
  <p class="lead">Jouw klanten ontzorgen, nu en in de toekomst: eenvoudige nazorg, beheer en leads met digitale formulieren.</p>
  <div class="mhz-intro"><div><p>{esc(ABS_INTRO)}</p>
    <p>Bestaande klanten zijn je meest waardevolle bezit. Met Actiefbeheerscan geef je periodieke nazorg snel en gemakkelijk invulling, zorg je voor een positieve klantervaring en houd je meer tijd over om met je klant in gesprek te gaan.</p>
    <p class="btn-row"><a class="btn-out cta" href="{ABS_URL}contact/" target="_blank" rel="noopener">Demo aanvragen</a>
    <a class="btn-out" href="https://formulier.actiefbeheerscan.nl/login" target="_blank" rel="noopener">Inloggen</a></p></div>
    <figure>{img("header.webp", "Digitaal formulier van Actiefbeheerscan op laptop en telefoon")}</figure></div>
  <h2 class="wth">Waarom Actiefbeheerscan?</h2>
  <div class="wtwhys">{blokken}</div>
  <div class="mhz-duo">
    <div><h2 class="wth">Hoe werkt Actiefbeheerscan?</h2><ol class="abs-stappen">{stap_html}</ol></div>
    <figure>{img("resultaat.webp", "Tevreden adviseur")}</figure>
  </div>
  <h2 class="wth" id="digitale-formulieren">De digitale formulieren</h2>
  <p>Je kunt de templates naar eigen inzicht aanpassen en eigen formulieren toevoegen. Bekijk de voorbeelden:</p>
  <div class="abs-forms">{forms}</div>
  <p class="mhz-tip">Let op: dit zijn voorbeeldformulieren. Wat je hier invult, komt niet bij een adviseur terecht.</p>
  <h2 class="wth">Tarieven</h2>
  <div class="mhz-prijs"><p class="mhz-bedrag">€ 39,- <small>per maand</small></p>
    <ul><li>1.000 formulieren per maand versturen</li><li>Onbeperkt gebruik op je website</li><li>Toegang tot de digitale formulieren</li><li>Zelf digitale formulieren samenstellen</li></ul>
    <p>Eenmalige inrichtingskosten: € 159,-</p>
    <p><a class="btn-out cta" href="{ABS_URL}contact/" target="_blank" rel="noopener">Neem contact op</a></p></div>
  <p class="mhz-tip">Tip: combineer Actiefbeheerscan met de <a href="{pg.rel("websitetools")}">websitetools</a> en <a href="{pg.rel("mijnhuiszaken")}">MijnHuiszaken</a>. Zo houd je zowel nieuwe als bestaande klanten in beeld.</p>
  <h2 class="wth">Veelgestelde vragen</h2>
  {faq_html}
  <script type="application/ld+json">{faq_ld}</script>
  <h2 class="wth">Contact</h2>
  <p><strong>Ondersteuning</strong> bij het maken van een digitaal formulier of het koppelen van Actiefbeheerscan: bel <a href="tel:+31854011671">085 401 16 71</a> (maandag t/m vrijdag 09:00–17:30) of mail <a href="mailto:service@dutchmedialab.nl">service@dutchmedialab.nl</a>.</p>
  <p><strong>Informatie en demo:</strong> neem contact op met Milan Akavia (<a href="mailto:milan.akavia@blinqx.tech">milan.akavia@blinqx.tech</a>) of Jeroen Oversteegen (<a href="mailto:jeroen.oversteegen@blinqx.tech">jeroen.oversteegen@blinqx.tech</a>), mail <a href="mailto:relatie-vh@blinqx.tech">relatie-vh@blinqx.tech</a>, bel <a href="tel:+31207582111">020 758 21 11</a> of kijk op <a href="{ABS_URL}contact/" target="_blank" rel="noopener">actiefbeheerscan.nl/contact</a>.</p>
  <p class="src">Bron: <a href="{ABS_URL}" target="_blank" rel="noopener">www.actiefbeheerscan.nl</a> (stand 4 november 2026). Tarieven en voorwaarden kunnen wijzigen.</p>
</div></main>"""
    write("actiefbeheerscan", layout(pg, "Actiefbeheerscan: digitale formulieren voor nazorg en beheer", body, None,
                                     "Actiefbeheerscan: eenvoudige nazorg, klantbeheer en leads met digitale formulieren voor "
                                     "hypotheek, pensioen en verzekeringen. € 39 per maand, volledig voor je ingericht."))


HRA_URL = "https://www.hypotheekrente-app.nl/"
HRA_INTRO = ("De Hypotheekrente-app van De Nationale Hypotheekbond zet alle actuele hypotheekrentes bij de hand: dagelijks "
             "bijgewerkt, van variabel tot 30 jaar vast, van alle actieve en inactieve geldverstrekkers. De app is gratis te "
             "downloaden in de App Store en Google Play, en is ook verkrijgbaar als eigen app in de look & feel van je kantoor.")
HRA_TOOLS = [
    ("Renteoverzicht met rentevergelijker", "https://consumenten.hypotheekbond.nl/rekentools/hypotheekrente-overzicht-met-rentevergelijker/"),
    ("Renteoverzicht", "https://consumenten.hypotheekbond.nl/rekentools/hypotheekrente-overzicht/"),
    ("Maximale hypotheek", "https://consumenten.hypotheekbond.nl/rekentools/bereken-je-maximale-hypotheek/"),
    ("Oversluitcheck", "https://consumenten.hypotheekbond.nl/rekentools/hypotheekcheck-bespaarcheck/"),
    ("Kan ik deze woning kopen?", "https://consumenten.hypotheekbond.nl/rekentools/kan-ik-deze-woning-kopen/"),
    ("Maandlast berekenen", "https://consumenten.hypotheekbond.nl/rekentools/maandlasten-hypotheek-berekenen/"),
    ("Woningwaarde berekenen", "http://www.rwwr.nl/woningwaarderapport/"),
    ("ORV-premie berekenen", "https://consumenten.hypotheekbond.nl/rekentools/kan-ik-besparen-op-mijn-overlijdensrisico-verzekering/"),
]


def render_hypotheekrenteapp():
    """Hypotheekrente-app van De Nationale Hypotheekbond (bron: www.hypotheekrente-app.nl, november 2026)."""
    pg = Page("hypotheekrente-app")
    voordelen = [
        ("Altijd actueel", "De rentes worden elke dag bijgewerkt."),
        ("Alle rentes", "Van variabel tot 30 jaar vast: alles is in één oogopslag inzichtelijk."),
        ("Alle geldverstrekkers", "Zowel actieve als inactieve geldverstrekkers worden getoond."),
        ("Gratis voor je klant", "De app is gratis te downloaden voor iPhone en Android."),
        ("In je eigen huisstijl", "Wil je een eigen app met actuele rentetarieven? Die is te krijgen in de look & feel van je "
         "kantoor, zodat je klant jouw naam ziet bij elke renteberekening."),
        ("Reden voor contact", "Rente is hét moment om met je klant in gesprek te gaan: bij een renteverlenging, oversluiten "
         "of een aankoop. Met de app blijf jij het aanspreekpunt."),
    ]
    blokken = "".join(f'<div class="wtwhy"><h3>{esc(t)}</h3><p>{esc(x)}</p></div>' for t, x in voordelen)
    tools = "".join(f'<li><a href="{esc(u)}" target="_blank" rel="noopener">{esc(t)}</a></li>' for t, u in HRA_TOOLS)
    faq = [
        ("Wat is de Hypotheekrente-app?", HRA_INTRO),
        ("Hoe vaak worden de rentes bijgewerkt?", "Elke dag."),
        ("Kan ik de app in mijn eigen huisstijl krijgen?",
         "Ja, de app is beschikbaar in de look & feel van je eigen kantoor. Neem contact op voor de mogelijkheden en kosten."),
        ("Waar download ik de app?", "Gratis in de App Store (iPhone) en Google Play (Android)."),
    ]
    faq_html = "".join(f'<details class="wtfaq"><summary>{esc(q)}</summary><p>{esc(a)}</p></details>' for q, a in faq)
    faq_ld = json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]},
        ensure_ascii=False).replace("</", "<\\/")
    body = f"""{crumbs(pg, [("Hypotheekrente-app", None)])}
<main class="subpage mhz"><div class="wrap">
  <h1>Hypotheekrente-app</h1>
  <p class="lead">Alle actuele rentetarieven bij de hand, voor jou en je klant.</p>
  <div class="mhz-intro"><div><p>{esc(HRA_INTRO)}</p>
    <p class="btn-row"><a class="btn-out cta" href="https://apps.apple.com/nl/app/hypotheekbond/id1047122249" target="_blank" rel="noopener">Download in de App Store</a>
    <a class="btn-out" href="https://play.google.com/store/apps/details?id=nl.hypotheekbond.renteoverzicht" target="_blank" rel="noopener">Download in Google Play</a></p></div>
    <figure><img src="{pg.rel("bronnen/hypotheekrente-app/mockup.webp")}" alt="De Hypotheekrente-app op een telefoon met het renteoverzicht" loading="lazy"></figure></div>
  <h2 class="wth">Waarom de Hypotheekrente-app?</h2>
  <div class="wtwhys">{blokken}</div>
  <p class="mhz-tip">Let op: de rentes in de app zijn indicatief en geen aanbod of advies. De werkelijke rente hangt af van de situatie van je klant en de voorwaarden van de geldverstrekker.</p>
  <h2 class="wth">Een eigen app met actuele rentetarieven?</h2>
  <p>Neem contact op voor een app in de look & feel van je kantoor: mail <a href="mailto:hello@blinqx.tech">hello@blinqx.tech</a>, bel <a href="tel:+31207582111">020 758 21 11</a> of gebruik het contactformulier op <a href="{HRA_URL}" target="_blank" rel="noopener">hypotheekrente-app.nl</a>.</p>
  <h2 class="wth">Meer tools van De Nationale Hypotheekbond</h2>
  <p>Tools voor consumenten die je eenvoudig op je website integreert (zie ook <a href="{pg.rel("websitetools")}">Websitetools</a>):</p>
  <ul>{tools}</ul>
  <h2 class="wth">Veelgestelde vragen</h2>
  {faq_html}
  <script type="application/ld+json">{faq_ld}</script>
  <p class="src">Bron: <a href="{HRA_URL}" target="_blank" rel="noopener">www.hypotheekrente-app.nl</a> (stand 4 november 2026).</p>
</div></main>"""
    write("hypotheekrente-app", layout(pg, "Hypotheekrente-app: alle actuele rentes bij de hand", body, None,
                                       "De gratis Hypotheekrente-app van De Nationale Hypotheekbond: dagelijks bijgewerkte "
                                       "hypotheekrentes van alle geldverstrekkers, ook als app in je eigen huisstijl."))


TVV_URL = "https://www.toolsvoorvastgoed.nl/"
TVV_INTRO = ("Tools voor vastgoed is een initiatief van Yes-co en De Nationale Hypotheekbond: slimme online tools voor álle "
             "vastgoedprofessionals. Een vastgoed-CRM, een online klantomgeving, rekentools, geautomatiseerde woningwaarderapporten "
             "en je eigen vastgoedwebsite, om efficiënt en kostenbewust te werken en je klant tegelijk een optimale beleving te bieden.")
TVV_TOOLS = [("Bereken de maandlasten", "maandlasten-berekenen"), ("Kan ik deze woning kopen?", "kan-ik-deze-woning-kopen"),
             ("Duurzaamheidsrapport van je woning", "duurzaamheidsprofiel"), ("Wat kan ik lenen met mijn huurlasten?", "huren-naar-kopen"),
             ("Bereken je maximale hypotheek", "maximale-hypotheek"), ("Hypotheekrente top 5", "hypotheekrente")]


def render_toolsvoorvastgoed():
    """Tools voor vastgoed: initiatief van Yes-co en De Nationale Hypotheekbond (bron: www.toolsvoorvastgoed.nl, november 2026)."""
    pg = Page("tools-voor-vastgoed")
    img = lambda f, alt: f'<img src="{pg.rel("bronnen/yes-co/" + f)}" alt="{esc(alt)}" loading="lazy">'
    tools = "".join(f'<li><a href="{TVV_URL}tools/{u}/" target="_blank" rel="noopener">{esc(t)}</a></li>' for t, u in TVV_TOOLS)
    faq = [
        ("Wat is Tools voor vastgoed?", TVV_INTRO),
        ("Welke rekentools zitten in de hypotheek toolset?",
         "Maandlasten berekenen, Kan ik deze woning kopen?, duurzaamheidsrapport van je woning, Wat kan ik lenen met mijn "
         "huurlasten?, maximale hypotheek en hypotheekrente top 5."),
        ("Wat kost de hypotheek toolset?", "De volledige hypotheek toolset (zes rekentools) kost € 80 per maand en is per maand opzegbaar."),
        ("Moet de bezoeker inloggen?", "Nee. De bezoeker krijgt direct een actuele berekening en wordt uitgenodigd om contact met je "
         "op te nemen voor persoonlijk advies."),
        ("Werken de tools op mijn website?", "Ja. De tools zijn geschikt voor iedere website, direct en volledig embedded te "
         "installeren en met ieder systeem te koppelen."),
    ]
    faq_html = "".join(f'<details class="wtfaq"><summary>{esc(q)}</summary><p>{esc(a)}</p></details>' for q, a in faq)
    faq_ld = json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]},
        ensure_ascii=False).replace("</", "<\\/")
    body = f"""{crumbs(pg, [("Tools voor vastgoed", None)])}
<main class="subpage mhz"><div class="wrap">
  <h1>Tools voor vastgoed</h1>
  <p class="lead">Slimme online tools voor álle vastgoedprofessionals: werk efficiënt en geef je klant een optimale beleving.</p>
  <div class="mhz-intro"><div><p>{esc(TVV_INTRO)}</p>
    <p class="btn-row"><a class="btn-out cta" href="{TVV_URL}contact/" target="_blank" rel="noopener">Neem contact op</a>
    <a class="btn-out" href="{TVV_URL}" target="_blank" rel="noopener">Naar toolsvoorvastgoed.nl</a></p></div>
    <figure>{img("hypotheektoolset.webp", "De hypotheektoolset op verschillende schermen")}</figure></div>
  <h2 class="wth">Het aanbod</h2>
  <div class="wtwhys">
    <div class="wtwhy">{img("tvv-publiceren.webp", "Woningzoekers bekijken het aanbod")}<h3>Vastgoed publiceren</h3><p>Met Yes-co beheer je vastgoedobjecten en relaties en publiceer je met één druk op de knop naar Funda, Jaap, Huislijn, Pararius of je eigen website. Inclusief wizard voor koop- en huurovereenkomsten, Wwft-checks en digitaal ondertekenen; geschikt voor verkoop, verhuur, aankoop, aanhuur, nieuwbouw en bedrijfsonroerendgoed.</p></div>
    <div class="wtwhy">{img("mijnhuiszaken-hypotheek-berekenen.webp", "Hypotheek berekenen in MijnHuiszaken")}<h3>Online klantdossier</h3><p>Met <a href="{pg.rel("mijnhuiszaken")}">MijnHuiszaken</a> nodig je je klant per mail uit voor een eigen, beveiligde omgeving: hypotheekberekening met actuele rentes, het volledige woningaanbod met realtime alerts, en losse diensten zoals een waarderapport, kadastrale kaart of uittreksel van de hypotheek- of eigendomsakte. Makelaar en adviseur wisselen onderling leads uit.</p></div>
    <div class="wtwhy">{img("hypotheektoolset.webp", "De hypotheektoolset op verschillende schermen")}<h3>Rekentools voor je website</h3><p>Maandlasten, ‘Kan ik deze woning kopen?’, duurzaamheidsrapport, ‘Wat kan ik lenen met mijn huurlasten?’, maximale hypotheek en hypotheekrente top 5. De tools rekenen realtime met actuele rentes en alle aanbieders, en nodigen de bezoeker altijd uit om contact met jou op te nemen. Zie ook de <a href="{pg.rel("websitetools")}">websitetools</a>.</p></div>
    <div class="wtwhy">{img("tvv-woningwaarderapport.webp", "Woningwaarderapport")}<h3>Woningwaarderapport</h3><p>Geef je klant een geautomatiseerd overzicht van de waarde van zijn woning, een sterke aanleiding voor een gesprek over verkopen, verhuizen of de hypotheek aanpassen. <a href="{pg.rel("woningwaarderapport")}">Meer over het woningwaarderapport</a>.</p></div>
  </div>
  <div class="mhz-duo"><div><h3>Starten als makelaar?</h3>
  <p>Yes-co is geschikt voor alle makelaars, aangesloten bij NVM, Vastgoedpro of VBO, of ongebonden. Zo start je:</p>
  <ol><li>Vraag via Funda een Tiara-aansluitnummer aan.</li><li>Neem contact op voor een demo van de software.</li><li>Voer je klanten en vastgoedobjecten in.</li><li>Publiceer je objecten zodra je er klaar voor bent.</li></ol></div>
  <figure>{img("tvv-startende-makelaar.webp", "Yes-co op laptop, tablet en telefoon voor de startende makelaar")}</figure></div>
  <table class="mhz-tabel"><thead><tr><th>Dienst (toolsvoorvastgoed.nl)</th><th>Prijs</th></tr></thead><tbody>
    <tr><td>Hypotheek toolset (6 rekentools, per maand opzegbaar)</td><td>€ 80 per maand</td></tr>
    <tr><td>MijnHuiszaken online klantdossier</td><td>€ 79 per maand</td></tr></tbody></table>
  <h2 class="wth">Kansrijke leads met de hypotheektools</h2>
  <p>De online hypotheektools geven geen standaard hypotheekberekening: het zijn universele plug-ins die rekenen met actuele rentes en aanbieders. Je biedt je klant optimale service, ontvangt direct kansrijke leads, en je klant is beter voorbereid als jullie in gesprek gaan.</p>
  <div class="mhz-duo">
    <div><h3>Voor de consument</h3><ul><li>Hoeft niet in te loggen</li><li>Krijgt direct een actuele berekening</li><li>Wordt altijd uitgenodigd om contact met je op te nemen voor persoonlijk advies</li></ul></div>
    <div><h3>Voor de vastgoedprofessional</h3><ul><li>Geschikt voor iedere website, direct te installeren</li><li>Volledig embedded, met ieder systeem te koppelen</li><li>Realtime berekeningen met actuele rentes en alle aanbieders</li></ul></div>
  </div>
  <p>Probeer de tools:</p>
  <ul>{tools}</ul>
  <p class="mhz-tip">Let op: de uitkomsten van de rekentools zijn indicatief en geen hypotheekadvies. De tools nodigen de bezoeker daarom altijd uit voor persoonlijk advies.</p>
  <p>Zie ook: <a href="{pg.rel("yes-co")}">Makelaar Software: Yes-co</a>, <a href="{pg.rel("mijnhuiszaken")}">MijnHuiszaken</a> en de <a href="{pg.rel("websitetools")}">websitetools</a>.</p>
  <h2 class="wth">Veelgestelde vragen</h2>
  {faq_html}
  <script type="application/ld+json">{faq_ld}</script>
  <h2 class="wth">Meer weten?</h2>
  <p>Neem vrijblijvend contact op: mail <a href="mailto:info@toolsvoorvastgoed.nl">info@toolsvoorvastgoed.nl</a>, bel <a href="tel:+31365238455">036 523 84 55</a> of kijk op <a href="{TVV_URL}contact/" target="_blank" rel="noopener">toolsvoorvastgoed.nl</a>.</p>
  <p class="src">Bron: <a href="{TVV_URL}" target="_blank" rel="noopener">www.toolsvoorvastgoed.nl</a> (stand 4 november 2026). Prijzen en voorwaarden kunnen wijzigen.</p>
</div></main>"""
    write("tools-voor-vastgoed", layout(pg, "Tools voor vastgoed: slimme online tools voor vastgoedprofessionals", body, None,
                                        "Tools voor vastgoed van Yes-co en De Nationale Hypotheekbond: vastgoed publiceren, online "
                                        "klantdossier, hypotheek toolset (€ 80 per maand) en woningwaarderapport."))


def render_woningwaarderapport():
    """Woningwaarderapport (bron: www.toolsvoorvastgoed.nl/woningwaarde-rapport, november 2026)."""
    pg = Page("woningwaarderapport")
    img = lambda f, alt: f'<img src="{pg.rel("bronnen/yes-co/" + f)}" alt="{esc(alt)}" loading="lazy">'
    url = TVV_URL + "woningwaarde-rapport/"
    voordelen = [
        ("Overzicht van de woningwaarde", "Je klant krijgt een geautomatiseerd rapport met de geschatte waarde van zijn of haar woning."),
        ("Aanleiding voor een gesprek", "Een woningwaarde is hét moment om te praten over verkopen, verhuizen, extra lenen of de "
         "hypotheek aanpassen."),
        ("Weten wat je klant van plan is", "Bij de aanvraag geeft de klant aan waarom hij een waardeschatting wil (hypotheek "
         "aanpassen, kopen, verkopen of nieuwsgierig) en of en wanneer hij wil verhuizen."),
        ("Ook voor bestaande klanten", "Laat klanten in je portefeuille zien wat hun woning nu waard is en ontdek wie er in "
         "beweging komt."),
    ]
    blokken = "".join(f'<div class="wtwhy"><h3>{esc(t)}</h3><p>{esc(x)}</p></div>' for t, x in voordelen)
    faq = [
        ("Wat is het woningwaarderapport?", "Een geautomatiseerd overzicht van de geschatte waarde van een woning, aangeboden via "
         "Tools voor vastgoed (Yes-co en De Nationale Hypotheekbond)."),
        ("Kan ik een voorbeeld zien?", "Ja. Op toolsvoorvastgoed.nl vraag je gratis een voorbeeldrapport aan, zoals je klant het ook "
         "ontvangt. Je vult postcode, huisnummer, de reden van de waardeschatting en je contactgegevens in."),
        ("Kan ik het rapport ook vanuit eBlinqx Connect ophalen?", "Ja, met PortefeuilleSignalen haal je de woningwaarde van een "
         "dossier op via de knop ‘Woningwaarde’ onder het tabblad Berekeningen. Zie het kennisbankartikel over woningwaarde berekenen."),
        ("Is het woningwaarderapport een taxatie?", "Nee. Het is een geautomatiseerde schatting en geen gevalideerd taxatierapport. "
         "Voor een hypotheekaanvraag is meestal een taxatie door een erkend taxateur nodig."),
    ]
    faq_html = "".join(f'<details class="wtfaq"><summary>{esc(q)}</summary><p>{esc(a)}</p></details>' for q, a in faq)
    faq_ld = json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]},
        ensure_ascii=False).replace("</", "<\\/")
    body = f"""{crumbs(pg, [("Woningwaarderapport", None)])}
<main class="subpage mhz"><div class="wrap">
  <h1>Woningwaarderapport</h1>
  <p class="lead">Bied je klant een overzicht van de waarde van zijn woning, en een goede reden om met jou in gesprek te gaan.</p>
  <div class="mhz-intro"><div><p>Met het woningwaarderapport van <a href="{pg.rel("tools-voor-vastgoed")}">Tools voor vastgoed</a> geef je je klant een geautomatiseerd overzicht van de waarde van zijn of haar woning. Een sterke aanleiding voor een gesprek over verkopen, verhuizen of de hypotheek aanpassen.</p>
    <p>Benieuwd hoe het eruitziet? Vraag gratis een voorbeeldrapport aan, precies zoals je klant het ontvangt.</p>
    <p class="btn-row"><a class="btn-out cta" href="{url}" target="_blank" rel="noopener">Gratis voorbeeldrapport aanvragen</a>
    <a class="btn-out" href="{TVV_URL}contact/" target="_blank" rel="noopener">Neem contact op</a></p></div>
    <figure>{img("tvv-woningwaarderapport.webp", "Woningwaarderapport in de hand")}</figure></div>
  <h2 class="wth">Waarom een woningwaarderapport?</h2>
  <div class="wtwhys">{blokken}</div>
  <h2 class="wth">Zo vraag je een voorbeeldrapport aan</h2>
  <ol class="abs-stappen">
    <li><strong>Vul het adres in</strong><br>Postcode, huisnummer en eventueel een toevoeging.</li>
    <li><strong>Geef de reden op</strong><br>Hypotheek aanpassen, verkopen, kopen, verkopen en kopen, of nieuwsgierig; en of en wanneer er een verhuizing gepland is.</li>
    <li><strong>Vul je contactgegevens in</strong><br>Bedrijfsnaam, naam, e-mailadres en eventueel telefoonnummer. Je ontvangt het rapport per e-mail.</li>
  </ol>
  <h2 class="wth">In eBlinqx Connect</h2>
  <p>Werk je met PortefeuilleSignalen, dan haal je de woningwaarde van een dossier op via de knop ‘Woningwaarde’ onder het tabblad Berekeningen. Lees meer in <a href="{pg.rel("kennisbank/woningwaarde-duurzaamheid-en-maximale-hypotheek-berekenen")}">Woningwaarde, duurzaamheid en maximale hypotheek berekenen</a>.</p>
  <p class="mhz-tip">Let op: het woningwaarderapport is een geautomatiseerde schatting, geen taxatierapport en geen advies. Communiceer de waarde als indicatie naar je klant.</p>
  <p>Zie ook: <a href="{pg.rel("tools-voor-vastgoed")}">Tools voor vastgoed</a>, <a href="{pg.rel("mijnhuiszaken")}">MijnHuiszaken</a> (met woningwaarde in het klantdashboard) en de <a href="{pg.rel("websitetools")}">websitetools</a>.</p>
  <h2 class="wth">Veelgestelde vragen</h2>
  {faq_html}
  <script type="application/ld+json">{faq_ld}</script>
  <h2 class="wth">Meer weten?</h2>
  <p>Mail <a href="mailto:info@toolsvoorvastgoed.nl">info@toolsvoorvastgoed.nl</a> of bel <a href="tel:+31365238455">036 523 84 55</a>.</p>
  <p class="src">Bron: <a href="{url}" target="_blank" rel="noopener">toolsvoorvastgoed.nl/woningwaarde-rapport</a> (stand 4 november 2026).</p>
</div></main>"""
    write("woningwaarderapport", layout(pg, "Woningwaarderapport: de waarde van de woning van je klant", body, None,
                                        "Woningwaarderapport van Tools voor vastgoed: geef je klant een geautomatiseerd overzicht "
                                        "van de woningwaarde en ontdek wie wil verkopen, verhuizen of de hypotheek aanpassen."))


PARTNERS_URL = "https://verzekeringhypotheek.blinqx.tech/partners"
PARTNER_EIGEN = {  # partner-slug -> eigen pagina op deze site
    "mijnhuiszaken": ("mijnhuiszaken", "MijnHuiszaken"),
    "yes-co-eblinqx-makelaars-software": ("yes-co", "Makelaar Software: Yes-co"),
    "gratis-woningwaarde-rapport": ("woningwaarderapport", "Woningwaarderapport"),
    "rekentools-voor-op-de-website": ("websitetools", "Websitetools"),
}
PARTNER_TITEL = {"duurzaamheidsprofiel-gratis-duurzaamheidsrapport": "Duurzaamheidsprofiel: gratis duurzaamheidsrapport",
                 "hypothecair-planner-nvhp": "Hypothecair planner (NVHP): partner van Blinqx"}
PARTNER_SAMENVATTING = {"rekentools-voor-op-de-website": "Rekentools van Hypotheekbond voor op de website van je advieskantoor: "
                        "hypotheek berekenen, rentes vergelijken, aflossen, verduurzamen en klantinzicht."}


def partners_laden():
    f = os.path.join(SRC, "partners", "partners.json")
    if not os.path.exists(f):
        return []
    lijst = json.load(open(f, encoding="utf8"))
    for p in lijst:
        h = p["html"]
        h = re.sub(r"<p>(?:(?!</p>).)*(?:via onderstaande? knop|Download onderstaande buttons)(?:(?!</p>).)*</p>", "", h, flags=re.S)

        def knop(m):
            url = re.search(r'href="(https://formulier\.actiefbeheerscan\.nl/[^"]+)"', m.group(0)).group(1)
            extra = re.search(r'of kijk op (<a [^>]+>.*?</a>)', m.group(0))
            return (f'<p class="btn-row"><a class="btn-out cta" href="{url}" target="_blank" rel="noopener">Meer weten over deze samenwerking</a></p>'
                    + (f"<p>Of kijk op {extra.group(1)}.</p>" if extra else ""))
        h = re.sub(r"<p>(?:(?!</p>).)*klik hier(?:(?!</p>).)*</p>", knop, h, flags=re.S)
        p["html"] = h
        s = PARTNER_SAMENVATTING.get(p["slug"]) or p["samenvatting"]
        if not s or s.endswith(("...", "…")):
            eerste = next((html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"^<strong>.*?</strong><br>", "", x))) for x in re.findall(r"<p>(.*?)</p>", p["html"], re.S)
                           if len(x) > 60 and "relatie-vh@" not in x), s)
            s = eerste
        s = re.sub(r"\s+", " ", s).strip()
        if len(s) > 200:
            deel = s[:200]
            zin = max(deel.rfind(". "), deel.rfind("! "), deel.rfind("? "))
            s = deel[:zin + 1] if zin >= 80 else deel[:199].rsplit(" ", 1)[0] + "…"
        p["kort"] = s
        samen = {"Kennispatner": "Kennispartner", "Makelaar": "Makelaars", "Verzekering": "Verzekeren", "Hypotheek": "Hypotheekadvies",
                 "Websitetools": "Rekentools", "Expertbox": None, "Draagplicht": None}
        p["tags"] = sorted({samen.get(t, t) for t in (x.strip().capitalize() for x in p["tags"])} - {None})
    return lijst


def render_partners():
    """Partners van Blinqx Verzekering & Hypotheek (bron: verzekeringhypotheek.blinqx.tech/partners, november 2026)."""
    lijst = partners_laden()
    if not lijst:
        return
    pg = Page("partners")
    alle_tags = sorted({t for p in lijst for t in p["tags"]})
    knoppen = '<button type="button" class="wtbtn ptag actief" data-tag="">Alle</button>' + "".join(
        f'<button type="button" class="wtbtn ptag" data-tag="{esc(t)}">{esc(t)}</button>' for t in alle_tags)
    kaarten = "".join(
        f'<a class="wtwhy pkaart" href="{pg.rel("partners/" + p["slug"])}" data-tags="{esc("|".join(p["tags"]))}">'
        + (f'<img src="{pg.rel("bronnen/partners/" + p["afbeelding"])}" alt="" loading="lazy">' if p["afbeelding"] else "")
        + f'<h3>{esc(p["titel"])}</h3><p class="ptags">{esc(" · ".join(p["tags"]))}</p><p>{esc(p["kort"])}</p></a>'
        for p in lijst)
    body = f"""{crumbs(pg, [("Partners", None)])}
<main class="subpage mhz"><div class="wrap">
  <h1>Partners</h1>
  <p class="lead">Door de samenwerking en koppeling met het eBlinqx-platform maken onze partners het proces voor de klant en het intermediair beter en efficiënter.</p>
  <p>Hieronder vind je alle {len(lijst)} partners van Blinqx Verzekering &amp; Hypotheek: van woningwaarde, taxatie en verduurzamen tot kennispartners, bankgaranties, websites en software. Filter op onderwerp:</p>
  <div class="wtbtns ptags-filter" role="group" aria-label="Filter op onderwerp">{knoppen}</div>
  <div class="wtwhys pkaarten">{kaarten}</div>
  <p class="mhz-tip">Meer weten over een partner of een samenwerking? Mail <a href="mailto:relatie-vh@blinqx.tech">relatie-vh@blinqx.tech</a>.</p>
  <p class="src">Bron: <a href="{PARTNERS_URL}" target="_blank" rel="noopener">verzekeringhypotheek.blinqx.tech/partners</a> (stand 4 november 2026).</p>
</div></main>
<script>
document.querySelectorAll('.ptag').forEach(function(b){{b.addEventListener('click',function(){{
  var t=b.getAttribute('data-tag');document.querySelectorAll('.ptag').forEach(function(x){{x.classList.toggle('actief',x===b);x.setAttribute('aria-pressed',x===b)}});
  document.querySelectorAll('.pkaart').forEach(function(k){{k.hidden=t&&k.getAttribute('data-tags').split('|').indexOf(t)<0}});
}})}});
</script>"""
    write("partners", layout(pg, "Partners van Blinqx Verzekering & Hypotheek", body, None,
                             f"Alle {len(lijst)} partners van Blinqx Verzekering & Hypotheek die aansluiten op eBlinqx: woningwaarde, "
                             "taxatie, verduurzamen, bankgaranties, kennispartners, websites en software."))
    for p in lijst:
        pp = Page("partners/" + p["slug"])
        eigen = PARTNER_EIGEN.get(p["slug"])
        inh = p["html"]
        # eerste kop die gelijk is aan de titel weglaten (staat al in de h1)
        inh = re.sub(r"^<h2>(.*?)</h2>", lambda m: "" if re.sub(r"\W", "", m.group(1).lower()) == re.sub(r"\W", "", p["titel"].lower()) else m.group(0), inh)
        body = f"""{crumbs(pp, [("Partners", "partners"), (p["titel"], None)])}
<main class="subpage mhz"><div class="wrap">
  <h1>{esc(p["titel"])}</h1>
  <p class="ptags">{esc(" · ".join(p["tags"]))}</p>
  <div class="mhz-intro pintro"><div><p class="lead">{esc(p["kort"])}</p>
    {f'<p class="mhz-tip">Uitgebreide informatie vind je ook op onze pagina <a href="{pp.rel(eigen[0])}">{esc(eigen[1])}</a>.</p>' if eigen else ""}</div>
    {f'<figure><img src="{pp.rel("bronnen/partners/" + p["afbeelding"])}" alt="{esc(p["titel"])}" loading="lazy"></figure>' if p["afbeelding"] else ""}</div>
  {MHZ_VIDEO(pp) if p["slug"] == "mijnhuiszaken" else ""}
  {video_fig(pp, WOONPRIJS_VIDEO[0], WOONPRIJS_VIDEO[1], WOONPRIJS_VIDEO[2], WOONPRIJS_VIDEO[3], WOONPRIJS_VIDEO[4], WOONPRIJS_VIDEO[5]) if p["slug"] == "woonprijs" else ""}
  {video_fig(pp, *p["video"]) if p.get("video") else ""}
  <div class="partner-tekst">{inh}</div>
  <h2 class="wth">Contact en samenwerking</h2>
  <p>Door de samenwerking en koppeling met het eBlinqx-platform maken onze partners het proces voor de klant en het intermediair beter en efficiënter.{" Voor meer informatie, neem contact op met:" if p.get("contact") else " Meer weten over deze partner? Mail <a href=\"mailto:relatie-vh@blinqx.tech\">relatie-vh@blinqx.tech</a>."}</p>
  {"<ul>" + "".join(f'<li>{esc(n)} – <a href="mailto:{esc(m)}">{esc(m)}</a></li>' for n, m in p.get("contact", [])) + "</ul><p>Zij vertellen je alles over de mogelijkheden.</p>" if p.get("contact") else ""}
  <p><a href="{pp.rel("partners")}">← Alle partners</a></p>
  <p class="src">Bron: <a href="{esc(p["bron"])}" target="_blank" rel="noopener">{esc(p.get("bron_label", "verzekeringhypotheek.blinqx.tech"))}</a> (stand {esc(p.get("stand", "4 november 2026"))}).</p>
</div></main>"""
        write("partners/" + p["slug"], layout(pp, PARTNER_TITEL.get(p["slug"]) or (titel_kort(p["titel"], "partner van Blinqx") if len(p["titel"]) < 40 else p["titel"].split(" – ")[0].split(" | ")[0] + ": partner van Blinqx"), body, None, p["kort"]))


WOONPRIJS_VIDEO = ("bronnen/woonprijs/mijnhuiszaken-woonprijs.mp4", "bronnen/woonprijs/mijnhuiszaken-woonprijs.webp",
                   "MijnHuiszaken × Woonprijs: zo werkt Check deze woning",
                   "Demonstratie van de integratie van Woonprijs in MijnHuiszaken: met Check deze woning vraagt een woningzoeker een complete "
                   "woninganalyse aan met woningwaarde, funderingsrisico, verduurzaming en biedstrategie.", "PT6M53S",
                   "Demonstratie: zo werken MijnHuiszaken en Woonprijs samen (7 minuten).")


def MHZ_VIDEO(pg):
    """Promovideo MijnHuiszaken (3:06) met VideoObject-gegevens voor Google en AI-zoekmachines."""
    mp4, poster = pg.rel("bronnen/mijnhuiszaken/mijnhuiszaken-promo.mp4"), pg.rel("bronnen/mijnhuiszaken/mijnhuiszaken-promo.webp")
    ld = json.dumps({"@context": "https://schema.org", "@type": "VideoObject", "name": "MijnHuiszaken voor hypotheekadviseurs",
                     "description": "Altijd in beeld vanaf de eerste zoekopdracht: realtime NVM-woningaanbod voor je klanten, je eigen "
                                    "logo in hun omgeving, inzicht in zoekgedrag en de tarieven (€ 79 per maand voor 1.000 klanten).",
                     "thumbnailUrl": SITE_URL + "bronnen/mijnhuiszaken/mijnhuiszaken-promo.webp",
                     "contentUrl": SITE_URL + "bronnen/mijnhuiszaken/mijnhuiszaken-promo.mp4",
                     "uploadDate": "2026-11-04", "duration": "PT3M6S", "inLanguage": "nl-NL"}, ensure_ascii=False)
    return (f'<figure class="mhz-video" id="video"><video controls preload="none" playsinline poster="{poster}" width="1920" height="1080">'
            f'<source src="{mp4}" type="video/mp4">Je browser kan deze video niet afspelen. '
            f'<a href="{mp4}">Download de video (mp4)</a>.</video>'
            f'<figcaption>MijnHuiszaken voor hypotheekadviseurs: de propositie, de klantreis, de online omgeving van je klant en de tarieven (3 minuten).</figcaption></figure>'
            f'<script type="application/ld+json">{ld}</script>')


FINLY_URL = "https://www.getfinly.com/crm"
FINLY_INTRO = ("Finly CRM is het CRM van Finly, a Blinqx company: één centrale plek waar jij en je collega's contact- en "
               "relatiegegevens, verzekeringen, workflows, documenten, formulieren, signalen en de communicatiegeschiedenis van je "
               "klanten beheren. Zo begrijp je klanten beter en geef je gepersonaliseerd advies.")
FINLY_TOOLS = [
    ("Engage", "Ontvang signalen en verstuur (geautomatiseerd) uitnodigingen aan prospects en klanten, met toegang tot de agenda van je verkopers en adviseurs."),
    ("Plan", "Prospects en klanten plannen zelf online een afspraak in de met Outlook gekoppelde agenda van je adviseurs."),
    ("Prepare", "Klanten uploaden, downloaden en ondertekenen documenten en vullen formulieren in op een beveiligde voorbereidingspagina."),
    ("Meet", "Co-browsen, schermdelen, videochat en veilig documenten uitwisselen tijdens online verkoop- en adviesgesprekken."),
    ("Close", "Een gestructureerd verkoop- of adviesproces met gepersonaliseerde adviesrapporten en voorstellen."),
    ("Flow", "Workflows als extra brein: geen klant of prospect valt tussen wal en schip en je houdt grip op je portefeuille."),
]


def render_finly():
    """Finly CRM (bron: www.getfinly.com/crm, november 2026)."""
    pg = Page("finly-crm")
    img = lambda f, alt: f'<img src="{pg.rel("bronnen/finly/" + f)}" alt="{esc(alt)}" loading="lazy">'
    tools = "".join(f'<div class="wtwhy"><h3>{esc(t)}</h3><p>{esc(x)}</p></div>' for t, x in FINLY_TOOLS)
    faq = [
        ("Wat is Finly CRM?", FINLY_INTRO),
        ("Met welke systemen koppelt Finly?", "Met bronsystemen als DIAS en ANVA, en daarnaast onder meer met telefonie (Dstny), "
         "vergelijkingssoftware (AWI en MY TP) en hypotheeksoftware (Adviesbox)."),
        ("Kan ik rapportages maken in Finly?", "Ja. Vrijwel elk onderdeel is te exporteren naar CSV, het dashboard is vrij in te richten "
         "met werklijsten, en de data is te koppelen aan managementrapportagesystemen."),
        ("Waar vind ik support voor Finly?", "In het helpcenter op support-finly.vh.blinqx.tech. De actuele systeemstatus staat op status.finly.nl."),
    ]
    faq_html = "".join(f'<details class="wtfaq"><summary>{esc(q)}</summary><p>{esc(a)}</p></details>' for q, a in faq)
    faq_ld = json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]},
        ensure_ascii=False).replace("</", "<\\\\/")
    body = f"""{crumbs(pg, [("Finly CRM", None)])}
<main class="subpage mhz finly"><div class="wrap">
  <h1>Finly CRM</h1>
  <p class="lead">Alle klantgegevens, workflows en communicatie op één plek: voor persoonlijk advies en duurzame klantrelaties.</p>
  <div class="mhz-intro"><div><p>{esc(FINLY_INTRO)}</p>
    <p>Finly CRM helpt ook bij het beheren van verkoopkansen, het maken van offertes en het opvolgen van acties, bij het bewaken van compliance en het stroomlijnen van administratieve taken. Het CRM is eenvoudig schaalbaar en wordt continu verbeterd, zonder dat je daar als gebruiker last van hebt.</p>
    <p class="btn-row"><a class="btn-out cta" href="https://www.getfinly.com/online-demo" target="_blank" rel="noopener">Plan een online demo</a>
    <a class="btn-out" href="https://www.finly.nl/login" target="_blank" rel="noopener">Inloggen in Finly</a></p></div>
    <figure>{img("egra3.webp", "Team werkt samen aan een klantdossier in Finly")}</figure></div>
  <div class="mhz-duo">
    <figure>{img("egra2.webp", "Laptop met verbindingen naar verschillende systemen")}</figure>
    <div><h2 class="wth">Integraties</h2>
      <p>Finly koppelt met de belangrijke bronsystemen van de Nederlandse financiële dienstverlening, zoals <strong>DIAS</strong> en <strong>ANVA</strong>. De integraties:</p>
      <ul><li>brengen gegevens uit verschillende bronsystemen samen, zodat je altijd actuele en volledige klantgegevens hebt;</li><li>voorkomen dubbele invoer: dat bespaart tijd en verkleint de kans op fouten;</li><li>helpen bij compliance doordat het CRM samenwerkt met compliance- en reguleringshulpmiddelen.</li></ul>
      <p>Daarnaast koppelt Finly met telefonie (Dstny), vergelijkingssoftware (AWI en MY TP) en hypotheeksoftware (Adviesbox).</p></div>
  </div>
  <div class="mhz-duo">
    <div><h2 class="wth">Rapportage en analyse</h2>
      <p>Finly geeft inzicht in je bedrijfsprestaties, zoals verkoopcijfers en klantsegmentatie, zodat je beslissingen op data baseert. Vrijwel elk onderdeel is te exporteren naar CSV. Het dashboard richt je vrij in, met werklijsten voor je medewerkers en grafieken of tabellen om op te acteren. Uit de data ontstaan bovendien signalen voor medewerkers of klanten, en je koppelt Finly eenvoudig aan managementrapportagesystemen.</p></div>
    <figure>{img("egra6.webp", "Dashboard met grafieken en rapportages")}</figure>
  </div>
  <h2 class="wth">Tools in Finly CRM</h2>
  <div class="wtwhys">{tools}</div>
  <div class="mhz-duo">
    <figure>{img("egra8.webp", "Mengpaneel als symbool voor instelbaarheid")}</figure>
    <div><h2 class="wth">Unieke instelbaarheid</h2>
      <p>Pas functionaliteiten, workflows en schermen aan op de specifieke behoeften van je kantoor en je doelgroep. Zo sluit Finly naadloos aan op je organisatie en werk je effectiever en efficiënter.</p></div>
  </div>
  <p class="mhz-tip">Lees ook de <a href="https://support-finly.vh.blinqx.tech/nl/" target="_blank" rel="noopener">Finly-helpcenter</a> en bekijk de <a href="https://status.finly.nl" target="_blank" rel="noopener">systeemstatus van Finly</a>.</p>
  <h2 class="wth">Veelgestelde vragen</h2>
  {faq_html}
  <script type="application/ld+json">{faq_ld}</script>
  <h2 class="wth">Contact</h2>
  <p>Finly, a Blinqx company · Oude Fabriekstraat 7, 3812 NR Amersfoort. <a href="https://www.getfinly.com/online-demo" target="_blank" rel="noopener">Plan een online demo</a> of bekijk de <a href="https://verzekeringhypotheek.blinqx.tech/contact" target="_blank" rel="noopener">contactgegevens</a>.</p>
  <p class="src">Bron: <a href="{FINLY_URL}" target="_blank" rel="noopener">getfinly.com/crm</a> (stand 4 november 2026).</p>
</div></main>"""
    write("finly-crm", layout(pg, "Finly CRM: klantgegevens, workflows en communicatie op één plek", body, None,
                              "Finly CRM van Blinqx: klantgegevens, verzekeringen, workflows, documenten en signalen centraal, "
                              "met koppelingen met DIAS, ANVA, Dstny, AWI en Adviesbox."))


DEMO_STEEN = "https://www.steenhypotheken.nl/"
DEMO_DHK = "https://demo-hypotheek-kantoor.nl/"
DEMO_FIER = "https://app.mach3blocks.io/preview/?wid=112166&pid=3075367&pkey=8z2fs9ihio62x559t26ksewyz15r5peo&language=nl"


def render_demokantoor():
    """Demo-kantoren: voorbeeldwebsites van adviseurs met alle tools van Blinqx erin."""
    pg = Page("demo-kantoor")
    img = lambda f, alt: f'<img src="{pg.rel("bronnen/demo/" + f)}" alt="{esc(alt)}" loading="lazy">'
    steen_onderdelen = ["Actuele rentestanden en het volledige renteoverzicht", "Rekentools: zelf berekenen", "Inzichttool en Financiële rust",
                        "Financiële kluis (UwKluis) en brondata", "Duurzaamheidsprofiel", "Pakketvergelijker en schade melden",
                        "MijnHuiszaken: woning zoeken en ‘Wat is mijn woning waard?’", "Nazorg en onderhoud", "Direct een afspraak maken"]
    fier_onderdelen = ["Maximale hypotheek en ‘Kan ik deze woning kopen?’", "Mijn hypotheek nu & straks en ‘Kan ik besparen?’",
                       "Rentekorting door topafslag", "Huren of kopen?", "Wat is deze woning waard?", "Overlijdensrisicopremie",
                       "Actuele rentes, looptijdrente en spaarrente top 10", "Duurzaamheidsprofiel"]
    dhk_onderdelen = ["Per situatie wat het kantoor doet en wat het kost: eerste woning, doorstromen, oversluiten, verduurzamen, scheiding, ondernemer en pensioen",
                      "Werkwijze en adviesproces in drie stappen, met een gratis kennismaking", "Tarieven vooraf, zonder provisie van aanbieders",
                      "Risico's, fiscale risico's en woningrisico's (erfpacht, VvE, fundering)", "Rekenhulpen van Hypotheekbond", "Nazorg, documenten en veelgestelde vragen",
                      "Beschikbaar in het Nederlands, Engels, Duits, Pools, Spaans en Frans"]
    li = lambda xs: "".join(f"<li>{esc(x)}</li>" for x in xs)
    body = f"""{crumbs(pg, [("Demo-kantoor", None)])}
<main class="subpage mhz"><div class="wrap">
  <h1>Demo-kantoor: zo ziet een website met alles van Blinqx eruit</h1>
  <p class="lead">Bekijk hoe de tools van Blinqx samenkomen op de website van een advieskantoor: rekentools, actuele rentes, MijnHuiszaken, UwKluis en de koppeling met eBlinqx.</p>
  <div class="mhz-duo">
    <div><h2 class="wth">Steen Hypotheken &amp; Verzekeringen</h2>
      <p>Steen Hypotheken is het demo-kantoor van Blinqx Verzekering &amp; Hypotheek. Op deze website zie je hoe een adviseur alle onderdelen van Blinqx inzet voor zijn klanten, van de eerste oriëntatie tot nazorg:</p>
      <ul>{li(steen_onderdelen)}</ul>
      <p class="btn-row"><a class="btn-out cta" href="{DEMO_STEEN}" target="_blank" rel="noopener">Bekijk Steen Hypotheken ↗</a></p></div>
    <figure><a href="{DEMO_STEEN}" target="_blank" rel="noopener">{img("steen-hypotheken.webp", "Homepage van demo-kantoor Steen Hypotheken & Verzekeringen")}</a></figure>
  </div>
  <div class="mhz-duo">
    <figure><a href="{DEMO_FIER}" target="_blank" rel="noopener">{img("fierfinance.webp", "Demowebsite FierFinance met de pagina Zelf berekenen")}</a></figure>
    <div><h2 class="wth">Demowebsite FierFinance</h2>
      <p>Een tweede, moderne demowebsite laat zien hoe de rekentools een vaste plek krijgen op een kantoorwebsite. Op de pagina ‘Zelf berekenen’ rekent de bezoeker alvast zelf, en maakt daarna direct een afspraak:</p>
      <ul>{li(fier_onderdelen)}</ul>
      <p class="btn-row"><a class="btn-out cta" href="{DEMO_FIER}" target="_blank" rel="noopener">Bekijk de demowebsite ↗</a></p></div>
  </div>
  <div class="mhz-duo">
    <div><h2 class="wth">Demo Hypotheek kantoor</h2>
      <p>Een derde voorbeeldwebsite, voor een onafhankelijk hypotheekadvieskantoor met een vaste prijs. Hier zie je hoe een kantoor zijn werkwijze, tarieven en risico's transparant uitlegt, in zes talen:</p>
      <ul>{li(dhk_onderdelen)}</ul>
      <p class="btn-row"><a class="btn-out cta" href="{DEMO_DHK}" target="_blank" rel="noopener">Bekijk Demo Hypotheek kantoor ↗</a></p></div>
    <figure><a href="{DEMO_DHK}" target="_blank" rel="noopener">{img("demo-hypotheek-kantoor.webp", "Homepage van de voorbeeldwebsite Demo Hypotheek kantoor")}</a></figure>
  </div>
  <p class="mhz-tip">Let op: dit zijn demowebsites. Namen, adressen en wettelijke gegevens zijn voorbeelden, en de uitkomsten van de rekentools zijn indicatief en geen advies.</p>
  <h2 class="wth">Wil je ook een website met alles van Blinqx?</h2>
  <p>Laat het ons weten. We vertellen je graag welke onderdelen je op je eigen website kunt inzetten en hoe ze aansluiten op eBlinqx. Neem contact op met Milan Akavia (<a href="mailto:milan.akavia@blinqx.tech">milan.akavia@blinqx.tech</a>) of Jeroen Oversteegen (<a href="mailto:jeroen.oversteegen@blinqx.tech">jeroen.oversteegen@blinqx.tech</a>), of mail <a href="mailto:relatie-vh@blinqx.tech?subject=Website%20met%20alles%20van%20Blinqx">relatie-vh@blinqx.tech</a>.</p>
  <p class="btn-row"><a class="btn-out cta" href="mailto:relatie-vh@blinqx.tech?subject=Website%20met%20alles%20van%20Blinqx">Ja, ik wil ook zo'n website</a></p>
  <p>Lees ook: <a href="{pg.rel("websitetools")}">Websitetools</a>, <a href="{pg.rel("mijnhuiszaken")}">MijnHuiszaken</a>, <a href="{pg.rel("actiefbeheerscan")}">Actiefbeheerscan</a> en <a href="{pg.rel("hypotheekrente-app")}">Hypotheekrente-app</a>.</p>
</div></main>"""
    write("demo-kantoor", layout(pg, "Demo-kantoor: een website met alles van Blinqx", body, None,
                                 "Bekijk het demo-kantoor Steen Hypotheken en de demowebsites FierFinance en Demo Hypotheek kantoor: rekentools, actuele rentes, "
                                 "MijnHuiszaken en UwKluis op de website van een adviseur. Wil je dit ook? Laat het ons weten."))


def titel_kort(naam, sub, maxl=60):
    """Titel voor <title>: naam + ondertitel, ingekort op een woordgrens zodat Google hem niet afkapt."""
    t = f"{naam}: {sub}"
    if len(t) <= maxl + 5:
        return t
    for teken in (":", " – ", " - "):  # eerst afbreken op een natuurlijk punt
        deel = sub.split(teken)[0].strip()
        if 12 <= len(deel) and len(f"{naam}: {deel}") <= maxl + 5:
            return f"{naam}: {deel}"
    rest = maxl - len(naam) - 2
    if rest < 15:
        return naam
    kort = sub[:rest].rsplit(" ", 1)[0].rstrip(",:;–- ")
    return f"{naam}: {kort}"


def contactblok(pg, c, intro=""):
    """Contactperso(o)n(en) op een pagina bij Handige websites, met foto en Person-gegevens voor zoekmachines."""
    if isinstance(c, list):
        return (f'<h2 class="wth" id="contact">Vragen? Neem contact op</h2>{f"<p>{esc(intro)}</p>" if intro else ""}<div class="team">'
                + "".join(contactkaart(pg, x) for x in c) + "</div>")
    return (f'<h2 class="wth" id="contact">Vragen? Neem contact op</h2><p>{esc(c["intro"])}</p><div class="team">' + contactkaart(pg, c) + "</div>")


def contactkaart(pg, c):
    tel = re.sub(r"[^\d+]", "", c["telefoon"])
    ld = {"@context": "https://schema.org", "@type": "Person", "name": c["naam"], "worksFor": {"@type": "Organization", "name": c["rol"]},
          "telephone": c["telefoon"], "email": c["email"], "image": SITE_URL + c["foto"] if c.get("foto") else None, "sameAs": [c["linkedin"]] if c.get("linkedin") else []}
    beeld = (f'<img src="{pg.rel(c["foto"])}" alt="{esc(c["naam"])}" loading="lazy">' if c.get("foto") else
             f'<span class="initialen" aria-hidden="true">{esc("".join(w[0] for w in c["naam"].split() if w[0].isupper())[:2])}</span>')
    return (f'<div class="lid">{beeld}'
            f'<div><strong>{esc(c["naam"])}</strong><br><span class="rol">{esc(c["rol"])}</span><br>'
            f'<a href="tel:{tel}">{esc(c["telefoon"])}</a><br><a href="mailto:{esc(c["email"])}">{esc(c["email"])}</a>'
            + (f'<br><a href="{esc(c["linkedin"])}" target="_blank" rel="noopener">LinkedIn ↗</a>' if c.get("linkedin") else "")
            + f'</div></div><script type="application/ld+json">{json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")}</script>')


def sites_laden():
    f = os.path.join(TOOLS, "sites.json")
    return json.load(open(f, encoding="utf8")) if os.path.exists(f) else []


def adviesbox_extra(pg):
    """Extra inhoud voor sites/adviesbox-nl: functies, modules, ondersteuning, handleidingen en het helpcenter."""
    hcs = {c["key"]: (c, hc_artikelen(c)) for c in HELPCENTERS if c["key"] in ("adviesbox", "adviesbox-online")}
    blokken = [
        ("Klantprofiel volgens de Wft", "Aan de hand van de adviesaanleiding stel je een volledig klantprofiel op, met de richtlijnen van de Wft als basis. Dat profiel gebruik je bij het vormen en motiveren van het advies."),
        ("Scenario's en tekorten", "Vanuit de inventarisatie en het klantprofiel zie je direct of er tekorten ontstaan, met scenario's voor aflossen, overlijden, arbeidsongeschiktheid, werkloosheid en pensioen."),
        ("Elektronisch aanvragen", "Vraag een hypotheek, bankgarantie of taxatie elektronisch aan via HDN of rechtstreeks bij de aanbieder. Adviesbox is volledig HDN-gecertificeerd."),
        ("Rapporten", "Kies uit standaardrapporten: inventarisatierapport, kort rapport, hypotheekrapport en financieel plan. Rapporten pas je naar wens aan."),
        ("Netto besteedbaar inkomen", "Een van de invalshoeken bij het advies, met gebruik van de geschatte uitgaven van het Nibud."),
        ("Hypotheekvergelijker", "Vergelijkt alle hypotheeklabels over de hele looptijd op rente, voorwaarden en maximale verstrekking, inclusief automatische rentedaling. Zo vergelijk je op totale kosten in plaats van alleen op de beginrente."),
    ]
    wt = "".join(f'<div class="wtwhy"><h3>{esc(t)}</h3><p>{esc(x)}</p></div>' for t, x in blokken)
    dld = os.path.join(ROOT, "downloads", "adviesbox")
    dl = "".join(f'<li><a href="{pg.rel("downloads/adviesbox/" + f)}">{esc(os.path.splitext(f)[0])}</a> (pdf)</li>'
                 for f in sorted(os.listdir(dld), key=str.lower) if f.lower().endswith(".pdf")) if os.path.isdir(dld) else ""
    hc_html = "".join(f'<li><a href="{pg.rel(c["pad"])}">{esc(hc_titel(c))}</a>: {len(a)} handleidingen en uitlegartikelen</li>'
                      for c, a in hcs.values() if a)
    return f"""
  <h2 class="wth">Wat kun je met Adviesbox?</h2>
  <div class="wtwhys">{wt}</div>
  <div class="mhz-duo">
    <div><h2 class="wth">Module Klantdossier</h2>
      <p>Klantdossier is een uitbreiding van Adviesbox voor het opbouwen van het klantdossier: een uitgebreide administratie, taken en notities, een productoverzicht met alle lopende producten en portefeuillemeldingen die je waarschuwen als je aandacht nodig is. De Wft verplicht je het hele adviestraject te documenteren; elke klant krijgt automatisch een klantmap voor documenten en correspondentie.</p>
      <p>Met de online inventarisatie in je eigen huisstijl vult je klant zelf zijn gegevens en klantprofiel in. Met de extra module Brondata haalt de klant zijn gegevens op bij verschillende overheidsinstanties, via een beveiligde verbinding.</p></div>
    <div><h2 class="wth">Overstappen naar Adviesbox</h2>
      <p>Met de overstapservice stap je eenvoudig over: tijdens een persoonlijk intakegesprek komen installatie, server of cloud, koppelingen en de samenwerking met je serviceprovider aan bod. Loopt het contract met je huidige leverancier nog, dan gebruik je Adviesbox tot de einddatum gratis, met een maximum van 6 maanden (volgens adviesbox.nl).</p>
      <p>Wil je eerst proberen? Vraag een gratis proeflicentie aan: je ontvangt per e-mail een licentiecode voor 14 dagen Adviesbox.</p></div>
  </div>
  <h2 class="wth">Koppelingen</h2>
  <p>Vanuit Adviesbox vraag je aan bij geldverstrekkers en verzekeraars. Daarnaast koppelt Adviesbox onder meer met Advieskeuze.nl (reviewplatform), ANVA CRM, Assistant, EDR Creditservice (kredietwaardigheid), Elements / eBlinqx en de Nationale Hypotheekbond (signalering). Het actuele overzicht staat in de <a href="https://www.adviesbox.nl/productkaartefficientbemiddelen" target="_blank" rel="noopener">productkaart efficiënt bemiddelen</a>.</p>
  <h2 class="wth">Ondersteuning</h2>
  <p>Voor Adviesbox heb je een licentiecode nodig; die ontvang je na een proeflicentie of bestelling. Een vraag, probleem of suggestie meld je in Adviesbox via <strong>Help &gt; Melding maken</strong>; daarna wordt contact met je opgenomen. Er zijn trainingen, waaronder een gratis starttraining, en je kunt een persoonlijk consult inplannen.</p>
  {f'<h3>Handleidingen</h3><ul>{dl}</ul>' if dl else ""}
  <h2 class="wth">Kennisbanken Adviesbox</h2>
  <p>Alle artikelen uit de helpcenters van Adviesbox staan als eigen pagina's op deze site en zijn doorzoekbaar via de zoekfunctie:</p>
  <ul>{hc_html}</ul>
  <h2 class="wth">Contact</h2>
  <p>Adviesbox (Blinqx), Harderwijkweg 5b, 2803 PW Gouda · <a href="tel:+31850180069">085 018 00 69</a> · <a href="mailto:secretariaat@blinqx.tech">secretariaat@blinqx.tech</a></p>"""


HISTORIE_PERSONEN = [  # (naam, rol volgens de historiepagina)
    ("Auke Dirkmaat", "Managing Director van Blinqx Verzekering & Hypotheek"),
    ("Vince de Ruiter", "COO van Blinqx Verzekering & Hypotheek per juli 2026"),
    ("Andre van der Doelen", "oprichter van VDD IQware, later Hyarchis (1985)"),
    ("Adriaan Hoogduijn", "CEO van Hyarchis"),
    ("Jos Verbeek", "directeur van Online Software (Online Pro)"),
    ("Jan van den Neste", "leiding Intersoftware (Adviesbox) en FinData"),
    ("Leon van Vliet", "leiding Intersoftware (Adviesbox) en FinData"),
    ("André van Nieuwhuizen", "Faster Forward (Elements, nu eBlinqx Connect)"),
    ("Mirjam van Kooten", "HippoLine (business intelligence)"),
    ("Marco Hendrickx", "directeur van Aplaza"),
    ("Joost Heijligers", "medeoprichter van Finly"),
    ("René Molhoek", "medeoprichter van Finly"),
    ("Rob van der Zwan", "oprichter van FinConnect"),
    ("Marco Kok", "medeoprichter van FinRust"),
    ("Robert-Jan Vugts", "medeoprichter van FinRust"),
    ("Kees-Jan Evers", "medeoprichter van FinRust"),
    ("Rick Mulderij", "oprichter van My TP (nu Premievergelijk)"),
    ("Fred Lingg", "algemeen directeur van DIAS Software"),
    ("Ruud van der Kruk", "medeoprichter van Dias Software"),
    ("Ynze Sipkema", "medeoprichter van Dias Software"),
    ("Jelke Jansen", "medeoprichter van Dias Software"),
    ("Chris Ouwinga", "medeoprichter van Dias Software en oprichter van Unit4"),
]
HISTORIE_FAQ = [
    ("Wanneer is Blinqx Verzekering & Hypotheek ontstaan?", "Officieel op 6 juli 2023, toen Blinqx de Nationale Hypotheekbond en Faster Forward overnam. De wortels gaan terug tot 1985."),
    ("Uit welke bedrijven bestaat Blinqx Verzekering & Hypotheek?", "Onder meer DIAS Software, Aplaza, Online Groep (Online Pro), Hyarchis, Finly, FinConnect, My TP, Intersoftware (Adviesbox), FinData, de Nationale Hypotheekbond, Faster Forward, HippoLine en FinRust."),
    ("Waar komt de naam Blinqx vandaan?", "In juni 2023 ging de Dias Group verder als Blinqx: een knipoog naar de diamant uit DIAS (Diamant Assurantie Software)."),
    ("Wat is eBlinqx?", "Eén platform waarin onder meer DIAS, Elements (nu eBlinqx Connect), Adviesbox, Fastlane (nu eBlinqx Hypotheekadvies), Finly, PortefeuilleSignalen en My TP (nu Premievergelijk) samenkomen, met open koppelingen naar software van derden."),
    ("Wie leidt Blinqx Verzekering & Hypotheek?", "Auke Dirkmaat is Managing Director. Per juli 2026 is Vince de Ruiter COO, en Dennes Roes is Directeur Hypotheekadvies."),
]


def render_historie():
    """De historie van Blinqx Verzekering & Hypotheek (bron: bronnen/historie-blinqx-vh.html, aangeleverd door Jeroen Oversteegen)."""
    f = os.path.join(SRC, "historie-blinqx-vh.html")
    if not os.path.exists(f):
        return
    src = open(f, encoding="utf8").read()
    inhoud = re.search(r'<main class="wrap">(.*?)</main>', src, re.S).group(1)
    inhoud = inhoud.replace("<h2>", '<h2 class="wth">')
    sub = html.unescape(re.sub(r"<[^>]+>", "", re.search(r"<header>.*?<p>(.*?)</p>", src, re.S).group(1)))
    pg = Page("historie")
    ld = {"@context": "https://schema.org", "@type": "Organization", "name": "Blinqx Verzekering & Hypotheek",
          "url": "https://verzekeringhypotheek.blinqx.tech/", "foundingDate": "2023-07-06", "parentOrganization": {"@type": "Organization", "name": "Blinqx"},
          "description": "Blinqx Verzekering & Hypotheek ontstond op 6 juli 2023 uit de samenvoeging van softwarebedrijven voor het financieel intermediair, "
                         "waaronder DIAS, Aplaza, Online Groep, Hyarchis, Finly, FinConnect, My TP, Intersoftware (Adviesbox), FinData, de Nationale Hypotheekbond, "
                         "Faster Forward, HippoLine en FinRust."}
    ld["employee"] = [{"@type": "Person", "name": n, "jobTitle": r} for n, r in HISTORIE_PERSONEN[:2]] + \
        [{"@type": "Person", "name": "Dennes Roes", "jobTitle": "Directeur Hypotheekadvies"}]
    ld["founder"] = [{"@type": "Person", "name": n, "description": r} for n, r in HISTORIE_PERSONEN[2:]]
    ld_faq = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in HISTORIE_FAQ]}
    faq_html = "".join(f'<details class="wtfaq"><summary>{esc(q)}</summary><p>{esc(a)}</p></details>' for q, a in HISTORIE_FAQ)
    inhoud = inhoud.replace('<h2 class="wth">Bronnen</h2>', f'<h2 class="wth">Veelgestelde vragen</h2>{faq_html}<h2 class="wth">Bronnen</h2>')
    body = f"""{crumbs(pg, [("Historie", None)])}
<main class="subpage historie"><div class="wrap">
  <p class="badge-gratis">Bedrijfshistorie</p>
  <h1>De historie van Blinqx Verzekering &amp; Hypotheek</h1>
  <p class="lead">{esc(sub)}</p>
  {inhoud}
</div></main>
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")}</script>
<script type="application/ld+json">{json.dumps(ld_faq, ensure_ascii=False).replace("</", "<\\/")}</script>"""
    write("historie", layout(pg, "Historie van Blinqx Verzekering & Hypotheek", body, None,
                             "Van dertien zelfstandige softwarelabels naar één platform: de historie van Blinqx Verzekering & Hypotheek, "
                             "van Hyarchis (1985), Adviesbox, de Nationale Hypotheekbond en Faster Forward tot eBlinqx."), kluis=False)


def site_formulier(s):
    """Contactformulier op een sitepagina: stelt een e-mail op aan het adres uit 'contactformulier' (mailto, geen server en
    geen externe dienst; er wordt niets opgeslagen). Met keuzevakjes voor de diensten van de site."""
    c = s["contactformulier"]
    vak = "".join(f'<label class="cf-vak"><input type="checkbox" name="dienst" value="{esc(n)}"> {esc(n)}</label>' for n, _, _, _ in s.get("diensten", []))
    return f"""<h2 class="wth" id="contact">{esc(c.get("kop", "Contact opnemen"))}</h2>
  <form class="cf" data-naar="{esc(c["email"])}" data-site="{esc(s["naam"])}" novalidate>
    <p>{esc(c.get("intro", ""))}</p>
    {f'<fieldset><legend>Diensten</legend><div class="cf-vakken">{vak}</div></fieldset>' if vak else ""}
    <fieldset><legend>Je gegevens</legend><div class="cf-grid">
      <label>Naam*<input name="naam" required autocomplete="name"></label>
      <label>E-mail*<input name="email" type="email" required autocomplete="email"></label>
      <label>Telefoon<input name="telefoon" type="tel" autocomplete="tel"></label>
      <label>Adres van de woning (indien van toepassing)<input name="adres"></label>
    </div></fieldset>
    <fieldset><legend>Adviseur <span class="cf-opt">(optioneel)</span></legend>
      <p class="cf-uitleg">Vul dit in als je via of namens een adviseur aanvraagt, zodat Fitrex ook de adviseur kan informeren.</p>
      <div class="cf-grid">
      <label>Naam adviseur<input name="adv_naam"></label>
      <label>Kantoor<input name="adv_kantoor" autocomplete="organization"></label>
      <label>E-mail adviseur<input name="adv_email" type="email"></label>
      <label>Telefoon adviseur<input name="adv_telefoon" type="tel"></label>
    </div></fieldset>
    <div class="cf-grid"><label class="cf-breed">Vraag of toelichting<textarea name="bericht" rows="5"></textarea></label></div>
    <p class="cf-fout" role="alert" hidden>Vul je naam en een geldig e-mailadres in (en een geldig e-mailadres van de adviseur, als je dat invult).</p>
    <p class="btn-row"><button type="submit" class="btn-out cta">E-mail opstellen aan {esc(c["email"])}</button></p>
    <p class="cf-noot">Je mailprogramma opent met een ingevuld bericht aan {esc(c["email"])}; controleer het en klik op verzenden. Deze site slaat je gegevens niet op. Werkt het niet? Mail rechtstreeks naar <a href="mailto:{esc(c["email"])}">{esc(c["email"])}</a>.</p>
  </form>
  <script>
  (function(){{var f=document.querySelector("form.cf");if(!f)return;f.addEventListener("submit",function(e){{e.preventDefault();
    var g=function(n){{return (f.elements[n]&&f.elements[n].value||"").trim();}};var fout=f.querySelector(".cf-fout");
    var mailok=function(v){{return /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v);}};
    if(!g("naam")||!mailok(g("email"))||(g("adv_email")&&!mailok(g("adv_email")))){{fout.hidden=false;return;}}fout.hidden=true;
    var d=[].slice.call(f.querySelectorAll('input[name=dienst]:checked')).map(function(x){{return x.value;}});
    var r=["Naam: "+g("naam"),"E-mail: "+g("email"),"Telefoon: "+g("telefoon")];
    if(d.length)r.push("Diensten: "+d.join(", "));if(g("adres"))r.push("Adres woning: "+g("adres"));
    if(g("adv_naam")||g("adv_kantoor")||g("adv_email")||g("adv_telefoon")){{r.push("","Adviseur:");
      if(g("adv_naam"))r.push("Naam: "+g("adv_naam"));if(g("adv_kantoor"))r.push("Kantoor: "+g("adv_kantoor"));
      if(g("adv_email"))r.push("E-mail: "+g("adv_email"));if(g("adv_telefoon"))r.push("Telefoon: "+g("adv_telefoon"));}}
    r.push("","Vraag of toelichting:",g("bericht"),"","(Verstuurd via support-eblinqx-connect.nl)");
    var onderwerp="Aanvraag "+(d.length?d.join(", "):"informatie")+" via Blinqx Support";
    location.href="mailto:"+f.dataset.naar+"?subject="+encodeURIComponent(onderwerp)+"&body="+encodeURIComponent(r.join("\\n"));}});}})();
  </script>"""


def render_sites():
    """Per website uit tools/sites.json een pagina sites/<slug>/ met beschrijving, afbeelding en knop (geen tegel)."""
    lijst = sites_laden()
    for s in lijst:
        pg = Page("sites/" + s["slug"])
        if s.get("doorverwijzen"):
            # pagina vervangen door een doorverwijzing naar een externe site (niet in sitemap, overzicht of zoeker)
            naar = s["doorverwijzen"]
            write("sites/" + s["slug"], f"""<!doctype html>
<html lang="nl"><head><meta charset="utf-8"><title>Doorverwijzen naar {esc(naar)}</title>
<meta name="robots" content="noindex"><link rel="canonical" href="{esc(naar)}">
<meta http-equiv="refresh" content="0; url={esc(naar)}">
<script>location.replace({json.dumps(naar)});</script></head>
<body><p>Deze pagina is verhuisd naar <a href="{esc(naar)}">{esc(naar)}</a>.</p></body></html>
""", kluis=False)
            continue
        rel = "".join(f'<li><a href="{pg.rel(p)}">{esc(l)}</a></li>' for p, l in s["gerelateerd"])
        beeld = s.get("logo") or s.get("afbeelding")
        klein = ""
        if beeld:
            from PIL import Image
            if s.get("logo") or Image.open(os.path.join(ROOT, beeld)).width < 500:
                klein = ' style="max-width:340px;margin:0 auto;display:block"'  # logo niet opblazen
        fig = (f'<figure><a href="{esc(s["url"])}" target="_blank" rel="noopener"><img src="{pg.rel(beeld)}" '
               f'alt="Logo {esc(s["naam"])}" loading="lazy"{klein}></a></figure>' if beeld else "")
        body = f"""{crumbs(pg, [("Handige websites", "sites"), (s["naam"], None)])}
<main class="subpage mhz"><div class="wrap">
  <h1>{esc(s["naam"])}</h1>
  <p class="lead">{esc(s["ondertitel"])}</p>
  <div class="mhz-intro"><div>{"".join(f"<p>{esc(t)}</p>" for t in s["tekst"])}</div>
    {fig}</div>
  {('<h2 class="wth">Diensten</h2><div class="wtwhys pkaarten sitediensten">' + "".join(f'<div class="wtwhy" id="{re.sub(r"[^a-z0-9]+", "-", n.lower()).strip("-")}"><h3><a href="{esc(u)}" target="_blank" rel="noopener">{esc(n)} ↗</a></h3><p>{esc(o)}</p></div>' for n, u, o, _ in s["diensten"]) + "</div>") if s.get("diensten") else ""}
  {"".join(f'<h2 class="wth">{esc(kop)}</h2>' + ("<ul>" + "".join(f"<li>{esc(x)}</li>" for x in items) + "</ul>" if len(items) > 1 else f"<p>{esc(items[0])}</p>") for kop, items in s.get("secties", []))}
  {site_formulier(s) if s.get("contactformulier") else ""}
  {('<p class="btn-row">' + " ".join(f'<a class="btn-out" href="{esc(u)}" target="_blank" rel="noopener">{esc(t)} ↗</a>' for t, u in s["links"]) + "</p>") if s.get("links") else ""}
  {contactblok(pg, s["contact"], s.get("contact_intro", "")) if s.get("contact") else ""}
  {adviesbox_extra(pg) if s["slug"] == "adviesbox-nl" else ""}
  {f'<h2 class="wth">Lees ook</h2><ul>{rel}</ul>' if rel else ""}
  <p class="btn-row bezoek"><a class="btn-out cta" href="{esc(s["url"])}" target="_blank" rel="noopener" aria-label="Bezoek website {esc(s["naam"])}">Bezoek website ↗</a></p>
  <p><a href="{pg.rel("sites")}">← Alle handige websites</a></p>
  <p class="src">Bron: <a href="{esc(s["url"])}" target="_blank" rel="noopener">{esc(s["naam"].lower())}</a> (stand 4 november 2026).</p>
</div></main>"""
        ld_site = {"@context": "https://schema.org", "@type": "WebSite", "name": s["naam"], "url": s["url"], "description": s["ondertitel"],
                   "inLanguage": "nl-NL", "about": " ".join(s["tekst"])[:500]}
        if beeld:
            ld_site["image"] = SITE_URL + beeld
        body += '<script type="application/ld+json">' + json.dumps(ld_site, ensure_ascii=False).replace("</", "<\\/") + "</script>"
        write("sites/" + s["slug"], layout(pg, s.get("titel") or titel_kort(s["naam"], s["ondertitel"]), body, None, " ".join(s["tekst"])), kluis=False)
    # overzicht (alleen via footer en zoeker bereikbaar, geen tegel)
    pg = Page("sites")
    kaarten = "".join(
        f'<div class="wtwhy sitekaart">'
        + (f'<a class="sitebeeld{" logo" if s.get("logo") else ""}" href="{pg.rel("sites/" + s["slug"])}" tabindex="-1" aria-hidden="true">'
           f'<img src="{pg.rel(s.get("logo") or s["afbeelding"])}" alt="" loading="lazy"></a>' if (s.get("logo") or s.get("afbeelding")) else "")
        + f'<h3><a href="{pg.rel("sites/" + s["slug"])}">{esc(s["naam"])}</a></h3><p>{esc(s["ondertitel"])}</p>'
        f'<p class="sitebtn"><a class="btn-out cta" href="{pg.rel("sites/" + s["slug"])}" aria-label="Meer info over {esc(s["naam"])}">Meer info</a></p></div>'
        for s in sorted((x for x in lijst if not x.get("niet_in_overzicht") and not x.get("doorverwijzen")), key=lambda x: x["naam"].lower()))
    body = f"""{crumbs(pg, [("Handige websites", None)])}
<main class="subpage mhz"><div class="wrap">
  <h1>Handige websites</h1>
  <p class="lead">Alle websites rondom eBlinqx, de Nationale Hypotheekbond en Blinqx Verzekering &amp; Hypotheek op een rij, plus de belangrijke partijen in de keten. Klik op ‘Meer info’ voor alles over de partij en de link naar hun website.</p>
  <div class="wtwhys pkaarten">{kaarten}</div>
</div></main>"""
    write("sites", layout(pg, "Handige websites", body, None,
                          "Overzicht van alle websites rondom eBlinqx, de Nationale Hypotheekbond en Blinqx Verzekering & Hypotheek."), kluis=False)


TEAM_BANKING = [("Igor Driessen", "Director Banking &amp; Financial Services", "igor-driessen", "+31620615614", "06 20 61 56 14", "igor.driessen@blinqx.tech"),
             ("Bob van Dam", "Product Enablement Manager", "bob-van-dam", "+31643811940", "06 43 81 19 40", "bob.van.dam@blinqx.tech"),
             ("Oscar Kuypers", "Business Development Manager", "oscar-kuypers", "+31628321881", "06 28 32 18 81", "oscar.kuypers@blinqx.tech"),
             ("Jeroen Oversteegen", "Non Executive Director Business Partners", "jeroen-oversteegen", "+31621247257", "06 21 24 72 57", "jeroen.oversteegen@blinqx.tech"),
             ("Jos van Driesum", "Directeur Products", "jos-van-driesum", "+31644081447", "06 44 08 14 47", "jos.van.driesum@blinqx.tech"),
             ("Dennes Roes", "Directeur Hypotheekadvies · Founder eBlinqx Hypotheekadvies", "dennes-roes", "+31651117893", "06 51 11 78 93", "dennes.roes@blinqx.tech")]


def render_banking():
    """Tegel Banking & Insurance: Hypotheekcijfer.nl en Pensioencijfer.nl."""
    pg = Page("banking-insurance")
    volg = ["hypotheekcijfer-nl", "pensioencijfer-nl", "renteadministratie-nl", "hypotheekrente-api-nl", "orv-api-nl"]
    lijst = sorted((s for s in sites_laden() if s["slug"] in volg), key=lambda s: volg.index(s["slug"]))
    blokken = "".join(
        f'<div class="mhz-duo"><div><h2 class="wth">{esc(s["naam"])}</h2><p><strong>{esc(s["ondertitel"])}</strong></p>'
        + "".join(f"<p>{esc(t)}</p>" for t in s["tekst"])
        + f'<p class="btn-row"><a class="btn-out cta" href="{esc(s["url"])}" target="_blank" rel="noopener" aria-label="Bezoek website {esc(s["naam"])}">Bezoek website ↗</a>'
        f'<a class="btn-out" href="{pg.rel("sites/" + s["slug"])}">Meer over {esc(s["naam"])}</a></p></div>'
        + (f'<figure><img src="{pg.rel(s.get("logo") or s["afbeelding"])}" alt="{esc(s["naam"])}" loading="lazy"'
           f'{chr(32) + "style=" + chr(34) + "max-width:340px;margin:0 auto;display:block" + chr(34) if s.get("logo") else ""}></figure>'
           if (s.get("logo") or s.get("afbeelding")) else "")
        + "</div>" for s in lijst)
    leden = TEAM_BANKING
    team = "".join(f'<div class="lid"><img src="{pg.rel("bronnen/team/" + f + ".webp")}" alt="{esc(n)}" loading="lazy">'
                   f'<h3>{esc(n)}</h3><p class="rol">{r}</p><p><a href="tel:{tel}">M: {telt}</a>{"<br><a href=" + chr(34) + "mailto:" + m + chr(34) + ">" + m + "</a>" if m else ""}</p></div>'
                   for n, r, f, tel, telt, m in leden)
    body = f"""{crumbs(pg, [("Banking &amp; Insurance", None)])}
<main class="subpage mhz"><div class="wrap">
  <h1>Banking &amp; Insurance</h1>
  <p class="lead">Oplossingen voor banken, geldverstrekkers en verzekeraars: klanten zelf inzicht geven in hun financiële situatie met één helder cijfer, en grip op het renteproces van analyse tot publicatie.</p>
  {blokken}
  <h2 class="wth">Ook beschikbaar: hypotheekvoorwaarden-API en hypotheek validatie engine</h2>
  <div class="wtwhys">
    <div class="wtwhy"><h3>Hypotheekvoorwaarden-API</h3><p>Naast de actuele rentes via de <a href="{pg.rel("sites/hypotheekrente-api-nl")}">hypotheekrente-API</a> zijn ook de hypotheekvoorwaarden van geldverstrekkers via een API beschikbaar, om in je eigen systemen, tools en vergelijkingen te gebruiken.</p></div>
    <div class="wtwhy"><h3>Hypotheek validatie engine</h3><p>Met de hypotheek validatie engine controleer je hypotheekaanvragen en -gegevens geautomatiseerd, zodat je eerder ziet of een aanvraag compleet en juist is.</p></div>
  </div>
  <p class="mhz-tip"><strong>Naast deze API's hebben we nog veel meer financiële API's.</strong> Vraag een van onderstaande collega's naar de mogelijkheden, mail <a href="mailto:relatie-vh@blinqx.tech">relatie-vh@blinqx.tech</a> of bel <a href="tel:+31207582111">020 758 21 11</a>.</p>
  <h2 class="wth" id="team">Ons team</h2>
  <div class="team">{team}</div>
</div></main>"""
    # gestructureerde gegevens: aanbod (ItemList van diensten), team (Person) en veelgestelde vragen
    aanbod = [{"@type": "ListItem", "position": i + 1, "item": {"@type": "Service", "name": s_["naam"], "url": s_["url"],
                                                              "description": " ".join(s_["tekst"])[:300], "provider": {"@type": "Organization", "name": "Blinqx"}}}
              for i, s_ in enumerate(lijst)]
    aanbod += [{"@type": "ListItem", "position": len(aanbod) + 1, "item": {"@type": "Service", "name": "Hypotheekvoorwaarden-API", "provider": {"@type": "Organization", "name": "Blinqx"},
                "description": "De hypotheekvoorwaarden van geldverstrekkers via een API, voor gebruik in eigen systemen, tools en vergelijkingen."}},
               {"@type": "ListItem", "position": len(aanbod) + 2, "item": {"@type": "Service", "name": "Hypotheek validatie engine", "provider": {"@type": "Organization", "name": "Blinqx"},
                "description": "Geautomatiseerde controle van hypotheekaanvragen en -gegevens op volledigheid en juistheid."}}]
    personen = [{"@type": "Person", "name": n, "jobTitle": html.unescape(r), "image": SITE_URL + "bronnen/team/" + f + ".webp", "telephone": tel,
                 **({"email": m} if m else {}), "worksFor": {"@type": "Organization", "name": "Blinqx"}} for n, r, f, tel, telt, m in leden]
    faq_b = [("Welke oplossingen biedt Blinqx voor banken en verzekeraars?",
              "Onder meer Hypotheekcijfer.nl en Pensioencijfer.nl (klanten inzicht geven met één cijfer), Renteadministratie.nl (rentetool van analyse "
              "tot publicatie), de hypotheekrente-API, de ORV-API, de hypotheekvoorwaarden-API en de hypotheek validatie engine."),
             ("Zijn er meer financiële API's?", "Ja. Naast deze API's zijn er nog veel meer financiële API's. Vraag een van de collega's op deze pagina naar de mogelijkheden."),
             ("Met wie neem ik contact op?", "Met een van de teamleden op deze pagina, via relatie-vh@blinqx.tech of 020 758 21 11.")]
    ld_b = [{"@context": "https://schema.org", "@type": "ItemList", "name": "Banking & Insurance: oplossingen en API's van Blinqx", "itemListElement": aanbod},
            {"@context": "https://schema.org", "@type": "Organization", "name": "Blinqx – Banking & Insurance", "url": SITE_URL + "banking-insurance/", "member": personen},
            {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq_b]}]
    body += "".join('<script type="application/ld+json">' + json.dumps(x, ensure_ascii=False).replace("</", "<\\/") + "</script>" for x in ld_b)
    write("banking-insurance", layout(pg, "Banking & Insurance: API's en tools voor banken", body, None,
                                      "Oplossingen en financiële API's van Blinqx voor banken, geldverstrekkers en verzekeraars: Hypotheekcijfer.nl, "
                                      "Pensioencijfer.nl, Renteadministratie.nl, de hypotheekrente-API, ORV-API, hypotheekvoorwaarden-API en validatie engine."))


COACH_URL = "https://verzekeringhypotheek.blinqx.tech/oplossingen/adviescoach"
COACH_INTRO = ("AdviesCoach is een coach die met je meekijkt en meedenkt in eBlinqx Hypotheekadvies. AdviesCoach werkt "
               "automatisch mee in het dossier dat je al gebruikt: geen nieuw scherm, geen dubbele invoer. Het signaleert tijdens "
               "het gesprek mogelijke fouten, jij oordeelt, en aan het eind ligt de adviessamenvatting al klaar.")
COACH_KORT = [
    ("Klantprofiel, automatisch opgebouwd", "Uit de gegevens die je al vastlegt, inclusief Procesversneller, KYC en het klantportaal."),
    ("ComplianceScan tijdens het advies", "Signaleert of klantprofiel, berekening en motivering logisch op elkaar aansluiten."),
    ("Adviessamenvatting staat klaar", "Klantspecifiek opgebouwd; jij controleert, vult aan en rondt af."),
    ("Eén doorlopende flow", "Van klantprofiel tot adviesrapport, vanuit dezelfde dossiergegevens."),
    ("Jij blijft in controle", "Geen score of black box: AdviesCoach signaleert, jij beslist en ondertekent."),
    ("Meer tijd voor je klant", "Minder uitzoek-, overtyp- en herstelwerk, elke dag opnieuw."),
]


def app_ld(naam, url, omschrijving, beeld, prijs=None, eenheid=None, extra=None):
    """SoftwareApplication-gegevens (schema.org) voor productpagina's: beter begrepen door Google en AI-zoekmachines."""
    d = {"@context": "https://schema.org", "@type": "SoftwareApplication", "name": naam, "url": SITE_URL + url,
         "applicationCategory": "BusinessApplication", "operatingSystem": "Web", "inLanguage": "nl-NL", "description": omschrijving,
         "image": SITE_URL + beeld, "publisher": {"@type": "Organization", "name": "Blinqx", "url": "https://verzekeringhypotheek.blinqx.tech/"},
         "audience": {"@type": "BusinessAudience", "audienceType": "Hypotheekadviseurs en financieel adviseurs"}}
    if prijs is not None:
        d["offers"] = {"@type": "Offer", "price": prijs, "priceCurrency": "EUR",
                       "priceSpecification": {"@type": "UnitPriceSpecification", "price": prijs, "priceCurrency": "EUR",
                                              "unitText": eenheid or "per maand", "valueAddedTaxIncluded": False}}
    if extra:
        d.update(extra)
    return '<script type="application/ld+json">' + json.dumps(d, ensure_ascii=False).replace("</", "<\\/") + "</script>"


def render_adviescoach():
    """AdviesCoach (bron: verzekeringhypotheek.blinqx.tech/oplossingen/adviescoach, november 2026)."""
    pg = Page("adviescoach")
    kort = "".join(f'<div class="wtwhy"><h3>{esc(t)}</h3><p>{esc(x)}</p></div>' for t, x in COACH_KORT)
    stappen = [
        ("Klantprofiel", "Het volledige klantbeeld, automatisch opgebouwd uit de gegevens die je al vastlegt, inclusief Procesversneller en KYC. Zo staat het complete verhaal van je klant in één dossier, niet verspreid over losse bronnen."),
        ("ComplianceScan", "AdviesCoach wijst je op wat aandacht verdient; jij beoordeelt. De scan controleert of klantprofiel, berekening en motivering logisch op elkaar aansluiten, zodat je klant het advies ook echt kan volgen."),
        ("Adviessamenvatting", "Een begrijpelijke, klantspecifieke samenvatting op basis van jouw advies, opgebouwd volgens de AFM-leidraad. Jij controleert, vult aan waar nodig en rondt af zoals je gewend bent."),
        ("Adviesrapport", "Wordt opgebouwd tijdens het adviesgesprek, vanuit dezelfde dossiergegevens als het klantprofiel en de adviessamenvatting."),
    ]
    st = "".join(f'<li><strong>{esc(t)}</strong><br>{esc(x)}</li>' for t, x in stappen)
    controle = ["Geen score, geen percentage: je ziet signalen, nooit een cijfer dat voor jou beslist.",
                "Herleidbaar, geen black box: elke suggestie is terug te voeren naar het klantprofiel of de berekening.",
                "Je dossierdata blijft van jou: het wordt gebruikt om jouw advies te ondersteunen, nooit om modellen van andere partijen te trainen.",
                "Geen giswerk van een AI-model: wat wordt gesignaleerd komt uit de gegevens in je eigen dossier; AI helpt bij de toelichting.",
                "Als kantoorhouder zet je AdviesCoach zelf aan of uit. Staat het uit, dan verandert er niets aan hoe je nu werkt."]
    faq = [
        ("Wat is AdviesCoach?", COACH_INTRO),
        ("Werkt AdviesCoach in een apart programma?", "Nee. AdviesCoach zit middenin eBlinqx Hypotheekadvies, waar je dossier al staat: geen nieuw scherm, geen dubbele invoer en geen exportstap. Je hoeft dus ook geen dossiergegevens naar ChatGPT of andere losse tools te kopiëren."),
        ("Wat kost AdviesCoach?", "Je kunt AdviesCoach tot 1 februari 2027 gratis proberen. Wil je daarna doorgaan, dan kost het € 25 (exclusief btw) per unieke HDN-aanvraag in een adviesdossier (volgens verzekeringhypotheek.blinqx.tech, november 2026)."),
        ("Beslist AdviesCoach over het advies?", "Nee. AdviesCoach signaleert, jij beslist en jij ondertekent. Jij blijft eigenaar van het advies."),
    ]
    faq_html = "".join(f'<details class="wtfaq"><summary>{esc(q)}</summary><p>{esc(a)}</p></details>' for q, a in faq)
    faq_ld = json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]},
        ensure_ascii=False).replace("</", "<\\\\/")
    body = f"""{crumbs(pg, [("AdviesCoach", None)])}
<main class="subpage mhz"><div class="wrap">
  <h1>AdviesCoach</h1>
  <p class="badge-gratis">Tot 1-2-2027 gratis proberen</p>
  <p class="lead"><strong>Een coach die met je meekijkt en meedenkt.</strong> Meer overzicht, meer controle, minder uitzoek- en herstelwerk.</p>
  <div class="mhz-intro"><div><p>{esc(COACH_INTRO)}</p>
    <p>Van handmatig advies naar begeleid advies: geen gegevens meer verzamelen die al in het dossier staan, geen motivering die je dossier na dossier opnieuw schrijft, en geen twijfel aan het eind of de onderbouwing overeind blijft.</p>
    <p class="btn-row"><a class="btn-out cta" href="{COACH_URL}" target="_blank" rel="noopener">Start met AdviesCoach ↗</a></p></div>
    <figure><img src="{pg.rel("bronnen/adviescoach/header.webp")}" alt="AdviesCoach in eBlinqx Hypotheekadvies: klantprofiel, ComplianceScan en adviessamenvatting" loading="lazy"></figure></div>
  <h2 class="wth">Wat levert het op?</h2>
  <div class="wtwhys">{kort}</div>
  <h2 class="wth">Eén geïntegreerde flow</h2>
  <p>AdviesCoach begeleidt je van klantprofiel tot adviessamenvatting. AI en procesautomatisering zitten er al veilig in verwerkt.</p>
  <ol class="abs-stappen">{st}</ol>
  <h2 class="wth">Loopt mee vanaf het eerste gesprek</h2>
  <p>Zodra het eerste klantgesprek begint, is het klantprofiel al voor een belangrijk deel gevuld, met prefills uit het klantportaal (UwKluis), de <a href="{pg.rel("procesversneller")}">Procesversneller</a> en KYC. Tijdens het advies kijkt de ComplianceScan mee en tikt je aan zodra iets niet lekker aansluit, precies op tijd om er nog iets mee te doen. Aan het eind ligt de adviessamenvatting klaar.</p>
  <h2 class="wth">Je blijft in controle</h2>
  <ul>{"".join(f"<li>{esc(x)}</li>" for x in controle)}</ul>
  <h2 class="wth">Probeer AdviesCoach gratis</h2>
  <p>Je kunt AdviesCoach tot 1 februari 2027 gratis en vrijblijvend proberen. Daarna kost het € 25 (exclusief btw) per unieke HDN-aanvraag in een adviesdossier. Het aantal gebruikers wordt stap voor stap uitgebreid (eerst maximaal 100 kantoren) en de onboarding verloopt in fases: je hoort het zodra je aan de beurt bent.</p>
  <p class="btn-row"><a class="btn-out cta" href="{COACH_URL}" target="_blank" rel="noopener">Meld je aan ↗</a></p>
  <p class="mhz-tip">Let op: AdviesCoach ondersteunt de adviseur, maar het advies en de verantwoordelijkheid daarvoor blijven bij jou. De adviessamenvatting volgt volgens Blinqx de AFM-leidraad; controleer die altijd voordat je afrondt.</p>
  <h2 class="wth">Veelgestelde vragen</h2>
  {faq_html}
  <script type="application/ld+json">{faq_ld}</script>
  <p>Lees ook: <a href="{pg.rel("releasenotes-hypotheekadvies")}">Releasenotes eBlinqx Hypotheekadvies</a>, <a href="{pg.rel("kennisbank/quinn-mail-koppelen-taken-aanmaken-en-reply")}">Quinn Mail</a> en <a href="{pg.rel("procesversneller")}">Proces-versneller</a>.</p>
  <p class="src">Bron: <a href="{COACH_URL}" target="_blank" rel="noopener">verzekeringhypotheek.blinqx.tech</a> (stand 5 november 2026). Prijzen en voorwaarden kunnen wijzigen.</p>
</div></main>"""
    body += app_ld("AdviesCoach", "adviescoach/", COACH_INTRO, "bronnen/adviescoach/header.webp", 25, "per unieke HDN-aanvraag in een adviesdossier",
                   {"featureList": [t for t, _ in COACH_KORT], "isPartOf": {"@type": "SoftwareApplication", "name": "eBlinqx Hypotheekadvies"}})
    write("adviescoach", layout(pg, "AdviesCoach: een coach die met je meekijkt en meedenkt", body, None,
                                "AdviesCoach in eBlinqx Hypotheekadvies: automatisch klantprofiel, ComplianceScan tijdens het advies en een "
                                "klantspecifieke adviessamenvatting. Tot 1-2-2027 gratis te proberen."))


def render_mijnhuiszaken():
    """MijnHuiszaken: klantomgeving met realtime woningaanbod (bron: aansluiten.mijnhuiszaken.nl, november 2026)."""
    pg = Page("mijnhuiszaken")
    img = lambda f, alt: f'<img src="{pg.rel("bronnen/mijnhuiszaken/" + f)}" alt="{esc(alt)}" loading="lazy">'
    voordelen = [
        ("Realtime woningaanbod", "Door de samenwerking met NVM-makelaars ziet je klant direct het nieuwste woningaanbod dat past bij "
         "zijn of haar zoekwensen, met e-mailalerts zodra er een geschikte woning op de markt komt."),
        ("Voortdurend in beeld", "Tijdens het zoeken naar een woning ben jij continu in beeld: je logo en contactgegevens staan in "
         "de omgeving van de klant én in de e-mailalerts. Zo houd je mogelijke concurrentie buiten de deur."),
        ("Inzicht in zoekgedrag", "Weet eerder dan de markt wie er in beweging komt. Je krijgt inzicht in het zoekgedrag van je "
         "klanten en kunt op het juiste moment contact opnemen."),
        ("Het woningaanbod via je eigen website", "Toon het actuele woningaanbod op de website van je kantoor. Woningzoekers zoeken bij jou, zien jouw "
         "naam en blijven bij jou in beeld."),
        ("Ook voor bestaande klanten", "Je klanten zien de geschatte waarde van hun woning en hoeveel mensen er op zoek zijn naar "
         "een woning zoals de hunne. Willen ze verhuizen? Dan weet jij het als eerste."),
        ("Contact met één klik", "Worden de plannen concreet en is advies op maat nodig, dan neemt je klant met één klik contact "
         "met je op."),
    ]
    blokken = "".join(f'<div class="wtwhy"><h3>{esc(t)}</h3><p>{esc(x)}</p></div>' for t, x in voordelen)
    faq = [
        ("Wat is MijnHuiszaken?", MHZ_INTRO),
        ("Wat levert MijnHuiszaken een hypotheekadviseur op?",
         "Je bindt leads al tijdens hun oriëntatie op de woningmarkt, blijft voortdurend in beeld en krijgt inzicht in wie er "
         "gaat verhuizen. Zo bouw je een voorsprong op ten opzichte van andere adviseurs en stel je je hypotheekadvies zeker."),
        ("Hoe nodig ik klanten uit?",
         "Via een button op je website, een link in een e-mail of gewoon bij jou aan tafel. De klant maakt daarna zelf een "
         "zoekprofiel aan en ziet in zijn omgeving jouw logo en contactgegevens."),
        ("Wat kost MijnHuiszaken?",
         "Voor de klant is MijnHuiszaken gratis. Voor jou als adviseur geldt € 79,- per maand voor 1.000 klanten, plus "
         "eenmalig € 350,- voor het inrichten (tarief volgens aansluiten.mijnhuiszaken.nl, november 2026)."),
    ]
    faq_html = "".join(f'<details class="wtfaq"><summary>{esc(q)}</summary><p>{esc(a)}</p></details>' for q, a in faq)
    faq_ld = json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]},
        ensure_ascii=False).replace("</", "<\\/")
    body = f"""{crumbs(pg, [("MijnHuiszaken", None)])}
<main class="subpage mhz"><div class="wrap">
  <h1>MijnHuiszaken</h1>
  <p class="lead"><strong>Blijf in beeld vanaf de eerste zoekopdracht – het actuele woningaanbod voor jouw klanten.</strong> Voorzie huizenzoekers van realtime woningaanbod met MijnHuiszaken (ook wel geschreven als Mijn Huiszaken).</p>
  <div class="mhz-intro"><div><p>{esc(MHZ_INTRO)}</p>
    <p>Meer dan de helft van de mensen die bij je langskomen of je website bezoeken, oriënteert zich al op de woningmarkt. Met hypotheekvragen zijn ze bij jou aan het juiste adres. Met MijnHuiszaken help je ze voortaan ook met het vinden van een woning, en bouw je een voorsprong op ten opzichte van andere hypotheekadviseurs.</p>
    <p class="btn-row"><a class="btn-out cta" href="{MHZ_URL}" target="_blank" rel="noopener">Demo aanvragen of aansluiten</a>
    <a class="btn-out" href="https://mijnhuiszaken.nl/" target="_blank" rel="noopener">Bekijk het woningaanbod</a></p></div>
    <figure>{img("images-hero-desktop.webp", "Woningzoeker en hypotheekadviseur, verbonden via MijnHuiszaken")}</figure></div>
  <h2 class="wth">Bekijk de video</h2>
  {MHZ_VIDEO(pg)}
  <h2 class="wth">Waarom MijnHuiszaken?</h2>
  <div class="wtwhys">{blokken}</div>
  <div class="mhz-duo">
    <figure>{img("image-daarommhz.webp", "Hypotheekadviseur voor woningen met te-koopborden")}</figure>
    <div><h2 class="wth">Neem de regie in eigen hand</h2>
      <p>Van iedereen die bij je langskomt of je website bezoekt, oriënteert meer dan de helft zich al op de woningmarkt. Help hen voortaan ook met het vinden van een woning. Zo bouw je een grotere voorsprong op ten opzichte van andere hypotheekadviseurs.</p></div>
  </div>
  <div class="mhz-duo">
    <div><h2 class="wth">Ook voor bestaande klanten</h2>
      <p>Je klanten zien in hun dashboard de geschatte waarde van hun eigen woning, hun hypotheek, gevonden woningen en hoeveel mensen er op zoek zijn naar een woning zoals de hunne. Willen ze verhuizen? Dan weet jij dat als eerste.</p></div>
    <figure>{img("image-dashboard.webp", "Dashboard van MijnHuiszaken met woningwaarde, hypotheek, gevonden woningen en zoekopdrachten")}</figure>
  </div>
  <div class="mhz-duo">
    <div><h2 class="wth">Verstevig de band met je klant</h2>
      <p>Bind leads tijdens hun oriëntatie en stel zo je hypotheekadvies zeker. Uitnodigen is zo gebeurd: via een button op je website, een link in een e-mail of gewoon bij jou aan tafel. In MijnHuiszaken maakt de klant eenvoudig een zoekprofiel aan en vindt hij jouw logo en contactgegevens. Zo blijf je steeds in beeld, ook in de e-mailalerts met woningaanbod, en ben je altijd dichtbij voor vragen.</p></div>
    <figure>{img("image-voortdurendinthepicture.webp", "Adviseur en klant geven elkaar een hand")}</figure>
  </div>
  <div class="mhz-duo">
    <figure>{img("image-klantreis.webp", "Woningen met te-koopborden van NVM-makelaars")}</figure>
    <div><h2 class="wth">Alles voor je klant op één plek</h2>
      <p>In hun eigen online omgeving vinden je klanten alles wat ze nodig hebben: het Nederlandse woningaanbod van NVM-makelaars, filters voor hun voorkeuren, e-mailalerts, het woningaanbod via de website van hun adviseur, handige rekentools, hypotheeknieuws en de geschatte waarde van hun eigen woning.</p>
      <p>MijnHuiszaken koppelt woningzoekers, hun hypotheekadviseur en hun aan- of verkoopmakelaar aan elkaar, zodat ze met één klik met elkaar in contact zijn.</p></div>
  </div>
  <h2 class="wth">Tarieven</h2>
  <div class="mhz-prijs"><p class="mhz-bedrag">€ 79,- <small>per maand voor 1.000 klanten</small></p>
    <ul><li>Gratis voor de klant</li><li>Compleet woningaanbod</li><li>Rekentools</li><li>Woningwaarde berekenen</li><li>Hypotheeknieuws</li></ul>
    <p>Eenmalig inrichten: € 350,-</p>
    <p><a class="btn-out cta" href="{MHZ_URL}tarieven/" target="_blank" rel="noopener">Account aanvragen</a></p></div>
  <p class="mhz-tip">Tip: combineer MijnHuiszaken met de <a href="{pg.rel("websitetools")}">websitetools</a> op je eigen website. Bezoekers rekenen eerst zelf, zoeken daarna woningen in MijnHuiszaken, en jij blijft in beide stappen in beeld.</p>
  <div class="mhz-duo" id="woonprijs">
    <div><h2 class="wth">Nieuw: Woonprijs in MijnHuiszaken</h2>
      <p>Woonprijs is geïntegreerd in MijnHuiszaken. Met de knop <strong>Check deze woning</strong> vraagt je klant rechtstreeks vanuit een woning in MijnHuiszaken een complete woninganalyse aan: woningwaarde, funderingsrisico's, verduurzamingsmogelijkheden, biedstrategie en buurtinformatie, voor € 2,99 per analyse.</p>
      <p>Met <strong>Woonprijs Business</strong> bied je als advieskantoor deze analyses gratis aan je klanten aan en zie je in je eigen dashboard welke woningen ze onderzoeken. Zo neem je op het juiste moment zelf het initiatief.</p>
      <p class="btn-row"><a class="btn-out cta" href="{pg.rel("partners/woonprijs")}">Meer over Woonprijs</a> <a class="btn-out" href="https://www.woonprijs.nl/business" target="_blank" rel="noopener">Woonprijs Business ↗</a></p>
      <p>Meer over MijnHuiszaken: <a href="https://www.mijnhuiszaken.nl" target="_blank" rel="noopener">www.mijnhuiszaken.nl</a> · <a href="{pg.rel("zoeken")}?q=mijnhuiszaken">alles over MijnHuiszaken op deze supportsite</a>.</p></div>
    <figure class="wp-live"><img src="{pg.rel("bronnen/woonprijs/woonprijs-mijnhuiszaken-live.webp")}" alt="We zijn live: Woonprijs nu geïntegreerd in MijnHuiszaken, Check deze woning voor € 2,99" loading="lazy"></figure>
  </div>
  <h2 class="wth">Veelgestelde vragen</h2>
  {faq_html}
  <script type="application/ld+json">{faq_ld}</script>
  <h2 class="wth">Eerst zien, dan geloven?</h2>
  <p>Boek vrijblijvend een online demo; binnen 20 minuten weet je hoe alles werkt. Bel <a href="tel:+31365238455">036 523 8455</a>, mail <a href="mailto:info@mijnhuiszaken.nl">info@mijnhuiszaken.nl</a> of vraag een demo aan via <a href="{MHZ_URL}contact/" target="_blank" rel="noopener">aansluiten.mijnhuiszaken.nl</a>.</p>
  <p class="src">Bron: <a href="{MHZ_URL}" target="_blank" rel="noopener">aansluiten.mijnhuiszaken.nl</a> (stand 4 november 2026). Tarieven en voorwaarden kunnen wijzigen.</p>
</div></main>"""
    body += app_ld("MijnHuiszaken", "mijnhuiszaken/", MHZ_INTRO, "bronnen/mijnhuiszaken/images-hero-desktop.webp", 79, "per maand voor 1.000 klanten",
                   {"alternateName": "Mijn Huiszaken", "featureList": [t for t, _ in MHZ_KORT]})
    write("mijnhuiszaken", layout(pg, "MijnHuiszaken: het actuele woningaanbod voor jouw klanten", body, None,
                                  "MijnHuiszaken (Mijn Huiszaken): klantomgeving voor hypotheekadviseurs met realtime NVM-woningaanbod, e-mailalerts, "
                                  "rekentools en woningwaarde. Bind leads vanaf de oriëntatie en blijf in beeld bij aan- en verkoop."))


def video_fig(pg, mp4, poster, naam, omschrijving, duur, bijschrift, anker="video"):
    """Eigen video (mp4 in bronnen/) met VideoObject-gegevens voor Google en AI-zoekmachines."""
    ld = json.dumps({"@context": "https://schema.org", "@type": "VideoObject", "name": naam, "description": omschrijving,
                     "thumbnailUrl": SITE_URL + poster, "contentUrl": SITE_URL + mp4, "uploadDate": "2026-11-04",
                     "duration": duur, "inLanguage": "nl-NL"}, ensure_ascii=False)
    return (f'<figure class="mhz-video" id="{anker}"><video controls preload="none" playsinline poster="{pg.rel(poster)}" width="1920" height="1080">'
            f'<source src="{pg.rel(mp4)}" type="video/mp4">Je browser kan deze video niet afspelen. '
            f'<a href="{pg.rel(mp4)}">Download de video (mp4)</a>.</video><figcaption>{esc(bijschrift)}</figcaption></figure>'
            f'<script type="application/ld+json">{ld}</script>')

HELPCENTERS = json.load(open(os.path.join(TOOLS, "helpcenters.json"), encoding="utf8"))
HELPCENTERS_BY = {c["key"]: c for c in HELPCENTERS}
HC_LINKS = {  # extra verwijzingen onder het overzicht van een kennisbank
    "finrust": [("video/finrust", "FinRust-video's"), ("sites/finrust-nl", "Meer over FinRust")],
    "adviesbox": [("sites/adviesbox-nl", "Meer over Adviesbox"), ("adviesbox-online", "Kennisbank Adviesbox Online")],
    "adviesbox-online": [("sites/adviesbox-nl", "Meer over Adviesbox"), ("adviesbox-classic", "Kennisbank Adviesbox Classic")],
    "fastlane": [("releasenotes-hypotheekadvies", "Releasenotes eBlinqx Hypotheekadvies")],
    "finconnect": [("releasenotes-finconnect", "Releasenotes FinConnect")],
    "finly": [("finly-crm", "Meer over Finly CRM")],
}


def hc_artikelen(c):
    f = os.path.join(SRC, "helpcenters", c["key"], "helpcenter.json")
    arts = sorted(json.load(open(f, encoding="utf8")), key=lambda a: a["volg"]) if os.path.exists(f) else []
    if c["key"] == "eblinqx":  # helpcenter van eBlinqx Connect: alleen wat nog niet (of veel korter) in onze kennisbank staat
        eigen = eigen_kb_titels()
        uit = []
        for a in arts:
            m = eigen.get(titel_sleutel(a["titel"]))
            if not m:
                uit.append(a)
            elif m[1] is None:
                continue
            elif a["tekst"]:
                nieuw = woorden(a["tekst"]) - m[1]
                if len(nieuw) > 0.25 * max(1, len(woorden(a["tekst"]))):
                    uit.append(dict(a, vervangt=m[0]))
        arts = uit
    return arts


def connect_rn_extra(bestaand):
    """Releasenotes van eBlinqx Connect uit het helpcenter (intercom-help.eu/eblinqx) die nog niet in de feed staan."""
    import difflib
    f = os.path.join(SRC, "helpcenters", "eblinqx", "helpcenter.json")
    if not os.path.exists(f):
        return []
    sleutels = [titel_sleutel(re.sub(r"UwKluis / Online klantportaal|Online klantportaal", "uwkluis", x["t"], flags=re.I)) for x in bestaand]
    uit = []
    for a in json.load(open(f, encoding="utf8")):
        if a["rubriek"][0] != "Releasenotes":
            continue
        k = titel_sleutel(re.sub(r"UwKluis / Online klantportaal|Online klantportaal", "uwkluis", a["titel"], flags=re.I))
        if k in sleutels or difflib.get_close_matches(k, sleutels, 1, 0.8):
            continue
        m = re.search(r"Op \w+dag (\d{1,2}) (\w+)", (a.get("omschrijving") or "") + " " + a["tekst"])
        d = None
        if m and m.group(2).lower() in MONTHS:
            jaar = int((a.get("bijgewerkt") or "2026")[:4])
            d = date(jaar, list(MONTHS).index(m.group(2).lower()) + 1, int(m.group(1)))
        item = {"t": a["titel"], "posted": d or date.fromisoformat(a["bijgewerkt"][:10]), "updated": None, "url": a["url"], "ext": 1,
                "mini": "", "excerpt": kort(a["tekst"], 220)}
        eigen = next((x for x in hc_artikelen(HELPCENTERS_BY["eblinqx"]) if x["url"] == a["url"]), None)
        if eigen:  # volledige releasenote staat als eigen pagina op de supportsite
            item.update({"int": "eblinqx-helpcenter/" + eigen["slug"], "bron": "Releasenotes eBlinqx Connect"})
        uit.append(item)
    return uit


def titel_sleutel(t):
    import unicodedata
    t = re.sub(r"UwKluis / Online klantportaal|Online klantportaal", "uwkluis", html.unescape(t), flags=re.I)
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    t = t.replace("elements", "eblinqx").replace("eblinqx connect", "eblinqx")
    return re.sub(r"[^a-z0-9 ]+", " ", t).strip()


def woorden(t):
    return {w for w in titel_sleutel(t).split() if len(w) > 3}


_EIGEN_KB = None


def eigen_kb_titels():
    """Titel -> (pad, woorden) van de eigen kennisbankartikelen (de gebouwde pagina's)."""
    global _EIGEN_KB
    if _EIGEN_KB is None:
        _EIGEN_KB = {}
        for f in glob.glob(os.path.join(ROOT, "kennisbank", "*", "index.html")) + glob.glob(os.path.join(ROOT, "*", "index.html")):
            s = open(f, encoding="utf8").read()
            if '<main class="article"' not in s:
                continue
            m = re.search(r"<h1[^>]*>(.*?)</h1>", s, re.S)
            if m:
                i = s.find('<div class="content">')
                tekst = re.sub(r"<[^>]+>", " ", s[i:s.find("</article>", i)]) if i > 0 else ""
                pad = os.path.relpath(os.path.dirname(f), ROOT).replace(os.sep, "/")
                _EIGEN_KB[titel_sleutel(re.sub(r"<[^>]+>", "", m.group(1)))] = (pad, woorden(tekst))
        # vervangen artikelen met een nieuwe titel: de oude titel blijft herkenbaar (anders komt de helpcenter-kopie terug)
        for f in glob.glob(os.path.join(SRC, "handleidingen", "*.json")):
            d = json.load(open(f, encoding="utf8"))
            if d.get("type") == "vervanging" and d.get("oude_titel"):
                nieuw_ = _EIGEN_KB.get(titel_sleutel(d["titel"]))
                if nieuw_:
                    _EIGEN_KB[titel_sleutel(d["oude_titel"])] = (nieuw_[0], None)  # None: volledig vervangen, kopie niet tonen
    return _EIGEN_KB


def finrust_kb():
    return hc_artikelen(HELPCENTERS[0])


def hc_url_map():
    """Intercom-artikel-URL -> pad op deze site, over alle kennisbanken heen (voor links tussen artikelen)."""
    m = {}
    for c in HELPCENTERS:
        if c["key"] == "eblinqx":  # artikelen die we niet dubbel tonen: naar het eigen kennisbankartikel
            f = os.path.join(SRC, "helpcenters", c["key"], "helpcenter.json")
            for a in (json.load(open(f, encoding="utf8")) if os.path.exists(f) else []):
                e = eigen_kb_titels().get(titel_sleutel(a["titel"]))
                if e:
                    m[a["url"].split("?")[0]] = e[0]
        for a in hc_artikelen(c):
            m[a["url"].split("?")[0]] = c["pad"] + "/" + a["slug"]
    return m


def hc_titel(c):
    return f'Kennisbank {c["naam"]}'


WEGWIJZER = [  # (rubriek, loket, [(situatie, wat te doen (html), contact (html))]) – klantversie van de interne wegwijzer
    ("Software & gebruik", "Een fout, storing of vraag over de werking van eBlinqx", [
        ("Blokkerende fout of storing: je kunt niet verder werken", "Bel direct met Support. Mail in dit geval niet eerst.",
         '<a href="tel:+31850180069">085 018 00 69</a>'),
        ("Vraag of probleem dat je werk niet blokkeert", "Vraag het eerst aan Fin in eBlinqx, daarna aan Quinn hier op de supportsite. Nog niet opgelost? Mail Support.",
         'Fin → Quinn → <a href="mailto:support-eblinqx@blinqx.tech">support-eblinqx@blinqx.tech</a>'),
        ("Er loopt al een ticket", "Vraag de status na of vul je melding aan. Vermeld altijd het ticketnummer.",
         '<a href="mailto:support-eblinqx@blinqx.tech">support-eblinqx@blinqx.tech</a>'),
        ("Datalek of gelekte inloggegevens", "Meld het direct.", '<a href="mailto:security@blinqx.tech">security@blinqx.tech</a>'),
    ]),
    ("Wensen & ontwikkeling", "Nieuwe mogelijkheden of productverbeteringen", [
        ("Wens of productverbetering", 'Geef je wens door aan Support; Support legt hem voor aan de product owners. Lees ook het <a href="{R}wensenbeleid/index.html">wensenbeleid</a>.',
         '<a href="mailto:support-eblinqx@blinqx.tech">support-eblinqx@blinqx.tech</a>'),
    ]),
    ("Contract & commercie", "Offertes, licenties, facturatie of afspraken", [
        ("Contract, extra licenties, add-ons, diensten of facturatie", "Neem contact op met je accountmanager.", "Je accountmanager"),
    ]),
    ("Inrichting & implementatie", "Een nieuwe omgeving of een wijziging", [
        ("Wijziging in configuratie of koppeling", "Mail je verzoek zelf. Daarna volgen inventarisatie, impact, akkoord en planning.",
         '<a href="mailto:opdrachten@blinqx.tech">opdrachten@blinqx.tech</a>'),
        ("Aanpassingen in workflows", "Meld het direct bij Project support van Blinqx.", "Project support"),
        ("Nieuwe klant, implementatie loopt nog", "Project support verzorgt de inventarisatie (indien van toepassing), planning en coördinatie van implementatie en training.", "Project support"),
        ("Nieuwe klant, omgeving opgeleverd", "Support is je eerste aanspreekpunt. De eerste 6 weken heb je een vaste klantmanager.",
         '<a href="mailto:support-eblinqx@blinqx.tech">support-eblinqx@blinqx.tech</a>'),
    ]),
    ("Data & conversie", "Gegevens migreren, overzetten of controleren", [
        ("Planning, inventarisatie en impact, of bevindingen na oplevering", "Bij meerdere bronnen maken we altijd eerst een inventarisatie. Je projectmanager Conversie begeleidt je.",
         "Je projectmanager Conversie"),
    ]),
    ("Training & advies", "Uitleg, begeleiding of beter gebruik van eBlinqx", [
        ("Zelf leren", 'Volg de <a href="{R}elearning/index.html">e-learnings</a> per onderwerp.', '<a href="{R}elearning/index.html">E-learning</a>'),
        ("Je wilt een training volgen", "Bekijk het actuele aanbod in de Blinqx Academy en schrijf je daar in.",
         '<a href="https://verzekeringhypotheek.blinqx.tech/academy" target="_blank" rel="noopener">Blinqx Academy</a>'),
        ("Training op maat", "Je accountmanager stemt je wensen af en biedt een passende training aan.", "Je accountmanager"),
        ("Advies over beter gebruik (health check of doorontwikkeling)", "Mail je verzoek zelf.", '<a href="mailto:opdrachten@blinqx.tech">opdrachten@blinqx.tech</a>'),
    ]),
]


def support_vh():
    f = os.path.join(SRC, "support-vh.json")
    return json.load(open(f, encoding="utf8")) if os.path.exists(f) else None


def alleen_hier():
    """Kennisbankartikelen van de supportsite die niet in het helpcenter van eBlinqx staan (intercom-help.eu/eblinqx):
    [(categorie, [(pad, titel), ...])], op basis van de gebouwde pagina's. Gelijk = (bijna) dezelfde titel of >60% dezelfde woorden."""
    import difflib
    f = os.path.join(SRC, "helpcenters", "eblinqx", "helpcenter.json")
    if not os.path.exists(f):
        return []
    hc = json.load(open(f, encoding="utf8"))
    sleutel = lambda t: titel_sleutel(re.sub(r"UwKluis / Online klantportaal|Online klantportaal", "uwkluis", t, flags=re.I))
    hk = [sleutel(a["titel"]) for a in hc]
    hw = [woorden(a["tekst"]) for a in hc]
    groepen = {}
    for fn_ in sorted(glob.glob(os.path.join(ROOT, "kennisbank", "*", "index.html")) + glob.glob(os.path.join(ROOT, "*", "index.html"))):
        s_ = open(fn_, encoding="utf8").read()
        if '<main class="article"' not in s_:
            continue
        cr = re.search(r'<nav aria-label="Kruimelpad">(.*?)</nav>', s_, re.S)
        delen = [html.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in re.split(r'<span class="sep"[^>]*>›</span>', cr.group(1))] if cr else []
        in_kb = os.path.basename(os.path.dirname(os.path.dirname(fn_))) == "kennisbank"
        if not (delen and delen[0] == "Kennisbank" and len(delen) >= 3) and not in_kb:
            continue
        if not (delen and delen[0] == "Kennisbank" and len(delen) >= 3):  # artikel met een eigen kop i.p.v. kruimelpad
            m_ = re.search(r"<h1[^>]*>(.*?)</h1>", s_, re.S)
            if not m_:
                continue
            delen = ["Kennisbank", "Overige handleidingen", html.unescape(re.sub(r"<[^>]+>", "", m_.group(1))).strip()]
        titel = delen[-1]
        k = sleutel(titel)
        if k in hk or difflib.get_close_matches(k, hk, 1, 0.85):
            continue
        i = s_.find('<div class="content">')
        w = woorden(re.sub(r"<[^>]+>", " ", s_[i:s_.find("</article>", i)]) if i > 0 else "")
        if any(len(w & x) / max(1, len(w | x)) > 0.6 for x in hw):
            continue
        cat = " › ".join(delen[1:-1])
        if cat.lower().startswith("overig"):
            cat = "Overige handleidingen"
        groepen.setdefault(cat, []).append((os.path.relpath(os.path.dirname(fn_), ROOT).replace(os.sep, "/"), titel))
    return sorted(groepen.items(), key=lambda x: (x[0] == "Overige handleidingen", -len(x[1]), x[0]))


def render_wegwijzer():
    """Klantgerichte wegwijzer 'Waar kan ik terecht met mijn vraag?' (klantversie van de interne Wegwijzer eBlinqx V&H)."""
    pg = Page("waar-kan-ik-terecht")
    R = "../" * pg.depth
    blokken = ""
    faq = []
    for rub, oms, rijen in WEGWIJZER:
        tr = "".join(f'<tr><th scope="row">{esc(sit)}</th><td>{wat.replace("{R}", R)}</td><td>{waar.replace("{R}", R)}</td></tr>' for sit, wat, waar in rijen)
        blokken += (f'<h2 class="wth" id="{slugify(rub)}">{esc(rub)}</h2><p>{esc(oms)}</p>'
                    f'<div class="tabel"><table class="wegwijzer"><thead><tr><th>Situatie</th><th>Wat te doen</th><th>Waar</th></tr></thead><tbody>{tr}</tbody></table></div>')
        for sit, wat, waar in rijen:
            schoon = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", x))).strip()
            faq.append({"@type": "Question", "name": f"Waar kan ik terecht bij: {sit.lower()}?",
                        "acceptedAnswer": {"@type": "Answer", "text": f"{schoon(wat)} Contact: {schoon(waar)}."}})
    intro = ("Waar kun je terecht met je vraag over eBlinqx Verzekering & Hypotheek? Bij een blokkerende storing bel je direct Support. "
             "Andere vragen stel je eerst aan Fin in eBlinqx, dan aan Quinn op de supportsite en daarna aan Support. Zo komt elke vraag goed "
             "geregistreerd binnen, gekoppeld aan jouw klantgegevens en dossier.")
    jump = " · ".join(f'<a href="#{slugify(r)}">{esc(r)}</a>' for r, _, _ in WEGWIJZER) + ' · <a href="#support-per-product">Support per product</a>'
    alleen = alleen_hier()
    alleen_blok = ""
    if alleen:
        n = sum(len(l) for _, l in alleen)
        alleen_blok = (f'<h2 class="wth" id="alleen-op-de-supportsite">Handleidingen die je alleen op deze supportsite vindt</h2>'
                       f'<p>Deze {n} handleidingen staan (nog) niet in het helpcenter van eBlinqx, dus Fin vindt ze mogelijk niet. Zoek je een van deze onderwerpen? Kijk dan hier.</p>'
                       + "".join(f'<details class="wtfaq"><summary>{esc(c)} ({len(l)})</summary><ul>'
                                 + "".join(f'<li><a href="{pg.rel(p_)}">{esc(t)}</a></li>' for p_, t in sorted(l, key=lambda x: x[1].lower())) + "</ul></details>"
                                 for c, l in alleen))
    jump += ' · <a href="#alleen-op-de-supportsite">Alleen op deze supportsite</a>' if alleen else ""
    sv = support_vh()
    per_product = ""
    if sv:
        KB = {"eblinqx connect": "kennisbank", "adviesbox": "adviesbox-classic", "eblinqx hypotheekadvies (fastlane)": "hypotheekadvies-helpcenter",
              "finconnect": "finconnect", "yes-co": "yes-co"}
        rij = ""
        for c in sv["contacten"]:
            kb = KB.get(c["product"].lower())
            rij += (f'<tr><th scope="row">{esc(c["product"])}</th><td>' + "<br>".join(f'<a href="mailto:{esc(m)}">{esc(m)}</a>' for m in c["email"])
                    + f'</td><td><a href="tel:+31{re.sub(r"\D", "", c["telefoon"])[1:]}">{esc(c["telefoon"])}</a>{f" ({esc(c["keuze"])})" if c["keuze"] else ""}</td>'
                    f'<td>{f"<a href=\"{pg.rel(kb)}\">Kennisbank</a>" if kb else "–"}</td></tr>')
        sites = "".join(f'<li><strong>{esc(x["product"])}</strong>: {esc(x["omschrijving"])} '
                        f'<a href="{esc(x["url"])}" target="_blank" rel="noopener">{esc(x["label"] or x["url"])} ↗</a></li>'
                        for x in sv["supportsites"] if "fasterforward.nl" not in x["url"])
        per_product = (f'<h2 class="wth" id="support-per-product">Support per product</h2>'
                       f'<p>Elk product heeft een eigen supportadres. Bel je 085 018 00 69, kies dan in het keuzemenu de juiste toetsen.</p>'
                       f'<div class="tabel"><table class="wegwijzer"><thead><tr><th>Product</th><th>E-mail</th><th>Telefoon (keuzemenu)</th><th>Uitleg</th></tr></thead>'
                       f'<tbody>{rij}</tbody></table></div>'
                       f'<h3>Supportsites per product</h3><ul>{sites}</ul>'
                       f'<p class="note">Bron: <a href="{esc(sv["bron"])}" target="_blank" rel="noopener">supportpagina Blinqx Verzekering &amp; Hypotheek</a>, dagelijks gecontroleerd.</p>')
    body = f"""{crumbs(pg, [("Contact", "contact"), ("Waar kan ik terecht?", None)])}
<main class="subpage"><div class="wrap">
  <h1>Waar kan ik terecht met mijn vraag?</h1>
  <p class="lead">{esc(intro)}</p>
  <div class="callout letop"><p><strong>Kun je niet verder werken?</strong> Bel direct met Support: <a href="tel:+31850180069">085 018 00 69</a>.</p></div>
  <p class="jump">Ga naar: {jump}</p>
  {blokken}
  {per_product}
  {alleen_blok}
  <p class="note">Wegwijzer eBlinqx Verzekering &amp; Hypotheek, stand oktober 2026. Zie ook <a href="{pg.rel("contact")}">Contact</a> en het <a href="{pg.rel("supportbeleid")}">supportbeleid</a>.</p>
</div></main>
<script type="application/ld+json">{json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": faq}, ensure_ascii=False).replace("</", "<\\/")}</script>"""
    write("waar-kan-ik-terecht", layout(pg, "Waar kan ik terecht met mijn vraag? Wegwijzer eBlinqx", body, None,
                                         "Wegwijzer eBlinqx V&H: bij een storing direct bellen, vragen eerst aan Fin en Quinn, en wie je helpt bij wensen, contract, inrichting, conversie en training."))


def render_propositieplaat():
    """Propositieplaat (bronnen/propositieplaat.html): alle diensten van Blinqx V&H op één plaat, A4 liggend printbaar."""
    f = os.path.join(SRC, "propositieplaat.html")
    if os.path.exists(f):
        write("brochures/propositieplaat", open(f, encoding="utf8").read().replace("{R}", "../../"), kluis=False)


def brochure_head(fn, br, t):
    """Head-tags voor een gespiegelde brochurepagina in brochures/viewer/ (die vallen buiten tools/seo.py)."""
    b = next((x for x in br if x["bestand"] == fn), None)
    url = SITE_URL + "brochures/viewer/" + ("" if fn == "index.html" else fn)
    if b:
        titel = f'Brochure {b["titel"]} 2026 | Blinqx Verzekering & Hypotheek'
        tekst = re.sub(r"^.*?Editie \d{4}\s*", "", b["tekst"])
        tekst = tekst[len(b["naam"]):].strip() if tekst.startswith(b["naam"]) else tekst
        oms = kort(f'Brochure {b["titel"]} (2026) van Blinqx Verzekering & Hypotheek. ' + tekst, 158)
        ld = {"@context": "https://schema.org", "@type": "DigitalDocument", "name": "Brochure " + b["titel"] + " 2026", "url": url,
              "description": oms, "inLanguage": "nl-NL", "genre": b.get("soort", "Brochure"),
              "isPartOf": {"@type": "CollectionPage", "name": "Brochures 2026", "url": SITE_URL + "brochures/"},
              "publisher": {"@type": "Organization", "name": "Blinqx Verzekering & Hypotheek", "url": "https://verzekeringhypotheek.blinqx.tech/"},
              "text": kort(b["tekst"], 5000)}
    else:
        titel = "Brochure-viewer: alle brochures 2026 | Blinqx Verzekering & Hypotheek"
        oms = f"Alle {len(br)} brochures 2026 van Blinqx Verzekering & Hypotheek in één viewer: bekijken, printen, als pdf opslaan en delen."
        ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": "Brochure-viewer 2026", "url": url, "description": oms,
              "inLanguage": "nl-NL", "hasPart": [{"@type": "DigitalDocument", "name": x["titel"], "url": SITE_URL + "brochures/viewer/" + x["bestand"]} for x in br]}
    og = SITE_URL + "assets/og-blinqx-vh.png"
    h = ""
    if 'name="description"' not in t:
        h += f'<meta name="description" content="{esc(oms)}">'
    h += (f'<link rel="canonical" href="{url}"><meta property="og:type" content="article"><meta property="og:title" content="{esc(titel)}">'
          f'<meta property="og:description" content="{esc(oms)}"><meta property="og:url" content="{url}"><meta property="og:image" content="{og}">'
          f'<meta property="og:locale" content="nl_NL"><meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{esc(titel)}">'
          f'<meta name="twitter:description" content="{esc(oms)}"><meta name="twitter:image" content="{og}">'
          f'<script type="application/ld+json" id="seo-brochure">{json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")}</script>')
    return h


def render_brochures():
    """Brochures 2026 op het eigen domein: de brochure-viewer (gespiegeld door tools/brochures_sync.py naar
    bronnen/brochures-site/) komt op brochures/viewer/, met daarboven een overzichtspagina brochures/ voor bezoekers en zoekmachines."""
    f = os.path.join(SRC, "brochures.json")
    if not os.path.exists(f):
        return
    br = json.load(open(f, encoding="utf8"))
    spiegel = os.path.join(SRC, "brochures-site")
    if os.path.isdir(spiegel):
        doel = os.path.join(ROOT, "brochures", "viewer")
        if os.path.isdir(doel):
            shutil.rmtree(doel)
        shutil.copytree(spiegel, doel)
        # Printen op iPhone/iPad (Safari en Chrome op iOS gebruiken WebKit): iOS negeert de randloze A4 (@page margin 0) en
        # houdt eigen marges aan, waardoor elke brochurepagina net te hoog is en een strook op een extra vel belandt (76 i.p.v.
        # 38 pagina's). Alleen daar de pagina's bij het printen iets kleiner schalen, zodat elke pagina op één vel past.
        fix = ('<style id="ios-print-fit">@media print{html.ios-print .page{zoom:.88}html.ios-print body{text-align:center}}</style>'
               '<script>(function(){var u=navigator.userAgent||"";if(/apple/i.test(navigator.vendor||"")&&(/iPhone|iPad|iPod/.test(u)||'
               '(/Macintosh/.test(u)&&navigator.maxTouchPoints>1)))document.documentElement.classList.add("ios-print");})();</script>')
        for fn in os.listdir(doel):
            if fn.endswith(".html"):
                fp = os.path.join(doel, fn)
                t = open(fp, encoding="utf8").read()
                if "doc-page" in t and "ios-print-fit" not in t:
                    t = t.replace("</head>", fix + "</head>", 1)
                # afbeeldingen die in de bron ontbreken niet tonen (anders een leeg kader met rand in viewer en print)
                ontbreekt = [m.group(0) for m in re.finditer(r'<img\b[^>]*\ssrc="(?!https?:|data:|//)([^"#?]+)"[^>]*>', t)
                             if not os.path.exists(os.path.join(doel, m.group(1)))]
                for tag in ontbreekt:
                    print("brochure-afbeelding ontbreekt in de bron:", fn, re.search(r'src="([^"]+)"', tag).group(1))
                    t = t.replace(tag, "")
                # SEO/GEO: de gespiegelde brochures krijgen omschrijving, canonical, deelplaatje en gestructureerde data
                if "seo-brochure" not in t:
                    t = t.replace("</head>", brochure_head(fn, br, t) + "</head>", 1)
                open(fp, "w", encoding="utf8").write(t)
    pg = Page("brochures")

    def oms(b):
        t = re.sub(r"^.*?Editie \d{4}\s*", "", b["tekst"])
        t = t[len(b["naam"]):].strip() if t.startswith(b["naam"]) else t
        return kort(t, 220)
    groepen = {}
    for b in br:
        groepen.setdefault(b.get("groep") or "Brochures", []).append(b)
    v = lambda b: pg.rel("brochures/viewer/index.html") + "#" + b["bestand"][:-5]
    blokken = "".join(
        f'<h2 class="wth">{esc(g)}</h2><div class="wtwhys">'
        + "".join(f'<div class="wtwhy"><p class="bron">{esc(b["soort"])}</p><h3><a href="{v(b)}">{esc(b["titel"])}</a></h3>'
                  f'<p>{esc(oms(b))}</p><p><a class="readmore" href="{v(b)}">Bekijk de brochure »</a> · '
                  f'<a href="{pg.rel("brochures/viewer/" + b["bestand"])}" target="_blank" rel="noopener">los openen of printen</a></p></div>' for b in lijst)
        + "</div>" for g, lijst in groepen.items())
    intro = (f"Alle {len(br)} brochures 2026 van Blinqx Verzekering & Hypotheek: het productoverzicht, brochures over eBlinqx Hypotheek, "
             "Verzekering (provinciaal, volmacht en beurs), CRM en Makelaardij, en partnerbrochures zoals MijnHuiszaken en VCN Partner. "
             "Bekijken, delen, printen of als pdf bewaren.")
    ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": "Brochures 2026", "url": SITE_URL + "brochures/", "description": intro,
          "mainEntity": {"@type": "ItemList", "numberOfItems": len(br), "itemListElement": [
              {"@type": "ListItem", "position": i + 1, "url": SITE_URL + "brochures/viewer/" + b["bestand"], "name": b["titel"]} for i, b in enumerate(br)]}}
    body = f"""{crumbs(pg, [("Brochures", None)])}
<main class="subpage"><div class="wrap">
  <h1>Brochures 2026</h1>
  <p class="lead">{esc(intro)}</p>
  <p class="btn-row"><a class="btn-out cta" href="{pg.rel("brochures/viewer")}">Open de brochure-viewer »</a> <a class="btn-out" href="{pg.rel("brochures/propositieplaat")}">Propositieplaat: alle diensten op één plaat »</a></p>
  {blokken}
  <p class="note">Tip: print met marges op ‘geen’ en achtergrondafbeeldingen aan; alle brochures zijn op A4.</p>
</div></main>
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")}</script>"""
    write("brochures", layout(pg, "Brochures 2026 Blinqx Verzekering & Hypotheek", body, None, intro))

def render_helpcenters():
    """Kennisbanken uit de Intercom-helpcenters (tools/intercom_sync.py): per product een overzicht per rubriek en elk
    artikel als eigen pagina, plus een verzamelpagina kennisbanken/."""
    urls = hc_url_map()
    frv = os.path.join(TOOLS, "finrust_videos.json")
    vtitel = {v["id"]: v for v in json.load(open(frv, encoding="utf8"))["videos"]} if os.path.exists(frv) else {}
    hub = []
    for c in HELPCENTERS:
        arts = hc_artikelen(c)
        if not arts:
            continue
        hub.append((c, arts))
        render_helpcenter(c, arts, urls, vtitel)
    pg = Page("kennisbanken")
    tot = sum(len(a) for _, a in hub)
    kaarten = "".join(f'<div class="wtwhy"><h2><a href="{pg.rel(c["pad"])}">{esc(hc_titel(c))}</a></h2><p>{esc(c["over"])}</p>'
                      f'<p><a class="readmore" href="{pg.rel(c["pad"])}">{len(a)} artikelen bekijken »</a></p></div>' for c, a in hub)
    intro = (f"Alle {tot} handleidingen en uitlegartikelen uit de kennisbanken van Blinqx Verzekering & Hypotheek: "
             + ", ".join(c["naam"] for c, _ in hub) + ". Dagelijks bijgewerkt en volledig doorzoekbaar.")
    ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": "Kennisbanken Blinqx Verzekering & Hypotheek",
          "url": SITE_URL + "kennisbanken/", "description": intro, "hasPart": [
              {"@type": "CollectionPage", "name": hc_titel(c), "url": SITE_URL + c["pad"] + "/", "description": c["over"]} for c, _ in hub]}
    body = f"""{crumbs(pg, [("Kennisbanken", None)])}
<main class="subpage"><div class="wrap">
  <h1>Kennisbanken van Blinqx Verzekering &amp; Hypotheek</h1>
  <p class="lead">{esc(intro)} Voor eBlinqx Connect staat alles in de <a href="{pg.rel("kennisbank")}">kennisbank eBlinqx Connect</a>.</p>
  <div class="wtwhys">{kaarten}</div>
</div></main>
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")}</script>"""
    write("kennisbanken", layout(pg, "Kennisbanken: handleidingen per product", body, None, intro))


def render_helpcenter(c, arts, urls, vtitel):
    P, naam = c["pad"], c["naam"]
    if os.path.isdir(os.path.join(ROOT, P)):  # opnieuw opbouwen: verwijderde of uitgesloten artikelen verdwijnen
        shutil.rmtree(os.path.join(ROOT, P))
    rubrieken = {}
    for a in arts:
        rubrieken.setdefault(a["rubriek"][0], {}).setdefault(" › ".join(a["rubriek"][1:]), []).append(a)
    pg = Page(P)
    blokken = []
    for r, subs in rubrieken.items():
        delen = []
        for sub, lijst in subs.items():
            li = "".join(f'<li><a href="{pg.rel(P + "/" + a["slug"])}">{esc(a["titel"])}</a>'
                         f'{f"<br><span class=\"oms\">{esc(kort(a["omschrijving"], 160))}</span>" if a["omschrijving"] else ""}</li>' for a in lijst)
            delen.append(f'{f"<h3>{esc(sub)}</h3>" if sub else ""}<ul class="frlijst">{li}</ul>')
        n = sum(len(x) for x in subs.values())
        blokken.append(f'<details class="frrub" id="{slugify(r)}"{" open" if len(arts) < 120 else ""}><summary><h2>{esc(r)} <span class="tel">({n})</span></h2></summary>{"".join(delen)}</details>')
    jump = " · ".join(f'<a href="#{slugify(r)}">{esc(r)}</a>' for r in rubrieken)
    intro = f"Alle {len(arts)} artikelen uit de kennisbank van {naam}: handleidingen en uitleg over " + ", ".join(r.lower() for r in rubrieken) + "."
    ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": hc_titel(c), "url": SITE_URL + P + "/",
          "description": intro, "about": {"@type": "SoftwareApplication", "name": naam, "applicationCategory": "BusinessApplication",
                                          "publisher": {"@type": "Organization", "name": "Blinqx Verzekering & Hypotheek"}},
          "mainEntity": {"@type": "ItemList", "numberOfItems": len(arts), "itemListElement": [
              {"@type": "ListItem", "position": i + 1, "url": SITE_URL + P + "/" + a["slug"] + "/", "name": a["titel"]} for i, a in enumerate(arts[:300])]}}
    ook = " · ".join(f'<a href="{pg.rel(u)}">{esc(t)}</a>' for u, t in HC_LINKS.get(c["key"], []))
    body = f"""{crumbs(pg, [("Kennisbanken", "kennisbanken"), (hc_titel(c), None)])}
<main class="subpage"><div class="wrap">
  <h1>{esc(hc_titel(c))}</h1>
  <p class="lead">{esc(intro)} {esc(c["over"])}</p>
  <p><label for="hcfilter"><strong>Zoek in deze kennisbank:</strong></label><br><input id="hcfilter" type="search" placeholder="bijvoorbeeld rapport, koppeling, rente" style="width:100%;max-width:420px;padding:10px;font:inherit;border:1px solid #999;border-radius:4px"> <span id="hctel" aria-live="polite"></span></p>
  <p class="jump">Ga naar: {jump}</p>
  {"".join(blokken)}
  {f'<p class="mhz-tip">Zie ook: {ook}</p>' if ook else ""}
  <p class="src">Bron: <a href="https://{c["host"]}/nl/" target="_blank" rel="noopener">helpcenter {esc(naam)}</a>. Nieuwe en gewijzigde artikelen komen er dagelijks automatisch bij.</p>
</div></main>
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")}</script>
<script>
(function () {{
  const fi = document.getElementById("hcfilter"), tel = document.getElementById("hctel");
  fi.addEventListener("input", () => {{
    const q = fi.value.toLowerCase().trim(); let n = 0;
    document.querySelectorAll(".frrub").forEach(d => {{
      let m = 0;
      d.querySelectorAll(".frlijst li").forEach(li => {{ const ok = !q || q.split(/\\s+/).every(w => li.textContent.toLowerCase().includes(w)); li.hidden = !ok; if (ok) m++; }});
      d.querySelectorAll("h3").forEach(h => {{ const ul = h.nextElementSibling; h.hidden = !!ul && ![...ul.children].some(li => !li.hidden); }});
      d.hidden = !m; if (q && m) d.open = true; n += m;
    }});
    tel.textContent = q ? n + " artikelen" : "";
  }});
}})();
</script>"""
    write(P, layout(pg, f"{hc_titel(c)}: handleidingen en uitleg", body, None, intro))

    def inhoud(pg, h, a):
        teller = [0]
        videos = []

        def img(m):
            rel = m.group(1)
            if not os.path.exists(os.path.join(ROOT, rel)):
                return ""
            teller[0] += 1
            voor = re.findall(r"<(?:p|h2|h3|li)>((?:(?!<img).)*?)</(?:p|h2|h3|li)>", h[max(0, m.start() - 1500):m.start()], re.S)
            ctx = next((x for x in (re.sub(r"<[^>]+>", "", html.unescape(v)).strip() for v in reversed(voor)) if len(x) > 3), "")
            alt = f'{a["titel"]}, stap {teller[0]}' + (f": {kort(ctx, 110)}" if ctx else "")
            return f'<img src="{pg.rel(rel)}" alt="{esc(alt)}" loading="lazy">'
        h = re.sub(r'<img data-lokaal="([^"]+)" alt="">', img, h)
        h = re.sub(r'<a data-lokaal-bestand="([^"]+)">', lambda m: f'<a href="{pg.rel(m.group(1))}" download>'
                   if os.path.exists(os.path.join(ROOT, m.group(1))) else "<a>", h)

        def yt(m):
            vid = m.group(1)
            lokaal = os.path.exists(os.path.join(ROOT, "assets", "video", vid + ".jpg"))
            th = pg.rel("assets/video/" + vid + ".jpg") if lokaal else f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
            vnaam = vtitel.get(vid, {}).get("t") or f'Video: {a["titel"]}'
            vo = {"@context": "https://schema.org", "@type": "VideoObject", "name": vnaam,
                  "description": f'{naam}-instructievideo bij het artikel "{a["titel"]}". ' + (a["omschrijving"] or ""),
                  "thumbnailUrl": (SITE_URL + "assets/video/" + vid + ".jpg") if lokaal else th,
                  "embedUrl": f"https://www.youtube-nocookie.com/embed/{vid}", "url": f"https://www.youtube.com/watch?v={vid}", "inLanguage": "nl"}
            d = vtitel.get(vid, {}).get("datum") or (a.get("bijgewerkt") or "")[:10]
            if d:
                vo["uploadDate"] = d
            videos.append(vo)
            return (f'<div class="video"><div class="frame" data-yt="{vid}"><img src="{th}" alt="{esc("Videominiatuur: " + vnaam)}" loading="lazy">'
                    f'<button class="play" type="button" aria-label="Speel {esc(vnaam)} af"><svg class="ic"><use href="#i-play"/></svg></button></div>'
                    f'<p class="vcap">{esc(vnaam)}</p></div>')
        h = re.sub(r'<div class="yt" data-yt="([^"]+)"></div>', yt, h)
        h = re.sub(r'<div class="sl" data-sl="([^"]+)"></div>', lambda m: (
            f'<p>In deze interactieve demo zie je stap voor stap hoe het werkt: <strong>{esc(a["titel"])}</strong>.</p>'
            f'<div class="video demo"><div class="frame" data-sl="https://blinqx.storylane.io/demo/{m.group(1)}?embed=inline">'
            f'<button class="play" type="button" aria-label="Start de interactieve demo {esc(a["titel"])}"><svg class="ic"><use href="#i-play"/></svg>'
            f'<span>Start de interactieve demo</span></button></div>'
            f'<p><a href="https://blinqx.storylane.io/demo/{m.group(1)}" target="_blank" rel="noopener">Open de demo in een nieuw tabblad</a></p></div>'), h)
        inhoud.videos = videos

        def link(m):
            u = html.unescape(m.group(1)).split("#")[0].split("?")[0]
            return f'href="{pg.rel(urls[u])}"' if u in urls else m.group(0)
        h = re.sub(r'href="(https://support-[a-z-]+\.vh\.blinqx\.tech/nl/articles/[^"]+)"', link, h)
        h = re.sub(r"<table>", '<table class="hc">', h)
        # links met een eBlinqx-tag (bijv. [algemeen->persoon->afbeelding|url]) als adres zijn geen echte links
        h = re.sub(r'<a [^>]*href="\[[^"]*"[^>]*>(.*?)</a>', r"<code>\1</code>", h, flags=re.S)
        return h.replace('<a href="http', '<a target="_blank" rel="noopener" href="http')

    for i, a in enumerate(arts):
        path = P + "/" + a["slug"]
        pg = Page(path)
        rub = " › ".join(a["rubriek"])
        zelfde = [b for b in arts if b["rubriek"] == a["rubriek"] and b is not a]
        if len(zelfde) > 15:  # grote rubriek: de dichtstbijzijnde artikelen
            zelfde = sorted(zelfde, key=lambda b: abs(b["volg"] - a["volg"]))[:15]
            zelfde.sort(key=lambda b: b["volg"])
        verwant = "".join(f'<li><a href="{pg.rel(P + "/" + b["slug"])}">{esc(b["titel"])}</a></li>' for b in zelfde)
        d = (a.get("bijgewerkt") or "")[:10]
        oms = a["omschrijving"] or kort(a["tekst"], 155) or (f'Interactieve demo: {a["titel"]} in eBlinqx Connect, stap voor stap.' if "data-sl=" in a["html"] else f'{a["titel"]}: uitleg uit de kennisbank van {naam}.')
        tekst_html = inhoud(pg, a["html"], a)
        ld_extra = "".join(f'<script type="application/ld+json">{json.dumps(v, ensure_ascii=False).replace("</", "<\\/")}</script>' for v in inhoud.videos)
        yt_js = """<script>
document.addEventListener("click", e => {
  const b = e.target.closest("[data-yt] .play, [data-sl] .play"); if (!b) return;
  const f = b.closest("[data-yt],[data-sl]");
  const src = f.dataset.sl || `https://www.youtube-nocookie.com/embed/${f.dataset.yt}?autoplay=1&rel=0`;
  f.innerHTML = `<iframe src="${src}" title="Video of demo" allow="autoplay; fullscreen; clipboard-write; encrypted-media; picture-in-picture" allowfullscreen></iframe>`;
});
</script>""" if inhoud.videos or "data-sl=" in tekst_html else ""
        kruimel = ([("Releasenotes", "releasenotes"), (a["titel"], None)] if a["rubriek"][0] == "Releasenotes"
                   else [("Kennisbanken", "kennisbanken"), (hc_titel(c), P), (a["rubriek"][-1], None)])
        body = f"""{crumbs(pg, kruimel)}
<main class="article"><div class="wrap cols">
  <article>
    <h1>{esc(a["titel"])}</h1>
    <p class="meta">{esc(naam)} › {esc(rub)}{f" · bijgewerkt {fmt_date(date.fromisoformat(d))}" if d else ""}</p>
    {f'<p class="lead">{esc(a["omschrijving"])}</p>' if a["omschrijving"] else ""}
    <div class="content">{tekst_html}</div>
    <p class="src">Bron: <a href="{esc(a["url"])}" target="_blank" rel="noopener">helpcenter {esc(naam)}</a></p>
  </article>
  <aside class="related">{f'<h2>Meer in {esc(a["rubriek"][-1])}:</h2><ul>{verwant}</ul>' if verwant else ""}<p><a href="{pg.rel(P)}">Hele {esc(hc_titel(c))} »</a></p><p><a href="{pg.rel("kennisbanken")}">Alle kennisbanken »</a></p></aside>
</div></main>
{ld_extra}
{yt_js}"""
        write(path, layout(pg, f'{a["titel"]} – {naam}', body, None, oms))
        if a.get("vervangt"):  # ons oudere artikel wijst naar de uitgebreidere versie uit het helpcenter
            of = os.path.join(ROOT, a["vervangt"], "index.html")
            if os.path.exists(of):
                s_ = open(of, encoding="utf8").read()
                if 'class="callout nieuwer"' not in s_ and '<div class="content">' in s_:
                    rel = "../" * (a["vervangt"].count("/") + 1) + path + "/index.html"
                    s_ = s_.replace('<div class="content">', f'<div class="callout nieuwer"><p><strong>Er is een uitgebreidere, actuele versie van dit artikel:</strong> '
                                    f'<a href="{rel}">{esc(a["titel"])}</a></p></div><div class="content">', 1)
                    open(of, "w", encoding="utf8").write(s_)


def render_finrust():
    """Alle video's van het YouTube-kanaal FinRust (tools/finrust_videos.json, bijgewerkt door tools/yt_sync.py)."""
    f = os.path.join(TOOLS, "finrust_videos.json")
    if not os.path.exists(f):
        return
    d = json.load(open(f, encoding="utf8"))
    pg = Page("video/finrust")
    kaarten = "".join(
        f'<div class="video" id="v-{esc(v["id"])}" data-zoek="{esc(v["t"].lower())}"><div class="frame" data-yt="{esc(v["id"])}">'
        f'<img src="{pg.rel("assets/video/" + v["id"] + ".jpg")}" alt="" loading="lazy">'
        f'<button class="play" type="button" aria-label="Speel {esc(v["t"])} af"><svg class="ic"><use href="#i-play"/></svg></button></div>'
        f'<h3><a href="https://www.youtube.com/watch?v={esc(v["id"])}" target="_blank" rel="noopener">{esc(v["t"])}</a></h3>'
        f'<p>FinRust{" · " + fmt_date(date.fromisoformat(v["datum"])) if v.get("datum") else ""}</p></div>' for v in d["videos"])
    body = f"""{crumbs(pg, [("Video's", "video"), ("FinRust", None)])}
<main class="subpage"><div class="wrap">
  <h1>FinRust-video's</h1>
  <p class="lead">Alle {len(d["videos"])} instructievideo's van <a href="https://finrust.nl/" target="_blank" rel="noopener">FinRust</a>: adviessoftware die adviseurs met een snel proces en heldere rapporten helpt klanten beter en completer te bedienen, ‘execution only’ te vermijden en onderhoud op de hypotheek- en verzekeringsportefeuille vorm te geven. Video's worden pas van YouTube geladen als je op afspelen klikt. Handleidingen staan in de <a href="{pg.rel("finrust")}">FinRust-kennisbank</a>.</p>
  <p><label for="frfilter"><strong>Filter op onderwerp:</strong></label><br><input id="frfilter" type="search" placeholder="bijvoorbeeld lijfrente, ORV, pensioen" style="width:100%;max-width:420px;padding:10px;font:inherit;border:1px solid #999;border-radius:4px"> <span id="frtel" aria-live="polite"></span></p>
  <div class="vgrid">{kaarten}</div>
  <p class="src">Bron: <a href="{d["url"]}" target="_blank" rel="noopener">YouTube-kanaal FinRust</a>. Nieuwe video's komen er automatisch bij.</p>
</div></main>
<script>
document.addEventListener("click", e => {{
  const b = e.target.closest("[data-yt] .play"); if (!b) return;
  const f = b.closest("[data-yt]");
  f.innerHTML = `<iframe src="https://www.youtube-nocookie.com/embed/${{f.dataset.yt}}?autoplay=1&rel=0" title="Video" allow="autoplay; encrypted-media; picture-in-picture" allowfullscreen></iframe>`;
}});
const fi = document.getElementById("frfilter"), tel = document.getElementById("frtel");
fi.addEventListener("input", () => {{
  const q = fi.value.toLowerCase().trim(); let n = 0;
  document.querySelectorAll("[data-zoek]").forEach(k => {{ const ok = !q || q.split(/\s+/).every(w => k.dataset.zoek.includes(w)); k.hidden = !ok; if (ok) n++; }});
  tel.textContent = q ? n + " video's" : "";
}});
</script>"""
    write("video/finrust", layout(pg, "FinRust-video's: instructievideo's adviessoftware", body, None,
                                  f"Alle {len(d['videos'])} instructievideo's van FinRust: hypotheek, pensioen, lijfrente, ORV, "
                                  "vermogen en financiële planning in de adviessoftware van FinRust."))


def render_websitetools():
    """Websitetools: rekentools voor op de website van de adviseur (bronnen/websitetools.json)."""
    f = os.path.join(SRC, "websitetools.json")
    if not os.path.exists(f):
        return
    data = json.load(open(f, encoding="utf8"))
    pg = Page("websitetools")
    groups = "".join(
        f'<section class="wtgroup"><h2>{esc(g["g"])}</h2><div class="wtbtns">'
        + "".join(f'<a class="wtbtn" href="{esc(t["url"])}" target="_blank" rel="noopener">{esc(t["t"])} <span aria-hidden="true">↗</span></a>'
                  for t in g["tools"]) + "</div></section>"
        for g in data["groepen"])
    n = sum(len(g["tools"]) for g in data["groepen"])
    contact = " of ".join(f'{esc(c["naam"])} (<a href="mailto:{esc(c["mail"])}">{esc(c["mail"])}</a>)' for c in data["contact"])
    waarom = [
        ("Meer en betere leads",
         "Wie rekent, heeft een concrete vraag. Direct na de uitkomst kan de bezoeker een afspraak of adviesgesprek aanvragen. "
         "De aanvraag komt rechtstreeks binnen in de leadinbox van eBlinqx Connect en/of in je mailbox, met niet alleen "
         "contactgegevens maar ook de situatie van de klant. Zo ga je het eerste gesprek goed voorbereid in."),
        ("Inzicht in je bezoekers",
         "Je ziet waar bezoekers mee bezig zijn: hun maximale hypotheek, oversluiten, aflossen of verduurzamen. "
         "Gebruik dat inzicht voor je marketing en om klanten op het juiste moment te benaderen."),
        ("Een volwassen, professionele website",
         "Actuele rentes en betrouwbare berekeningen laten zien dat je kantoor bij de tijd is. Een website die meer doet dan "
         "informeren, wekt vertrouwen, juist bij een financiële beslissing van deze omvang."),
        ("Beter gevonden in Google (SEO)",
         "Rekentools zijn waardevolle, interactieve inhoud. Bezoekers blijven langer, komen terug voor de actuele rentes en zoeken "
         "op termen als ‘maximale hypotheek berekenen’ of ‘actuele hypotheekrente’. Dat zijn signalen die zoekmachines belonen."),
        ("Zichtbaar in AI-zoekmachines (GEO)",
         "ChatGPT, Gemini en Copilot beantwoorden hypotheekvragen steeds vaker zelf en verwijzen daarbij naar bronnen. Pagina’s met "
         "heldere uitleg, actuele cijfers en een rekenmodule zijn precies het soort bron dat zij noemen."),
        ("Klanten blijven betrokken",
         "Ook na het afsluiten: met de bespaarcheck en de tools voor aflossen en verduurzamen hebben bestaande klanten een reden om "
         "terug te komen, en heb jij een natuurlijke aanleiding voor een vervolggesprek."),
    ]
    waarom_html = "".join(f'<div class="wtwhy"><h3>{esc(t)}</h3><p>{esc(x)}</p></div>' for t, x in waarom)
    tips = [
        "Geef elke tool een eigen pagina met een duidelijke titel en een korte uitleg in je eigen woorden, bijvoorbeeld "
        "‘Bereken je maximale hypotheek’. Dat helpt zowel Google als AI-zoekmachines om je pagina te begrijpen en te tonen.",
        "Zet direct onder de uitkomst een duidelijke vervolgstap, zoals ‘Plan een vrijblijvend oriëntatiegesprek’.",
        "Laat de aanvragen uit de tools rechtstreeks binnenkomen in de leadinbox van eBlinqx Connect en/of in je e-mail, zodat "
        "elke lead direct in je werkproces staat.",
        "Link vanuit je nieuwsberichten en blogs naar de tools, bijvoorbeeld bij een renteverandering naar het renteoverzicht.",
        "Vermeld bij elke tool dat de uitkomst een indicatie is en geen advies, en verwijs voor persoonlijk advies naar een gesprek.",
    ]
    tips_html = "".join(f"<li>{esc(t)}</li>" for t in tips).replace(
        "de leadinbox van eBlinqx Connect",
        f'<a href="{pg.rel("kennisbank/leadinbox-gebruiken-vanaf-contactformulier-op-website")}">de leadinbox van eBlinqx Connect</a>')
    faq = [
        ("Wat zijn websitetools?",
         f"Websitetools zijn rekentools die je op de website van je advieskantoor plaatst. Bezoekers berekenen er zelf hun maximale "
         f"hypotheek, maandlasten, besparing bij aflossen of oversluiten, of bekijken de actuele hypotheekrentes. Er zijn {n} tools in "
         f"{len(data['groepen'])} rubrieken. Aanvragen van bezoekers komen rechtstreeks binnen in de leadinbox van eBlinqx Connect "
         f"en/of in je e-mail."),
        ("Waarom zijn rekentools belangrijk voor een hypotheekadviseur?",
         "Woningzoekers oriënteren zich online, vaak al lang voordat ze een adviseur bellen. Met rekentools op je eigen website help je "
         "ze in die fase al verder, maak je je kantoor zichtbaar en zet je bezoekers om in concrete adviesaanvragen."),
        ("Helpen rekentools om beter gevonden te worden?",
         "Ja. Interactieve en actuele inhoud zorgt ervoor dat bezoekers langer blijven en terugkomen, en sluit aan op veelgebruikte "
         "zoekvragen. Met een duidelijke uitleg bij elke tool wordt je pagina ook eerder als bron genoemd door AI-zoekmachines."),
        ("Zijn de uitkomsten een hypotheekadvies?",
         "Nee. De uitkomsten zijn een indicatie op basis van de gegevens die de bezoeker invult. Voor een persoonlijk advies is altijd "
         "een gesprek met een adviseur nodig."),
        ("Hoe plaats ik een rekentool op mijn website?",
         "De rekentools worden in de huisstijl van je kantoor op je website geplaatst. Neem contact op met Blinqx Verzekering & "
         "Hypotheek; de contactgegevens staan onderaan deze pagina."),
    ]
    faq_html = "".join(f"<details class=\"wtfaq\"><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in faq)
    faq_ld = json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]},
        ensure_ascii=False).replace("</", "<\\/")
    body = f"""{crumbs(pg, [("Websitetools", None)])}
<main class="subpage"><div class="wrap">
  <h1>Websitetools</h1>
  <p class="lead">Rekentools voor op je eigen website: laat bezoekers zelf hun maximale hypotheek, maandlasten of de actuele rentes bekijken en zet ze zo om in leads. Er zijn {n} tools in {len(data["groepen"])} rubrieken. Klik op een tool om een voorbeeld te bekijken (opent in een nieuw tabblad).</p>
  <h2 class="wth">Bekijk de video</h2>
  {video_fig(pg, "bronnen/websitetools/rekentools-video.mp4", "bronnen/websitetools/rekentools-video.webp",
             "Rekentools voor op de website van de adviseur",
             "Een compleet pakket rekentools van Blinqx voor de website van je kantoor, gekoppeld aan eBlinqx: hypotheek berekenen, "
             "aflossen en besparen, woning en verduurzamen, klantinzicht.", "PT2M36S",
             "Rekentools voor op de website: het complete pakket per categorie, gekoppeld aan eBlinqx (2,5 minuut).")}
  <h2 class="wth">Waarom rekentools op je website?</h2>
  <p>Een hypotheek begint online. Woningzoekers oriënteren zich vaak al weken voordat ze een adviseur bellen: hoeveel kan ik lenen, wat worden mijn maandlasten, wat doet de rente? Met de rekentools geef je die antwoorden op je eigen website en ben jij het kantoor dat ze als eerste verder helpt.</p>
  <div class="wtwhys">{waarom_html}</div>
  <h2 class="wth">De rekentools</h2>
  {groups}
  <h2 class="wth">Zo haal je er het meeste uit</h2>
  <ul class="wttips">{tips_html}</ul>
  <h2 class="wth">Veelgestelde vragen</h2>
  {faq_html}
  <script type="application/ld+json">{faq_ld}</script>
  <div class="oud wtnote" role="note">{esc(data["disclaimer"])}</div>
  <p class="mhz-tip">Zie de rekentools live op een kantoorwebsite: bekijk ons <a href="{pg.rel("demo-kantoor")}">demo-kantoor</a>.</p>
  <h2 class="wth">Websitetools op je eigen website?</h2>
  <p>De rekentools zijn in de huisstijl van je kantoor op je eigen website te plaatsen. Neem voor meer informatie contact op met {contact}.</p>
  <p class="src">Bron: <a href="{esc(data["bron"])}" target="_blank" rel="noopener">verzekeringhypotheek.blinqx.tech</a> (stand {fmt_date(date.fromisoformat(data["opgehaald"]))}).</p>
</div></main>"""
    body += app_ld("Websitetools (rekentools voor je website)", "websitetools/", "Rekentools voor de website van je advieskantoor: bezoekers "
                   "berekenen zelf hun maximale hypotheek, maandlasten of de actuele rentes, en aanvragen komen binnen in de leadinbox van "
                   "eBlinqx Connect en/of je mail.", "bronnen/websitetools/rekentools-video.webp", None, None,
                   {"featureList": [t for t, _ in WT_KORT]})
    write("websitetools", layout(pg, "Websitetools: rekentools voor je website", body, None,
                                 "Rekentools voor de website van je advieskantoor: meer en betere leads, inzicht in bezoekers, een professionele "
                                 "uitstraling en betere vindbaarheid in Google en AI-zoekmachines. Hypotheek berekenen, rentes, aflossen en verduurzamen."))


def downloads_items():
    """Pdf's uit tools/downloads.json: lokaal (bronnen/wayback/wp-content/uploads) of anders uit het archief."""
    f = os.path.join(TOOLS, "downloads.json")
    if not os.path.exists(f):
        return []
    cdx = {}
    cf = os.path.join(WAYBACK_DIR, "_cdx.json")
    if os.path.exists(cf):
        for ts, orig, _ in json.load(open(cf)):
            if orig.lower().endswith(".pdf"):
                cdx[orig.split("/wp-content/uploads/")[-1]] = (ts, orig.replace("http://", "https://"))
    out = []
    for rub in json.load(open(f, encoding="utf8"))["rubrieken"]:
        for pad, titel in rub["items"]:
            lokaal = os.path.join(WAYBACK_DIR, "wp-content", "uploads", pad)
            y, m = pad.split("/")[:2]
            item = {"rub": rub["naam"], "t": titel, "pad": pad, "datum": f"{MAANDEN[int(m) - 1]} {y}"}
            if os.path.exists(lokaal):
                item["href"] = "bronnen/wayback/wp-content/uploads/" + pad
                item["kb"] = max(1, os.path.getsize(lokaal) // 1024)
            elif pad in cdx:
                ts, orig = cdx[pad]
                item["url"] = f"https://web.archive.org/web/{ts}id_/{orig}"
            else:
                continue
            out.append(item)
    return out


def render_downloads():
    items = downloads_items()
    if not items:
        return
    pg = Page("downloads")
    rubs = []
    for naam in dict.fromkeys(i["rub"] for i in items):
        lis = []
        for i in items:
            if i["rub"] != naam:
                continue
            href = pg.rel(i["href"]) if i.get("href") else i["url"]
            meta = i["datum"] + (f' · pdf, {i["kb"]:,} kB'.replace(",", ".") if i.get("kb") else " · pdf")
            lis.append(f'<li><a class="dl" href="{esc(href)}" target="_blank" rel="noopener">'
                       f'<svg class="ic"><use href="#i-file"/></svg><span><b>{esc(i["t"])}</b><small>{esc(meta)}</small></span></a></li>')
        rubs.append(f'<section class="dlgroup"><h2>{esc(naam)}</h2><ul class="dllist">{"".join(lis)}</ul></section>')
    body = f"""{crumbs(pg, [("Downloads", None)])}
<main class="subpage"><div class="wrap">
  <h1>Downloads</h1>
  <p class="lead">Handleidingen, voorbeeldrapporten en oudere releasenotes als pdf. Een deel van deze documenten stamt uit de tijd van Elements en kan verouderd zijn; kijk voor de actuele werkwijze in de <a href="{pg.rel("kennisbank")}">kennisbank</a>.</p>
  {"".join(rubs)}
</div></main>"""
    write("downloads", layout(pg, "Downloads", body, None, "Handleidingen, voorbeeldrapporten en oudere releasenotes van eBlinqx / Elements als pdf."))


def render_nieuwsbrief():
    pg = Page("nieuwsbrief")
    body = f"""{crumbs(pg, [("Nieuwsbrief", None)])}
<main class="subpage"><div class="wrap">
  <h1>Op de hoogte blijven?</h1>
  <p class="lead">Meld je aan voor de nieuwsbrief van Blinqx Verzekering &amp; Hypotheek en ontvang regelmatig tips, nieuws en de belangrijkste releases van eBlinqx.</p>
  <div id="nb-form"></div>
  <p><button type="button" class="btn-out cta" data-nieuwsbrief>Aanmelden voor de nieuwsbrief</button></p>
  <p id="nb-fallback" hidden>Aanmelden kan ook via de website van <a href="https://verzekeringhypotheek.blinqx.tech/" target="_blank" rel="noopener">Blinqx Verzekering &amp; Hypotheek</a> (onderaan de pagina).</p>
  <p class="src">Het aanmeldformulier wordt pas geladen als je op de knop klikt. Je gegevens worden verwerkt door Blinqx Verzekering &amp; Hypotheek via HubSpot. Afmelden kan altijd via de link in de nieuwsbrief (zie ook <a href="{pg.rel("kennisbank/nieuwsbrief-afmelden")}">nieuwsbrief afmelden</a>).</p>
</div></main>"""
    write("nieuwsbrief", layout(pg, "Nieuwsbrief", body, None, "Meld je aan voor de nieuwsbrief van Blinqx Verzekering & Hypotheek."))


def render_privacy():
    pg = Page("privacy")
    body = f"""{crumbs(pg, [("Privacy", None)])}
<main class="subpage"><div class="wrap"><article class="content" style="max-width:780px">
  <h1>Privacy en cookies</h1>
  <p>Deze supportsite plaatst zelf geen cookies en gebruikt geen statistieken of advertentiediensten. Een paar onderdelen komen van andere diensten; die worden zo veel mogelijk pas geladen als je ze zelf gebruikt.</p>
  <h2>Diensten van derden op deze site</h2>
  <ul>
    <li><b>Chatknop</b> (rechtsonder): de chatbot van Blinqx. Wat je in de chat typt, wordt door Blinqx verwerkt. De chatknop onthoudt in je browser alleen waar je de knop hebt neergezet.</li>
    <li><b>Nieuwsbrief</b>: het aanmeldformulier van Blinqx Verzekering &amp; Hypotheek (HubSpot) wordt pas geladen als je op de aanmeldknop klikt.</li>
    <li><b>Scherm delen</b> (contactpagina): verbinding via ISL Online, alleen als je een sessiecode invult.</li>
    <li><b>Video's en e-learnings</b>: YouTube (in de privacyvriendelijke modus) en Storylane worden pas geladen als je op afspelen of starten klikt.</li>
    <li><b>Rekentools en trainingen</b>: openen op de website van Hypotheekbond en de Blinqx Academy.</li>
    <li><b>Afbeeldingen</b> die nog niet op deze site staan, worden geladen uit het Internet Archive (web.archive.org).</li>
  </ul>
  <h2>Privacyverklaring en cookieverklaring van Blinqx</h2>
  <p>Voor de verwerking van persoonsgegevens door Blinqx gelden de <a href="https://verzekeringhypotheek.blinqx.tech/privacy-statement" target="_blank" rel="noopener">privacyverklaring</a> en de <a href="https://verzekeringhypotheek.blinqx.tech/cookieverklaring" target="_blank" rel="noopener">cookieverklaring</a> van Blinqx Verzekering &amp; Hypotheek.</p>
</article></div></main>"""
    write("privacy", layout(pg, "Privacy en cookies", body, None, "Welke diensten deze supportsite gebruikt en waar je de privacyverklaring van Blinqx vindt."))


def render_404():
    # GitHub Pages serveert 404.html vanaf de root; absolute paden zijn daar niet bekend, dus root-relatief.
    pg = Page("")
    body = """<main class="subpage"><div class="wrap">
  <h1>Pagina niet gevonden</h1>
  <p>Deze pagina bestaat (nog) niet in de herstelde supportsite. Gebruik de zoekfunctie hierboven of ga terug naar de <a href="/index.html">homepage</a>.</p>
  <div id="sugg" hidden><h2>Bedoelde je misschien:</h2><ul class="sugg"></ul></div>
</div></main>
<script src="zoeken/zoekindex.js"></script>
<script>
(function () {
  var IDX = window.ZOEKINDEX || [];
  var strip = function (s) { return (s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase(); };
  var words = strip(decodeURIComponent(location.pathname)).split(/[^a-z0-9]+/)
    .filter(function (w) { return w.length > 2 && ["fasterforward", "support", "kennisbank", "index", "html", "categorien", "page"].indexOf(w) < 0; });
  if (!words.length) return;
  var res = IDX.map(function (r) {
    var t = " " + strip(r.t).replace(/[^a-z0-9]+/g, " ") + " ", h = strip(r.h), sc = 0;
    words.forEach(function (w) { if (h.indexOf(w) >= 0) sc += 3; if (t.indexOf(" " + w) >= 0) sc += 2; });
    if (sc && r.k === "kennisbank") sc += 2;
    return [sc, r];
  }).filter(function (x) { return x[0] >= Math.min(4, words.length * 2); }).sort(function (a, b) { return b[0] - a[0]; }).slice(0, 6);
  if (!res.length) return;
  var ul = document.querySelector("#sugg ul");
  res.forEach(function (x) {
    var li = document.createElement("li"), a = document.createElement("a");
    a.href = x[1].ext ? x[1].h : document.querySelector(".brand").getAttribute("href").replace("index.html", "") + x[1].h;
    a.textContent = x[1].t; li.appendChild(a); ul.appendChild(li);
  });
  document.getElementById("sugg").hidden = false;
})();
</script>"""
    html_ = layout(pg, "Pagina niet gevonden", body, None,
                   "Deze pagina bestaat niet (meer). Zoek op onderwerp of kies een van de voorgestelde pagina's van Blinqx Support.")
    html_ = html_.replace("<head>", '<head>\n<meta name="robots" content="noindex">', 1)
    html_ = re.sub(r'(href|src|action)="(?!https?:|mailto:|tel:|#|/)([^"]*)"', lambda m: f'{m.group(1)}="{SITE_BASE}{m.group(2)}"', html_)
    html_ = html_.replace('href="/index.html"', f'href="{SITE_BASE}index.html"')
    write("404.html", html_)


def redirect_doel(path, cats):
    """Oud adres -> (doelpad, zoekterm of None). None als er geen zinnig doel is."""
    p = path.strip("/")
    if re.match(r"(wp-|feed|comments|xmlrpc)", p) or "wp-login" in p:
        return None
    m = re.match(r"(.*)/embed$", p)
    if m:
        return (m.group(1), None)
    m = re.match(r"tags?/([^/]+)", p)
    if m:
        return ("zoeken", m.group(1).replace("-", " "))
    p = re.sub(r"/page/\d+$", "", p)
    vast = {"category/release": "releasenotes", "category/algemeen": "nieuws", "categorien/elements": "kennisbank",
            "categorien/eblinqx": "kennisbank"}
    if p in vast:
        return (vast[p], None)
    if os.path.exists(os.path.join(ROOT, p, "index.html")):
        return (p, None)
    # oude (sub)categorie: best passende huidige categorie of subcategorie op naam
    slug = re.sub(r"^(category|categorien)/", "", p)
    slug = re.sub(r"^artikelen-?|\d+$|-(eblinqx|elements)\d*$", "", slug)
    woorden = set(slug.split("-")) - {""}
    best, score = None, 0
    for cname, c in cats.items():
        kand = [(cname, cat_target(cats, cname))] + [(sn, sub_target(cats, cname, sb)) for sn, sb in c["subs"].items() if sb["items"]]
        for naam, doel in kand:
            n = set(slugify(naam).split("-"))
            sc = len(woorden & n) / max(1, len(woorden | n))
            if sc > score and os.path.exists(os.path.join(ROOT, doel, "index.html")):
                best, score = doel, sc
    return (best if score >= 0.5 else "kennisbank", None)


def render_redirects(cats):
    """Doorverwijzingen voor oude adressen die geen eigen pagina meer hebben (tags, paginering, oude categorieën)."""
    from urllib.parse import quote
    oud = set()
    s = open(os.path.join(SRC, "inventaris.html"), encoding="utf8").read()
    for d in json.loads(re.search(r"const DATA = (\[.*?\]);\n", s, re.S).group(1)):
        oud.add(d["u"])
    cf = os.path.join(WAYBACK_DIR, "_cdx.json")
    if os.path.exists(cf):
        oud |= {o for _, o, m in json.load(open(cf)) if "html" in (m or "")}
    # Doorverwijzingen die al op de oude site stonden (plugin Redirection, uit de databaseback-up)
    oudsite = {}
    rf = os.path.join(WPDB_DIR, "doorverwijzingen.json")
    if os.path.exists(rf):
        for r in json.load(open(rf, encoding="utf8")):
            oudsite[r["van"]] = r["naar"]
            oud.add(BASE + "/" + r["van"] + "/")
    for van, naar in VERVANGEN.items():
        oudsite[van] = naar
        oud.add(BASE + "/" + van + "/")
    n = 0
    for u in sorted(oud):
        path = re.sub(r"^https?://(www\.)?support\.fasterforward\.nl", "", u.split("#")[0].split("?")[0]).strip("/")
        if not path or os.path.exists(os.path.join(ROOT, path, "index.html")) or re.search(r"\.\w{2,4}$", path):
            continue
        naar = oudsite.get(path)
        if naar is not None and not naar.startswith("http"):
            naar = naar.strip("/")
            doel = (naar, None) if (naar == "" or os.path.exists(os.path.join(ROOT, naar, "index.html"))) else redirect_doel(naar, cats)
        else:
            doel = redirect_doel(path, cats)
        if not doel or doel[0] == path:
            continue
        pg = Page(path)
        href = pg.rel(doel[0]) + (f"?q={quote(doel[1])}" if doel[1] else "")
        absu = SITE_URL + (doel[0] + "/" if doel[0] else "") + (f"?q={quote(doel[1])}" if doel[1] else "")
        write(path, f"""<!doctype html>
<html lang="nl"><head><meta charset="utf-8"><title>Doorverwijzen… - Blinqx Support</title>
<meta name="robots" content="noindex"><link rel="canonical" href="{esc(absu)}">
<meta http-equiv="refresh" content="0; url={esc(href)}">
<script>location.replace({json.dumps(href)} + location.hash);</script></head>
<body><p>Deze pagina is verhuisd. Ga naar <a href="{esc(href)}">de nieuwe pagina</a>.</p></body></html>
""", kluis=False)
        n += 1
    print(f"doorverwijzingen: {n}")


LASTMOD = os.path.join(TOOLS, "sitemap_lastmod.json")


def render_sitemap(pages):
    """sitemap.xml met <lastmod>. Per pagina wordt een hash van de inhoud bewaard in tools/sitemap_lastmod.json; verandert
    de inhoud, dan wordt lastmod de builddatum. Eerste keer: de wijzigingsdatum uit de WordPress-database, anders vandaag."""
    import hashlib, datetime
    vandaag = datetime.date.today().isoformat()
    wp = {}
    wpf = os.path.join(WPDB_DIR, "paginas.json")
    if os.path.exists(wpf):
        for d in json.load(open(wpf, encoding="utf8")):
            m = re.fullmatch(r"(\d{1,2}) (\w+) (\d{4})", (d.get("gewijzigd") or "").strip())
            if m and m.group(2) in MAANDEN:
                wp[d["pad"].strip("/")] = f"{m.group(3)}-{MAANDEN.index(m.group(2)) + 1:02d}-{int(m.group(1)):02d}"
    oud = json.load(open(LASTMOD, encoding="utf8")) if os.path.exists(LASTMOD) else {}
    nieuw = {}
    for f in glob.glob(os.path.join(ROOT, "**", "index.html"), recursive=True):
        rel = os.path.relpath(os.path.dirname(f), ROOT).replace(os.sep, "/")
        if rel.split("/")[0] in ("bronnen", "tools", "zoeken", "assets", ".github"):
            continue
        with open(f, "rb") as fh:
            inhoud = fh.read()
        if b'http-equiv="refresh"' in inhoud[:600]:
            continue  # doorverwijzing, geen eigen pagina
        u = "" if rel == "." else rel
        h = hashlib.sha1(inhoud).hexdigest()[:16]
        vorig = oud.get(u)
        if vorig and vorig["h"] == h:
            nieuw[u] = vorig
        else:
            nieuw[u] = {"h": h, "d": vandaag if vorig else min(wp.get(u, vandaag), vandaag)}
    for f in sorted(glob.glob(os.path.join(ROOT, "brochures", "viewer", "*.html"))):
        u = "brochures/viewer/" + os.path.basename(f)
        if u.endswith("/index.html"):
            continue  # de viewer zelf staat al als brochures/viewer in de lijst
        with open(f, "rb") as fh:
            h = hashlib.sha1(fh.read()).hexdigest()[:16]
        vorig = oud.get(u)
        nieuw[u] = vorig if vorig and vorig["h"] == h else {"h": h, "d": vandaag}
    with open(LASTMOD, "w", encoding="utf8") as fh:
        json.dump(dict(sorted(nieuw.items())), fh, ensure_ascii=False, indent=0)
        fh.write("\n")
    def media(u):
        """Afbeeldingen (image-sitemap) en video's (video-sitemap) van een pagina."""
        if u.endswith(".html"):
            return ""
        f = os.path.join(ROOT, u, "index.html") if u else os.path.join(ROOT, "index.html")
        s_ = open(f, encoding="utf8").read()
        mm = re.search(r"<main\b.*?</main>", s_, re.S)
        main = mm.group(0) if mm else ""
        uit, gezien = [], set()
        for im in re.findall(r"<img\b[^>]*>", main)[:20]:
            src = re.search(r'\ssrc="([^"]+)"', im)
            if not src or src.group(1).startswith(("data:", "http")) or src.group(1).endswith(".svg"):
                continue
            absu = SITE_URL + os.path.normpath(os.path.join(u, src.group(1))).replace(os.sep, "/").lstrip("./")
            if absu in gezien:
                continue
            gezien.add(absu)
            alt = (re.search(r'\salt="([^"]*)"', im) or [None, ""])[1]
            uit.append(f"<image:image><image:loc>{esc(absu)}</image:loc>" + (f"<image:title>{alt}</image:title>" if alt else "") + "</image:image>")
        for ld in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', s_, re.S):
            try:
                j = json.loads(ld)
            except Exception:  # noqa: BLE001
                continue
            if isinstance(j, dict) and j.get("@type") == "VideoObject" and j.get("thumbnailUrl"):
                v = (f"<video:video><video:thumbnail_loc>{esc(j['thumbnailUrl'])}</video:thumbnail_loc>"
                     f"<video:title>{esc(j['name'][:100])}</video:title><video:description>{esc(j.get('description', j['name'])[:2000])}</video:description>")
                if j.get("contentUrl"):
                    v += f"<video:content_loc>{esc(j['contentUrl'])}</video:content_loc>"
                elif j.get("embedUrl"):
                    v += f"<video:player_loc>{esc(j['embedUrl'])}</video:player_loc>"
                m_ = re.fullmatch(r"PT(\d+)M(\d+)S", j.get("duration", ""))
                if m_:
                    v += f"<video:duration>{int(m_.group(1)) * 60 + int(m_.group(2))}</video:duration>"
                if re.fullmatch(r"\d{4}-\d{2}-\d{2}", j.get("uploadDate", "")):
                    v += f"<video:publication_date>{j['uploadDate']}</video:publication_date>"
                uit.append(v + "</video:video>")
        return "".join(uit)
    xml = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:image="http://www.google.com/schemas/sitemap-image/1.1" '
           'xmlns:video="http://www.google.com/schemas/sitemap-video/1.1">']
    xml += [f"  <url><loc>{SITE_URL}{(u if u.endswith('.html') else u + '/') if u else ''}</loc><lastmod>{nieuw[u]['d']}</lastmod>{media(u)}</url>" for u in sorted(nieuw)]
    xml.append("</urlset>")
    write("sitemap.xml", "\n".join(xml) + "\n")
    with open(os.path.join(ROOT, "robots.txt"), "w", encoding="utf8") as fh:
        fh.write(f"User-agent: *\nAllow: /\nDisallow: /tools/\n\nSitemap: {SITE_URL}sitemap.xml\n")


# ---------------------------------------------------------------- main

def clean_output():
    for d in OUTDIRS:
        shutil.rmtree(os.path.join(ROOT, d), ignore_errors=True)
    # losse artikelmappen in de root (alles met een gegenereerde index.html en markering)
    for d in os.listdir(ROOT):
        f = os.path.join(ROOT, d, ".generated")
        if os.path.isfile(f):
            shutil.rmtree(os.path.join(ROOT, d))


def main():
    clean_output()
    pages = load_sources()
    cats, feeds = build_structure(pages)

    shutil.copytree(os.path.join(TOOLS, "assets"), os.path.join(ROOT, "assets"))
    wistje_js()

    n = {"article": 0, "cat": 0, "sub": 0}
    for p in pages.values():
        if not p.get("skip") and p.get("role"):
            PAGES_BY_PATH[p["path"]] = p
    for p in pages.values():
        if p.get("skip"):
            continue
        if p.get("role") == "article":
            render_article(cats, feeds, p); n["article"] += 1
    for name in cats:
        if cats[name]["subs"] or cats[name]["loose"]:
            render_category(cats, name); n["cat"] += 1
            for sub in cats[name]["subs"].values():
                if sub["items"]:
                    render_sub(cats, name, sub); n["sub"] += 1
    for name, items in feeds.items():
        render_feed(name, items)
    render_kennisbank(cats)
    render_video()
    render_videopaginas(pages)
    render_finrust()
    render_helpcenters()
    render_brochures()
    render_propositieplaat()
    render_wegwijzer()
    render_eigen_nieuws()
    render_elearning()
    render_fastlane()
    render_releasenotes_overig()
    render_trainingen()
    render_procesversneller()
    render_websitetools()
    render_mijnhuiszaken()
    render_adviescoach()
    render_yesco()
    render_toolsvoorvastgoed()
    render_woningwaarderapport()
    render_actiefbeheerscan()
    render_hypotheekrenteapp()
    render_partners()
    render_finly()
    render_demokantoor()
    render_status()
    render_pv_stukken()
    render_pv_downloaden()
    render_sites()
    render_historie()
    render_banking()
    render_downloads()
    render_nieuwsbrief()
    render_privacy()
    render_search(pages, cats)
    render_home(cats, feeds, pages)
    render_404()
    render_redirects(cats)
    import seo
    info = seo.uitvoeren(ROOT, SITE_URL)
    kb = sorted((u for u in info if u.startswith("kennisbank/")), key=lambda u: info[u]["h1"].lower())
    seo.llms_txt(ROOT, SITE_URL, info, [
        ("Start", ["", "kennisbank", "contact", "status", "zoeken"]),
        ("Partners", ["partners"] + sorted(u for u in info if u.startswith("partners/"))),
        ("Productinformatie", ["websitetools", "mijnhuiszaken", "yes-co", "tools-voor-vastgoed", "woningwaarderapport",
                               "actiefbeheerscan", "hypotheekrente-app", "finly-crm", "demo-kantoor", "banking-insurance", "adviescoach", "procesversneller",
                               "procesversneller/stukken-per-geldverstrekker", "procesversneller/gegevens-zelf-downloaden", "brochures/propositieplaat"]),
        ("Over Blinqx", ["historie", "brochures", "waar-kan-ik-terecht"]),
        ("Kennisbanken per product", ["kennisbanken"] + [c["pad"] for c in HELPCENTERS]),
        *[(hc_titel(c), [u for u in (c["pad"] + "/" + a["slug"] for a in hc_artikelen(c)) if u in info]) for c in HELPCENTERS],
        ("Handige websites", ["sites"] + sorted(u for u in info if u.startswith("sites/"))),
        ("Video's", ["video", "video/finrust"] + sorted(u for u in info if u.startswith("video/") and u != "video/finrust")),
        ("Releasenotes", ["releasenotes", "releasenotes-hypotheekadvies", "releasenotes-finconnect", "releasenotes-dias"]),
        ("Nieuws, tips en leren", ["nieuws"] + [n["slug"] for n in eigen_nieuws() if n["slug"] in info] + ["tips", "elearning", "video", "trainingen", "downloads"]),
        ("Beleid", ["supportbeleid", "opdrachtenbeleid", "klachtenbeleid", "wensenbeleid", "privacy"]),
        ("Kennisbank-artikelen", kb),
    ])
    import webp
    webp.uitvoeren(ROOT)
    render_sitemap(pages)

    # markeer root-mappen met gegenereerde inhoud zodat een volgende build ze kan opruimen
    for p in pages.values():
        if not p.get("skip") and p.get("role") and p["path"] and "/" not in p["path"]:
            open(os.path.join(ROOT, p["path"], ".generated"), "w").close()
    print(f"artikelen: {n['article']}, categorieën: {n['cat']}, subcategorieën: {n['sub']}, "
          f"nieuws: {len(feeds['Nieuws'])}, tips: {len(feeds['Tips'])}, releasenotes: {len(feeds['Release notes'])}")


if __name__ == "__main__":
    main()
