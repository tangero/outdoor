"""Testy automatu bez sítě a bez placených volání: python -m unittest discover scripts"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import automat_lib as lib  # noqa: E402
import novinky  # noqa: E402
import recenze  # noqa: E402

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


if __name__ == "__main__":
    unittest.main()
