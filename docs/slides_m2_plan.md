# Plan des slides de soutenance (membre 2)

10 slides. Pour chacune : le titre, le message clé (une phrase à dire), ce qu'on montre, et la
source des chiffres. Les figures marquées « à produire » viennent de la tâche 12 (courbes) ou
des captures d'écran (`data/interim/screenshots/`, hors Git).

| # | Titre | Message clé | À montrer | Source |
|---|---|---|---|---|
| 1 | Mon rôle dans EmberWatch | Je fournis le détecteur image par image (référence de M3), l'analyse des fausses alarmes, l'API d'alertes et le tableau de bord. | Schéma texte du pipeline : caméra → YOLO + SAHI → persistance → alerte → API → tableau de bord → opérateur, avec les interfaces I1 à I6 | `contracts/README.md`, `docs/etat_equipe.md` |
| 2 | Données : D-Fire « fumée » et ses pièges | 45,8 % des images de test de D-Fire ont un quasi-doublon dans l'entraînement : le score de test est optimiste, donc on le mesure aussi sans elles. | 21 527 images (14 122 / 3 099 / 4 306), 220 boîtes ramenées dans l'image, 1 973 quasi-doublons (pHash, distance ≤ 4) | `data/processed/smoke_boxes/report.json`, `docs/model_cards/m2_frame_detector.md` |
| 3 | Le détecteur M2 | YOLOv8s entraîné 61 époques (arrêt sur erreur mémoire à 69) ; mAP@0,5 de 0,837 sur le test complet et de 0,823 sans quasi-doublon. | Tableau D-Fire (mAP@0,5, mAP@0,5:0,95, précision, rappel) pour les deux ensembles de test | `data/processed/smoke_boxes/eval_dfire_report.json`, `runs/frame_detection/yolov8s_smoke-2/results.csv` |
| 4 | Petites fumées lointaines : SAHI | Sur une image FIgLib de 1 856 × 1 040, on découpe en tuiles de 640 px : de 0,25 à 0,33 s par image sur GPU, pour une image par minute en entrée. | Une image FIgLib avec la grille de tuiles et une détection ; débit GPU / CPU | `docs/model_cards/m2_frame_detector.md` (mesure de `time_sahi_figlib.py`) |
| 5 | La persistance « 2 sur 5 » | Exiger 2 détections parmi les 5 dernières images fait passer les fausses alarmes de 85,5 à 23,9 par caméra-jour (−72 %), pour une séquence détectée de moins sur 74. | Tableau FIgLib test : image seule vs 2 sur 5 (précision, rappel, AP, fausses alarmes / caméra-jour, séquences détectées, délai médian) | `data/processed/frame_detection/figlib_persistence_report.json` |
| 6 | Honnêteté méthodologique | Le seuil est choisi sur val, mais l'exclusion de k = 1 a été décidée après avoir vu le test ; les étiquettes FIgLib sous-estiment le rappel ; la position n'est pas suivie entre images. | Les deux sélections côte à côte (1 sur 5 écartée, 2 sur 5 retenue), avec leurs chiffres | `data/processed/frame_detection/figlib_persistence_report.json`, `docs/model_cards/m2_frame_detector.md` |
| 7 | Généralisation à de nouvelles caméras | Sur les 32 séquences de caméras jamais vues, la règle 2 sur 5 obtient un F1 de 0,814 et 16,7 fausses alarmes par caméra-jour : pas de chute, sur un petit échantillon. | Tableau « tout le test » vs « caméras non vues » | `data/processed/frame_detection/figlib_persistence_report.json` |
| 8 | M4 : comprendre les fausses alarmes | 271 groupes de faux positifs (2 181 boîtes) ; taxonomie de 9 catégories ; validation humaine sur 57 groupes avant toute statistique. | Galerie (quelques crops), courbe des fausses alarmes en fonction du délai (`docs/figures/m2_fa_vs_delay_test.png`), taux d'accord **[À COMPLÉTER après la validation]** | `data/interim/frame_detection/gallery/`, `docs/model_cards/m4_false_alarms.md`, tâche 12 |
| 9 | Négatifs difficiles et objectif −30 % | Le minage sur train est fait sans fuite (val choisit le seuil, test évalue) ; la revue humaine des tuiles précède le réentraînement. Objectif : 16,7 fausses alarmes par caméra-jour ou moins, à rappel égal. | 348 tuiles minées (147 groupes, 67 caméras) sur 114 séquences train, page de revue ; résultat du réentraînement **[À COMPLÉTER : fait ou présenté comme limite]** | `docs/model_cards/m4_false_alarms.md`, `data/interim/frame_detection/hard_negatives/revue_tuiles.csv` |
| 10 | La plateforme de l'opérateur | L'alerte arrive en direct avec ses preuves et l'incertitude de position, le rejet exige un motif M4, et la connexion se rétablit seule ; le tout est testé dans un vrai navigateur. | Captures `09` (alerte de la démo reçue en direct), `04` (motif de rejet), `06` puis `07` (reconnexion) ; démo en direct possible (`docs/demo.md`) ; 5 tests Playwright, 20 tests Vitest | `frontend/e2e/`, `docs/demo.md`, `data/interim/screenshots/` |

## Slide de secours

| # | Titre | Message clé | À montrer | Source |
|---|---|---|---|---|
| S1 (secours) | M2 face aux modèles du membre 1 (même protocole) | Avec le protocole exact du membre 1 (2 sur 3 relancée à l'ignition, seuil choisi sur val), sa référence ResNet-34 a le meilleur F1 de séquence (0,893), M3 0,876, M2 0,846 ; fausses alarmes comparables (7,8 à 8,3 par caméra-jour), M2 alerte environ 1,4 min plus tard. Script validé : il retrouve ses seuils et ses chiffres. | Tableau des 4 détecteurs (seuil, séquences détectées, F1, fausses alarmes / caméra-jour, temps moyen, AUC image) | `data/processed/frame_detection/m4_protocol_comparison.json` |

## Conseils de présentation

- Slides 5 et 6 ensemble : montrer le gain, puis dire tout de suite ce qui le limite.
- Ne jamais présenter le 0,837 de D-Fire comme une mesure sur de nouvelles caméras (slide 3) :
  ce sont les mêmes caméras, avec des quasi-doublons.
- Sortir la slide S1 si le jury demande comment M2 se place face à M3 : dire d'abord que le
  protocole est celui du membre 1 et que le script retrouve ses chiffres, puis que M2 est
  derrière, de quelques séquences sur 74.
- Garder une slide de secours avec le tableau de la galerie et les questions ouvertes à l'équipe
  (`docs/messages_equipe.md`).
