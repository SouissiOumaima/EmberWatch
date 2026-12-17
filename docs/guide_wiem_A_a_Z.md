# Mon travail sur EmberWatch, de A à Z

*Guide pour comprendre et défendre ma partie à la soutenance. Chaque chiffre est suivi de sa
source entre crochets. [À COMPLÉTER] signale ce qui dépend de ma validation de la galerie ou du
lot 2.8.*

Les intitulés des lots ci-dessous reprennent la façon dont ils ont été désignés dans nos
échanges. **[À VÉRIFIER : comparer avec les intitulés exacts du PDF « Répartition des tâches »
du 19 octobre.]**

---

## 1. Vue d'ensemble

EmberWatch détecte les départs de feux sur les images de caméras fixes installées sur des
tours (réseau HPWREN, en Californie), localise la fumée sur une carte et prévient un opérateur.
Il prévoit aussi la propagation du feu.

Mon rôle (membre 2) est de fournir :
- le **détecteur image par image** (M2), qui sert de **point de comparaison** au modèle
  spatio-temporel de Hadil (M3) ;
- l'**analyse des fausses alarmes** (M4) ;
- la **plateforme de l'opérateur** : l'API (backend) et le tableau de bord (frontend).

```
 Caméra HPWREN (1 image / minute)
        │
        ▼
 YOLO + SAHI (M2) ── score de fumée de chaque image
        │
        ▼
 Persistance « 2 sur 5 » ── alerte si 2 des 5 dernières images dépassent le seuil
        │                         (le fichier I4 part chez Hadil pour comparer avec M3)
        ▼
 Alerte (Alert) ── créée par le worker de Hadil, avec la position donnée par locate() d'Oumaima
        │
        ▼
 Backend FastAPI (I3) ── stocke (mémoire ou PostGIS), journal des décisions, WebSocket
        │
        ▼
 Frontend React + Leaflet ── carte, preuves, incertitude, prévisions d'Oumaima (I6)
        │
        ▼
 Opérateur ── confirme, ou rejette avec un motif M4
```

**Comment ça se branche sur le travail des autres** [contracts/README.md, docs/etat_equipe.md] :

| Interface | Qui → qui | Ce que c'est | État |
|---|---|---|---|
| I1 | Hadil → moi | Partition train / val / test des séquences FIgLib | Reçue ; je ne fais que la lire |
| I2 | Oumaima → Hadil | `locate(box, camera)`, qui transforme une boîte en position | Bouchon : position de la caméra, ± 10 km |
| I3 | moi → Hadil et frontend | API des alertes (`openapi.yaml`) | Faite et testée |
| I4 | moi → Hadil | Mes scores image par image sur FIgLib test | Fichier prêt, SHA-256 notée |
| I5 | Oumaima → nous | Fichier des 123 caméras (`cameras.json`) | Servi par ma route `/cameras` |
| I6 | Oumaima → moi | Prévisions (JSON + GeoTIFF) | JSON défini ; GeoTIFF pas encore fixé |

---

## 2. Les lots, un par un

### Lot 2.1 — Préparer les données de boîtes (D-Fire)

**a) Le problème.** Pour entraîner un détecteur de fumée, il faut des images avec des boîtes
autour de la fumée, au format attendu par YOLO, sans qu'une même image se retrouve à la fois
en entraînement et en test.

**b) Ce qui a été fait.**
1. Téléchargement de D-Fire et conversion au format YOLO, **classe fumée seulement** (la classe
   feu est retirée).
2. Partition avec une graine fixe (0), pour que le résultat soit reproductible.
3. Correction des boîtes qui débordent de l'image : on ramène les coins dans l'image et on
   supprime les boîtes devenues vides.
4. Recherche des **quasi-doublons** entre test et entraînement avec une empreinte perceptuelle
   (pHash).
5. Rapport de non-fuite : aucune image dans deux partitions.

**c) Fichiers.**
- `scripts/frame_detection/download_dfire.py` : téléchargement (ou `--archive` pour une archive
  locale).
- `scripts/frame_detection/prepare_dfire.py` : conversion, partition, rapport.
- `src/emberwatch/frame_detection/data/boxes.py` : lecture, correction et écriture des boîtes.
- `src/emberwatch/frame_detection/data/near_duplicates.py` : pHash et distance de Hamming.
- `tests/frame_detection/test_boxes.py` : tests.

**d) Commandes.**
```
python scripts/frame_detection/download_dfire.py --archive <zip D-Fire>
python scripts/frame_detection/prepare_dfire.py
```

**e) Chiffres.**
- 21 527 images au total : 14 122 en entraînement, 3 099 en validation, 4 306 en test
  [data/processed/smoke_boxes/report.json].
- 220 boîtes de fumée corrigées par recadrage, plus 8 boîtes de test plus larges ou plus hautes
  que l'image [docs/model_cards/m2_frame_detector.md].
- 1 973 images de test sur 4 306 (45,8 %) ont un quasi-doublon en entraînement
  [docs/model_cards/m2_frame_detector.md].

**f) Choix et raisons.**
- **Fumée seulement :** au début d'un feu, on voit la fumée bien avant les flammes, surtout
  de loin. C'est ce qu'on veut détecter tôt.
