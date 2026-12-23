# M1 : données FIgLib, prétraitement et découpage sans fuite

Partie FIgLib du module M1 (membre 1). Interface I1 : `contracts/figlib_splits.csv`
(`sequence_id`, `fire_id`, `camera_id`, `split`). Sauf mention contraire, les chiffres viennent de
`docs/figlib_splits_report.md` (produit par `scripts/temporal_detection/make_figlib_splits.py`), de
`configs/temporal_detection/figlib_sequences.txt` et de `configs/temporal_detection/figlib_frame_sizes.csv`.

## 1. Source

FIgLib (HPWREN Fire Ignition images Library, université de Californie à San Diego) rassemble des séquences
d'images prises par les caméras fixes du réseau HPWREN autour de départs de feu, dans le sud de la
Californie, de 2016 à 2026. Une séquence correspond à une caméra et un feu : en général une image par minute,
environ 40 minutes avant et 40 minutes après la première image où la fumée est visible.

Chaque image s'appelle `<horodatage unix>_<décalage>.jpg`. Le décalage est le nombre de secondes par rapport
à la première image avec fumée : négatif avant, nul sur cette image, positif après. **Une image est étiquetée
« fumée » quand son décalage est positif ou nul.** FIgLib ne donne pas la position de la fumée dans l'image :
l'étiquette porte sur l'image entière.

**Licence et crédit** (vérifiés le 19 décembre 2026 sur <https://www.hpwren.ucsd.edu/cc.html>, la page de
licence à laquelle renvoie celle de FIgLib). Les données archivées de HPWREN, dont FIgLib, sont sous licence
**Creative Commons Attribution - Pas d'utilisation commerciale 4.0 (CC BY-NC 4.0)** : elles peuvent être
copiées, redistribuées et adaptées pour un usage non commercial, ce qui comprend la recherche,
l'enseignement et l'entraînement de modèles. EmberWatch est un projet étudiant, non commercial. Toute
image FIgLib montrée dans ce rapport, les slides ou la vidéo porte le crédit demandé par HPWREN :

> Data courtesy of HPWREN, University of California San Diego (https://www.hpwren.ucsd.edu/).

avec la citation de Dewangan et al. (2022). HPWREN demande aussi que les publications rappellent que
« HPWREN data are not intended to be used as a decision-making tool, or as a replacement for such tools » :
les alertes d'EmberWatch sont proposées à un opérateur, qui les confirme ou les rejette. Fiche du jeu de
données : `docs/dataset_cards/figlib_m1.md`.

## 2. Sélection des séquences

La liste des séquences est figée dans `configs/temporal_detection/figlib_sequences.txt` (525 noms HPWREN,
liste du 2026-11-05), pour que tout le monde travaille sur le même ensemble même si HPWREN en ajoute.

| Étape | Séquences |
|---|---|
| Liste figée | 525 |
| Caméras monochromes (`-mobo-m`), écartées comme dans SmokeyNet | −26 |
| Feux de nuit, écartés comme dans SmokeyNet | −4 |
| Séquences vides (aucune image étiquetée) | −2 |
| **Retenues** | **493** |

Les 4 feux de nuit écartés sont ceux dont le nom porte la mention « nightime » donnée par HPWREN
(`20201202_BondFire-nightime_sp-w` et trois vues de `20201202_WillowFire-nightime-near-CDF-HQ`). La règle lit
le nom, pas l'image : une séquence de nuit sans cette mention reste dans les données. C'est le cas de
`20250121_PalaFire_rm-s-mobo-c`, postérieure à SmokeyNet et placée dans le test, qui est l'un des 7 feux ratés
(chapitre M3, section 11).

Les deux séquences vides : `20200831_FIRE_wc-n-mobo-c` (images nommées sans décalage, donc sans étiquette) et
`20250123_GilmanFire_tdllns-mobo-c` (aucune image sur HPWREN, doublon de `tdlln-s-mobo-c`).

**Points de vue.** Une même scène peut porter plusieurs identifiants de caméra : `lp-s-mobo-c`, `lp-s-mobo-m`
et `lp-s-iqeye` regardent la même chose. Le découpage raisonne donc par **point de vue** (site et direction,
sans le modèle de caméra). Trois anciens codes de site sont fusionnés avec les nouveaux (même tour) :
`sp` = `stgo` (Santiago Peak), `ml` = `mp` (Monument Peak), `lo` = `mlo` (Mount Laguna Observatory).

## 3. Prétraitement

Comme SmokeyNet, chaque image est redimensionnée en 1392 × 1856 pixels, puis les 352 lignes du haut (le ciel)
sont retirées : **1040 × 1856**. L'image est ensuite découpée en **45 tuiles de 224 × 224** (5 lignes × 9 colonnes,
recouvrement de 20 pixels), qui couvrent toute l'image.

