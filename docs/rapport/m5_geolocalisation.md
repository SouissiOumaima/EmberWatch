# M5 : géolocalisation de la fumée (pixel vers position WGS84)

Interface I2 : `emberwatch.geolocation.locate(box, camera) -> Location`.
Sauf mention contraire, les chiffres viennent de `reports/geolocation/known_fires.csv`
(produit par `scripts/geolocation/known_fires.py`) et de `src/emberwatch/geolocation/cameras.json`.

## 1. Objectif

Les détecteurs (M2, M3) fournissent une boîte `[x1, y1, x2, y2]` dans l'image d'une caméra fixe.
`locate()` transforme cette boîte en un point (lat, lon) en WGS84, avec une incertitude en mètres et la
méthode utilisée (`DEM_RAY` ou `CAMERA_POSITION`). La fonction est pure Python, sans service : elle est
appelée par le worker du membre 1. Sa signature est gelée (I2).

## 2. Modèle sténopé

Chaque caméra est un sténopé sans distorsion. La focale en pixels se déduit du champ de vision :

```
f = (taille / 2) / tan(champ / 2)
azimut     = cap + atan((x - L/2) / f_h)          (L = image_width)
élévation  = inclinaison - atan((y - H/2) / f_v)  (H = image_height, y vers le bas)
```

`cap` est le cap de l'axe optique (degrés depuis le nord), `inclinaison` le tangage (positif vers le
haut). Les deux fonctions sont `pixel_to_bearing` et `pixel_to_elevation` (`bearing.py`). Les
distorsions de l'objectif ne sont pas modélisées.

## 3. `cameras.json` (I5)

Une entrée par `camera_id` de `figlib_splits.csv` : **123 caméras**, **102 points de vue** (un point de
vue est un site et une direction ; 19 points de vue portent plusieurs identifiants, au plus 3, avec la
même position et la même orientation). Champs : position, hauteur au-dessus du niveau de la mer (altitude
du site + hauteur de la caméra), cap, champ de vision, taille d'image, inclinaison. Les valeurs viennent
de la liste des sites et de la calibration publiées par HPWREN (récupérées le 2026-11-05).

- Champ de vision horizontal : 90° pour les 123 caméras. Champ vertical stocké : 67,38° (estimation
  sténopé pour une image 3 : 2).
- Tailles d'image de la dernière séquence : 3072 × 2048 (102 caméras), 2048 × 1536 (16), 1600 × 1200 (4),
  2560 × 1920 (1). La taille a changé au cours du temps pour certaines caméras (`quality.image_sizes`).
- Origine du cap : 105 calibrés (calibration HPWREN datée de 2026, surtout le 2026-10-05), 17 nominaux
  (direction nominale du site, non mesurée), 1 inconnu.
- **Caméras signalées** (`orientation_uncertain`), 2 sur 123 :
  - `lo-s-mobo-c` : cap mesuré en octobre 2026 à 23° du cap nominal ; l'identifiant date de 2017 à 2019, la
    caméra a pu être réorientée (`bearing_uncertainty_deg` = 23,1) ;
  - `smer-tcs9-mobo-c` : direction inconnue (`bearing_uncertainty_deg` = 180), le cap est une valeur de
    remplissage.

Les 17 caps nominaux ne sont pas signalés comme incertains : leur erreur éventuelle n'est donc pas
propagée dans l'incertitude.

## 4. Rayon vers le MNT Copernicus GLO-30

**Point visé.** Le rayon central passe par le **centre du bord inférieur** de la boîte : la base du panache,
là où se trouve le feu. Le centre de la boîte, qui vise le panache en l'air, est conservé uniquement pour
la comparaison (`anchor="centre"`).

**MNT.** Copernicus GLO-30, 30 m, modèle de surface (arbres et bâtiments inclus). Le lecteur garde au plus six
dalles de 1° en mémoire à la fois (cache en mémoire, les plus anciennes sont libérées), avec une interpolation bilinéaire.
Sur disque, le script `download_dem.py` récupère toutes les dalles couvrant les caméras plus 60 km :
24 dalles au total, dont 22 sur disque, soit 650 Mio (683 Mo), et 2 dalles de mer ouverte lues comme 0 m.

**Lancer de rayon.** Le rayon part de la caméra à `height_m` et est échantillonné tous les 25 m jusqu'à
40 km. La hauteur du rayon à la distance `d` est :

```
h(d) = h_caméra + d * tan(élévation) - (1 - k) * d² / (2 R)
```

avec `R` = 6 371 008,8 m (rayon moyen de la Terre) et `k` = 0,13 (coefficient de réfraction d'une
atmosphère standard, qui réduit la chute due à la courbure). Le point d'impact est le premier passage du
rayon sous le terrain ; il est affiné linéairement entre les deux échantillons voisins. Le rayon s'arrête où
le MNT s'arrête (dalle absente).

