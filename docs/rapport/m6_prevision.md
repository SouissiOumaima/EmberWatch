# M6 — Prévision de la propagation des feux au lendemain

Ce chapitre décrit le module M6 : à partir de cartes géospatiales du jour (météo, relief, végétation, feu actif), estimer pour chaque pixel la **probabilité qu'il soit en feu le lendemain**. Tous les chiffres viennent des fichiers de `reports/forecasting/`, des journaux d'entraînement, de MLflow et des notebooks du dépôt. Les quatre parts de feu par année de la section 1 viennent du contrôle d'intégrité des données.

Deux jeux de données sont utilisés. NDWS, petit et rapide, sert à valider le protocole d'évaluation et les modèles de base. WildfireSpreadTS, multi-jours et à 375 m, sert à comparer les modèles avancés et à produire le prototype final.

---

## 1. Données

| | Next Day Wildfire Spread (NDWS) | WildfireSpreadTS (WSTS) |
|---|---|---|
| Référence | Huot et al., 2022 (arXiv:2112.02447) | Gerard et al., NeurIPS 2023 (Datasets and Benchmarks) |
| Licence | CC BY 4.0 | CC BY 4.0 |
| Taille du téléchargement | 3,96 Go | 48,4 Go (une archive zip) |
| Contenu | 18 545 échantillons (train 14 979, eval 1 877, test 1 689) | 607 feux, 13 607 images journalières |
| Zone et période | États-Unis continentaux, 2012–2020 | ouest des États-Unis, 2018–2021 |
| Résolution | 1 km, tuiles de 64 × 64 km | 375 m, images complètes par feu et par jour |
| Variables | 11 variables explicatives (relief, vent, températures, humidité, précipitations, indice de sécheresse, NDVI, composante d'énergie libérée, population) et le masque de feu du jour t | 23 bandes par jour (météo, relief, végétation MODIS/VIIRS, occupation du sol, prévisions, détections de feu actif) |
| Cible | masque de feu au jour t + 1 | masque de feu au jour t + 1 |

Feux et fichiers de WildfireSpreadTS par année (taille compressée) :

| Année | Feux | Fichiers | Taille |
|---|---|---|---|
| 2018 | 176 | 3 773 | 13,6 Go |
| 2019 | 74 | 1 425 | 5,2 Go |
| 2020 | 201 | 4 292 | 15,5 Go |
| 2021 | 156 | 4 117 | 14,0 Go |

### Déséquilibre des classes

Le feu est rare, ce qui rend l'exactitude inutilisable : on évalue l'**AP** (average precision) et le **F1** sur la classe feu.

- **NDWS :** environ 1 % des pixels brûlent le lendemain (1,07 % sur train ; 1,44 % sur eval et 1,32 % sur test une fois les pixels incertains et le bord exclus, `ndws_baselines.csv`), soit environ 90 pixels sans feu pour un pixel en feu. 2,4 % des labels sont incertains (nuages, données manquantes) et ignorés.
- **WildfireSpreadTS, images complètes de 2021 (test) :** 254 818 204 pixels, **0,29 %** de pixels en feu sur les jours cibles, c'est-à-dire à partir du jour 6 (`wildfirespreadts_fold1_baselines.csv`, `test_fire_fraction` = 0,0029). Sur les 3 337 fenêtres de test, 956 (28,7 %) n'ont aucun pixel en feu le jour cible (`wildfirespreadts_windows.csv`).
- **WildfireSpreadTS, tous les jours des images complètes :** la part de pixels en feu est de **0,128 % en 2018, 0,040 % en 2019, 0,196 % en 2020 et 0,245 % en 2021**. Ces quatre valeurs viennent du contrôle d'intégrité des données, et non des fichiers de `reports/forecasting/`. La part du test (0,29 %) est plus élevée que celle de 2021 sur tous les jours (0,245 %), car la règle du jour 6 écarte les premiers jours de chaque feu, souvent sans pixel en feu.
- Les recadrages (crops) centrés sur les feux contiennent environ deux fois plus de pixels en feu que les images complètes (voir 2.2).

---

## 2. Choix de prétraitement

### 2.1 Cube de données et normalisation

- Chaque échantillon est un cube **C × H × W** (T × C × H × W pour WildfireSpreadTS), converti en HDF5 (un fichier par feu) pour une lecture rapide.
- **Normalisation sur les années d'entraînement uniquement** : moyenne, écart-type et percentiles d'écrêtage sont calculés sur 2018–2019 (WSTS) ou sur le split train (NDWS), puis appliqués tels quels à la validation et au test. Les couches catégorielles (masque de feu, occupation du sol) ne sont pas normalisées.
- **Valeurs manquantes cachées dans NDWS.** Les données contiennent des valeurs physiquement impossibles : températures à 0 K, directions de vent allant jusqu'à −150 000 degrés, ERC jusqu'à −754. Elles sont traitées comme manquantes grâce à des plages physiques fixées dans `configs/forecasting/default.yaml` (au plus 0,4 % de valeurs manquantes par canal ; les températures et l'humidité manquent ensemble sur 0,36 % des valeurs, car des tuiles météo entières sont absentes). Les petites précipitations négatives (jusqu'à environ −0,1 mm) sont des artefacts d'interpolation, conservées puis écrêtées.

### 2.2 Crops pour l'entraînement, images complètes pour le test

Les fichiers HDF5 de WildfireSpreadTS sont de deux types :

- **Crops** autour des détections de chaque feu : 1,57 Go en 2018, 0,57 Go en 2019, 1,99 Go en 2020 et 1,81 Go en 2021. Au total : 48,4 Go (archive Zenodo) → 5,9 Go de crops HDF5, soit environ 8 fois moins.
- **Images complètes** (années 2020 et 2021 seulement) : 3,70 Go pour 2020 et 3,26 Go pour 2021.

Le recadrage dépend des détections de **tout l'événement, jours futurs compris** : il révèle donc où le feu va. Il double environ la part de pixels en feu. Des crops construits à partir de détections futures **fuiraient de l'information** vers le test et fausseraient AP et F1. On utilise donc les crops seulement là où cela ne peut pas biaiser les métriques :

| Étape | Années | Données |
|---|---|---|
| Entraînement | 2018, 2019 | crops |
| Arrêt anticipé (meilleure époque) | 2020 | crops |
| Choix du seuil F1 | 2020 | images complètes |
| Test (AP, précision, rappel, F1) | 2021 | images complètes |

Les deux types de fichiers ne partagent jamais un dossier (le script de conversion le refuse).

### 2.3 Canal 17 supprimé

La bande 17 (précipitations prévues) change de sens dans les fichiers sources :

| Période | Nom de la bande | Comportement |
|---|---|---|
| jusqu'au 2019-11-07 | `total_precipitation_surface_sum` | environ 30 à 40 fois la pluie observée |
| 2019-11-08 à 2021-03-22 | `total_precipitation_surface_last` | environ 12 fois la pluie observée |
| à partir du 2021-03-23 | `total_precipitation_surface_last` | 73 à 95 % de pixels nuls par mois |

La dernière période couvre 97,5 % des jours de test et aucun jour d'entraînement ni de validation : le modèle verrait au test une variable qu'il n'a jamais vue. Le canal est supprimé, ce qui laisse **22 canaux d'entrée**. Les canaux sont sélectionnés par **indice** et non par nom, car l'attribut `channels` du fichier ne contient que les noms du premier jour de chaque feu (trois feux affichent `_sum` sur 27 jours qui sont en réalité `_last`).

L'ensemble de variables **« végétation »** utilisé pour les modèles de la section 5 comprend 7 canaux.

### 2.4 Trous de NDVI en 2021

Le NDVI et l'EVI2 sont absents sur **19,6 %** des pixels de 2021, contre 2,0 % en 2018, 1,7 % en 2019 et 6,0 % en 2020, surtout en juillet et en août 2021. 74 des 156 feux de 2021 ont au moins 5 jours consécutifs sans NDVI (jusqu'à 16). Les trous viennent des fichiers sources. Les bandes VIIRS manquent aussi plus souvent en 2021 (10,8 %), par trous d'au plus 3 jours. Les trous sont comblés dans le temps par la dernière valeur disponible, et un masque de données manquantes est ajouté en entrée. C'est une **différence connue entre entraînement et test** : le modèle est testé sur plus de valeurs répétées qu'il n'en a vu à l'entraînement.

