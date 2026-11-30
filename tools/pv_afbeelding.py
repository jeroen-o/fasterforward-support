#!/usr/bin/env python3
"""Maakt bronnen/procesversneller/stukken-overzicht.webp en .jpg (1200x630): staafdiagram van het aantal stukken dat per
geldverstrekker vervalt met brondata via de Procesversneller. Afbeelding op de pagina en deelplaatje (og:image).
Alleen Pillow nodig (draait ook in de dagelijkse GitHub-workflow); wordt aangeroepen door tools/pv_stukken_sync.py.

Gebruik: python3 tools/pv_afbeelding.py
"""
import json, os
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAAND = ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september", "oktober", "november", "december"]


def font(grootte, vet=False):
    for f in (("DejaVuSans-Bold.ttf" if vet else "DejaVuSans.ttf"),
              "/usr/share/fonts/truetype/dejavu/" + ("DejaVuSans-Bold.ttf" if vet else "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(f, grootte)
        except OSError:
            pass
    return ImageFont.load_default(size=grootte)


def maak():
    d = json.load(open(os.path.join(ROOT, "bronnen", "procesversneller-stukken.json"), encoding="utf8"))
    gv = sorted(d["geldverstrekkers"], key=lambda g: (-len(g["stukken"]) if g["procesversneller"] else 1, g["partij"].lower()))
    mx = max(len(g["stukken"]) for g in gv)
    j, m, dg = d["versie"].split("-")
    versie = f"{int(dg)} {MAAND[int(m) - 1]} {j}"
    W, H = 1200, 630
    im = Image.new("RGB", (W, H), "white")
    dr = ImageDraw.Draw(im)
    geel, zwart, grijs = (255, 205, 0), (17, 17, 17), (150, 150, 150)
    dr.rectangle((0, 0, W, 135), fill=(0, 0, 0))
    f1, f2, f3 = font(30, True), font(16), font(14)
    dr.text((40, 22), "Procesversneller: ", font=f1, fill="white")
    x = 40 + dr.textlength("Procesversneller: ", font=f1)
    dr.text((x, 22), "stukken die vervallen", font=f1, fill=geel)
    dr.text((40, 58), "per geldverstrekker", font=f1, fill="white")
    dr.text((40, 100), "Aantal documenten dat je klant niet meer zelf aanlevert dankzij brondata", font=f2, fill=(221, 221, 221))
    for i, t in enumerate((f"Stand {versie}", f"{len(gv)} geldverstrekkers")):
        dr.text((W - 40 - dr.textlength(t, font=f3), 88 + i * 18), t, font=f3, fill=(187, 187, 187))
    fl, fv = font(15, True), font(15, True)
    half = (len(gv) + 1) // 2
    for i, g in enumerate(gv):
        kol, rij = divmod(i, half)
        x0, y = 40 + kol * 584, 155 + rij * 28
        n = len(g["stukken"])
        dr.text((x0, y), g["partij"], font=fl, fill=zwart if g["procesversneller"] else grijs)
        if g["procesversneller"]:
            b = int(300 * n / mx)
            dr.rectangle((x0 + 170, y + 3, x0 + 170 + b, y + 18), fill=geel)
            dr.text((x0 + 178 + b, y), str(n), font=fv, fill=zwart)
        else:
            dr.text((x0 + 178, y), "–", font=fv, fill=grijs)
    voet = "– = (nog) geen brondata via de Procesversneller · Aan dit overzicht kunnen geen rechten worden ontleend"
    dr.text((40, 600), voet, font=f3, fill=(85, 85, 85))
    t = "support-eblinqx-connect.nl"
    dr.text((W - 40 - dr.textlength(t, font=f3), 600), t, font=f3, fill=(85, 85, 85))
    uit = os.path.join(ROOT, "bronnen", "procesversneller", "stukken-overzicht")
    os.makedirs(os.path.dirname(uit), exist_ok=True)
    im.save(uit + ".webp", quality=88)
    im.save(uit + ".jpg", quality=88)
    return uit + ".webp"


if __name__ == "__main__":
    print("gemaakt:", maak())
