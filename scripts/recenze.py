#!/usr/bin/env python3
"""
Automatické psaní recenzí z kandidátů ve stavu `vhodny` (_automat/kandidati.json).

Postup pro každý produkt:
  1. rešerše – stránka výrobce + nezávislé testy a srovnání (TinyFish Search/Fetch, záložně Exa),
  2. text recenze s redakčním verdiktem (Sonnet) a strukturovanými parametry,
  3. kontrola faktů a redakční kvality (Haiku), při závažném problému až tři opravy,
  4. zápis do _posts/<rubrika>/ a do _data/products.yml (automatické prolinkování).

Bez aspoň dvou nezávislých zdrojů se recenze nepíše (stav `malo_zdroju`, nový pokus za 14 dní).

Použití:
    python scripts/recenze.py --pocet 2 [--id <kandidat>] [--dry-run] [--verbose]
"""

import argparse
import html
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import automat_lib as lib  # noqa: E402
from automat_lib import log  # noqa: E402

try:
    from slugify import slugify
except ImportError:
    def slugify(text: str) -> str:
        text = text.lower()
        text = re.sub(r"[^\w\s-]", "", text)
        return re.sub(r"[-\s]+", "-", text).strip("-")

MIN_SOURCES = 2
FIX_ROUNDS = 3
MAX_SOURCES = 6
SOURCE_CHARS = 12000
RETRY_AFTER_DAYS = 14
BRAND_PAUSE_DAYS = 14
EST_COST_PER_REVIEW = 0.30  # USD, horní odhad: psaní ~0,15 + až 3 opravy z cache po ~0,03 + kontroly
MAX_FREE_FAILURES = 15  # kandidáti bez obrázku nebo zdrojů nic nestojí, do pokusů se nepočítají

SKIP_DOMAINS = ("youtube.com", "youtu.be", "facebook.com", "instagram.com", "pinterest.",
                "tiktok.com", "x.com", "twitter.com", "amazon.", "ebay.", "aliexpress.")

IMG_IN_TEXT = "w_auto,h_450,c_fill,g_auto,f_auto,q_auto"

PARAMS_BY_RUBRIKA = {
    "batohy": ["vaha", "objem", "material", "sex"],
    "boty": ["vaha", "tvar", "pohlavi", "material", "urceni"],
    "karimatky": ["vaha", "R-faktor", "tloustka", "typ"],
    "stany": ["vaha", "vaha_min", "osoby", "konstrukce", "vodni_sloupec", "material"],
    "spacaky": ["vaha", "komfort", "limit", "napln", "cuin", "vaha_naplne", "delka"],
    "powerbanky": ["vaha", "kapacita", "energie", "vykon", "porty", "kryti"],
}
REQUIRED_BY_RUBRIKA = {
    "batohy": ["objem"],
    "boty": ["tvar"],
    "karimatky": ["R-faktor", "typ"],
    "stany": ["osoby", "konstrukce"],
    "spacaky": ["napln"],
    "powerbanky": ["kapacita"],
}

SYSTEM_WRITER = """Jsi redaktor českého webu Vybavení do přírody (vybavenidoprirody.com) a píšeš recenze
outdoorového vybavení. Recenze je rešeršní: fakta vycházejí výhradně z podkladů, které dostaneš
(stránka výrobce a nezávislé testy), a ze srovnání s produkty, které web už recenzoval.
Tvým úkolem není neutrálně opsat parametry, ale pomoci čtenáři rozhodnout se.

Pravidla:
- Každé číslo a každé tvrzení o produktu musí mít oporu v podkladech. Co v podkladech není,
  nepiš; raději parametr vynech (null) nebo napiš, že ho výrobce neuvádí.
- Nepiš vymyšlené osobní zážitky („nosil jsem“, „na našem testu“). Zkušenosti testerů
  z podkladů můžeš převyprávět („testeři oceňují…“, „v dlouhodobém testu se ukázalo…“).
- Redakční názor není osobní zkušenost. Doložené vlastnosti vyhodnoť jako svůj názor
  („Za nás…“, „Podle nás…“, „My bychom zvolili…“) a vždy ukaž, z jakých faktů vychází.
  Nepřebírej názor testerů bezmyslenkovitě: pokud se jejich zkušenosti navzájem liší
  nebo odporují tvrzením výrobce, řekni to.
- Redakční hlas drž v celém textu, ne jen v závěru: u výhod i nevýhod řekni, jak moc na nich
  podle nás záleží, a v oddílech pro koho / pro koho ne piš konkrétně („tohle bychom si nevzali
  na…“, „na víkend v Krkonoších bychom zvolili…“). Verdikty formuluj jednoznačně, bez
  „záleží na preferencích“.
- Zkušenosti majitelů z podkladů (zákaznické recenze e-shopů, diskuse, fóra) převyprávěj
  konkrétně a lidsky („Několik majitelů v recenzích na REI hlásí, že se po první sezóně
  odlepuje podrážka.“) a vždy řekni, kde se to píše. Počet uváděj poctivě: jeden hlas je
  „jeden majitel“, „několik“ až od tří nezávislých hlasů, „většina“ jen když to z podkladů
  plyne. Zkušenost s jinou generací nebo modelem buď vynech, nebo ji tak výslovně označ.
  Patří hlavně do oddílů Výhody, Nevýhody a Kdo by měl zvážit jinou variantu.
- Nezmiňuj, že text vznikl automaticky nebo z rešerše, a neodkazuj na „podklady“.
- Nezmiňuj interní věci webu: tabulku recenzovaných produktů, rubriku, hodnoticí
  rubriku ani kalibraci hodnocení. Čtenáři můžeš hodnocení v závěru krátce zdůvodnit
  vlastnostmi produktu, ale nepiš procenta, váhy kritérií ani srovnání se známkami jiných
  recenzí.
- Pohlaví (sex/pohlavi) urči podle toho, jaké verze výrobce nabízí (viz varianty
  v katalogu a podklady), ne podle jedné konkrétní varianty v URL.
- Piš česky, přirozeně, výstižně a srozumitelně pro turistu, který vybírá vybavení.
  Bez marketingových superlativů a bez anglicismů, kde existuje český výraz. Jednotky metrické
  (g, l, cm, °C). Můžeš být ostrý a koupi nedoporučit, ale nehledej kontroverzi za každou cenu.
  Místo obecného „je drahý“ vysvětli, co za příplatek čtenář dostane a co naopak ne.
- Rozsah těla recenze 600–900 slov. Struktura jako na webu:
  úvodní 1–2 odstavce (pro koho produkt je a v čem vyniká), potom nadpisy úrovně ## (H2):
  „Klíčové parametry a technologie“, „Výhody“, „Nevýhody“, „Srovnání s konkurencí“,
  „Pro koho je ideální?“, „Kdo by měl zvážit jinou variantu?“, „Závěrečné zhodnocení“.
  Obrázek do textu nevkládej.
- Ve srovnání s konkurencí používej přednostně produkty z tabulky už recenzovaných
  (stejný název modelu, aby se automaticky prolinkovaly). O srovnávaných produktech uváděj
  jen to, co stojí v tabulce nebo v nezávislých podkladech, nic dalšího jim nepřisuzuj.
  Pojmenuj 2–3 nejrelevantnější alternativy, pokud jsou v těchto údajích. U každé napiš,
  v čem je lepší či horší a pro koho bychom ji zvolili místo recenzovaného produktu.
- Pokud je v podkladech cena recenzovaného produktu i alternativy, porovnej, co nabízí
  ve stejné nebo podobné cenové hladině. Ceny uváděj s měnou a srovnatelně: nesrovnávej
  slevu s běžnou cenou a nepřepočítávej měny bez kurzu v podkladech. Tvrzení o stejné cenové
  kategorii bez obou ověřených cen je zakázané. Pokud ceny konkurence ověřené nemáš,
  jednou větou řekni, že ceny neporovnáváme, a srovnej pouze použití a parametry, ne cenovou výhodnost.
  Když ale cenu konkurenta v textu uvádíš, netvrď jinde, že ceny neznáš.
- Když je tabulka recenzovaných produktů prázdná nebo v ní alternativa chybí, čtenáři to nepiš;
  vyber alternativy z nezávislých podkladů.
- Oddíly „Pro koho je ideální?“ a „Kdo by měl zvážit jinou variantu?“ piš jako konkrétní
  rozhodovací rady podle délky a náročnosti túr, nosnosti, terénu, hmotnosti či rozpočtu.
  Nepoužívej obecné „pro ty, kdo hledají kvalitu“.
- První věta „Závěrečného zhodnocení“ musí obsahovat jasný redakční verdikt („Za nás…“):
  produkt koupit, koupit jen pro konkrétní použití, nebo raději zvolit pojmenovanou alternativu.
  Pak vysvětli proč a připomeň hlavní kompromis. Neutrální shrnutí vlastností není verdikt.
- Teplotu spacáků porovnávej jen podle komfortní teploty (EN 13537 / ISO 23537). Limitní ani
  extrémní teplotu nevydávej za komfortní a neporovnávej limitní teplotu jednoho spacáku
  s komfortní teplotou druhého. Když výrobce komfortní teplotu neuvádí, řekni to a teploty nesrovnávej.
- Hmotnost powerbank porovnávej jen u podobné kapacity. Udávaná kapacita v mAh platí pro články uvnitř, ne pro výstup:
  nevydávej ji za energii, kterou dostane telefon. O cestě letadlem piš jen podle energie ve Wh z podkladů.
- Titulek ve tvaru „<Model>: <krátký výstižný podtitulek>“.
- pro / proti: jedna věta s výčtem 3–5 bodů oddělených čárkou.

Hodnocení 0–10 (krok 0,5) podle stejné rubriky pro celou rubriku webu:
- funkce a užitné vlastnosti pro hlavní účel (váha 40 %),
- hmotnost a konstrukce vůči konkurenci stejné třídy z tabulky (20 %),
- ohlasy nezávislých testů a uživatelů – odolnost, pohodlí, problémy (25 %),
- poměr cena/výkon (15 %).
Škála: 9+ výjimečný produkt bez zásadních slabin, 8 velmi dobrý, 7 dobrý s výhradami,
6 a méně průměr nebo zásadní problémy. Drž se škály stávajících hodnocení v tabulce.
"""

