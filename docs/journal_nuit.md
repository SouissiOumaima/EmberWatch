# Journal de nuit (travail autonome, nuit du 10 au 11 décembre)

Ce journal est mis à jour après chaque tâche. Pour chacune : son état, les commits, les décisions
prises et leur raison, et la prochaine étape. Branche de travail :
`feature/frame-detection-persistence`.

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
| 1. Lot 2.8 (téléchargement + minage) | En cours | fef79f8 | Code du minage, de la page de revue et tests commités. Téléchargement des 120 séquences train en cours (62/120 à 05:50, 3,5 Go libres). |
| 2. docs/api.md | Fait | c3fc1b4 | Exemples capturés sur le backend en mémoire. À compléter avec /cameras, les rasters et `publish_alert`. |
| 3. Test Playwright | Fait | 87a01c5, 2facd04 | 4 tests verts. 7 captures dans `data/interim/screenshots/`. 2 bugs corrigés : cadrage de la carte, et erreur restée affichée et liste non rechargée après une reconnexion. |
| 4. Route /cameras | Fait | 4b3f82b | Lit le fichier I5 d'Oumaima. Codes 404 et 503. Le frontend l'utilise hors mode mock. |
| 5. Routeur raster des prévisions | Fait (format supposé) | 3d10bd5 | `/forecasts/{id}/raster`, `/grid` et `/raster.png`. Hypothèse « 1 bande float, EPSG:4326 », à confirmer par Oumaima. |
| 6. Test PostGIS | Non fait (condition) | | Moteur Docker arrêté (`docker info` échoue) |
| 7. false_alarms.py | Fait | 159eae9 | L'enum est la source unique de la taxonomie ; un test la compare au frontend. |
| 8. Rapport | Écrit en partie | | |
| 9. Plan des slides | À faire | | |
| 10a. Création d'alertes par le worker | Fait | 6a85428 | `publish_alert` (appel direct) et test simulant le worker. Pas de route HTTP, parce que le contrat I3 n'en prévoit pas. |
| 10b. Affichage de locate() | Fait | 2facd04 | Test Playwright avec la sortie réelle du bouchon pour lo-s-mobo-c : ± 20 km, position grossière. |
| 10c. Comparaison M2 / M3 | À faire | | |
| 10d. Messages équipe | À faire | | |
| 11. Guide A à Z | À faire | | |
| 12 à 18 (suite demandée à 05:55) | À faire | | Après les tâches 0 à 11 |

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