### 2.5 Règle du jour 6

Seuls de vrais jours servent d'entrées, et le premier jour cible de chaque feu est le **jour 6** (comptés à partir de 1), ce qui laisse jusqu'à 5 jours d'historique réels. Les modèles à 1, 3 et 5 jours d'entrée sont ainsi évalués sur les mêmes jours cibles : la validation et le test comptent exactement les mêmes fenêtres quel que soit le nombre de jours (3 287 en validation, 3 337 en test ; `wildfirespreadts_windows.csv`). Le nombre de fenêtres d'entraînement varie de 4 948 (1 jour) à 3 948 (5 jours).

---

## 3. Protocole

- **Pli 1** du protocole de WildfireSpreadTS : entraînement sur **2018–2019**, validation sur **2020**, test sur **2021**. 250 feux d'entraînement, 201 de validation, 156 de test.
- **Métrique principale : AP** sur les pixels en feu, calculée sur tous les pixels de test. Elle ne dépend pas du seuil. Comme les 255 millions de pixels de test ne tiennent pas en mémoire, l'AP est calculée avec un histogramme de scores (2^18 casiers) ; avec 2^14 casiers l'écart est inférieur à 0,0002 (par exemple U-Net 0,5135 et 0,5134).
- **F1, précision et rappel** à un seuil unique choisi sur la validation (**images complètes de 2020**) puis appliqué tel quel au test. Le seuil n'est jamais choisi sur le test.
- Même protocole que le papier NDWS : pixels incertains ignorés, bord d'un pixel exclu sur NDWS.
- L'entraînement utilise une BCE pondérée (`pos_weight` = 236 pour WSTS) et l'arrêt anticipé se fait sur l'AP des crops de 2020 (patience 10).

