# Journal de nuit (travail autonome, nuit du 9 au 10 décembre)

Ce journal est mis à jour après chaque tâche. Pour chacune : son état, les commits, les décisions
prises et leur raison, et la prochaine étape. Branche de travail :
`feature/frame-detection-persistence`.

## À envoyer à Hadil

Scores image seule de M2 (YOLO + SAHI, **sans persistance**), au format I4, `model_version`
`yolo-smoke-sahi-frame@0.1`. Produits par
`python scripts/frame_detection/export_frame_i4.py` à partir des caches de détection de val et de
test (mêmes poids, même réglage SAHI que `frame_predictions.csv`).

| Fichier | Lignes | Séquences | SHA-256 |
|---|---|---|---|
| `data/processed/frame_detection/frame_predictions_frame_val.csv` | 5 786 | 74 | `3c975a6b8aa24ce2b876ecdc79f8eaee85113ddb625be46f02050fe2f1220df5` |
| `data/processed/frame_detection/frame_predictions_frame_test.csv` | 5 611 | 74 | `0776951f2408183027c4f34ff1a9a5f37123bc9a98cbb624e5372e4f28c34fe6` |

Le fichier précédent, `frame_predictions.csv` (`yolo-smoke-sahi-k2of5@0.1`), contient déjà la
persistance 2 sur 5 : il ne faut pas lui appliquer la règle d'alerte de M3 (double persistance).

### Résultats de M2 avec ton protocole (FIgLib test, 74 séquences) — mis à jour le 10 décembre

Calculés avec ton `evaluate.py` (branche `feature/temporal-detection-m3`, lu par `git show` et
exécuté sans modification) : règle 2 sur 3 (`KOfNAlertRule`) relancée à l'ignition ; seuil choisi
sur val sur ta grille (0,05 à 0,95 par 0,05, puis 0,97, 0,98, 0,99), F1 séquence maximal, le
plus haut en cas d'égalité ; fausses alertes par caméra-jour = alertes avant l'ignition / durée
observée avant l'ignition. Les 4 modèles sont évalués de la même façon, sur les mêmes 5 611
images de test (5 786 en val).

**Vérification :** le script retrouve exactement tes seuils (0,70 pour la baseline, 0,95 pour M3)
et tous tes chiffres « tuned » de test de `m3_t5_metrics.json` (métriques de séquence et AUC
image). Tes 4 fichiers ont bien les SHA-256 que tu as données, et couvrent toutes les images.

Commande : `python scripts/frame_detection/m4_protocol_compare.py --hadil-dir ../data/interim/hadil_m3 --check-metrics ../data/interim/hadil_m3/m3_t5_metrics.json`,
résultats dans `data/processed/frame_detection/m4_protocol_comparison.{json,md}`.

| Modèle | Seuil (val) | Séquences détectées | Précision séq. | Rappel séq. | F1 séq. | Séquences avec FA | FA / caméra-jour | TTD moyen | TTD médian | AUC image |
|---|---|---|---|---|---|---|---|---|---|---|
| Ta baseline ResNet-34 | 0,70 | 67 / 74 | 0,882 | 0,905 | 0,893 | 9 | 7,8 | 8,12 min | 5,00 min | 0,858 |
| Ton M3 | 0,95 | 67 / 74 | 0,848 | 0,905 | 0,876 | 12 | 8,3 | 8,14 min | 5,00 min | 0,874 |
| **M2 image seule** (`yolo-smoke-sahi-frame@0.1`) | 0,40 | 63 / 74 | 0,840 | 0,851 | 0,846 | 12 | 7,8 | 9,54 min | 6,00 min | 0,800 |
| M2 2 sur 5 (double persistance, indicatif) | 0,40 | 63 / 74 | 0,840 | 0,851 | 0,846 | 12 | 8,3 | 9,48 min | 6,57 min | 0,815 |

La ligne à comparer avec tes modèles est « M2 image seule ». Le tableau précédent de cette
section (seuil 0,413, cherché parmi les scores observés et non sur ta grille, F1 0,851, 7,2 FA
par caméra-jour) est remplacé par celui-ci.

### Route `POST /alerts` (branche `feature/m4-taxonomy`)

- Branche poussée, **sans PR** (attend l'accord d'Oumaima) : `feature/m4-taxonomy`, commit de la
  route `ecf26e9`, dernier commit `cb8764b`. Description de la future PR : `docs/pr_taxonomy.md`.
- Comportement : `201` à la création (diffusion sur `/ws/alerts`), `200` + alerte existante pour
  le même `alert_id` et le même contenu (pas de doublon, pas de nouvelle diffusion), `409` si le
  contenu diffère, `422` si le corps est invalide. Le `status` n'entre pas dans la comparaison
  (un nouvel essai après la décision de l'opérateur renvoie `200`) : point à valider avec lui.
- Testé en mémoire. Les tests PostGIS existent mais n'ont pas tourné (Docker en panne, voir E).
- Exemple (réponses réelles capturées sur le backend en mémoire : 201, puis 200 pour le même
  envoi, 409 avec `"confidence": 0.9`, 422 avec `"confidence": 1.7`) :

```bash
curl -X POST http://localhost:8000/alerts -H "Content-Type: application/json" --data @alert.json
```

```json
{
  "schema_version": "1.0",
  "alert_id": "3f6b2a1c-8d4e-4f7a-9b2c-1e5d6f7a8b9c",
  "camera_id": "syp-w-mobo-c",
  "sequence_id": "20180718_FIRE_syp-w-mobo-c",
  "t_first_detection": "2018-07-18T19:03:49Z",
  "confidence": 0.42,
  "box": [614.4, 806.2, 676.2, 936.2],
  "evidence_frames": ["20180718_FIRE_syp-w-mobo-c/1531940629_+00060.jpg"],
  "location": {"lat": 34.52707, "lon": -119.97887, "uncertainty_m": 10000, "method": "CAMERA_POSITION"},
  "status": "PENDING_CONFIRMATION",
  "models": {"M3": "st-smoke@1.2", "M5": "locate@0.1"}
}
```

### Relecture de ta PR #20 et corrections de la PR #17 (10 décembre)

- Brouillon de relecture de la PR #20 : `docs/review_pr20.md`. En résumé : ton worker respecte
  la spécification de `POST /alerts` (testé contre mon backend : 201, 200, 409, 422) ; deux
  points bloquants : la route n'est pas sur ta base (merger `feature/m4-taxonomy` d'abord), et
  un `TimeoutError` à la lecture n'est pas réessayé.
