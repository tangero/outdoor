---
layout: default
title: "Přehled powerbank"
permalink: /powerbanky/prehled/
description: "Přehled recenzovaných powerbank v tabulce: kapacita, energie ve Wh, výkon, porty, krytí, hmotnost a hodnocení."
---

{% assign posts = site.posts | where_exp: "post", "post.categories contains 'powerbanky'" | where_exp: "post", "post.model" | sort: "kapacita" %}
<h1>Přehled powerbank</h1>
{% if posts.size == 0 %}
<p>Recenze powerbank právě připravujeme. Než přibudou, přečtěte si, <a href="/powerbanky/">podle čeho powerbanku vybírat</a>.</p>
{% else %}
<p>Recenzované powerbanky od nejmenší kapacity. Do letadla smí jen modely do 100 Wh; kde výrobce energii neuvádí, najdete pomlčku.</p>
<table>
  <thead>
    <tr>
      <th>Model (odkaz)</th>
      <th>Kapacita (mAh)</th>
      <th>Energie (Wh)</th>
      <th>Výkon (W)</th>
      <th>Porty</th>
      <th>Krytí</th>
      <th>Hmotnost (g)</th>
      <th>Pro a proti</th>
      <th>Hodnocení</th>
    </tr>
  </thead>
  <tbody>
    {% for post in posts %}
    <tr>
      <td><a href="{{ post.url }}">{{ post.model }}</a></td>
      <td>{{ post.kapacita }}</td>
      <td>{{ post.energie | default: "–" | replace: ".", "," }}</td>
      <td>{{ post.vykon | default: "–" | replace: ".", "," }}</td>
      <td>{{ post.porty | default: "–" }}</td>
      <td>{{ post.kryti | default: "–" }}</td>
      <td>{{ post.vaha | default: "–" }}</td>
      <td>{{ post.pro }}<br>{{ post.proti }}</td>
      <td>{{ post.hodnoceni }}</td>
    </tr>
    {% endfor %}
  </tbody>
</table>
{% endif %}
