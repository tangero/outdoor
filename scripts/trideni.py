#!/usr/bin/env python3
"""
Třídění kandidátů z _automat/kandidati.json (model Haiku).

Pro každého nového kandidáta rozhodne, jestli jde o konkrétní produkt do některé
z rubrik webu, sjednotí název modelu (bez barvy a pohlaví) a označí duplicity
proti už napsaným recenzím i proti jiným kandidátům.

Stavy kandidáta: novy → vhodny | zamitnuty | duplicitni | (recenze.py) napsano, malo_zdroju

Použití:
    python scripts/trideni.py [--limit 200] [--dry-run] [--verbose]
"""

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import automat_lib as lib  # noqa: E402
from automat_lib import log  # noqa: E402

BATCH_SIZE = 25

SYSTEM = """Třídíš kandidáty na recenze pro český web o outdoorovém vybavení.
Web má rubriky:
- batohy: turistické, trekové, běžecké a horolezecké batohy (ne tašky přes rameno, ledvinky, cestovní kufry, obaly).
- boty: turistické, trekové, trailové běžecké a horské boty a sandály do terénu (ne městské tenisky, lyžařské a skialpové boty, lezečky).
- karimatky: nafukovací, samonafukovací a pěnové karimatky (ne polštáře, deky).
- stany: turistické, trekové, ultralehké a expediční stany a přístřešky pro jednu a více osob (ne podlážky,
  předsíně, tyče, kolíky, náhradní díly, plachty k autu, párty a rodinné kempové stany, výprodeje „past season“).
- spacaky: spací pytle a quilty na turistiku, trek a expedice pro dospělé, péřové i syntetické (ne vložky do
  spacáků, bivakovací pytle, polštáře, hamaky a jejich podložky, dětské spacáky, obaly, výprodeje „past season“).
- powerbanky: přenosné powerbanky do přírody, i solární a odolné, zhruba do 30 000 mAh (ne samostatné baterie a články,
  nabíječky, samotné solární panely, svítilny a lucerny s funkcí powerbanky, elektrické stanice, startovací zdroje,
  pouzdra, sady s panelem nebo kabelem, použité a rozbalené zboží). Stolní a čistě kancelářské modely priorita max. 2.

Pro každého kandidáta urči:
- relevantni: true jen pokud jde o jeden konkrétní produkt, který patří do některé rubriky.
  False pro homepage, kategorie, tiskové zprávy, články, výsledky firmy, oblečení, doplňky,
  lezecké vybavení, lyžařské boty a vše mimo rubriky.
- rubrika: batohy | boty | karimatky | stany | spacaky | powerbanky | zadna.
- model: jednotný název produktu ve tvaru „Značka Model“ bez barvy, velikosti a pohlaví
  (např. „Scarpa Ribelle Run 2 GTX“, „Osprey Exos 58“). Dámské a pánské verze téhož modelu
  mají stejný model. Druh zboží a náplň do názvu nepatří („SPACÁK VIKING 900“ → „Warmpeace Viking 900“),
  číslo řady ano. U powerbank vynech i kapacitu a výkon, pokud nejsou součástí jména řady („Nitecore Carbo 20 20,000mAh
  65W Power Bank“ → „Nitecore Carbo 20“, „Gravity 10'000 mAh“ → „Sunslice Gravity 10000“). Když produkt nemá jasný název, nech prázdné a relevantni=false.
- priorita 1–5: 5 = nový nebo významný model, o který budou mít čtenáři zájem,
  1 = okrajový produkt. Městské a lifestyle produkty max. 2.
- uz_recenzovano: true, pokud jde o stejný produkt jako některý z už recenzovaných modelů
  (i pod mírně jiným názvem, např. „WP“ × „Waterproof“, jiná velikost téže řady batohu nebo stanu).
  Spacáky s jiným číslem (Viking 300 × Viking 900) jsou různé modely s jinou teplotou, ne duplicity.
  Powerbanky s jinou kapacitou nebo generací (NB10000 × NB20000, Gen 3 × Gen 4) jsou také různé modely.
- duvod: krátce česky, proč.
"""

