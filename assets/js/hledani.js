/* Hledání v hlavičce: lunr a index celého webu (přes 1 MB textu) se načtou až při použití.
   Kliknutí do pole soubory jen přednačte, index se sestaví až po odeslání, aby psaní neškubalo.
   Po načtení nahradí `lunr_search` skutečná funkce z lunrsearchengine.js. */
(function () {
    var pole = document.getElementById('lunrsearch');
    if (!pole) return;
    var formular = pole.form;
    var vysledky = document.getElementById('lunrsearchresults');
    var skripty = [formular.getAttribute('data-lunr'), formular.getAttribute('data-index')];
    var prednacteno = false;
    var nacitani = null;
    var posledni = '';

    // Ven z mobilního menu: po jeho zavření by výsledky nebyly vidět.
    vysledky.innerHTML = '';
    document.body.appendChild(vysledky);

    function prednacti() {
        if (prednacteno) return;
        prednacteno = true;
        skripty.forEach(function (src) {
            var l = document.createElement('link');
            l.rel = 'preload';
            l.as = 'script';
            l.href = src;
            document.head.appendChild(l);
        });
    }

    function nacti(src) {
        return new Promise(function (hotovo, chyba) {
            var s = document.createElement('script');
            s.src = src;
            s.onload = hotovo;
            s.onerror = function () { s.remove(); chyba(new Error(src)); };
            document.body.appendChild(s);
        });
    }

    function stav(text) {
        vysledky.innerHTML = '<p class="hl-hledani__stav" role="status"></p>';
        vysledky.firstChild.textContent = text;
        vysledky.style.display = '';
    }

    window.lunr_search = function (dotaz) {
        posledni = dotaz;
        if (nacitani) return false;
        stav('Hledám…');
        nacitani = nacti(skripty[0]).then(function () { return nacti(skripty[1]); }).then(function () {
            window.lunr_search(posledni);
        }, function () {
            nacitani = null; // další odeslání to zkusí znovu
            stav('Hledání se nepodařilo načíst. Zkuste to prosím znovu.');
        });
        return false;
    };

    pole.addEventListener('focus', prednacti);
})();