- Tes 5 remarques non bloquantes sur la PR #17 sont corrigées sur `fix/m2-review-nits`
  (poussée, sans PR, `ce27de0`). Comme la #17 n'est pas encore mergée, la branche part de
  `feature/frame-detection-data` et non de develop.

## Incident du début de nuit (résolu)

- Vers 05:30, le disque C: est tombé à 0 octet libre. Le garde-fou a arrêté le téléchargement
  des séquences train.
- Au même moment, la mémoire était saturée par un serveur `uvicorn` d'un autre projet,
  student-life-assistant (PID 37240). Je n'y ai pas touché.
- Un commit de `docs/api.md` avait été créé alors que pytest échouait. Je l'ai annulé avant le
  push. Désormais, chaque commit est conditionné au code de sortie de pytest (`&&`).
- À la reprise, il y avait 5,2 Go libres et le PID 37240 ne tournait plus. Je n'ai rien
  supprimé.

## État par tâche

| Tâche | État | Commits | Détail |
|---|---|---|---|
| 0. Enquête équipe | Fait | 11a0759 | `docs/etat_equipe.md` |
| 1. Lot 2.8 (téléchargement + minage) | Fait (partie machine) | fef79f8 | 120 séquences train ; 114 ont des images à plus de 10 min avant l'ignition (3 357 images, 102 caméras) ; 1 064 de ces images (70 séquences) ont une boîte au seuil retenu. 348 tuiles, 147 groupes, 67 caméras. Page de revue : `data/interim/frame_detection/hard_negatives/revue.html`. L'inférence s'était arrêtée sans message à 06:25 ; relancée à 09:30, finie (reprise du cache). |
| 2. docs/api.md | Fait | c3fc1b4 | Exemples capturés sur le backend en mémoire. Complété par 61c9698 (/cameras, rasters, `publish_alert`). |
| 3. Test Playwright | Fait | 87a01c5, 2facd04 | 4 tests verts. 7 captures dans `data/interim/screenshots/`. 2 bugs corrigés : cadrage de la carte, et erreur restée affichée et liste non rechargée après une reconnexion. |
| 4. Route /cameras | Fait | 4b3f82b | Lit le fichier I5 d'Oumaima. Codes 404 et 503. Le frontend l'utilise hors mode mock. |
| 5. Routeur raster des prévisions | Fait (format supposé) | 3d10bd5 | `/forecasts/{id}/raster`, `/grid` et `/raster.png`. Hypothèse « 1 bande float, EPSG:4326 », à confirmer par Oumaima. |
| 6 / E. Test PostGIS | Abandonné en local, confié au membre 1 (décision de Wiem) | | 10:12 et 10:55 : `docker info` et `docker version` répondent « 500 Internal Server Error » (moteur Docker Desktop en échec, alors que Docker Desktop et la distribution WSL `docker-desktop` tournent). En plus, le port 5432 est déjà pris par un service Windows PostgreSQL 17 (`postgresql-x64-17`) qui refuse l'utilisateur `emberwatch` : avec `ports: "5432:5432"` dans `docker-compose.yml`, le service `db` ne pourrait pas démarrer même avec un Docker réparé. Je n'ai touché ni à Docker, ni à ce service, ni au compose (fichier de Hadil). Tests PostGIS prêts sur `feature/m4-taxonomy` (`tests/test_alerts_create_postgres.py`), ignorés tant que la base ne répond pas. |
| 7. false_alarms.py | Fait | 159eae9 | L'enum est la source unique de la taxonomie ; un test la compare au frontend. |
| 8. Rapport | Fait (brouillon) | cf89c87 | `docs/rapport_m2_brouillon.md`. [À COMPLÉTER] : galerie, lot 2.8, captures choisies. |
| 9. Plan des slides | Fait | b4a7384 | `docs/slides_m2_plan.md`, 10 slides. |
| 10a. Création d'alertes par le worker | Fait | 6a85428, ecf26e9 | `publish_alert` (appel direct) et test simulant le worker ; puis `POST /alerts` sur `feature/m4-taxonomy` (spécification validée avec Hadil : le worker tourne dans un processus séparé). |
| 10b. Affichage de locate() | Fait | 2facd04 | Test Playwright avec la sortie réelle du bouchon pour lo-s-mobo-c : ± 20 km, position grossière. |
| 10c. Comparaison M2 / M3 | Fait (10 décembre) | ac6aecc | Fichiers de Hadil reçus ; comparaison des 4 détecteurs avec son protocole exact, voir « Fichiers de Hadil (10 décembre, après-midi) ». |
| 10d. Messages équipe | Fait | 61c9698 | `docs/messages_equipe.md`, 9 points avec message prêt à envoyer. |
| 11. Guide A à Z | Fait | 89031a5 | `docs/guide_wiem_A_a_Z.md`. |
| 12. Courbes d'analyse M4 | Fait | 309336c, 7f6530a | 5 figures dans `docs/figures/`, `scripts/frame_detection/analysis_figlib.py`, résultats dans `data/processed/frame_detection/figlib_analysis.md`. |
| 13. Points de fonctionnement | Fait | 81d67d8 | Rappel visé 0,70 / 0,75 / 0,80 choisi sur val, mesuré sur test ; 0,90 inatteignable sur val avec 2 sur 5. Tableau dans la fiche M4. |
| 14. Fiches dataset | Fait | 9ca1203 | `docs/dataset_cards/dfire_smoke.md`, `docs/dataset_cards/figlib_m2.md`. |
| 15. Démo | Fait | 2d4a718, de90204, 2bee4c1, c0fa192 | `scripts/frame_detection/demo_replay.py`, `docs/demo.md`. En direct (GPU) : alertes à 1,0 / 2,0 / 3,0 min après l'ignition sur les 3 séquences, 0,32 à 0,34 s par image GPU libre (re-mesuré le 10 décembre ; 0,76 à 0,78 s pendant l'entraînement). Test Playwright de bout en bout (alerte reçue par WebSocket) et 3 captures (08 à 10). Bug corrigé : la carte ne cadrait pas le cercle d'incertitude. |
| 16. Fine-tuning provisoire | Partiel (essai technique, 1 époque) | b87b2ee, d03da17 | Options `--optimizer/--lr0/--save-period` et jeu D-Fire train + 106 tuiles non revues (offset < -1800 s, 45 séquences). 1er essai : planté au démarrage (fichier de pagination insuffisant). 2e essai : époque 1 terminée en 31 min 49 s (1 779 itérations, 1,1 s par itération), mémoire GPU 1,85 Go (Ultralytics) et 2 275 Mio au maximum (nvidia-smi). Arrêté par le garde-fou disque à 10:42:21 (1 736 Mo puis 256 Mo libres en 30 s), avant la validation et la sauvegarde : pas de point de contrôle, sauvegarde non vérifiée, pas d'évaluation FIgLib. Le vrai fine-tuning se fera après ta revue des tuiles. |
| 17. README de mes modules | Fait | fc0328b | `docs/m2_modules.md`. |
| 18. Relecture finale | Fait | 052485b, fd07de9, 26080a1 | Incohérences listées dans « Relecture (tâche 18) » ; temps SAHI re-mesuré GPU libre. |
| A. Fichiers image seule pour Hadil | Fait | af64052 | Voir « À envoyer à Hadil ». |
| B. Protocole exact de Hadil | Fait | 233c49c | `scripts/frame_detection/m3_protocol_figlib.py` ; résultats dans « À envoyer à Hadil », la fiche M4 et la fiche M2. |
| C. Branche feature/m4-taxonomy | Fait (sans PR) | 87cb244, 2cb4276, ecf26e9, cb8764b | Taxonomie M4 dans `openapi.yaml`, `ReasonCode`, frontend ; `POST /alerts` ; `docs/pr_taxonomy.md`. Poussée, pas de PR. |

