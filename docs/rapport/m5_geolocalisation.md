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
24 dalles au total, dont 22 sur disque (652 Mo) et 2 dalles de mer ouverte lues comme 0 m.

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

## 8. Limites

- **Échantillon minuscule.** 5 séquences, mais seulement 3 incendies (trois des séquences sont des vues du
  même incendie Valley) et 4 points de vue (`hp-n` sert deux fois). Aucun intervalle de confiance n'a de sens ;
  la médiane et le maximum suffisent, un 90e centile sur 5 valeurs n'aurait aucun intérêt. Les distances
  caméra-incendie vont de 9,8 à 24,1 km : rien n'est testé au-delà.
- **Choix fait après avoir vu les données.** Le bas-centre de la boîte a été retenu après avoir regardé ces 5
  séquences : c'est un réglage sur le jeu de test, pas une validation indépendante.
- **Vérité terrain approximative.** Les positions CAL FIRE sont des points de signalement (souvent une
  intersection de routes), pas des points d'ignition mesurés ; les boîtes sont dessinées à la main.
- **Calibration de 2026 sur des séquences de 2020 à 2025.** Les caps viennent d'une calibration HPWREN de 2026
  (105 sur 123) ; les caméras ont pu bouger. L'écart de cap observé (−6,94° à +5,62°) est compatible avec ce
  décalage mais ne le prouve pas. Le cas `lo-s-mobo-c` (23° d'écart) montre l'ordre de grandeur possible.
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
- Copernicus DEM GLO-30 (© DLR e.V. 2010-2014 et © Airbus Defence and Space GmbH 2014-2018, fourni sous licence COPERNICUS par l'Union européenne et l'ESA) : <https://registry.opendata.aws/copernicus-dem/>
- CAL FIRE, fiches d'incendie : <https://www.fire.ca.gov/incidents/2020/9/5/valley-fire>, <https://www.fire.ca.gov/incidents/2024/7/29/nixon-fire>, <https://www.fire.ca.gov/incidents/2025/6/10/cahuilla-fire>