Les images prétraitées sont publiées dans deux jeux Kaggle, `ljhadil/figlib-1040x1856-part1` et `-part2`
(493 séquences, environ trois fois moins de place que les originaux), construits par
`notebooks/temporal_detection/kaggle_figlib_download.ipynb`. Tous les entraînements tournent sur Kaggle (GPU T4).

**Taille d'origine.** Le prétraitement efface la taille d'origine, qui compte pour la géolocalisation (M5) :
une boîte doit être remise dans les pixels de `cameras.json`. Elle est relue pour chaque séquence dans
l'en-tête d'une seule image originale sur HPWREN (`scripts/temporal_detection/figlib_frame_sizes.py`) :

| Taille d'origine | Séquences | dont test |
|---|---|---|
| 3072 × 2048 (3 : 2) | 345 | 54 |
| 2048 × 1536 (4 : 3) | 140 | 20 |
| 1600 × 1200 (4 : 3) | 7 | 0 |
| 2560 × 1920 (4 : 3) | 1 | 0 |

Plus d'une séquence sur quatre est donc en 4 : 3 alors que la plupart des caméras sont aujourd'hui en 3 : 2.

## 4. Découpage train / validation / test

Objectif : qu'aucune information sur un feu du test ne serve à l'entraînement, et que le test mesure aussi la
généralisation à des caméras jamais vues (lot 1.8). Algorithme (`make_splits`, graine 0) :

1. **Groupes de feux.** Deux séquences vont dans le même groupe si elles sont à au plus 1 jour d'écart
   (quel que soit leur nom, car beaucoup de feux s'appellent simplement « FIRE »), si elles portent le même
   nom de feu à moins de 7 jours d'écart, ou si elles viennent du même point de vue à moins de 3 jours
   d'écart. Un groupe va toujours entier dans un seul split.
2. **Points de vue réservés au test.** Des points de vue entiers sont tirés au hasard et envoyés en test avec
   tous leurs groupes, jusqu'à ce qu'environ la moitié du test vienne de caméras jamais vues ailleurs.
3. Les groupes restants remplissent le test, puis la validation, puis l'entraînement.

**Résultat : aucune fuite** (aucun feu, aucune date et aucun groupe multi-jours dans deux splits).

| Split | Séquences | Images | Dates | Noms de feu | Points de vue | Points de vue aussi en train | Séquences de points de vue nouveaux |
|---|---|---|---|---|---|---|---|
| train | 345 | 26 448 | 174 | 211 | 87 | – | – |
| val | 74 | 5 786 | 50 | 54 | 41 | 39 | 2 |
| test | 74 | 5 611 | 38 | 54 | 40 | 27 | 32 |

Images avant / après la première fumée : 2 814 / 2 972 en validation, 2 594 / 3 017 en test.

Points de vue réservés au test (32 séquences) : `buff-s`, `ch-s`, `cp-w`, `dwpgm-w`, `mg-w`, `rm-e`, `sjh-w`,
`so-n`, `syp-n`, `syp-w`, `tdlln-s`, `tp-e`, `ws-s`. Le rapport complet, avec les 39 groupes qui s'étendent
sur plusieurs jours, est `docs/figlib_splits_report.md`.

## 5. Limites

- **Points de vue, pas sites.** Un point de vue réservé est souvent une autre direction d'une tour déjà vue
  en entraînement. Seules 3 tours n'ont aucune caméra hors du test (5 séquences).
- **Groupes fondés sur les noms, les dates et les points de vue.** Deux feux de noms différents, à plus de
  7 jours d'écart, peuvent partager une caméra (par exemple `20200727_Border11Fire` et `20200806_BorderFire`,
  deux incidents CAL FIRE à 10 jours d'écart) : ils sont traités comme deux feux.
- **Heure d'ignition.** L'étiquette repose sur la première image où HPWREN a vu la fumée. Le membre 2 a trouvé
  de la vraie fumée avant cette heure dans 12 groupes de détections de 7 séquences (1 en test, 6 en validation,
  jusqu'à 40 min avant) : l'heure d'ignition FIgLib est parfois tardive. Effet sur les métriques : chapitre M3,
  section 10.
- **Peu de temps sans feu.** Avant ignition, la validation et le test ne contiennent que 2,0 et 1,8
  jours-caméra d'images : les taux de fausses alarmes par jour sont donc mesurés sur une dizaine d'événements
  (voir M3, section 6).

## Références

- FIgLib, HPWREN : <https://cdn.hpwren.ucsd.edu/HPWREN-FIgLib-Data/index.html>
- HPWREN, Data Use and Licensing (CC BY-NC 4.0, crédit) : <https://www.hpwren.ucsd.edu/cc.html>
- Dewangan, A. et al. (2022). FIgLib & SmokeyNet: Dataset and Deep Learning Model for Real-Time Wildland Fire
  Smoke Detection. *Remote Sensing*, 14(4), 1007. <https://doi.org/10.3390/rs14041007>
