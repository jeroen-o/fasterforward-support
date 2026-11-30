#!/usr/bin/env python3
"""Levenslangrente.nl dagelijks controleren: leest de peildatum en de tabel 'Aanbieders met een levenslang vaste rente'
en werkt de pagina sites/levenslangrente-nl in tools/sites.json bij als er iets is veranderd (aanbieder erbij of eraf,
andere rente-opzet, leeftijd of maximum). Bij een onverwachte opmaak blijft de bestaande tekst staan.

Gebruik: python3 tools/llr_sync.py
"""
import html, json, os, re, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
F = os.path.join(ROOT, "tools", "sites.json")
URL = "https://levenslangrente.nl/"
SLUG = "levenslangrente-nl"
KOP = "Aanbieders met een levenslang vaste rente"
UA = {"User-Agent": "Mozilla/5.0 (supportsite eBlinqx)"}


def tekst(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def main():
    try:
        with urllib.request.urlopen(urllib.request.Request(URL, headers=UA), timeout=60) as r:
            s = r.read().decode("utf8", "replace")
    except Exception as e:  # noqa: BLE001
        print("Levenslangrente.nl niet bereikbaar:", e)
        print("Gewijzigd: niets")
        return
    m = re.search(r'data-m="peildatum">([^<]+)<', s)
    peil = m.group(1).strip() if m else ""
    i = s.find(KOP)
    tab = s[i:s.find("</table>", i)] if i >= 0 else ""
    rijen = []
    for tr in re.findall(r"<tr>(.*?)</tr>", tab, re.S):
        naam = re.search(r'class="srnaam">(.*?)</b>', tr)
        if not naam:
            continue
        prod = re.search(r"<small>(.*?)</small>", tr)
        cel = {k: tekst(v) for k, v in re.findall(r'<td data-l="([^"]+)">(.*?)</td>', tr, re.S)}
        rijen.append({"naam": tekst(naam.group(1)), "product": tekst(prod.group(1)) if prod else "",
                      "rente": cel.get("Rente", ""), "vanaf": cel.get("Vanaf", ""), "max": cel.get("Maximaal", "")})
    if not peil or len(rijen) < 2:
        print(f"Levenslangrente.nl: tabel of peildatum niet gevonden ({len(rijen)} rijen); niet bijgewerkt")
        print("Gewijzigd: niets")
        return
    items = [f'{r["naam"]}{" " + r["product"] if r["product"] else ""}: rente {r["rente"].lower()}, vanaf {"de " if r["vanaf"].startswith("AOW") else ""}{r["vanaf"]}, '
             f'maximaal {r["max"]}.' for r in rijen]
    d = json.load(open(F, encoding="utf8"))
    st = next((x for x in d if x["slug"] == SLUG), None)
    if not st:
        print("Levenslangrente.nl: pagina niet gevonden in sites.json")
        print("Gewijzigd: niets")
        return
    nieuw = [f"{KOP} (stand {peil})", items]
    idx = next((n for n, (k, _) in enumerate(st["secties"]) if k.startswith(KOP)), None)
    oud = st["secties"][idx] if idx is not None else None
    if oud == nieuw:
        print(f"Levenslangrente.nl: ongewijzigd (peildatum {peil}, {len(rijen)} aanbieders)")
        print("Gewijzigd: niets")
        return
    if idx is None:
        st["secties"].insert(1, nieuw)
    else:
        st["secties"][idx] = nieuw
    json.dump(d, open(F, "w", encoding="utf8"), ensure_ascii=False, indent=1)
    open(F, "a", encoding="utf8").write("\n")
    weg = [x for x in (oud[1] if oud else []) if x not in items]
    erbij = [x for x in items if x not in (oud[1] if oud else [])]
    print(f"Levenslangrente.nl: peildatum {peil}, {len(rijen)} aanbieders; {len(erbij)} regels nieuw of gewijzigd, {len(weg)} vervallen")
    for x in erbij:
        print("  +", x)
    for x in weg:
        print("  -", x)
    print("Gewijzigd:", f"Levenslangrente.nl ({peil})")


if __name__ == "__main__":
    main()
