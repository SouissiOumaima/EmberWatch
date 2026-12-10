"""Interactive page to validate the gallery sample, one group at a time (no server needed).

The page embeds the sample rows exactly as they are in validation_sample.csv, plus display
details (crops with their time to ignition, the full frame of the best box). Answers are kept in
the browser (localStorage, when available) and downloaded as a validation_sample.csv with the
same columns, which `gallery_validation.py agreement` reads directly. Nothing is pre-selected.
"""

from __future__ import annotations

import hashlib
import json

import pandas as pd

from emberwatch.frame_detection.gallery_validation import (
    REAL_SMOKE,
    SAMPLE_COLUMNS,
    UNSURE,
    VALIDATION_CODES,
)

# keyboard shortcut of each code, in VALIDATION_CODES order: 1-9 for M4, 0, "-"
SHORTCUTS = (*[str(i) for i in range(1, 10)], "0", "-")
LABELS = {
    "cloud": "nuage",
    "fog_low_cloud": "brouillard / nuage bas",
    "haze": "brume / voile",
    "dust": "poussière",
    "sun_glare": "reflet / éblouissement",
    "lens_obstruction": "objectif obstrué",
    "industrial_agricultural_smoke": "fumée industrielle / agricole",
    "vehicle_dust": "poussière de véhicule",
    "other": "autre",
    REAL_SMOKE: "vraie fumée (pas une fausse alarme)",
    UNSURE: "incertain",
}


def page_groups(
    sample: pd.DataFrame, table: pd.DataFrame, frames_href: str, width: int, height: int
) -> list[dict]:
    """Rows of the sample (as CSV strings) with the details shown on the page."""
    boxes = table.assign(
        offset_s=pd.to_numeric(table["offset_s"]), score=pd.to_numeric(table["score"])
    )
    out = []
    for _, row in sample.iterrows():
        b = boxes[boxes["groupe_id"] == row["group_id"]].sort_values("frame")
        best = b.sort_values("score", ascending=False).iloc[0]
        coords = [float(best[c]) for c in ("x1", "y1", "x2", "y2")]
        out.append(
            {
                "row": {c: "" if pd.isna(row[c]) else str(row[c]) for c in SAMPLE_COLUMNS},
                "boxes": [
                    {
                        "crop": r.crop,
                        "offset_s": int(r.offset_s),
                        "heure": r.heure_locale,
                        "score": round(float(r.score), 2),
                    }
                    for r in b.itertuples(index=False)
                ],
                "frame": {
                    "src": f"{frames_href}/{best['sequence_id']}/{best['frame']}",
                    "box": [
                        coords[0] / width,
                        coords[1] / height,
                        coords[2] / width,
                        coords[3] / height,
                    ],
                    "heure": best["heure_locale"],
                    "offset_s": int(best["offset_s"]),
                    "score": round(float(best["score"]), 2),
                },
            }
        )
    return out


def storage_key(sample: pd.DataFrame) -> str:
    """localStorage key tied to the sample, so another sample never reuses old answers."""
    digest = hashlib.sha1("|".join(sample["group_id"]).encode("utf-8")).hexdigest()[:12]
    return f"emberwatch-fp-validation-{digest}"


def validation_page(
    sample: pd.DataFrame, table: pd.DataFrame, frames_href: str, width: int, height: int
) -> str:
    data = {
        "columns": list(SAMPLE_COLUMNS),
        "codes": [
            {"code": c, "key": k, "label": LABELS[c]}
            for c, k in zip(VALIDATION_CODES, SHORTCUTS, strict=True)
        ],
        "storageKey": storage_key(sample),
        "groups": page_groups(sample, table, frames_href, width, height),
    }
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\!--")
    return TEMPLATE.replace("__DATA__", payload)