## Fichiers de Hadil (10 décembre, après-midi)

| Tâche | État | Commits | Détail |
|---|---|---|---|
| 1. Vérification des fichiers | Fait | | Dans `../data/interim/hadil_m3/` (dossier `project_vision_github/data/interim/hadil_m3/`, au-dessus du dépôt, hors Git ; lus sur place, non déplacés). Les 4 SHA-256 correspondent. 5 611 lignes en test et 5 786 en val pour chaque fichier, mêmes images (`sequence_id`, `offset_s`) que mes fichiers I4 : aucune image manquante. SHA-256 de `m3_t5_metrics.json` : `1eedb395a38146ed37c50eddb71d2cbe3dcee7cc5b78b48d0ff3a7147829cfc7`. |
| 2. Comparaison des 4 détecteurs | Fait | ac6aecc, (docs) | `scripts/frame_detection/m4_protocol_compare.py` + 3 tests. Retrouve exactement ses seuils (0,70, 0,95) et ses chiffres de test « tuned ». Les scores 2 sur 5 reconstruits depuis les scores image seule sont identiques à `frame_predictions.csv` (écart maximal 0). Tableau ajouté aux fiches M4 et M2, au rapport de métriques (`data/processed/frame_detection/figlib_persistence_report.md`, hors Git), au brouillon du rapport (3.3 ter), au guide et en slide de secours S1 (pour rester à 10 slides). |
| 3. Section « À envoyer à Hadil » | Fait | (docs) | Tableau des 4 modèles avec son protocole. |
| 4. Relecture de la PR #20 | Fait (brouillon) | (docs) | `docs/review_pr20.md`. PR lue sur `refs/pull/20/head` (`125f5fd`) dans le worktree `../EmberWatch-pr20`, rien modifié. Ses tests : 10 réussis, 1 ignoré (`timm` absent) ; suite complète 293 réussis. Son `AlertPublisher` testé contre mon `POST /alerts` (`feature/m4-taxonomy`) : 201, 200, 409, 422 comme convenu. 2 points bloquants : la route n'existe pas sur sa base (merger `feature/m4-taxonomy` d'abord), et un `TimeoutError` à la lecture n'est pas réessayé (vérifié avec un faux serveur lent). 6 remarques non bloquantes. |
| 5. Branche fix/m2-review-nits | Fait (poussée, sans PR) | f42499c, f4379d9, 5361be8, b3cbbca, d1f1ee0, ce27de0 | **La PR #17 n'est pas mergée** (develop au 14 novembre, `refs/pull/17/merge` existe encore) : branche créée depuis `origin/feature/frame-detection-data` (tête de #17, `08eafbb`), dans le worktree `../EmberWatch-nits`, au lieu de develop. Commentaires de Hadil non lisibles (dépôt privé, pas de `gh`) : corrections faites d'après ta description. (1) `eval_dfire.py --device cpu` : une seule passe CPU, étiquetée `cpu` (avant : mesurée deux fois, la première étiquetée `gpu`) ; `cuda:1` accepté. (2) `train_yolo.py` : minutes par époque réellement entraînée (`trainer.epoch + 1`), pas par `--epochs`. (3) `yolo_to_box` : coordonnées bornées à l'image, `ValueError` claire si la boîte est entièrement dehors. (4) `report.json` : les paires de quasi-doublons (112 592 sur D-Fire, 9,2 Mo sur 14 Mo) vont dans `near_duplicates.csv` ; `eval_dfire.py` lit le CSV et accepte encore les anciens `report.json`. (5) `random.seed` retiré de `prepare_dfire.py`. 327 tests réussis. Le fichier de test du point 2 a été renommé (`test_train_yolo_timing.py`) pour que la branche se merge sans conflit dans `feature/frame-detection-persistence` (vérifié par `git merge-tree`). |