- **pHash :** deux images presque identiques (images successives d'une même caméra) ont des
  empreintes très proches, même si les pixels diffèrent un peu. Avec une distance de Hamming
  ≤ 4 sur 64 bits, on les repère vite, sans comparer les pixels un à un.
- **Liens durs :** les images sont « copiées » dans le dossier YOLO par des liens durs, qui ne
  prennent pas de place en plus (le disque C: était presque plein). Conséquence : supprimer
  `data/processed/` ne libère presque rien.

**g) Limites.**
- Les boîtes HPWREN prévues au départ (« D-Fire + HPWREN ») n'ont pas été ajoutées : seul D-Fire
  sert à l'entraînement.
- Le téléchargement automatique de D-Fire reste un TODO (`download_dfire.py:20`) ; on passe
  par `--archive`.

**h) À retenir pour l'oral.**
1. Fumée seulement, et pourquoi.
2. Près de la moitié du test de D-Fire a un quasi-doublon en entraînement : le score de test est
   donc optimiste.
3. Les boîtes qui débordaient ont été recadrées, pas jetées.
4. Aucune image dans deux partitions (rapport de non-fuite).

### Lot 2.2 — Entraîner et évaluer le détecteur M2

**a) Le problème.** Obtenir un détecteur de boîtes de fumée et mesurer honnêtement sa qualité,
sur D-Fire et sur des caméras réelles (FIgLib).

**b) Ce qui a été fait.**
1. Entraînement d'un YOLOv8s pré-entraîné sur COCO, avec les réglages par défaut d'Ultralytics.
2. L'entraînement s'est arrêté à l'époque 69 sur une erreur mémoire ; on garde la meilleure
   époque, la 61.
3. Évaluation sur le test complet et sur le test **sans quasi-doublon**.
4. Mesure du débit sur GPU et sur CPU.
5. Sur FIgLib test : précision et rappel image par image (voir lot 2.4).

**c) Fichiers.**
- `scripts/frame_detection/train_yolo.py` et `src/emberwatch/frame_detection/train_yolo.py` :
  entraînement.
- `scripts/frame_detection/eval_dfire.py` : mAP sur les deux ensembles de test et débit.
- `scripts/frame_detection/time_sahi_figlib.py` : temps de SAHI sur une image FIgLib.
- `docs/model_cards/m2_frame_detector.md` : fiche modèle.

**d) Commandes.**
```
python scripts/frame_detection/train_yolo.py
python scripts/frame_detection/eval_dfire.py
python scripts/frame_detection/time_sahi_figlib.py --device cuda:0 --frames 50
```

**e) Chiffres.**
- Meilleure époque, la 61 : mAP@0,5 de validation 0,832, mAP@0,5:0,95 0,526
  [runs/frame_detection/yolov8s_smoke-2/results.csv].
- Test D-Fire complet (4 306 images) : mAP@0,5 0,837, mAP@0,5:0,95 0,520, précision 0,834,
  rappel 0,796 [data/processed/smoke_boxes/eval_dfire_report.json].
- Test sans quasi-doublon (2 333 images) : mAP@0,5 0,823, mAP@0,5:0,95 0,526, précision
  0,828, rappel 0,782 [data/processed/smoke_boxes/eval_dfire_report.json].
- Débit à 640 px : 75,7 images/s sur GPU, 15,3 images/s sur CPU
  [data/processed/smoke_boxes/eval_dfire_report.json].
- Avec SAHI sur une image FIgLib : 0,25 à 0,33 s sur GPU, 1,22 s sur CPU
  [docs/model_cards/m2_frame_detector.md].

**f) Choix et raisons.**
- **YOLOv8s** (version « small ») : bon compromis entre qualité et vitesse, et il tient dans les
  6 Go de mon GPU (RTX 3050).
- **Garder l'époque 61 plutôt que relancer :** c'était la meilleure époque selon le critère
  d'Ultralytics, et relancer 100 époques coûtait des heures.
- **Deux ensembles de test :** pour montrer l'effet des quasi-doublons.

**g) Limites.**
- L'entraînement n'est pas allé à son terme : 69 époques sur 100.
- Même sans quasi-doublon, le test de D-Fire contient des caméras vues en entraînement. **Ce
  n'est pas une mesure sur de nouvelles caméras.**

**h) À retenir pour l'oral.**
1. 0,837 sur le test complet, 0,823 sans quasi-doublon : un écart faible, mais le chiffre reste
   optimiste.
2. Pour une vraie mesure sur de nouvelles caméras, voir FIgLib et les caméras non vues (lot
   2.4).
3. Le débit est très au-dessus du besoin (une image par minute).

### Lot 2.3 — Backend : API des alertes, stockage, caméras

**a) Le problème.** Les alertes doivent être stockées, consultées et décidées par l'opérateur,
et poussées en temps réel au tableau de bord, selon le contrat I3.

