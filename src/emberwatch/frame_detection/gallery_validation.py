"""Human validation of the false-positive gallery: a group sample, its page, and agreement.

The sample has one row per group: every group whose AI note asks for a check ("À VÉRIFIER",
possible real smoke) plus a random draw among the other groups, stratified by proposed
category (at least one group per category, the rest proportional to the category sizes,
largest remainder, fixed seed). Agreement between proposed and validated categories is
reported separately for the two strata: the flagged groups are not a random sample, and the
random strata are reweighted by their size to estimate agreement over all unflagged groups.
"""

from __future__ import annotations

import html

import numpy as np
import pandas as pd

from emberwatch.frame_detection.error_gallery import M4_CATEGORIES

FLAG = "À VÉRIFIER"
FLAGGED, RANDOM = "a_verifier", "aleatoire"
SAMPLE_COLUMNS = (
    "numero",
    "group_id",
    "strate",
    "sequence_id",
    "camera_id",
    "n_boites",
    "categorie_proposee",
    "note_ia",
    "lien_crops",
    "crops",
    "categorie_validee",
)


def groups(table: pd.DataFrame) -> pd.DataFrame:
    """One row per group of the gallery table (false_positives.csv)."""
    out = (
        table.sort_values(["groupe_id", "frame"])
        .groupby("groupe_id", sort=True)
        .agg(
            sequence_id=("sequence_id", "first"),
            camera_id=("camera_id", "first"),
            n_boites=("box_id", "size"),
            categorie_proposee=("categorie_proposee", "first"),
            note_ia=("note_ia", "first"),
            crops=("crop", lambda c: " | ".join(c)),
        )
        .reset_index()
        .rename(columns={"groupe_id": "group_id"})
    )
    out["flagged"] = out["note_ia"].str.contains(FLAG, regex=False)
    return out


def allocate(sizes: pd.Series, n: int) -> pd.Series:
    """Stratified allocation: >= 1 per stratum, the rest proportional (largest remainder).

    Never more than a stratum's size; if n is smaller than the number of strata, the largest
    strata get one each.
    """
    sizes = sizes[sizes > 0].sort_index()
    n = min(n, int(sizes.sum()))
    if n < len(sizes):
        top = sizes.sort_values(ascending=False, kind="stable").index[:n]
        return pd.Series(1, index=sizes.index).where(sizes.index.isin(top), 0)
    alloc = pd.Series(1, index=sizes.index)
    while alloc.sum() < n:
        room = sizes - alloc
        open_ = room > 0
        left = n - alloc.sum()
        share = sizes[open_] / sizes[open_].sum() * left
        add = np.minimum(np.floor(share).astype(int), room[open_])
        if add.sum() == 0:  # hand out the remainder by largest fractional part
            order = (share - np.floor(share)).sort_values(ascending=False, kind="stable")
            for cat in order.index[:left]:
                alloc[cat] += 1
            break
        alloc[add.index] += add
    return alloc


def validation_sample(table: pd.DataFrame, n_random: int = 40, seed: int = 0) -> pd.DataFrame:
    """Flagged groups plus a stratified random draw of the others, numbered V01, V02, ..."""
    grouped = groups(table)
    flagged = grouped[grouped["flagged"]].assign(strate=FLAGGED)
    others = grouped[~grouped["flagged"]]
    alloc = allocate(others["categorie_proposee"].value_counts(), n_random)
    rng = np.random.default_rng(seed)
    drawn = []
    for cat, k in alloc.items():
        pool = others[others["categorie_proposee"] == cat].sort_values("group_id")
        idx = rng.choice(len(pool), size=int(k), replace=False)
        drawn.append(pool.iloc[np.sort(idx)])
    random_part = pd.concat(drawn).assign(strate=RANDOM).sort_values("group_id")
    sample = pd.concat([flagged.sort_values("group_id"), random_part], ignore_index=True)
    sample["numero"] = [f"V{i + 1:02d}" for i in range(len(sample))]
    sample["lien_crops"] = "validation.html#" + sample["numero"]
    sample["categorie_validee"] = ""
    return sample[list(SAMPLE_COLUMNS)]


def keep_validated(sample: pd.DataFrame, previous: pd.DataFrame | None) -> pd.DataFrame:
    """Carry categorie_validee over by group_id, so regenerating never erases a validation."""
    if previous is None or "categorie_validee" not in previous:
        return sample
    kept = previous.set_index("group_id")["categorie_validee"].fillna("").astype(str)
    out = sample.copy()
    out["categorie_validee"] = out["group_id"].map(kept).fillna("")
    return out


