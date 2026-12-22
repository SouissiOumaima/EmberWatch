# M3 : détection temporelle de la fumée, règle d'alerte et mise en service

Chapitre du membre 1 : modèle de référence image seule, modèle spatio-temporel M3, règle
d'alerte calibrée (lot 1.7), caméras jamais vues (lot 1.8), worker de rejeu (lot 1.6) et export ONNX
(lot 1.9). Les données et le découpage sont décrits dans `m1_figlib.md`. Les prédictions de référence sont
les fichiers I4 du 2026-12-10 (empreintes SHA-256 dans la section 9).

## 1. Protocole d'évaluation

**Image.** AUC de la courbe ROC sur les images (fumée = décalage ≥ 0).

**Séquence** (`emberwatch.temporal_detection.evaluate`). Une alerte est levée quand au moins `k` des `n`
dernières images ont un score au-dessus du seuil (règle « k sur n », `KOfNAlertRule`) ; une fois levée, elle
reste active jusqu'à `n` images négatives d'affilée. Pour noter détections et fausses alarmes séparément, la
règle tourne **deux fois par séquence** : sur la partie avant ignition et, en repartant de zéro, sur la partie
après.

- une alerte avant ignition est une **fausse alarme** ; le taux est rapporté en **fausses alarmes par
  jour-caméra** (temps observé avant ignition) ;
- la séquence est **détectée** si une alerte est levée après ignition ; le **délai** est le temps entre la
  première image avec fumée et cette alerte ;
- **précision de séquence** : séquences détectées / (détectées + séquences avec au moins une fausse alarme) ;
  **F1 de séquence** à partir de cette précision et du taux de détection.

**Choix du seuil.** Le seuil maximise le F1 de séquence sur la **validation** (grille de 0,05 à 0,95, étendue
à 0,97, 0,98 et 0,99), puis il est appliqué tel quel au test. Les modèles sont aussi choisis sur la
validation.

## 2. Modèle de référence image seule

ResNet-34 pré-entraîné sur ImageNet (`timm`), appliqué à chacune des 45 tuiles d'une image. FIgLib ne donne
qu'une étiquette par image : le modèle apprend par **apprentissage multi-instances**, le score de l'image étant
le score de sa **meilleure tuile**. AdamW (taux 1e-4), 5 époques de 8 000 images, lots de 4 images, GPU T4,
78 minutes ; meilleure époque : 4 (AUC de validation 0,820). Poids : jeu Kaggle `ljhadil/emberwatch-baseline-v1`.

| Split | AUC image | Détectées | Délai moyen | Fausses alarmes / jour-caméra | F1 séquence |
|---|---|---|---|---|---|
| val (seuil 0,70) | 0,820 | 85,1 % | 9,8 min | 8,0 | 0,869 |
| test (seuil 0,70) | 0,858 | 90,5 % (67/74) | 8,1 min | 7,8 | 0,893 |

## 3. Modèle spatio-temporel M3

**Cache d'embeddings.** L'encodeur du modèle de référence est passé une fois sur les 45 tuiles des 37 845 images :
37 845 × 45 × 512 valeurs en float16 (1,74 Go, 19,6 minutes sur T4, jeu Kaggle `ljhadil/emberwatch-embeddings-v1`).
Contrôle : l'AUC recalculée à partir du cache retrouve celle du modèle (val 0,820, test 0,858). M3 s'entraîne
ensuite en quelques minutes par configuration.

**Architecture** (inspirée de SmokeyNet). Les embeddings des `T` dernières images d'une caméra sont projetés en
256 dimensions ; le temps écoulé depuis l'image précédente est ajouté (log(1 + minutes)), car des images manquent
et certaines caméras ont un autre rythme. Un **LSTM par tuile** suit l'évolution de chaque tuile dans le temps
(la fumée monte et s'étale, les nuages et les reflets changent autrement), puis un **transformeur à 2 couches
sur les 45 tuiles**, avec un jeton « image », combine l'information spatiale. Perte : BCE sur l'image + 0,5 × BCE
sur la meilleure tuile ; dropout d'entrée 0,2 et bruit 0,1 ; AdamW 3e-4, one-cycle, 15 époques.

| Configuration | AUC val / test | Détectées val / test | F1 séq. val / test | Délai val / test (min) | Fausses alarmes/jour val / test | Meilleure époque |
|---|---|---|---|---|---|---|
| référence (image seule) | 0,820 / 0,858 | 85,1 / 90,5 % | 0,869 / 0,893 | 9,8 / 8,1 | 8,0 / 7,8 | – |
| 1 image, spatial seul | 0,826 / 0,859 | 86,5 / 91,9 % | 0,853 / 0,866 | 8,0 / 6,9 | 9,5 / 12,2 | 1 |
| 2 images, LSTM | 0,833 / 0,857 | 90,5 / 94,6 % | 0,876 / 0,875 | 7,6 / 7,4 | 9,0 / 12,8 | 4 |
| 3 images, LSTM | 0,836 / 0,859 | 91,9 / 94,6 % | 0,866 / 0,864 | 7,1 / 7,0 | 11,5 / 15,5 | 7 |
| **5 images, LSTM (retenu)** | **0,841 / 0,874** | 86,5 / 90,5 % | 0,871 / 0,876 | 9,0 / 8,1 | 7,5 / 8,3 | 1 |

La configuration à 5 images est retenue sur l'AUC de validation (seuil optimal 0,95).

**Lecture.**

- Plus d'images donnent une meilleure AUC de validation (0,820 → 0,841) : l'information temporelle existe.
- Au niveau des séquences, M3 n'est pas un gain net : selon la configuration, il détecte un peu plus de feux,
  environ 2 minutes plus tôt, mais avec autant ou plus de fausses alarmes. Un ou deux feux sur 74 d'écart sont
  dans le bruit.
- **Surapprentissage marqué** : la perte d'entraînement descend à 0,12–0,30 alors que l'AUC de validation
  plafonne entre les époques 1 et 7. Cause probable : les embeddings d'entraînement viennent d'un encodeur
  entraîné sur ces mêmes images (AUC du cache 0,901 en train contre 0,820 en validation), donc M3 apprend sur
  des entrées plus faciles que celles du test. Une option qui entraîne l'encodeur sur une moitié des feux et M3
  sur l'autre (`--train-half`) est dans le code mais n'a pas été lancée.
- Le seuil optimal de M3 est 0,95 pour toutes les configurations : ses scores sont trop sûrs d'eux (section 5).

**Différences d'images (lot 1.5).** Le cahier des charges demande une ablation avec et sans différences
d'images. Avec l'option `differences`, chaque tuile reçoit, en plus de son embedding, la différence avec son
embedding dans l'image précédente (zéro pour l'image la plus ancienne). La différence est prise sur les
embeddings du cache et non sur les pixels, ce qui évite un nouveau passage de l'encodeur sur les 37 845 images.
Configuration retenue (5 images, LSTM, transformeur), mêmes réglages, **3 graines** par variante
(`python -m emberwatch.temporal_detection.ablate_differences`, Kaggle T4, 18 décembre 2026, environ 7 min par
entraînement), seuil choisi sur la validation, moyenne ± écart-type sur les graines :

