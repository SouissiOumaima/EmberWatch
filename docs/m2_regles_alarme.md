# M2 : règles d'alarme après YOLO, sans réentraînement (protocole)

Protocole écrit et commité **avant tout calcul** sur cette question (22 décembre 2026, branche
`feature/m2-regles-alarme`). Les résultats sont ajoutés plus bas, sans modifier le protocole.

## 1. Objectif

Réduire les fausses alarmes de M2 d'au moins 30 % sur FIgLib test, à rappel égal, par des règles
appliquées après YOLO + SAHI, **sans réentraîner le modèle**. Le réentraînement sur négatifs
difficiles (lot 2.8) n'a pas atteint cet objectif : +2,3 % de fausses alarmes
[docs/rapport_m2_brouillon.md, section 3.5].

## 2. Baseline (inchangée)

Règle « 2 sur 5 », seuil 0,1534, choisie sur la validation [data/processed/frame_detection/persistence_selection.json].
Sur FIgLib test (74 séquences) [data/processed/frame_detection/figlib_persistence_report.md] :

| Fausses alarmes / caméra-jour | Rappel image | Précision image | Séquences détectées | Délai médian |
|---|---|---|---|---|
| 23,9 (23,865) | 0,761 | 0,751 | 97,3 % (72 sur 74) | 4,0 min |

**Cible** : 16,7 fausses alarmes par caméra-jour ou moins sur le test (23,865 × 0,7 = 16,7), avec
un rappel image et un nombre de séquences détectées **pas plus bas** que ceux de la baseline.

## 3. Données

- Détections YOLO + SAHI **déjà en cache**, poids `yolov8s_smoke-2` (SHA-256 `353ad53d…4fb0`),
  confiance ≥ 0,05, une ligne par image avec toutes ses boîtes :
  `data/interim/frame_detection/figlib_detections_val.csv` et `…_test.csv`. Aucune nouvelle
  inférence.
- Le choix se fait **sur la validation seulement** (74 séquences).
- Le fichier I4 officiel (`frame_predictions.csv`) et la démo ne changent pas.

## 4. Règles testées

Une règle ne lit que les boîtes (position, confiance) et l'heure des images **jusqu'à l'image
courante**. Elle ne lit jamais l'heure d'ignition, l'offset, l'étiquette ni une image future (un
test le vérifie en brouillant ces colonnes).

a. **Hystérésis** : un seuil `τ_on` pour déclencher (k images touchées parmi les n dernières),
   un seuil plus bas `τ_off` pour maintenir. L'alarme reste levée tant qu'une des n dernières
   images a une boîte ≥ `τ_off` ; elle se réarme après n images sans boîte ≥ `τ_off`. Avec
   `τ_off = τ_on`, c'est exactement la règle partagée `KOfNAlertRule`.

b. **Persistance k sur n**.

c. **Cohérence spatiale** : les k images comptées doivent avoir des boîtes qui se recouvrent.
   Pour chaque boîte ≥ seuil de la fenêtre des n dernières images, on compte les images de la
   fenêtre qui ont une boîte ≥ seuil qui la recouvre ; le compte de la fenêtre est le maximum.
   Deux boîtes se recouvrent quand leur intersection fait au moins 10 % de l'aire de la plus
   petite.

d. **Suppression des détections fixes** : une boîte est ignorée si, dans la mémoire de la caméra
   prise **entre 30 et 10 minutes avant l'image courante** (« bien avant »), au moins une part
   `p` des images avait une boîte (toute confiance du cache) qui recouvre au moins 50 % de la
   plus petite des deux. Il faut au moins 10 images dans cette mémoire, sinon rien n'est
   supprimé. La mémoire suit les images de la caméra, sans rien savoir de l'ignition.

Grille (216 règles) :

| Paramètre | Valeurs |
|---|---|
| `τ_on` | 0,1534 ; 0,20 ; 0,25 ; 0,30 |
| `τ_off` | `τ_on` (sans hystérésis) ; 0,10 ; 0,05 (seulement si < `τ_on`) |
| (k, n) | (2, 5) ; (3, 5) ; (2, 3) |
| Cohérence spatiale | non ; oui |
| Détections fixes | non ; `p` = 0,3 ; `p` = 0,6 |

La baseline est la règle `τ_on = τ_off = 0,1534`, (2, 5), sans cohérence ni suppression.

## 5. Métriques (protocole du rapport, inchangé)

- **Image par image** : décision « au moins k des n dernières images touchées », calculée sur
  toute la séquence ; avec hystérésis, une image déjà en alarme reste en alarme tant que k des n
  dernières images ont une boîte ≥ `τ_off`. Étiquette 1 à partir de l'ignition (offset ≥ 0).
  Rappel, précision.
