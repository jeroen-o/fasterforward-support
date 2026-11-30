#!/usr/bin/env python3
"""Maakt bronnen/procesversneller/stukken-overzicht.webp (1200x630): staafdiagram van het aantal stukken dat per
geldverstrekker vervalt met brondata via de Procesversneller. Afbeelding op de pagina en deelplaatje (og:image).
Opnieuw draaien als bronnen/procesversneller-stukken.json verandert (lokaal, met Playwright).

Gebruik: python3 tools/pv_afbeelding.py
"""
import html, json, os, subprocess, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
d = json.load(open(os.path.join(ROOT, "bronnen", "procesversneller-stukken.json"), encoding="utf8"))
gv = sorted(d["geldverstrekkers"], key=lambda g: (-len(g["stukken"]) if g["procesversneller"] else 1, g["partij"].lower()))
mx = max(len(g["stukken"]) for g in gv)
maand = ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september", "oktober", "november", "december"]
j, m, dg = d["versie"].split("-")
versie = f"{int(dg)} {maand[int(m) - 1]} {j}"
rij = "".join(
    f'<div class="r{"" if g["procesversneller"] else " n"}"><span class="l">{html.escape(g["partij"])}</span>'
    f'<span class="b" style="width:{(len(g["stukken"]) / mx * 100) if g["procesversneller"] else 0:.1f}%"></span>'
    f'<span class="v">{len(g["stukken"]) if g["procesversneller"] else "–"}</span></div>' for g in gv)
doc = f"""<!doctype html><html><head><meta charset="utf-8"><style>
*{{box-sizing:border-box}}body{{margin:0;width:1200px;height:630px;background:#fff;font-family:'Open Sans',Arial,sans-serif;color:#111}}
.top{{background:#000;color:#fff;padding:22px 40px 18px;display:flex;justify-content:space-between;align-items:flex-end}}
.top h1{{margin:0;font-size:31px;line-height:1.15}}.top h1 b{{color:#FFCD00}}.top p{{margin:6px 0 0;font-size:16px;color:#ddd}}
.top .s{{text-align:right;font-size:14px;color:#bbb}}
.g{{columns:2;column-gap:48px;padding:18px 40px 0}}
.r{{display:flex;align-items:center;height:28px;break-inside:avoid;font-size:15px}}
.l{{width:170px;flex:none;font-weight:600}}.b{{height:16px;background:#FFCD00;border-radius:2px;flex:none;max-width:290px}}
.r .b{{max-width:none}}.bar{{width:310px}}.v{{margin-left:8px;font-weight:700}}.n{{color:#999}}
.f{{position:absolute;left:40px;right:40px;bottom:14px;font-size:13px;color:#555;display:flex;justify-content:space-between}}
</style></head><body>
<div class="top"><div><h1>Procesversneller: <b>stukken die vervallen</b><br>per geldverstrekker</h1>
<p>Aantal documenten dat je klant niet meer zelf aanlevert dankzij brondata</p></div>
<div class="s">Stand {versie}<br>{len(gv)} geldverstrekkers</div></div>
<div class="g">{"".join(r.replace('style="width:', 'style="width:calc(300px*').replace('%"', '/100)"') for r in [rij])}</div>
<div class="f"><span>– = (nog) geen brondata via de Procesversneller · Aan dit overzicht kunnen geen rechten worden ontleend</span><span>support-eblinqx-connect.nl</span></div>
</body></html>"""
with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf8") as fh:
    fh.write(doc)
png = os.path.join(tempfile.gettempdir(), "pv-stukken.png")
js = (f"const {{chromium}}=require('playwright');(async()=>{{const b=await chromium.launch();const p=await b.newPage({{viewport:{{width:1200,height:630}}}});"
      f"await p.goto('file://{fh.name}');await p.screenshot({{path:'{png}'}});await b.close()}})()")
subprocess.run(["node", "-e", js], check=True)
from PIL import Image
uit = os.path.join(ROOT, "bronnen", "procesversneller", "stukken-overzicht.webp")
Image.open(png).convert("RGB").save(uit, quality=88)
Image.open(png).convert("RGB").save(uit[:-5] + ".jpg", quality=88)
print("gemaakt:", uit)