SYSTEM_CHECK = """Kontroluješ fakta a redakční užitečnost recenze outdoorového vybavení.
Projdi každé konkrétní tvrzení v recenzi (čísla, materiály, technologie, vlastnosti, ohlasy
testů, ceny a srovnání) a ověř, že má oporu v podkladech nebo v tabulce už recenzovaných produktů.
Redakční hodnocení doložených vlastností („za nás je příplatek zbytečný“) není vymyšlený fakt
ani vlastní zkušenost; kontroluj ale, zda z uvedených faktů rozumně vychází.

Povinné jsou nadpisy úrovně ## „Klíčové parametry a technologie“, „Výhody“, „Nevýhody“,
„Srovnání s konkurencí“, „Pro koho je ideální?“, „Kdo by měl zvážit jinou variantu?“
a „Závěrečné zhodnocení“. Srovnání má pojmenovat 2–3 relevantní alternativy, pokud jsou
v podkladech nebo tabulce, a říct, pro koho který produkt zvolit. První věta závěru musí
obsahovat redakční verdikt („Za nás…“) a jasně doporučit koupi, koupi jen pro konkrétní
použití, nebo pojmenovanou alternativu.

Za závažný problém („vysoka“) považuj:
- zkušenost majitelů bez opory v podkladech, nadsazený počet („několik majitelů“ u jednoho
  hlasu, „většina“ bez podkladu) nebo zkušenost s jinou generací vydávaná za tento model,
- tvrzení bez opory, číslo odlišné od zdroje, vymyšlenou osobní zkušenost autora, zmínku
  o automatickém vzniku textu nebo o interních věcech webu (tabulka recenzovaných produktů,
  hodnoticí rubrika, váhy kritérií),
- nepodložené cenové srovnání, označení alternativy za stejně drahou bez obou cen,
  smíšení slevy a běžné ceny nebo vlastní převod měn,
- u spacáků záměnu komfortní, limitní a extrémní teploty nebo srovnání různých druhů teplot,
- u powerbank záměnu hmotnosti s obalem za hmotnost výrobku, nebo záměnu udávané kapacity za skutečně využitelnou,
- vnitřní rozpor, zejména když text tvrdí, že cenu, parametr nebo test nemá, a jinde je uvádí,
- chybějící povinný oddíl, konkrétní doporučení pro čtenáře nebo jednoznačný verdikt v závěru,
- srovnání, které jen vypíše parametry a neřekne, kdy zvolit recenzovaný produkt a kdy alternativu,
- obecné hodnocení typu „dobrá volba“ bez toho, pro koho a z jakého důvodu.

Krátké zdůvodnění hodnocení vlastnostmi produktu („hodnocení snižuje hmotnost“) problém není.
Obecné rady k výběru vybavení problém nejsou. Poctivé přiznání chybějících cen konkurence také
problém není; v takovém případě ale nesmí následovat závěr o cenové výhodnosti těchto produktů.
Závažnost „nizka“ = nepřesná formulace nebo slabší výklad, který nemění faktické či praktické
doporučení čtenáři.
"""

CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "problemy": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "tvrzeni": {"type": "string"},
                    "problem": {"type": "string"},
                    "zavaznost": {"type": "string", "enum": ["vysoka", "nizka"]},
                },
                "required": ["tvrzeni", "problem", "zavaznost"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["problemy"],
    "additionalProperties": False,
}


FIXABLE_FIELDS = ("telo", "title", "pro", "proti", "zduvodneni_hodnoceni")


def writer_schema(rubrika: str) -> dict:
    num_or_null = {"type": ["number", "null"]}
    params: dict = {
        "vaha": {**num_or_null, "description": "hmotnost v gramech (u bot jedna bota v nejběžnější velikosti)"},
    }
    if rubrika == "batohy":
        params["objem"] = {**num_or_null, "description": "objem v litrech; u více velikostí ta recenzovaná"}
        params["material"] = {"type": "string"}
        params["sex"] = {"type": "string", "enum": ["unisex", "muži", "ženy"]}
    elif rubrika == "boty":
        params["tvar"] = {"type": "string", "enum": ["nízké", "střední", "vysoké"]}
        params["pohlavi"] = {"type": "string", "enum": ["mužské", "ženské", "mužské, ženské", "unisex"]}
        params["material"] = {"type": "string"}
        params["urceni"] = {"type": "string", "description": "např. turistika, dlouhé výlety, technicky náročné trasy"}
    elif rubrika == "karimatky":
        params["R-faktor"] = {**num_or_null, "description": "R-hodnota podle ASTM F3340"}
        params["tloustka"] = {**num_or_null, "description": "tloušťka v cm"}
        params["typ"] = {"type": "string", "enum": ["nafukovací", "samonafukovací", "pěnová"]}
    elif rubrika == "stany":
        params["vaha"] = {**num_or_null, "description": "celková hmotnost v gramech (tropiko, ložnice, tyče, kolíky). "
                          "Když ji podklady neuvádějí, null; minimální sem nepiš, stany srovnáváme podle celkové"}
        params["vaha_min"] = {**num_or_null, "description": "minimální hmotnost v gramech (bez kolíků a obalů)"}
        params["osoby"] = {**num_or_null, "description": "pro kolik osob; u více velikostí ta recenzovaná"}
        params["konstrukce"] = {"type": "string", "enum": ["samonosný", "polosamonosný", "nesamonosný"]}
        params["vodni_sloupec"] = {**num_or_null, "description": "vodní sloupec tropika v mm, bez jednotky"}
        params["material"] = {"type": "string", "description": "materiál tropika a podlážky"}
    elif rubrika == "spacaky":
        params["vaha"] = {**num_or_null, "description": "celková hmotnost spacáku v gramech bez obalu; "
                          "u více délek ta pro postavu do 185 cm nebo nejbližší"}
        params["komfort"] = {**num_or_null, "description": "komfortní teplota (T comfort) ve °C podle EN 13537 / "
                             "ISO 23537, pod nulou záporné číslo. Když ji podklady výslovně neuvádějí, null; "
                             "limitní, extrémní ani jen „teplotu“ z názvu sem nepiš"}
        params["limit"] = {**num_or_null, "description": "limitní teplota (T limit) ve °C podle stejné normy, jinak null"}
        params["napln"] = {"type": "string", "enum": ["péří", "syntetika", "jiná"]}
        params["cuin"] = {**num_or_null, "description": "plnivost peří v cuin; u syntetiky null"}
        params["vaha_naplne"] = {**num_or_null, "description": "hmotnost náplně v gramech u stejné velikosti jako vaha"}
        params["delka"] = {**num_or_null, "description": "největší výška postavy v cm u stejné velikosti jako vaha"}
    elif rubrika == "powerbanky":
        params["vaha"] = {**num_or_null, "description": "hmotnost samotné powerbanky v gramech podle textu výrobce nebo testu. "
                          "Hmotnost variant z katalogu e-shopu bývá i s obalem: nepoužívej ji, raději null"}
        params["kapacita"] = {**num_or_null, "description": "udávaná kapacita článků v mAh, číslo bez jednotky a oddělovačů"}
        params["energie"] = {**num_or_null, "description": "jmenovitá energie článků ve Wh, jen když ji uvádí výrobce. Hodnotu "
                             "naměřenou v testu (využitelnou) sem nepiš, je nižší; nedopočítávej, raději null"}
        params["vykon"] = {**num_or_null, "description": "nejvyšší výstupní výkon ve W z jednoho portu"}
        params["porty"] = {"type": "string", "description": "výstupy stručně, např. „2× USB-C“ nebo „USB-C, USB-A“"}
        params["kryti"] = {"type": ["string", "null"], "description": "stupeň krytí, např. IP67; neuvedeno = null"}
    return {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "model": {"type": "string"},
            "parametry": {"type": "object", "properties": params,
                          "required": list(params), "additionalProperties": False},
            "pro": {"type": "string"},
            "proti": {"type": "string"},
            "hodnoceni": {"type": "number"},
            "zduvodneni_hodnoceni": {"type": "string"},
            "telo": {"type": "string", "description": "Markdown těla recenze bez front matter a bez obrázku"},
            "pouzite_zdroje": {"type": "array", "items": {"type": "string"},
                               "description": "URL podkladů, ze kterých recenze čerpá"},
        },
        "required": ["title", "model", "parametry", "pro", "proti", "hodnoceni",
                     "zduvodneni_hodnoceni", "telo", "pouzite_zdroje"],
        "additionalProperties": False,
    }


