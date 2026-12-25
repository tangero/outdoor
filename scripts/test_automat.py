"""Testy automatu bez sítě a bez placených volání: python -m unittest discover scripts"""

import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import automat_lib as lib  # noqa: E402
import hledane_modely  # noqa: E402
import hledanost  # noqa: E402
import monitor  # noqa: E402
import novinky  # noqa: E402
import partneri  # noqa: E402
import recenze  # noqa: E402
import trideni  # noqa: E402

DRAFT = {"title": "Hoka X: bota", "model": "Hoka X", "parametry": {}, "pro": "lehká", "proti": "drahá",
         "hodnoceni": 8, "zduvodneni_hodnoceni": "Lehká.", "pouzite_zdroje": [],
         "telo": "První věta. Druhá je špatně. Třetí věta."}
C = {"id": "1", "url": "https://www.tecnica.com/forge-2", "title": "Forge 2.0 GTX", "brand": "Tecnica",
     "model": "Tecnica Forge 2.0 GTX", "rubrika": "boty", "status": "vhodny"}


class Opravy(unittest.TestCase):
    def test_vymeni_a_smaze(self):
        out, n = recenze.apply_fixes(DRAFT, [
            {"pole": "telo", "puvodni": " Druhá je špatně.", "nove": ""},
            {"pole": "proti", "puvodni": "drahá", "nove": "těžká"}])
        self.assertEqual((n, out["telo"], out["proti"]), (2, "První věta. Třetí věta.", "těžká"))
        self.assertEqual(DRAFT["proti"], "drahá")

    def test_nejednoznacny_usek_preskoci(self):
        out, n = recenze.apply_fixes(DRAFT, [{"pole": "telo", "puvodni": "věta", "nove": "x"},
                                             {"pole": "telo", "puvodni": "není tu", "nove": "x"}])
        self.assertEqual((n, out), (0, DRAFT))

    def test_psani_a_oprava_maji_stejny_zacatek(self):
        """Jiný system, schéma nebo první blok by znamenaly placení podkladů za plnou cenu."""
        calls = []

        def fake(model, system, user, schema, label, **kw):
            calls.append((model, system, user[0], schema, kw))
            return {"recenze": DRAFT, "opravy": []} if label == "recenze-psani" else {"recenze": None, "opravy": []}
        prompt = recenze.writer_prompt(C, [{"druh": "vyrobce", "url": "u", "title": "t", "text": "x"}], [])
        with mock.patch.object(lib, "claude_json", fake):
            draft = recenze.write_review(C, prompt)
            self.assertEqual(recenze.fix_review(C, draft, [], prompt), DRAFT)
        self.assertEqual(calls[0], calls[1])
        self.assertIn("cache_control", calls[0][2])


