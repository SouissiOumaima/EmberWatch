# État du travail de l'équipe (enquête en lecture seule)

Fait le 10 décembre 2026, après `git fetch --all --prune`, uniquement avec `git log`, `git show`,
`git diff` et `git grep` sur les branches distantes. Aucun checkout ni aucune modification des
branches de Hadil ou d'Oumaima.

## a) Branches distantes

| Branche | Dernier commit | Auteur | Message | Commits depuis le 14/11 |
|---|---|---|---|---|
| `feature/frame-detection-persistence` | 2026-12-10 | Wiem | button page to validate the gallery sample | 25 |
| `feature/temporal-detection-m3` | 2026-11-19 | Hadil | M3 spatio-temporal head on cached embeddings | 8 |
| `feature/temporal-detection-embeddings` | 2026-11-19 | Hadil | tile embedding cache for M3 | 7 |
| `feature/temporal-detection-baseline` | 2026-11-19 | Hadil | wrap a long line | 6 |
| `fix/alerts-models` | 2026-11-15 | Wiem | restore the alert tables in alerts/models.py | 3 |
| `feature/frame-detection-data` (PR #17) | 2026-11-15 | Wiem | make imagehash optional so CI can collect the tests | 12 |
| `develop` | 2026-11-14 | Hadil | frame table, sequence summary and frame-stack dataset (#15) | 2 |
| `feature/temporal-detection-sequences` | 2026-11-14 | Hadil | (mergée dans develop, #15) | 0 |
| `feature/temporal-detection-mlops` | 2026-11-14 | Hadil | FIgLib Kaggle datasets and the notebook that builds them | 0 |
| `feature/geo-forecasting` | 2026-11-10 | Oumaima | WildfireSpreadTS loader, ConvLSTM and fold 1 baselines (#13) | 0 |
| `feature/frontend-backend` | 2026-11-05 | Wiem | apply ruff fixes and format | 0 |
| `main` | 2026-10-19 | Oumaima | initial project structure | 0 |

Ce qui a changé depuis le 14 novembre :
- **develop** : seulement #14 et #15 de Hadil, le 14/11. Rien n'a été mergé depuis : ni PR #17,
  ni `fix/alerts-models`, ni les branches M3 de Hadil.
- **Hadil** : trois branches empilées (baseline → embeddings → m3), du 14 au 19/11 :
  - une baseline image seule, les métriques de détection (`evaluate.py`) et un notebook Kaggle ;
  - le cache d'embeddings par tuile ;
  - la tête spatio-temporelle M3 (`train_m3.py`), 15 fichiers et 1 665 lignes ajoutées par
    rapport à develop.
- **Oumaima** : aucun commit depuis le 10/11.

## b) Worker de Hadil : création des alertes

- **Existe :** `backend/app/workers/inference_worker.py`, identique sur develop et sur
  `feature/temporal-detection-m3`. Toutes les fonctions (`replay_frames`, `score_buffer`,
  `build_alert`, `run`, `main`) lèvent `NotImplementedError`.
- **Intention, d'après les docstrings :** `build_alert(camera, frames, score) -> Alert` construit
  un objet Python `Alert` (`emberwatch.common.contracts`), avec la position calculée par
  `geolocation.locate`. `run` doit « store and push alert ». Le README des contrats dit :
  « Alerts are created by member 1's worker » et, en attendant, « worker writes its alerts as
  JSON ».
- **Manque :** le mode de transmission n'est pas fixé (appel HTTP ou appel direct du service
  Python). `openapi.yaml` (I3) n'a **aucune route de création** (`POST /alerts`) : seulement la
  lecture, la décision et le WebSocket.
- **Conséquence pour moi :** je prévois un point d'entrée Python côté backend, qui enregistre
  l'alerte et la diffuse sur le WebSocket, et un test qui simule l'appel du worker. Je n'ajoute
  pas de route HTTP, parce qu'elle changerait `openapi.yaml`, un contrat partagé. La question est
  posée à Hadil dans `docs/messages_equipe.md`.

## c) Fichier des caméras (I5)

- **Existe :** `src/emberwatch/geolocation/cameras.json`, sur develop et donc aussi sur ma
  branche. Il est en `schema_version` 1.0, récupéré le 2026-11-05.
  - Clés de premier niveau : `schema_version`, `retrieved`, `sources`, `conventions`,
    `cameras` (dictionnaire `camera_id` → `CameraMeta`) et `quality`.
  - Champs de chaque caméra : `camera_id`, `viewpoint`, `lat`, `lon`, `height_m`,
    `heading_deg`, `hfov_deg`, `vfov_deg`, `image_width`, `image_height`, `tilt_deg`, et
    `orientation_uncertain` (optionnel).
  - Le modèle pydantic `CameraMeta` est dans `emberwatch.common.contracts`.
- **Manque :** rien pour une route en lecture seule. Le contrat précise que la taille d'image
  peut avoir changé au fil du temps : il faut utiliser la taille de l'image traitée, pas
  `image_width` / `image_height`.

## d) Format des prévisions (I6)

- **Existe :**
  - la partie JSON : `contracts/forecast.schema.json`, `contracts/examples/forecast.json` et le
    modèle `Forecast`. On y trouve `raster` (« Path or URL of the probability GeoTIFF »),
    `crs` (`EPSG:\d+`), `resolution_m` et `value` = `probability_of_fire_next_day` ;
  - un routeur JSON des prévisions dans `backend/app/forecasts/` (mon périmètre d'après
    CODEOWNERS), avec un service en mémoire initialisé à partir de l'exemple ;
  - `frontend/src/mocks/forecasts.json`.
- **Manque :**
  - le contenu du GeoTIFF n'est spécifié nulle part : nombre de bandes, type, valeur
    « nodata », plage 0–1 ou 0–255 ;
  - aucun fichier GeoTIFF d'exemple, et aucune fonction d'export des prévisions sur
    `feature/geo-forecasting`. Le code existant lit les GeoTIFF de WildfireSpreadTS (avec
    `rasterio`) mais n'écrit pas de prévision.
- **Hypothèse retenue pour le routeur** (à confirmer par Oumaima) : une bande en float, des
  probabilités entre 0 et 1, en EPSG:4326, comme dans l'exemple.

## e) `locate()` d'Oumaima (I2)

- **Existe :** `emberwatch.geolocation.locate(box: Box, camera: CameraMeta) -> Location`,
  signature figée et protégée par `tests/geolocation/test_locate.py`.
  - Sortie : `Location(lat, lon, uncertainty_m, method)` avec `method` parmi `DEM_RAY`,
    `CAMERA_POSITION` et `TRIANGULATION`.
  - Pour l'instant, c'est un bouchon : il renvoie la position de la caméra, avec une incertitude
    de 10 000 m, doublée si `orientation_uncertain`, et `method` = `CAMERA_POSITION`.
  - `intersect_ray_with_dem` n'est pas implémentée.
- **Appel :** ce n'est pas le backend qui l'appelle mais le worker de Hadil, dans `build_alert`.
  Le backend ne fait que recevoir le champ `Alert.location`.
- **Manque :** l'implémentation réelle (rayon / MNT), prévue en semaine 6.

## f) Prédictions M3 de Hadil (I4)

- **Existe :** dans `src/emberwatch/temporal_detection/train_m3.py` (branche
  `feature/temporal-detection-m3`), `predictions_table` écrit `predictions_test.csv` au
  format I4, avec `model_version` de la forme `m3-{temporal}-{spatial}-t{n_frames}@0.1`.
  L'entraînement se fait sur Kaggle (`notebooks/temporal_detection/kaggle_m3.ipynb`).
  - `evaluate.py` (branche baseline) contient `frame_metrics` (avec AUC), `sequence_metrics` et
    `false_alarms_per_camera_day`, avec `KOfNAlertRule`.
- **Manque :** aucun fichier de prédictions M3 dans le dépôt (normal, ce sont des données), et
  aucun ne m'a été envoyé. La comparaison M2 / M3 ne peut donc pas encore être faite.

## g) reason_code, openapi.yaml, backend/app/alerts/, frontend/

Personne d'autre n'y a touché depuis le 14 novembre. Les seuls commits sur ces chemins sont les
miens : le frontend (2ec96ca, b994b5d, cbad28d du 10/12), `fix/alerts-models`, et f75146b du
05/11 qui ajoute `reason_code`.

## h) TODO et notes qui me concernent

- Seul TODO dans mon périmètre : `scripts/frame_detection/download_dfire.py:20`, dont le
  téléchargement automatique des archives D-Fire n'est pas fait. Il y a un contournement avec
  `--archive`.
- Le README, `docs/architecture.md`, `docs/contributing.md` et le modèle de PR citent encore
  pour moi la branche `feature/frame-detection-app`, qui n'existe pas. Ce sont des fichiers
  partagés : je ne les corrige pas sans accord.
- `contracts/README.md` :
  - I4 est attendu de moi en semaine 4 (il est maintenant prêt) ;
  - le routeur et la carte des prévisions (I6) sont à moi ;
  - M3 doit me fournir ses prédictions en semaine 6 pour la comparaison M4.
- Aucune issue GitHub consultable (`gh` n'est pas installé).

## Ce qui en découle pour mes tâches

| Tâche | Décision |
|---|---|
| Route `/cameras` | Faisable : lecture de `cameras.json`, avec une copie d'exemple dans mes fixtures |
| Routeur raster des prévisions | Faisable avec l'hypothèse « une bande float 0–1, EPSG:4326 », à confirmer |
| Création d'alertes par le worker | Point d'entrée Python et test de simulation ; aucune route HTTP sans modifier I3 |
| `locate()` | Le frontend doit afficher `method` et `uncertainty_m` (la valeur du bouchon est 10 km) |
| Comparaison M2 / M3 | Script prêt, testé sur des données synthétiques, en attendant `predictions_test.csv` |