def draft_schema(rubrika: str) -> dict:
    """Společné schéma pro psaní i opravy. Musí být stejné: jiné schéma by zrušilo cache podkladů."""
    return {
        "type": "object",
        "properties": {
            "recenze": {"anyOf": [writer_schema(rubrika), {"type": "null"}],
                        "description": "Celá recenze; při opravě null, pokud stačí `opravy`"},
            "opravy": {
                "type": "array",
                "description": "Výměny úseků textu při opravě; při psaní nové recenze prázdné",
                "items": {
                    "type": "object",
                    "properties": {
                        "pole": {"type": "string", "enum": list(FIXABLE_FIELDS)},
                        "puvodni": {"type": "string", "description": "Přesný úsek, který je v poli právě jednou"},
                        "nove": {"type": "string", "description": "Náhrada; prázdná = úsek smazat"},
                    },
                    "required": ["pole", "puvodni", "nove"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["recenze", "opravy"],
        "additionalProperties": False,
    }


# --------------------------------------------------------------------------- #
# Výběr a rešerše
# --------------------------------------------------------------------------- #

def domain(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def maker_domain(url: str) -> str:
    """Doména výrobce bez subdomén: us.lowa.com → lowa.com, www.inov-8.com.mx → inov-8.com.mx."""
    parts = domain(url).split(".")
    national = len(parts) > 2 and len(parts[-1]) == 2 and parts[-2] in ("co", "com", "net", "org")
    return ".".join(parts[-3 if national else -2:])


def on_domain(url: str, base: str) -> bool:
    return domain(url) == base or domain(url).endswith("." + base)


def model_tokens(model: str, brand: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", model.lower())
    brand_words = set(re.findall(r"[a-z0-9]+", brand.lower()))
    return [w for w in words if w not in brand_words and len(w) > 1] or words


def mentions_model(text: str, model: str, brand: str) -> bool:
    low = text.lower()
    tokens = model_tokens(model, brand)
    return sum(1 for t in tokens if t in low) >= max(1, len(tokens) - 1)


# Slova, která testy v názvu často vynechávají; číslo ani jméno modelu mezi ně nepatří.
OPTIONAL_WORDS = {"gtx", "gore", "tex", "goretex", "wp", "waterproof", "quilt", "blanket", "tent", "pack", "backpack",
                  "shoe", "shoes", "boot", "boots", "sleeping", "bag", "pad", "mat", "men", "women", "mens", "womens"}
MODEL_WINDOW = 12  # slov, ve kterých se musí celý název modelu sejít


def _words(text: str) -> list[str]:
    text = unicodedata.normalize("NFD", text.lower())
    text = re.sub(r"(?<!\d)(\d{1,3})[\s,.'’](000)(?!\d)", r"\1\2", text)  # „10'000 mAh“, „10 000 mAh“ → 10000
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return [re.sub(r"\.0$", "", w) for w in re.findall(r"\d+(?:\.\d+)?|[a-z]+", text)]


def names_exact_model(text: str, model: str, brand: str) -> bool:
    """Píše stránka přesně o tomhle modelu? Všechna podstatná slova i čísla z názvu musí stát blízko sebe
    („Anthracite 20“ není „Anthracite Quilt 45“, „Viking 900“ není „Viking 300“)."""
    names = set(_words(model)) - set(_words(brand))
    wanted = {w for w in names if w not in OPTIONAL_WORDS} or names
    if not wanted:
        return False
    last: dict[str, int] = {}
    for i, w in enumerate(_words(text)):
        if w in wanted:
            last[w] = i
            if len(last) == len(wanted) and i - min(last.values()) < MODEL_WINDOW:
                return True
    return False


def variant_titles(queue: dict, c: dict) -> list[str]:
    """Názvy všech položek fronty se stejným modelem (pánské/dámské verze apod.)."""
    key = lib.model_key(c.get("model") or "")
    return sorted({x["title"] for x in queue["items"] if key and lib.model_key(x.get("model") or "") == key})


def recent_brands(days: int) -> set[str]:
    """Značky recenzí z posledních `days` dní (podle data v názvu souboru)."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    return {lib.brand_of(str(r["fm"].get("model", "")), str(r["fm"].get("znacka", "")))
            for r in lib.load_reviews() if os.path.basename(r["path"])[:10] >= since}


def newest_by_rubric() -> dict[str, str]:
    """Datum nejnovějšího článku v každé rubrice (z názvu souboru), prázdná rubrika = ''."""
    out = {}
    for r in lib.RUBRIKY:
        folder = os.path.join(lib.POSTS_DIR, r)
        names = sorted(n for n in os.listdir(folder) if n.endswith(".md")) if os.path.isdir(folder) else []
        out[r] = names[-1][:10] if names else ""
    return out


def pick_candidates(queue: dict, count: int, only_id: str | None,
                    rubriky: list[str] | None = None) -> list[dict]:
    """Seřazení kandidáti: rubriky se střídají od té, kde je nejnovější článek nejstarší.
    V rubrice mají přednost modely, které lidé v Česku hledají (_automat/hledanost.json)."""
    demand = lib.load_json(lib.DEMAND_PATH, {}).get("modely", {})
    now = datetime.now(timezone.utc)
    ready = []
    for c in queue["items"]:
        if only_id:
            if c["id"] == only_id:
                return [c]
            continue
        if c.get("status") not in ("vhodny", "malo_zdroju", "chybi_obrazek"):
            continue
        last = c.get("pokus_at")  # neúspěšné pokusy (zdroje, obrázek) zkusit znovu až po čase
        if c.get("status") != "vhodny" and last and \
                datetime.fromisoformat(last) > now - timedelta(days=RETRY_AFTER_DAYS):
            continue
        if c.get("rubrika") not in (rubriky or lib.RUBRIKY):
            continue
        ready.append(c)
    # Značky, o kterých se psalo v posledních dnech, dostanou přednost až po ostatních.
    recent = recent_brands(BRAND_PAUSE_DAYS)
    ready.sort(key=lambda c: (lib.demand_tier(c.get("model", ""), demand),
                              lib.brand_of(c.get("model", ""), c.get("brand", "")) not in recent,
                              c.get("priorita", 0), c.get("published_at") or ""), reverse=True)
    # Střídat rubriky; začíná ta, která má nejstarší poslední článek (ať nezaostává).
    newest = newest_by_rubric()
    queues, rounds = {}, {}
    for c in ready:  # v rámci rubriky a hledanosti střídat značky (stabilně podle pořadí výše)
        brand = lib.brand_of(c.get("model", ""), c.get("brand", ""))
        key = (c["rubrika"], tier := lib.demand_tier(c.get("model", ""), demand), brand)
        rounds[key] = rounds.get(key, 0) + 1
        queues.setdefault(c["rubrika"], []).append(((-tier, rounds[key]), c))
    queues = {r: [c for _, c in sorted(q, key=lambda x: x[0])] for r, q in queues.items()}
    order = sorted(queues, key=lambda r: newest.get(r, ""))
    picked = []
    while any(queues.values()):
        for r in order:
            if queues[r]:
                picked.append(queues[r].pop(0))
    return picked


BAD_IMAGE_RE = re.compile(r"\.svg|logo|icon|sprite|badge|flag|payment|placeholder", re.I)
NOT_PRODUCT_RE = re.compile(r"/(?:blogs?|news|stories|support|search)(?:/|$)", re.I)


def page_url(c: dict) -> str:
    """Platná stránka produktu: nalezená náhrada za zrušenou adresu, jinak ta z monitoru."""
    return c.get("url_aktualni") or c["url"]


VARIANT_WORDS = {"gtx", "gore", "goretex", "wp", "waterproof", "mid", "low", "lo", "high", "pro", "plus", "max", "ultra",
                 "lite", "lt", "light", "evo", "air", "insulated", "sl", "nd", "boa", "kids", "junior"}


def same_model(text: str, model: str, brand: str) -> bool:
    """Je v krátkém textu (název, adresa) přesně tenhle model? Musí sedět i číslo generace
    („Forge 2.0“ × „Forge 3.0“) a nesmí přibýt jiné číslo („Transalper“ × „Transalper 24“) ani varianta („Forge“ × „Forge GTX“)."""
    def words(t: str) -> set[str]:
        t = re.sub(r"gore[- ]?tex", "gtx", t.lower())
        return set(re.findall(r"[a-z]+|\d+", t))
    wanted = words(model) - words(brand)
    found = words(text)
    extra = {w for w in found - words(model) - words(brand) if w.isdigit() or w in VARIANT_WORDS}
    return bool(wanted) and wanted <= found and not extra


def page_images(page: dict, model: str, brand: str) -> list[str]:
    """Obrázky ze stránky výrobce: og:image, pak ty, které mají model v názvu souboru.

    Ostatní vynecháváme, na stránce bývají i fotky jiných produktů.
    """
    named = [u for u in page.get("image_links") or []
             if same_model(urlparse(u).path.rsplit("/", 1)[-1], model, brand)]
    return [u for u in dict.fromkeys((page.get("og_images") or []) + named) if not BAD_IMAGE_RE.search(u)]


def find_maker_url(c: dict) -> str:
    """Najde u stejného výrobce novou adresu produktu, když ta z fronty už neplatí."""
    maker = maker_domain(c["url"])
    for r in lib.tinyfish_search(f"{c['model']} {maker}"):
        if not on_domain(r["url"], maker):
            continue
        if NOT_PRODUCT_RE.search(urlparse(r["url"]).path) or r["url"] == c["url"]:
            continue
        if same_model(r["title"], c["model"], c["brand"]):
            return r["url"]
    return ""


def maker_page(c: dict, max_chars: int = SOURCE_CHARS) -> dict:
    """Stránka produktu u výrobce ({} když není). Zrušenou adresu zkusí nahradit novou.

    Přesměrování na jinou stránku platí, jen když její název přesně odpovídá modelu.
    """
    def fits(page: dict, asked: str) -> bool:
        if not page or not mentions_model(page["title"] + " " + page["text"], c["model"], c["brand"]):
            return False
        same_url = urlparse(page["url"]).path.rstrip("/") == urlparse(asked).path.rstrip("/")
        return same_url or same_model(page["title"], c["model"], c["brand"])

    url = page_url(c)
    page = lib.fetch_pages([url], max_chars=max_chars).get(url) or {}
    if fits(page, url):
        return page
    found = find_maker_url(c)
    if found and found != url:
        new = lib.fetch_pages([found], max_chars=max_chars).get(found) or {}
        if fits(new, found):
            log(f"   Nová adresa u výrobce: {found}")
            c["url_aktualni"] = found
            return new
    return {}


def maker_source(c: dict, page: dict, variants: list[str] | None = None) -> list[dict]:
    """Podklad od výrobce: text stránky a data z katalogu."""
    maker_text = page.get("text", "")
    extra = []
    data = c.get("data") or {}
    if data.get("grams") and c.get("rubrika") != "powerbanky":  # u powerbank je v katalogu hmotnost i s obalem
        extra.append(f"Hmotnost podle e-shopu výrobce (gramy, varianty): {data['grams']}")
    if data.get("price_range"):
        extra.append(f"Cena v e-shopu výrobce: {data['price_range']}")
    if variants:
        extra.append("Varianty produktu v katalogu výrobce: " + "; ".join(variants[:12]))
    if c.get("snippet") and c["snippet"] not in maker_text:
        extra.append("Popis z katalogu výrobce: " + c["snippet"])
    if not maker_text and not extra:
        return []
    return [{"url": page_url(c), "title": page.get("title") or c["title"],
             "text": "\n".join(extra + [maker_text])[:SOURCE_CHARS], "druh": "vyrobce"}]


def independent_sources(c: dict) -> list[dict]:
    """Nezávislé testy a zkušenosti majitelů [{url, title, text, druh}]."""
    model, brand = c["model"], c["brand"]
    maker = maker_domain(c["url"])
    result_sets = []
    seen = set()
    dotazy = [f"{model} review", f"{model} test", f"{model} vs", f"{model} alternatives",
              f"{model} owner reviews problems"]
    if maker.endswith(".cz"):  # o českých značkách se píše hlavně česky
        dotazy = [f"{model} recenze", f"{model} test zkušenosti", f"{model} srovnání", f"{model} diskuse"] + dotazy[:2]
    for q in dotazy:
        found = []
        for r in lib.tinyfish_search(q):
            u = r["url"]
            d = domain(u)
            if on_domain(u, maker) or any(s in d for s in SKIP_DOMAINS) or u in seen:
                continue
            seen.add(u)
            found.append(u)
        result_sets.append(found)
    urls: list[str] = []
    while any(result_sets):
        for found in result_sets:
            if found:
                urls.append(found.pop(0))
    independent = []
    if urls:
        pages = lib.fetch_pages(urls[:MAX_SOURCES * 2], max_chars=SOURCE_CHARS)
        for u in urls:
            p = pages.get(u)
            if p and len(p["text"]) > 1500 and names_exact_model(p["title"] + " " + p["text"], model, brand):
                independent.append({"url": p["url"], "title": p["title"], "text": p["text"], "druh": "nezavisly"})
            if len(independent) >= MAX_SOURCES:
                break
    if len(independent) < MIN_SOURCES:
        log("   TinyFish nestačil, zkouším Exa.", verbose_only=True)
        known = {s["url"] for s in independent}
        for r in lib.exa_search(f"{model} review", num_results=8, exclude_domains=[maker]):
            if r["url"] in known or any(s in domain(r["url"]) for s in SKIP_DOMAINS):
                continue
            if len(r["text"]) > 1500 and names_exact_model(r["title"] + " " + r["text"], model, brand):
                independent.append({"url": r["url"], "title": r["title"], "text": r["text"], "druh": "nezavisly"})
            if len(independent) >= MAX_SOURCES:
                break
    log(f"   Nezávislé podklady: {len(independent)}")
    return independent


def peers_table(reviews: list[dict], rubrika: str) -> str:
    cols = ["model", "hodnoceni"] + PARAMS_BY_RUBRIKA[rubrika] + ["pro", "proti"]
    lines = [" | ".join(cols)]
    for r in reviews:
        if r["rubrika"] != rubrika or not r["fm"].get("model"):
            continue
        lines.append(" | ".join(str(r["fm"].get(k, "")).replace("\n", " ") for k in cols))
    return "\n".join(lines)


def style_sample(reviews: list[dict], rubrika: str) -> str:
    # Nová rubrika bez recenzí si půjčí ukázku stylu odjinud.
    same = [r for r in reviews if r["rubrika"] == rubrika] or reviews
    same.sort(key=lambda r: (float(str(r["fm"].get("hodnoceni", 0)).replace(",", ".") or 0), len(r["body"])),
              reverse=True)
    if not same:
        return ""
    body = re.sub(r"!\[[^\]]*\]\([^)]*\)\s*", "", same[0]["body"]).strip()
    return body[:6000]


def format_sources(sources: list[dict]) -> str:
    out = []
    for i, s in enumerate(sources, 1):
        out.append(f"<podklad cislo=\"{i}\" druh=\"{s['druh']}\" url=\"{s['url']}\">\n"
                   f"# {s['title']}\n{s['text']}\n</podklad>")
    return "\n\n".join(out)


# --------------------------------------------------------------------------- #
# Psaní, kontrola, zápis
# --------------------------------------------------------------------------- #

def writer_prompt(c: dict, sources: list[dict], reviews: list[dict]) -> tuple[str, dict]:
    """Společný začátek pro psaní i opravy (system, blok s podklady), který se drží v cache."""
    rubrika = c["rubrika"]
    system = SYSTEM_WRITER + "\n\nUkázka jazyka existující recenze z rubriky; " \
        "neopisuj její obsah a u verdiktu dodrž výše uvedená nová pravidla:\n<ukazka>\n" \
        + style_sample(reviews, rubrika) + "\n</ukazka>"
    context = (f"Už recenzované produkty v rubrice (pro srovnání a kalibraci hodnocení):\n"
               f"<recenzovane>\n{peers_table(reviews, rubrika)}\n</recenzovane>\n\n"
               f"Podklady:\n{format_sources(sources)}")
    return system, {"type": "text", "text": context, "cache_control": {"type": "ephemeral"}}


def write_review(c: dict, prompt: tuple[str, dict]) -> dict:
    system, context = prompt
    task = (f"Napiš recenzi produktu {c['model']} do rubriky {c['rubrika']}. "
            "Vrať ji v poli `recenze`, pole `opravy` nech prázdné.")
    result = lib.claude_json(lib.MODEL_WRITER, system, [context, {"type": "text", "text": task}],
                             draft_schema(c["rubrika"]), "recenze-psani")
    if not result.get("recenze"):
        raise RuntimeError("Model nevrátil text recenze.")
    return result["recenze"]


PUBLISHED_FIELDS = ("title", "model", "parametry", "pro", "proti", "hodnoceni", "telo")


def check_review(draft: dict, sources: list[dict], reviews: list[dict], rubrika: str) -> list[dict]:
    published = {k: draft[k] for k in PUBLISHED_FIELDS}
    user = (f"Recenze ke kontrole:\n<recenze>\n{json.dumps(published, ensure_ascii=False, indent=1)}\n</recenze>\n\n"
            f"Už recenzované produkty:\n<recenzovane>\n{peers_table(reviews, rubrika)}\n</recenzovane>\n\n"
            f"Podklady:\n{format_sources(sources)}")
    result = lib.claude_json(lib.MODEL_TRIAGE, SYSTEM_CHECK, user, CHECK_SCHEMA, "recenze-kontrola", effort="high",
                             max_tokens=32000)
    return result.get("problemy", [])


def apply_fixes(draft: dict, fixes: list[dict]) -> tuple[dict, int]:
    """Vymění úseky textu. Úsek, který v poli není právě jednou, přeskočí. Vrací (recenze, počet výměn)."""
    out, applied = dict(draft), 0
    for f in fixes:
        field, old = f["pole"].lower(), f["puvodni"]
        if field not in FIXABLE_FIELDS or not old or out[field].count(old) != 1:
            log(f"   Oprava nesedí na text: {old[:80]}", verbose_only=True)
            continue
        out[field] = out[field].replace(old, f["nove"])
        applied += 1
    if applied:
        out["telo"] = re.sub(r"\n{3,}", "\n\n", re.sub(r"(?<=\S) {2,}(?=\S)", " ", out["telo"]))
    return out, applied


def fix_review(c: dict, draft: dict, problems: list[dict], prompt: tuple[str, dict], last: bool = False) -> dict:
    system, context = prompt
    task = (f"Oprav recenzi produktu {c['model']}. Kontrola faktů a redakční kvality našla tyto problémy:\n"
            + "\n".join(f"- „{p['tvrzeni']}“: {p['problem']}" for p in problems)
            + "\n\nChybná tvrzení oprav podle podkladů nebo je odstraň; chybějící praktické závěry doplň. "
            "Stejnou chybu oprav všude, kde se v recenzi opakuje. Zbytek textu neměň.\n"
            "Opravy vrať v poli `opravy` jako výměny celých vět (`puvodni` opiš přesně a tak dlouhé, "
            "aby bylo v poli jen jednou) a `recenze` nech null. Celou recenzi vrať v poli `recenze` jen tehdy, "
            "když je potřeba změnit parametry nebo známku.\n"
            + ("Je to poslední oprava: sporná tvrzení vypusť a žádná nová fakta nepřidávej.\n" if last else "")
            + f"\n<recenze>\n{json.dumps(draft, ensure_ascii=False, indent=1)}\n</recenze>")
    result = lib.claude_json(lib.MODEL_WRITER, system, [context, {"type": "text", "text": task}],
                             draft_schema(c["rubrika"]), "recenze-oprava")
    if result.get("recenze"):
        return result["recenze"]
    fixed, applied = apply_fixes(draft, result.get("opravy") or [])
    log(f"   Opraveno úseků: {applied} z {len(result.get('opravy') or [])}", verbose_only=True)
    return fixed


def find_image(c: dict, page_imgs: list[str]) -> str:
    """První použitelný obrázek (náhled z monitoru → Shopify → stránka → og:image → Exa).

    S CLOUDINARY_URL ho nahraje do Cloudinary a vrátí nahranou URL; jinak (nebo když
    nahrání selže) bere obrázek, který projde přes Cloudinary fetch.
    """
    log(f"   Obrázky ze stránky výrobce: {len(page_imgs)}", verbose_only=True)
    tried = set()
    for get in (lambda: [c.get("thumbnail") or ""], lambda: shopify_images(page_url(c)),
                lambda: page_imgs[:5], lambda: [og_image(page_url(c))], lambda: [lib.exa_image(page_url(c))]):
        for url in (v for u in get() if u for v in lib.image_variants("https:" + u if u.startswith("//") else u)):
            if url and url not in tried and not re.search(r"logo|og[-_]?image|placeholder", url, re.I):
                tried.add(url)
                uploaded = lib.upload_image(url, slugify(c["model"]))
                if uploaded:
                    return uploaded
                if lib.image_ok(url):
                    return url
    return ""


def shopify_images(page_url: str) -> list[str]:
    """Obrázky produktu ze Shopify (`/products/<handle>.json`) — jsou na cdn.shopify.com,
    kterou Cloudinary propouští, na rozdíl od domén jednotlivých výrobců."""
    m = re.match(r"(https?://[^/]+)/(?:[a-z]{2}(?:-[a-z]{2})?/)?products/([^/?#]+)", page_url)
    if not m or lib.requests is None:
        return []
    try:
        resp = lib.requests.get(f"{m.group(1)}/products/{m.group(2)}.json",
                                headers={"User-Agent": lib.USER_AGENT}, timeout=20)
        images = resp.json()["product"].get("images") or []
    except Exception:
        return []
    return [i["src"] for i in images[:3] if i.get("src")]


def og_image(page_url: str) -> str:
    if lib.requests is None:
        return ""
    try:
        resp = lib.requests.get(page_url, headers={"User-Agent": lib.USER_AGENT}, timeout=20)
        resp.raise_for_status()  # chybové stránky mívají og:image s obecnou fotkou
        page = resp.text
    except Exception:
        return ""
    if urlparse(resp.url).path.rstrip("/") != urlparse(page_url).path.rstrip("/"):
        return ""  # přesměrováno jinam, fotka může patřit jinému produktu
    m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', page, flags=re.I) \
        or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image', page, flags=re.I)
    return html.unescape(m.group(1)) if m else ""


def build_post(c: dict, draft: dict, image: str) -> tuple[str, str, str]:
    """Vrátí (cesta, obsah, url_na_webu)."""
    rubrika = c["rubrika"]
    model = draft["model"].strip() or c["model"]
    slug = slugify(model)
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    path = os.path.join(lib.POSTS_DIR, rubrika, f"{date}-{slug}.md")

    fm: dict = {"layout": "post", "title": draft["title"].strip(), "categories": rubrika,
                "feature-img": "", "thumbnail": image, "model": model,
                "znacka": lib.brand_of(model, c.get("brand", ""))}
    for k in PARAMS_BY_RUBRIKA[rubrika]:
        v = draft["parametry"].get(k)
        if v is None or v == "":
            continue
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        fm[k] = v
    hodnoceni = round(float(draft["hodnoceni"]) * 2) / 2
    fm.update({"pro": draft["pro"].strip(), "proti": draft["proti"].strip(),
               "hodnoceni": int(hodnoceni) if hodnoceni.is_integer() else hodnoceni,
               "automat": True, "zdroje": draft["pouzite_zdroje"]})

    body = draft["telo"].strip()
    paragraphs = body.split("\n\n", 1)
    image_md = f"![{model}]({lib.cld(image, IMG_IN_TEXT)})"
    body = paragraphs[0] + "\n\n" + image_md + ("\n\n" + paragraphs[1] if len(paragraphs) > 1 else "")
    # Řádek se známkou a odůvodněním čte rozhodovací karta článku (_plugins/srovnani.rb);
    # model ho do textu někdy nenapíše, proto ho doplníme z pole zduvodneni_hodnoceni.
    zduvodneni = draft.get("zduvodneni_hodnoceni", "").strip()
    if zduvodneni and "**Hodnocení:**" not in body:
        znamka = str(fm["hodnoceni"]).replace(".", ",")
        body += f"\n\n**Hodnocení:** {znamka}/10  \n{zduvodneni}"

    content = "---\n" + yaml.safe_dump(fm, allow_unicode=True, sort_keys=False, width=1000) + "---\n\n" + body + "\n"
    return path, content, f"/{rubrika}/{slug}/"


def append_product(model: str, url: str) -> None:
    with open(lib.PRODUCTS_PATH, "r", encoding="utf-8") as f:
        existing = f.read()
    if f'url: "{url}"' in existing:
        return
    entry = {"name": model, "url": url}
    m = re.search(r"\d", model)
    # U powerbank rozlišuje modely právě číslo („Flip 12“, „NB10000“), zkrácený název by odkazoval i z jiných modelů.
    if m and not url.startswith("/powerbanky/"):
        variant = model[:m.start()].strip()
        if len(variant) > 3 and variant != model:
            entry["variants"] = [variant]
    block = yaml.safe_dump([entry], allow_unicode=True, sort_keys=False, default_style=None)
    block = block.replace(f"url: {url}", f'url: "{url}"')
    with open(lib.PRODUCTS_PATH, "a", encoding="utf-8") as f:
        if not existing.endswith("\n"):
            f.write("\n")
        f.write(block)


# Zmínky o tom, z čeho text vznikl. Samotný „podklad“ nevadí, u bot je to povrch terénu.
META_RE = re.compile(
    r"\b(?:v|ve|z|ze|podle|dle)\s+(?:(?:dodaných|dostupných|našich|těchto)\s+)?podklad(?:ů|ech)\b(?!\s+(?:terén|cest))"
    r"|\bpodklady\s+(?:neuvád|uvád|neobsah|nezmiň)"
    r"|\b(?:přehledu|tabulce|seznamu|rubrice)\s+(?:(?:už|již|dosud|námi)\s+)*recenzovaných"
    r"|\bhodnoticí\s+rubri", re.I)


def meta_mentions(draft: dict) -> list[dict]:
    """Zakázané věty o podkladech a interním přehledu ve tvaru problémů z kontroly, aby je opravilo další kolo."""
    out = []
    for field in FIXABLE_FIELDS:
        text = str(draft.get(field) or "")
        for m in META_RE.finditer(text):
            sentence = re.split(r"(?<=[.!?])\s|\n", text[:m.start()])[-1] + re.split(r"(?<=[.!?])\s|\n", text[m.start():])[0]
            out.append({"tvrzeni": sentence.strip(), "zavaznost": "vysoka",
                        "problem": "Zmiňuje podklady nebo interní přehled webu. Větu vypusť, nebo napiš jen to, "
                                   "co je důležité pro čtenáře (např. že výrobce údaj neuvádí)."})
    return out


def validate(c: dict, draft: dict) -> list[str]:
    errors = []
    for k in REQUIRED_BY_RUBRIKA[c["rubrika"]]:
        if draft["parametry"].get(k) in (None, ""):
            errors.append(f"chybí parametr {k}")
    body = draft["telo"]
    words = len(body.split())
    if words < 400:
        errors.append(f"krátký text ({words} slov)")
    if not 0 <= float(draft["hodnoceni"]) <= 10:
        errors.append("hodnocení mimo 0–10")
    headings = (
        "Klíčové parametry a technologie", "Výhody", "Nevýhody", "Srovnání s konkurencí",
        "Pro koho je ideální?", "Kdo by měl zvážit jinou variantu?", "Závěrečné zhodnocení",
    )
    for heading in headings:
        if not re.search(rf"^#{{2,3}}\s+{re.escape(heading)}\s*$", body, flags=re.M):
            errors.append(f"chybí oddíl {heading}")
    conclusion = re.search(r"^#{2,3}\s+Závěrečné zhodnocení\s*$", body, flags=re.M)
    if conclusion and not re.search(r"\b(?:za nás|podle nás|my bychom|doporučujeme|nedoporučujeme)\b",
                                    body[conclusion.end():], flags=re.I):
        errors.append("v závěru chybí explicitní redakční verdikt")
    # „podklad“ nekontrolujeme – u bot běžně znamená povrch terénu.
    if re.search(r"\bAI\b|umělá inteligence|automaticky vygener|jazykový model", body):
        errors.append("text zmiňuje AI")
    errors += [f"zmiňuje podklady nebo interní přehled: {p['tvrzeni'][:120]}" for p in meta_mentions(draft)]
    return errors


def process(c: dict, reviews: list[dict], dry_run: bool, variants: list[str] | None = None) -> str:
    log(f"\n✍️  {c['model']} ({c['rubrika']}, {c['brand']})")
    c["pokus_at"] = lib.now_iso()
    existing = {lib.model_key(str(r["fm"].get("model", ""))): r["path"] for r in reviews}
    if lib.model_key(c["model"]) in existing:
        c["status"] = "duplicitni"
        c["duplicita"] = existing[lib.model_key(c["model"])]
        return f"už recenzováno ({c['duplicita']})"
    # Obrázek před rešerší: chybí nejčastěji a jeho hledání je rychlé.
    page = maker_page(c)
    image = find_image(c, page_images(page, c["model"], c["brand"]))
    if not image:
        c["status"] = "chybi_obrazek"
        return "chybí obrázek"
    independent = independent_sources(c)
    if len(independent) < MIN_SOURCES:
        c["status"] = "malo_zdroju"
        return "málo nezávislých zdrojů"
    sources = maker_source(c, page, variants) + independent

    prompt = writer_prompt(c, sources, reviews)
    draft = write_review(c, prompt)
    for round_no in range(FIX_ROUNDS + 1):
        problems = [p for p in check_review(draft, sources, reviews, c["rubrika"]) if p["zavaznost"] == "vysoka"]
        problems += meta_mentions(draft)
        if not problems:
            break
        log(f"   Kontrola: {len(problems)} závažných problémů.")
        for p in problems:
            log(f"     - {p['tvrzeni'][:100]}: {p['problem'][:160]}")
        if round_no < FIX_ROUNDS:
            draft = fix_review(c, draft, problems, prompt, last=round_no == FIX_ROUNDS - 1)
    if problems:
        c["status"] = "neproslo_kontrolou"
        c["problemy"] = problems[:5]
        if dry_run:
            save_dry_run(c, draft, image, "NEPROSLO")
        return f"neprošlo kontrolou faktů a redakční kvality ({len(problems)} problémů)"

    errors = validate(c, draft)
    if errors:
        c["status"] = "neplatna_data"
        c["problemy"] = errors
        if dry_run:
            save_dry_run(c, draft, image, "NEPLATNE")
        return "; ".join(errors)

    if dry_run:
        return f"hotovo (nanečisto) → {save_dry_run(c, draft, image, 'OK')}"
    path, content, url = build_post(c, draft, image)
    append_product(draft["model"].strip() or c["model"], url)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    c["status"] = "napsano"
    c["soubor"] = path
    return f"hotovo → {path}"


def save_dry_run(c: dict, draft: dict, image: str, label: str) -> str:
    """V režimu nanečisto uloží recenzi (i neúspěšnou) do _automat/nanecisto/ k posouzení."""
    _, content, _ = build_post(c, draft, image)
    if c.get("problemy"):
        content += "\n<!-- Problémy z kontroly:\n" + "\n".join(
            f"- {p['tvrzeni']}: {p['problem']}" if isinstance(p, dict) else f"- {p}" for p in c["problemy"]) + "\n-->\n"
    out_dir = os.environ.get("AUTOMAT_DRY_RUN_DIR", os.path.join(lib.AUTOMAT_DIR, "nanecisto"))
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{label}-{slugify(c['model'])}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return path


def main():
    parser = argparse.ArgumentParser(description="Automatické recenze")
    parser.add_argument("--pocet", type=int, default=2, help="Kolik recenzí napsat")
    parser.add_argument("--id", help="Napsat recenzi konkrétního kandidáta")
    parser.add_argument("--rubrika", help="Jen tyto rubriky, oddělené čárkou (např. batohy,karimatky)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Recenze uloží do _automat/nanecisto/, frontu ani products.yml nemění")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    lib.VERBOSE = args.verbose

    queue = lib.load_json(lib.QUEUE_PATH, {"version": 1, "items": []})
    reviews = lib.load_reviews()
    rubriky = [r.strip() for r in args.rubrika.split(",")] if args.rubrika else None
    picked = pick_candidates(queue, args.pocet, args.id, rubriky)
    log(f"📝 Připraveno {len(picked)} kandidátů, tento týden utraceno {lib.spent_this_week():.2f} USD.")

    results = []
    written = 0
    attempts = free_failures = 0
    for c in picked:
        if written >= args.pocet or attempts >= args.pocet * 4 or free_failures >= MAX_FREE_FAILURES:
            break
        spent_before = lib.spent_this_week()
        if lib.spent_this_week() + EST_COST_PER_REVIEW > lib.weekly_limit():
            log(f"⛔ Další recenze by překročila týdenní limit {lib.weekly_limit()} USD.")
            break
        status_before = c.get("status")
        try:
            msg = process(c, reviews, args.dry_run, variant_titles(queue, c))
        except lib.BudgetExceeded as e:
            log(f"⛔ {e}")
            break
        except Exception as e:
            c["status"] = "chyba"
            c["problemy"] = [str(e)[:300]]
            msg = f"chyba: {e}"
        if args.dry_run and c.get("status") != "chyba":
            c["status"] = status_before
        log(f"   → {msg}")
        if lib.spent_this_week() > spent_before:
            attempts += 1
        else:
            free_failures += 1
        if msg.startswith("hotovo"):
            written += 1
        results.append(f"- {c['model']} ({c['rubrika']}): {msg}")

    if not args.dry_run:
        lib.save_json(lib.QUEUE_PATH, queue)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary and results:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("## Recenze\n" + "\n".join(results) + f"\n\nUtraceno tento týden: {lib.spent_this_week():.2f} USD\n")
    log(f"\n💰 Tento týden utraceno {lib.spent_this_week():.2f} USD.")


if __name__ == "__main__":
    main()