SCHEMA = {
    "type": "object",
    "properties": {
        "kandidati": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "relevantni": {"type": "boolean"},
                    "rubrika": {"type": "string", "enum": ["batohy", "boty", "karimatky", "stany", "spacaky", "powerbanky", "zadna"]},
                    "model": {"type": "string"},
                    "priorita": {"type": "integer"},
                    "uz_recenzovano": {"type": "boolean"},
                    "duvod": {"type": "string"},
                },
                "required": ["id", "relevantni", "rubrika", "model", "priorita", "uz_recenzovano", "duvod"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["kandidati"],
    "additionalProperties": False,
}


def znovu_stany(c: dict) -> bool:
    """Stan zamítnutý dřív, než web měl rubriku stany: roztřídit znovu (jednou)."""
    return (c.get("status") == "zamitnuty" and not c.get("stany_trideno")
            and c.get("strategy") != "drafts-import"
            and bool(c.get("category_hint") == "stany" or re.search(
                r"\b(?:tent|shelter|tarp|bivy)s?\b",
                f"{c.get('title', '')} {(c.get('data') or {}).get('product_type', '')}", re.I)))


def znovu_spacaky(c: dict) -> bool:
    """Spacák zamítnutý dřív, než web měl rubriku spacáky: roztřídit znovu (jednou)."""
    return (c.get("status") == "zamitnuty" and not c.get("spacaky_trideno")
            and c.get("strategy") != "drafts-import"
            and bool(re.search(r"\b(?:sleeping bag|quilt)s?\b(?!\s+liner)|\bspacák|\bspací pyt",
                               f"{c.get('title', '')} {(c.get('data') or {}).get('product_type', '')}", re.I)))


def norm(model: str) -> str:
    return lib.model_key(model)


def describe(c: dict) -> str:
    data = c.get("data") or {}
    parts = [f"id: {c['id']}", f"značka: {c['brand']}", f"název: {c['title']}", f"url: {c['url']}"]
    if data.get("product_type"):
        parts.append(f"typ: {data['product_type']}")
    if data.get("tags"):
        parts.append("tagy: " + ", ".join(data["tags"][:12]))
    if c.get("snippet"):
        parts.append("popis: " + c["snippet"][:400].replace("\n", " "))
    return "\n".join(parts)


def main():
    parser = argparse.ArgumentParser(description="Třídění kandidátů na recenze")
    parser.add_argument("--limit", type=int, default=200, help="Max. kandidátů na jeden běh")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    lib.VERBOSE = args.verbose

    queue = lib.load_json(lib.QUEUE_PATH, {"version": 1, "items": []})
    pending = [c for c in queue["items"] if c.get("status") == "novy" or znovu_stany(c) or znovu_spacaky(c)]
    # Čerstvé nálezy monitoru před převzatými starými drafty.
    pending.sort(key=lambda c: c.get("strategy") == "drafts-import")
    pending = pending[: args.limit]
    log(f"🧹 Ke třídění: {len(pending)} kandidátů.")
    if not pending:
        return

    reviews = [r for r in lib.load_reviews() if r["fm"].get("model")]
    existing = {norm(str(r["fm"]["model"])): r["path"] for r in reviews}
    reviewed_list = "Už recenzované modely na webu:\n" + "\n".join(sorted({str(r["fm"]["model"]) for r in reviews}))
    claimed = {norm(c["model"]) for c in queue["items"]
               if c.get("model") and c.get("status") in ("vhodny", "napsano")}
    by_id = {c["id"]: c for c in pending}

    for i in range(0, len(pending), BATCH_SIZE):
        batch = pending[i:i + BATCH_SIZE]
        user = reviewed_list + "\n\nRoztřiď tyto kandidáty:\n\n" + "\n\n".join(describe(c) for c in batch)
        try:
            result = lib.claude_json(lib.MODEL_TRIAGE, SYSTEM, user, SCHEMA, "trideni", effort="low")
        except lib.BudgetExceeded as e:
            log(f"⛔ {e}")
            break
        for r in result.get("kandidati", []):
            c = by_id.get(r["id"])
            if not c:
                continue
            model = r["model"].strip()
            c.update({"model": model, "rubrika": r["rubrika"], "priorita": r["priorita"],
                      "duvod": r["duvod"], "trideno_at": lib.now_iso(), "stany_trideno": True, "spacaky_trideno": True})
            key = norm(model)
            if not r["relevantni"] or r["rubrika"] == "zadna" or not model:
                c["status"] = "zamitnuty"
            elif key in existing or r["uz_recenzovano"]:
                c["status"] = "duplicitni"
                c["duplicita"] = existing.get(key, "podle třídění")
            elif key in claimed:
                c["status"] = "duplicitni"
            else:
                c["status"] = "vhodny"
                claimed.add(key)
            log(f"   {c['status']:<10} {model or c['title'][:50]} ({r['rubrika']}, p{r['priorita']})",
                verbose_only=True)

    from collections import Counter
    log("📊 " + ", ".join(f"{k}: {v}" for k, v in Counter(c.get("status") for c in pending).items()))
    if not args.dry_run:
        lib.save_json(lib.QUEUE_PATH, queue)


if __name__ == "__main__":
    main()
