#!/usr/bin/env python3
"""Stukkenoverzicht van de Procesversneller dagelijks controleren. Haalt het actuele overzicht (Excel) op bij de
brondataleverancier, leest per geldverstrekker welke stukken vervallen en werkt bronnen/procesversneller-stukken.json en
de staafdiagram-afbeelding bij als er iets is veranderd. De naam van de leverancier komt niet op de site.

Gebruik: python3 tools/pv_stukken_sync.py
"""
import io, json, os, re, sys, urllib.request, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
F = os.path.join(ROOT, "bronnen", "procesversneller-stukken.json")
UA = {"User-Agent": "Mozilla/5.0 (supportsite eBlinqx)"}
PAGINAS = ["https://ockto.eu/hypotheekverstrekkers", "https://ockto.eu/hypotheekverstrekkers_brondata_service"]
MAAND = {m: i + 1 for i, m in enumerate(["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus",
                                         "september", "oktober", "november", "december"])}
MAAND["okotber"] = 10


def haal(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return r.read()


def main():
    import openpyxl
    d = json.load(open(F, encoding="utf8"))
    docs = d["documenten"]
    url = None
    for p in PAGINAS:
        try:
            m = re.search(r'href="(https://ockto\.eu/hubfs/[^"]+\.xlsx)"', haal(p).decode("utf8", "replace"))
        except Exception as e:  # noqa: BLE001
            print("niet bereikbaar:", p, e)
            continue
        if m:
            url = m.group(1)
            break
    if not url:
        print("Stukkenoverzicht: geen download gevonden (pagina gewijzigd?)")
        print("Gewijzigd: niets")
        return
    data = haal(url.replace(" ", "%20"))
    wb = openpyxl.load_workbook(io.BytesIO(data))
    ws = wb.active
    # versie staat in een tekstvak: 'Versie: 5 november 2026'
    versie = d["versie"]
    z = zipfile.ZipFile(io.BytesIO(data))
    tekst = " ".join(re.findall(r"<a:t>([^<]*)</a:t>", " ".join(z.read(n).decode("utf8", "replace") for n in z.namelist() if "drawing" in n and n.endswith(".xml"))))
    mv = re.search(r"Versie:\s*(\d{1,2})\s+([a-z]+)\s+(\d{4})", tekst)
    if mv and mv.group(2) in MAAND:
        versie = f"{mv.group(3)}-{MAAND[mv.group(2)]:02d}-{int(mv.group(1)):02d}"
    rijen = list(ws.iter_rows())
    kop = next((r for r in rijen if any(c.value == "Partij" for c in r)), None)
    if not kop:
        print("Stukkenoverzicht: kolom 'Partij' niet gevonden")
        print("Gewijzigd: niets")
        return
    k = {str(c.value).strip().lower(): i for i, c in enumerate(kop) if c.value}
    ip, ia = k["partij"], k["# stukken"]
    ipv = next(i for n, i in k.items() if n == "ockto")
    kolommen = [i for i, c in enumerate(kop) if c.value and i > max(ia, ipv) and str(c.value).strip().lower() != "iwize"]
    if len(kolommen) != len(docs):
        print(f"Stukkenoverzicht: {len(kolommen)} documentkolommen in plaats van {len(docs)}; niet bijgewerkt")
        print("Gewijzigd: niets")
        return
    oud = {g["partij"]: g for g in d["geldverstrekkers"]}
    nieuw = []
    for r in rijen[rijen.index(kop) + 1:]:
        naam = r[ip].value
        if not naam or r[ia].value is None or not isinstance(r[ia].value, (int, float)):
            continue
        naam = str(naam).strip()
        st = [docs[j] for j, i in enumerate(kolommen) if r[i].value == 1]
        o = oud.get(naam, {})
        # aantekeningen (grijs = bestaande klanten, oranje = eigen bijdrage pensioen): opvulkleur van de cel
        grijs, oranje = [], []
        for j, i in enumerate(kolommen):
            if r[i].value != 1 or not r[i].fill or r[i].fill.fill_type != "solid":
                continue
            kl = r[i].fill.fgColor
            if kl.type == "rgb" and str(kl.rgb).upper().endswith("FAB302"):
                oranje.append(docs[j])
            elif kl.type == "theme" and kl.tint and kl.tint < 0:
                grijs.append(docs[j])
        nieuw.append({"partij": naam, "procesversneller": r[ipv].value == 1, "stukken": st,
                      "bestaande_klanten": grijs, "eigen_bijdrage_pensioen": oranje, "aantal_bron": int(r[ia].value)})
    if len(nieuw) < 0.8 * len(oud):
        print(f"Stukkenoverzicht: maar {len(nieuw)} geldverstrekkers gelezen; niet bijgewerkt")
        print("Gewijzigd: niets")
        return
    wijz = []
    for g in nieuw:
        o = oud.get(g["partij"])
        if not o:
            wijz.append(f"{g['partij']} nieuw")
        elif (o["stukken"], o["procesversneller"], o["bestaande_klanten"], o["eigen_bijdrage_pensioen"]) != \
                (g["stukken"], g["procesversneller"], g["bestaande_klanten"], g["eigen_bijdrage_pensioen"]):
            erbij = [x for x in g["stukken"] if x not in o["stukken"]]
            eraf = [x for x in o["stukken"] if x not in g["stukken"]]
            wijz.append(f"{g['partij']}" + (f" +{', '.join(erbij)}" if erbij else "") + (f" -{', '.join(eraf)}" if eraf else ""))
    wijz += [f"{n} vervallen" for n in oud if n not in {g['partij'] for g in nieuw}]
    if not wijz and versie == d["versie"]:
        print(f"Stukkenoverzicht: ongewijzigd (versie {versie})")
        print("Gewijzigd: niets")
        return
    d.update({"versie": versie, "geldverstrekkers": nieuw})
    json.dump(d, open(F, "w", encoding="utf8"), ensure_ascii=False, indent=1)
    import pv_afbeelding
    pv_afbeelding.maak()
    print(f"Stukkenoverzicht: versie {versie}, {len(nieuw)} geldverstrekkers; " + ("; ".join(wijz) if wijz else "alleen nieuwe versiedatum"))
    print("Gewijzigd:", f"stukkenoverzicht Procesversneller ({versie})")


if __name__ == "__main__":
    main()
