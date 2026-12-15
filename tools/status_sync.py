#!/usr/bin/env python3
"""Status van de Blinqx-software voor de pagina status/ (Storingen en status), drie keer per dag via
.github/workflows/releasenotes.yml.

1. De live monitoren van de statuspagina van Finly (status.finly.nl, Oh Dear: Finly, schermdelen.nl,
   persoonlijkeomgeving.nl en UwKluis).
2. Een eigen bereikbaarheidscheck van openbare adressen van Blinqx (zie ADRESSEN): bereikbaar = de server antwoordt
   (ook een inlogscherm of 401/403 telt als bereikbaar); niet bereikbaar = geen antwoord of een serverfout (5xx).
   Dit zegt niets over storingen binnen de software zelf; die staan in de storingsmeldingen uit de helpcenters.

Resultaat: bronnen/status.json. De storingsmeldingen zelf komen uit de helpcenters (tools/intercom_sync.py).

Gebruik: python3 tools/status_sync.py
"""
import json, os, ssl, urllib.error, urllib.request
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UIT = os.path.join(ROOT, "bronnen", "status.json")
UA = {"User-Agent": "Mozilla/5.0 (supportsite eBlinqx; statuscontrole)"}
FINLY = "https://status.finly.nl/json"
ADRESSEN = [  # (product, onderdeel, adres)
    ("Adviesbox", "Adviesbox Online (portaal)", "https://portaal.adviesbox.nl/"),
    ("FinConnect", "FinConnect", "https://app.finconnect.nl/"),
    ("FinRust", "FinRust", "https://finrust.nl/"),
    ("Blinqx", "Website verzekeringhypotheek.blinqx.tech", "https://verzekeringhypotheek.blinqx.tech/"),
    ("Blinqx", "E-learning", "https://elearning.vh.eblinqx.tech/"),
    ("Helpcenters", "Helpcenter eBlinqx Hypotheekadvies", "https://support-fastlane.vh.blinqx.tech/nl/"),
    ("Helpcenters", "Helpcenter Adviesbox", "https://support-adviesbox.vh.blinqx.tech/nl/"),
    ("Helpcenters", "Helpcenter Adviesbox Online", "https://support-adviesbox-online.vh.blinqx.tech/nl/"),
    ("Helpcenters", "Helpcenter FinRust", "https://support-finrust.vh.blinqx.tech/nl/"),
    ("Helpcenters", "Helpcenter FinConnect", "https://support-finconnect.vh.blinqx.tech/nl/"),
    ("Helpcenters", "Helpcenter Finly", "https://support-finly.vh.blinqx.tech/nl/"),
    ("Helpcenters", "Helpcenter eBlinqx Connect", "https://intercom-help.eu/eblinqx/nl/"),
]
FINLY_NAMEN = {"finly": "Finly", "uwkluis": "UwKluis / Online klantportaal"}


def bereikbaar(url):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
            return r.status < 500
    except urllib.error.HTTPError as e:
        return e.code < 500
    except Exception:  # noqa: BLE001
        return False


def main():
    oud = json.load(open(UIT, encoding="utf8")) if os.path.exists(UIT) else {}
    monitors = []
    try:
        with urllib.request.urlopen(urllib.request.Request(FINLY, headers=UA), timeout=30) as r:
            d = json.loads(r.read().decode("utf8"))
        for groep, lijst in (d.get("monitors") or {}).items():
            for m in lijst:
                monitors.append({"product": FINLY_NAMEN.get(groep, groep.capitalize()), "onderdeel": m.get("label", ""),
                                 "url": m.get("url", ""), "status": "up" if m.get("status") == "up" else "down", "bron": "status.finly.nl"})
        finly_samen = d.get("summarizedStatus", "")
    except Exception as e:  # noqa: BLE001
        print("Statuspagina Finly niet bereikbaar:", e)
        finly_samen = ""
    for product, onderdeel, url in ADRESSEN:
        monitors.append({"product": product, "onderdeel": onderdeel, "url": url,
                         "status": "up" if bereikbaar(url) or bereikbaar(url) else "down", "bron": "eigen controle"})
    nu = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    data = {"gecontroleerd": nu, "finly": finly_samen, "monitors": monitors}
    json.dump(data, open(UIT, "w", encoding="utf8"), ensure_ascii=False, indent=1)
    neer = [m["onderdeel"] for m in monitors if m["status"] != "up"]
    oud_neer = {m["onderdeel"] for m in oud.get("monitors", []) if m.get("status") != "up"}
    print(f"Status: {len(monitors)} onderdelen gecontroleerd, {len(neer)} niet bereikbaar" + (": " + ", ".join(neer) if neer else ""))
    veranderd = set(neer) != oud_neer
    print("Gewijzigd:", ("status " + (", ".join(neer) + " niet bereikbaar" if neer else "alles weer bereikbaar")) if veranderd else "niets")


if __name__ == "__main__":
    main()