**b) Ce qui a été fait.**
1. Routes `GET /alerts` (avec filtres), `GET /alerts/{id}` et `POST /alerts/{id}/decision`.
2. WebSocket `/ws/alerts`.
3. Deux stockages : en mémoire, et PostGIS avec un journal des décisions (journal d'audit).
4. Correction des modèles de base de données, écrasés le 5 novembre, sur `fix/alerts-models`,
   avec la colonne `reason_code`.
5. Route `/cameras` en lecture seule sur le fichier I5 d'Oumaima.
6. `publish_alert`, pour que le worker de Hadil puisse créer une alerte.
7. Documentation `docs/api.md`, avec des exemples réels.
8. Sur la branche `feature/m4-taxonomy` (poussée, PR en attente de l'accord d'Oumaima) : la route
   `POST /alerts`, spécifiée avec Hadil parce que son worker tourne dans un autre processus, et
   la taxonomie M4 comme liste des motifs de rejet (`reason_code`) dans le contrat et le backend.

**c) Fichiers.**
- `backend/app/alerts/router.py` : les routes et le WebSocket.
- `backend/app/alerts/service.py` : le stockage en mémoire, les décisions et `ReasonCode`.
- `backend/app/alerts/service_db.py` et `models.py` : le stockage PostGIS.
- `backend/app/alerts/ws.py` : la diffusion WebSocket.
- `backend/app/alerts/cameras.py` : `/cameras`.
- `backend/app/alerts/publish.py` : l'entrée du worker.
- `tests/test_cameras_api.py`, `tests/test_alert_publish.py` et
  `tests/test_alert_decision_reason.py` : tests.

**d) Commandes.**
```
uvicorn backend.app.main:app --port 8000          # stockage en mémoire par défaut
python -m pytest tests -q
```

**e) Chiffres.**
- 21 tests pour l'API et les services associés (55 sur `feature/m4-taxonomy`), sur 418 tests
  dans le dépôt (450 sur `feature/m4-taxonomy`) [`python -m pytest --collect-only -q tests`,
  10 décembre].
- 123 caméras servies par `/cameras` [docs/api.md].

**f) Choix et raisons.**
- **Pas d'ENUM PostgreSQL pour `reason_code`** (colonne texte `String(32)`) : la liste des motifs
  va encore changer (taxonomie M4). Un ENUM imposerait une migration de la base à chaque
  changement, alors que la validation est déjà faite par Pydantic côté API.
- **Décision définitive (409 à la deuxième) :** une alerte confirmée ne doit pas devenir
  « rejetée » par erreur ; le journal garde la trace de la décision.
- **`/cameras` et `publish_alert` sans toucher à `main.py`,** qui est partagé : la route est
  incluse depuis mon routeur.
- **`POST /alerts` idempotent (sur `feature/m4-taxonomy`) :** le worker génère l'`alert_id`.
  S'il renvoie la même alerte après une erreur réseau, l'API répond `200` avec l'alerte déjà
  enregistrée, sans doublon ni seconde diffusion ; même identifiant avec un autre contenu :
  `409` ; création : `201`. Comme la route modifie le contrat I3, elle attend l'accord des trois
  membres avant sa PR.
- **`schema_version` reste « 1.0 » :** la règle de `contracts/README.md` vise les formats
  d'enregistrement, qui ne changent pas ; c'est la version de l'API qui passe à 1.1.

**g) Limites.**
- Le stockage PostGIS n'a pas été testé sur une vraie base de mon côté : Docker Desktop renvoie
  une erreur 500 sur mon poste, même après `wsl --shutdown` et un redémarrage. Les tests existent
  (`tests/test_alerts_create_postgres.py` sur `feature/m4-taxonomy`) et ont été confiés au
  membre 1 (Hadil), qui les lance sur une vraie base.
- `fix/alerts-models` n'est pas encore mergée.
- `POST /alerts` et la taxonomie M4 ne sont pas encore dans `develop` (PR en attente).

**h) À retenir pour l'oral.**
1. Les trois routes, le WebSocket, et les codes 404, 409 et 422.
2. Le journal d'audit : qui a décidé quoi, quand, et avec quel motif.
3. La colonne texte plutôt qu'un ENUM, et pourquoi.
4. Comment une alerte arrive : le worker envoie `POST /alerts` (201, ou 200 pour un nouvel
   essai), puis le WebSocket la pousse au tableau de bord, une seule fois.

### Lot 2.4 — Inférence SAHI et règle de persistance sur FIgLib (I4)

**a) Le problème.** Sur une image de 1 856 × 1 040, une fumée lointaine fait quelques pixels.
Une détection isolée est souvent une erreur (nuage, reflet). Il faut une règle en ligne qui
déclenche l'alerte, et un fichier de scores (I4) pour comparer M3 à cette référence.

**b) Ce qui a été fait.**
1. **SAHI** sur chaque image FIgLib val et test : tuiles de 640 px, recouvrement 0,2, plus une
   passe sur l'image entière, seuil de confiance 0,05. Le score d'une image est la meilleure
   confiance de ses boîtes.
2. Les détections sont mises en cache (`data/interim/frame_detection/`) pour ne pas relancer le
   GPU.
3. **Score de persistance** au temps t : le k-ième plus grand score parmi les n dernières images
   (≤ t). Il est équivalent à la règle partagée `KOfNAlertRule`.
4. Choix de k, n et τ **sur val uniquement** (F1 image par image), figés dans un JSON avant le
   test.
5. Évaluation sur test, puis export I4 avec sa SHA-256.

**c) Fichiers.**
- `src/emberwatch/frame_detection/sahi_inference.py` : `detect_sliced`.
- `src/emberwatch/frame_detection/figlib_predictions.py` et
  `scripts/frame_detection/predict_figlib.py` : cache des détections.
- `src/emberwatch/frame_detection/persistence_baseline.py` : score de persistance, choix sur
  val, métriques, export I4.
- `scripts/frame_detection/persistence_figlib.py` : tout le lot en une commande, et le rapport.

**d) Commandes.**
```
python scripts/frame_detection/predict_figlib.py --split val test
python scripts/frame_detection/persistence_figlib.py
```