| Variante | AUC val / test | F1 séq. val / test | Détectées val / test | Délai val / test (min) | Fausses alarmes/jour val / test |
|---|---|---|---|---|---|
| sans différences | 0,847 ± 0,007 / 0,869 ± 0,007 | 0,873 ± 0,002 / 0,884 ± 0,007 | 87,8 ± 3,6 / 92,3 ± 3,1 % | 8,7 ± 0,9 / 8,5 ± 1,0 | 7,1 ± 3,0 / 8,3 ± 2,8 |
| avec différences | 0,848 ± 0,003 / 0,871 ± 0,007 | 0,874 ± 0,009 / 0,890 ± 0,011 | 86,0 ± 1,6 / 91,0 ± 0,8 % | 9,1 ± 1,1 / 8,5 ± 0,6 | 5,8 ± 0,8 / 7,4 ± 1,9 |
| référence image seule (mêmes images) | 0,820 / 0,858 | 0,869 / 0,893 | 85,1 / 90,5 % | 9,8 / 8,1 | 8,0 / 7,8 |

Lecture :

- **Les différences n'apportent pas de gain mesurable.** Tous les écarts entre les deux variantes sont plus
  petits que l'écart-type entre graines. Le LSTM voit déjà les embeddings successifs d'une même tuile et peut
  calculer lui-même ce changement : le donner explicitement ne l'aide pas. Les différences rendent les fausses
  alarmes un peu moins variables d'une graine à l'autre, sans que la baisse moyenne (8,3 → 7,4 par jour en test)
  dépasse le bruit.
- Le modèle retenu reste donc **sans différences**, plus simple, et c'est celui qui est exporté en ONNX et
  utilisé par le worker.
- Les 3 graines donnent aussi l'ordre de grandeur du bruit d'un entraînement : ± 3 points de séquences détectées
  et ± 2 à 3 fausses alarmes par jour. Les écarts de 1 ou 2 feux du tableau précédent sont dans ce bruit. Sur 3
  graines, M3 reste au niveau du modèle image seule en test (F1 séquence 0,884 contre 0,893).
- Limite : des différences de pixels, ou un flot optique, verraient des changements fins que l'encodeur (entraîné
  sur des images seules) ne garde peut-être pas dans ses embeddings. Elles demanderaient un nouvel encodeur
  entraîné sur ces entrées, hors du temps du projet.

## 4. Comparaison avec le détecteur image M2 (M4, membre 2)

Calculée par le membre 2 avec notre `evaluate.py`, sans modification, sur les 74 séquences de test ; les seuils
choisis sur la validation sont retrouvés à l'identique.

| Modèle | Seuil | Détectées | F1 séquence | Fausses alarmes / jour-caméra | Délai moyen |
|---|---|---|---|---|---|
| ResNet-34 image seule | 0,70 | 67 | 0,893 | 7,8 | 8,12 min |
| M3, 5 images | 0,95 | 67 | 0,876 | 8,3 | 8,14 min |
| M2 YOLO + SAHI, image seule (D-Fire) | 0,40 | 63 | 0,846 | 7,8 | 9,54 min |

Le modèle image seule devance légèrement M3 sur le test, ce qui est cohérent avec le surapprentissage de M3.
M2 est derrière les deux : il est entraîné sur D-Fire, pas sur FIgLib.

## 5. Règle d'alerte calibrée avec hystérésis (lot 1.7)

Code : `emberwatch.temporal_detection.alert_rule` et `python -m emberwatch.temporal_detection.calibrate_alert_rule`.

**Calibration.** Une régression de Platt (`p = sigmoïde(a · logit(score) + b)`) est ajustée sur les images de
validation. Elle ne change pas l'ordre des scores (même AUC), donc à elle seule aucune alerte ; elle donne un
seuil qui se lit comme une probabilité et se compare d'un modèle à l'autre.

| Modèle | a, b | ECE val brut → calibré | ECE test brut → calibré | Brier test brut → calibré |
|---|---|---|---|---|
| référence | 0,869 ; 0,376 | 0,074 → 0,016 | 0,053 → 0,040 | 0,148 → 0,147 |
| M3, 5 images | 0,454 ; −0,191 | 0,109 → 0,038 | 0,090 → 0,045 | 0,151 → 0,140 |

La pente de 0,45 pour M3 confirme que ses scores étaient environ deux fois trop sûrs d'eux.

**Hystérésis.** L'alerte se lève quand `k` des `n` derniers scores dépassent le seuil haut, et ne se réarme
qu'après `n` scores sous un **seuil bas**. Avec seuil bas = seuil haut, c'est exactement l'ancienne règle
(vérifié sur des séquences aléatoires) ; un seuil bas plus faible évite qu'un score qui oscille autour du seuil
relance une alerte à chaque passage.

