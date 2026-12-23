# Rapport EmberWatch : partie du membre 2 (brouillon)

*Détection image par image (M2), fausses alarmes (M4), API d'alertes et tableau de bord.*

> **Statut : brouillon.** Chaque valeur chiffrée est suivie, entre crochets, du fichier du dépôt
> dont elle provient. Les fichiers de `data/` et `runs/` ne sont pas versionnés dans Git ; ils sont
> produits par les scripts indiqués en annexe. Les mentions **[À COMPLÉTER]** signalent une
> validation ou une décision qui me revient. Un pourcentage marqué « calculé » est obtenu à partir
> des valeurs de la source citée.

## 1. Rôle dans le projet

Le membre 2 fournit le détecteur de fumée image par image (M2), qui, combiné à une règle de
persistance temporelle, constitue la référence « YOLO + persistance » exigée par le cahier des
charges et à laquelle le modèle spatio-temporel M3 du membre 1 est comparé (interface I4). Il est
également responsable de l'analyse des fausses alarmes (M4), de l'API REST et WebSocket des
alertes (interface I3) et du tableau de bord de l'opérateur [contracts/README.md].

## 2. M2 : détecteur de fumée image par image

### 2.1 Données

Le jeu D-Fire, restreint à la classe fumée, a été converti au format YOLO avec une graine fixe :
14 122 images d'entraînement, 3 099 de validation et 4 306 de test, soit 21 527 images, sans
qu'aucune image n'appartienne à deux partitions [data/processed/smoke_boxes/report.json].
Certaines boîtes de D-Fire débordent de l'image : 8 boîtes de test de largeur ou de hauteur
supérieure à 1, et 220 autres boîtes de fumée dont un coin sort de l'image ; leurs coins ont été
ramenés dans l'image et les boîtes devenues vides supprimées [docs/model_cards/m2_frame_detector.md].
D-Fire est publié sous licence CC0 1.0 (domaine public), avec deux conditions données par le
dépôt officiel : citer l'article de de Venâncio et al. (2022), et respecter les conditions
d'origine des images dont le nom commence par `PublicDataset` (dont des images HPWREN / FIgLib)
[docs/dataset_cards/dfire_smoke.md, fichier `LICENSE` lu le 20 décembre 2026]. Ni les images ni
l'archive ne sont redistribuées.

Une recherche de quasi-doublons par empreinte perceptuelle (pHash 64 bits, distance de Hamming
inférieure ou égale à 4) montre que 1 973 des 4 306 images de test, soit 45,8 %, ont un
quasi-doublon dans l'entraînement, ce qui s'explique par des images consécutives de mêmes caméras
fixes [docs/model_cards/m2_frame_detector.md]. Le test de D-Fire est donc optimiste ; un second
ensemble de test, sans ces images (2 333 images), est évalué en complément.