- **Séquences** (protocole de M3, comme `sequence_metrics`) : la règle d'alarme tourne à part
  avant l'ignition et à partir de l'ignition, avec un état d'alarme remis à zéro à l'ignition.
  Une alarme avant l'ignition est une fausse alarme ; fausses alarmes par caméra-jour = alarmes
  / temps de caméra observé avant l'ignition ; une séquence est détectée si une alarme part à
  partir de l'ignition ; délai = offset de cette alarme (médiane, en minutes). Cette coupure à
  l'ignition est celle de l'évaluation, pour la baseline comme pour les règles ; la mémoire des
  détections fixes (règle d) n'est pas remise à zéro, car elle ne dépend que des images passées.
- **Intervalles** : bootstrap par séquence (2 000 tirages avec remise des séquences, graine 0),
  intervalle de 95 % par percentiles, pour chaque métrique et pour la variation relative des
  fausses alarmes (mêmes tirages pour avant et après).

## 6. Critère de choix (sur la validation)

1. Garder les règles dont le rappel image **et** le nombre de séquences détectées sur la
   validation sont au moins ceux de la baseline sur la validation.
2. Parmi elles, prendre celle qui a le moins de fausses alarmes par caméra-jour sur la
   validation. Égalités : le rappel image le plus haut, puis le délai médian le plus court, puis
   la règle la plus simple (le moins de composants actifs parmi a, c, d).
3. Si aucune règle ne fait moins de fausses alarmes que la baseline sur la validation, la
   baseline est gardée et l'objectif n'est pas atteint.

La règle choisie est figée dans `configs/frame_detection/alarm_rules.yaml` et commitée **avant**
le test. Le test est lancé **une seule fois**, pour la baseline et la règle figée ensemble, et
plus rien ne change après, quel que soit le résultat.

## 7. Limites connues d'avance

- Le test FIgLib a déjà servi à évaluer la baseline et le modèle réentraîné : il n'est pas
  vierge pour cette question, même si rien n'y est choisi.
- 216 règles comparées sur 74 séquences de validation : le choix peut sur-apprendre la
  validation ; c'est pourquoi la grille est petite et figée ici.
- Le test ne compte qu'environ 1,8 jour-caméra avant l'ignition
  [docs/rapport/m3_detection_temporelle.md, section 5] : quelques alarmes de plus ou de moins
  changent fortement le taux.
- Ce résultat n'est pas comparable au −28,6 % du membre 1 (autre modèle, autre point de
  fonctionnement, compte en alarmes).

## 8. Résultat sur la validation (avant le test)

Grille de 216 règles sur FIgLib val (74 séquences, 2,0 jours-caméra avant l'ignition)
[data/processed/frame_detection/alarm_rules_val_grid.csv]. Baseline sur la validation :
22,9 fausses alarmes par caméra-jour (46 alarmes), rappel image 0,706, 66 séquences détectées,
délai médian 3,0 min.

- Seules 5 règles gardent le rappel image et les 66 séquences détectées. Toutes sont des
  variantes de la baseline (`τ_on` = 0,1534, 2 sur 5), avec hystérésis et/ou cohérence spatiale.
- La meilleure, choisie par le critère de la section 6 : **hystérésis 0,1534 / 0,05, 2 sur 5,
  cohérence spatiale, sans suppression des détections fixes**. Sur la validation : 19,9 fausses
  alarmes par caméra-jour (40 alarmes, −13 %), rappel 0,762, précision 0,662, 66 séquences,
  délai médian 3,0 min.
- La cible de −30 % sur la validation (16,0 ou moins, calculé) est atteinte par 149 règles, mais
  toutes perdent au moins une séquence détectée (65 au plus) : aucune ne respecte la contrainte.
- Monter `τ_on` seul (2 sur 5, sans autre règle) : 18,4 / 14,0 / 11,0 fausses alarmes pour
  0,20 / 0,25 / 0,30, mais 65 / 63 / 61 séquences et un rappel de 0,661 / 0,621 / 0,594.
- La suppression des détections fixes fait chuter le rappel image (0,382 avec `p` = 0,3 ;
  0,478 avec `p` = 0,6, contre 0,706) : au bout de 10 minutes, la fumée d'un vrai feu reste au
  même endroit et devient elle-même une « détection fixe ». Telle que définie, la règle d ne
  convient pas.

Règle figée, avec ses chiffres de validation : `configs/frame_detection/alarm_rules.yaml`.
Le test n'avait pas encore été lancé au moment du commit de cette section (503203a).

## 9. Résultat sur le test (lancé une seule fois)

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

**Refaire le test (pour vérifier).** Le script refuse de relancer le test tant que
`data/processed/frame_detection/alarm_rules_test.json` existe (hors Git). Pour le reproduire,
déplacer ou supprimer ce fichier, puis lancer
`python scripts/frame_detection/alarm_rules_figlib.py test` : la règle lue est celle figée dans
`configs/frame_detection/alarm_rules.yaml`, rien n'est choisi à nouveau.