def validation_html(sample: pd.DataFrame) -> str:
    """Page with only the sampled groups, one block per group with all its crops."""
    esc = html.escape
    parts = [
        "<!DOCTYPE html><html lang='fr'><head><meta charset='utf-8'>",
        "<title>EmberWatch - validation des faux positifs</title><style>",
        "body{font-family:system-ui,sans-serif;margin:1rem 2rem;color:#222}",
        ".b{border:1px solid #ccc;border-radius:6px;padding:.6rem 1rem;margin:1rem 0}",
        ".b.f{border-color:#c00}.g{display:flex;flex-wrap:wrap;gap:.4rem}",
        ".g img{max-width:200px;max-height:160px;border:1px solid #999}",
        ".p{color:#8a5a00}.f h2{color:#c00}h2{font-size:1.05rem;margin:.2rem 0}",
        "</style></head><body>",
        "<h1>Validation des catégories de faux positifs</h1>",
        f"<p>{len(sample)} groupes : {int((sample['strate'] == FLAGGED).sum())} marqués "
        f"« {FLAG} » (fumée réelle possible), puis {int((sample['strate'] == RANDOM).sum())} "
        "tirés au hasard (graine 0, stratifié par catégorie proposée).</p>",
        "<p class='p'>Catégorie proposée : proposée par IA, à valider. Reporte ta catégorie "
        "dans la colonne categorie_validee de validation_sample.csv, sur la ligne du même "
        "numéro.</p>",
        f"<p>Catégories possibles : {', '.join(M4_CATEGORIES)}.</p>",
    ]
    for row in sample.itertuples(index=False):
        flagged = row.strate == FLAGGED
        parts.append(
            f"<div class='b{' f' if flagged else ''}' id='{esc(row.numero)}'>"
            f"<h2>{esc(row.numero)} - {esc(row.group_id)}</h2>"
            f"<p>Caméra {esc(row.camera_id)} - {row.n_boites} boîte(s) - proposé : "
            f"<span class='p'>{esc(row.categorie_proposee)}</span>"
            + (f" <i>({esc(row.note_ia)})</i>" if row.note_ia else "")
            + "</p><div class='g'>"
        )
        for crop in row.crops.split(" | "):
            parts.append(f"<img loading='lazy' src='{esc(crop)}' alt='{esc(crop)}'>")
        parts.append("</div></div>")
    parts.append("</body></html>")
    return "\n".join(parts)


def agreement(validated: pd.DataFrame, table: pd.DataFrame) -> dict:
    """Agreement between proposed and validated categories, per stratum.

    `validated` is the filled validation_sample.csv; rows with an empty categorie_validee are
    left out and counted. For the random stratum, the rate per proposed category is weighted by
    the number of unflagged groups with that category in the gallery, to estimate agreement over
    all unflagged groups.
    """
    filled = validated[validated["categorie_validee"].fillna("").astype(str).str.strip() != ""]
    filled = filled.assign(categorie_validee=filled["categorie_validee"].str.strip())
    bad = sorted(set(filled["categorie_validee"]) - set(M4_CATEGORIES))
    if bad:
        raise ValueError(f"validated categories outside the M4 taxonomy: {bad}")
    filled = filled.assign(accord=filled["categorie_proposee"] == filled["categorie_validee"])

    def rate(rows: pd.DataFrame) -> dict:
        n = len(rows)
        return {
            "n": n,
            "accords": int(rows["accord"].sum()),
            "taux": rows["accord"].mean() if n else None,
        }

    report = {
        "groupes_non_valides": int(len(validated) - len(filled)),
        FLAGGED: rate(filled[filled["strate"] == FLAGGED]),
        RANDOM: rate(filled[filled["strate"] == RANDOM]),
    }
    sizes = groups(table).query("not flagged")["categorie_proposee"].value_counts()
    rand = filled[filled["strate"] == RANDOM]
    per_cat = rand.groupby("categorie_proposee")["accord"].mean()
    weights = sizes.reindex(per_cat.index).fillna(0)
    report[RANDOM]["taux_pondere"] = (
        float((per_cat * weights).sum() / weights.sum()) if weights.sum() else None
    )
    report[RANDOM]["categories_sans_validation"] = sorted(set(sizes.index) - set(per_cat.index))
    report["confusion"] = (
        pd.crosstab(filled["categorie_proposee"], filled["categorie_validee"]).to_dict()
        if len(filled)
        else {}
    )
    return report
