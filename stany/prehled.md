---
layout: default
title: "Přehled stanů"
permalink: /stany/prehled/
description: "Přehled recenzovaných stanů v tabulce: počet osob, hmotnost, konstrukce, vodní sloupec a hodnocení."
---

{% assign posts = site.posts | where_exp: "post", "post.categories contains 'stany'" | where_exp: "post", "post.model" | sort: "vaha" %}
<h1>Přehled stanů</h1>
{% if posts.size == 0 %}
<p>Recenze stanů zatím nemáme. Než přibudou, přečtěte si <a href="/stany/">podle čeho stan vybírat</a>.</p>
{% else %}
<p>Recenzované stany od nejlehčího.</p>
<table>
  <thead>
    <tr>
      <th>Model (odkaz)</th>
      <th>Osob</th>
      <th>Celková hmotnost (g)</th>
      <th>Konstrukce</th>
      <th>Vodní sloupec (mm)</th>
      <th>Pro a proti</th>
      <th>Hodnocení</th>
    </tr>
  </thead>
  <tbody>
    {% for post in posts %}
    <tr>
      <td><a href="{{ post.url }}">{{ post.model }}</a></td>
      <td>{{ post.osoby }}</td>
      <td>{% if post.vaha %}{{ post.vaha }}{% elsif post.vaha_min %}neuvedena, minimální {{ post.vaha_min }}{% else %}–{% endif %}</td>
      <td>{{ post.konstrukce }}</td>
      <td>{{ post.vodni_sloupec }}</td>
      <td>{{ post.pro }}<br>{{ post.proti }}</td>
      <td>{{ post.hodnoceni }}</td>
    </tr>
    {% endfor %}
  </tbody>
</table>
{% endif %}