**e) Chiffres (FIgLib test : 74 séquences, 5 611 images)**
[data/processed/frame_detection/figlib_persistence_report.json] :

| Règle | Précision | Rappel | F1 | AP | Fausses alarmes / caméra-jour | Séquences détectées | Délai médian |
|---|---|---|---|---|---|---|---|
| Image seule (τ = 0,1272) | 0,734 | 0,758 | 0,746 | 0,836 | 85,5 | 98,6 % | 1 min |
| **2 sur 5 (τ = 0,1534)** | 0,751 | 0,761 | 0,756 | 0,849 | 23,9 | 97,3 % | 4 min |
| 1 sur 5 (écartée) | 0,835 | 0,705 | 0,764 | 0,852 | 20,0 | 94,6 % | 4 min |

- Sur les 32 séquences de caméras jamais vues : règle 2 sur 5, F1 0,814, AP 0,905, 16,7
  fausses alarmes par caméra-jour [data/processed/frame_detection/figlib_persistence_report.json].
- Fichier I4 : 5 611 lignes, `yolo-smoke-sahi-k2of5@0.1`, SHA-256 `41b2b71f…`
  [data/processed/frame_detection/figlib_persistence_report.json].
- Pour le protocole de Hadil, les scores **image seule** (sans persistance) sont exportés à part
  pour val et test (`yolo-smoke-sahi-frame@0.1`) : appliquer sa règle 2 sur 3 au fichier 2 sur 5
  ferait une double persistance [docs/journal_nuit.md].
- **Comparaison des 4 détecteurs avec le protocole exact de Hadil** (règle 2 sur 3 relancée à
  l'ignition, seuil choisi sur val sur sa grille 0,05 à 0,99 par le F1 séquence), sur les mêmes
  5 611 images de test [data/processed/frame_detection/m4_protocol_comparison.json] :

  | Modèle | Seuil | Séquences détectées | F1 séq. | FA / caméra-jour | Temps moyen | AUC image |
  |---|---|---|---|---|---|---|
  | ResNet-34 de Hadil | 0,70 | 67 / 74 | 0,893 | 7,8 | 8,12 min | 0,858 |
  | M3 de Hadil | 0,95 | 67 / 74 | 0,876 | 8,3 | 8,14 min | 0,874 |
  | M2 image seule (toi) | 0,40 | 63 / 74 | 0,846 | 7,8 | 9,54 min | 0,800 |

  Le script retrouve exactement les seuils et les chiffres de test de Hadil
  (`m3_t5_metrics.json`) : c'est la preuve qu'on applique bien le même protocole. À dire
  honnêtement : avec ce protocole, M2 est derrière (4 séquences de moins, environ 1,4 min plus
  tard), pour autant de fausses alarmes. Avec 74 séquences, une séquence = 1,4 point de rappel.
  Ce n'est pas le même protocole que le tableau ci-dessus : ne pas comparer 7,8 et 23,9.
- Démo : sur 3 séquences test choisies pour leur fumée nette, alerte 1, 2 et 3 min après
  l'ignition, 0,32 à 0,34 s par image sur GPU [docs/demo.md].

**f) Choix et raisons.**
- **SAHI :** sans découpage, l'image est réduite à 640 px et une petite fumée disparaît.
- **Seuil choisi sur val :** si on choisit sur test, on « apprend » le test et le résultat
  devient trop beau.
- **k ≥ 2 :** le cahier des charges définit la persistance comme « détectée dans k des n
  dernières images ». Avec k = 1, une seule détection suffit : ce n'est pas de la persistance.
- **Strictement en ligne :** en vrai, on ne connaît pas le futur. La décision à t n'utilise que
  les images jusqu'à t, et un test le vérifie.

**g) Limites (à dire honnêtement).**
- **k ≥ 2 décidé après avoir vu le test :** la première sélection (1 sur 5) avait été retenue
  sur val. Elle a été écartée après coup parce qu'elle ne respecte pas la définition. Le choix
  à l'intérieur de la grille k ≥ 2 reste fait sur val, mais le test n'est pas totalement
  aveugle. Les deux résultats sont donnés.
- **Pas de cohérence de position :** la règle prend la meilleure boîte de chaque image, où
  qu'elle soit, alors que le cahier des charges parle du « même endroit ».
- **Rappel sous-estimé :** une image est étiquetée « fumée » dès l'ignition (offset ≥ 0), alors
  que la fumée n'est pas visible tout de suite. Les premières images « positives » sont souvent
  impossibles à détecter.

**h) À retenir pour l'oral.**
1. La persistance 2 sur 5 fait passer les fausses alarmes de 85,5 à 23,9 par caméra-jour
   (−72 %, calculé), pour une séquence détectée de moins sur 74.
2. τ est choisi sur val, jamais sur test.
3. k = 1 a été écarté, et je sais dire pourquoi et quand.
4. Le délai se compte depuis l'ignition étiquetée, pas depuis la première fumée visible.

### Lot 2.5 — Tableau de bord (frontend)

**a) Le problème.** L'opérateur doit voir les alertes en direct, comprendre pourquoi elles ont
été levées (preuves) et avec quelle précision la position est connue, puis décider.

**b) Ce qui a été fait.**
1. Reconnexion automatique du WebSocket, avec un délai qui double à chaque essai (de 1 s à
   30 s) et un indicateur « Live / Reconnecting ».