## 5. Incertitude : cinq rayons

`uncertainty_m` est la plus grande distance entre l'impact du rayon central et ceux de quatre autres rayons :

1. bord gauche de la boîte, 2. bord droit de la boîte (tous deux élargis de `bearing_uncertainty_deg`
pour les caméras signalées), 3 et 4. élévation centrale +0,5° et −0,5°.

Plancher de 30 m (une maille du MNT). Un rayon latéral qui ne touche pas le terrain compte avec son dernier
point dans le MNT. L'erreur de ±0,5° sur l'élévation est une hypothèse, pas une mesure.

## 6. Repli

`locate()` renvoie la position de la caméra avec `method = CAMERA_POSITION` et une incertitude de 10 km quand :
le rayon central ne touche jamais le terrain (au-dessus de l'horizon, hors du MNT, dalle absente, caméra sous
la surface du modèle) ou le cap est inconnu (`bearing_uncertainty_deg` ≥ 90°). L'incertitude est doublée
(20 km) pour une caméra signalée. Le repli ne donne donc aucune information de position au-delà de « dans
la zone de la caméra ».

**Taille d'image.** La boîte doit être exprimée dans `image_width` × `image_height` de la caméra. Une boîte
prise sur une image d'une autre taille est mise à l'échelle uniformément autour du centre de l'image (le
champ horizontal est supposé identique pour toutes les tailles). Cette hypothèse n'est pas validée
indépendamment.

**Images redimensionnées sans garder les proportions.** Si le prétraitement a redimensionné les images de façon
non uniforme (par exemple 3072 × 2048 vers 1856 × 1392, puis suppression des lignes de ciel du haut), l'appelant
doit d'abord annuler ce redimensionnement axe par axe, en retrouvant la taille d'origine et en restituant les
lignes supprimées, avant d'appeler `rescale_box` avec la taille d'origine et sans `crop_offset`. C'est la règle
de la note du contrat I2 (`contracts/README.md`). Pour `hp-n` (original 3072 × 2048), le bord bas `y2` de la
boîte vaut 1447,7 pixels une fois le redimensionnement annulé, et 1500,7 si l'on passe directement l'image
déformée : environ 1,8° d'élévation d'erreur. Le champ horizontal étant le même pour toutes les tailles et les
pixels étant carrés, les deux axes ne doivent jamais être mis à l'échelle séparément.

## 7. Résultats sur incendies connus

**Chiffres de référence.** Tous les chiffres de cette section viennent de `reports/geolocation/known_fires.csv`,
régénéré avec le **MNT complet** (22 dalles GLO-30 sur disque et 2 dalles de mer ouverte, ancrage au bas-centre
de la boîte). Un premier essai avait été fait avec un MNT partiel : ses chiffres ne sont pas conservés et ne
sont pas utilisés. Le fichier régénéré est identique à celui qui a servi à écrire le tableau ci-dessous.

**Protocole.** Cinq séquences FIgLib dont l'incendie a une position publiée par CAL FIRE (Valley, Nixon,
Cahuilla). Une boîte a été dessinée à la main sur une image prise 300 à 900 s après la première image avec
fumée. L'erreur est la distance entre le point renvoyé et la position CAL FIRE. L'erreur de cap est l'écart
entre l'azimut du centre de la boîte et l'azimut réel caméra vers incendie.

| Séquence | Caméra | Distance caméra-incendie (km) | Bas-centre : erreur (km) | Méthode | Incertitude (km) | Centre : erreur (km) | Méthode | Erreur de cap (°) |
|---|---|---|---|---|---|---|---|---|
| Valley | `lp-n` | 9,8 | 26,7 | DEM_RAY | 16,6 | 9,8 | CAMERA_POSITION | −6,94 |
| Valley | `pi-w` | 11,3 | 11,3 | CAMERA_POSITION | 10,0 | 11,3 | CAMERA_POSITION | −3,89 |
| Valley | `sm-e` | 24,1 | 11,2 | DEM_RAY | 9,3 | 24,0 | CAMERA_POSITION | −3,60 |
| Nixon | `hp-n` | 13,7 | 3,1 | DEM_RAY | 1,3 | 16,5 | DEM_RAY | +5,62 |
| Cahuilla | `hp-n` | 21,6 | 2,8 | DEM_RAY | 5,6 | 21,7 | CAMERA_POSITION | +1,29 |
| **Médiane** | | 13,7 | **11,2** | | | **16,5** | | |
| **Maximum** | | 24,1 | **26,7** | | | **24,0** | | |

**Lecture.**

- Avec le centre de la boîte, le rayon touche le terrain dans 1 cas sur 5 ; les 4 autres sont des replis, dont
  l'erreur est à 0,1 km près la distance caméra-incendie. Sa médiane (16,5 km) ne mesure donc presque pas la
  méthode.