**Choix sur la validation.** 840 règles sont évaluées (`k` sur `n` parmi 1/1, 2/3, 2/4, 3/4, 3/5 ; seuil haut de
0,05 à 0,995 ; seuil bas égal ou plus bas de 0,1, 0,2 ou 0,3). Trois points de fonctionnement sont choisis **sur
la validation seule** : meilleur F1, et le plus de feux détectés avec au plus 2 ou 5 fausses alarmes par
jour-caméra. Ils sont appliqués une fois au test, avec un intervalle à 95 % obtenu en rééchantillonnant les
séquences (2 000 tirages).

| Modèle | Point de fonctionnement | Règle (seuils calibrés haut / bas) | Détectées | Fausses alarmes / jour-caméra [IC 95 %] | Délai moyen | F1 |
|---|---|---|---|---|---|---|
| référence | ancien (2 sur 3, 0,70 brut) | – | 90,5 % | 7,8 | 8,1 min | 0,893 |
| référence | meilleur F1 | 2 sur 4, 0,75 / 0,55 | 90,5 % | 5,5 [2,3 – 9,6] | 8,1 min | 0,893 |
| référence | ≤ 2 par jour sur val | 2 sur 4, 0,95 | 67,6 % | 1,1 [0 – 2,9] | 10,8 min | 0,794 |
| référence | ≤ 5 par jour sur val | 2 sur 4, 0,65 / 0,35 | 93,2 % | 9,4 [5,6 – 14,0] | 7,6 min | 0,868 |
| M3 | ancien (2 sur 3, 0,95 brut) | – | 90,5 % | 8,3 | 8,1 min | 0,876 |
| M3 | meilleur F1 | 3 sur 4, 0,525 / 0,325 | 93,2 % | 12,2 [8,3 – 16,6] | 7,0 min | 0,836 |
| M3 | ≤ 2 par jour sur val | 1 sur 1, 0,925 / 0,825 | 73,0 % | 1,7 [0 – 3,9] | 11,2 min | 0,824 |
| M3 | ≤ 5 par jour sur val | 2 sur 4, 0,75 / 0,55 | 91,9 % | 7,2 [4,0 – 11,2] | 8,1 min | 0,877 |

![Feux détectés selon les fausses alarmes par jour-caméra (validation et test)](figures/m3_tradeoff_detection.png)

![Feux détectés dans les 10 minutes selon les fausses alarmes par jour-caméra](figures/m3_tradeoff_within_10min.png)

*Lignes : meilleure règle de la grille à chaque niveau de fausses alarmes. Points : règles choisies sur la
validation pour les budgets de 2 et 5 fausses alarmes par jour-caméra.*

**Lecture.**

- **L'hystérésis est le seul changement qui gagne sur le test sans rien coûter** : pour le modèle de référence,
  2 sur 4 avec un seuil de réarmement plus bas garde la détection, le délai et le F1, et fait passer les fausses
  alarmes de 7,8 à 5,5 par jour-caméra (de 14 à 10 alarmes).
- **Les budgets fixés sur la validation ne se retrouvent qu'à un facteur 2 près sur le test.** La validation et
  le test ne contiennent que 2,0 et 1,8 jours-caméra avant ignition, soit une dizaine d'alarmes à 5 par jour :
  un taux de fausses alarmes y est très imprécis (intervalles du tableau).
- Vers 1 à 2 fausses alarmes par jour-caméra, deux tiers à trois quarts des feux sont détectés, en 11 minutes
  environ. Les courbes du modèle de référence et de M3 se superposent dans ce bruit.