2. Affichage des images de preuve et de l'incertitude, avec un avertissement si la position est
   grossière.
3. Au rejet : liste obligatoire des 9 motifs M4, dans une seule constante.
4. Hors mode mock : caméras et grilles de prévision lues depuis le backend.
5. Test dans un vrai navigateur (Playwright), qui a trouvé et permis de corriger 2 bugs.

**c) Fichiers.**
- `frontend/src/utils/reconnect.js` et `components/ConnectionStatus.jsx` : reconnexion et
  indicateur.
- `frontend/src/components/AlertPanel.jsx` et `utils/alertDisplay.js` : carte d'alerte,
  preuves, incertitude, rejet.
- `frontend/src/constants/dismissReasons.js` : la taxonomie M4.
- `frontend/src/components/MapView.jsx` et `utils/mapView.js` : carte et cadrage.
- `frontend/e2e/dashboard.spec.js` : tests de bout en bout.

**d) Commandes.**
```
cd frontend
npm install
npm test               # tests unitaires (Vitest)
npm run build
npm run test:e2e       # navigateur réel (Playwright), lance le backend tout seul
```

**e) Chiffres.**
- 20 tests unitaires (Vitest) et 5 tests de bout en bout (Playwright, dont la démo), tous verts
  [`npx vitest run`, `npx playwright test`, 10 décembre].
- 7 captures d'écran dans `data/interim/screenshots/`.

**f) Choix et raisons.**
- **Backoff progressif avec une part aléatoire :** si le serveur redémarre, tous les clients ne
  se reconnectent pas à la même seconde.
- **Une seule constante pour les motifs :** si l'équipe change la liste, on ne modifie qu'un
  endroit, et un test Python vérifie que la liste correspond à `FalseAlarmCategory`.
- **Code M4 exact gardé dans `reason` :** tant que le contrat a l'ancienne liste, on n'envoie que
  des valeurs acceptées, sans perdre l'information.

**g) Limites.**
- L'alerte d'exemple du contrat (`CAM-03`, à Tunis) ne correspond à aucune caméra réelle.
- Pas encore de vraie prévision à afficher.

**h) À retenir pour l'oral.**
1. Les 3 fonctions : reconnexion, preuves et incertitude, motif obligatoire.
2. Testé dans un vrai navigateur, avec arrêt puis relance du backend.
3. Les 2 bugs trouvés par ce test et corrigés : cadrage de la carte, et rechargement de la
   liste après une reconnexion.

### Lot 2.6 — Routeur des prévisions et couche de carte

**a) Le problème.** Afficher sur la carte la probabilité de propagation calculée par Oumaima
(GeoTIFF).

**b) Ce qui a été fait.**
1. Lecture du GeoTIFF avec Pillow : valeurs et limites géographiques (balises GeoTIFF).
2. Trois routes : `/forecasts/{id}/raster` (métadonnées), `/grid` (grille agrégée) et
   `/raster.png` (image colorée).
3. Chargement des fiches de prévision depuis `data/forecasts/`.
4. Le frontend demande la grille de chaque prévision. S'il n'y a pas de fichier, la couche reste
   désactivée.
5. Tests avec un petit GeoTIFF synthétique.

**c) Fichiers.**
- `backend/app/forecasts/raster.py` : lecture et produits pour la carte.
- `backend/app/forecasts/router.py` et `service.py` : routes et chargement.
- `tests/test_forecast_rasters_api.py` : tests.
- `frontend/src/api/client.js` : `getForecastGrids`.

**d) Commandes.** `python -m pytest tests/test_forecast_rasters_api.py -q`

**e) Chiffres.** Aucun résultat de modèle : il n'y a pas encore de vraie prévision.

**f) Choix et raisons.**
- **Pillow plutôt que rasterio / GDAL :** l'image Docker du backend reste légère.
- **Grille au format déjà utilisé par la carte :** on réutilise la couche existante.

**g) Limites.**
- Le contenu du GeoTIFF n'est pas fixé par le contrat. J'ai supposé une bande float de
  probabilités en EPSG:4326 : à confirmer par Oumaima.
- L'image en EPSG:4326 est posée sur une carte Web Mercator : légère déformation, négligeable
  à l'échelle d'un feu.

**h) À retenir pour l'oral.**
1. Le routeur est prêt, mais il attend un vrai fichier.
2. Un format non supporté donne une erreur claire (422), jamais une carte fausse.
3. La couche se désactive s'il n'y a pas de fichier.

### Lot 2.7 — Galerie des faux positifs

**a) Le problème.** Pour réduire les fausses alarmes, il faut d'abord savoir à quoi elles
ressemblent (nuages ? reflets ? brume ?).

**b) Ce qui a été fait.**
1. Extraction des boîtes au seuil retenu sur les images avant l'ignition, en val et en test.
2. Regroupement des boîtes qui se recouvrent dans une même séquence (IoU ≥ 0,3) : c'est souvent
   le même nuage sur plusieurs images.
3. Une catégorie M4 **proposée par l'IA** pour chaque groupe, marquée « à valider ».
4. Échantillon de validation de 57 groupes et page à boutons pour valider.
5. Script qui calcule le taux d'accord après ma validation.

**c) Fichiers.**
- `src/emberwatch/frame_detection/error_gallery.py` et
  `scripts/frame_detection/error_gallery_figlib.py` : galerie et CSV.
