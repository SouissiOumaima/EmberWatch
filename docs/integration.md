# Session d'intégration sur le PC de Hadil

But : rejouer une séquence FIgLib test avec le worker de Hadil (M3) et suivre toute la chaîne :
**séquence rejouée → alerte → confirmation ou rejet → position → prévision**, avec les conteneurs
`docker compose` (base PostGIS, API, tableau de bord, worker).

Durée prévue : 1 h, dont 20 min de préparation. Une personne tape les commandes, une autre
coche les résultats attendus.

## 0. Prérequis (la veille)

| Élément | Où | Vérification |
|---|---|---|
| Docker Desktop démarré | PC de Hadil | `docker info` sans erreur |
| Au moins 15 Go libres sur le disque de Docker | | Un disque plein fait tomber le moteur Docker en erreur 500 (cas du PC de Wiem ; notes personnelles, hors dépôt) |
| Ports libres : 5432, 8000, 5173 | | `netstat -ano \| findstr ":5432 :8000 :5173"` ne doit rien renvoyer. Un PostgreSQL Windows sur 5432 doit être arrêté pendant la session |
| Images FIgLib test prétraitées | `data/interim/figlib_1040x1856/<séquence>/` | `python scripts/temporal_detection/download_figlib.py --only <séquences> --preprocess` si elles manquent |
| Modèle et règle d'alerte de la démo | `models/baseline_best.pt`, `models/alert_rules.json`, `models/onnx/` (`encoder.onnx`, `m3.onnx`) | Présents (montés dans le conteneur du worker) ; configuration de la fiche du modèle M3 |
| Fichier des caméras (I5) | `src/emberwatch/geolocation/cameras.json` | Présent dans le dépôt |
| Prévision d'Oumaima (I6) | `data/forecasts/<id>.json` et le GeoTIFF nommé par son champ `raster` (relatif à `data/`) | Facultatif : sans fichier, la couche « probabilité » est simplement absente |

## 1. État des branches (18 décembre)

