#!/usr/bin/env python3
"""Co lidé v Česku hledají: návrhy dotazů podle rubrik z Plánovače klíčových slov (Google Ads API, zdarma).

Zapíše _automat/hledane_modely.json: u každé rubriky dotazy, které vypadají jako konkrétní model
(obsahují číslo a nejsou jen rozměr nebo teplota), a jejich měsíční hledanost. Na rozdíl od hledanost.py,
který měří modely z fronty, ukazuje i modely, které ve frontě chybí.
Spouští se ručně, stačí jednou za měsíc. Přihlášení je stejné jako u hledanost.py.
"""
import argparse
import re
import sys
import time

import requests

import automat_lib as lib
import hledanost

VYSTUP = "_automat/hledane_modely.json"
# Google bere nejvýš 20 výchozích slov na dotaz.
TEMATA = {
    "batohy": ["osprey batoh", "deuter batoh", "gregory batoh", "turistický batoh"],
    "boty": ["salomon boty", "lowa boty", "merrell boty", "trekové boty"],
    "karimatky": ["karimatka", "therm-a-rest", "naturehike karimatka", "samonafukovací karimatka"],
    "stany": ["stan pro 2 osoby", "msr stan", "naturehike stan", "husky stan"],
    "spacaky": ["spacák", "péřový spacák", "warmpeace spacák", "sir joseph spacák", "husky spacák",
                "pinguin spacák", "yate spacák"],
    "powerbanky": ["powerbanka", "outdoor powerbanka", "solární powerbanka", "nitecore powerbanka", "viking powerbanka"],
}
# Čísla s jednotkou, rozměr nebo teplota popisují vlastnost, ne model („batoh 40 l“, „spacák do -10“).
VLASTNOST_RE = re.compile(r"\b(?:osob\w*|litr\w*|l|cm|kg|g|mm|denn\w*|stup\w*|let|rok\w*|kč|sekund\w*|ložnic\w*)\b|"
                          r"\d+\s?(?:l|cm|mm|kg)\b|\d+\s?x\s?\d+|°|(?:^|\s)-\s?\d+|\bm[ií]nus\b|"
                          r"\b(?:do|od|pro|se)\s\d+|\b4camping\b|\d\s?mah\b|power\s?bank\w*.*\b\d+\s?000\b|\b\d+\s?000\b.*power\s?bank", re.I)
DRUH_RE = re.compile(r"\b(?:batoh\w*|bot[ay]|karimatk\w*|stan\w*|spac[aá]k\w*|spac[ií]|pytel|pytle|power\s?bank\w*|"
                     r"p[aá]nsk\w*|d[aá]msk\w*)\b", re.I)


def je_model(dotaz: str) -> bool:
    return bool(re.search(r"\d", dotaz)) and len(dotaz.split()) >= 2 and not VLASTNOST_RE.search(dotaz)


def klic(dotaz: str) -> str:
    """Stejný model bez ohledu na pořadí slov a druh zboží („spacák viking 600“ = „viking 600“)."""
    return " ".join(sorted(DRUH_RE.sub(" ", dotaz).split()))


def vyber(vysledky: list[dict], minimum: int) -> dict[str, int]:
    """Dotazy na modely s hledaností aspoň `minimum`, od nejhledanějšího."""
    nalezeno = {}
    for x in vysledky:
        kolik = int((x.get("keywordIdeaMetrics") or {}).get("avgMonthlySearches") or 0)
        if kolik >= minimum and je_model(x.get("text", "")):
            nalezeno[lib.dotaz_modelu(x["text"])] = kolik
    # Varianty téhož dotazu Google hlásí zvlášť se stejným číslem; nechat jen první, nesčítat.
    out, videno = {}, set()
    for dotaz, kolik in sorted(nalezeno.items(), key=lambda p: (-p[1], p[0])):
        if klic(dotaz) not in videno:
            videno.add(klic(dotaz))
            out[dotaz] = kolik
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rubrika", choices=sorted(TEMATA), help="Jen jedna rubrika")
    parser.add_argument("--minimum", type=int, default=lib.DEMAND_LOW, help="Nejnižší měsíční hledanost")
    parser.add_argument("--dry-run", action="store_true", help="Jen vypsat, nic neuložit")
    args = parser.parse_args()

    api = hledanost.prihlaseni()
    url = api["url"].rsplit(":", 1)[0] + ":generateKeywordIdeas"
    data = lib.load_json(VYSTUP, {"rubriky": {}})
    for i, rubrika in enumerate([args.rubrika] if args.rubrika else TEMATA):
        if i:
            time.sleep(1.5)  # limit API: jeden dotaz za sekundu
        r = requests.post(url, headers=api["headers"], timeout=60, json={
            "keywordSeed": {"keywords": TEMATA[rubrika]}, "language": hledanost.CESTINA,
            "geoTargetConstants": [hledanost.CESKO], "keywordPlanNetwork": "GOOGLE_SEARCH", "pageSize": 1000})
        if r.status_code != 200:
            sys.exit(f"Google Ads API: {r.status_code} {re.sub(r'[0-9]{6,}', '#', r.text[:300])}")
        modely = vyber(r.json().get("results", []), args.minimum)
        data["rubriky"][rubrika] = {"aktualizovano": lib.now_iso(), "dotazy": modely}
        print(f"✅ {rubrika}: {len(modely)} dotazů na modely, nejvíc: "
              + "; ".join(f"{d} {k}" for d, k in list(modely.items())[:15]))
    if not args.dry_run:
        lib.save_json(VYSTUP, data)


if __name__ == "__main__":
    main()
