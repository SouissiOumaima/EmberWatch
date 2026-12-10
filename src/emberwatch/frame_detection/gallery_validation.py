"""Human validation of the false-positive gallery: a group sample, its page, and agreement.

The sample has one row per group: every group whose AI note asks for a check ("À VÉRIFIER",
possible real smoke) plus a random draw among the other groups, stratified by proposed
category (at least one group per category, the rest proportional to the category sizes,
largest remainder, fixed seed). Agreement between proposed and validated categories is
reported separately for the two strata: the flagged groups are not a random sample, and the
random strata are reweighted by their size to estimate agreement over all unflagged groups.

Besides the 9 M4 categories, the validator may answer `vraie_fumee` (real smoke: not a false
alarm, counted apart with its sequences and times to ignition) or `incertain` (cannot tell).
Both are left out of the agreement on the taxonomy.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from emberwatch.frame_detection.error_gallery import M4_CATEGORIES

FLAG = "À VÉRIFIER"
REAL_SMOKE, UNSURE = "vraie_fumee", "incertain"
VALIDATION_CODES = (*M4_CATEGORIES, REAL_SMOKE, UNSURE)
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


def _minutes(offset_s: int) -> str:
    return f"{offset_s / 60:+.0f} min"


def agreement(validated: pd.DataFrame, table: pd.DataFrame) -> dict:
    """Agreement between proposed and validated categories, per stratum.

    `validated` is the filled validation_sample.csv. Empty answers are counted and left out.
    `vraie_fumee` answers are not false alarms: they are listed apart (sequence, local times
    and minutes to ignition of the group's boxes) and left out of the agreement, like
    `incertain`. For the random stratum, the rate per proposed category is weighted by the
    number of unflagged groups with that category in the gallery, to estimate agreement over
    all unflagged groups.
    """
    answer = validated["categorie_validee"].fillna("").astype(str).str.strip()
    answered = validated.assign(categorie_validee=answer)[answer != ""]
    bad = sorted(set(answered["categorie_validee"]) - set(VALIDATION_CODES))
    if bad:
        raise ValueError(
            f"validated codes outside the M4 taxonomy and {REAL_SMOKE}/{UNSURE}: {bad}"
        )

    smoke = answered[answered["categorie_validee"] == REAL_SMOKE]
    unsure = answered[answered["categorie_validee"] == UNSURE]
    taxo = answered[answered["categorie_validee"].isin(M4_CATEGORIES)]
    taxo = taxo.assign(accord=taxo["categorie_proposee"] == taxo["categorie_validee"])

    def rate(rows: pd.DataFrame) -> dict:
        n = len(rows)
        return {
            "n": n,
            "accords": int(rows["accord"].sum()),
            "taux": float(rows["accord"].mean()) if n else None,
        }

    boxes = table.assign(offset_s=pd.to_numeric(table["offset_s"]))
    smoke_list = []
    for row in smoke.itertuples(index=False):
        b = boxes[boxes["groupe_id"] == row.group_id].sort_values("offset_s")
        smoke_list.append(
            {
                "numero": row.numero,
                "group_id": row.group_id,
                "strate": row.strate,
                "sequence_id": row.sequence_id,
                "camera_id": row.camera_id,
                "n_boites": int(len(b)),
                "premiere_heure_locale": b["heure_locale"].iloc[0] if len(b) else None,
                "derniere_heure_locale": b["heure_locale"].iloc[-1] if len(b) else None,
                "premier_offset": _minutes(int(b["offset_s"].iloc[0])) if len(b) else None,
                "dernier_offset": _minutes(int(b["offset_s"].iloc[-1])) if len(b) else None,
            }
        )

    report = {
        "groupes": int(len(validated)),
        "groupes_non_valides": int(len(validated) - len(answered)),
        REAL_SMOKE: {
            "n": int(len(smoke)),
            "par_strate": smoke["strate"].value_counts().to_dict(),
            "groupes": smoke_list,
        },
        UNSURE: {"n": int(len(unsure)), "par_strate": unsure["strate"].value_counts().to_dict()},
        "accord_taxonomie": {
            FLAGGED: rate(taxo[taxo["strate"] == FLAGGED]),
            RANDOM: rate(taxo[taxo["strate"] == RANDOM]),
        },
    }
    sizes = groups(table).query("not flagged")["categorie_proposee"].value_counts()
    rand = taxo[taxo["strate"] == RANDOM]
    per_cat = rand.groupby("categorie_proposee")["accord"].mean()
    weights = sizes.reindex(per_cat.index).fillna(0)
    rnd = report["accord_taxonomie"][RANDOM]
    rnd["taux_pondere"] = (
        float((per_cat * weights).sum() / weights.sum()) if weights.sum() else None
    )
    rnd["categories_sans_validation"] = sorted(set(sizes.index) - set(per_cat.index))
    report["confusion"] = (
        pd.crosstab(answered["categorie_proposee"], answered["categorie_validee"]).to_dict()
        if len(answered)
        else {}
    )
    return report