- **En fonctionnement continu** (une seule règle sur toute la séquence, comme en service), une fausse alarme
  encore active au moment de l'ignition masque la détection : le test passe de 90,5 à 85,1 % de feux détectés
  (référence, meilleur F1) et de 93,2 à 73,0 % (M3, meilleur F1, qui lève plus d'alarmes). Une partie de ces
  alarmes pourrait être la fumée précoce trouvée par le membre 2 avant l'heure d'ignition FIgLib.

## 6. Caméras jamais vues (lot 1.8)

Code : `python -m emberwatch.temporal_detection.evaluate_unseen`. Les 74 séquences de test sont séparées en points
de vue vus en entraînement ou validation (42 séquences, 27 points de vue), points de vue jamais vus (32 séquences,
13 points de vue) et, plus strict, tours sans aucune caméra hors du test (5 séquences, 3 points de vue :
`ch-s`, `syp-n`, `syp-w`). L'intervalle de la différence est obtenu en rééchantillonnant des **points de vue
entiers** (les séquences d'une même caméra se ressemblent : `rm-e` fournit à lui seul 11 des 32 séquences) ; il
n'est pas calculé pour les tours jamais vues (3 points de vue).

| Modèle, règle | Vus | Jamais vus | Tours jamais vues | Détectées, jamais vus − vus [IC 95 %] |
|---|---|---|---|---|
| référence, 2 sur 3 à 0,70 | 85,7 %, 10,7 FA/jour, 9,0 min, AUC 0,827 | 96,9 %, 3,9 FA/jour, 7,1 min, AUC 0,893 | 5/5, 0 FA | +11 points [+1,6 ; +22,7] |
| référence, règle 1.7 meilleur F1 | 85,7 %, 6,8 FA/jour, 9,0 min | 96,9 %, 3,9 FA/jour, 7,0 min | 5/5, 0 FA | +11 points [+1,6 ; +22,7] |
| M3, 2 sur 3 à 0,95 | 85,7 %, 10,7 FA/jour, 8,9 min, AUC 0,841 | 96,9 %, 5,2 FA/jour, 7,3 min, AUC 0,915 | 5/5, 0 FA | +11 points [+1,6 ; +22,7] |
| M3, règle 1.7 ≤ 5 par jour | 88,1 %, 8,8 FA/jour, 8,8 min | 96,9 %, 5,2 FA/jour, 7,2 min | 5/5, 0 FA | +9 points [0 ; +19,1] |

Sans `rm-e`, les 21 séquences restantes de points de vue jamais vus sont toutes détectées par les deux modèles.

**Lecture.**

- **Aucune dégradation sur les caméras jamais vues** : elles font aussi bien ou mieux que les caméras vues, pour
  les deux modèles et toutes les règles.
- L'écart tient au contenu des séquences plutôt qu'à la caméra : les ratés et fausses alarmes du groupe « vus »
  viennent surtout des brûlages dirigés d'octobre 2023 (`bm-s`, `mg-s`, `bi-s`, `bh-s`) et de ChurchFire `ws-w`,
  une des séquences où le membre 2 a vu de la fumée avant l'heure d'ignition.
- **Limite** : les points de vue jamais vus sont surtout d'autres directions de tours déjà vues ; seules 3 tours
  sont vraiment nouvelles (5 séquences), trop peu pour conclure seules. FIgLib ne permet pas de tester une autre
  région ni un autre réseau de caméras.

## 7. Worker de rejeu (lot 1.6)

`backend/app/workers/inference_worker.py`, avec `emberwatch.temporal_detection.online.StreamingDetector`. Chaque
séquence FIgLib joue le rôle d'une caméra : ses images arrivent dans l'ordre, espacées de leur temps réel divisé
par `--speed`. Pour chaque image, le worker :

1. découpe l'image en 45 tuiles et calcule une seule fois leurs embeddings (la pile des `T` derniers est gardée
   par caméra) ;
2. calcule le score avec M3 (ou le modèle de référence) et applique la règle de la caméra : 2 sur 3, ou la règle
   calibrée du lot 1.7 (`--alert-rule`, `--operating-point`) ;
3. à l'alerte, construit l'`Alert` (contrat I3) : boîte de la meilleure tuile ramenée dans les pixels de la
   caméra (resize défait axe par axe vers la taille d'origine de la séquence, puis `rescale_box` du M5), cap et
   élévation, position par `locate()` (I2) ;
4. l'envoie par `POST /alerts` : 201 créée, 200 même alerte déjà reçue (nouvel essai sans doublon), 409 même
   identifiant avec un autre contenu, 422 alerte invalide (jamais réessayée) ; délai dépassé, connexion coupée et
   erreurs 5xx sont réessayés avec le même corps. Une alerte refusée ou non transmise est notée dans le rapport et
   le rejeu continue.

Le worker tourne dans son propre processus (service `worker` de docker-compose, profil `demo`), qui attend que
l'API soit en bonne santé.

Avec `--onnx`, l'encodeur et la tête tournent dans ONNX Runtime (graphes du lot 1.9, `--int8` pour les versions
INT8) ; les scores sont identiques à ceux de PyTorch (écart inférieur à 10⁻⁴, testé).

**Correction d'un défaut.** Jusqu'au 15 décembre, le worker calculait les pas de temps donnés à M3 à partir
d'horodatages Unix en float32, qui ne sont exacts qu'à 128 s près vers 1,6·10⁹ s : deux pas d'une minute
arrivaient comme 128 s puis 0 s. L'entraînement et l'évaluation (sections 3 à 6) n'étaient pas touchés, car ils
calculent les écarts en float64. Le rejeu M3 ci-dessous est celui fait après la correction ; avant, `hp-n` était
détecté à +4 min au lieu de +3 min, le reste était identique.

**Rejeu sur 3 caméras du test** (PC de Hadil, CPU, 243 images, sans API, même soirée) :

| Caméra | M3, 2 sur 3 à 0,95 (PyTorch) | Référence, règle 1.7 meilleur F1 (PyTorch) | Référence, règle 1.7 meilleur F1 (ONNX FP32) |
|---|---|---|---|
| `hp-n` | détecté à +3 min | détecté à +3 min | détecté à +3 min |
| `syp-n` | détecté à +7 min | détecté à +6 min | détecté à +6 min |
| `hp-w` | fausse alarme à −15 min, puis détecté à +10 min | fausse alarme à −14 min, puis détecté à +10 min | fausse alarme à −14 min, puis détecté à +10 min |
| Latence par image (moyenne / p95) | 0,96 s / 1,00 s | 1,01 s / 1,05 s | **0,58 s / 0,62 s** |

La version ONNX donne exactement les mêmes alertes, 1,7 fois plus vite. À une image par minute et par caméra, la
seule latence des modèles permettrait à un processus CPU de suivre environ 60 caméras avec PyTorch et une centaine
avec ONNX. Le test à 10 caméras ci-dessous montre que la limite réelle est plus basse : avec l'API et le tableau de
bord sur la même machine, et des images qui arrivent en même temps. La charge de la machine varie d'une exécution à
l'autre : les latences sont des ordres de grandeur.

**Test à 10 caméras (cahier des charges, section 10).** Le cahier demande au moins 10 caméras rejouées en parallèle
à une image par minute, une décision au plus 10 s après l'arrivée d'une image (sur le GPU de référence), et
l'alerte visible dans le tableau de bord au plus 10 s plus tard. Le test est fait sans GPU. Montage : PC de Hadil
(CPU), API en stockage mémoire, tableau de bord et worker sur
la même machine ; modèle de référence, règle 1.7 au meilleur F1, ONNX FP32 ; 10 séquences du test (une par
caméra), 810 images. Le worker mesure deux délais :

- **délai de décision** : de l'heure où l'image est due jusqu'à la fin de son traitement (chargement, tuiles,
  modèles, règle). L'attente d'une image derrière celles des autres caméras y est comprise ;
