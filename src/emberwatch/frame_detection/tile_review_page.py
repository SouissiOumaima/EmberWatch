"""Page to review mined hard-negative tiles, one group at a time: keep or remove.

Same design as the gallery validation page: the tile rows are embedded exactly as they are in
revue_tuiles.csv, nothing is pre-selected, answers are kept in the browser (localStorage when
available) and downloaded as a revue_tuiles.csv with the same columns. A decision applies to
all tiles of a group (the same cloud, glare or smoke over a few frames).
"""

from __future__ import annotations

import hashlib
import json

import pandas as pd

from emberwatch.frame_detection.hard_negative_mining import DECISIONS, TILE_COLUMNS


def review_groups(tiles: pd.DataFrame) -> list[dict]:
    """Groups of tile rows (as CSV strings) with the box drawn relative to each tile."""
    out = []
    for gid, rows in tiles.groupby("group_id", sort=False):
        items = []
        for _, r in rows.iterrows():
            size, x0, y0 = float(r["tile_size"]), float(r["tile_x0"]), float(r["tile_y0"])
            box = [
                (float(r["x1"]) - x0) / size,
                (float(r["y1"]) - y0) / size,
                (float(r["x2"]) - x0) / size,
                (float(r["y2"]) - y0) / size,
            ]
            items.append(
                {
                    "row": {c: "" if pd.isna(r[c]) else str(r[c]) for c in TILE_COLUMNS},
                    "box": [min(max(v, 0.0), 1.0) for v in box],
                }
            )
        out.append({"group_id": gid, "tiles": items})
    return out


def storage_key(tiles: pd.DataFrame) -> str:
    digest = hashlib.sha1("|".join(tiles["tile_id"]).encode("utf-8")).hexdigest()[:12]
    return f"emberwatch-tile-review-{digest}"


def review_page(tiles: pd.DataFrame) -> str:
    data = {
        "columns": list(TILE_COLUMNS),
        "decisions": list(DECISIONS),
        "storageKey": storage_key(tiles),
        "groups": review_groups(tiles),
    }
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\!--")
    return TEMPLATE.replace("__DATA__", payload)