class Obrazky(unittest.TestCase):
    def test_vetsi_verze_nahledu(self):
        self.assertIn("/w_1200/", lib.image_variants("https://dms.deckers.com/hoka/a/w_65/v1/x.png")[0])
        self.assertEqual(lib.image_variants("https://a.cz/x.jpg"), ["https://a.cz/x.jpg"])

    def test_jen_obrazky_modelu(self):
        page = {"og_images": ["https://a/logo.png", "https://a/hero.jpg"],
                "image_links": ["https://a/forge-2-0-gtx.jpg", "https://a/forge-3-0-gtx.jpg", "https://a/plasma.jpg"]}
        self.assertEqual(recenze.page_images(page, "Tecnica Forge 2.0 GTX", "Tecnica"),
                         ["https://a/hero.jpg", "https://a/forge-2-0-gtx.jpg"])

    def test_nova_adresa_vyrobce(self):
        hits = [{"title": "Forge 2.0 GTX test", "url": "https://blog.cz/forge-2-0-gtx"},
                {"title": "Forge 3.0 GTX", "url": "https://eu.tecnica.com/forge-3-0-gtx"},
                {"title": "Forge 2.0 GTX", "url": "https://eu.tecnica.com/blog/forge-2-0-gtx"},
                {"title": "Forge 2.0 GTX", "url": "https://eu.tecnica.com/p/forge-2-0-gtx"}]
        with mock.patch.object(lib, "tinyfish_search", return_value=hits):
            self.assertEqual(recenze.find_maker_url(C), "https://eu.tecnica.com/p/forge-2-0-gtx")

    def test_stejny_model(self):
        ok = [("Men's Forge 2.0 GORE-TEX | Tecnica", "Tecnica Forge 2.0 GTX"), ("Exos 58 Backpack", "Osprey Exos 58")]
        bad = [("Forge 3.0 GTX", "Tecnica Forge 2.0 GTX"), ("Moab 3 Mid", "Merrell Moab 3"),
               ("Aether 65", "Osprey Aether Pro 75"), ("Transalper 24", "Dynafit Transalper"),
               ("Kaha 3 Low GTX", "Hoka Kaha Low GTX")]
        for text, model in ok:
            self.assertTrue(recenze.same_model(text, model, model.split()[0]), text)
        for text, model in bad:
            self.assertFalse(recenze.same_model(text, model, model.split()[0]), text)

    def test_presmerovani_na_jiny_model(self):
        jiny = {"url": "https://www.tecnica.com/forge-3", "title": "Forge 3.0 GTX", "text": "forge gtx", "og_images": []}
        with mock.patch.object(lib, "fetch_pages", return_value={C["url"]: jiny}), \
                mock.patch.object(lib, "tinyfish_search", return_value=[]):
            self.assertEqual(recenze.maker_page(dict(C)), {})

    def test_vyrobce_neni_nezavisly(self):
        self.assertEqual(recenze.maker_domain("https://www.inov-8.com.mx/a"), "inov-8.com.mx")
        hits = [{"title": "x", "url": "https://us.tecnica.com/forge-2-0-gtx"}]
        with mock.patch.object(lib, "tinyfish_search", return_value=hits), \
                mock.patch.object(lib, "exa_search", return_value=[]), \
                mock.patch.object(lib, "fetch_pages", return_value={}) as fetch:
            self.assertEqual(recenze.independent_sources(C), [])
        fetch.assert_not_called()

    def test_bez_obrazku_se_neplati(self):
        c = dict(C)
        with mock.patch.object(recenze, "maker_page", return_value={}), \
                mock.patch.object(recenze, "find_image", return_value=""), \
                mock.patch.object(recenze, "independent_sources") as research, \
                mock.patch.object(lib, "claude_json") as claude:
            self.assertEqual(recenze.process(c, [], True), "chybí obrázek")
        research.assert_not_called()
        claude.assert_not_called()


class Novinky(unittest.TestCase):
    def test_podklad_jako_teren(self):
        for ok in ("Podešev drží na mokrém podkladu.", "Hodí se na kamenitý podklad i tvrdé podklady."):
            self.assertIsNone(novinky.META_RE.search(ok), ok)
        for bad in ("Cena v podkladech chybí.", "Podle dostupných podkladů váží 300 g.", "Text psala AI.",
                    "Podklady neuvádějí cenu."):
            self.assertIsNotNone(novinky.META_RE.search(bad), bad)


class Stany(unittest.TestCase):
    def test_rubrika_je_vsude(self):
        for r in lib.RUBRIKY:
            self.assertLessEqual(set(recenze.PARAMS_BY_RUBRIKA[r]),
                                 set(recenze.writer_schema(r)["properties"]["parametry"]["properties"]))
            self.assertIn(r, recenze.REQUIRED_BY_RUBRIKA)
            self.assertIn(r, trideni.SCHEMA["properties"]["kandidati"]["items"]["properties"]["rubrika"]["enum"])

    def test_znovu_jen_jednou(self):
        c = {"status": "zamitnuty", "category_hint": "stany", "strategy": "shopify", "trideno_at": "2026-11-04T09:00"}
        self.assertTrue(trideni.znovu_stany(c))
        self.assertTrue(trideni.znovu_stany({**c, "category_hint": "batohy", "title": "Telos Backpacking Tent"}))
        self.assertTrue(trideni.znovu_stany({**c, "category_hint": "batohy", "data": {"product_type": "Tarps & Shelters"}}))
        self.assertFalse(trideni.znovu_stany({**c, "stany_trideno": True}))
        self.assertFalse(trideni.znovu_stany({**c, "category_hint": "boty"}))

    def test_napoveda_rubriky(self):
        self.assertEqual(monitor.detect_category("Hubba Hubba LT 2-Person Backpacking Tent"), "stany")
        self.assertEqual(monitor.detect_category("Exos 58 Backpack"), "batohy")

    def test_stan_a_prislusenstvi(self):
        for t in ("Hubba Hubba™ LT 2-Person Tent", "X-Dome 1+ Tents", "Lunar Solo Tent", "Fly Creek HV UL2 TENTS",
                  "Single Wall Trekking Pole Tent"):
            self.assertTrue(monitor.TENT_RE.search(t) and not monitor.TENT_ACCESSORY_RE.search(t), t)
        for t in ("Elixir™ Tent Parts", "Tent Stakes", "Alto Bigfoot Footprint Tent Accessories"):
            self.assertTrue(monitor.TENT_ACCESSORY_RE.search(t), t)