- **délai jusqu'au tableau de bord** (option `--watch-dashboard`) : de la fin du traitement de l'image qui
  déclenche l'alerte jusqu'à la réception de l'alerte sur `/ws/alerts`, par un client WebSocket comme le tableau
  de bord. L'affichage de la carte dans le navigateur n'est pas compris dans ce délai. Le membre 2 l'a mesuré pour
  la démo M2 avec `frontend/e2e/latency.spec.js`, de la fin du traitement de l'image jusqu'à la carte affichée
  (envoi de l'alerte et diffusion WebSocket compris) : de 99 à 305 ms, soit bien moins que les 10 s demandées.

Le test a été fait à deux vitesses de rejeu, plus exigeantes que le cahier : la vitesse 2 donne 2 fois la charge
de 10 vraies caméras, la vitesse 5 la donne 5 fois.

| 17–18 décembre 2026 | Vitesse 2 (2 × la charge) | Vitesse 5 (5 × la charge) |
|---|---|---|
| Images à traiter par minute | 20,2 | 50,6 |
| Latence des modèles par image (moyenne / p95) | 0,61 s / 0,86 s | 1,59 s / 1,89 s |
| Délai de décision (moyenne / p95 / maximum) | 3,7 s / 7,0 s / 8,5 s | 219 s / 455 s / 494 s |
| Décisions après plus de 10 s | **0 sur 810** | 715 sur 810 |
| Alertes reçues par le tableau de bord | 10 sur 10 | 10 sur 10 |
| Délai jusqu'au tableau de bord (moyenne / maximum) | **0,02 s / 0,10 s** | 2,1 s / 2,4 s |
| Critères du cahier (10 s et 10 s) | **atteints tous les deux** | décision non atteinte |

Les alertes sont les mêmes aux deux vitesses, car le retard du worker ne change pas les scores : 9 caméras
détectées sur 10, de +2 à +25 min après l'ignition, et la fausse alarme de `hp-w` à −14 min.

Lecture :

- **À 2 fois la charge, les deux critères sont atteints.** Le délai de décision ne vient pas des modèles (0,6 s par
  image) mais de l'arrivée simultanée des images : les séquences rejouées commencent ensemble, leurs images tombent
  au même moment, et la dernière des 10 attend que les 9 autres soient traitées (environ 0,85 s chacune avec le
  chargement), d'où 8,5 s au maximum. Ces rafales ont la même taille à la vitesse réelle : la marge sous les 10 s
  est donc faible, et une douzaine de caméras synchronisées la dépasserait. De vraies caméras ne sont pas
  synchronisées, ce qui étale la charge, mais le worker ne devrait pas compter dessus. Pistes : traiter ensemble,
  en un seul appel ONNX, les images qui arrivent au même moment ; le graphe INT8 (0,38 s par image au lot 1.9) ; un
  worker par groupe de caméras.
- **À 5 fois la charge, un seul processus ne suit plus.** Il traite 810 images en 1 454 s, soit 33 par minute avec
  l'API, le tableau de bord et le navigateur sur le même processeur, moins que les 50,6 demandées. Les images
  s'accumulent et le délai monte jusqu'à 8 min. Le mode dégradé ajouté ensuite (lot 1.8, sous-section suivante)
  traite ce cas : il ne garde que la dernière image de chaque caméra, le signale, et borne le délai à 22 s. Les
  latences des modèles y sont aussi plus fortes (1,59 s contre 0,61 s pour les mêmes graphes), car le processeur
  est saturé.
- Les 2 s jusqu'au tableau de bord de la vitesse 5 venaient de l'adresse `http://localhost:8000` : sous Windows,
  le client essaie d'abord IPv6, refusé après environ 2 s, puis IPv4. Avec `http://127.0.0.1:8000` (vitesse 2),
  il reste 0,1 s au maximum.

**Robustesse du worker (lot 1.8, cahier des charges section 10).** Le cahier demande aucun plantage sur des
images manquantes, une caméra tournée ou des images de nuit, et un mode dégradé clairement signalé. Avant le
modèle, chaque image passe des contrôles (`emberwatch.temporal_detection.frame_checks`), calculés sur un pixel sur
16 (65 × 116) en environ 2 ms :

| Situation | Statut | Réaction du worker |
|---|---|---|
| fichier absent ou JPEG illisible | `missing` | image ignorée, le rejeu continue |
| taille inattendue | `invalid` | image ignorée |
| luminosité moyenne < 25 (nuit) | `dark` | détection suspendue : les modèles n'ont vu que des images de jour |
| écart-type < 4 (brouillard épais, capteur blanc) | `flat` | image ignorée |
| plus de 10 min sans image utilisable | `gap` | historique de la caméra (pile M3, règle d'alerte) remis à zéro |
| vue décalée d'au moins 32 px (caméra tournée) | `moved` | historique remis à zéro ; le cap des alertes est à revérifier |
| worker en retard de plus de 10 s | `late` | image sautée si une plus récente de la même caméra est due, jamais deux de suite |

Le décalage de la vue est mesuré par corrélation de phase entre l'image et la précédente : seule la phase du
spectre croisé est gardée, si bien qu'un changement de lumière ne déplace pas le pic, alors qu'une translation de
la scène le déplace. Une caméra passe en **mode dégradé** au premier statut anormal et en sort quand son historique
est de nouveau rempli. Chaque changement est affiché (`DEGRADED caméra : raison`, `RECOVERED caméra`), gardé dans le
rapport (périodes, nombre d'images par statut) et écrit dans un fichier JSON (`--status-file`) que l'API ou le
tableau de bord peuvent lire. La page Santé de la plateforme du membre 2 le lit (variable `WORKER_STATUS_FILE`)
et liste les caméras dégradées avec leur motif ; la date « depuis » est celle de l'image, pas celle du rejeu.

*Seuils.* Sur les 2 312 images propres de validation présentes sur le disque (30 séquences), aucune image n'est
signalée. La luminosité minimale est de 79,6 (seuil 25), l'écart-type minimal de 46,9 (seuil 4), le décalage
maximal entre deux images consécutives de 0,7 px (seuil 32 px), le plus grand trou de 300 s (seuil 600 s). Les
marges sont larges.

*Test.* `python -m backend.app.workers.robustness_test` rejoue les 10 caméras de test du test à 10 caméras (référence,
règle 1.7 au meilleur F1, ONNX FP32, sans API), une fois par scénario, avec des pannes injectées dans les images :

| Scénario (18 décembre 2026) | Plantage | Pannes injectées → signalées | Détectées | Fausses alarmes | Délai moyen | Décision max |
|---|---|---|---|---|---|---|
| aucune panne | non | – | 9/10 | 1 | 9,1 min | 1,1 s |
| images manquantes : 10 % illisibles, 5 % uniformes, 15 min sans image (de −25 à −10 min) | non | 59 illisibles, 28 uniformes, 10 trous → **toutes** | 9/10 | 0 | 9,4 min | 1,1 s |
| nuit jusqu'à 15 min avant l'ignition (7 % de la lumière et bruit) | non | 250 images sombres → **toutes** | 9/10 | 1 | 9,1 min | 1,9 s |
| caméra tournée à −10 min (vue décalée de 100 px) | non | 10 caméras → **toutes** | 8/10 | 1 | 9,5 min | 2,0 s |
| surcharge : vitesse 5, retard maximal 10 s | non | 175 images sautées (22 %) | 9/10 | 1 | 9,2 min | 22,2 s |

Lecture :

- **Aucun plantage, et toutes les pannes injectées sont signalées**, sans fausse alerte des contrôles sur les
  images propres. L'exigence du cahier est remplie.
- *Images manquantes* : les détections restent les mêmes, parfois une minute plus tard. La fausse alarme de `hp-w`
  (−14 min) tombait dans le trou de 15 min.
- *Nuit* : les 10 caméras sortent du mode dégradé à −15 min, au retour du jour, puis détectent comme sans panne.
  Les images de nuit ne sont pas analysées : un départ de feu la nuit n'est pas vu, ce que le mode dégradé signale.
- *Caméra tournée* : retour à la normale 3 min après la rotation (la règle 2 sur 4 doit revoir 4 images). `hp-n`,
  détectée à +3 min avec un score de 1,00 sans panne, n'est plus détectée. Cause probable, non vérifiée : sa fumée
  est près du bord gauche et le décalage de 100 px la sort de l'image. Après une vraie rotation, le cap et la
  position des alertes sont faux tant que la caméra n'est pas recalibrée (M5).
- *Surcharge* : à 5 fois la charge, le processeur ne peut pas tenir les 10 s (un tour de 10 caméras prend déjà
  environ 16 s). Le worker garde les images les plus récentes : le délai maximal reste à 22 s au lieu de 494 s
  sans mode dégradé (test à 10 caméras ci-dessus), et les détections sont celles du rejeu sans panne. Une première version
  sautait toujours les mêmes caméras, celles traitées en dernier à chaque tour : `tp-e` et `sp-e` sont restées plus
  de 10 min sans image analysée et `tp-e` a perdu sa détection (8/10). La règle « jamais deux images de suite de
  la même caméra » a corrigé ce défaut. Dans ce rejeu, le mode dégradé s'allumait et s'éteignait à chaque image
  sautée (175 périodes) ; depuis, une caméra ne sort du mode « en retard » qu'après 5 images traitées à l'heure, ce
  qui donne une seule période par caméra pendant la surcharge (vérifié par les tests, pas encore rejoué sur
  FIgLib).
- *Limites* : les pannes sont simulées (assombrissement, décalage de l'image, fichiers retirés) ; FIgLib ne
  contient ni vraies séquences de nuit ni vraie rotation de caméra.

## 8. Export ONNX et INT8 (lot 1.9)

Code : `python -m emberwatch.temporal_detection.export_onnx`. Deux graphes, comme dans le worker : l'encodeur
(45 tuiles en uint8 → embeddings et scores de tuile, normalisation incluse) et la tête M3 (pile de 5 images et
pas de temps → scores). INT8 : encodeur quantifié en statique (QDQ, poids par canal, activations calibrées au
99,999ᵉ centile sur 64 images, une image à la fois pour tenir en mémoire), tête M3 en dynamique. La quantification
dynamique des convolutions a été écartée : 9 fois plus lente que le FP32 sur CPU.

PC de Hadil, CPU, une exécution (encodeur + M3, par image) :

| Version | Latence par image | Fichiers | AUC, 100 images de test | Même décision que PyTorch à 0,95 | Plus grand écart de score |
|---|---|---|---|---|---|
| PyTorch FP32 | 1 030 ms | 88 Mo | 0,789 | – | – |
| ONNX FP32 | 770 ms (× 1,3) | 88 Mo | 0,789 | 100 % | 0,000 |
| ONNX INT8 | 379 ms (× 2,7) | 22 Mo | 0,814 | 98 % | 0,595 |

- ONNX FP32 est exact et plus rapide : c'est la version par défaut proposée.
- INT8 est 2,7 fois plus rapide et 4 fois plus léger. Il garde le classement (AUC non dégradée, sur seulement
  100 images) mais déplace fortement quelques scores : 2 décisions sur 100 changent au seuil de 0,95. L'écart vient
  de l'encodeur (garder M3 en FP32 donne les mêmes chiffres). Le calibrage au centile fait mieux que le min-max
  (97 % d'accord, AUC 0,782). Le fichier `export_report.json` de la première exportation, faite avec le min-max,
  donne 2 819 ms (PyTorch), 1 783 ms (ONNX FP32) et 800 ms (INT8) : sur ce PC, les temps varient jusqu'à un
  facteur 2,7 d'une exécution à l'autre, alors que les rapports de vitesse restent proches (ONNX FP32 de 1,3 à
  1,6 fois plus rapide, INT8 de 2,7 à 3,5 fois). Le tableau donne l'exportation finale, au centile.
- Limites : images de calibration tirées des séquences présentes localement (tous splits confondus ; seules les
  plages de valeurs sont apprises, pas les étiquettes) ; vérification sur 100 images seulement ; pas de vérification
  de l'INT8 sur des séquences entières avec la règle d'alerte.

## 9. Limites

- **Surapprentissage de M3** (section 3) : la piste de l'encodeur entraîné sur une moitié des feux n'a pas été
  lancée ; M3 ne fait pas mieux que le modèle image seule sur le test.
- **Fausses alarmes mesurées sur peu de temps** : 2,0 et 1,8 jours-caméra avant ignition en validation et en test.
- **Heure d'ignition** : de la fumée visible avant l'heure FIgLib dans 7 séquences (galerie M4, section 10) ;
  l'effet sur nos chiffres est mesuré ci-dessous.
- **Une seule graine** pour chaque entraînement, sauf l'ablation des différences (3 graines, section 3), qui
  donne l'ordre de grandeur du bruit.
- **Géolocalisation dans le worker** : sans les dalles du MNT montées dans le conteneur, toutes les alertes
  donnent la position de la caméra (voir M5).
- **La boîte d'une alerte est une tuile entière** (224 px, soit 370 × 330 px dans une image de 3072 × 2048), pas
  une boîte serrée sur la fumée. `locate()` vise le bas-centre de la boîte : quand le bas de la tuile tombe sous la
  base du panache, sur un relief plus proche, la position calculée est trop près de la caméra. Sur le feu de
  Whittier (test quasi indépendant du membre 3, chapitre M5 ; alerte du worker dans la configuration de la démo,
  c'est-à-dire le modèle de référence ResNet-34 image seule avec la règle calibrée, à +360 s ; M3 alerte sur
  cette séquence à +420 s), le bas de la tuile est environ 100 px sous la base
  visible du panache et touche la crête du premier plan à 1,4 km de la caméra, alors que le feu est à 5,0 km :
  l'erreur passe de 8,1 km avec les paramètres nominaux de la caméra à 3,6 km après son étalonnage, et c'est
  surtout une erreur de distance. Pistes : viser le point de fumée le plus bas dans la tuile (carte des scores ou
  différence d'images), ou trianguler avec une deuxième caméra (phase 2).

Prédictions I4 de référence (2026-12-10) :

| Fichier | `model_version` | SHA-256 |
|---|---|---|
| baseline_predictions_val.csv | baseline-resnet34@0.1 | d4329a7b45d60d3cd6f89734f92c463f33f8d70c907a2dbfb63ee8d4bc29eee6 |
| baseline_predictions_test.csv | baseline-resnet34@0.1 | ba1b1981bfd2bb0ff0fcebe58e998ce3cf31ebef1b02ed9ee757fd0983f60f4e |
| m3_t5_predictions_val.csv | m3-lstm-transformer-t5@0.1 | 6371034e091c4453ecdcd771c2e69cfbd724d01a6207f6b5919a33dd79fdf3d1 |
| m3_t5_predictions_test.csv | m3-lstm-transformer-t5@0.1 | 98532003b310e3434de0c8405d8b3778148c9e49e9ad4545997cea60341d43c7 |

## 10. Fumée visible avant l'heure d'ignition FIgLib

En validant à la main la galerie des fausses alarmes de M2, le membre 2 a trouvé 12 groupes de détections qui
sont de la vraie fumée, visible avant l'heure d'ignition de FIgLib, dans 7 séquences : une en test
(`20240907_ChurchFire_ws-w`, fumée 24 à 32 min avant) et six en validation (`20210107_Miguelfire_om-w` et
`20230406-FireInMexico-om-s`, 2 min avant ; `20240718_EggStructureFire_bm-s`, 24 min ; `20240728_Border65Fire_om-e`,
30 min ; `20240728_Border65Fire_pi-s` et `20260519_TusilFire_mlo-s`, 40 min, dès la première image). Toute alerte
dans ces minutes compte comme une fausse alarme, pour tous les modèles. Limite de cette validation : une seule
annotatrice, qui voyait la proposition de l'IA.

Nous avons refait l'évaluation (règle 2 sur 3, seuil choisi à nouveau sur la validation) de deux façons :
**séquences retirées**, et **ignition avancée** à la première fumée vue par le membre 2 (les images de cet
intervalle deviennent positives).

| Modèle | Variante | Seuil choisi | Fausses alarmes val (nombre, par jour) | Fausses alarmes test (nombre, par jour) | Détectées test | F1 test |
|---|---|---|---|---|---|---|
| référence | étiquettes FIgLib | 0,70 | 16 ; 8,0 | 14 ; 7,8 | 90,5 % | 0,893 |
| référence | 7 séquences retirées | 0,70 | 9 ; 4,9 | 12 ; 6,8 | 90,4 % | 0,898 |
| référence | ignition avancée | 0,70 | 10 ; 5,2 | 12 ; 6,7 | 90,5 % | 0,899 |
| M3 | étiquettes FIgLib | 0,95 | 15 ; 7,5 | 15 ; 8,3 | 90,5 % | 0,876 |
| M3 | 7 séquences retirées | 0,95 | 10 ; 5,4 | 14 ; 7,9 | 90,4 % | 0,880 |
| M3 | ignition avancée | 0,95 | 10 ; 5,2 | 14 ; 7,9 | 90,5 % | 0,882 |

**Lecture.**

- **Un tiers à presque la moitié des fausses alarmes de validation sont de la vraie fumée précoce** (de 16 à 9 ou
  10 pour le modèle de référence, de 15 à 10 pour M3) : les taux de fausses alarmes de ce chapitre sont donc
  pessimistes.
- **Les seuils choisis ne changent pas** (0,70 et 0,95) : les conclusions des sections 2 à 6 tiennent, et le
  classement des modèles aussi (le modèle de référence reste légèrement devant M3).
- Sur le test, une seule séquence est concernée : 1 à 2 fausses alarmes de moins, environ 1 par jour-caméra,
  et la détection ne change pas.
- Les budgets de fausses alarmes du lot 1.7 ont été fixés sur une validation qui comptait ces alarmes : ils sont
  un peu trop stricts.

## 11. Feux ratés et délai de détection (cahier des charges, § 11.1)

**Feux ratés.** Avec leur seuil choisi sur la validation (règle 2 sur 3), le modèle de référence et M3 ratent
les **mêmes 7 feux** sur les 74 du test. Pour chacun, `python -m emberwatch.temporal_detection.missed_fires`
produit une planche : 5 images (juste avant l'ignition, puis +5, +10, +20 et +30 min), les 3 tuiles que
l'encodeur score le plus haut, et la différence entre l'image à +20 min et celle d'avant l'ignition, où une
fumée nouvelle ressort en clair. FIgLib ne donne pas la distance des feux : elle est estimée à l'œil sur les
images.

![Les 7 feux ratés du test, 30 min après l'ignition](figures/m3_feux_rates.jpg)

*Data courtesy of HPWREN, University of California San Diego (https://www.hpwren.ucsd.edu/). FIgLib : Dewangan et
al. (2022).*

| Feu | Ce que montrent les images | Score max après ignition (référence / M3) | Où regarde l'encodeur | Cause |
|---|---|---|---|---|
| Cranston `sp-e` (2018) | mince panache gris sur la crête la plus lointaine, à côté de petits cumulus, dans une forte brume ; quelques pixels de large | 0,42 / 0,64 | pylônes et chemin au premier plan | **très lointain, petit, peu contrasté** |
| `bh-n` (2018) | panache blanc qui monte au-dessus d'un brouillard marin, sur un ciel voilé, visible dès +5 min | 0,61 / 0,97 (2 images) | colline à gauche, jamais le panache | **fumée blanche sur fond blanc** (nuages, brouillard) |
| brûlage dirigé `bi-s` (2023) | brume de vallée et nuages bas qui bougent ; petit filet blanc à l'horizon à +20 et +30 min | 0,40 / 0,87 | crêtes et brume | **fumée blanche dans la brume** ; la brume fait monter les scores avant l'ignition (0,93 / 0,998) |
| brûlage dirigé `mg-s` (2023) | horizon noyé dans une bande blanche surexposée ; aucune fumée visible sur les panneaux | 0,54 / 0,76 | horizon surexposé (0,26 avant l'ignition) | **fumée lointaine noyée dans la brume claire** ; scores plus hauts avant l'ignition (0,73 / 0,83) |
| `rm-e` (2020) | grande vallée dans la brume ; aucune fumée visible sur les panneaux, même agrandis | 0,58 / 0,83 | ciel et crêtes (≤ 0,17) | **fumée invisible à cette résolution** (très lointaine ou derrière le relief) |
| `bl-e` (2018) | caméra tournée vers la station : antennes, dôme blanc sur un tiers de l'image, bâtiments ; le paysage n'est qu'une bande de colline | 0,22 / 0,12 | antennes (≤ 0,20) | **vue masquée** : fumée hors du champ ou invisible |
| PalaFire `rm-s` (2025) | **de nuit** : lumières de la ville, le feu n'est qu'une lueur orange ; séquence sans image avant l'ignition | 0,72 (2 images isolées) / 0,85 | la lueur du feu à +30 min (0,49) | **hors domaine** : modèles entraînés sur des images de jour |

Lecture :

- **Aucun feu n'est raté alors que sa fumée est bien visible et contrastée.** Les causes sont celles que le
  cahier des charges prévoit comme risque (« fumée petite et lointaine ») et trois autres : fumée blanche sur un
  fond blanc (nuages, brouillard, brume), vue masquée, nuit.
- **L'encodeur ne regarde presque jamais l'endroit de la fumée** : ses meilleures tuiles sont sur le premier plan,
  les antennes ou un horizon clair. Le problème n'est pas la règle d'alerte, c'est que la fumée n'atteint pas les
  embeddings. Seul PalaFire montre une tuile sur le feu, à +30 min.
- Pour les deux brûlages, les scores sont **plus hauts avant l'ignition qu'après**, à cause de la brume et des
  nuages bas. Comme pour les 7 séquences de la section 10, une partie de ces « fausses alarmes » pourrait aussi
  être de la fumée avant l'heure FIgLib ; les images ne permettent pas de trancher.
- Les images de PalaFire ont une luminosité moyenne d'environ 17 sur 255 (mesurée sur les planches réduites) :
  le contrôle des images du worker (section 7, seuil 25) les classe « nuit » et suspend la détection en le
  signalant, ce qui est le comportement voulu hors domaine.
- Pistes : tuiles plus fines ou résolution plus haute vers l'horizon (fumées lointaines), exemples difficiles
  de nuages, brouillard et brume à l'entraînement, un modèle de nuit séparé ; et ne pas installer de caméra dont
  la vue est masquée.

**Délai de détection : critère non atteint.** Le cahier vise un délai moyen d'au plus 5 min (3 min en objectif
avancé). Sur les 67 feux détectés du test, le délai moyen est de **8,1 min** pour les deux modèles : le critère
n'est pas atteint. La moyenne est tirée par une longue traîne :

| Modèle de référence, test | Feux détectés |
|---|---|
| en 3 min au plus | 24 sur 67 (36 %) |
| en 5 min au plus | 34 sur 67 (51 %) |
| après plus de 10 min | 21 sur 67 (31 %), jusqu'à 40 min |

La **médiane est de 5,0 min** (quartiles 3 et 13 min) : la moitié des feux détectés le sont dans le délai visé.
Les détections tardives viennent des mêmes cas que les feux ratés, des fumées petites, lointaines ou claires qui
ne deviennent visibles pour l'encodeur qu'en grossissant. La règle 2 sur 3 ajoute au moins une minute. Les
fausses alarmes avant l'heure FIgLib (section 10) ne changent pas ce délai, puisqu'il est compté depuis
l'ignition et que la règle repart à l'ignition (section 1).

## Références

- Dewangan, A. et al. (2022). FIgLib & SmokeyNet: Dataset and Deep Learning Model for Real-Time Wildland Fire
  Smoke Detection. *Remote Sensing*, 14(4), 1007. <https://doi.org/10.3390/rs14041007>
- He, K. et al. (2016). Deep Residual Learning for Image Recognition. *CVPR*.
- Platt, J. (1999). Probabilistic outputs for support vector machines and comparisons to regularized likelihood
  methods. *Advances in Large Margin Classifiers*.
- ONNX Runtime, quantification : <https://onnxruntime.ai/docs/performance/model-optimizations/quantization.html>
