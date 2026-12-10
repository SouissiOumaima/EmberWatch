# Ce que je dois encore demander à l'équipe

Tiré de `docs/etat_equipe.md` (enquête du 10 décembre). Seulement ce qui manque vraiment, avec
un message court prêt à envoyer pour chaque point.

## Hadil

### 1. Prédictions M3 sur FIgLib test et val (I4), pour la comparaison M4

`train_m3.py` écrit `predictions_test.csv` et `predictions_val.csv` au format I4, mais aucun
fichier ne m'a été envoyé. Le script de comparaison est prêt (`scripts/frame_detection/compare_m2_m3.py`).

> Salut Hadil ! Pour la comparaison M2 / M3 (lot M4), tu peux m'envoyer `predictions_test.csv`
> et `predictions_val.csv` de ton meilleur run M3 (format I4) ? Dis-moi aussi la règle que tu
> appliques sur les scores (k = 2, n = 3 ?) et si ton seuil est choisi sur val. Je fixe le
> seuil de M3 sur ton fichier val, pas sur test. Mon script est prêt, il suffira de le lancer.

### 2. Comment le worker transmet les alertes au backend

Le contrat I3 n'a pas de route de création (`POST /alerts`), et `inference_worker.py` est encore
un bouchon. J'ai ajouté `backend/app/alerts/publish.py` : `publish_alert(alert)` enregistre et
diffuse l'alerte sur le WebSocket. Cela ne marche que si le worker tourne dans le processus de
l'API.

> Pour ton worker : comment veux-tu créer les alertes ? (a) Tu appelles directement
> `await publish_alert(alert)` (`backend/app/alerts/publish.py`), avec le worker lancé dans le
> processus de l'API. C'est prêt et testé. (b) Un `POST /alerts` dans `openapi.yaml`, si ton
> worker tourne dans un autre processus. Il faudrait alors notre accord à trois pour modifier
> le contrat, et je l'implémente avec la diffusion WebSocket. Tu préfères laquelle ?

### 3. Envoi de I4 (mes prédictions), avec sa SHA-256

C'est moi qui envoie ; je le note ici pour ne pas l'oublier.

> Voici `frame_predictions.csv` (I4, YOLO + SAHI + persistance 2 sur 5, FIgLib test,
> 5 611 lignes). `model_version` = `yolo-smoke-sahi-k2of5@0.1`, SHA-256 =
> `41b2b71fe4c50110d98d0646d46ec685738daea6e97848bdc06f5b6ef86d86c3`. La colonne `score` est
> déjà le score de persistance (2e plus grand score parmi les 5 dernières images) : n'ajoute pas
> de règle k sur n par-dessus. Le seuil choisi sur val est 0,1534.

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

> Pour `reason_code` (`openapi.yaml` et `ReasonCode`), je propose de remplacer la liste
> provisoire par la taxonomie M4 : cloud, fog_low_cloud, haze, dust, sun_glare,
> lens_obstruction, industrial_agricultural_smoke, vehicle_dust, other. Elle est déjà dans le
> frontend et dans `FalseAlarmCategory`, et testée. En attendant, le frontend envoie la valeur
> provisoire la plus proche et garde le code exact dans `reason`. On est d'accord pour modifier
> le contrat ?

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