- Avec le bas-centre, le rayon touche le terrain dans 4 cas sur 5 (repli pour `pi-w`). Les deux incendies vus de
  `hp-n` sont localisés à 3,1 et 2,8 km (distances caméra-incendie de 13,7 et 21,6 km) et `sm-e` à 11,2 km
  (au lieu de 24,1 km). Pour `lp-n`, l'erreur (26,7 km) est **supérieure** à celle du repli (9,8 km).
- Médiane des erreurs : 11,2 km, contre 13,7 km si l'on renvoyait toujours la position de la caméra : le gain
  sur l'ensemble est faible, il vient des deux séquences `hp-n`.
- **Objectif de cap de 2° non atteint** : 1 séquence sur 5 (Cahuilla, 1,29°) ; les autres vont de −6,94° à
  +5,62° (valeur absolue médiane 3,89°), de signes différents, donc sans biais commun évident.
- **L'incertitude annoncée est trop optimiste** : l'erreur dépasse `uncertainty_m` dans 4 cas sur 5
  (`lp-n`, `pi-w`, `sm-e`, Nixon). Elle n'est pas calibrée.

### Sensibilité à la position de la boîte

Test fait avec `scripts/geolocation/known_fires_sensitivity.py` (CPU, mêmes boîtes, même MNT, ancrage
bas-centre) : le bord inférieur est déplacé de −2, −1, +1 et +2 pixels (positif = plus bas dans l'image), puis la
boîte entière de ±2 pixels en horizontal, dans les pixels de l'image d'origine. Un pixel vaut 0,037° au centre
d'une image 3072 × 2048 (focale de 1536 px) ; pour `pi-w`, dont l'image fait 2048 × 1536, un pixel vaut 0,056°.
Détail (élévation du rayon et distance d'impact pour chaque position) : `reports/geolocation/known_fires_sensitivity.csv`.

| Séquence | Élévation du rayon (°) | Distance d'impact (km) | Erreur, 7 positions : min – max (km) | Méthode |
|---|---|---|---|---|
| Valley `lp-n` | +0,609 | 36,3 | 26,2 – 26,9 | DEM_RAY partout |
| Valley `pi-w` | +1,146 | pas d'impact | 11,3 – 11,3 | CAMERA_POSITION partout |
| Valley `sm-e` | +0,827 | 35,1 | 11,0 – 24,0 | **CAMERA_POSITION à −2 et −1 px**, DEM_RAY sinon |
| Nixon `hp-n` | −3,906 | 10,8 | 3,0 – 3,3 | DEM_RAY partout |
| Cahuilla `hp-n` | −2,045 | 18,9 | **0,5 – 3,1** (0,5 km à −2 et −1 px, 2,8 km à 0) | DEM_RAY partout |

- Un déplacement **horizontal** de 2 pixels change l'erreur de 0,04 km au plus, sauf `sm-e` (+0,25 km).
- Un déplacement **vertical** de 1 ou 2 pixels peut tout changer : `sm-e` passe de 11,2 km à un repli (24,0 km)
  dès −1 px, et Cahuilla de 2,8 km à 0,5 km dès −1 px. Les distances d'impact de Cahuilla passent de 18,9 km à
  21,5 km (−1 px) puis 21,7 km (−2 px), alors que le feu est à 21,6 km.
- Pour Valley `lp-n` et `pi-w`, la position de la boîte ne compte pas : l'erreur reste de 26 km ou le repli est
  toujours atteint. Leur mauvais résultat ne vient donc pas du bruit de pointage.

**Pourquoi un si petit changement d'angle déplace-t-il tant l'impact.** Le rayon touche le sol là où sa hauteur
égale celle du terrain. Au premier ordre, un décalage d'angle `Δθ` déplace l'impact de `Δd ≈ d · Δθ / α`, où `α`
est l'angle (en radians) entre le rayon et la surface du terrain au point d'impact. Pour Nixon, le rayon descend de
3,9° vers un terrain qui monte de 1,8° : `α` ≈ 5,7°, un pixel (6,5·10⁻⁴ rad) déplace l'impact de quelques dizaines de
mètres. Pour Cahuilla, le rayon descend de 2,0° vers un terrain à peu près horizontal (pente de −0,02° autour de
l'impact) : le rayon rase le sol sur des kilomètres. Un pixel représente alors 12 m de hauteur à 18,9 km, soit
l'ordre de grandeur de la précision verticale d'un MNT de surface ou de la hauteur d'un arbre ; selon que le rayon
passe juste au-dessus ou juste en dessous d'une crête, l'impact tombe sur la crête (18,9 km) ou sur le versant
suivant (21,5 km), et l'effet n'est plus linéaire. Même mécanisme pour `sm-e` : le rayon monte de 0,83° et frôle
le relief à 35 km ; 23 m de plus à cette distance (un pixel) suffisent pour qu'il passe au-dessus de tout le MNT.
Plus le rayon est rasant (grande distance, élévation proche de la pente du terrain), moins l'impact est déterminé
par le pixel choisi.

L'incertitude à cinq rayons (±0,5° sur l'élévation, soit environ 13 pixels) couvre bien ce bruit de pointage, mais
elle sous-estime l'erreur réelle dans 4 cas sur 5 (section 7) : l'erreur vient surtout d'autres sources (cap,
base du panache non visible, MNT) que du placement de la boîte.

### Test quasi indépendant : Whittier (2017)

Une sixième séquence a été évaluée **après** le choix du bas-centre, avec une vraie détection : la boîte renvoyée par le détecteur de l'équipe, et non une boîte dessinée à la main. Elle est rapportée à part : elle n'entre ni dans le tableau ci-dessus, ni dans la médiane de 11,2 km. Résultats : `reports/geolocation/known_fires_independent.csv`, produit par `scripts/geolocation/known_fires.py`, qui écrit aussi les grilles de sensibilité (cap, inclinaison, bord bas de la boîte) dans `reports/geolocation/known_fires_independent_grids.csv`.

**Chiffre principal : l'erreur par rapport au point B (Wikipédia), qui concorde avec le panache visible : 8,1 km avec les paramètres nominaux, 3,6 km après étalonnage de la caméra.** Par rapport au point CAL FIRE (A), c'est 10,0 km puis 2,5 km. Nous retenons B parce que A est à plus de 600 px du panache malgré une ligne de visée dégagée, et que notre point étalonné est dans la bonne direction mais trop proche (1,4 km, sur la crête proche) : les 2,5 km par rapport à A sont en partie une coïncidence. B est le moins favorable des deux pour le résultat étalonné (3,6 km contre 2,5 km, soit un gain de 4,5 km contre 7,4 km). CAL FIRE reste la référence des cinq autres séquences, sans changement.

**Entrée.** Séquence `20170708_Whittier_syp-n-mobo-c` (caméra `syp-n`, partition test de FIgLib), image `1499546623_+00360.jpg` du 8 juillet 2017 à 20:43:43 UTC, 3072 × 2048. La boîte est [1350,6 ; 818,0 ; 1721,4 ; 1147,6] en pixels de l'image d'origine. Elle a été convertie depuis la tuile de 1856 × 1040 du détecteur (x · 3072 / 1856 et (y + 352) · 2048 / 1392). La conversion est exacte : elle redonne les coordonnées entières 816, 204, 1040, 428 de la tuile, et correspond à `resize [1392, 1856]` et `crop_top_px 352` de la configuration du détecteur. Comme l'image d'origine fait déjà 3072 × 2048, `rescale_box` ne change rien.

**Deux références.** A : position CAL FIRE (34,55096 ; −119,9494), la référence des cinq autres séquences, rapportée ici à côté du chiffre principal. B : position de Wikipédia (34,567 ; −119,953), qui concorde avec le panache visible : c'est la référence du chiffre principal. Elles sont distantes de 1,8 km ; la caméra est à 3,79 km de A (azimut 45,58°) et à 5,03 km de B (azimut 28,19°).

**Étalonnage de la caméra pour cette image.** Avec `cameras.json` tel quel (cap 0°, inclinaison 0°, champ de 90°), la boîte pointe vers le nord, alors que A est à 45,6°. La caméra a donc été étalonnée sur cette image, **sans utiliser la position du feu** : l'horizon extrait de l'image (2180 colonnes) est comparé à l'horizon du MNT Copernicus GLO-30 rendu depuis la position et la hauteur de la caméra (courbure terrestre et réfraction de 0,13), et le cap, l'inclinaison et la focale sont ajustés avec une perte robuste.

- **Cap 22,43° ± 1,5° et inclinaison −10,19° ± 1,0°** (la caméra regarde vers le bas). L'incertitude du cap couvre l'écart type du rééchantillonnage (0,8°) et l'étendue entre modèles d'objectif et fenêtres de colonnes (20,5° à 23,3°) ; celle de l'inclinaison va de −9,4° à −11,1°.
- **Roulis non nécessaire** : avec un roulis libre, il vaut −0,18° et l'écart quadratique passe de 5,7 à 5,5 px.
- **Objectif non sténopé.** Un sténopé de 90° (le modèle de `locate()`) laisse environ 20 px d'écart quadratique sur l'horizon (18 à 22 px selon le cap), et ne permet même pas de fixer le cap ; un objectif équisolide (focale de 1701 px) en laisse **5,7 px** (0,19°). La figure ci-dessous montre les trois courbes. Aucune échelle de degrés n'est incrustée dans l'image ni dans la vidéo de la séquence (une légende et l'heure seulement) : l'objectif a été vérifié sur l'horizon, pas sur des graduations.
- **Vérifications qui n'ont pas servi à l'ajustement.** Le barrage Bradbury (34,58278 ; −119,98056) est prédit en (844, 1048) pour (780, 1022) environ observé, et la carrière Bee Rock (34,5536 ; −119,9778, coordonnées approximatives) en (952, 1188) pour (950, 1190) observé. Avec 0° et 0°, ces repères tomberaient à plus de 600 px.

L'étalonnage est enregistré dans `src/emberwatch/geolocation/camera_calibrations.json` (entrée datée, valable pour cette séquence) et lu par `calibrations.calibrated_camera`, qui ne remplace que le cap et l'inclinaison, car `locate()` est un modèle sténopé. `cameras.json` n'est pas modifié et `locate()` ne lit pas ce fichier. L'ajustement lui-même (horizon de l'image contre horizon du MNT) a été fait avec des scripts de travail non versionnés : seuls ses résultats sont enregistrés.

![Image de la séquence Whittier avec la boîte du détecteur et la position attendue des points A et B](figures/m5_whittier_image.png)

*Data courtesy of HPWREN, University of California San Diego (https://www.hpwren.ucsd.edu/). FIgLib : Dewangan et al. (2022). Les positions de A et de B sont calculées avec l'étalonnage de cette image.*

*HPWREN data are not intended to be used as a decision-making tool, or as a replacement for such tools.* Cette phrase, que HPWREN demande dans toute publication, vaut pour tout le chapitre : les positions calculées ici sont proposées à un opérateur, qui confirme ou rejette l'alerte.

![Horizon observé et horizon du MNT projeté avec deux modèles d'objectif](figures/m5_whittier_horizon.png)

*Horizon extrait d'une image FIgLib. Data courtesy of HPWREN, University of California San Diego (https://www.hpwren.ucsd.edu/). MNT Copernicus GLO-30.*

**Résultats** (ancrage au bas-centre de la boîte, même MNT, même méthode que le tableau principal).

| Boîte et paramètres de la caméra | Méthode | Impact (km) | **Erreur / B, principale (km)** | Erreur / A, CAL FIRE (km) | Erreur de cap / B (°) | Erreur de cap / A (°) | Incertitude (km) |
|---|---|---|---|---|---|---|---|
| Tuile du détecteur M3 (+360 s), nominaux de `cameras.json` (cap 0°, inclinaison 0°) | DEM_RAY | 12,2 | **8,1** | 10,0 | −28,2 | −45,6 | 1,6 |
| Tuile du détecteur M3 (+360 s), étalonnés (cap 22,43°, inclinaison −10,19°) | DEM_RAY | 1,4 | **3,6** | 2,5 | −5,8 | −23,2 | 1,2 |
| Boîte YOLO M2 de la démo (+240 s), étalonnés (mêmes cap et inclinaison), hors protocole | DEM_RAY | 4,4 | 0,67 | 1,5 | −2,4 | −19,8 | 0,7 |

Un déplacement de la boîte de ±1 ou ±2 pixels (bord bas) ou de ±2 pixels en horizontal change l'erreur de 40 m au plus avec les paramètres nominaux et de 5 m au plus avec les paramètres étalonnés (le détail est dans le fichier CSV).

**Une seconde boîte, celle de la démo (ligne ajoutée après coup, hors protocole).** La plateforme du membre 2 affiche une alerte Whittier produite par son propre pipeline : détecteur YOLO M2 (`yolo-smoke-sahi-k2of5@0.1`) et règle de persistance, sur les images FIgLib de la séquence (`scripts/frame_detection/build_demo_mocks.py`, sur la branche `feature/ui-platform` du membre 2, pas encore dans `develop` au 20 décembre). L'alerte se déclenche à +240 s (image `1499546503_+00240.jpg`, 20:41:43 UTC) avec la boîte [1489,8 ; 984,7 ; 1763,1 ; 1079,9] en pixels de l'image de 3072 × 2048, soit 273 × 95 px : une boîte serrée, et non une tuile. Elle n'a pas été choisie par nous et n'a servi à régler aucun paramètre (ni l'étalonnage, ni l'ancrage, ni les grilles ci-dessous) : nous l'avons lue après coup, avec le même étalonnage daté et le même `locate()`. Le chiffre principal reste celui de la tuile ; cette ligne s'y ajoute sans le remplacer. L'étalonnage a été ajusté sur l'image à +360 s et il est appliqué à cette image antérieure de la même séquence (même visée supposée). La ligne et toute sa sensibilité viennent de `scripts/geolocation/known_fires.py` : la ligne est dans `known_fires_independent.csv` (image `1499546503_+00240.jpg`), les grilles dans `known_fires_independent_grids.csv` (une ligne par cas, puis une ligne `SUMMARY` par grille, avec le nombre de cas où B est dans le cercle d'incertitude). Les fichiers de `reports/` ne sont pas versionnés : le script les refait avec le MNT.

Avec le cap 22,43° et l'inclinaison −10,19°, `locate()` place cette alerte en (34,5627 ; −119,9581), à **4,4 km** de la caméra, à **0,67 km** de B et à **1,5 km** de A, avec une incertitude de ± 724 m : B est dans le cercle d'incertitude, A à 0,8 km de son bord. L'azimut de la boîte est à −2,4° de B et à −19,8° de A. Le bas de la boîte (ligne 1080) est environ 30 px sous la base du panache lue à l'œil (ligne 1048 environ, ± 15 px, sur l'image à +360 s), contre 100 px pour la tuile. Avec les paramètres nominaux de `cameras.json`, la même boîte donne une position à 18 km de la caméra, à 13,6 km de B.

Sensibilité de cette ligne :

- **étalonnage, grille de la tuile** (`fit_range` : cap 20,5° à 24,0°, inclinaison −9,4° à −11,1°, 15 cas) : erreur de 0,22 à 0,97 km par rapport à B et de 1,37 à 2,35 km par rapport à A (tuile : 1,6 à 3,7 km et 1,4 à 2,6 km) ;
- **incertitude complète de l'ajustement** (`stated_uncertainty` : cap ± 1,5°, inclinaison ± 1,0°, grille de 5 × 5) : B de 0,12 à 0,94 km, A de 1,36 à 2,41 km, impact de 4,1 à 5,6 km ; B est dans le cercle d'incertitude dans 12 cas sur 25 ;
- **bord bas déplacé de −60 et de +30 px** (`bottom_row` : étalonnage central) : B de 0,67 à 1,26 km (1,26 km à −60 px, 0,98 km à +30 px), A de 1,38 à 3,00 km, impact de 4,1 à 6,3 km ;
- **les deux ensemble** (`combined` : cap, inclinaison et bord bas à trois valeurs chacun, 27 cas) : B de 0,25 à 3,66 km, A de 1,35 à 3,70 km. Le pire cas (inclinaison −11,19° avec le bord bas 30 px plus bas, aux trois valeurs du cap : 3 cas sur 27) repose le rayon sur la crête proche à 1,4 km, comme la tuile ; 18 cas sur 27 restent à moins de 1 km de B.

**Conclusion.** Avec la caméra étalonnée, c'est la boîte qui limite la distance (le bas de la tuile touche la crête proche à 1,4 km, celui de la boîte YOLO la dépasse et atteint 4,4 km), ce qui rejoint la limite du chapitre M3 (section 9) ; c'est une seule séquence, dont le résultat dépend de quelques dizaines de pixels et de l'inclinaison, et non une précision de `locate()`.

**À lire avec ces réserves.**

- **La boîte est une tuile, et son bas touche la crête proche.** Ce n'est pas une boîte serrée sur la fumée : c'est une tuile de 224 × 224 px du détecteur (370 × 330 px dans l'image d'origine), dont le bord bas (ligne 1148) est environ 100 px sous la base visible du panache (ligne 1048 environ, lue à l'œil, ± 15 px). Le rayon étalonné (élévation −14,79°) touche la crête du premier plan à **1,4 km** de la caméra, alors que le feu est à 3,8 et 5,0 km. L'erreur est donc surtout une erreur de distance : passer de 8,1 km à 3,6 km (de 10,0 km à 2,5 km par rapport à A) ne prouve pas que `locate()` fonctionne. Un calcul fait après coup, avec le rayon de l'objectif ajusté passant par la base du panache lue à l'œil, tombe à 0,8 km de B et à 2,6 km de A ; ce n'est pas un résultat du protocole.
- **Sensibilité à l'inclinaison (rayon rasant).** Quand le cap varie de 20,5° à 24,0° et l'inclinaison de −9,4° à −11,1° (grille `fit_range` du fichier des grilles), l'erreur varie de 1,6 à 3,7 km pour B (le chiffre principal) et de 1,4 à 2,6 km pour A. Elle ne dépend presque que de l'inclinaison : à −9,4° le rayon passe au-dessus de la crête et tombe près de A et de B, à −10,2° ou moins il touche la crête. C'est le même mécanisme que pour Cahuilla (section 7), mais ici la cause est l'incertitude de l'étalonnage et non le pointage de la boîte.
- **L'objectif n'est pas modélisé.** `locate()` suppose un sténopé et n'applique que le cap et l'inclinaison. Au bas de la boîte, l'élévation de l'objectif ajusté (−14,36°) diffère de celle du sténopé étalonné (−14,79°) de 0,4°.
- **Le point A est incohérent avec le panache visible.** Avec l'étalonnage, B devrait apparaître en (1703, 1078), près de la base du panache (colonne 1560 environ), et A en (2200, 1142), à plus de 600 px à droite, dans les collines, alors que la ligne de visée vers A est dégagée. L'azimut de la boîte (22,4°) est à 5,8° de B et à 23,2° de A. Soit A, un point de signalement, ne désigne pas le départ du panache visible, soit l'étalonnage est faux de plus de 20°, ce que l'horizon, le barrage et la carrière excluent. C'est pourquoi le chiffre principal est l'erreur par rapport à B. L'erreur par rapport à A reste rapportée, mais elle est en partie une coïncidence : le point étalonné est dans la bonne direction et trop proche (1,4 km). B n'est pas non plus une vérité terrain mesurée (position d'une encyclopédie), et c'est le moins favorable des deux pour le résultat étalonné.
- **Ce test n'est pas indépendant au sens strict.** La boîte, le panache et le résultat avec les paramètres nominaux ont été vus avant l'ajustement ; l'étalonnage n'a utilisé ni la position du feu ni la boîte, mais l'ordre des opérations ne l'empêche pas d'être influencé.

**Vérification au bord de l'image.** Le même cap et la même inclinaison (22,43° et −10,19°) servent à comparer les deux modèles d'objectif là où ils diffèrent le plus, sans rien réajuster. Le repère est le panache de l'incendie Alamo (déclaré le 6 juillet 2017), visible au bord gauche de l'image : son noyau ascendant est vers la colonne 185 (± 30), ligne 700 environ, hors des colonnes 600 à 2800 de l'ajustement. Le panache s'élève : seul l'azimut est utilisé. Deux références donnent l'azimut attendu depuis la caméra. D'abord le point publié par CAL FIRE (35,0179 ; −120,3223, près du lac Twitchell, fiche de l'incendie Alamo), à 62,9 km et 330,1° : c'est le point de départ, deux jours avant l'image. Ensuite les détections VIIRS de 375 m (NASA FIRMS) du 8 juillet à 20:38 UTC, cinq minutes avant l'image, qui donnent l'étendue du feu ce jour-là : 200 détections entre 324,5° et 336,7° d'azimut, médiane 333,7°, à 49 à 62 km. Ces détections et le calcul ne sont pas versionnés.

| Modèle d'objectif | Colonne prédite pour le point CAL FIRE (observée : 185) | Azimut déduit de la tête du panache | Erreur / médiane VIIRS | Étendue VIIRS (324,5° à 336,7°) |
|---|---|---|---|---|
| Sténopé de 90° (`locate()`) | −454 (hors de l'image) | 341,1° (339,0° à 343,2°) | +7,4° | **hors de l'étendue**, 4,4° après la limite est ; avec son propre meilleur ajustement (cap 20,9°, inclinaison −10,7°) : 339,6°, encore 2,9° après |
| Équisolide (ajusté) | 29 (bord de l'image) | 335,9° (333,2° à 338,5°) | +2,2° | **dans l'étendue**, près de la limite est (l'intervalle la dépasse de 1,8°) |

Les intervalles tiennent compte de la lecture de la colonne (155 à 215), du cap (± 1,5°) et de l'inclinaison (± 1,0°). Contre le point CAL FIRE seul, les erreurs sont de +11,0° (sténopé) et de +5,8° (équisolide), mais ce point n'est plus la position du feu le 8 juillet. Avec le sténopé, la tête du panache est hors de l'étendue des détections quel que soit l'étalonnage essayé. Mais c'est la tête que l'on lit, et la fumée s'étire à sa droite : l'azimut de la base du panache est plus petit que celui de la tête. Une inclinaison du panache de 4,4° (environ 4 km à cette distance) suffirait à ramener le sténopé à la limite de l'étendue, alors que l'équisolide est déjà dedans sans cette correction.

Cette vérification reste limitée : une seule image, un seul panache lu à l'œil sur une image voilée, une tête de panache décalée sous le vent de sa base, et un écart entre les deux modèles de 5,2° pour une étendue de détections de 12°. Elle soutient le modèle équisolide au bord de l'image, elle ne le prouve pas.

## 8. Limites

- **Échantillon minuscule.** 5 séquences, mais seulement 3 incendies (trois des séquences sont des vues du
  même incendie Valley) et 4 points de vue (`hp-n` sert deux fois). Aucun intervalle de confiance n'a de sens ;
  la médiane et le maximum suffisent, un 90e centile sur 5 valeurs n'aurait aucun intérêt. Les distances
  caméra-incendie vont de 9,8 à 24,1 km : rien n'est testé au-delà.
- **Choix fait après avoir vu les données.** Le bas-centre de la boîte a été retenu après avoir regardé ces 5
  séquences : c'est un réglage sur le jeu de test, pas une validation indépendante. Whittier (section 7) a été
  évalué après ce choix, mais ce test n'est que quasi indépendant (réserves ci-dessus) et ne compte qu'une séquence.
- **Vérité terrain approximative.** Les positions CAL FIRE sont des points de signalement (souvent une
  intersection de routes), pas des points d'ignition mesurés ; les boîtes sont dessinées à la main.
- **Calibration de 2026 sur des séquences de 2020 à 2025.** Les caps viennent d'une calibration HPWREN de 2026
  (105 sur 123) ; les caméras ont pu bouger. L'écart de cap observé (−6,94° à +5,62°) est compatible avec ce
  décalage mais ne le prouve pas. Le cas `lo-s-mobo-c` (23° d'écart) montre l'ordre de grandeur possible.
- **Cap, inclinaison et objectif nominaux parfois très faux.** `cameras.json` donne un cap, une inclinaison
  (0° partout) et un champ de 90° issus de la calibration HPWREN de 2026, valables pour le sténopé de `locate()`.
  Sur l'image Whittier de 2017, la caméra `syp-n` avait un cap décalé de 22°, une inclinaison de −10° et un objectif
  de type fisheye, que le sténopé ne suit pas (20 px contre 5,7 px sur l'horizon). Les autres caméras peuvent
  être touchées : aucune n'a été vérifiée avec la même méthode, et une inclinaison nulle est une valeur nominale,
  pas une mesure.
- **Un seul modèle d'objectif.** `locate()` utilise un sténopé alors que, pour le moins cette caméra de 2017, l'objectif
  est de type fisheye (horizon et vérification au bord de l'image, section 7). Un modèle d'objectif par caméra (ou par
  période) est un travail futur.
- **Changement de taille d'image.** Une partie des caméras a changé de taille d'image (28 caméras ont vu
  2048 × 1536 et 3072 × 2048). La séquence `pi-w` de 2020 est en 2048 × 1536 : sa boîte est remise à l'échelle
  avec l'hypothèse d'un champ horizontal inchangé, non vérifiée.
- **Base du panache cachée derrière une crête.** Pour les trois vues de Valley, la base visible du panache n'est
  probablement pas sur le sol : le rayon passe alors au-dessus du relief ou le touche trop loin (`lp-n` :
  26,7 km). Cette explication est cohérente avec les erreurs, mais nous ne l'avons pas démontrée.
- **Sensibilité au pixel.** Sur Cahuilla, un pixel de plus ou de moins sur le bord inférieur fait passer
  l'erreur de 2,8 à 0,5 km, et sur `sm-e` d'un impact à un repli. Les erreurs individuelles du tableau sont donc
  à lire avec une marge de ce type pour tout rayon rasant, et les boîtes ont été dessinées à la main.
- **MNT de surface.** GLO-30 contient la canopée et le bâti, et `height_m` est supposé référencé au même
  niveau que le MNT.
- **Paramètres non réglés.** Coefficient de réfraction (0,13) et erreur d'élévation (±0,5°) sont des valeurs
  standard, pas des valeurs ajustées ; pas de modèle de distorsion de l'objectif ; les 17 caps nominaux ne
  sont pas marqués incertains.
- **Pas encore mesuré.** L'erreur sur de vrais incendies de Tunisie n'existe pas (pas de caméras) ; l'erreur
  de localisation par rapport à des périmètres de feu n'a pas été évaluée.

## Références

- HPWREN, liste des sites et calibrations : <https://www.hpwren.ucsd.edu/cameras/sites.js>, <https://www.hpwren.ucsd.edu/cameras/calibration.js>
- FIgLib : <https://cdn.hpwren.ucsd.edu/HPWREN-FIgLib-Data/index.html>
- HPWREN, conditions d'utilisation des données (CC BY-NC 4.0, ligne de crédit et phrase demandée dans les publications) : <https://www.hpwren.ucsd.edu/cc.html>
- Dewangan, A. et al. (2022). FIgLib & SmokeyNet: Dataset and Deep Learning Model for Real-Time Wildland Fire Smoke Detection. *Remote Sensing*, 14(4), 1007. <https://doi.org/10.3390/rs14041007>
- Copernicus DEM GLO-30 (© DLR e.V. 2010-2014 et © Airbus Defence and Space GmbH 2014-2018, fourni sous licence COPERNICUS par l'Union européenne et l'ESA) : <https://registry.opendata.aws/copernicus-dem/>
- CAL FIRE, fiches d'incendie : <https://www.fire.ca.gov/incidents/2020/9/5/valley-fire>, <https://www.fire.ca.gov/incidents/2024/7/29/nixon-fire>, <https://www.fire.ca.gov/incidents/2025/6/10/cahuilla-fire>, <https://www.fire.ca.gov/incidents/2017/7/8/whittier-fire>, <https://www.fire.ca.gov/incidents/2017/7/6/alamo-fire>
- NASA FIRMS, détections actives VIIRS S-NPP à 375 m (traitement standard), 8 juillet 2017 : <https://firms.modaps.eosdis.nasa.gov/>
- Test Whittier : point B de l'article « Whittier Fire » de Wikipédia ; repères de vérification du barrage Bradbury (Wikipédia) et de la carrière Bee Rock (TopoQuest, coordonnées approximatives). Images et horizon : HPWREN / UC San Diego, FIgLib.
