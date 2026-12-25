#!/usr/bin/env python3
"""Měsíční hledanost modelů v Česku z Plánovače klíčových slov (Google Ads API, zdarma).

Zapíše _automat/hledanost.json, podle kterého recenze.py dává přednost hledaným modelům.
Spouští se ručně, stačí jednou za měsíc. Přihlášení čte z proměnných prostředí GOOGLE_ADS_*
(DEVELOPER_TOKEN, CLIENT_ID, CLIENT_SECRET, REFRESH_TOKEN, CUSTOMER_ID, LOGIN_CUSTOMER_ID).
"""
import os
import re
import sys
import time

import requests

import automat_lib as lib

API = "https://googleads.googleapis.com/v25/customers/{}:generateKeywordHistoricalMetrics"
CESKO, CESTINA = "geoTargetConstants/2203", "languageConstants/1021"
DAVKA = 400
STAVY = ("vhodny", "malo_zdroju", "chybi_obrazek")


def prihlaseni() -> dict:
    env = {k: os.environ.get(f"GOOGLE_ADS_{k}", "") for k in
           ("DEVELOPER_TOKEN", "CLIENT_ID", "CLIENT_SECRET", "REFRESH_TOKEN", "CUSTOMER_ID", "LOGIN_CUSTOMER_ID")}
    chybi = [k for k, v in env.items() if not v and k != "LOGIN_CUSTOMER_ID"]
    if chybi:
        sys.exit("Chybí proměnné prostředí: " + ", ".join(f"GOOGLE_ADS_{k}" for k in chybi))
    r = requests.post("https://oauth2.googleapis.com/token", timeout=30, data={
        "client_id": env["CLIENT_ID"], "client_secret": env["CLIENT_SECRET"],
        "refresh_token": env["REFRESH_TOKEN"], "grant_type": "refresh_token"})
    r.raise_for_status()
    hlavicky = {"Authorization": "Bearer " + r.json()["access_token"], "developer-token": env["DEVELOPER_TOKEN"]}
    if env["LOGIN_CUSTOMER_ID"]:
        hlavicky["login-customer-id"] = env["LOGIN_CUSTOMER_ID"].replace("-", "")
    return {"url": API.format(env["CUSTOMER_ID"].replace("-", "")), "headers": hlavicky}


def precti(vysledky: list[dict]) -> dict[str, int]:
    """Hledanost podle dotazu. Google slučuje podobné dotazy, hodnota platí i pro jejich varianty."""
    out = {}
    for x in vysledky:
        kolik = int((x.get("keywordMetrics") or {}).get("avgMonthlySearches") or 0)
        for dotaz in [x.get("text", "")] + list(x.get("closeVariants") or []):
            out[lib.dotaz_modelu(dotaz)] = kolik
    return out


def main() -> None:
    fronta = lib.load_json(lib.QUEUE_PATH, {"items": []})["items"]
    dotazy = sorted({lib.dotaz_modelu(c["model"]) for c in fronta if c.get("status") in STAVY and c.get("model")})
    dotazy = [d for d in dotazy if d and len(d) <= 80 and len(d.split()) <= 10]
    api, nalezeno = prihlaseni(), {}
    for i in range(0, len(dotazy), DAVKA):
        if i:
            time.sleep(1.5)  # limit API: jeden dotaz za sekundu
        r = requests.post(api["url"], headers=api["headers"], timeout=60, json={
            "keywords": dotazy[i:i + DAVKA], "language": CESTINA, "geoTargetConstants": [CESKO],
            "keywordPlanNetwork": "GOOGLE_SEARCH"})
        if r.status_code != 200:
            sys.exit(f"Google Ads API: {r.status_code} {re.sub(r'[0-9]{6,}', '#', r.text[:300])}")
        nalezeno.update(precti(r.json().get("results", [])))
    # Co Google nevrátil, to neměříme jako nulu: recenze.py řadí nezměřené modely doprostřed.
    modely = {d: nalezeno[d] for d in dotazy if d in nalezeno}
    lib.save_json(lib.DEMAND_PATH, {"aktualizovano": lib.now_iso(), "modely": modely})
    print(f"✅ {len(modely)} z {len(dotazy)} modelů, z toho {sum(v >= lib.DEMAND_HIGH for v in modely.values())} "
          f"s hledaností aspoň {lib.DEMAND_HIGH} měsíčně")


if __name__ == "__main__":
    main()
