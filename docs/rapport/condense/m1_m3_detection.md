# Détection de la fumée sur les séquences de caméras (M1 et M3)

Version condensée pour le rapport (environ 11 pages), partie du membre 1. Les chapitres complets, avec tous
les tableaux, les commandes et les empreintes des fichiers, sont en annexe : `docs/rapport/m1_figlib.md` et
`docs/rapport/m3_detection_temporelle.md` (numéros de section entre crochets, par exemple [M3 §5]). Fiches :
`docs/dataset_cards/figlib_m1.md` et `docs/model_cards/m3_temporal_detector.md`.

## 1. Données FIgLib (M1)

**Source et licence.** FIgLib (HPWREN, université de Californie à San Diego) rassemble des séquences de caméras
fixes du sud de la Californie autour de départs de feu, de 2016 à 2026 : une caméra et un feu par séquence, en
général une image par minute, environ 40 minutes avant et 40 minutes après la première image où la fumée est
visible. Chaque image est nommée `<horodatage>_<décalage>.jpg` ; **une image est « fumée » quand son décalage est
positif ou nul**, sans boîte. Les données sont sous licence CC BY-NC 4.0 (usage non commercial, ce qui comprend
la recherche et l'entraînement de modèles). Toute image FIgLib de ce rapport porte le crédit demandé :
*Data courtesy of HPWREN, University of California San Diego (https://www.hpwren.ucsd.edu/)*. HPWREN rappelle
que ses données « are not intended to be used as a decision-making tool, or as a replacement for such tools » :
les alertes d'EmberWatch sont proposées à un opérateur, qui les confirme ou les rejette.

**Sélection.** La liste des séquences est figée (525 noms HPWREN au 5 novembre 2026). Comme pour SmokeyNet, les
caméras monochromes (26) et les feux de nuit (4) sont écartés, ainsi que 2 séquences vides : **493 séquences**
sont retenues. Les feux de nuit écartés sont ceux dont le nom porte la mention « nightime » donnée par HPWREN ;
une séquence de nuit sans cette mention reste dans les données. C'est le cas de PalaFire (`rm-s`, janvier 2025,
après la publication de SmokeyNet), dans le test : c'est l'un des 7 feux ratés (section 6).

**Prétraitement** (repris de SmokeyNet). Chaque image est redimensionnée en 1392 × 1856, les 352 lignes du haut
(le ciel) sont retirées, ce qui donne **1040 × 1856**, découpé en **45 tuiles de 224 × 224** (5 × 9, recouvrement
de 20 pixels). Les images prétraitées sont publiées dans deux jeux Kaggle ; tous les entraînements tournent sur
Kaggle (GPU T4). La taille d'origine, nécessaire à la géolocalisation, est relue pour chaque séquence (plus d'une
séquence sur quatre est en 4 : 3) [M1 §3].