---

## 4. Résultats sur NDWS

Test, protocole du papier (`ndws_baselines.csv`) :

| Modèle | AP | Précision | Rappel | F1 | Seuil |
|---|---|---|---|---|---|
| Persistance | 0,108 | 0,359 | 0,273 | 0,310 | 0,5 |
| Régression logistique (3 × 3 voisins) | 0,200 | 0,307 | 0,394 | 0,345 | 0,034 |
| U-Net | 0,258 | 0,258 | 0,502 | 0,341 | 0,386 |

(Sur le split eval, plus difficile : persistance 0,061, régression logistique 0,112, U-Net 0,210.)

### Reproduction du papier

Les deux modèles de base reproduisent les valeurs publiées (Huot et al., 2022), ce qui valide le protocole d'évaluation et le prétraitement :

| Test | AP (papier) | AP (ici) | Précision (papier / ici) | Rappel (papier / ici) |
|---|---|---|---|---|
| Persistance | 0,115 | 0,108 | 0,357 / 0,359 | 0,273 / 0,273 |
| Régression logistique | 0,198 | 0,200 | 0,325 / 0,307 | 0,353 / 0,394 |

L'AP de la persistance est un peu plus basse que celle du papier. Une hypothèse, non vérifiée, est que le papier intègre différemment la courbe précision-rappel d'un prédicteur binaire. Précision et rappel de la persistance coïncident presque exactement.

La persistance est faible parce que le feu se déplace beaucoup en un jour : parmi les pixels qui brûlent au jour t ou t + 1, seulement 17,6 % brûlent les deux jours (49 % de nouveaux pixels, 33 % de pixels éteints).

### U-Net : taille du modèle et surapprentissage

Le U-Net (recadrages aléatoires de 32 × 32, perte BCE pondérée) bat la régression logistique de 5,7 points d'AP (0,258 contre 0,200). Une ablation faite sur le notebook Colab (prétraitement légèrement différent de celui du dépôt, AP du U-Net de 25,8 % et F1 de 35,0 % sur test) compare deux configurations :

| Configuration | Paramètres | Meilleur AP eval | Comportement |
|---|---|---|---|
| base 32, dropout 0,1, LR 1e-3, weight decay 1e-4 | 1,9 M | 19,8 % (époque 4) | surapprentissage rapide : l'AP eval baisse après l'époque 4 |
| **base 16, dropout 0,3, LR 3e-4, weight decay 1e-3** | **0,48 M** | **20,0 %** (époque 21) | courbe stable, pas de surapprentissage |