TEMPLATE = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<title>EmberWatch - revue des tuiles négatives</title>
<style>
  body { font-family: system-ui, sans-serif; margin: 0; color: #222; background: #f6f6f6; }
  header { position: sticky; top: 0; background: #fff; border-bottom: 1px solid #ddd;
           padding: .5rem 1.5rem; display: flex; gap: 1rem; align-items: center;
           flex-wrap: wrap; z-index: 2; }
  header h1 { font-size: 1.05rem; margin: 0; }
  #counter { font-size: 1.3rem; font-weight: 700; }
  #warn { color: #a00; }
  main { padding: 1rem 1.5rem; max-width: 1400px; margin: auto; }
  .help { background: #fff7e6; border: 1px solid #f0c36d; padding: .5rem .8rem;
          border-radius: 6px; }
  .actions { display: flex; gap: .6rem; margin: .8rem 0; flex-wrap: wrap; align-items: center; }
  .actions button { padding: .6rem 1.1rem; font-size: 1rem; cursor: pointer;
                    border: 1px solid #aaa; background: #fff; border-radius: 6px; }
  .actions button.chosen { background: #1f7a1f; color: #fff; border-color: #1f7a1f; }
  .actions button.chosen.retirer { background: #a00; border-color: #a00; }
  kbd { font-weight: 700; background: #eee; color: #222; border-radius: 3px;
        padding: 0 .3rem; margin-right: .3rem; }
  #download { background: #1a4fa0; color: #fff; border: none; border-radius: 6px;
              padding: .45rem .9rem; cursor: pointer; }
  .tiles { display: flex; flex-wrap: wrap; gap: .6rem; }
  .tiles figure { margin: 0; background: #fff; border: 1px solid #ccc; padding: .3rem;
                  font-size: .78rem; }
  .tile { position: relative; width: 420px; height: 420px; }
  .tile img { width: 100%; height: 100%; display: block; }
  .tile .box { position: absolute; border: 2px dashed red; box-sizing: border-box; }
  .dots { display: flex; flex-wrap: wrap; gap: 3px; margin-top: .6rem; }
  .dots button { width: 2.2rem; font-size: .65rem; padding: .1rem 0; cursor: pointer;
                 border: 1px solid #bbb; background: #fff; }
  .dots button.garder { background: #cfe8cf; }
  .dots button.retirer { background: #f3c4c4; }
  .dots button.current { outline: 2px solid #1a4fa0; }
</style>
</head>
<body>
<header>
  <h1>Revue des tuiles négatives (lot 2.8)</h1>
  <span id="counter"></span>
  <span id="answered"></span>
  <button id="download" type="button">Télécharger mes réponses</button>
  <span id="warn"></span>
</header>
<main>
  <div class="help">Ces tuiles serviront d'exemples <b>sans fumée</b> pour réentraîner le
    détecteur. <b>Retirer</b> le groupe s'il montre de la vraie fumée (ou si tu as un doute),
    sinon <b>garder</b>. La boîte rouge pointillée montre la détection ; elle n'est pas dans
    l'image enregistrée.</div>
  <h2 id="title"></h2>
  <div id="meta"></div>
  <div class="actions">
    <button type="button" data-d="garder"><kbd>1</kbd>Garder (pas de fumée)</button>
    <button type="button" data-d="retirer" class="retirer"><kbd>2</kbd>Retirer</button>
    <button type="button" id="prev">← Précédent</button>
    <button type="button" id="next">Suivant →</button>
    <button type="button" id="clear">Effacer ma réponse</button>
    <span id="current"></span>
  </div>
  <div class="tiles" id="tiles"></div>
  <div class="dots" id="dots"></div>
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
(function () {
  "use strict";
  var DATA = JSON.parse(document.getElementById("data").textContent);
  var groups = DATA.groups, n = groups.length, known = {};
  DATA.decisions.forEach(function (d) { known[d] = true; });
  var answers = {}, idx = 0, storageOk = true;
  if (n === 0) {
    document.getElementById("title").textContent = "Aucune tuile à revoir.";
    return;
  }

  // decisions already in the CSV are the reviewer's own; nothing else is pre-selected
  groups.forEach(function (g) {
    var v = (g.tiles[0].row.decision || "").trim();
    if (known[v]) answers[g.group_id] = v;
  });
  try {
    var saved = JSON.parse(window.localStorage.getItem(DATA.storageKey) || "null");
    if (saved && saved.answers) {
      Object.keys(saved.answers).forEach(function (k) {
        if (known[saved.answers[k]]) answers[k] = saved.answers[k];
      });
      if (typeof saved.idx === "number" && saved.idx >= 0 && saved.idx < n) idx = saved.idx;
    }
  } catch (e) { storageOk = false; }

  function save() {
    try {
      window.localStorage.setItem(DATA.storageKey, JSON.stringify({ answers: answers, idx: idx }));
    } catch (e) { storageOk = false; }
    document.getElementById("warn").textContent = storageOk ? "" :
      "Sauvegarde automatique indisponible : télécharge tes réponses avant de fermer.";
  }
  function minutes(s) {
    var m = Math.round(Number(s) / 60);
    return (m > 0 ? "+" : m < 0 ? "−" : "") + Math.abs(m) + " min";
  }
  function el(tag, text, cls) {
    var e = document.createElement(tag);
    if (text !== undefined) e.textContent = text;
    if (cls) e.className = cls;
    return e;
  }
  function nAnswered() {
    return groups.filter(function (g) { return answers[g.group_id]; }).length;
  }
  var buttons = Array.prototype.slice.call(document.querySelectorAll("[data-d]"));
  buttons.forEach(function (b) {
    b.addEventListener("click", function () { choose(b.getAttribute("data-d")); });
  });
  var dotsDiv = document.getElementById("dots");
  groups.forEach(function (g, i) {
    var b = el("button", String(i + 1));
    b.type = "button";
    b.title = g.group_id;
    b.addEventListener("click", function () { go(i); });
    dotsDiv.appendChild(b);
  });

  function render() {
    var g = groups[idx], first = g.tiles[0].row, chosen = answers[g.group_id] || "";
    document.getElementById("counter").textContent = (idx + 1) + " / " + n;
    document.getElementById("answered").textContent = nAnswered() + " réponse(s) sur " + n;
    document.getElementById("title").textContent = g.group_id;
    document.getElementById("meta").textContent = "Séquence " + first.sequence_id +
      " - caméra " + first.camera_id + " - " + g.tiles.length + " tuile(s)";
    document.getElementById("current").textContent =
      chosen ? "Ta réponse : " + chosen : "Pas encore de réponse";
    buttons.forEach(function (b) {
      b.classList.toggle("chosen", b.getAttribute("data-d") === chosen);
    });
    Array.prototype.forEach.call(dotsDiv.children, function (b, i) {
      var a = answers[groups[i].group_id] || "";
      b.classList.toggle("garder", a === "garder");
      b.classList.toggle("retirer", a === "retirer");
      b.classList.toggle("current", i === idx);
    });
    var tiles = document.getElementById("tiles");
    tiles.textContent = "";
    g.tiles.forEach(function (t) {
      var f = el("figure"), wrap = el("div", undefined, "tile"), im = el("img");
      var box = el("div", undefined, "box"), r = t.row;
      im.src = r.tile;
      im.alt = r.tile_id;
      box.style.left = (t.box[0] * 100) + "%";
      box.style.top = (t.box[1] * 100) + "%";
      box.style.width = ((t.box[2] - t.box[0]) * 100) + "%";
      box.style.height = ((t.box[3] - t.box[1]) * 100) + "%";
      wrap.appendChild(im);
      wrap.appendChild(box);
      f.appendChild(wrap);
      f.appendChild(el("figcaption", minutes(r.offset_s) + " avant l'ignition - " +
        r.heure_locale + " - score " + Number(r.score).toFixed(2)));
      tiles.appendChild(f);
    });
    document.getElementById("prev").disabled = idx === 0;
    document.getElementById("next").disabled = idx === n - 1;
  }
  function go(i) {
    idx = Math.max(0, Math.min(n - 1, i));
    save();
    render();
    window.scrollTo(0, 0);
  }
  function choose(d) {
    if (!known[d]) return;
    answers[groups[idx].group_id] = d;
    if (idx < n - 1) { go(idx + 1); } else { save(); render(); }
  }
  document.getElementById("prev").addEventListener("click", function () { go(idx - 1); });
  document.getElementById("next").addEventListener("click", function () { go(idx + 1); });
  document.getElementById("clear").addEventListener("click", function () {
    delete answers[groups[idx].group_id];
    save();
    render();
  });
  document.addEventListener("keydown", function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    var k = e.key.toLowerCase();
    if (k === "1" || k === "g") { e.preventDefault(); choose("garder"); }
    else if (k === "2" || k === "r") { e.preventDefault(); choose("retirer"); }
    else if (e.key === "ArrowLeft") { go(idx - 1); }
    else if (e.key === "ArrowRight") { go(idx + 1); }
  });
  function csvField(v) {
    v = v === undefined || v === null ? "" : String(v);
    return /[",\n\r]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v;
  }
  document.getElementById("download").addEventListener("click", function () {
    var lines = [DATA.columns.map(csvField).join(",")];
    groups.forEach(function (g) {
      g.tiles.forEach(function (t) {
        lines.push(DATA.columns.map(function (c) {
          return csvField(c === "decision" ? (answers[g.group_id] || "") : t.row[c]);
        }).join(","));
      });
    });
    var blob = new Blob(["﻿" + lines.join("\n") + "\n"], { type: "text/csv;charset=utf-8" });
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "revue_tuiles.csv";
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  });
  save();
  render();
})();
</script>
</body>
</html>
"""