class Hledanost(unittest.TestCase):
    def test_poradi(self):
        def k(model, brand, p):
            return {"id": model, "status": "vhodny", "rubrika": "boty", "model": model, "brand": brand, "priorita": p}
        fronta = {"items": [k("Keen Aaa", "Keen", 5), k("Hoka Bbb", "Hoka", 1), k("Hoka Ccc", "Hoka", 2),
                            k("Lowa Ddd", "Lowa", 3)]}
        data = {"modely": {"keen aaa": 0, "hoka bbb": 90, "hoka ccc": 260}}
        with mock.patch.object(lib, "load_json", return_value=data), \
                mock.patch.object(recenze, "recent_brands", return_value=set()), \
                mock.patch.object(recenze, "newest_by_rubric", return_value={}):
            poradi = [c["model"] for c in recenze.pick_candidates(fronta, 1, None)]
        self.assertEqual(poradi, ["Hoka Ccc", "Hoka Bbb", "Lowa Ddd", "Keen Aaa"])

    def test_varianty_a_interpunkce(self):
        r = hledanost.precti([{"text": "airzone trek 45 55", "closeVariants": ["air zone trek"],
                               "keywordMetrics": {"avgMonthlySearches": "70"}}, {"text": "neznámý"}])
        self.assertEqual(r[lib.dotaz_modelu("AirZone™ Trek 45:55")], 70)
        self.assertEqual((r["air zone trek"], r["neznámý"]), (70, 0))


class Spacaky(unittest.TestCase):
    def test_znovu_roztridit(self):
        def c(title, **kw):
            return {"status": "zamitnuty", "title": title, **kw}
        for t in ("Corus 32F/0C Down Quilt", "Hyperion 20F/-6C Sleeping Bag", "Péřový spacák Drafy", "SPACÁK VIKING 900"):
            self.assertTrue(trideni.znovu_spacaky(c(t)), t)
        for x in (c("Reactor Sleeping Bag Liner"), c("Lightweight Dry Bag"), c("Down Quilt", spacaky_trideno=True),
                  c("Down Quilt", strategy="drafts-import"), {**c("Down Quilt"), "status": "duplicitni"}):
            self.assertFalse(trideni.znovu_spacaky(x), x)

    def test_parametry_a_schema_sedi(self):
        for r in lib.RUBRIKY:
            self.assertEqual(set(recenze.PARAMS_BY_RUBRIKA[r]),
                             set(recenze.writer_schema(r)["properties"]["parametry"]["properties"]), r)
            self.assertIn(r, trideni.SCHEMA["properties"]["kandidati"]["items"]["properties"]["rubrika"]["enum"])

    def test_nula_a_mraz_projdou_do_clanku(self):
        draft = {**DRAFT, "model": "Warmpeace Viking 300", "title": "Warmpeace Viking 300: letní",
                 "parametry": {"vaha": 800.0, "komfort": 0, "limit": -5.0, "napln": "péří", "cuin": None}}
        c = {**C, "rubrika": "spacaky", "brand": "Warmpeace"}
        _, obsah, url = recenze.build_post(c, draft, "https://x.cz/a.jpg")
        self.assertIn("\nkomfort: 0\nlimit: -5\nnapln: péří\n", obsah)
        self.assertNotIn("cuin", obsah)
        self.assertEqual(url, "/spacaky/warmpeace-viking-300/")

    def test_ceske_znacky_hledaji_cesky(self):
        dotazy = []
        with mock.patch.object(lib, "tinyfish_search", side_effect=lambda q: dotazy.append(q) or []), \
                mock.patch.object(lib, "exa_search", return_value=[]):
            recenze.independent_sources({"model": "Warmpeace Viking 900", "brand": "Warmpeace",
                                         "url": "https://www.warmpeace.cz/x"})
        self.assertEqual(dotazy[0], "Warmpeace Viking 900 recenze")

    def test_vetsi_obrazky(self):
        self.assertEqual(lib.image_variants("https://www.warmpeace.cz/attach/generic/list/1-a.jpg")[0],
                         "https://www.warmpeace.cz/attach/generic/full/1-a.jpg")
        self.assertEqual(lib.image_variants("https://www.pinguin.cz/x/filename_1_m.jpg")[0],
                         "https://www.pinguin.cz/x/filename_1_l.jpg")