- **Disque, 10 décembre vers 14:55 :** C: est tombé à 52 Mo libres pendant la relecture (la
  première exécution des tests de la PR #20 a eu 3 échecs et 11 erreurs ; les deux suivantes sont
  vertes, 293 réussis). Aucun gros fichier écrit dans la dernière heure et demie dans le profil,
  ProgramData ou Windows Update (hors VS Code, Chrome et Téléchargements) ; l'espace est remonté
  seul à 2,7 Go quelques minutes plus tard. Rien supprimé.

- **Nettoyage du 10 décembre (à ta demande) :** worktrees `../EmberWatch-pr20` et
  `../EmberWatch-nits` retirés par `git worktree remove` (branches gardées). Puis suppression des
  120 séquences train du minage (`data/interim/figlib_train_mining.txt`, 3,3 Go, 9 283 fichiers
  sans lien dur), après vérification : les 348 tuiles sont de vrais recadrages 640 × 640 dans
  `data/interim/frame_detection/hard_negatives/tiles/` (106 partagent un lien dur avec
  `data/processed/smoke_boxes_hn_provisoire/`, aucune avec FIgLib) et `revue.html` ne référence
  que `tiles/`. Restent 74 séquences val et 74 test. `index.csv` garde les lignes train (lu par
  aucun code). Espace libre : 4 099 Mo avant, 7 458 Mo après. Le cache
  `figlib_detections_train.csv` est gardé ; relancer le minage demanderait de retélécharger ces
  séquences.

## Décisions

- **Enquête :** uniquement `git log`, `git show`, `git diff` et `git grep` sur `origin/*`, sans
  aucun checkout.
- **Minage (lot 2.8) :**
  - On garde les images train à plus de 10 minutes avant l'ignition (`offset_s < -600`) et les
    boîtes au-dessus du seuil retenu sur val (τ = 0,1534, règle 2 sur 5).
  - Les boîtes sont regroupées par séquence comme dans la galerie. On prend au plus 3 images
    par groupe et 30 tuiles par séquence, en servant les groupes à tour de rôle.
  - Raison : train est le seul split qui ne sert ni au choix du seuil (val) ni à l'évaluation
    (test). Le tour de rôle évite qu'un seul nuage remplisse les 30 tuiles d'une séquence.
- **Tuiles de 640 px aux pixels inchangés :** ce sont des images d'entraînement, donc la boîte
  n'est dessinée que dans la page de revue, en surimpression.
- **Liste des 120 séquences train :** tirage à tour de rôle par caméra, graine 0. Le fichier est
  `data/interim/figlib_train_mining.txt`, hors Git.
- **/cameras dans le routeur des alertes :** la route est incluse depuis `backend/app/alerts/router.py`.
  Raison : ne pas modifier `backend/app/main.py`, qui est partagé.
- **Tests backend à la racine de `tests/` :** `tests/test_cameras_api.py`,
  `tests/test_forecast_rasters_api.py`, `tests/test_alert_publish.py` et la fixture
  `tests/fixtures/cameras_i5_sample.json`. Raison : `tests/forecasting/` et
  `tests/temporal_detection/` appartiennent à Oumaima et à Hadil.
- **GeoTIFF lu avec Pillow plutôt que rasterio :** pas de GDAL dans l'image du backend, et
  Pillow est ajouté à `requirements/backend.txt`. Seul EPSG:4326 est accepté ; les autres CRS
  sont refusés avec un code 422.
- **Playwright avec le Chrome installé (`channel: 'chrome'`) :** la version 1.65.2 demandait un
  Chromium qui n'était pas en cache, ce qui évite un téléchargement de plusieurs centaines de Mo.