- `src/emberwatch/frame_detection/gallery_validation.py`, `validation_page.py` et
  `scripts/frame_detection/gallery_validation.py` : échantillon, page et accord.

**d) Commandes.**
```
python scripts/frame_detection/error_gallery_figlib.py
python scripts/frame_detection/gallery_validation.py sample
python scripts/frame_detection/gallery_validation.py agreement --sample <mon CSV>
```

**e) Chiffres.**
- 2 181 boîtes (1 184 en val, 997 en test), en 271 groupes, sur 87 séquences
  [data/interim/frame_detection/gallery/false_positives.csv].
- 57 groupes à valider : les 17 signalés « à vérifier » et 40 tirés au hasard
  [data/interim/frame_detection/gallery/validation_sample.csv].
- Taux d'accord, nombre de vraies fumées : **[À COMPLÉTER après ma validation]**.

**f) Choix et raisons.**
- **Grouper par IoU :** on valide un nuage une fois, et non 20 fois.
- **Aucune répartition par catégorie avant validation :** une répartition calculée sur des
  propositions de l'IA serait présentée comme un résultat sans l'être.
- **Tirage stratifié avec graine 0 :** toutes les catégories sont vérifiées, même les rares,
  et le tirage est reproductible.
- **Codes `vraie_fumee` et `incertain` :** une vraie fumée avant l'ignition n'est pas une fausse
  alarme ; elle est comptée à part.

**g) Limites.** La taxonomie n'a pas de catégorie pour les plans d'eau, les bâtiments ou le
relief : ils vont dans `other`.

**h) À retenir pour l'oral.**
1. Il y a 271 groupes, et non 2 181 cas indépendants.
2. Les catégories de l'IA ne sont que des propositions, d'où la validation humaine sur un
   échantillon.
3. Le taux d'accord est calculé séparément pour les groupes signalés et pour les groupes tirés
   au hasard.

### Lot 2.8 — Négatifs difficiles et objectif −30 %

**a) Le problème.** Le cahier des charges demande −30 % de fausses alarmes par caméra-jour à
rappel égal. L'idée : réentraîner le détecteur avec des images « pièges » (nuages, reflets)
étiquetées « pas de fumée ».

**b) Ce qui a été fait.**
1. Téléchargement d'environ 120 séquences FIgLib **train**, réparties par caméra.
2. Inférence SAHI sur les images à plus de 10 minutes avant l'ignition.
3. Découpe de tuiles de 640 px autour des détections au seuil retenu : au plus 3 images par
   groupe et 30 tuiles par séquence.
4. Page de revue (garder / retirer) pour écarter les vraies fumées.
5. **Arrêt avant le fine-tuning**, qui attend ma revue.

**c) Fichiers.**
- `src/emberwatch/frame_detection/hard_negative_mining.py` : choix et découpe des tuiles.
- `src/emberwatch/frame_detection/tile_review_page.py` : page de revue.
- `scripts/frame_detection/mine_hard_negatives.py` : tout le minage.

**d) Commandes.**
```
python scripts/frame_detection/predict_figlib.py --split train --allow-missing --before-offset -600
python scripts/frame_detection/mine_hard_negatives.py
```

**e) Chiffres.**
- Objectif : 16,7 fausses alarmes par caméra-jour ou moins (23,9 × 0,7, calculé)
  [data/processed/frame_detection/figlib_persistence_report.json].
- Minage sur 120 séquences train : 114 ont des images à plus de 10 min avant l'ignition
  (3 357 images, 102 caméras). Sur 1 064 de ces images (70 séquences), le détecteur voit au
  moins une boîte au seuil retenu, alors que rien n'est étiqueté comme fumée.
- Tuiles minées : 348, en 147 groupes, sur 67 caméras
  [data/interim/frame_detection/hard_negatives/revue_tuiles.csv, hors Git].
- Au plus 22 tuiles par séquence en pratique : la limite de 3 images par groupe joue avant celle
  de 30 tuiles.
- Résultat du réentraînement après ta revue : **[À COMPLÉTER]**. L'essai provisoire de la nuit
  (tuiles non revues) ne sert qu'à vérifier la durée et la mémoire : 31 min 49 s pour une époque,
  1,85 Go de mémoire GPU, arrêté avant la sauvegarde, donc aucune métrique
  [docs/model_cards/m4_false_alarms.md, section Provisional fine-tuning].

**f) Choix et raisons.**
- **Train seulement :** val sert à choisir le seuil, test à évaluer. Miner sur val ou test
  serait une fuite de données.
- **Sans les 10 dernières minutes avant l'ignition :** la fumée y est peut-être déjà visible.
- **Revue humaine obligatoire :** une vraie fumée étiquetée « pas de fumée » apprendrait au
  modèle à ignorer la fumée.

**g) Limites.** Le réentraînement n'est pas fait au moment de la rédaction. Avec une seule
journée de GPU, on ne pourrait faire qu'un seul essai, donc sans mesure de la variabilité.

**h) À retenir pour l'oral.**
1. Pourquoi train et pas val ou test.
2. Pourquoi la revue humaine avant d'entraîner.
3. « À rappel égal » : on compare les fausses alarmes au même niveau de rappel, sinon il suffirait
   de monter le seuil.

---

## 3. Lexique