**Découpage sans fuite** (interface I1, `contracts/figlib_splits.csv`). Les séquences d'un même feu sont
regroupées (au plus 1 jour d'écart, même nom de feu à moins de 7 jours, ou même point de vue à moins de 3 jours)
et un groupe ne traverse jamais deux splits. Des points de vue entiers (site et direction) sont réservés au test,
pour mesurer la généralisation à des caméras jamais vues. Aucun feu, aucune date et aucun groupe n'apparaît dans
deux splits.

| Split | Séquences | Images | Avant / après ignition | Points de vue | Séquences de points de vue jamais vus |
|---|---|---|---|---|---|
| entraînement | 345 | 26 448 | – | 87 | – |
| validation | 74 | 5 786 | 2 814 / 2 972 | 41 | 2 |
| test | 74 | 5 611 | 2 594 / 3 017 | 40 | 32 |

Deux limites des données pèsent sur toute la suite : **peu de temps sans feu** (2,0 et 1,8 jours-caméra avant
ignition en validation et en test, donc une dizaine de fausses alarmes à mesurer) et une **heure d'ignition
parfois tardive** (section 6).

## 2. Protocole d'évaluation

Nous évaluons ce que verrait un opérateur, et non chaque image. Une **règle « k sur n »** lève une alerte quand
au moins `k` des `n` derniers scores dépassent un seuil. Elle tourne deux fois par séquence : avant l'ignition,
toute alerte est une **fausse alarme**, rapportée en **fausses alarmes par jour-caméra** ; après l'ignition, en
repartant de zéro, la séquence est **détectée** si une alerte est levée, et le **délai** court depuis la première
image avec fumée. Le **F1 de séquence** combine le taux de détection et la précision de séquence (détectées /
(détectées + séquences avec fausse alarme)). **Les seuils et les modèles sont choisis sur la validation seule**,
puis appliqués une fois au test. Nous rapportons aussi l'AUC par image.

## 3. Modèles

**Référence image seule.** Un ResNet-34 pré-entraîné (ImageNet) note chacune des 45 tuiles. FIgLib n'ayant
qu'une étiquette par image, il apprend par **apprentissage multi-instances** : le score de l'image est celui de
sa meilleure tuile (5 époques, 78 min sur T4).

**M3, spatio-temporel** (inspiré de SmokeyNet). L'encodeur de la référence est passé une fois sur toutes les
tuiles (cache d'embeddings de 1,74 Go), ce qui permet d'entraîner M3 en quelques minutes par configuration. Pour
les `T` dernières images d'une caméra, M3 ajoute le temps écoulé depuis l'image précédente, suit **chaque tuile
dans le temps avec un LSTM**, puis combine les 45 tuiles avec un **transformeur à 2 couches** et un jeton
« image ».

| Configuration | AUC val / test | F1 séquence val / test | Détectées test | Fausses alarmes / jour, test | Délai moyen test |
|---|---|---|---|---|---|
| référence image seule (seuil 0,70) | 0,820 / 0,858 | 0,869 / 0,893 | 90,5 % (67/74) | 7,8 | 8,1 min |
| M3, 1 image (spatial seul) | 0,826 / 0,859 | 0,853 / 0,866 | 91,9 % | 12,2 | 6,9 min |
| M3, 2 images | 0,833 / 0,857 | 0,876 / 0,875 | 94,6 % | 12,8 | 7,4 min |
| M3, 3 images | 0,836 / 0,859 | 0,866 / 0,864 | 94,6 % | 15,5 | 7,0 min |
| **M3, 5 images (retenu, seuil 0,95)** | **0,841 / 0,874** | 0,871 / 0,876 | 90,5 % | 8,3 | 8,1 min |

**Lecture.** L'AUC augmente avec le nombre d'images : l'information temporelle existe. Mais au niveau des
séquences, **M3 ne bat pas la référence** : il détecte parfois un peu plus tôt, avec autant ou plus de fausses
alarmes, et un ou deux feux d'écart sur 74 sont dans le bruit. M3 surapprend (perte d'entraînement 0,12 à 0,30,
AUC de validation plafonnée dès les premières époques), probablement parce que ses embeddings d'entraînement
viennent d'un encodeur entraîné sur ces mêmes images. C'est le constat de SmokeyNet : le LSTM apporte peu.

**Différences d'images (ablation du cahier).** Donner à chaque tuile la différence avec son embedding précédent
ne change rien de mesurable sur 3 graines : F1 de séquence test 0,884 ± 0,007 sans et 0,890 ± 0,011 avec, tous
les écarts étant plus petits que l'écart-type entre graines [M3 §3]. Ces 3 graines donnent aussi l'ordre de
grandeur du bruit d'un entraînement : ± 3 points de feux détectés et ± 2 à 3 fausses alarmes par jour.

**Comparaison avec M2** (calculée par le membre 2 avec notre code d'évaluation, test) : la référence (F1 0,893,
7,8 fausses alarmes par jour) et M3 (0,876 ; 8,3) devancent le détecteur image M2 entraîné sur D-Fire (0,846 ;
7,8 ; 63 feux détectés sur 74 au lieu de 67) [M3 §4].

## 4. Règle d'alerte calibrée avec hystérésis (lot 1.7)

**Calibration.** Une régression de Platt, ajustée sur les images de validation, transforme les scores en
probabilités sans changer leur ordre (erreur de calibration ECE de test de 0,053 à 0,040 pour la référence, de
0,090 à 0,045 pour M3). Sa pente de 0,45 pour M3 confirme que ses scores étaient environ deux fois trop sûrs
d'eux.

**Hystérésis.** L'alerte se lève quand `k` des `n` derniers scores dépassent un seuil haut et ne se réarme
qu'après `n` scores sous un **seuil bas** : un score qui oscille autour du seuil ne relance plus une alerte à
chaque passage. 840 règles sont évaluées et trois points de fonctionnement sont choisis **sur la validation
seule** ; le test est donné avec un intervalle à 95 % (rééchantillonnage des séquences).

| Référence, test | Règle (seuils calibrés) | Détectées | Fausses alarmes / jour-caméra [IC 95 %] | Délai moyen | F1 |
|---|---|---|---|---|---|
| ancienne règle | 2 sur 3, seuil brut 0,70 | 90,5 % | 7,8 | 8,1 min | 0,893 |
| **meilleur F1 (démo)** | 2 sur 4, 0,75 / 0,55 | 90,5 % | **5,5** [2,3 – 9,6] | 8,1 min | 0,893 |
| ≤ 2 par jour sur val | 2 sur 4, 0,95 | 67,6 % | 1,1 [0 – 2,9] | 10,8 min | 0,794 |
| ≤ 5 par jour sur val | 2 sur 4, 0,65 / 0,35 | 93,2 % | 9,4 [5,6 – 14,0] | 7,6 min | 0,868 |

![Feux détectés selon les fausses alarmes par jour-caméra (validation et test)](../figures/m3_tradeoff_detection.png)

*Ligne : meilleure règle de la grille à chaque niveau de fausses alarmes ; points : règles choisies sur la
validation pour 2 et 5 fausses alarmes par jour-caméra.*

**Lecture.**

- **L'hystérésis est le seul changement qui gagne sur le test sans rien coûter** : à détection, délai et F1
  égaux, les fausses alarmes passent de 14 à 10 (7,8 à 5,5 par jour-caméra), soit **−28,6 %**. Les mêmes 9
  séquences gardent une fausse alarme : la règle supprime surtout les alarmes répétées sur une même scène.
  C'est la configuration de la démo.
- **Un budget fixé sur la validation ne se retrouve qu'à un facteur 2 près sur le test**, faute de temps sans
  feu (intervalles du tableau).
- Vers 1 à 2 fausses alarmes par jour-caméra, deux tiers à trois quarts des feux sont détectés, en 11 minutes
  environ ; les courbes de la référence et de M3 se superposent dans ce bruit.
- En fonctionnement continu, une fausse alarme encore active à l'ignition masque la détection : 85,1 % de feux
  détectés au lieu de 90,5 % pour la règle de la démo [M3 §5].

## 5. Généralisation et mise en service

**Caméras jamais vues (lot 1.8).** Sur les 32 séquences de test venant de points de vue jamais vus, la
référence détecte 96,9 % des feux (3,9 fausses alarmes par jour), contre 85,7 % (10,7) sur les points de vue
déjà vus ; les 5 séquences des 3 tours entièrement nouvelles sont toutes détectées, sans fausse alarme. **Il n'y
a donc pas de dégradation**, mais l'écart tient au contenu des séquences plutôt qu'à la caméra, et les points de
vue « jamais vus » sont surtout d'autres directions de tours connues [M3 §6].

**Worker de rejeu (lot 1.6).** Le worker rejoue chaque séquence FIgLib comme une caméra, à son rythme réel
accéléré. Pour chaque image, il calcule les embeddings des 45 tuiles, le score et la règle d'alerte de la
caméra ; à l'alerte, il construit l'alerte du contrat I3 (boîte de la meilleure tuile ramenée dans les pixels
d'origine, cap, élévation et position par `locate()` du membre 3) et l'envoie à l'API (`POST /alerts`), qui la
diffuse au tableau de bord par WebSocket. Les envois sont réessayés sans créer de doublon. Il tourne dans son
propre conteneur Docker.

**Test à 10 caméras** (cahier : décision au plus 10 s après l'image, alerte visible au plus 10 s plus tard).
Sur le PC de Hadil, **sans GPU**, avec l'API et le tableau de bord sur la même machine, modèle de démo en ONNX,
10 séquences de test rejouées à **2 fois la charge réelle** (810 images) :

| Mesure | Résultat |
|---|---|
| Latence des modèles par image (moyenne / p95) | 0,61 s / 0,86 s |
| Délai de décision (moyenne / p95 / maximum) | 3,7 s / 7,0 s / **8,5 s** ; 0 décision sur 810 après plus de 10 s |
| Alerte reçue par le tableau de bord (moyenne / maximum) | 0,02 s / **0,10 s** ; carte affichée 99 à 305 ms après le traitement (mesure du membre 2) |
| Alertes | 9 caméras détectées sur 10, de +2 à +25 min ; une fausse alarme |

**Les deux critères sont atteints**, mais la marge est faible : le délai vient de l'arrivée simultanée des
images des 10 caméras, traitées l'une après l'autre. À 5 fois la charge, un seul processus ne suit plus (délai
jusqu'à 494 s) ; c'est ce que traite le mode dégradé ci-dessous.

**Robustesse (lot 1.8).** Avant le modèle, chaque image passe des contrôles rapides (environ 2 ms) : image
absente ou illisible, taille inattendue, image trop sombre (nuit), image uniforme (brouillard), trou de plus de
10 min, vue décalée (caméra tournée, par corrélation de phase), worker en retard. Une caméra concernée passe en
**mode dégradé**, signalé dans la console, le rapport et un fichier d'état que lit la page Santé de la
plateforme. Aucune image propre n'est signalée à tort (2 312 images de validation).

| Panne injectée (10 caméras de test) | Plantage | Pannes signalées | Détectées |
|---|---|---|---|
| aucune | non | – | 9/10 |
| images illisibles, uniformes, 15 min sans image | non | toutes | 9/10 |
| nuit jusqu'à 15 min avant l'ignition | non | toutes (250 images) | 9/10 |
| caméra tournée de 100 px | non | toutes | 8/10 |
| surcharge (5 fois la charge) | non | 175 images sautées, jamais deux de suite | 9/10, délai maximal **22 s** au lieu de 494 s |

**Export ONNX et INT8 (lot 1.9).** Sur CPU, par image (exportation finale ; les temps varient jusqu'à un
facteur 2,7 d'une exécution à l'autre, les rapports de vitesse restent proches) : PyTorch 1 030 ms, **ONNX FP32 770 ms** avec des scores
identiques (version par défaut), **ONNX INT8 379 ms** (2,7 fois plus rapide, 4 fois plus léger, mais 2 décisions
sur 100 changent au seuil de 0,95). L'exigence « au moins une image toutes les 10 s sur CPU » est largement
tenue [M3 §8].

## 6. Analyse des erreurs

**Fumée avant l'heure FIgLib.** Le membre 2 a trouvé de la vraie fumée avant l'heure d'ignition dans 7
séquences (une en test). En retirant ces séquences ou en avançant l'ignition, **un tiers à presque la moitié des
fausses alarmes de validation disparaissent** (de 16 à 9 ou 10 pour la référence) : nos taux de fausses alarmes
sont pessimistes. Les seuils choisis et le classement des modèles ne changent pas [M3 §10].

**Feux ratés.** La référence et M3 ratent les **mêmes 7 feux** sur 74. Pour chacun, une planche montre 5 images,
les 3 tuiles les mieux notées et la différence d'images.

![Les 7 feux ratés du test, 30 min après l'ignition](../figures/m3_feux_rates.jpg)

*Data courtesy of HPWREN, University of California San Diego (https://www.hpwren.ucsd.edu/). FIgLib : Dewangan
et al. (2022).*

| Cause | Feux |
|---|---|
| fumée très lointaine, petite ou noyée dans la brume | Cranston `sp-e`, brûlage dirigé `mg-s`, `rm-e` |
| fumée blanche sur fond blanc (nuages, brouillard marin) | `bh-n`, brûlage dirigé `bi-s` |
| vue masquée par les installations de la station | `bl-e` |
| nuit (hors du domaine d'entraînement) | PalaFire `rm-s` |

**Aucun feu n'est raté alors que sa fumée est visible et contrastée.** L'encodeur ne regarde presque jamais
l'endroit de la fumée (ses meilleures tuiles sont au premier plan, sur des antennes ou un horizon clair) : le
problème vient de ce que la fumée n'atteint pas les embeddings, pas de la règle d'alerte. Le contrôle « nuit »
du worker classe bien les images de PalaFire comme sombres et suspend la détection en le signalant.

**Délai : critère non atteint.** Le cahier vise un délai moyen d'au plus 5 min. Sur les 67 feux détectés du test,
il est de **8,1 min** ; la **médiane est de 5,0 min**. 36 % des feux sont détectés en 3 min au plus, 51 % en
5 min au plus, et 31 % après plus de 10 min (jusqu'à 40 min) : la moyenne est tirée par les fumées petites,
lointaines ou claires, qui ne deviennent visibles pour l'encodeur qu'en grossissant. La règle d'alerte ajoute
au moins une minute.

## 7. Bilan par rapport au cahier des charges

| Exigence | Résultat |
|---|---|
| F1 de séquence ≥ 0,80 sur le test | **atteint** : 0,893 (référence), 0,876 (M3), 0,884 ± 0,007 sur 3 graines |
| Délai moyen ≤ 5 min | **non atteint** : 8,1 min (médiane 5,0) |
| Ablations (nombre d'images, différences) | faites : gain temporel faible, différences sans effet |
| Caméras jamais vues | faites : pas de dégradation |
| Courbes de compromis, point de fonctionnement | faits : règle calibrée à hystérésis, −28,6 % de fausses alarmes |
| Analyse des feux ratés | faite : 7 feux, 4 causes |
| ≥ 10 caméras, décision ≤ 10 s, affichage ≤ 10 s | **atteints** sur CPU à 2 fois la charge (8,5 s et 0,1 s au maximum) |
| Robustesse, mode dégradé signalé | **atteints** : aucun plantage, toutes les pannes signalées |
| Export sur CPU (phase 2) | fait : ONNX FP32 0,77 s et INT8 0,38 s par image |

## 8. Limites et pistes

- **M3 ne bat pas la référence** et surapprend ; la piste d'un encodeur entraîné sur une moitié des feux et de
  M3 sur l'autre est dans le code mais n'a pas été lancée.
- **Peu de temps sans feu** dans FIgLib : les taux de fausses alarmes sont connus à un facteur 2 près.
- **Une seule région, un seul réseau, de jour** : rien ne garantit les performances ailleurs (Tunisie) ni la
  nuit.
- **La boîte d'une alerte est une tuile entière** (370 × 330 px dans l'image d'origine) : à Whittier, la tuile
  de l'alerte du modèle de référence (configuration de la démo, +6 min) touche par son bas la crête proche, et la position tombe à 3,6 km du point de référence même avec la caméra étalonnée
  (chapitre M5).
- Pistes : tuiles plus fines vers l'horizon pour les fumées lointaines, exemples difficiles de nuages et de
  brume, un modèle de nuit, la météo comme entrée supplémentaire, et le traitement groupé des images qui
  arrivent en même temps pour suivre plus de caméras.

## Références

- Dewangan, A. et al. (2022). FIgLib & SmokeyNet: Dataset and Deep Learning Model for Real-Time Wildland Fire
  Smoke Detection. *Remote Sensing*, 14(4), 1007. <https://doi.org/10.3390/rs14041007>
- HPWREN, Data Use and Licensing (CC BY-NC 4.0) : <https://www.hpwren.ucsd.edu/cc.html>
- He, K. et al. (2016). Deep Residual Learning for Image Recognition. *CVPR*.
- Platt, J. (1999). Probabilistic outputs for support vector machines and comparisons to regularized likelihood
  methods. *Advances in Large Margin Classifiers*.
- ONNX Runtime, quantification : <https://onnxruntime.ai/docs/performance/model-optimizations/quantization.html>