Le jeu FIgLib (HPWREN) sert uniquement à l'évaluation, selon la partition I1 du membre 1 : 74
séquences de validation et 74 de test, prétraitées en 1 040 × 1 856 pixels
[docs/model_cards/m2_frame_detector.md]. Les séquences de test représentent 5 611 images
[data/processed/frame_detection/figlib_persistence_report.json].
Les images de FIgLib sont sous licence CC BY-NC 4.0 (usage non commercial, dont la recherche et
l'évaluation de modèles) et toute image montrée porte la ligne de crédit demandée par HPWREN
[https://www.hpwren.ucsd.edu/cc.html, lu le 20 décembre 2026 ; docs/dataset_cards/figlib_m1.md].
Comme le demande HPWREN pour toute publication de résultats : « HPWREN data are not intended to
be used as a decision-making tool, or as a replacement for such tools. » FIgLib : Dewangan et
al., « FIgLib & SmokeyNet », *Remote Sensing* 14(4), 1007, 2022.

*Data courtesy of HPWREN, University of California San Diego (https://www.hpwren.ucsd.edu/).*

### 2.2 Modèle et entraînement

Le détecteur est un YOLOv8s pré-entraîné sur COCO, entraîné avec les réglages par défaut
d'Ultralytics (640 pixels, lot de 16, graine 0, patience de 20 époques, 100 époques prévues) sur
un GPU RTX 3050 de 6 Go. L'entraînement s'est interrompu après 69 époques à la suite d'une erreur
mémoire ; le point de contrôle retenu est celui de l'époque 61, avec un mAP@0,5 de validation de
0,832 et un mAP@0,5:0,95 de 0,526 [runs/frame_detection/yolov8s_smoke-2/results.csv]. Une époque
dure en médiane 257 s [runs/frame_detection/yolov8s_smoke-2/results.csv, colonne `time`].

### 2.3 Inférence par tuiles et débit

Les panaches lointains n'occupent que quelques pixels d'une image de 1 040 × 1 856. L'inférence
est donc faite par tuiles (SAHI : tuiles de 640 pixels, recouvrement de 20 %, passe
supplémentaire sur l'image entière, fusion par NMS, seuil de confiance de 0,05)
[data/interim/frame_detection/figlib_detections_test.json]. Le score d'une image est la plus
grande confiance de ses boîtes, et 0 en l'absence de boîte.

Sur une image D-Fire de 640 pixels, le débit est de 75,7 images/s sur GPU et de 15,3 images/s sur
CPU [data/processed/smoke_boxes/eval_dfire_report.json]. Avec SAHI, une image FIgLib demande de
0,25 à 0,33 s sur GPU et 1,22 s sur CPU [docs/model_cards/m2_frame_detector.md, mesure de
`time_sahi_figlib.py`], bien en deçà de la cadence des caméras, d'une image par minute.

### 2.4 Règle de persistance et référence I4

Le score de persistance au temps *t* est la *k*-ième plus grande valeur parmi les scores des *n*
dernières images jusqu'à *t* ; la décision `score ≥ τ` équivaut à la règle partagée
`KOfNAlertRule` du dépôt et n'utilise que les images antérieures ou égales à *t*. Les paramètres
*k*, *n* et *τ* sont choisis sur la validation de FIgLib seule, en maximisant le F1 image par image
(grille *n* = 1 à 5), puis figés dans un fichier avant toute lecture du test
[data/processed/frame_detection/persistence_selection.json].

**Changement de sélection, décidé après lecture du test.** La première sélection autorisait
*k* = 1 et retenait la règle « 1 sur 5 » (*τ* = 0,2856, F1 de validation 0,718). Cette règle
prolonge chaque détection isolée sans exiger qu'elle se répète et ne correspond pas à la
définition du cahier des charges (« détectée dans *k* des *n* dernières images ») ; elle a été
écartée au profit de la meilleure règle avec *k* ≥ 2, « 2 sur 5 » (*τ* = 0,1534, F1 de validation
0,703) [data/processed/frame_detection/figlib_persistence_report.json]. Le choix à l'intérieur de
la grille restreinte reste fait sur la validation seule, mais la restriction elle-même a été
décidée après avoir vu les résultats de test de la règle « 1 sur 5 » : le test n'est donc pas
totalement aveugle à ce choix. Les deux résultats sont rapportés.

Le fichier I4 transmis au membre 1 contient le score de persistance « 2 sur 5 » de chaque image
de test (5 611 lignes, version `yolo-smoke-sahi-k2of5@0.1`, SHA-256
`41b2b71fe4c50110d98d0646d46ec685738daea6e97848bdc06f5b6ef86d86c3`)
[data/processed/frame_detection/figlib_persistence_report.json]. Le membre 1 l'a reçu le
10 décembre 2026 par e-mail et a envoyé le même jour au membre 2 ses prédictions de la référence
ResNet-34 et de M3 (validation et test), utilisées à la section 3.3 ter.

### 2.5 Résultats

**D-Fire (test).**

| Ensemble | Images | mAP@0,5 | mAP@0,5:0,95 | Précision | Rappel |
|---|---|---|---|---|---|
| Test complet | 4 306 | 0,837 | 0,520 | 0,834 | 0,796 |
| Sans quasi-doublon | 2 333 | 0,823 | 0,526 | 0,828 | 0,782 |

[data/processed/smoke_boxes/eval_dfire_report.json]

**FIgLib (test, 74 séquences, 5 611 images).** Précision, rappel, F1 et AP sont calculés image par
image (étiquette 1 dès `offset_s ≥ 0`) ; les colonnes de séquence suivent le protocole
d'évaluation de M3 (règle relancée à l'ignition, fausses alarmes rapportées au temps de caméra
observé avant l'ignition).

| Règle | Précision | Rappel | F1 | AP | Séquences avec fausse alarme | Fausses alarmes / caméra-jour | Séquences détectées | Délai médian (min) |
|---|---|---|---|---|---|---|---|---|
| Image seule (*τ* = 0,1272) | 0,734 | 0,758 | 0,746 | 0,836 | 62,2 % | 85,5 | 98,6 % | 1,0 |
| **2 sur 5 (*τ* = 0,1534, I4)** | 0,751 | 0,761 | 0,756 | 0,849 | 40,5 % | 23,9 | 97,3 % | 4,0 |
| 1 sur 5 (*τ* = 0,2856, écartée) | 0,835 | 0,705 | 0,764 | 0,852 | 29,7 % | 20,0 | 94,6 % | 4,0 |

[data/processed/frame_detection/figlib_persistence_report.json]

Sur les 32 séquences de test dont le point de vue n'apparaît ni en entraînement ni en
validation, la règle « 2 sur 5 » obtient une précision de 0,835, un rappel de 0,794, un F1 de
0,814, une AP de 0,905 et 16,7 fausses alarmes par caméra-jour
[data/processed/frame_detection/figlib_persistence_report.json].

### 2.6 Discussion

La persistance « 2 sur 5 » divise par environ 3,6 le nombre de fausses alarmes par caméra-jour
par rapport à l'image seule (85,5 à 23,9, soit −72 %, calculé), pour une séquence détectée de
moins sur 74 et un délai médian qui passe de 1 à 4 minutes
[data/processed/frame_detection/figlib_persistence_report.json]. Malgré cela, 40,5 % des
séquences de test déclenchent encore au moins une alerte avant l'ignition : le détecteur image
par image ne suffit pas seul, ce qui motive M3 et M4. Les résultats sur les caméras non vues ne
sont pas inférieurs à ceux de l'ensemble du test, mais ils portent sur un échantillon plus petit.

### 2.7 Limites

- Le détecteur est entraîné sur D-Fire seul ; les chiffres FIgLib mesurent un transfert vers
  d'autres caméras et des panaches plus lointains.
- Les chiffres de test de D-Fire sont optimistes (quasi-doublons, mêmes caméras).
- L'entraînement n'est pas allé à son terme (69 époques sur 100).
- La cohérence de position entre images n'est pas implémentée : le score de persistance prend la
  meilleure boîte de chaque image, où qu'elle soit, alors que le cahier des charges parle d'une
  détection « au même endroit ».
- Les étiquettes image par image de FIgLib (positives dès l'ignition) sous-estiment le rappel,
  car la fumée n'est pas visible immédiatement après l'ignition ; les délais sont mesurés depuis
  l'ignition et non depuis la première fumée visible.
- La restriction à *k* ≥ 2 a été décidée après lecture du test (section 2.4).

## 3. M4 : analyse des fausses alarmes

### 3.1 Objectif

Le cahier des charges demande de réduire de 30 % les fausses alarmes par caméra-jour à rappel
égal, à l'aide d'une taxonomie des fausses alarmes, d'un minage d'exemples négatifs difficiles
(*hard negatives*) et d'une comparaison avec les prédictions de M3 [docs/model_cards/m4_false_alarms.md].

### 3.2 Taxonomie

Neuf catégories ont été proposées à l'équipe : `cloud`, `fog_low_cloud`, `haze`, `dust`,
`sun_glare`, `lens_obstruction`, `industrial_agricultural_smoke`, `vehicle_dust` et `other`
[docs/model_cards/m4_false_alarms.md]. Elles sont regroupées dans une seule constante du tableau
de bord. Ces neuf codes remplacent la liste provisoire du contrat comme valeurs de
`Decision.reason_code` [contracts/openapi.yaml], et le backend utilise les mêmes codes
[backend/app/alerts/service.py]. Ce changement du contrat a été accepté à la revue de la PR #35
(branche `feature/m4-taxonomy-v2`) : approuvée par le membre 1 le 17 décembre, puis par le
membre 3 le 18 décembre après une première demande de modifications, et fusionnée dans `develop`
le 18 décembre [PR #35 sur GitHub, commit de fusion 19ec57d].

### 3.3 Niveau de référence

Le niveau de fausses alarmes avant tout travail M4 est celui de la règle « 2 sur 5 » : 23,9
fausses alarmes par caméra-jour sur FIgLib test, à un rappel image par image de 0,761
[data/processed/frame_detection/figlib_persistence_report.json]. L'objectif de −30 % correspond
à 16,7 fausses alarmes par caméra-jour ou moins (calculé), au même rappel.

### 3.3 bis Courbes d'analyse sur FIgLib test

Les courbes suivantes décrivent le test sans y choisir de seuil ; les points de fonctionnement
marqués sont ceux choisis sur la validation [scripts/frame_detection/analysis_figlib.py,
data/processed/frame_detection/figlib_analysis.json] :

- **Précision-rappel image par image** (`docs/figures/m2_pr_curve_test.png`). La courbe du score
  de persistance « 2 sur 5 » est au-dessus de celle de l'image seule ou confondue avec elle sur
  la plus grande partie de la plage de rappel.
- **Fausses alarmes par caméra-jour en fonction du délai médian** (`docs/figures/m2_fa_vs_delay_test.png`).
  À délai égal, la règle « 2 sur 5 » produit moins de fausses alarmes que l'image seule sur la
  plus grande partie de la courbe, sauf autour de 4 à 5 minutes, où les deux sont proches.
- **Répartition des faux positifs** (boîtes de confiance ≥ 0,1534 avant l'ignition) : 675 images
  sur 2 594, 997 boîtes ; 11 des 36 caméras de test qui ont des images avant l'ignition (sur
  41 caméras de test) n'en ont aucun.
  - Par caméra, ils sont concentrés : `smer-tcs9-mobo-c` en produit sur 40 images sur 40,
    `stgo-e-mobo-c` sur 35 sur 40 (`docs/figures/m2_fp_by_camera_test.png`).
  - Par heure locale, entre 9 h et 15 h, où se trouvent la plupart des images, 19 % à 33 % des
    images en contiennent ; les autres heures comptent trop peu d'images pour conclure
    (`docs/figures/m2_fp_by_hour_test.png`).
  - Par taille, aucune boîte ne mesure moins de 16 pixels de côté et 76,3 % mesurent 64 pixels
    ou plus (calculé) : les faux positifs ne sont pas majoritairement de petits artefacts du
    découpage en tuiles (`docs/figures/m2_fp_by_size_test.png`).

**Points de fonctionnement documentés.** Pour un rappel image par image visé de 0,70, 0,75
et 0,80, le seuil de la règle « 2 sur 5 » est choisi sur la validation (0,1573, 0,1100 et
0,0570), puis mesuré sur le test : respectivement 24,4, 30,0 et 34,4 fausses alarmes par
caméra-jour pour un rappel de 0,756, 0,818 et 0,905, et un délai médian de 4,0, 2,8 et 1,0 min.
Un rappel de 0,90 n'est pas atteignable sur la validation, faute de boîtes sous la confiance
minimale de 0,05. Le test est plus favorable que la validation au même seuil
[docs/model_cards/m4_false_alarms.md, data/processed/frame_detection/figlib_analysis.json].

### 3.3 ter Comparaison des quatre détecteurs selon le protocole du membre 1

Pour comparer M2 aux modèles du membre 1 à protocole identique, les quatre détecteurs ont été
évalués avec le code d'évaluation du membre 1, exécuté sans modification, à partir de leurs
fichiers I4 de validation et de test, qui couvrent exactement les mêmes images
[data/processed/frame_detection/m4_protocol_comparison.json]. Le protocole applique une règle
2 sur 3, relancée à l'ignition ; une alerte avant l'ignition compte comme fausse alarme. Le seuil
est choisi sur la validation seule, sur la grille du membre 1 (de 0,05 à 0,95 par pas de 0,05,
puis 0,97, 0,98 et 0,99), comme celui qui maximise le F1 de séquence (en cas d'égalité, le plus
haut). Le rappel de séquence est la part des séquences détectées après l'ignition ; la précision
de séquence rapporte les séquences détectées à la somme des séquences détectées et des séquences
avec fausse alarme ; le temps de détection est mesuré sur les séquences détectées ; les fausses
alarmes par caméra-jour rapportent les alertes antérieures à l'ignition à la durée observée
avant l'ignition. Le script retrouve exactement les seuils du membre 1 (0,70 et 0,95) et
l'ensemble de ses métriques de test, ce qui le valide.

| Modèle | Seuil (val.) | Séquences détectées | Précision | Rappel | F1 | Fausses alarmes / caméra-jour | Temps moyen | Temps médian | AUC image |
|---|---|---|---|---|---|---|---|---|---|
| Référence ResNet-34 (membre 1) | 0,70 | 67 / 74 | 0,882 | 0,905 | 0,893 | 7,8 | 8,12 min | 5,00 min | 0,858 |
| M3 (membre 1) | 0,95 | 67 / 74 | 0,848 | 0,905 | 0,876 | 8,3 | 8,14 min | 5,00 min | 0,874 |
| M2, image seule | 0,40 | 63 / 74 | 0,840 | 0,851 | 0,846 | 7,8 | 9,54 min | 6,00 min | 0,800 |
| M2, 2 sur 5 (double persistance) | 0,40 | 63 / 74 | 0,840 | 0,851 | 0,846 | 8,3 | 9,48 min | 6,57 min | 0,815 |

Selon ce protocole, la référence ResNet-34 du membre 1 obtient le meilleur F1 de séquence, devant
M3 puis M2 ; M2 détecte quatre séquences de moins et alerte en moyenne environ 1,4 minute plus
tard, pour un nombre de fausses alarmes par caméra-jour comparable. Son AUC image plus faible
s'explique en partie par la forme de son score : 22,8 % des images de test n'ont aucune boîte de
confiance supérieure ou égale à 0,05 et reçoivent un score nul, traité comme une égalité
[docs/model_cards/m4_false_alarms.md]. Avec 74 séquences, une séquence représente 1,4 point de
rappel et aucun test de significativité n'a été mené. La ligne « 2 sur 5 » applique la règle du
membre 1 à des scores déjà persistants (double persistance) et n'est donnée qu'à titre indicatif.
Une première évaluation, qui cherchait le seuil parmi les
scores observés plutôt que sur la grille du membre 1, donnait pour M2 image seule un seuil de
0,413 et un F1 de 0,851 ; elle est remplacée par le tableau ci-dessus.

**Pourquoi M2 a deux séries de chiffres.** Les deux séries partent des mêmes scores de test de M2
et comptent les fausses alarmes de la même façon : une alerte avant l'heure d'ignition, rapportée
au temps de caméra observé avant cette heure. Ce qui change, c'est le réglage choisi sur la
validation : mon protocole prend la règle 2 sur 5 et le seuil 0,1534 (meilleur F1 image par
image), d'où 23,9 fausses alarmes par caméra-jour et 72 feux sur 74 ; celui du membre 1 prend la
règle 2 sur 3 et le seuil 0,40 (meilleur F1 de séquence), d'où 7,8 fausses alarmes, 63 feux sur 74
et un F1 de 0,846. C'est surtout le seuil qui joue : au même seuil 0,1534, la règle 2 sur 3
détecte aussi 72 feux sur 74, avec 26,6 fausses alarmes par caméra-jour ; un seuil plus bas
détecte plus de feux mais déclenche plus de fausses alarmes. [recalculé le 22 décembre avec
`emberwatch.temporal_detection.evaluate.sequence_metrics` du membre 1 sur
data/processed/frame_detection/frame_predictions_frame_test.csv ;
src/emberwatch/frame_detection/persistence_baseline.py, `sequence_metrics`]

### 3.4 Galerie des erreurs et protocole de validation

Les faux positifs de M2 au seuil retenu, c'est-à-dire les boîtes de confiance supérieure ou égale à 0,1534 sur les images
antérieures à l'ignition, ont été extraits sur la validation et le test de FIgLib : 2 181 boîtes
(1 184 en validation, 997 en test), regroupées en 271 groupes de boîtes qui se recouvrent au sein
d'une même séquence, sur 87 séquences [data/interim/frame_detection/gallery/false_positives.csv].
Une catégorie a été proposée pour chaque groupe par examen visuel automatisé ; cette proposition
automatique est marquée « à valider » dans la galerie, n'a pas eu de revue humaine en dehors de
l'échantillon ci-dessous et n'a donné lieu à aucune statistique.

La validation humaine porte sur 57 groupes : les 17 groupes que l'annotation automatique signale
comme ressemblant à une fumée réelle antérieure à l'ignition, et 40 groupes tirés au hasard parmi
les autres (graine 0, tirage stratifié par catégorie proposée avec au moins un groupe par
catégorie) [data/interim/frame_detection/gallery/validation_sample.csv]. Le taux d'accord est
donné séparément pour les deux strates ; les groupes jugés « vraie fumée » sont exclus de l'accord
et listés à part.

**Taux d'accord, strate aléatoire.** Sur les 40 groupes tirés au hasard, la catégorie validée est
celle de la proposition automatique pour 39 groupes sur 40 (97,5 %). Le seul désaccord est le
groupe V33 (`20231027.145511-FIRE-bh-s-mobo-c`), proposé `cloud` et validé `haze`
[data/interim/frame_detection/gallery/validation_sample.csv et fichier des propositions
automatiques du même dossier, hors dépôt ; notes de la validation du 10 décembre].

**Strate signalée, à part.** Les 17 groupes signalés comme ressemblant à une fumée réelle ont été
jugés ainsi : 12 « vraie fumée » avant l'ignition officielle, 3 incertains, 1 `vehicle_dust` et
1 `fog_low_cloud`.

**Limites de cette validation.** Une seule annotatrice ; la proposition automatique était visible
pendant la validation, ce qui expose à un effet d'ancrage et peut gonfler l'accord ; les chiffres
sont repris des notes de la validation du 10 décembre, car le fichier de réponses est introuvable
(la colonne `categorie_validee` de `validation_sample.csv` est vide) : ils ne peuvent pas être
recalculés par `gallery_validation.py agreement`.

**Groupes « vraie fumée ».** Parmi les 17 groupes signalés, 12 ont été jugés « vraie fumée » :
une fumée réelle, visible avant l'heure d'ignition étiquetée. Ils se répartissent en 9 groupes
de validation et 3 de test, dans 7 séquences (6 de validation, 1 de test) : en test,
`20240907_ChurchFire_ws-w-mobo-c` (3 groupes) ; en validation, `20210107_Miguelfire_om-w-mobo-c`
(2), `20230406-FireInMexico-om-s-mobo-c` (2), `20240718_EggStructureFire_bm-s-mobo-c` (1),
`20240728_Border65Fire_om-e-mobo-c` (1), `20240728_Border65Fire_pi-s-mobo-c` (2) et
`20260519_TusilFire_mlo-s-mobo-c` (1) [groupes : data/interim/frame_detection/gallery/validation_sample.csv ;
décisions : notes de la validation humaine du 10 décembre, fichier de réponses introuvable]. La première boîte
de ces groupes précède l'ignition étiquetée de 1 à 40 minutes
[data/interim/frame_detection/gallery/false_positives.csv].

**Conclusion.** L'heure d'ignition de FIgLib est parfois tardive : des détections précoces et
correctes sont comptées comme fausses alarmes, ce qui sous-estime la précision mesurée, pour M2
comme pour les modèles du membre 1, évalués sur les mêmes étiquettes. Comme 9 des 12 groupes
sont en validation, le choix des seuils sur la validation peut aussi en être affecté. Le
chapitre M3 rattache d'ailleurs une partie des erreurs des caméras déjà vues à ChurchFire
`ws-w` [docs/rapport/m3_detection_temporelle.md, section 6]. Ces jugements sont ceux d'une seule
personne, qui voyait la proposition automatique pendant la validation.

### 3.5 Minage d'exemples négatifs difficiles

Le protocole prévu mine les négatifs uniquement sur la partition d'entraînement de FIgLib,
la validation servant au choix du seuil et le test à l'évaluation : tuiles de 640 pixels autour
des détections au seuil retenu, sur les images antérieures de plus de 10 minutes à l'ignition, au
plus 3 images par groupe et 30 tuiles par séquence, puis revue humaine de chaque tuile pour
écarter les fumées réelles. Le réentraînement partirait du point de contrôle actuel, et la
comparaison se ferait à rappel égal, avec un seuil choisi sur la validation.

Le minage a été exécuté sur 120 séquences d'entraînement tirées à tour de rôle par caméra
(graine 0). Parmi elles, 114 séquences, issues de 102 caméras, ont des images antérieures de plus
de 10 minutes à l'ignition, soit 3 357 images. Sur 1 064 de ces images, réparties dans 70 séquences,
le détecteur produit au moins une boîte au seuil retenu, bien qu'aucune fumée ne soit étiquetée.
Le découpage retient 348 tuiles, regroupées en 147 groupes et issues de 67 caméras
[data/interim/frame_detection/figlib_detections_train.csv et
data/interim/frame_detection/hard_negatives/revue_tuiles.csv, hors dépôt]. La revue humaine de
ces tuiles n'a pas été faite : elles ont été triées automatiquement, sans revue humaine, avec une
règle conservatrice (au moindre doute de fumée, la tuile est retirée), qui en garde 264 et en
retire 84 [fichier du tri automatique dans data/interim/frame_detection/hard_negatives/, hors
dépôt ; notes personnelles, hors dépôt].

**Réentraînement.** Le détecteur a été affiné à partir du point de contrôle de M2, sur D-Fire
train et les 264 tuiles gardées, sans boîte (20 époques, SGD, taux d'apprentissage 0,001, lot de
8) [notes personnelles, hors dépôt]. Le point de contrôle retenu sur la validation de D-Fire est celui de
l'époque 1 : mAP@0,5 de 0,827 et mAP@0,5:0,95 de 0,516, contre 0,832 et 0,526 pour M2
[runs/frame_detection/yolov8s_smoke_hn_ia/results.csv]. Les 19 époques suivantes n'améliorent pas
D-Fire.

**Comparaison à rappel égal.** Avec la même règle « 2 sur 5 », le seuil du modèle affiné est
choisi sur la validation de FIgLib seule, comme le plus haut qui atteint le rappel image par
image de M2 sur la validation (0,706) : 0,1327, avec 25,4 fausses alarmes par caméra-jour en
validation, contre 22,9 pour M2 [data/interim/frame_detection/hn_ia_val_choice.json]. Les deux
seuils sont ensuite figés et appliqués au test :

| Modèle | Seuil | Fausses alarmes / caméra-jour | Rappel image | Précision image | Séquences détectées | Délai médian |
|---|---|---|---|---|---|---|
| M2 | 0,1534 | 23,9 | 0,761 | 0,751 | 97,3 % | 4,0 min |
| M2 affiné sur les négatifs difficiles | 0,1327 | 24,4 | 0,768 | 0,723 | 95,9 % | 3,0 min |

[data/interim/frame_detection/hn_ia/eval_hn.json]

Les fausses alarmes augmentent de 2,3 % au lieu de baisser : **l'objectif de −30 % (16,7 ou
moins) n'est pas atteint.** Plusieurs causes sont possibles, sans avoir été testées séparément :
peu de tuiles (264 pour 14 122 images D-Fire), un seul essai avec une seule graine, et un tri
automatique des tuiles, sans revue humaine.

### 3.5 bis Comparaison avec la règle calibrée du membre 1

Le membre 1 réduit les fausses alarmes de sa référence ResNet-34 par un autre levier : une règle
d'alerte calibrée avec hystérésis (2 sur 4, seuils 0,75 / 0,55), qui les fait passer de 7,8 à
5,5 par jour-caméra sur le test FIgLib, soit de 14 à 10 alarmes, sans perte de détection ni de
délai [docs/rapport/m3_detection_temporelle.md, section 5]. En nombre d'alarmes, c'est −28,6 %
(calculé : 4 sur 14) ; l'intervalle à 95 % de 5,5 va de 2,3 à 9,6.

| Levier | Modèle | Avant | Après | Variation |
|---|---|---|---|---|
| Réentraînement sur négatifs difficiles (section 3.5) | M2 (YOLOv8s, D-Fire), 2 sur 5 | 23,9 | 24,4 | +2,3 % |
| Règle calibrée avec hystérésis (membre 1) | Référence ResNet-34 (FIgLib) | 7,8 (14 alarmes) | 5,5 (10 alarmes) | −28,6 % des alarmes |

**Ces deux variations ne sont pas comparables** : les modèles diffèrent, les leviers aussi (un
réentraînement contre une règle d'alerte), et les points de fonctionnement ne sont pas les mêmes
(rappel image par image fixé pour M2, F1 de séquence pour le membre 1). Le test ne contient que
1,8 jour-caméra avant l'ignition [docs/rapport/m3_detection_temporelle.md, section 5] : quelques
alarmes changent fortement ces taux. Réglé comme le membre 1 (2 sur 3, seuil 0,40), M2 fait aussi
7,8 fausses alarmes par caméra-jour, mais ne détecte plus que 63 séquences sur 74 (section 3.3 ter).
L'hystérésis a ensuite été essayée sur M2 (section 3.5 ter).

### 3.5 ter Règles d'alarme après YOLO, sans réentraînement

Protocole écrit et commité avant tout calcul [docs/m2_regles_alarme.md] : sur les détections
YOLO déjà en cache, une grille de 216 règles (hystérésis, persistance k sur n, cohérence
spatiale des boîtes, suppression des détections fixes) est comparée sur la validation seule ;
aucune règle ne lit l'heure d'ignition ni une image future. Critère : le moins de fausses
alarmes par caméra-jour, sans baisse du rappel image ni du nombre de séquences détectées. Sur la
validation, 5 règles seulement respectent ces contraintes, et la suppression des détections
fixes fait chuter le rappel (la fumée d'un vrai feu reste au même endroit et finit supprimée).

Règle figée sur la validation avant le test [configs/frame_detection/alarm_rules.yaml] :
**hystérésis 0,1534 / 0,05, 2 sur 5, cohérence spatiale**, sans suppression des détections fixes.
Test lancé une seule fois, le 22 décembre, pour la baseline et la règle ensemble
[data/processed/frame_detection/alarm_rules_test.json]. Entre crochets : intervalle à 95 % par
bootstrap sur les séquences (2 000 tirages ; mêmes tirages avant et après pour la variation).

| FIgLib test, 74 séquences | Fausses alarmes / caméra-jour | Rappel image | Précision image | Séquences détectées | Délai médian |
|---|---|---|---|---|---|
| Avant : 2 sur 5, seuil 0,1534 | 23,9 (43 alarmes) [16,4 ; 31,2] | 0,761 [0,697 ; 0,821] | 0,751 [0,700 ; 0,812] | 72 sur 74, 97,3 % [93,2 % ; 100 %] | 4,0 min [3,0 ; 5,0] |
| Après : règle figée | 18,3 (33 alarmes) [12,8 ; 23,9] | 0,813 [0,752 ; 0,868] | 0,714 [0,663 ; 0,775] | 71 sur 74, 95,9 % [90,5 % ; 100 %] | 4,0 min [3,0 ; 5,0] |
| Variation | −23,3 % [−33,8 % ; −11,4 %] | +0,052 | −0,037 | une de moins | 0 |

**L'objectif n'est pas atteint** : 18,3 fausses alarmes par caméra-jour, au-dessus de la cible de
16,7, et une séquence détectée de moins que la baseline (`20180813_FIRE_mg-w-mobo-c`, détectée à
14 min par la baseline), alors que le protocole demandait de n'en perdre aucune. L'intervalle de
la variation est large (de −33,8 % à −11,4 %) : le test ne compte que 1,8 jour-caméra avant
l'ignition.

- La baisse vient de l'hystérésis : 9 séquences passent de 2 ou 3 fausses alarmes à une seule
  (l'alarme reste levée au lieu de se réarmer) ; le nombre de séquences avec au moins une fausse
  alarme ne change pas (30 sur 74). Le rappel image monte (l'alarme est tenue plus longtemps),
  la précision image baisse.
- Le réentraînement seul (lot 2.8) n'a pas atteint l'objectif (+2,3 %, section 3.5) ; la
  réduction de −23,3 % vient uniquement des règles appliquées après YOLO, sans réentraînement.
- Le test FIgLib avait déjà servi à évaluer la baseline et le modèle réentraîné : rien n'y a été
  choisi, mais il n'est pas vierge pour cette question.
- Ce résultat n'est pas comparable aux chiffres du membre 1 (−28,6 % des alarmes de sa référence
  ResNet-34, section 3.5 bis) : autre modèle, autre point de fonctionnement, autre compte.
- Le fichier I4 officiel et la démonstration restent sur la règle « 2 sur 5 ».

### 3.6 Limites

- L'objectif de −30 % n'est pas atteint : le modèle affiné sur les négatifs difficiles donne
  24,4 fausses alarmes par caméra-jour sur le test, contre 23,9 pour M2 (section 3.5) ; les
  règles après YOLO donnent 18,3 (−23,3 %), mais perdent une séquence détectée (section 3.5 ter).
- Selon le protocole du membre 1, M2 est derrière sa référence ResNet-34 et M3 (F1 de séquence
  0,846 contre 0,893 et 0,876, quatre séquences détectées de moins), pour un nombre de fausses
  alarmes par caméra-jour comparable (section 3.3 ter). Sur 74 séquences, ces écarts restent
  de quelques séquences, sans test de significativité.
- L'accord de 39 sur 40 avec les propositions automatiques vient d'une seule annotatrice qui
  voyait la proposition (risque d'ancrage), et ne peut pas être recalculé : le fichier de réponses est introuvable (section 3.4).
- Les catégories de la galerie restent des propositions automatiques pour les 214 groupes non
  validés (271 moins 57, calculé) ; la taxonomie n'a pas de catégorie pour les plans d'eau, les
  structures ou le terrain, classés en `other`.

## 4. API d'alertes (interface I3) et services associés

L'API, écrite avec FastAPI, expose la liste des alertes avec filtres par statut et par caméra, la
consultation d'une alerte, et l'enregistrement de la décision de l'opérateur (confirmation ou
rejet), qui est définitive : une seconde décision renvoie le code 409 [docs/api.md]. Les erreurs
de validation renvoient le code 422, non mentionné dans `openapi.yaml` [docs/api.md]. Le
WebSocket `/ws/alerts` envoie à la connexion les alertes en attente, puis l'alerte mise à jour à
chaque changement ; chaque message est un objet `Alert` complet, ce qui permet au client de
traiter les messages comme des mises à jour par identifiant [docs/api.md].

Deux stockages partagent la même interface : un stockage en mémoire pour le développement et un
stockage PostGIS qui conserve un journal des décisions. Une régression du fichier des modèles de
base de données a été corrigée (PR #21, fusionnée dans `develop`), ce qui ajoute aussi le code de
motif de rejet au journal [notes personnelles, hors dépôt]. Le moteur Docker Desktop du poste du membre 2
étant en erreur [notes personnelles, hors dépôt], les deux tests PostGIS sur une base réelle
[tests/test_alerts_create_postgres.py] ont été exécutés par le membre 1 sur son poste : ils
réussissent tous les deux [résultat transmis par le membre 1, sans journal dans le dépôt].
Le 22 décembre, le moteur Docker ne répondait toujours pas sur ce poste (aucun processus Docker
Desktop actif) : la démonstration n'y a pas tourné sur une base PostGIS, et la conservation d'une
alerte et de sa décision après un redémarrage du backend n'y a pas été vérifiée
[`docker info`, 22 décembre].

État des fusions au 18 décembre : la préparation de D-Fire (PR #17), la correction des modèles
de base de données (PR #21), les corrections de relecture (PR #33), la persistance avec
l'analyse M4 (PR #34), puis la taxonomie dans le contrat et `POST /alerts` (PR #35, branche
`feature/m4-taxonomy-v2`, fusionnée le 18 décembre après l'approbation des deux autres membres)
sont dans `develop`. La plateforme Saher (branche `feature/ui-platform`) n'est pas encore
proposée à la fusion.

Trois services complètent l'API, hors du contrat I3 et sans modifier le fichier partagé
`backend/app/main.py` [docs/api.md] :

- **Caméras (I5).** `GET /cameras` et `GET /cameras/{camera_id}` servent en lecture seule le
  fichier des caméras du membre 3, validé avec le modèle `CameraMeta` (123 caméras) ; un fichier
  absent ou mal formé renvoie le code 503 [docs/api.md].
- **Prévisions (I6).** Trois routes lisent le GeoTIFF de probabilité d'une prévision et le
  servent sous forme de métadonnées, de grille agrégée pour la carte et d'image PNG colorée. Le
  format du GeoTIFF est celui de l'export du membre 3 : une bande de probabilités en float32,
  nord en haut, en EPSG:4326, avec NaN pour les valeurs absentes ; le lecteur refuse les autres
  systèmes de coordonnées avec le code 422 [docs/api.md]. Le chapitre M6 indique que ce lecteur
  lit le fichier exporté [docs/rapport/m6_prevision.md, section 7].
- **Création d'alertes.** Le worker du membre 1 s'exécute dans un processus séparé. Une route
  `POST /alerts`, spécifiée avec lui, a donc été ajoutée sur la branche `feature/m4-taxonomy-v2`
  (version 1.1 de l'API, fusionnée dans `develop` avec la PR #35). Le worker,
  déjà fusionné dans `develop` (PR #20), publie vers cette route : sans elle, sa première alerte
  reçoit une erreur 404 ou 405 [backend/app/workers/inference_worker.py]. Elle renvoie 201 à la création,
  200 avec l'alerte existante pour un nouvel essai identique (ni doublon ni nouvelle diffusion),
  409 pour un même identifiant au contenu différent, et 422 pour un corps invalide. L'alerte est
  diffusée par WebSocket à la création seulement. La route appelle la fonction `publish_alert`,
  utilisée aussi par la démonstration [notes personnelles, hors dépôt].
  La même branche remplace la liste provisoire des motifs de rejet par la taxonomie M4.

Sur la branche finale `feature/m4-taxonomy-v2`, les fichiers de l'API et de ces services
(`test_alert_decision_reason.py`, `test_alert_publish.py`, `test_alerts_create_api.py`,
`test_alerts_create_postgres.py`, `test_alerts_models.py`, `test_cameras_api.py`,
`test_forecast_rasters_api.py`) comptent 55 tests, et les modules de détection 158, sur 599 tests
collectés [`python -m pytest --collect-only -q tests`, 17 décembre]. L'exécution donne 597 tests
réussis et 2 ignorés, les deux tests PostGIS, qui demandent une base ; 7 fichiers de test d'autres
modules sont en outre ignorés faute de `h5py` ou de `timm` sur le poste
[`python -m pytest tests`, 17 décembre].

## 5. Tableau de bord

Le tableau de bord, en React et Leaflet, affiche les alertes en temps réel et leur position sur
une carte [frontend/]. Les fonctions ajoutées dans la dernière phase sont les suivantes :

- la reconnexion automatique du WebSocket avec un délai croissant (de 1 s à 30 s, avec une part
  aléatoire) et un indicateur d'état visible [frontend/src/utils/reconnect.js] ;
- l'affichage des images de preuve et de l'incertitude de position, qui signale une localisation
  grossière lorsque seule la position de la caméra est connue [frontend/src/utils/alertDisplay.js] ;
- au rejet d'une alerte, une liste obligatoire des motifs de la taxonomie M4, suivie d'un
  commentaire facultatif [frontend/src/constants/dismissReasons.js] ;
- hors mode de démonstration, la lecture des caméras et des grilles de prévision depuis le
  backend, la couche de prévision restant désactivée lorsqu'aucun raster n'est disponible
  [frontend/src/api/client.js].

Le tableau de bord est couvert par 94 tests unitaires (Vitest) et par 12 tests de bout en bout
exécutés dans un navigateur réel (Playwright, Chrome sans interface) contre le backend en mémoire,
dont 11 lancés à chaque exécution et 1, l'enregistrement de la vidéo, à la demande
[frontend/e2e/dashboard.spec.js, demo.spec.js, latency.spec.js, saher.spec.js, demo_video.spec.js ;
`npx vitest run` et `npx playwright test`, 22 décembre ; 18 décembre : 28 et 6]. Ces tests ne
dépendent pas d'Internet : chaque tuile de la carte est remplacée par une tuile grise unie et
toute autre requête externe est refusée [frontend/e2e/helpers.js] ; seul l'enregistrement de la
vidéo garde le vrai fond de carte. Les premiers tests de bout en bout vérifient l'affichage d'une alerte avec ses
preuves et son incertitude, l'affichage grossier de la sortie actuelle de `locate()` pour une
caméra réelle (± 20 km), l'obligation de choisir un motif de rejet et sa transmission au
backend, et le passage de l'indicateur de « Live » à « Reconnecting » puis à nouveau à « Live »
lorsque le backend est arrêté puis relancé, et, pour la démonstration, l'arrivée par WebSocket
de l'alerte produite par le rejeu d'une séquence. Les quatre premiers ont révélé deux défauts, corrigés : la carte se
cadrait à la fois sur les alertes et sur les 123 caméras, et, après une reconnexion, le message
d'erreur de la coupure restait affiché et la liste des alertes n'était pas rechargée
[notes personnelles, hors dépôt].

**Captures de la démonstration.** Les cinq captures suivantes viennent de rejeux réels de la
démonstration, lancés avec les commandes de `docs/demo.md` (rejeu de
`20170708_Whittier_syp-n-mobo-c` avec `--dated-calibrations`, YOLO + SAHI sur GPU, tableau de bord
en mode réel, fenêtre de 1 440 × 900) : les quatre premières le 21 décembre, la cinquième le
22 décembre. Seule la figure 5.5 montre une image FIgLib ; dans la plateforme, chaque image de
preuve FIgLib porte la ligne de crédit de HPWREN, visible sous l'image de la figure 5.5.

![Alerte Whittier sur la carte du tableau de bord](figures/saher_alerte_whittier.png)

*Figure 5.1 – Tableau de bord à l'arrivée de l'alerte Whittier (caméra syp-n, confiance 65 %,
position ± 725 m), déclenchée à +4 min de l'ignition, 21,8 s après le lancement du rejeu. La
légende nomme le scénario : « Whittier 2017 (détection) / Alisal 2021 (prévision) ».*

![Prévision de l'Alisal Fire sur la carte](figures/saher_prevision_alisal.png)

*Figure 5.2 – Même carte après trois crans de zoom arrière : l'alerte (confirmée), le champ de
vision de la caméra et la prévision calibrée du membre 3 pour l'Alisal Fire (`fire_25639187`, pour
le 13 octobre 2021), un autre feu que celui détecté.*

![Page Santé du système](figures/saher_sante.png)

*Figure 5.3 – Page Santé (administration) pendant la démonstration : latence mesurée de référence
(99 à 305 ms), latence serveur → écran en direct de cet essai (143 ms, une alerte), caméras en mode
dégradé du worker (fichier d'état non configuré dans cet essai), alertes par heure.*

![Rapport de garde](figures/saher_rapport_garde.png)

*Figure 5.4 – Rapport de garde de la période : l'alerte reçue, confirmée par l'opérateur, avec un
délai de décision de 7 s.*

![Fiche de l'alerte Whittier](figures/saher_fiche_alerte_whittier.png)

*Figure 5.5 – Fiche de l'alerte Whittier, en attente de décision : image de preuve FIgLib de la
caméra syp-n avec la boîte de détection en rouge, ligne de crédit HPWREN sous l'image, position
34.5627, −119.9581 ± 725 m et note de calibration.*

*Data courtesy of HPWREN, University of California San Diego (https://www.hpwren.ucsd.edu/).*

Les tests de bout en bout produisent d'autres captures, hors dépôt (`data/interim/screenshots/`) ;
les images de preuve qu'ils affichent sont de vraies images FIgLib, substituées aux noms de
fichiers de l'alerte d'exemple par le test.

Une démonstration rejoue trois séquences de FIgLib test image par image, à une image par
seconde, à travers YOLO + SAHI et la règle 2 sur 5 figée sur la validation ; au déclenchement,
l'alerte est enregistrée et apparaît dans le tableau de bord par WebSocket [docs/demo.md]. Sur
GPU, les alertes surviennent 1,0, 2,0 et 3,0 minutes après l'ignition étiquetée, pour 0,32 à
0,34 s de traitement par image [data/interim/frame_detection/demo_last_run.json, hors dépôt].
Ces séquences ont été choisies parce que la détection y est nette ; elles illustrent le
fonctionnement et ne remplacent pas les métriques sur l'ensemble du test. Un test Playwright
vérifie ce parcours de bout en bout (captures `08` à `10`). Il a révélé un défaut, corrigé : une
position grossière de ± 10 km n'était pas entièrement visible sur la carte.

Une vidéo de 3 min 17 s est enregistrée par un test Playwright : rejeu, alerte reçue en direct,
preuves et incertitude, rejet avec un motif M4, reconnexion après un redémarrage du backend,
puis une seconde alerte, sur la séquence 4:3 [frontend/e2e/demo_video.spec.js ; vidéo hors dépôt].
Elle a été enregistrée sans MNT : les alertes y montrent la position de la caméra, ± 10 km.

**Scénario de la démonstration finale : « Whittier 2017 (détection) / Alisal 2021 (prévision) ».**
La carte montre deux feux différents, et la légende le dit
[frontend/src/utils/scenario.js, docs/demo.md] :

- **détection** : le rejeu de la séquence FIgLib `20170708_Whittier_syp-n-mobo-c` (caméra
  syp-n de Santa Ynez Peak), avec le MNT et la calibration datée de la caméra mesurée par le
  membre 3 pour cette séquence (cap 22,43°, inclinaison −10,19°, au lieu de 0° et 0°)
  [src/emberwatch/geolocation/camera_calibrations.json, PR #44 ; option `--dated-calibrations`
  du rejeu, comme celle du worker du membre 1, PR #46]. L'alerte YOLO se déclenche à +4 min
  (+240 s, boîte de 273 × 95 px) et est placée à 34,5627 N, −119,9581, à 4,4 km de la caméra
  (`DEM_RAY`, ± 724 m avec les détections en cache, ± 725 m en direct sur GPU : 724,3 m et
  724,9 m en sortie de `locate()`) [`scripts/frame_detection/build_demo_mocks.py` ; rejeu sur GPU,
  22 décembre]. Le **chiffre principal** de géolocalisation pour Whittier est celui du chapitre
  M5 : l'erreur par rapport au point B (position Wikipédia) de la tuile du modèle de référence
  (ResNet-34), à +6 min, **8,1 km** avec les paramètres nominaux de la caméra, puis **3,6 km** après étalonnage.
  La boîte YOLO de Saher (+240 s) tombe à 0,67 km de B : ce résultat est **hors protocole, ce
  n'est pas une précision** (une seule séquence, résultat qui dépend de quelques dizaines de
  pixels et de l'inclinaison) [docs/rapport/m5_geolocalisation.md]. La fiche de l'alerte affiche
  [frontend/src/utils/referenceFires.js] : « Caméra calibrée sur le relief. Boîte YOLO (+4 min) : 0,67 km du point B (Wikipédia) ; tuile du modèle de référence (ResNet-34), à +6 min : 3,6 km. Une seule séquence : une illustration, pas une mesure de précision. » ;
- **prévision** : la prévision calibrée du membre 3 pour l'**Alisal Fire** (`fire_25639187`,
  pour le 13 octobre 2021), dans la couche de prévision. L'origine du feu (CAL FIRE) est à
  14,71 km de Santa Ynez Peak, dans le champ nominal de syp-w
  [scripts/frame_detection/alisal_scenario.py]. FIgLib ne contient aucune image de ce feu : il
  n'est jamais présenté comme une détection. Ce feu est un choix de démo : la prévision de ce
  jour-là n'a pas été évaluée à part [docs/demo.md]. Saher montre l'Alisal Fire ; l'exemple
  d'export I6 du chapitre M6 est un autre feu (`fire_25410483`, prévision du 15 août 2021)
  [docs/rapport/m6_prevision.md].

Les alertes de syp-w (autres séquences de Santa Ynez Peak) restent à la position de la caméra,
± 10 km : sans calibration, l'inclinaison nominale de 0° place la fumée au-dessus de l'horizon.

**Position des boîtes pour les séquences en 4:3.** Les images de FIgLib sont stockées
redimensionnées, sans garder leurs proportions. Pour une séquence enregistrée en 4:3, comme
`20180728_FIRE_rm-w-mobo-c` (2 048 × 1 536, alors que la caméra est aujourd'hui en 3 072 × 2 048)
[configs/temporal_detection/figlib_frame_sizes.csv, src/emberwatch/geolocation/cameras.json], la
boîte de l'alerte est d'abord remise à la taille d'origine de la séquence, puis mise à l'échelle
uniformément vers l'image de la caméra (`rescale_box`, interface I2), comme dans le worker du
membre 1. L'ancienne conversion étirait chaque axe vers la taille de la caméra : pour la boîte du
test, elle plaçait le bas de la boîte 15,8 pixels trop haut, ce qui biaise l'élévation donnée à
`locate()` [tests/frame_detection/test_demo_replay.py].

**Latence d'affichage.** Un test de bout en bout mesure, pour chacune des trois alertes de la
démonstration, le temps entre la fin du traitement de l'image qui déclenche l'alerte (YOLO + SAHI
sur GPU, puis règle 2 sur 5) et l'affichage de la carte d'alerte dans le navigateur, sur
l'horloge de la même machine. Avec la plateforme Saher, les 9 alertes de 3 essais s'affichent
entre 99 et 305 ms ; la première alerte d'un essai est la plus lente (275 à 305 ms), les autres
restent entre 99 et 119 ms. Les mesures précédentes, sur des versions antérieures de l'interface,
donnaient 38 à 137 ms (plateforme précédente), 46 à 60 ms (première version en français) et
25 ms (première interface, 17 décembre). L'exigence est de 10 s
[data/interim/frame_detection/latency_e2e_trials_2026-12-18.json, hors dépôt ;
frontend/e2e/latency.spec.js, 18 décembre]. La page Santé de la plateforme mesure une autre
latence, plus courte : de la réception de l'alerte par le serveur à son affichage sur un tableau
de bord déjà ouvert (24 ms de médiane sur 8 alertes du rejeu de démonstration). L'accueil et la
page Santé affichent tous deux la mesure de référence, 99 à 305 ms, la page Santé gardant à côté
la valeur en direct, étiquetée « serveur → écran » [frontend/src/utils/latency.js]. Le temps de traitement de l'image lui-même (0,32 à 0,34 s sur GPU) n'est pas
compté dans cette latence.


## 6. Intégration avec le travail de l'équipe

L'état des branches de l'équipe a été relevé le 17 décembre, après la fusion des PR #28 à #31
dans `develop` :

- **Worker (membre 1).** Le worker de rejeu est fusionné dans `develop` (PR #20, puis PR #29
  pour la règle d'alerte calibrée et l'exécution ONNX). Il réessaie désormais les réponses trop
  lentes (`TimeoutError`), point bloquant relevé à la relecture [notes personnelles, hors dépôt ;
  backend/app/workers/inference_worker.py]. Il crée les alertes par `POST /alerts`, fusionnée avec la
  PR #35 (section 4), et peut appliquer la calibration datée des caméras
  (`--dated-calibrations`, PR #46). La session d'intégration est décrite pas
  à pas [docs/integration.md], et le lancement du worker à côté du rejeu M2 dans
  [docs/demo.md].
- **`locate()` (membre 3).** La version finale intersecte le rayon de visée avec le modèle
  numérique de terrain (méthode `DEM_RAY`) et revient à la position de la caméra
  (`CAMERA_POSITION`) quand ce n'est pas possible [src/emberwatch/geolocation/locate.py]. Le
  tableau de bord affiche ce second cas comme une position grossière
  [frontend/e2e/dashboard.spec.js]. Depuis la PR #44, une calibration datée (cap et inclinaison
  du jour) existe pour la séquence Whittier 2017 ; la démonstration l'utilise (section 5).
- **Caméras (I5).** Le fichier existe et est servi par l'API.
- **Prévisions (I6).** Le format du GeoTIFF est fixé par l'export du membre 3 et correspond au
  lecteur du backend [docs/rapport/m6_prevision.md, section 7].
- **Essai d'intégration (17 décembre).** Sur `feature/m4-taxonomy-v2` fusionnée en local avec
  `develop`, le backend et le tableau de bord ont tourné avec le code des deux autres membres :
  - une alerte construite par la fonction `build_alert` du worker du membre 1, sur une image
    FIgLib réelle (`20170708_Whittier_syp-n-mobo-c`), puis envoyée par son `AlertPublisher`, a
    reçu 201, et le nouvel essai identique 200, sans doublon ; elle est apparue en direct sur la
    carte, avec sa position et son cercle d'incertitude ;
  - un GeoTIFF écrit par la fonction d'export du membre 3 (`write_probability_geotiff`) a été lu
    par le backend et affiché comme couche de prévision.

  Les scores des tuiles et les probabilités de prévision étaient **synthétiques** : les poids
  des modèles du membre 1 et les exports réels du membre 3 ne sont pas sur le poste du membre 2.
  L'essai valide donc les interfaces I3 et I6 de bout en bout, pas les modèles. Sans MNT, la
  position est celle de la caméra, ± 10 km [essai local, journal hors dépôt].
- **Essai réel worker du membre 1 → Saher (22 décembre).** Avec les poids du membre 1
  (`baseline_best.pt`, `m3_t5_best.pt`, `encoder.onnx`, `m3.onnx`, SHA-256 vérifiées contre les
  empreintes qu'elle a envoyées), son worker, non modifié, a rejoué la séquence FIgLib test
  `20170708_Whittier_syp-n-mobo-c` contre l'API de la plateforme (ONNX FP32, vitesse 20, calibration
  datée, sans le rejeu M2 en parallèle). Les deux modèles sont distincts :

  | | Modèle de référence « 1 image » (modèle de la démo du membre 1) | M3 temporel (T = 5) |
  |---|---|---|
  | Version affichée | `baseline-resnet34-onnx@0.1` | `m3-lstm-transformer-t5-onnx@0.1` |
  | Règle (point « meilleur F1 ») | 2 sur 4, 0,75 / 0,55 | 3 sur 4, 0,525 / 0,325 |
  | Alerte (image d'origine) | +360 s | +420 s |
  | Score max sur la séquence | 0,9987 | 0,9986 |
  | Position affichée | 34,5388 N, −119,9730, ± 1,2 km (`DEM_RAY`) | position de la caméra, ± 10 km (`CAMERA_POSITION`) |
  | Colonne « Détecteur » (libellés actuels) | « Référence ResNet-34 (1 image) » | « M3 temporel » |
  | Image traitée → alerte sur le flux du tableau de bord | 1,11 s | 1,16 s |
  | Décision (image → score), max | 1,37 s | 2,29 s |

  Dans les deux cas, l'alerte est arrivée en direct sur le tableau de bord ouvert, sans
  rechargement (badge « Nouvelle »), avec ses images de preuve FIgLib et la ligne de crédit
  HPWREN ; l'opérateur l'a confirmée depuis Saher et le journal d'audit a enregistré la décision,
  signée `operateur`. Aucune fausse alarme avant l'ignition sur cette séquence. L'alerte de
  référence à +360 s reproduit celle du test du membre 1 (même image, même score maximal 0,9987)
  ; sa boîte est celle du test de Whittier du chapitre M5 (3,6 km du point B). Pour M3, la tuile
  la plus forte est au bord gauche de l'image et non sur la fumée : le rayon ne coupe pas le
  relief et `locate()` revient à la position de la caméra. Une seule séquence : une preuve que la
  chaîne fonctionne pour les deux modèles, pas une mesure de performance. Réserves : le fichier
  `alert_rules.json` n'a pas été transmis, les deux règles ont été reconstruites à partir des
  paramètres publiés au chapitre M3 (seuils et coefficients de Platt arrondis à 3 décimales ;
  seuil brut de la référence 0,69668, contre 0,69665 dans le rapport du membre 1). Un premier
  passage à la vitesse 60 avait sauté 12 images trop tardives sur ce PC (alerte de référence à
  +420 s) ; seuls les passages sans image sautée avant l'alerte sont rapportés
  [`_wiem_tools/essai_m3/`, rapports du worker et captures, hors dépôt].
- **Second essai, avec l'heure de l'image (22 décembre au soir).** Même chaîne, avec l'option
  `--alert-time image` du worker (PR #52 du membre 1, fusionnée) et la calibration datée. Le
  champ `t_first_detection` reçu par l'API est l'heure de l'image FIgLib, en UTC, et Saher
  l'affiche partout (file, fiche, liste) :
  - modèle de référence ResNet-34 (1 image), `baseline-resnet34-onnx@0.1`, vitesse 20, aucune image
    sautée : alerte à +360 s, `t_first_detection` = 2017-07-08T20:43:43Z (image
    `1499546623_+00360.jpg`), boîte [1350,6 ; 818,0 ; 1721,4 ; 1147,6], position ± 1,2 km
    (`DEM_RAY`) ; la boîte du test de Whittier du chapitre M5 (8,1 puis 3,6 km du point B) est
    donc celle du modèle de référence, et non de M3, ce que le membre 1 a confirmé ;
  - M3 temporel, `m3-lstm-transformer-t5-onnx@0.1`, vitesse 10 : alerte à +420 s,
    `t_first_detection` = 2017-07-08T20:44:43Z (image `1499546683_+00420.jpg`), tuile du bord
    gauche [0 ; 517,9 ; 370,8 ; 847,4], position de la caméra (± 10 km). Deux images sur 81 ont
    été sautées parce qu'elles étaient en retard, avant l'alerte ; deux passages à la vitesse 20,
    pendant lesquels le PC était chargé, avaient sauté 19 et 38 images et alerté à +540 et
    +600 s : ils ne sont pas retenus.
  Le worker écrit toujours le modèle dans la case `M3` du champ `models`, même pour la référence ;
  Saher lit la valeur (`baseline-…` : « Référence ResNet-34 (1 image) », sinon « M3 temporel »)
  [frontend/src/utils/alertDisplay.js].
- **Test de charge à 10 caméras (mesure du membre 1).** Modèle de référence ONNX, rejeu à la
  vitesse 2 : décision en 8,5 s au plus, alerte sur le tableau de bord en 0,1 s au plus,
  9 séquences détectées sur 10 et 1 fausse alarme [`replay_10cam_onnx_speed2.json`, transmis par
  le membre 1, hors dépôt].
- **Prédictions M3 (I4).** Le membre 1 a transmis le 10 décembre ses prédictions de validation
  et de test (référence ResNet-34 et M3, SHA-256 vérifiées, toutes les images couvertes) ; la
  comparaison des quatre détecteurs avec son protocole figure en section 3.3 ter
  [data/processed/frame_detection/m4_protocol_comparison.json].

## 7. Limites générales et perspectives

- Le réentraînement sur négatifs difficiles n'atteint pas l'objectif de −30 % (section 3.5), les
  règles après YOLO non plus : −23,3 %, avec une séquence détectée de moins (section 3.5 ter).
- La cohérence de position entre images n'est pas dans la règle I4 (section 2.7) ; essayée avec
  l'hystérésis après YOLO, elle fait partie de la règle de la section 3.5 ter, qui n'atteint pas
  l'objectif.
- La taxonomie M4 est alignée dans le tableau de bord, le module `false_alarms.py`, le contrat
  et le backend, fusionnés dans `develop` avec la PR #35
  [contracts/openapi.yaml, docs/model_cards/m4_false_alarms.md].
- La position n'est fiable que pour les caméras calibrées : seule la séquence Whittier 2017 a une
  calibration datée ; syp-w reste à ± 10 km (section 5). Même calibrée, la position n'est
  illustrée que sur cette séquence : 3,6 km d'erreur par rapport au point B pour la tuile du modèle de
  référence (ResNet-34), à +6 min (8,1 km sans étalonnage) ; les 0,67 km de la boîte YOLO de la démo sont hors protocole
  [docs/rapport/m5_geolocalisation.md].
- La prévision ne part pas de la position de l'alerte. La démonstration montre deux feux de deux
  années différentes : la détection du feu de Whittier (2017) et la prévision du feu d'Alisal
  (2021).
- La prévision est servie comme une seule image PNG et une grille, pas en tuiles
  [backend/app/forecasts/router.py].
- La connexion obligatoire pour lire et décider les alertes est activée par la variable
  `EMBERWATCH_REQUIRE_LOGIN` (mise par le rejeu de démonstration). Elle n'est pas décrite dans le
  contrat I3 [contracts/openapi.yaml].
- L'envoi des alertes par le worker (`POST /alerts`) et le flux en direct (`/ws/alerts`) restent
  sans session : le contrat I3 ne prévoit pas d'authentification.
- La démonstration n'a tourné qu'avec les alertes en mémoire : le stockage PostGIS n'a pas été
  essayé sur le poste du membre 2 (moteur Docker hors service), ni la conservation d'une alerte et
  de sa décision après un redémarrage du backend (section 4).
- Le worker du membre 1 → Saher n'est essayé que sur une séquence (Whittier 2017, section 6),
  pour le modèle de référence et pour M3 : la chaîne fonctionne, mais l'alerte de M3 n'y est
  localisée qu'à la position de la caméra (± 10 km), et la règle calibrée a été reconstruite à
  partir des paramètres publiés. La démonstration principale reste celle du détecteur M2.
**Perspectives (à valider par l'équipe).**

- Ajouter la cohérence de position entre images à la règle de persistance, pour exiger une
  détection « au même endroit » (section 2.7).
- Calibrer les autres caméras, à commencer par syp-w, et mesurer l'erreur de position sur
  plusieurs séquences et non sur la seule séquence Whittier (section 5).
- Faire tourner la démonstration sur PostGIS, avec un redémarrage du backend pour vérifier que les
  alertes et les décisions sont conservées (section 4).
- Faire partir la prévision de la position de l'alerte, sur un même feu, au lieu de montrer deux
  feux de deux années différentes.

## Annexe : reproduction

| Résultat | Commande |
|---|---|
| Préparation de D-Fire | `python scripts/frame_detection/prepare_dfire.py` |
| Entraînement | `python scripts/frame_detection/train_yolo.py` |
| Évaluation D-Fire et débit | `python scripts/frame_detection/eval_dfire.py` |
| Détections FIgLib (val, test) | `python scripts/frame_detection/predict_figlib.py --split val test` |
| Persistance, I4 et rapport | `python scripts/frame_detection/persistence_figlib.py` |
| Temps SAHI | `python scripts/frame_detection/time_sahi_figlib.py --device cuda:0 --frames 50` |
| Galerie des faux positifs | `python scripts/frame_detection/error_gallery_figlib.py` |
| Échantillon et accord | `python scripts/frame_detection/gallery_validation.py sample`, puis `agreement` |
| Minage des négatifs (train) | `python scripts/frame_detection/predict_figlib.py --split train --allow-missing --before-offset -600`, puis `python scripts/frame_detection/mine_hard_negatives.py` |
| Courbes d'analyse (M4) | `python scripts/frame_detection/analysis_figlib.py` |
| Comparaison M2 / M3 | `python scripts/frame_detection/compare_m2_m3.py --m3 <predictions_test.csv> --m3-val <predictions_val.csv>` |
| Scores image seule au format I4 | `python scripts/frame_detection/export_frame_i4.py` |
| Comparaison des quatre détecteurs (protocole du membre 1) | `python scripts/frame_detection/m4_protocol_compare.py --hadil-dir ../data/interim/hadil_m3 --check-metrics ../data/interim/hadil_m3/m3_t5_metrics.json` |
| Démonstration | `python scripts/frame_detection/demo_replay.py --wait` (voir `docs/demo.md`) |
| Démonstration Whittier calibrée | `python -u scripts/frame_detection/demo_replay.py --wait --dated-calibrations --sequence 20170708_Whittier_syp-n-mobo-c` |
| Essai worker du membre 1 → Saher (référence, puis M3) | voir `docs/demo.md`, « Essai réel du 22 décembre » |
| Données du mode maquette (Whittier / Alisal) | `python scripts/frame_detection/build_demo_mocks.py` |
| Jeu de réentraînement (lot 2.8) | `python scripts/frame_detection/build_hn_dataset.py` (après la revue des tuiles) |
| Choix du point de contrôle sur la validation (lot 2.8) | `python scripts/frame_detection/eval_hn_figlib.py --select-on-val ep1=<caches> --out data/interim/frame_detection/hn_ia_val_choice.json` |
| Comparaison à rappel égal (lot 2.8) | `python scripts/frame_detection/eval_hn_figlib.py --candidate <caches du modèle>` |
| Règles d'alarme après YOLO (choix sur val, puis test une fois) | `python scripts/frame_detection/alarm_rules_figlib.py val`, puis `test` |
| Latence d'affichage des alertes | `cd frontend && npx playwright test e2e/latency.spec.js` |
| Tests Python | `python -m pytest tests -q` |
| Tests du tableau de bord | `cd frontend && npm test && npm run build && npm run test:e2e` |
