#!/usr/bin/env python3
"""Ceny, fotky a dostupnost reklamních produktů partnerů (zadání v _data/partneri.yml).

Čte produktový feed ve formátu Google Merchant a zapíše _data/partneri_produkty.json. Vyprodaný
nebo chybějící produkt se vynechá. Když feed nejde stáhnout nebo je podezřele malý, zůstanou
poslední známá data a skript skončí chybou (workflow kvůli ní nespadne, jen ji ukáže).
"""
import os
import re
import sys
import xml.etree.ElementTree as ET
from urllib.parse import urlparse

import requests
import yaml

import automat_lib as lib

ZADANI = os.path.join("_data", "partneri.yml")
VYSTUP = os.path.join("_data", "partneri_produkty.json")
MIN_POLOZEK = 50  # menší feed je nejspíš useknutý


def precti_feed(xml: bytes) -> dict[str, dict]:
    """Položky feedu podle g:id; u opakovaných polí platí první hodnota."""
    out = {}
    for e in ET.fromstring(xml).iter():
        if e.tag.split("}")[-1] not in ("entry", "item"):
            continue
        d = {}
        for c in e:
            d.setdefault(c.tag.split("}")[-1], " ".join((c.text or c.get("href") or "").split()))
        if d.get("id"):
            out[d["id"]] = d
    return out


def na_webu(url: str, web: str) -> bool:
    u = urlparse(url)
    return u.scheme == "https" and u.netloc == urlparse(web).netloc


def nahled(url: str, web: str) -> str:
    """Malý náhled z e-shopu (240 px, kolem 10 kB), jinak původní fotka."""
    cista = url.split("?")[0]
    maly = cista.replace("/images/uploads/", "/images/thumbs/3/")
    for u in dict.fromkeys((maly, cista)):
        try:
            r = requests.head(u, headers={"User-Agent": lib.USER_AGENT}, timeout=15)
            if na_webu(u, web) and r.status_code == 200 and r.headers.get("Content-Type", "").startswith("image/"):
                return u
        except requests.RequestException:
            continue
    return ""


def cena_text(cena: str) -> str:
    """„2599 CZK“ → „2 599 Kč“, „999.90 CZK“ → „999,90 Kč“; jiná měna → prázdné."""
    m = re.match(r"(\d+)(?:[.,](\d{1,2}))?\s*CZK$", cena)
    if not m:
        return ""
    halere = (m[2] or "").ljust(2, "0")
    return f"{int(m[1]):,}".replace(",", "\u00a0") + (f",{halere}" if int(halere) else "") + "\u00a0Kč"


def vyber(partner: dict, feed: dict[str, dict], drive: list[dict] = (), obrazek=nahled) -> list[dict]:
    fotky = {p["id"]: p["obrazek"] for p in drive}  # při výpadku obrázků platí poslední známá fotka
    produkty = []
    for p in partner["produkty"]:
        d = feed.get(p["id"], {})
        cena = cena_text(d.get("price", ""))
        if d.get("availability", "").replace("_", " ") != "in stock" or not cena or not na_webu(d.get("link", ""), partner["web"]):
            print(f"   – {p['id']}: není skladem nebo chybí ve feedu, vynechávám")
            continue
        foto = obrazek(d.get("image_link", ""), partner["web"]) or fotky.get(p["id"], "")
        if not foto:
            print(f"   – {p['id']}: bez obrázku, vynechávám")
            continue
        produkty.append({"id": p["id"], "nazev": p["nazev"], "popis": p["popis"], "url": d["link"].split("?")[0],
                         "obrazek": foto, "cena": cena})
    return produkty


def main() -> None:
    with open(ZADANI, encoding="utf-8") as f:
        partneri = yaml.safe_load(f) or []
    data = lib.load_json(VYSTUP, {})
    chyby = 0
    for partner in partneri:
        if not partner.get("aktivni"):
            continue
        try:
            r = requests.get(partner["feed"], headers={"User-Agent": lib.USER_AGENT}, timeout=90)
            r.raise_for_status()
            feed = precti_feed(r.content)
            if len(feed) < MIN_POLOZEK:
                raise ValueError(f"feed má jen {len(feed)} položek")
        except (requests.RequestException, ET.ParseError, ValueError) as e:
            print(f"::warning::Feed {partner['nazev']} se nepodařilo načíst, nechávám poslední data: {e}")
            chyby += 1
            continue
        data[partner["klic"]] = vyber(partner, feed, data.get(partner["klic"], []))
        print(f"✅ {partner['nazev']}: {len(data[partner['klic']])} z {len(partner['produkty'])} produktů")
    lib.save_json(VYSTUP, data)
    sys.exit(1 if chyby else 0)


if __name__ == "__main__":
    main()