class PresneZdroje(unittest.TestCase):
    def test_jen_stejny_model(self):
        def t(text, model, brand):
            return recenze.names_exact_model(text, model, brand)
        self.assertFalse(t("The Anthracite 20 is a mummy bag. King's Canyon UL quilt, rated 45.", "Big Agnes Anthracite Quilt 45", "Big Agnes"))
        self.assertTrue(t("Big Agnes Anthracite Quilt 45° review", "Big Agnes Anthracite Quilt 45", "Big Agnes"))
        self.assertFalse(t("Recenze spacáku Warmpeace Viking 900", "Warmpeace Viking 300", "Warmpeace"))
        self.assertTrue(t("Péřový spacák VIKING 300 od Warmpeace", "Warmpeace Viking 300", "Warmpeace"))
        self.assertTrue(t("Tecnica Forge 2 hiking boot", "Tecnica Forge 2.0 GTX", "Tecnica"))
        self.assertFalse(t("Vesmír 3000 má zip", "Warmpeace Viking 300", "Warmpeace"))

    def test_zminky_o_podkladech(self):
        def n(telo):
            return [p["tvrzeni"] for p in recenze.meta_mentions({**DRAFT, "telo": telo})]
        self.assertEqual(n("Dobrý spacák. Cenu tohoto modelu v podkladech nemáme. Konec."),
                         ["Cenu tohoto modelu v podkladech nemáme."])
        self.assertEqual(len(n("V přehledu už recenzovaných produktů nemáme žádné spacáky.")), 1)
        self.assertEqual(n("Na mokrém podkladu drží, na kamenitých podkladech klouže."), [])
        self.assertEqual(n("Nejlehčí batoh v našem přehledu."), [])


class Powerbanky(unittest.TestCase):
    def test_zdroje_pousti_jen_powerbanky(self):
        zdroje = {s["name"]: re.compile(s["exclude_title"], re.I) for s in monitor.load_sources()
                  if s.get("category") == "powerbanky" and s.get("exclude_title")}
        ano = {"Nitecore": ["Nitecore Carbo 20 20,000mAh 65W Waterproof USB-C Power Bank"], "BioLite": ["Charge 80 PD", "Charge 100 Max"],
               "Goal Zero": ["Venture 35", "New Sherpa 100PD"], "Sunslice": ["Gravity 10 Extreme - 10'000 mAh"],
               "Xtorm": ["Rugged Solar Powerbank 10.000 mAh - 20W", "Xtreme Power Bank Rugged 20W - 10.000 mAh"]}
        ne = {"Nitecore": ["Nitecore NL2150 5000mAh Rechargeable 21700 Battery", "Nitecore UT27 MCT Headlamp with NB10000 Gen 4 Power Bank"],
              "BioLite": ["Luci Charge 150", "Charge 100 Max + Fast Charger"], "Goal Zero": ["Venture 35 (Open Box)", "Venture 35 + Nomad 10 Kit"],
              "Sunslice": ["TREKKER KIT: 12 Watts Solar Panel + 10000 mAh power bank + Cable", "Gravity 512Wh - 600W Portable Solar Power Generator"],
              "Xtorm": ["Power Bank Cyber 100W - 24.000 mAh", "Rugged Power Bank 10.000 mAh + Rugged USB-C PD 240W Cable"]}
        for znacka, nazvy in ano.items():
            for n in nazvy:
                self.assertFalse(zdroje[znacka].search(n), n)
        for znacka, nazvy in ne.items():
            for n in nazvy:
                self.assertTrue(zdroje[znacka].search(n), n)

    def test_klic_modelu(self):
        self.assertEqual(lib.model_key("Nitecore NB10000 Gen 4 Power Bank"), lib.model_key("Nitecore NB10000 Gen4"))
        self.assertNotEqual(lib.model_key("Nitecore NB10000 Gen 3"), lib.model_key("Nitecore NB10000 Gen 4"))

    def test_oddelovace_tisicu_ve_zdrojich(self):
        for t in ("Sunslice Gravity 10'000 mAh", "Sunslice Gravity 10 000 mAh", "Sunslice Gravity 10,000mAh"):
            self.assertTrue(recenze.names_exact_model(t, "Sunslice Gravity 10000", "Sunslice"), t)
        self.assertFalse(recenze.names_exact_model("Sunslice Gravity 20'000 mAh", "Sunslice Gravity 10000", "Sunslice"))

    def test_zkraceny_nazev_jen_mimo_powerbanky(self):
        import tempfile
        with tempfile.NamedTemporaryFile("w+", suffix=".yml", encoding="utf-8") as f:
            with mock.patch.object(recenze.lib, "PRODUCTS_PATH", f.name):
                recenze.append_product("Goal Zero Flip 12", "/powerbanky/goal-zero-flip-12/")
                recenze.append_product("Osprey Exos 48", "/batohy/osprey-exos-48/")
            text = open(f.name, encoding="utf-8").read()
        self.assertNotIn("- Goal Zero Flip\n", text)
        self.assertIn("- Osprey Exos\n", text)

    def test_obrazek_z_meta(self):
        html = '<div class="p"><a class="n" href="/x/">TYR <span>10000 mAh</span></a><meta itemprop="image" content="https://cdn.cz/a.jpg"></div>'
        zdroj = {"name": "Viking", "list_url": "https://a.cz/v/", "item_selector": "div.p", "title_selector": "a.n",
                 "link_selector": "a.n", "thumbnail_selector": "meta[itemprop=image]"}
        with mock.patch.object(monitor, "fetch_url", return_value=html):
            p = monitor.parse_scrape(zdroj, None)[0]
        self.assertEqual((p["thumbnail"], p["title"]), ("https://cdn.cz/a.jpg", "TYR 10000 mAh"))

    def test_katalogova_hmotnost_se_nepouzije(self):
        c = {**C, "data": {"grams": [204]}}
        self.assertIn("204", novinky.describe(c))
        self.assertNotIn("204", novinky.describe({**c, "rubrika": "powerbanky"}))


