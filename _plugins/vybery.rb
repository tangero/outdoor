# Srovnávací stránky z parametrů recenzí („Batohy do 1 kg“, „Zimní karimatky“).
# Zadání je v _data/vybery.yml, šablona v _layouts/vyber.html. Odkazy na hotové stránky
# jsou v site.data["vybery_hotove"] (rubriky, /srovnani/, llms.txt).
require_relative "katalog"

module Jekyll
  class Vybery < Katalog
    priority :low

    MINIMUM = 5
    Varianta = Struct.new(:data, :url, :date)
    TIPY = { "hodnoceni" => "Nejlépe hodnocen%s", "vaha" => "Nejlehčí", "r" => "Nejteplejší", "komfort" => "Nejteplejší" }.freeze
    # Koncovka podle rodu: nejlépe hodnocený batoh, hodnocená karimatka, hodnocené boty
    KONCOVKY = { "karimatky" => "á", "powerbanky" => "á", "boty" => "é" }.freeze

    def generate(site)
      nastaveni = Array(site.data["rubriky"]).to_h { |r| [r["name"], r] }
      hotove = Array(site.data["vybery"]).filter_map do |v|
        clanky = site.posts.docs.select { |p| p.data["model"] && rubrika(p) == v["rubrika"] }
                     .flat_map { |p| varianty(p) }.select { |p| vyhovuje?(p, v["podminky"]) && !Array(v["vynechat"]).include?(p.url) }
                     .sort_by { |p| -p.date.to_i }.uniq { |p| p.data["model"] }
        next if clanky.size < MINIMUM

        stranka(site, v, nastaveni.fetch(v["rubrika"]), clanky)
      end
      site.data["vybery_hotove"] = hotove
      nastaveni.each_value { |rub| rub["doporucene"] = doporucene(site, rub) if rub["doporuceni"] }
    end

    private

    # Doporučení nahoře v rubrice: pro každé použití nejlépe hodnocený model, žádný dvakrát.
    def doporucene(site, rub)
      clanky = site.posts.docs.select { |p| p.data["model"] && rubrika(p) == rub["name"] }.flat_map { |p| varianty(p) }
      pouzite = []
      rub["doporuceni"].filter_map do |v|
        p = clanky.select { |q| vyhovuje?(q, v["podminky"]) && !Array(v["vynechat"]).include?(q.url) && !pouzite.include?(q.url) }
                  .min_by { |q| poradi(q, "hodnoceni") }
        next unless p

        pouzite << p.url
        { "nazev" => v["nazev"], "model" => p.data["model"], "url" => p.url, "popis" => popis_tipu(p, rub["name"]), "pro" => p.data["pro"] }
      end
    end

    # Recenze dvou velikostí („vaha: 900 (Aeon 27), 1100 (Aeon 35)“) se posuzuje po velikostech:
    # objem je poslední číslo v závorce, název odpovídající část pole `model`.
    def varianty(p)
      hmotnosti = p.data["vaha"].to_s.scan(/(\d+)\s*\(([^)]*)\)/)
      return [p] if hmotnosti.size < 2

      hmotnosti.map do |vaha, popisek|
        objem = popisek[/(\d+)\D*\z/, 1]
        model = p.data["model"].to_s.split(",").map(&:strip).find { |m| objem && m.match?(/\b#{objem}\b/) }
        return [p] unless model

        znacka = p.data["znacka"].to_s
        model = "#{znacka} #{model}" unless znacka.empty? || model.downcase.start_with?(znacka.downcase)
        titulek = [model, nazev_a_podtitulek(p).last].compact.join(": ")
        Varianta.new(p.data.merge("vaha" => vaha.to_i, "objem" => objem.to_i, "model" => model, "title" => titulek),
                     p.url, p.date)
      end
    end

    def vyhovuje?(p, podminky)
      d = p.data
      podminky.all? do |klic, mez|
        case klic
        when "vaha_do" then (v = cislo(d["vaha"])) && v < mez # stejně jako filtry v katalogu
        when "objem_od" then (v = cislo(d["objem"])) && v >= mez
        when "objem_do" then (v = cislo(d["objem"])) && v <= mez
        when "r_nad" then (v = cislo(d["R-faktor"])) && v > mez
        when "komfort_do" then (v = teplota(d["komfort"])) && v <= mez
        when "komfort_od" then (v = teplota(d["komfort"])) && v >= mez
        when "kapacita_od" then (v = cislo(d["kapacita"])) && v >= mez
        when "kapacita_do" then (v = cislo(d["kapacita"])) && v <= mez
        when "energie_do"
          # Pojistka: naměřená (využitelná) energie je nižší než jmenovitá, proto kontrola i z kapacity při 3,7 V.
          (v = cislo(d["energie"])) && v <= mez && (cislo(d["kapacita"]) || 0) * 3.7 / 1000 <= mez
        when "sex", "tvar", "typ", "napln" then d[klic].to_s.downcase == mez
        else raise "Neznámá podmínka výběru: #{klic}"
        end
      end
    end

    # Klíč řazení: nejlepší první, při shodě lehčí a pak podle názvu.
    def poradi(p, podle)
      d = p.data
      hlavni = case podle
               when "vaha", "objem", "kapacita" then cislo(d[podle]) || Float::INFINITY
               when "r" then -(cislo(d["R-faktor"]) || 0)
               when "komfort" then teplota(d["komfort"]) || Float::INFINITY
               when "hodnoceni" then -(cislo(d["hodnoceni"]) || 0)
               else raise "Neznámé řazení výběru: #{podle}"
               end
      # U bot hmotnost neporovnáváme (někde pár, někde jedna bota).
      druhy = PODLE_HMOTNOSTI.include?(rubrika(p)) ? cislo(d["vaha"]) || Float::INFINITY : 0
      [hlavni, druhy, d["model"].to_s]
    end

    def tipy(v, clanky)
      vybrane = []
      konc = KONCOVKY.fetch(v["rubrika"], "ý")
      stitek = ->(podle) { TIPY.fetch(podle).sub("%s", konc) }
      Array(v["tipy"]).each do |podle|
        p = clanky.min_by { |q| poradi(q, podle) }
        uz = vybrane.find { |t| t[:clanek].equal?(p) }
        if uz then uz[:duvod] += " a #{stitek.(podle).downcase}"
        else vybrane << { clanek: p, duvod: stitek.(podle) }
        end
      end
      clanky.sort_by { |q| poradi(q, "hodnoceni") }.each do |q|
        break if vybrane.size >= 3
        vybrane << { clanek: q, duvod: "Také vysoko hodnocen#{konc}" } if vybrane.none? { |t| t[:clanek].equal?(q) }
      end
      vybrane.map do |t|
        d = t[:clanek].data
        { "duvod" => t[:duvod], "model" => d["model"], "url" => t[:clanek].url, "thumbnail" => d["thumbnail"].to_s,
          "popis" => popis_tipu(t[:clanek], v["rubrika"]), "pro" => d["pro"], "proti" => d["proti"] }
      end
    end

    # U bot stačí první dvě určení, výška je v nadpisu stránky.
    def popis_tipu(p, rub)
      return popis(p, rub) unless rub == "boty"
      [urceni(p.data["urceni"]), "#{desetinne(p.data['hodnoceni'])}/10"].compact.join(" · ")
    end

    def stranka(site, v, rub, clanky)
      url = "/#{v['rubrika']}/#{v['slug']}/"
      serazene = clanky.sort_by { |p| poradi(p, v["razeni"]) }
      s = PageWithoutAFile.new(site, site.source, url, "index.html")
      s.content = ""
      s.data.merge!(
        "layout" => "vyber", "title" => v["title"], "description" => v["description"], "permalink" => url,
        "vyber_rubrika" => v["rubrika"], "rubrika_nazev" => rub["title"], "uvod" => v["uvod"], "rada" => v["rada"],
        "pocet_text" => "#{clanky.size} #{tvar_slova(clanky.size, 'model', 'modely', 'modelů')}",
        "tipy" => tipy(v, clanky),
        "sloupce" => Array(rub["sloupce"]).map { |k| { "klic" => k, "nazev" => NAZVY_SLOUPCU.fetch(k, k) } },
        "radky" => serazene.each_with_index.map { |p, i| radek(v["rubrika"], p, i) },
        "last_modified_at" => clanky.map(&:date).max
      )
      site.pages << s
      { "rubrika" => v["rubrika"], "url" => url, "nazev" => v["kratce"], "title" => v["title"], "pocet" => clanky.size,
        "description" => v["description"], "pocet_text" => s.data["pocet_text"] }
    end
  end
end
