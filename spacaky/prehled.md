---
layout: default
title: "Přehled spacáků"
permalink: /spacaky/prehled/
description: "Přehled recenzovaných spacáků v tabulce: komfortní a limitní teplota, náplň, hmotnost a hodnocení."
---

{% assign vse = site.posts | where_exp: "post", "post.categories contains 'spacaky'" | where_exp: "post", "post.model" %}
{% assign s_teplotou = vse | where_exp: "post", "post.komfort != nil" | sort: "komfort" %}
{% assign bez_teploty = vse | where_exp: "post", "post.komfort == nil" %}
{% assign posts = s_teplotou | concat: bez_teploty %}
<h1>Přehled spacáků</h1>
{% if posts.size == 0 %}
<p>Recenze spacáků právě připravujeme. Než přibudou, přečtěte si, <a href="/spacaky/">podle čeho spacák vybírat</a>.</p>
{% else %}
<p>Recenzované spacáky od nejteplejšího podle komfortní teploty. Modely, u kterých ji výrobce neuvádí, jsou na konci.</p>
<table>
  <thead>
    <tr>
      <th>Model (odkaz)</th>
      <th>Komfortní teplota (°C)</th>
      <th>Limitní teplota (°C)</th>
      <th>Náplň</th>
      <th>Hmotnost (g)</th>
      <th>Pro a proti</th>
      <th>Hodnocení</th>
    </tr>
  </thead>
  <tbody>
    {% for post in posts %}
    <tr>
      <td><a href="{{ post.url }}">{{ post.model }}</a></td>
      <td>{% if post.komfort %}{{ post.komfort | replace: "-", "−" | replace: ".", "," }}{% else %}neuvedena{% endif %}</td>
      <td>{% if post.limit %}{{ post.limit | replace: "-", "−" | replace: ".", "," }}{% else %}–{% endif %}</td>
      <td>{{ post.napln }}{% if post.cuin %}, {{ post.cuin }} cuin{% endif %}</td>
      <td>{{ post.vaha | default: "–" }}</td>
      <td>{{ post.pro }}<br>{{ post.proti }}</td>
      <td>{{ post.hodnoceni }}</td>
    </tr>
    {% endfor %}
  </tbody>
</table>
{% endif %}
