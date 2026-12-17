# Ce que je dois encore demander à l'équipe

Tiré de `docs/etat_equipe.md` (enquête du 10 décembre). Seulement ce qui manque vraiment, avec
un message court prêt à envoyer pour chaque point.

## Hadil

### 1. Prédictions M3 sur FIgLib test et val (I4), pour la comparaison M4

`train_m3.py` (branche `feature/temporal-detection-m3`, 416a6d2) écrit `predictions_val.csv`,
`predictions_test.csv` (I4) et `metrics.json` (seuil `tuned_threshold` choisi sur val par le F1
séquence, règle 2 sur 3), mais ces fichiers sortent de son run Kaggle et ne sont pas dans Git.

Mon script de comparaison a été testé le 10 décembre sur de faux fichiers au format exact de
`predictions_table` (premières images de chaque séquence absentes, scores à 4 décimales) : il
tourne de bout en bout. Deux points à savoir quand les vrais fichiers arriveront :
- **Même protocole que lui :** prendre son `tuned_threshold` de `metrics.json`, avec
  `--m3-threshold <tuned_threshold> --m3-k 2 --m3-n 3`. Avec `--m3-val`, mon script choisit le
  seuil par le F1 **image** sur val, ce qui n'est pas son critère.
- **Images communes seulement :** M3 n'a pas de score pour les premières images d'une séquence
  (pas encore d'historique). Les fausses alertes par caméra-jour de M2 dépendent donc des images
  gardées : sur le faux fichier (2 premières images retirées), M2 passe de 23,9 à 29,8 fausses
  alertes par caméra-jour, parce que le temps observé avant l'ignition diminue. Comparer M2 et
  M3 uniquement sur les images communes, comme le fait le script.

> Salut Hadil ! Pour la comparaison M2 / M3 (lot M4), tu peux m'envoyer `predictions_val.csv`,
> `predictions_test.csv` et `metrics.json` de ton meilleur run M3 ? J'utiliserai ton
> `tuned_threshold` et ta règle 2 sur 3, pour comparer avec exactement ton protocole, sur les
> images que les deux modèles couvrent. Mon script est prêt et testé sur ton format.

Commande, une fois les fichiers reçus :
`python scripts/frame_detection/compare_m2_m3.py --m3 <predictions_test.csv> --m3-threshold <tuned_threshold> --m3-k 2 --m3-n 3`

### 2. Comment le worker transmet les alertes au backend : réglé

Hadil a répondu le 10 décembre : son worker tourne dans un processus séparé. La route
`POST /alerts` a été faite selon la spécification validée avec lui (201, 200 si même contenu,
409, 422, diffusion une seule fois), sur `feature/m4-taxonomy` (ecf26e9), sans PR. Il reste un
point à lui faire confirmer :

> La route compare le contenu sans le `status` : si ton worker renvoie une alerte après que
> l'opérateur l'a confirmée ou rejetée, il reçoit 200 avec l'alerte décidée, pas un 409. Ça te
> va ?

### 3. Envoi de I4 (mes prédictions), avec sa SHA-256

C'est moi qui envoie ; je le note ici pour ne pas l'oublier.

> Voici `frame_predictions.csv` (I4, YOLO + SAHI + persistance 2 sur 5, FIgLib test,
> 5 611 lignes). `model_version` = `yolo-smoke-sahi-k2of5@0.1`, SHA-256 =
> `41b2b71fe4c50110d98d0646d46ec685738daea6e97848bdc06f5b6ef86d86c3`. La colonne `score` est
> déjà le score de persistance (2e plus grand score parmi les 5 dernières images) : n'ajoute pas
> de règle k sur n par-dessus. Le seuil choisi sur val est 0,1534.

> Et pour ton protocole, les scores **image seule** (sans persistance), `model_version`
> `yolo-smoke-sahi-frame@0.1` : `frame_predictions_frame_val.csv` (5 786 lignes, SHA-256
> `3c975a6b8aa24ce2b876ecdc79f8eaee85113ddb625be46f02050fe2f1220df5`) et
> `frame_predictions_frame_test.csv` (5 611 lignes, SHA-256
> `0776951f2408183027c4f34ff1a9a5f37123bc9a98cbb624e5372e4f28c34fe6`). Ce sont eux qu'il faut
> passer dans ta règle 2 sur 3.

### 4. Revue et merge de mes branches

> Tu peux relire la PR #17 (`feature/frame-detection-data`) et `fix/alerts-models` ? La branche
> `feature/frame-detection-persistence` part de #17 et attend son merge. Pour #17, on fera un
> merge « squash ».

## Oumaima

### 5. Contenu du GeoTIFF des prévisions (I6)

Le JSON `Forecast` est défini, mais pas le contenu du raster, et il n'y a aucun fichier
d'exemple. Le routeur (`/forecasts/{id}/raster`, `/grid`, `/raster.png`) suppose pour
l'instant : une bande float de probabilités entre 0 et 1, en EPSG:4326, avec une valeur
« nodata » ou NaN.

> Salut Oumaima ! Pour la couche des prévisions sur la carte, j'ai besoin du format exact de ton
> GeoTIFF : nombre de bandes, type (float32 ?), plage (0–1 ou 0–255 ?), valeur nodata, et CRS
> (EPSG:4326 comme dans l'exemple ?). Tu peux m'envoyer un vrai fichier, même d'un seul jour ?
> Le backend lit les fiches JSON `Forecast` dans `data/forecasts/`, et le chemin `raster` est
> lu par rapport à `data/`. Ça te va comme emplacement ?

### 6. Signification de `uncertainty_m` et calendrier de `locate()`

Le frontend dessine un cercle de rayon `uncertainty_m`. Le bouchon actuel renvoie 10 km, ou
20 km si l'orientation est incertaine.

> Pour l'affichage de `locate()` : `uncertainty_m` est-il un rayon à 1σ, à 95 %, ou un maximum ?
> Je dessine un cercle de ce rayon. Et quand penses-tu remplacer le bouchon par la version rayon
> / MNT (`DEM_RAY`) ? Je voudrais une capture avec une vraie position pour le rapport.

## Toute l'équipe (contrats partagés)

### 7. Adopter la taxonomie M4 dans le contrat

C'est prêt sur `feature/m4-taxonomy` (poussée le 10 décembre, sans PR) : enum `reason_code` de
`openapi.yaml`, `ReasonCode` du backend, frontend sans contournement, et `POST /alerts` ; version
de l'API 1.1, `schema_version` inchangé (« 1.0 »). Description de la PR : `docs/pr_taxonomy.md`.
Hadil a validé `POST /alerts` ; il manque l'accord d'Oumaima pour le contrat.

> Oumaima, la branche `feature/m4-taxonomy` met la taxonomie M4 dans `reason_code` (cloud,
> fog_low_cloud, haze, dust, sun_glare, lens_obstruction, industrial_agricultural_smoke,
> vehicle_dust, other) et ajoute `POST /alerts` pour le worker de Hadil (version de l'API 1.1,
> `schema_version` des enregistrements inchangé). Le détail est dans `docs/pr_taxonomy.md`. Tu
> es d'accord pour que j'ouvre la PR vers develop ?

### 8. Exemple d'alerte incohérent avec I5

`contracts/examples/alert.json` utilise `CAM-03` à Tunis, alors que les caméras réelles (I5)
sont celles de HPWREN en Californie. Avec le vrai fichier des caméras, l'alerte d'exemple
pointe une caméra qui n'existe pas.

> Petit point sur `contracts/examples/alert.json` : il utilise `CAM-03` (Tunis), qui n'est pas
> dans `cameras.json`. On le remplace par une caméra FIgLib (par exemple `69bravo-e-mobo-c`,
> avec une position cohérente) ? Ça touche aux contrats, donc il faut notre accord à trois.

### 9. Nom de ma branche dans les docs partagées

Le README, `docs/architecture.md`, `docs/contributing.md` et le modèle de PR citent
`feature/frame-detection-app`, qui n'existe pas.

> Les docs partagées citent `feature/frame-detection-app` pour moi, alors que mes branches sont
> `feature/frame-detection-data` et `feature/frame-detection-persistence`. Je corrige ces
> lignes dans une PR de docs, ça vous va ?
