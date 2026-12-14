#!/usr/bin/env python3
"""Testset voor de zoeker: vaste zoekvragen met het verwachte resultaat (tools/zoektest.json). Draait de echte zoeker
(zoeken/index.html met zoeken.js en zoekindex.js) in een browser en controleert of een verwacht adres in de top 3 staat.
Draai na elke wijziging aan de zoeker of de zoekindex, zodat verbeteringen niet ongemerkt iets anders breken.

Gebruik: python3 tools/zoektest.py            (lokale webserver wordt zelf gestart; vereist Node + Playwright)
"""
import json, os, socket, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS = json.load(open(os.path.join(ROOT, "tools", "zoektest.json"), encoding="utf8"))
JS = r"""
const {chromium}=require('playwright');(async()=>{const tests=JSON.parse(process.argv[1]);const poort=process.argv[2];
const b=await chromium.launch();const p=await b.newPage();await p.goto('http://localhost:'+poort+'/zoeken/index.html',{waitUntil:'networkidle'});
const uit=[];for(const t of tests){await p.evaluate(q=>{const i=document.querySelector('.search input');i.value=q;i.dispatchEvent(new Event('input'))},t.q);
await p.waitForTimeout(400);const top=await p.evaluate(()=>[...document.querySelectorAll('#sres article.ex h2 a')].slice(0,3).map(a=>[a.getAttribute('href'),a.textContent.trim()]));
uit.push({q:t.q,top});}
console.log(JSON.stringify(uit));await b.close()})()
"""


def main():
    s = socket.socket(); s.bind(("", 0)); poort = s.getsockname()[1]; s.close()
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(poort)], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(1)
        r = subprocess.run(["node", "-e", JS, json.dumps(TESTS), str(poort)], capture_output=True, text=True, cwd=ROOT, check=True)
        res = json.loads(r.stdout.strip().splitlines()[-1])
    finally:
        srv.terminate()
    goed = 0
    for t, u in zip(TESTS, res):
        hit = next((i + 1 for i, (h, titel) in enumerate(u["top"]) if any(v.lower() in (h or "").lower() for v in t["verwacht"])), None)
        goed += bool(hit)
        print(f'{"OK " if hit else "FOUT"} {t["q"]:<45} {("plek " + str(hit)) if hit else "→ " + " | ".join(x[1][:40] for x in u["top"])}')
    print(f"\n{goed} van {len(TESTS)} zoekvragen geven het verwachte resultaat in de top 3")
    sys.exit(0 if goed == len(TESTS) else 1)


if __name__ == "__main__":
    main()