Une régularisation plus forte supprime le surapprentissage, et un modèle quatre fois plus petit atteint le même niveau. L'AP plafonne autour de 20 % sur eval quelle que soit la taille : sur NDWS, une seule journée d'entrée à 1 km limite la prévision, plus que le modèle. L'AP eval varie d'environ ± 0,5 point d'une époque à l'autre, et l'écart entre eval et test est important.

---

## 5. Résultats sur WildfireSpreadTS (pli 1)

Test 2021, images complètes (254,8 millions de pixels, 0,29 % de feu), 7 canaux « végétation », une graine (`wildfirespreadts_fold1_results.csv`) :

| Modèle | AP validation 2020 (images complètes) | AP test | Précision | Rappel | F1 | Seuil | Meilleure époque | AP / persistance | Rapport du papier |
|---|---|---|---|---|---|---|---|---|---|
| Persistance | 0,1959 | 0,2872 | 0,534 | 0,535 | 0,535 | 0,5 | – | 1,00 | 1,00 |
| Régression logistique | 0,2805 | 0,4033 | 0,507 | 0,569 | 0,536 | 0,032 | – | 1,40 | 1,45 |
| U-Net (dernier jour), 1,93 M paramètres | 0,4082 | 0,5135 | 0,507 | 0,604 | 0,551 | 0,987 | 21 | 1,79 | 1,70 |
| ConvLSTM (T = 5 jours), 0,89 M paramètres | 0,4187 | 0,5191 | 0,514 | 0,600 | 0,553 | 0,990 | 14 | 1,81 | 1,59 |

Le rapport du papier pour UTAE est de 1,93 ; UTAE n'est pas entraîné ici. L'arrêt anticipé a arrêté l'U-Net à l'époque 31 et le ConvLSTM à l'époque 24.

La colonne « AP validation 2020 » est calculée sur les images complètes de 2020, celles qui servent à choisir le seuil. La figure des courbes d'entraînement montre en revanche l'AP sur les recadrages de 2020, qui sert à l'arrêt anticipé (0,4204 pour le ConvLSTM et 0,4098 pour le U-Net) : les deux valeurs diffèrent légèrement (0,4187 et 0,4082 sur les images complètes).

![AP et F1 des quatre modèles sur le test 2021](figures/fold1_test_ap_f1.png)