Sont déjà dans `develop` : le pipeline D-Fire (#17), la correction PostGIS (#21), le worker de Hadil
(#20, puis #29 pour la règle calibrée et ONNX), `locate()` et les prévisions d'Oumaima (#22, #26),
les corrections de relecture de M2 (#33), puis le tableau de bord, `/cameras` et les rasters des
prévisions (#34).
Restent à fusionner : **#35** (`feature/m4-taxonomy-v2`, taxonomie M4 et `POST /alerts`,
**indispensable au worker**, qui reçoit sinon `405` ; accord d'Oumaima requis sur `contracts/`) et
**#36** de Hadil (`fix/worker-evidence-frames`, 4 images de preuve par alerte).

Si elles ne sont pas fusionnées à temps, faire une branche d'intégration **locale, jamais
poussée** :

```
git fetch origin
git switch -c integration-locale origin/develop
git merge --no-ff origin/feature/m4-taxonomy-v2
git merge --no-ff origin/fix/worker-evidence-frames
python -m pytest tests -q
```

## 2. Choisir le stockage des alertes

`docker-compose.yml` ne transmet pas `ALERTS_BACKEND` au backend : sans réglage, l'API garde les
alertes **en mémoire** (perdues au redémarrage, sans journal d'audit). Pour tester PostGIS,
créer à la racine un fichier `docker-compose.override.yml` **local, non commité** :

```yaml
services:
  backend:
    environment:
      ALERTS_BACKEND: postgres
```

Variables utiles (dans le shell ou un fichier `.env` local) :

| Variable | Défaut | Rôle |
|---|---|---|
| `API_PORT` | `8000` | Port de l'API sur le PC |
| `FRONTEND_PORT` | `5173` | Port du tableau de bord |
| `WORKER_CAMERAS` | `3` | Nombre de séquences rejouées par le worker |
| `WORKER_SPEED` | `20` | Accélération du rejeu (20 = 20 fois plus vite que le réel) |
| `ALERTS_BACKEND` | `memory` | `postgres` via l'override ci-dessus |

## 3. Déroulé et ce qu'on doit voir

### Étape A : base PostGIS

```
docker compose up -d db
docker compose ps
```

Attendu : `db` à l'état `healthy` en moins d'une minute.

### Étape B : API et tableau de bord

```
docker compose up -d --build backend frontend
curl http://localhost:8000/health
curl http://localhost:8000/cameras
```

Attendu : `{"status": "ok", "version": "0.1.0"}` ; la liste des caméras (123 dans le fichier I5
actuel). Ouvrir `http://localhost:5173` : la carte s'affiche, l'indicateur de connexion passe à
**Live**.

### Étape C : séquence rejouée → alerte

```
docker compose --profile demo up worker
```

(Pour d'autres valeurs : `WORKER_CAMERAS=1 WORKER_SPEED=60 docker compose --profile demo up worker`
en bash, ou `$env:WORKER_SPEED=60` avant la commande en PowerShell.)

Attendu :
- dans les logs du worker, les images traitées puis une ligne d'alerte publiée (réponse `201`) ;
- dans le tableau de bord, **sans recharger**, une nouvelle alerte « en attente » en haut de la
  liste, en moins de 10 s après la ligne du worker (exigence du cahier des charges) ;
- dans le panneau de l'alerte : confiance, modèle (`M3`, et `M5: locate:...` pour la position),
  noms des images de preuve. Les images elles-mêmes ne s'affichent que si le tableau de bord
  connaît leur adresse (`VITE_EVIDENCE_BASE_URL`, non prévu dans l'image Docker) : en conteneur,
  seuls leurs noms apparaissent, c'est normal.

### Étape D : confirmation ou rejet

Dans le panneau : **Confirmer**, ou **Rejeter** en choisissant un motif M4 (par exemple
`fog_low_cloud`). Le rejet est impossible sans motif.

Attendu : le statut change dans la liste chez tous les navigateurs ouverts (diffusion WebSocket).
Avec PostGIS, vérifier le journal d'audit :

```
docker compose exec db psql -U emberwatch -d emberwatch -c "select alert_id, decision, reason_code, reason, decided_at from alert_decisions order by decided_at desc limit 5;"
```

Une seconde décision sur la même alerte doit être refusée (`409`).

### Étape E : position

Attendu : sur la carte, un point et un cercle d'incertitude autour de la position renvoyée par
`locate()` ; la méthode (par exemple « Ray / terrain intersection ») et l'incertitude en km dans
le panneau. Sans les dalles du MNT dans `data/raw/dem` (ou dans `$EMBERWATCH_DEM_DIR`), `locate()` renvoie la position de la caméra, ± 10 km (méthode `CAMERA_POSITION`).

### Étape F : prévision

```
curl http://localhost:8000/forecasts
curl "http://localhost:8000/forecasts/<forecast_id>/raster"
```

Attendu : la prévision d'Oumaima listée ; dans le tableau de bord, la couche de probabilité
affichée sur la carte avec sa légende. Sans fichier I6, « Probability layer not available. ».

### Étape G : reconnexion

```
docker compose restart backend
```

Attendu : l'indicateur passe à **Reconnexion**, puis revient à **Live** sans recharger la
page ; la liste des alertes est rechargée.

## 4. Si une étape échoue

| Symptôme | Cause probable | Que faire |
|---|---|---|
| `docker info` : erreur 500 | Moteur Docker arrêté, souvent disque plein | Libérer de la place, quitter Docker Desktop, `wsl --shutdown`, relancer (détails : notes personnelles, hors dépôt) |
| `db` ne démarre pas : port 5432 occupé | PostgreSQL installé sous Windows | L'arrêter (`Stop-Service postgresql-x64-17` en administrateur) ou changer le port publié dans l'override |
| Le backend redémarre en boucle avec `ALERTS_BACKEND=postgres` | Branche antérieure à la correction PostGIS (#21) | Partir de `develop` à jour, ou revenir au stockage en mémoire |
| Le worker s'arrête sur `405 Method Not Allowed` | `POST /alerts` absente | Fusionner la #35 (`feature/m4-taxonomy-v2`), ou utiliser la branche locale de la section 1 |
| Le worker s'arrête sur `TimeoutError` | Correctif de la PR #20 absent | Appliquer la correction de la relecture de la PR #20 (notes personnelles, hors dépôt), ou relancer le worker (le même `alert_id` renvoie `200`, sans doublon) |
| `422` sur `POST /alerts` | Alerte non conforme à `alert.schema.json` | Lire le détail de la réponse ; c'est un bogue du worker, il n'est pas réessayé |
| L'alerte n'apparaît pas dans le tableau de bord | WebSocket coupé, ou tableau de bord en mode démo | Indicateur **Live** ? Sinon recharger ; vérifier que l'image a été construite avec `VITE_USE_MOCKS=false` (défaut du Dockerfile) |
| Aucune alerte après toute la séquence | Seuil M3 non atteint sur ces séquences | Choisir d'autres séquences (`--sequences` du worker) ou une séquence de `docs/demo.md` |
| Pas de couche de prévision | Fichier I6 absent ou GeoTIFF hors EPSG:4326 | `curl .../raster` : `404` = fichier absent, `422` = format non pris en charge |

## 5. Plan B si Docker ne marche pas

Tout tourne aussi sans Docker, en stockage mémoire. Sous Windows, utiliser `127.0.0.1` plutôt que
`localhost` : `localhost` essaie d'abord IPv6 et ajoute environ 2 s à chaque requête du worker.


```
uvicorn backend.app.main:app --port 8000
cd frontend; $env:VITE_USE_MOCKS="false"; npm run dev
python -m backend.app.workers.inference_worker --frames-root data/interim/figlib_1040x1856 --encoder models/baseline_best.pt --alert-rule models/alert_rules.json --onnx models/onnx --cameras 10 --speed 2 --api-url http://127.0.0.1:8000 --dated-calibrations
```

`--dated-calibrations` applique le cap et l'inclinaison du jour aux séquences listées dans
`src/emberwatch/geolocation/camera_calibrations.json` (membre 3, PR #44). Aujourd'hui, seule
Whittier (2017, `syp-n`) y figure : sans cette option, son alerte part plein nord (cap 0° de
`cameras.json`) et tombe à 8,1 km du point B (CAL FIRE : 10,0 km) ; avec, elle part au cap 22,43° et tombe à 3,6 km de B
(CAL FIRE : 2,5 km), sur la crête proche (la boîte est une tuile entière, voir le chapitre M3, section 9). Ces distances
supposent les dalles du MNT dans `data/raw/dem`. Les autres caméras gardent `cameras.json`. Le rapport du rejeu liste les séquences étalonnées (`dated_calibrations`).

Pour la vidéo, Whittier seule :

```
python -m backend.app.workers.inference_worker --frames-root data/interim/figlib_1040x1856 --encoder models/baseline_best.pt --alert-rule models/alert_rules.json --onnx models/onnx --sequences 20170708_Whittier_syp-n-mobo-c --speed 60 --api-url http://127.0.0.1:8000 --dated-calibrations --alert-time image --report data/interim/whittier_report.json
```

`--alert-time image` donne à l'alerte l'heure de l'image qui l'a déclenchée (l'heure du feu
enregistré, 8 juillet 2017), comme la démo du membre 2. Par défaut (`replay`), c'est l'heure du
rejeu, comme pour une caméra en direct : c'est ce que mesure le test à 10 caméras.

Ou la démo M2 de Wiem, autonome : `python scripts/frame_detection/demo_replay.py` (voir
`docs/demo.md`).