class HledaneModely(unittest.TestCase):
    def test_model_a_vlastnost(self):
        for t in ("warmpeace viking 300", "salomon x ultra 4 gtx", "husky boston 5", "sir joseph rimo iii 600",
                  "spacák sir joseph rimo 1000", "spacák solitaire 1000", "sunslice gravity 10000"):
            self.assertTrue(hledane_modely.je_model(t), t)
        for t in ("spacák do -10", "spacák do mínus 20", "batoh 40 l", "karimatka 140x200", "stan pro 2 osoby",
                  "4camping spacak", "powerbanka 20000", "swissten powerbanka 30000 mah", "karimatka 200cm", "péřový spacák"):
            self.assertFalse(hledane_modely.je_model(t), t)

    def test_varianty_jen_jednou(self):
        def d(text, kolik):
            return {"text": text, "keywordIdeaMetrics": {"avgMonthlySearches": str(kolik)}}
        r = hledane_modely.vyber([d("viking warmpeace 900", 260), d("warmpeace viking 900", 260),
                                  d("spacák warmpeace viking 900", 40), d("warmpeace viking 300", 390),
                                  d("yate mons 500", 0)], 10)
        self.assertEqual(r, {"warmpeace viking 300": 390, "viking warmpeace 900": 260})


class Partneri(unittest.TestCase):
    def test_vyber_z_feedu(self):
        def polozka(i, cena, stav, web="https://www.kronium.cz"):
            return (f"<entry><g:id>{i}</g:id><g:price>{cena}</g:price><g:availability>{stav}</g:availability>"
                    f"<g:link>{web}/x/prod_1.html</g:link><g:image_link>{web}/a.jpg</g:image_link></entry>")
        xml = ('<feed xmlns="http://www.w3.org/2005/Atom" xmlns:g="http://base.google.com/ns/1.0">'
               + polozka("A", "2599 CZK", "in stock") + polozka("B", "799 CZK", "out of stock")
               + polozka("C", "10 EUR", "in stock") + polozka("D", "5 CZK", "in stock", "https://jinam.cz") + "</feed>")
        partner = {"web": "https://www.kronium.cz/",
                   "produkty": [{"id": i, "nazev": i, "popis": ""} for i in "ABCDE"]}
        out = partneri.vyber(partner, partneri.precti_feed(xml.encode()), obrazek=lambda u, w: u)
        self.assertEqual([(p["id"], p["cena"]) for p in out], [("A", "2\u00a0599\u00a0Kč")])
        self.assertEqual(partneri.cena_text("999.90 CZK"), "999,90\u00a0Kč")
        self.assertEqual(partneri.cena_text("999.00 CZK"), "999\u00a0Kč")
        # Výpadek serveru s obrázky reklamu nevyprázdní
        znovu = partneri.vyber(partner, partneri.precti_feed(xml.encode()), out, lambda u, w: "")
        self.assertEqual(znovu, out)


if __name__ == "__main__":
    unittest.main()