| Terme | Définition simple | Exemple dans le projet |
|---|---|---|
| Précision | Parmi ce que le modèle signale, la part qui est vraiment de la fumée | 0,751 pour la règle 2 sur 5 sur FIgLib test |
| Rappel | Parmi les vraies fumées, la part que le modèle trouve | 0,761 pour la règle 2 sur 5 |
| F1 | Moyenne harmonique de la précision et du rappel ; elle est faible si l'une des deux est faible | 0,756 (2 sur 5) |
| AP | Aire sous la courbe précision-rappel, pour tous les seuils à la fois | 0,849 (2 sur 5) |
| IoU | Recouvrement de deux boîtes : intersection divisée par union | Les boîtes de la galerie sont groupées si IoU ≥ 0,3 |
| mAP@0,5 | AP moyenne, une boîte comptant comme juste si son IoU avec la vraie boîte est ≥ 0,5 | 0,837 sur D-Fire test |
| mAP@0,5:0,95 | Même chose, en moyenne sur des seuils d'IoU de 0,5 à 0,95 : exige des boîtes précises | 0,520 sur D-Fire test |
| SAHI | Inférence par tuiles : on découpe l'image en morceaux de 640 px qui se recouvrent | Pour voir les petites fumées sur les images de 1 856 × 1 040 |
| pHash | Empreinte d'une image qui change peu si l'image change peu | Pour trouver les quasi-doublons de D-Fire |
| Quasi-doublon | Deux images presque identiques (images successives d'une même caméra) | 45,8 % du test de D-Fire |
| Fuite de données | Une information du test qui sert à entraîner ou à régler le modèle | Choisir τ sur test, ou miner des négatifs sur test |
| Val / test | Val sert à régler (seuil, k, n) ; test sert une seule fois à la mesure finale | τ = 0,1534 choisi sur val |
| Persistance k sur n | Alerte si au moins k des n dernières images dépassent le seuil | 2 sur 5 |
| Strictement en ligne | La décision au temps t n'utilise que les images jusqu'à t | Score de persistance calculé sur le passé |
| Fausses alertes par caméra-jour | Nombre d'alertes avant l'ignition, divisé par le temps de caméra observé avant l'ignition, en jours | 23,9 (2 sur 5) |
| Hard negative | Image sans fumée que le modèle prend pour de la fumée | Tuiles de nuages minées sur train |
| Fine-tuning | Reprendre l'entraînement d'un modèle existant avec de nouvelles données | Repartir de best.pt avec les tuiles négatives |
| WebSocket | Connexion ouverte en continu, qui permet au serveur d'envoyer des messages sans qu'on les demande | `/ws/alerts` pousse chaque nouvelle alerte |
| PostGIS | Extension de PostgreSQL pour les données géographiques | Stockage des alertes avec leur position |
| Journal d'audit | Trace de chaque décision : qui, quand, quoi, pourquoi | Table des décisions, avec `reason_code` |
| I1 | Partition FIgLib train / val / test (Hadil) | `contracts/figlib_splits.csv` |
| I2 | `locate(box, camera)` → position et incertitude (Oumaima) | Bouchon : ± 10 km |
| I3 | API des alertes (moi) | `contracts/openapi.yaml` |
| I4 | Scores image par image sur FIgLib test (moi → Hadil) | `frame_predictions.csv` |
| I5 | Métadonnées des caméras (Oumaima) | `cameras.json`, 123 caméras |
| I6 | Prévisions : fiche JSON et GeoTIFF de probabilité (Oumaima) | `contracts/examples/forecast.json` |

---

## 4. Pièges à éviter à l'oral

1. **Ne pas présenter le 0,837 comme une mesure sur de nouvelles caméras.** C'est D-Fire, avec
   les mêmes caméras et 45,8 % de quasi-doublons. Pour de nouvelles caméras, il faut citer FIgLib
   et les 32 séquences de caméras jamais vues.
2. **Expliquer pourquoi le rappel FIgLib est sous-estimé.** Les images sont étiquetées
   « fumée » dès l'ignition, alors que la fumée met quelques minutes à être visible. Le délai
   de 4 minutes est mesuré depuis l'ignition.
3. **Expliquer pourquoi k = 1 a été écarté, et quand.** Il ne correspond pas à la définition
   de la persistance. La décision a été prise après avoir vu le test, et je donne les deux
   résultats.
4. **Ne pas annoncer le −30 % comme atteint.** Le niveau de référence est 23,9, l'objectif 16,7.
   Le réentraînement : **[À COMPLÉTER]**.
5. **Ne pas présenter les catégories de la galerie comme des résultats** tant qu'elles ne sont
   pas validées.
6. **Ne pas confondre « séquences détectées » et rappel.** 97,3 % des séquences sont détectées,
   mais le rappel image par image n'est que de 0,761.
7. **Ne pas dire « 16,7 » sans préciser de quoi on parle.** Sur les caméras non vues, la règle
   2 sur 5 fait 16,7 fausses alarmes par caméra-jour, et l'objectif −30 % est aussi 16,7 : ce
   sont deux nombres différents qui tombent pareil.

---

## 5. Quinze questions probables du jury

1. **Pourquoi seulement la fumée ?** Au début d'un feu lointain, on voit la fumée bien avant les
   flammes. C'est ce qui permet une alerte précoce.
2. **Votre mAP de 0,837 n'est-il pas trop optimiste ?** Si : 45,8 % des images de test ont un
   quasi-doublon en entraînement. Sans elles, on obtient 0,823. Et même ce chiffre ne mesure pas
   de nouvelles caméras [data/processed/smoke_boxes/eval_dfire_report.json].
3. **Comment avez-vous détecté les quasi-doublons ?** Avec un pHash de 64 bits et une distance
   de Hamming ≤ 4 entre images de test et d'entraînement.
4. **Pourquoi SAHI ?** Les fumées lointaines font quelques pixels sur une image de 1 856 × 1 040 ;
   réduite à 640 px, l'image les perd. Le coût reste de 0,25 à 0,33 s par image sur GPU, pour une
   image par minute en entrée.
5. **Qu'apporte la persistance ?** Les fausses alarmes passent de 85,5 à 23,9 par caméra-jour,
   avec 97,3 % des séquences détectées au lieu de 98,6 %, et un délai médian de 4 minutes au
   lieu de 1 [data/processed/frame_detection/figlib_persistence_report.json].
6. **Comment avez-vous choisi k, n et le seuil ?** Sur val uniquement, en maximisant le F1 image
   par image (n de 1 à 5, k ≥ 2), puis on a figé le choix dans un JSON avant de lire le test.
7. **Pourquoi pas « 1 sur 5 », qui avait un meilleur F1 sur val ?** Avec k = 1, une seule
   détection suffit : ce n'est pas une persistance au sens du cahier des charges. Je l'ai
   écartée après avoir vu le test, et je le dis ; les deux résultats sont dans le rapport.
8. **Votre décision est-elle vraiment en ligne ?** Oui : le score au temps t ne lit que les n
   dernières images jusqu'à t. Un test vérifie que changer le futur ne change pas le passé.
9. **Le modèle marche-t-il sur des caméras jamais vues ?** Sur les 32 séquences concernées, la
   règle 2 sur 5 obtient un F1 de 0,814 et 16,7 fausses alarmes par caméra-jour : pas de baisse,
   mais l'échantillon est petit.
10. **Pourquoi le rappel n'est-il que de 0,76 ?** En partie à cause des étiquettes : une image est
    positive dès l'ignition, même si la fumée n'est pas encore visible. C'est une sous-estimation.
11. **Comment comptez-vous les fausses alarmes par caméra-jour ?** Chaque alerte de la règle avant
    l'ignition, divisée par le temps observé avant l'ignition (en jours), selon le même protocole
    que M3 pour que les chiffres soient comparables.
12. **Comment allez-vous atteindre −30 % ?** En réentraînant avec des négatifs difficiles minés
    sur train, revus à la main, puis en comparant à rappel égal sur test, avec un seuil choisi
    sur val. **[À COMPLÉTER : résultat ou limite.]**
13. **Pourquoi une revue humaine des tuiles ?** Avant l'ignition étiquetée, il peut déjà y avoir
    de la vraie fumée. L'étiqueter « négatif » apprendrait au modèle à l'ignorer.
14. **Comment l'opérateur reçoit-il une alerte ?** Le worker crée l'alerte, le backend la stocke
    et la pousse sur le WebSocket, et le tableau de bord l'affiche avec ses preuves et
    l'incertitude. La connexion se rétablit seule après une coupure (testé dans un navigateur).
15. **Pourquoi pas un ENUM PostgreSQL pour les motifs de rejet ?** La liste change encore
    (taxonomie M4) ; un ENUM obligerait à migrer la base à chaque fois, alors que l'API valide
    déjà les valeurs.

---

## 6. Si je n'ai que 2 minutes

> Je suis responsable du détecteur image par image, de l'analyse des fausses alarmes et de la
> plateforme de l'opérateur.
>
> **Le détecteur.** C'est un YOLOv8s entraîné sur la fumée de D-Fire. Il obtient un mAP@0,5 de
> 0,837, et de 0,823 quand on retire les images de test qui ont un quasi-doublon en
> entraînement, soit près de la moitié du test. Ce chiffre ne mesure donc pas de nouvelles
> caméras.
>
> **Sur les vraies caméras FIgLib.** Les fumées lointaines sont minuscules, alors on découpe
> l'image en tuiles (SAHI), en moins d'une demi-seconde par image. Une détection isolée est
> souvent un nuage, alors on exige 2 détections parmi les 5 dernières images. Seuil et règle sont
> choisis sur la validation uniquement, et la décision n'utilise jamais le futur. Résultat : les
> fausses alarmes passent de 85,5 à 23,9 par caméra-jour, avec 97 % des séquences détectées et un
> délai médian de 4 minutes. Sur les caméras jamais vues, le F1 est de 0,81. Trois limites
> assumées :
> - l'exclusion de k = 1 a été décidée après avoir vu le test ;
> - la position n'est pas suivie d'une image à l'autre ;
> - les étiquettes sous-estiment le rappel.
>
> **Les fausses alarmes.** 271 groupes de faux positifs ont été extraits et classés dans une
> taxonomie de 9 catégories, validée par échantillon. Les négatifs difficiles sont minés sur
> train, sans fuite, pour viser −30 %. [À COMPLÉTER : résultat.]
>
> **La plateforme.** Une API FastAPI avec un WebSocket et un journal des décisions, et un tableau
> de bord qui montre les preuves, l'incertitude de position et exige un motif de rejet. Le tout
> est testé dans un vrai navigateur, coupure du serveur comprise. Mes scores sont livrés à Hadil
> (I4) pour la comparaison avec M3.