- **Images de preuve du test :** de vraies images FIgLib (après l'ignition), servies par une route
  Playwright. Le code de l'application ne change pas.
- **Worker :** appel direct de `publish_alert` dans le processus de l'API. Une route
  `POST /alerts` demanderait de modifier `openapi.yaml` (accord des 3 membres) : c'est proposé
  dans `docs/messages_equipe.md`.
- **Protocole de Hadil (B) :** son `evaluate.py` n'est pas sur ma branche ; le script le lit par
  `git show origin/feature/temporal-detection-baseline:…` et l'exécute tel quel, sans copier son
  code. Son code fixe le seuil à 0,5 ; la consigne demandait un seuil choisi sur val : j'ai pris
  le maximum du F1 séquence sur val (égalité : seuil le plus haut) et je donne aussi 0,5.
- **feature/m4-taxonomy partie de feature/frame-detection-persistence :** c'est la seule branche
  qui contient `publish_alert`, `/cameras` et le backend récent. J'y ai mergé `fix/alerts-models`
  (ma branche), sans quoi `ALERTS_BACKEND=postgres` ne fonctionne pas. Travail fait dans un
  worktree (`../EmberWatch-m4`) pour ne pas toucher au dossier où tournaient les calculs ;
  `frontend/node_modules` y est une jonction vers celui du dépôt principal (aucun espace disque).
- **schema_version inchangé (« 1.0 ») :** d'après `contracts/README.md`, il change quand un format
  d'enregistrement change ; ni `alert.schema.json` ni les exemples ne contiennent `reason_code`,
  et le corps de `POST /alerts` est l'`Alert` existante. `info.version` de l'API passe à 1.1.
- **POST /alerts, comparaison « même contenu » sans `status` :** un nouvel essai du worker qui
  arrive après la décision de l'opérateur renvoie l'alerte décidée (`200`) au lieu d'un `409`.
  Cas non couvert par la spécification : à valider avec Hadil.
- **POST /alerts, champs obligatoires :** `alert_id`, `schema_version` et `status` sont exigés
  dans le corps (le modèle Python leur donne une valeur par défaut, ce qui aurait rendu les
  nouveaux essais méconnaissables sans `alert_id`).
- **Fine-tuning provisoire limité à 1 époque :** la vitesse réelle (1,1 s par itération, environ
  33 min par époque, contre 285 s estimées dans le plan) donnerait environ 11 h pour 20 époques,
  et les 20 points de contrôle (environ 0,9 Go) ne tiennent pas sur le disque (environ 700 Mo
  libres, qui baissent : Docker Desktop écrit dans son disque WSL `AppData\Local\Docker` pendant
  que son moteur échoue ; je n'ai pas touché à Docker). Une époque suffit à l'objectif de l'essai :
  vérifier que l'entraînement tient en mémoire, mesurer la durée et la mémoire, et vérifier la
  sauvegarde (ce dernier point n'a pas pu être vérifié : le garde-fou disque a arrêté
  l'entraînement avant la sauvegarde ; tu as validé l'arrêt après l'époque 1 le 10 décembre). Un script de surveillance arrête l'entraînement dès que `last.pt` existe, ou si le
  disque passe sous 400 Mo. Pas d'évaluation FIgLib de ce modèle : 2 à 3 h de GPU pour un modèle
  d'une époque non revu, sans valeur de résultat.
- **Pas de suréchantillonnage des 106 tuiles :** le plan prévoyait environ 1 500 tuiles ; la
  limite de 30 minutes en garde 106 (0,7 % du jeu d'entraînement). Je n'ai pas compensé par
  répétition, pour ne pas changer le protocole du plan sans ton accord.

## Relecture (tâche 18) : incohérences trouvées et corrigées

- **Nombre de tests :** le rapport et le guide citaient « 25 tests d'API, 111 de détection, 397 au
  total ». Recompte (`python -m pytest --collect-only -q tests`, 10 décembre, 10:22) : sur
  `feature/frame-detection-persistence`, 21 tests dans les 4 fichiers de l'API, 132 de détection,
  418 au total ; sur `feature/m4-taxonomy`, 55 dans les 7 fichiers de l'API, 450 au total. Je n'ai
  pas retrouvé quels fichiers donnaient 25 ; le rapport et le guide citent maintenant les fichiers
  comptés. Vitest : 20 (19 sur `feature/m4-taxonomy`) ; Playwright : 5 (dont la démo).
- **Temps SAHI par image :** la fiche M2 donne 0,25 à 0,33 s sur GPU (`time_sahi_figlib.py`), la
  démo a mesuré 0,76 à 0,78 s avec le même réglage (seuil 0,05, lecture de l'image comprise). Les
  deux mesures ont été prises dans des états différents de la machine. Re-mesuré GPU libre le
  10 décembre : `time_sahi_figlib.py` 0,251 et 0,287 s (2 × 50 images), démo en direct 0,315 à
  0,336 s avec les mêmes délais (1, 2, 3 min). La mesure à 0,76 s datait d'un moment où le GPU
  servait à l'entraînement provisoire. Corrigé dans demo.md, le rapport et le guide.
- **Courbe « à produire » dans le plan des slides (slide 8) :** elle existe depuis la tâche 12
  (`docs/figures/m2_fa_vs_delay_test.png`), corrigé.
- **Rapport, section 3.5 :** il disait encore que le téléchargement s'était arrêté après deux
  séquences et que le minage n'était pas lancé ; remplacé par les chiffres du minage.
- **Guide, lot 2.3 :** « pas de `POST /alerts` » et « `publish_alert` ne marche que dans le
  processus de l'API » ne sont plus vrais sur `feature/m4-taxonomy` ; mis à jour.
- **Vérifié sans écart :** tableau de persistance (image seule, 2 sur 5, 1 sur 5), caméras non vues
  (F1 0,814, AP 0,905, 16,7), −72 % de fausses alarmes, une séquence détectée de moins sur 74,
  D-Fire (0,837 / 0,823, 0,520 / 0,526, 4 306 et 2 333 images), époque 61 (mAP@0,5 de validation
  0,832, mAP@0,5:0,95 0,526), durée médiane d'une époque (257 s), SHA-256 du fichier I4.

## Lot 2.8, nuit du 10 au 11 décembre

**Tuiles filtrées par un agent IA, sans revue humaine.** Tout ce qui suit utilise ce tri, pas
la revue de Wiem.

### 1. Cause de la lenteur (31 min 49 s par époque contre ~4,8 min)

- **Mêmes réglages des deux côtés :** imgsz 640, pas de cache, `--workers 2`, même ordre de
  grandeur d'images (14 122 D-Fire + 106 tuiles). Seul le batch différait (8 contre 16). Le
  nombre d'images n'explique pas un facteur 6.
- **Cause trouvée : la mémoire engagée de Windows est à sa limite.** Mesure à 16:20 pendant
  l'entraînement : 37,2 Go engagés sur 38,5 Go possibles (RAM 31,7 Go + fichier d'échange
  ~7 Go, petit parce que le disque C: est presque plein) [`Win32_OperatingSystem`]. Chaque worker
  du DataLoader recharge les DLL CUDA de torch (plusieurs Go engagés chacun). Le système pagine
  ou refuse les allocations.
- **Preuves (benchmarks de 72 itérations, `bench_train.py`, logs dans `../_wiem_tools/`) :**
  - `--workers 2` : échec à chaque essai, `WinError 1455` (« fichier de pagination insuffisant »)
    au chargement de `cublas64_13.dll` ou `nvperf_host.dll`, ou OpenCV « Insufficient memory »
    [`bench_w2_False.log`, `bench_w2_b.log`, `bench_w2_True.log`] ;
  - mémoire épinglée : « CUDA error: resource already mapped » [`bench1.log`] ;
  - `--workers 0`, mémoire épinglée désactivée (`PIN_MEMORY=False`) : réussit, 0,344 s par
    itération de 8 images, soit 43 ms par image [`bench3.log`]. Une époque de 1 799 itérations
    prend donc environ 10 min.
- **Ce que j'ai corrigé :** `--workers 0` et `PIN_MEMORY=False` (variable d'environnement
  d'Ultralytics), sans toucher au code. **Écart avec la consigne (`--workers 2`)** : avec 2 workers,
  l'entraînement ne démarre même pas sur cette machine.
- **Ce que je n'ai pas pu corriger :** agrandir le fichier d'échange demande de la place sur C:
  et un réglage système ; arrêter la VM WSL de Docker (`wsl --shutdown`) m'a été refusé. Je n'y ai
  plus touché (consigne : ne plus toucher à Docker).

### 2. Tri des 348 tuiles par un agent IA

- Lecture visuelle des 348 tuiles sur des planches de 12 (boîte détectée en rouge). Règle
  conservatrice de Wiem : au moindre doute de fumée, retirer.
- **Résultat : 264 gardées, 84 retirées** [`data/interim/frame_detection/hard_negatives/tri_ia.csv`,
  une ligne par tuile avec la décision, une raison courte et `trie_par = agent IA, sans revue
  humaine`].
- Retirées : brume ou voile à l'horizon (fumée lointaine possible), petites cibles lointaines non
  identifiables, formes pâles ou colonnes ambiguës, couche de brume épaisse.
- Gardées : vignettage et bords d'objectif, salissures et gouttes, reflets de soleil, nuages
  nets et cumulus, averses (virga), traînées d'avion, bâtiments, pylônes, radômes, coupoles,
  rochers, végétation, lumières nocturnes, zones floutées.
- `revue_tuiles_ia.csv` est une copie de `revue_tuiles.csv` avec la colonne `decision` remplie.
  `revue_tuiles.csv` (pour la revue humaine) n'a pas été modifié.
- Jeu construit : `python scripts/frame_detection/build_hn_dataset.py --review
  data/interim/frame_detection/hard_negatives/revue_tuiles_ia.csv --out
  data/processed/smoke_boxes_hn_ia` → 14 122 images D-Fire train + 264 tuiles (54 séquences),
  tuiles prises avant l'ignition moins 10 min (`--max-offset -600`, défaut).

### 3. Fine-tuning

- Lancé à 16:16 :
  `PIN_MEMORY=False python scripts/frame_detection/train_yolo.py --model
  runs/frame_detection/yolov8s_smoke-2/weights/best.pt --data
  data/processed/smoke_boxes_hn_ia/dataset.yaml --epochs 20 --batch 8 --workers 0 --optimizer SGD
  --lr0 0.001 --save-period 1 --name yolov8s_smoke_hn_ia`.
- **20 époques :** ~10 min par époque mesurée (3,1 it/s au démarrage), soit ~3 h 30 avec la
  validation. Fin prévue vers 20 h, très avant 9 h, avec la place pour l'inférence SAHI sur val et
  test (~1 h) et l'évaluation D-Fire. Plus d'époques n'aurait pas tenu sur le disque :
  un point de contrôle fait ~67 Mo, soit ~1,4 Go pour 20 époques avec 4,3 Go libres.
- **Garde-fou disque :** `../_wiem_tools/watch_train_ia.ps1` arrête l'entraînement sous 1 Go
  libre [`watch_train_ia.log`].

### 4. Fin du fine-tuning

- **Fini :** 20 époques, terminé le 10 décembre à 21:08, `exit 0`, 293,9 min au total, soit
  14,7 min par époque (plus que les ~10 min estimées) [`../_wiem_tools/train_ia.log`].
- **`best.pt` = époque 1.** Validation finale de `best.pt` sur D-Fire val (3 099 images) :
  précision 0,825, rappel 0,774, mAP@0,5 0,827, mAP@0,5:0,95 0,516, soit les valeurs de l'époque 1
  [`runs/frame_detection/yolov8s_smoke_hn_ia/results.csv`]. Les 19 époques suivantes n'améliorent
  pas D-Fire. Référence M2 (époque 61) : 0,832 / 0,526.

### 5. Évaluation sur FIgLib (16-17 décembre) : objectif −30 % non atteint

**Tuiles filtrées par un agent IA, sans revue humaine.**

- **Protocole du lot 2.4 :** YOLO + SAHI (tuiles de 640, recouvrement 0,2, conf 0,05) avec
  `best.pt` (SHA-256 `d8dbd461…`), règle 2 sur 5. Inférence sur val, puis sur test, dans
  `data/interim/frame_detection/hn_ia/` (environ 20 min par split).
- **Seuil choisi sur val seulement, avant le test** (`eval_hn_figlib.py --select-on-val`, un seul
  candidat, `ep1` = `best.pt`) : 0,1327, le seuil le plus haut qui atteint le rappel image de la
  référence sur val (0,706). Sur val, à ce rappel : 25,4 fausses alarmes par caméra-jour, contre
  22,9 pour la référence [`data/interim/frame_detection/hn_ia_val_choice.json`].
- **Test FIgLib, seuils figés** [`data/interim/frame_detection/hn_ia/eval_hn.json`] :

| Modèle | Seuil | FA / caméra-jour | Rappel image | Précision image | Séquences détectées | Délai médian |
|---|---|---|---|---|---|---|
| Référence M2 (`yolov8s_smoke-2`) | 0,1534 | 23,9 | 0,761 | 0,751 | 97,3 % | 4,0 min |
| Fine-tuné, négatifs difficiles (`yolov8s_smoke_hn_ia`, époque 1) | 0,1327 | 24,4 | 0,768 | 0,723 | 95,9 % | 3,0 min |

- **Réduction : −2,3 %**, c'est-à-dire 2,3 % de fausses alarmes **en plus**. L'objectif du cahier
  (−30 %, soit 16,7 ou moins) n'est **pas atteint** (`target_met: false`).
- **Limites :** tuiles triées par un agent IA, sans revue humaine ; un seul essai et une seule
  graine ; `best.pt` est choisi sur D-Fire val (époque 1), et `last.pt` (époque 20) n'a pas été
  évalué sur FIgLib.

## Simulation des merges (tâche 2, 10 décembre, 16:30 à 17:05)

Worktree temporaire `../EmberWatch-mergesim` depuis `origin/develop` (`0de7fd5`), branche locale
`mergesim-local`, merges `--no-ff` dans l'ordre demandé. Rien n'a été poussé ; le worktree et
sa branche locale ont été supprimés ensuite. Tests lancés sur CPU (`CUDA_VISIBLE_DEVICES=""`)
pendant le fine-tuning, avec `python -m pytest tests -p no:cacheprovider -W ignore`.

| Étape | Commit simulé | Conflits | `ruff check` | Tests |
|---|---|---|---|---|
| `origin/develop` (départ) | `0de7fd5` | | OK | 265 réussis, 2 ignorés |
| + `fix/alerts-models` | `9abc8a1` | aucun | OK | 272 réussis, 2 ignorés |
| + `feature/frame-detection-data` (#17) | `d6cc075` | aucun | OK | 315 réussis, 2 ignorés |
| + `fix/m2-review-nits` | `06a3a6d` | aucun | OK | 334 réussis, 2 ignorés |
| + `feature/frame-detection-persistence` | `25b8558` | aucun | OK | 447 réussis, 2 ignorés |
| + `feature/m4-taxonomy` | `4d025d3` | aucun | OK | 472 réussis, 4 ignorés |
| + PR #20 (`origin/pr-20`, en plus) | `913c595` | aucun | OK | 500 réussis, 7 ignorés |

- Les tests ignorés sont ceux qui demandent une base PostGIS (`DATABASE_URL`) ou des données
  absentes ; aucun échec à aucune étape.
- `ruff format --check` : sur `develop`, 2 fichiers ne sont pas formatés
  (`src/emberwatch/frame_detection/false_alarms.py`, corrigé par
  `feature/frame-detection-persistence`, et `src/emberwatch/temporal_detection/data/figlib.py`,
  fichier de Hadil). Après tous les merges, il ne reste que celui de Hadil : à lui signaler, je
  n'y touche pas.
- Les branches poussées testées sont celles d'`origin` au moment de la simulation ; les docs
  non encore poussés de cette nuit n'y sont pas, ce qui ne change pas le code.
- **Conflits possibles en vrai** : aucun avec des merges classiques. Avec un merge **en
  squash** de #17, `develop` ne contient plus les commits de #17 : GitHub peut afficher ces
  commits dans les PR suivantes, mais Git les reconnaît au contenu identique et n'a pas montré
  de conflit. Si un conflit apparaît malgré tout (ajout-ajout sur un même fichier), garder la
  version de la branche la plus récente (`--theirs` pour la branche qu'on merge), puis relancer
  ruff et les tests. La recréation de `fix/m2-review-nits` par `git cherry-pick` est décrite dans
  `docs/pr_nits.md`.

## Docker : diagnostic de l'erreur 500 (tâche 7, 10 décembre, 16:30, lecture seule)

Rien n'a été supprimé, réinitialisé, démarré ni arrêté. Commandes : `wsl -l -v`,
`Get-Service`, lecture des logs `%LOCALAPPDATA%\Docker\log\host\`, requête WMI
`Win32_OptionalFeature`.

**État constaté :**
- `wsl -l -v` : `docker-desktop` et `Ubuntu-22.04` arrêtées (WSL 2). Service
  `com.docker.service` arrêté (démarrage manuel). Service Windows `postgresql-x64-17` en cours
  d'exécution : il occupe le port 5432 que `docker compose` veut publier.
- Disque C: : 472,7 Go utilisés sur 476 Go (3,2 Go libres à 16:30). L'image disque de Docker
  `%LOCALAPPDATA%\Docker\wsl\disk\docker_data.vhdx` pèse **27 324 Mo**.
- Fonctionnalités Windows `VirtualMachinePlatform` et `Microsoft-Windows-Subsystem-Linux` :
  activées (`InstallState=1`).

**Cause (d'après les logs) : le disque C: plein.**
- Matin (09:01 à 09:04 UTC, soit 11:01 à 11:04 heure du PC, UTC+2) : le proxy de Docker Desktop ne joint plus le moteur dans la VM
  (`connect tcp 192.168.65.7:2375: no route to host`). Le moteur Linux ne tourne plus, et le
  proxy renvoie l'erreur 500 vue par `docker info` [`com.docker.backend.exe.log*`].
- Après-midi (13:50 et 14:02 UTC, soit 15:50 et 16:02 heure du PC) : le démarrage échoue à la vérification préalable,
  `querying the Win32OptionalFeature class over WMI: Une exception s'est produite. (Espace
  insuffisant sur le disque.)`. Docker Desktop affiche alors un message **trompeur**
  (« Virtual Machine Platform is not enabled ») : la fonctionnalité est bien activée, c'est la
  requête WMI qui a échoué faute de place.
- Le disque a été presque plein plusieurs fois dans la journée (256 Mo libres à 10:42, 52 Mo
  vers 14:55, heure du PC). Les logs ne permettent pas de dire pourquoi le moteur s'est arrêté le
  matin ; l'échec de l'après-midi, lui, cite explicitement le manque d'espace disque.

**Réparation proposée, de la moins risquée à la plus risquée :**
1. **Libérer au moins 15 à 20 Go sur C:** sans toucher à Docker : Paramètres > Système >
   Stockage > Fichiers temporaires (dont « Nettoyage de Windows Update ») ; cache Hugging Face
   `~/.cache/huggingface` (12 Go, modèles d'autres projets, à retélécharger si besoin). Ne PAS
   lancer `Enable-WindowsOptionalFeature` : la fonctionnalité est déjà active.
2. **Redémarrer proprement :** quitter Docker Desktop (icône > Quit), `wsl --shutdown`, relancer
   Docker Desktop, attendre « Engine running », puis `docker info`. Pour le test PostGIS, arrêter
   d'abord le service `postgresql-x64-17` (`Stop-Service postgresql-x64-17` en administrateur)
   ou publier la base sur un autre port.
3. **Faire de la place dans le disque de Docker, moteur démarré :** `docker system df`, puis
   `docker builder prune` et `docker image prune` (images et caches inutilisés seulement ; les
   volumes, donc les données des bases, sont conservés).
4. **Compacter `docker_data.vhdx`** (Docker ne rend pas la place libérée au point 3 tout seul) :
   après `wsl --shutdown`, `diskpart` → `select vdisk file="%LOCALAPPDATA%\Docker\wsl\disk\docker_data.vhdx"`,
   `attach vdisk readonly`, `compact vdisk`, `detach vdisk`. Risque : une coupure pendant le
   compactage peut abîmer l'image disque, et il n'y a pas la place d'en faire une copie avant.
5. **Déplacer l'image disque** (Settings > Resources > Advanced > Disk image location) vers un
   autre disque : impossible ici, le PC n'a que C:, sauf disque externe.
6. **Troubleshoot > Clean / Purge data, ou Reset to factory defaults :** supprime toutes les
   images, conteneurs et volumes Docker du PC (y compris les bases locales d'autres projets).
   En dernier recours seulement, après accord.

Décision de Wiem déjà prise : le test PostGIS est confié au membre 1, plus aucune action sur
Docker de ma part.

## Résumé global (10 décembre, 11:00)

- **Fait :** tâches 0 à 5, 7 à 15, 17, 18, et A, B, C. La branche `feature/frame-detection-persistence`
  (31 commits cette nuit) et la branche `feature/m4-taxonomy` (4 commits en plus, sans PR) sont
  poussées. Tous les commits de la nuit ont toi seule comme autrice.
- **Partiel :** 10c (fichier M3 de Hadil pas encore reçu), 16 (essai technique d'une époque :
  31 min 49 s, 1,85 Go de mémoire GPU, arrêté avant la sauvegarde, aucune métrique).
- **Bloqué :** 6 / E (moteur Docker en erreur 500, et port 5432 déjà pris par un PostgreSQL 17
  installé sur Windows).
- **Tests au dernier passage :** `feature/frame-detection-persistence` 418 réussis, 2 ignorés
  (`python -m pytest tests -o addopts="" -q`, 10 décembre, 10:47) ; `ruff check` sans erreur. Le
  seul écart `ruff format` du dépôt est dans `src/emberwatch/temporal_detection/data/figlib.py`
  (fichier de Hadil, commit 0de7fd5), non modifié.
- **Disque C: :** 3,2 Go libres à 10:52.

### Commits de la nuit

`feature/frame-detection-persistence` : 11a0759, 4b3f82b, 159eae9, 3d10bd5, 87a01c5, 2facd04,
6a85428, e8ed9ca, 3b3b6c7, 61c9698, cf89c87, b4a7384, 89031a5, 309336c, 81d67d8, 7f6530a, 9ca1203,
fc0328b, 2d4a718, de90204, 2bee4c1, c0fa192, b87b2ee, d03da17, af64052, 233c49c, 4961f0f, 878211d,
052485b, fd07de9, 26080a1.

`feature/m4-taxonomy` (en plus de la précédente) : 87cb244 (merge de `fix/alerts-models`, dont
0bd13a9), 2cb4276, ecf26e9, cb8764b.

### Ce qui t'attend (par ordre de priorité)

0. **10 décembre, après-midi : fait.** Comparaison des 4 détecteurs avec le protocole de Hadil
   (`ac6aecc`), relecture de la PR #20 (`docs/review_pr20.md`, à relire puis poster), corrections
   de la PR #17 sur `fix/m2-review-nits`. Ordre de merge à proposer : #17 (squash, sans les
   lignes `Co-Authored-By`), puis `fix/m2-review-nits` (à recréer depuis develop par
   `git cherry-pick` sous un nouveau nom si le squash rend l'historique incompatible ; jamais de
   push forcé), puis `feature/frame-detection-persistence`, puis `feature/m4-taxonomy` (accord
   d'Oumaima), puis la #20 de Hadil.
1. **Envoyer à Hadil** les deux fichiers image seule et leurs SHA-256, les résultats avec son
   protocole et l'exemple `curl` de `POST /alerts` (section « À envoyer à Hadil »). Lui demander
   de confirmer le cas « nouvel essai après décision de l'opérateur » (200 avec l'alerte décidée)
   et de t'envoyer `predictions_val.csv`, `predictions_test.csv` et `metrics.json` de M3 ;
   ensuite, avec son seuil `tuned_threshold` et sa règle (même protocole que lui) :
   `python scripts/frame_detection/compare_m2_m3.py --m3 <predictions_test.csv> --m3-threshold <tuned_threshold> --m3-k 2 --m3-n 3`
   (tâche 10c ; script testé le 10 décembre sur de faux fichiers au format de `train_m3.py`,
   voir `docs/messages_equipe.md`, point 1). Messages prêts dans `docs/messages_equipe.md`
   (points 1, 2, 3 et 7 mis à jour le 10 décembre).
2. **Valider la galerie** : 57 groupes dans `data/interim/frame_detection/gallery/validation.html`,
   puis `python scripts/frame_detection/gallery_validation.py agreement --sample <fichier téléchargé>`.
3. **Revoir les 348 tuiles** minées (`data/interim/frame_detection/hard_negatives/revue.html`),
   puis décider : vrai fine-tuning du lot 2.8 (environ 32 min par époque, il faut de la place
   disque pour les points de contrôle) ou limite écrite dans la fiche M4.
4. **Accord d'Oumaima** sur `feature/m4-taxonomy` (contrat modifié : enum `reason_code`, `POST /alerts`,
   version de l'API 1.1), puis ouvrir la PR (description prête dans `docs/pr_taxonomy.md`).
5. **Merges en squash** de la PR #17 et de la future PR `feature/m4-taxonomy` : supprimer les
   lignes `Co-Authored-By` du message proposé par GitHub (13 commits de #17, et 0bd13a9 dans
   `feature/m4-taxonomy`).
6. **PostGIS : abandonné en local (décision de Wiem, 10 décembre).** Docker Desktop renvoie une
   erreur 500 même après `wsl --shutdown` et un redémarrage. Le stockage PostGIS n'a donc pas été
   testé sur une base réelle de son côté. Les tests existent
   (`tests/test_alerts_create_postgres.py` sur `feature/m4-taxonomy`) et ont été confiés au
   membre 1. Plus aucune action sur Docker.
7. **Compléter les [À COMPLÉTER]** du rapport, du guide et des slides après les points 2 et 3.