![Perte d'entraînement et AP de validation sur les recadrages 2020, par époque (U-Net et ConvLSTM)](figures/fold1_training_curves.png)

![Feu au jour t, feu réel au jour t + 1 et probabilité calibrée du ConvLSTM (échelle logarithmique) sur quatre feux de test](figures/fold1_examples.png)

La troisième figure montre quatre fenêtres de test choisies par règle : l'exemple de l'export I6, puis les fenêtres aux 90e, 50e et 10e centiles de l'AP du ConvLSTM parmi celles qui ont au moins 200 pixels en feu le jour cible. Les probabilités sont calibrées (section 6), donc la première ligne correspond à l'export I6.

### Persistance : contrôle du pipeline

La persistance n'a aucun paramètre : sa valeur ne dépend que des données et du protocole. Le contrôle est confirmé sur les deux années dont nous avons les images complètes :

| Année | AP persistance (ici) | AP persistance (papier, Table 2) |
|---|---|---|
| 2020 (validation) | 0,1959 | 0,194 |
| 2021 (test) | 0,2872 | 0,287 |

Cela confirme que le chargement, la règle du jour 6 et le calcul de l'AP sont cohérents avec ceux des auteurs. Les images complètes n'existent que pour 2020 et 2021 : 2018 et 2019 (années d'entraînement, converties en crops) ne peuvent pas être comparées. Le papier donne aussi 0,105 pour 2019 et 0,193 en moyenne sur les 12 plis : 2021 est une année nettement plus facile que la moyenne.

### Comparaison avec les rapports du papier

Les rapports du papier sont des moyennes sur 12 plis divisées par la persistance moyenne (0,193). Les nôtres : 1,40 (régression logistique, papier 1,45), 1,79 (U-Net, papier 1,70) et 1,81 (ConvLSTM, papier 1,59).

**Il s'agit d'un seul pli, d'une seule graine et d'un seul jeu de variables : ces rapports ne sont pas directement comparables à ceux du papier.** Le papier moyenne sur 12 permutations d'années avec un écart-type d'environ 0,09 : l'écart entre deux années de test dépasse l'écart entre deux modèles. Notre persistance de 0,287 est bien plus haute que sa moyenne de 0,193, et les autres différences (variables, images évaluées, modèles et entraînement différents) rendent la comparaison indicative, pas quantitative. L'ordre des modèles est le même que dans le papier pour les trois premiers (persistance < régression logistique < réseaux profonds), ce qui est le seul constat que l'on peut en tirer.

### ConvLSTM contre U-Net : écart non significatif

Le ConvLSTM dépasse le U-Net de +0,0056 AP. Pour savoir si cet écart est significatif, nous rééchantillonnons les 156 feux de test avec remise (2 000 tirages ; `wildfirespreadts_fold1_bootstrap.csv`) :

| Grandeur | Estimation | Intervalle à 95 % |
|---|---|---|
| AP ConvLSTM − AP U-Net | +0,0056 | [−0,0018 ; +0,0122] |
| AP U-Net / persistance | 1,79 | [1,71 ; 1,90] |
| AP ConvLSTM / persistance | 1,81 | [1,74 ; 1,90] |

Le ConvLSTM est devant dans 93,6 % des tirages, et l'intervalle **contient 0** : l'écart est trop petit pour être jugé significatif sur ce pli. Le rééchantillonnage ne mesure que la variabilité due au choix des feux, pas celle de l'entraînement (une seule graine). En revanche, les deux réseaux dépassent nettement la persistance et la régression logistique (rapports d'AP de 1,79 et 1,81 contre 1,40).

### Lien avec le papier

Dans les moyennes du papier de WildfireSpreadTS (12 plis, variables « végétation »), le ConvLSTM à cinq jours (0,306) ne dépasse pas le U-Net à un jour (0,328), alors que UTAE, une architecture conçue pour les séries temporelles, atteint 0,372 (rapport de 1,93 sur la persistance). On en retient que le gain apporté par l'historique demande une architecture dédiée comme UTAE, et non un simple ConvLSTM. Notre pli donne la même image : cinq jours d'entrée avec un ConvLSTM n'apportent pas de gain mesurable sur un U-Net à un jour (écart non significatif). UTAE reste une option non explorée ; cette lecture du papier repose sur ses moyennes publiées, pas sur une analyse de nos propres expériences avec UTAE.

---

## 6. Calibration

### 6.1 Pourquoi les probabilités brutes sont biaisées

Les modèles sont entraînés avec une BCE où un pixel en feu compte **236 fois** plus qu'un pixel sans feu (`pos_weight` = 236). Cela revient à gonfler les cotes de feu d'un facteur d'environ 236, donc à décaler tous les logits d'une constante d'environ +ln(236) = +5,46. Les probabilités brutes sont ainsi très surestimées : sur le test, un pixel prédit à 0,9 brûle en réalité dans environ 3 à 4 % des cas. Conséquence visible : les seuils F1 sont très élevés (0,987 et 0,990) et le champ « calibrated » du JSON vaut `false`.

### 6.2 Méthode

Les paramètres sont ajustés sur les **images complètes de validation 2020** (jamais sur le test) en minimisant la log-loss. La température seule divise les logits ; la méthode retenue ajoute un biais : `p = sigmoid(logit / T + biais)`. Les mesures sont l'ECE (erreur de calibration attendue, 15 casiers de largeur égale) et le score de Brier. Le seuil F1 est choisi de nouveau sur la validation calibrée.

### 6.3 Résultats (test 2021, images complètes)

| Modèle | Calibration | T | Biais | ECE | Brier | AP | F1 | Seuil F1 |
|---|---|---|---|---|---|---|---|---|
| ConvLSTM T = 5 | aucune | 1 | 0 | 0,0790 | 0,0259 | 0,5191 | 0,5535 | 0,9896 |
| ConvLSTM T = 5 | température seule | 0,70 | 0 | 0,0482 | 0,0248 | 0,5191 | 0,5535 | 0,9985 |
| ConvLSTM T = 5 | **température + biais** | 1,10 | −5,33 | **0,0006** | **0,0018** | 0,5191 | 0,5535 | **0,232** |
| U-Net (dernier jour) | aucune | 1 | 0 | 0,0807 | 0,0252 | 0,5135 | 0,5514 | 0,9874 |
| U-Net (dernier jour) | température seule | 0,66 | 0 | 0,0467 | 0,0229 | 0,5135 | 0,5514 | 0,9986 |
| U-Net (dernier jour) | **température + biais** | 1,08 | −5,29 | **0,0006** | **0,0019** | 0,5135 | 0,5514 | **0,221** |

(`wildfirespreadts_fold1_calibration.csv`.)

- **La température seule ne suffit pas.** Elle donne T < 1 (0,70 et 0,66) et ne ramène l'ECE que de 0,08 à 0,048 : diviser les logits ne peut pas retirer un décalage constant.
- **Le biais ajusté vaut −5,33 et −5,29, proche de −ln(236) = −5,46.** Le biais retrouve donc, à 0,13 à 0,17 près, l'effet du poids de la classe feu, ce qui confirme l'explication de la section 6.1. Avec le biais, l'ECE tombe à 0,0006 pour les deux modèles.
- **Brier :** la référence sans compétence (prédire toujours la fréquence de feu de 0,29 %) vaut 0,0029. Avant calibration, le score de Brier (0,0259 et 0,0252) est près de 9 fois pire que cette référence ; après calibration (0,0018 et 0,0019), il est meilleur.
- **AP et F1 sont inchangés** : la calibration ne change pas l'ordre des pixels. Le seuil F1 passe de 0,99 à 0,22–0,23 et se lit désormais comme une vraie probabilité.
- Les deux modèles se calibrent aussi bien l'un que l'autre : la comparaison entre modèles ne change pas.

Diagramme de fiabilité (avant, température seule, température + biais ; axes logarithmiques car le feu est rare) :

![Diagramme de fiabilité avant et après calibration](figures/fold1_reliability.png)

---

## 7. Export I6 : carte de probabilité pour la plateforme

La prévision est exportée pour l'application (interface I6) sous deux formes, dans `forecasts/` :

- un **GeoTIFF** de probabilités `<feu>_<date>_prob.tif` : une bande flottante 32 bits entre 0 et 1, nord en haut, non compressé, valeur absente `NaN` ;
- un **JSON** `<feu>_<date>_forecast.json` conforme à `contracts/forecast.schema.json`, avec `schema_version`, `forecast_id`, `fire_event_id`, `issued_for` (AAAA-MM-JJ), `input_days`, le chemin du raster, `crs`, `resolution_m`, `value`, `calibrated` et `model` (nom et version).

**Reprojection en EPSG:4326.** Le modèle travaille sur la grille UTM de 375 m du feu. Les probabilités sont rééchantillonnées en bilinéaire sur une grille WGS 84 (latitude, longitude), conformément au contrat de données ; les cellules hors de la source valent NaN.

**Drapeau `calibrated`.** L'export lit la température et le biais enregistrés dans le point de contrôle et applique `sigmoid(logit / T + biais)`. Le JSON indique `calibrated: true` seulement si le point de contrôle contient une calibration ; les anciens points de contrôle exportent `calibrated: false`.

**Exemple** (feu `fire_25410483`, prévision du 2021-08-15, version `convlstm-v1-cal`) : grille de 266 × 264 cellules, 0,00382 degré de pas. Les probabilités vont de 0 à 0,68 (moyenne 0,003), alors que le modèle non calibré saturait à 0,999. Le JSON est valide par rapport au schéma, et le lecteur de raster du backend (`backend/app/forecasts/raster.py`) lit le fichier : EPSG 4326, grille grossière de 64 × 64 (cellule maximale 0,42) et image colorée.

---

## 8. Limites

- **Un seul pli, une seule graine.** Les résultats viennent du pli 1 (test 2021, année facile pour la persistance). Les 11 autres permutations d'années du papier et la variabilité due à l'initialisation n'ont pas été mesurées. La calibration est ajustée sur 2020 et vérifiée sur 2021 pour ce pli seulement.
- **Données américaines.** Les modèles apprennent sur des feux des États-Unis (2012–2021). Le climat, la végétation, le relief et le régime d'incendie de la Tunisie diffèrent : le transfert n'est pas garanti (voir l'étude de cas tunisienne).
- **Pas d'UTAE.** L'architecture temporelle dédiée du papier n'est pas entraînée ; on ne peut donc pas conclure sur l'intérêt de l'historique de plusieurs jours au-delà du ConvLSTM simple.
- **Pas d'explicabilité.** L'importance des variables (vent, pente, végétation) n'a pas été analysée.
- **Jeu de variables limité.** Les modèles du pli 1 utilisent les 7 canaux « végétation ». Le papier évalue d'autres jeux de variables, et nous n'ajoutons pas l'heure de détection du feu.
- **Écart de protocole avec le papier.** Entraînement sur crops centrés sur le feu et test sur images complètes entières ; modèles plus petits ; pas d'augmentation géométrique.
- **Intervalle de confiance partiel.** Le rééchantillonnage des feux ne couvre pas la variabilité d'entraînement.
- **Contrôle du pipeline limité à deux années.** La persistance n'est comparée au papier que sur 2020 et 2021, les seules années converties en images complètes.

---

## 9. Reproduire le pli 1

Les commandes se lancent depuis la racine du dépôt, après préparation des données (§1 et §2). Les quatre modèles du tableau du §5 utilisent le fichier `configs/forecasting/convlstm.yaml`, y compris le U-Net : seuls l'architecture, le nombre de jours d'entrée et la taille de batch changent.

**Persistance et régression logistique** (jeu « végétation », configuration par défaut) :

```
python -m emberwatch.forecasting.train_wildfirespreadts --config configs/forecasting/convlstm.yaml --mode baselines
```

Résultat : `reports/forecasting/wildfirespreadts_fold1_baselines.csv`.

**ConvLSTM, T = 5 jours** (batch 16 avec 2 pas d'accumulation, soit un batch effectif de 32 ; 1,6 Go au lieu de 3,2 Go sur un GPU de 4 Go) :

```
python -m emberwatch.forecasting.train_wildfirespreadts --config configs/forecasting/convlstm.yaml --mode train --set train.device=cuda --set train.amp=true --set train.num_workers=4 --set data.wildfirespreadts.feature_set=vegetation --set model.architecture=convlstm --set data.wildfirespreadts.input_days=5 --set train.batch_size=16 --set train.accumulation_steps=2
```

**U-Net, dernier jour** (T = 1, batch 32, sans accumulation) :

```
python -m emberwatch.forecasting.train_wildfirespreadts --config configs/forecasting/convlstm.yaml --mode train --set train.device=cuda --set train.amp=true --set train.num_workers=4 --set data.wildfirespreadts.feature_set=vegetation --set model.architecture=unet --set data.wildfirespreadts.input_days=1 --set train.batch_size=32 --set train.accumulation_steps=1
```

Un entraînement écrit son tableau dans `reports/forecasting/wildfirespreadts_fold1_train.csv` (le même nom pour les deux) et son point de contrôle dans `models/forecasting/wildfirespreadts_<architecture>_T<T>_vegetation.pt`. Il faut donc renommer le CSV avant de lancer le second modèle, en `wildfirespreadts_fold1_convlstm_T5_veg.csv` puis `wildfirespreadts_fold1_unet_T1_veg.csv`, noms lus par le script de rapport. Les paramètres d'entraînement par défaut sont ceux du fichier de configuration (60 époques au plus, arrêt anticipé avec une patience de 10 sur l'AP des crops 2020, AdamW, taux d'apprentissage 1e-3).

**Poids de la classe feu.** Les deux réseaux du pli 1 utilisent `pos_weight` = 236, valeur de `convlstm.yaml` ; elle est enregistrée dans chaque point de contrôle (`config.train.pos_weight`) et dans les runs MLflow. Le fichier `configs/forecasting/unet.yaml` (`pos_weight` = 3) ne sert qu'à l'entraînement du U-Net sur NDWS (`python -m emberwatch.forecasting.train --config configs/forecasting/unet.yaml`) et n'intervient pas dans le pli 1.

**Tableau, figures et calibration** (à partir des deux points de contrôle) :

```
python scripts/forecasting/wsts_fold1_report.py
python scripts/forecasting/calibrate_wildfirespreadts.py
```

Le premier écrit `wildfirespreadts_fold1_results.csv` et les figures du §5, le second ajuste la température et le biais du §6 et les enregistre dans les points de contrôle.