TEMPLATE = r"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<title>EmberWatch - validation des faux positifs</title>
<style>
  body { font-family: system-ui, sans-serif; margin: 0; color: #222; background: #f6f6f6; }
  header { position: sticky; top: 0; background: #fff; border-bottom: 1px solid #ddd;
           padding: .5rem 1.5rem; display: flex; gap: 1rem; align-items: center;
           flex-wrap: wrap; z-index: 2; }
  header h1 { font-size: 1.05rem; margin: 0; }
  #counter { font-size: 1.3rem; font-weight: 700; }
  #answered { color: #555; }
  #warn { color: #a00; }
  main { padding: 1rem 1.5rem; max-width: 1400px; margin: auto; }
  .top { display: flex; gap: 1.5rem; flex-wrap: wrap; align-items: flex-start; }
  .frame { position: relative; display: inline-block; max-width: 760px; width: 100%; }
  .frame img { width: 100%; display: block; border: 1px solid #999; }
  .frame .box { position: absolute; border: 3px solid red; box-sizing: border-box; }
  .info { flex: 1; min-width: 300px; }
  .badge { display: inline-block; padding: .1rem .5rem; border-radius: 4px; font-size: .8rem; }
  .badge.a_verifier { background: #fde2e2; color: #a00; }
  .badge.aleatoire { background: #e5eefc; color: #1a4fa0; }
  .proposal { background: #fff7e6; border: 1px solid #f0c36d; padding: .5rem .8rem;
              border-radius: 6px; margin: .6rem 0; }
  .codes { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr));
           gap: .4rem; margin: .8rem 0; }
  .codes button { text-align: left; padding: .55rem .7rem; font-size: .95rem;
                  border: 1px solid #aaa; background: #fff; border-radius: 6px;
                  cursor: pointer; }
  .codes button:hover { background: #eef; }
  .codes button.chosen { background: #1f7a1f; color: #fff; border-color: #1f7a1f; }
  .codes kbd { display: inline-block; min-width: 1.2em; text-align: center; font-weight: 700;
               background: #eee; color: #222; border-radius: 3px; margin-right: .4rem; }
  .nav { display: flex; gap: .5rem; align-items: center; flex-wrap: wrap; }
  .nav button, #download { padding: .45rem .9rem; font-size: .95rem; cursor: pointer; }
  #download { background: #1a4fa0; color: #fff; border: none; border-radius: 6px; }
  .crops { display: flex; flex-wrap: wrap; gap: .5rem; margin-top: 1rem; }
  .crops figure { margin: 0; background: #fff; border: 1px solid #ccc; padding: .3rem;
                  font-size: .78rem; }
  .crops img { max-width: 260px; max-height: 200px; display: block; }
  .dots { display: flex; flex-wrap: wrap; gap: 3px; margin-top: .4rem; }
  .dots button { width: 2.6rem; font-size: .7rem; padding: .15rem 0; cursor: pointer;
                 border: 1px solid #bbb; background: #fff; }
  .dots button.done { background: #cfe8cf; }
  .dots button.current { outline: 2px solid #1a4fa0; }
  #done { display: none; background: #e6f4e6; border: 1px solid #7bbf7b; padding: .6rem;
          border-radius: 6px; margin: .6rem 0; }
</style>
</head>
<body>
<header>
  <h1>Validation des faux positifs</h1>
  <span id="counter"></span>
  <span id="answered"></span>
  <button id="download" type="button">Télécharger mes réponses</button>
  <span id="warn"></span>
</header>
<main>
  <div id="done">Tous les groupes ont une réponse. Clique sur « Télécharger mes réponses ».</div>
  <div class="top">
    <div class="frame" id="frame">
      <img id="frameImg" alt="image entière"><div class="box" id="frameBox"></div>
    </div>
    <div class="info">
      <div><span class="badge" id="strate"></span> <b id="title"></b></div>
      <div id="meta"></div>
      <div id="timing"></div>
      <div class="proposal"><b>Proposition de l'IA (à valider) :</b> <span id="proposal"></span>
        <div id="note"></div>
        <div style="font-size:.85rem;color:#555">Entrée = accepter cette proposition</div></div>
      <div class="nav">
        <button type="button" id="prev">← Précédent</button>
        <button type="button" id="next">Suivant →</button>
        <button type="button" id="clear">Effacer ma réponse</button>
        <span id="current"></span>
      </div>
    </div>
  </div>
  <div class="codes" id="codes"></div>
  <div class="dots" id="dots"></div>
  <div class="crops" id="crops"></div>
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
(function () {
  "use strict";
  var DATA = JSON.parse(document.getElementById("data").textContent);
  var groups = DATA.groups, codes = DATA.codes, n = groups.length;
  var byKey = {}, known = {};
  codes.forEach(function (c) { byKey[c.key] = c.code; known[c.code] = true; });
  var answers = {}, idx = 0, storageOk = true;

  // answers already in the CSV are the validator's own; nothing else is pre-selected
  groups.forEach(function (g) {
    var v = (g.row.categorie_validee || "").trim();
    if (v && known[v]) answers[g.row.group_id] = v;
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
      "Sauvegarde automatique indisponible dans ce navigateur : " +
      "télécharge tes réponses avant de fermer.";
  }

  function minutes(s) {
    var m = Math.round(s / 60);
    return (m > 0 ? "+" : m < 0 ? "−" : "") + Math.abs(m) + " min";
  }
  function el(tag, text, cls) {
    var e = document.createElement(tag);
    if (text !== undefined) e.textContent = text;
    if (cls) e.className = cls;
    return e;
  }
  function nAnswered() {
    return groups.filter(function (g) { return answers[g.row.group_id]; }).length;
  }

  var codesDiv = document.getElementById("codes");
  codes.forEach(function (c) {
    var b = el("button");
    b.type = "button";
    b.dataset.code = c.code;
    b.appendChild(el("kbd", c.key));
    b.appendChild(document.createTextNode(c.code + " - " + c.label));
    b.addEventListener("click", function () { choose(c.code); });
    codesDiv.appendChild(b);
  });
  var dotsDiv = document.getElementById("dots");
  groups.forEach(function (g, i) {
    var b = el("button", g.row.numero);
    b.type = "button";
    b.title = g.row.group_id;
    b.addEventListener("click", function () { go(i); });
    dotsDiv.appendChild(b);
  });

  function render() {
    var g = groups[idx], r = g.row, chosen = answers[r.group_id] || "";
    document.getElementById("counter").textContent = (idx + 1) + " / " + n;
    document.getElementById("answered").textContent = nAnswered() + " réponse(s) sur " + n;
    document.getElementById("done").style.display = nAnswered() === n ? "block" : "none";
    var st = document.getElementById("strate");
    st.textContent = r.strate === "a_verifier" ?
      "à vérifier (fumée réelle possible)" : "tiré au hasard";
    st.className = "badge " + r.strate;
    document.getElementById("title").textContent = r.numero + " - " + r.group_id;
    document.getElementById("meta").textContent =
      "Séquence " + r.sequence_id + " - caméra " + r.camera_id + " - " + r.n_boites + " boîte(s)";
    var offs = g.boxes.map(function (b) { return b.offset_s; });
    var lo = Math.min.apply(null, offs), hi = Math.max.apply(null, offs);
    var span = lo === hi ? minutes(lo) : "de " + minutes(lo) + " à " + minutes(hi);
    document.getElementById("timing").textContent =
      "Par rapport à l'ignition : " + span + " - image affichée : " + g.frame.heure +
      " (" + minutes(g.frame.offset_s) + ", score " + g.frame.score + ")";
    document.getElementById("proposal").textContent = r.categorie_proposee || "(aucune)";
    document.getElementById("note").textContent = r.note_ia ? "Note : " + r.note_ia : "";
    document.getElementById("current").textContent =
      chosen ? "Ta réponse : " + chosen : "Pas encore de réponse";

    var img = document.getElementById("frameImg");
    img.style.visibility = "visible";
    img.onerror = function () { img.style.visibility = "hidden"; };
    img.src = g.frame.src;
    var bx = g.frame.box, box = document.getElementById("frameBox");
    box.style.left = (bx[0] * 100) + "%";
    box.style.top = (bx[1] * 100) + "%";
    box.style.width = ((bx[2] - bx[0]) * 100) + "%";
    box.style.height = ((bx[3] - bx[1]) * 100) + "%";

    Array.prototype.forEach.call(codesDiv.children, function (b) {
      b.classList.toggle("chosen", b.dataset.code === chosen);
    });
    Array.prototype.forEach.call(dotsDiv.children, function (b, i) {
      b.classList.toggle("done", !!answers[groups[i].row.group_id]);
      b.classList.toggle("current", i === idx);
    });
    var crops = document.getElementById("crops");
    crops.textContent = "";
    g.boxes.forEach(function (b) {
      var f = el("figure"), im = el("img");
      im.src = b.crop;
      im.alt = b.crop;
      im.loading = "lazy";
      f.appendChild(im);
      var caption = minutes(b.offset_s) + " - " + b.heure.slice(11) + " - score " + b.score;
      f.appendChild(el("figcaption", caption));
      crops.appendChild(f);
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
  function choose(code) {
    if (!known[code]) return;
    answers[groups[idx].row.group_id] = code;
    if (idx < n - 1) { go(idx + 1); } else { save(); render(); }
  }

  document.getElementById("prev").addEventListener("click", function () { go(idx - 1); });
  document.getElementById("next").addEventListener("click", function () { go(idx + 1); });
  document.getElementById("clear").addEventListener("click", function () {
    delete answers[groups[idx].row.group_id];
    save();
    render();
  });
  document.addEventListener("keydown", function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "Enter") {
      e.preventDefault();
      choose(groups[idx].row.categorie_proposee);
    } else if (e.key === "ArrowLeft") {
      go(idx - 1);
    } else if (e.key === "ArrowRight") {
      go(idx + 1);
    } else if (byKey[e.key]) {
      e.preventDefault();
      choose(byKey[e.key]);
    }
  });

  function csvField(v) {
    v = v === undefined || v === null ? "" : String(v);
    return /[",\n\r]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v;
  }
  document.getElementById("download").addEventListener("click", function () {
    var lines = [DATA.columns.map(csvField).join(",")];
    groups.forEach(function (g) {
      lines.push(DATA.columns.map(function (c) {
        return csvField(c === "categorie_validee" ? (answers[g.row.group_id] || "") : g.row[c]);
      }).join(","));
    });
    var blob = new Blob(["﻿" + lines.join("\n") + "\n"], { type: "text/csv;charset=utf-8" });
    var a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "validation_sample.csv";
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
