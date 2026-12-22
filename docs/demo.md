# Démo de soutenance : de l'image FIgLib à l'alerte dans le tableau de bord

La plateforme s'appelle **Saher** (« Saher — veille sur nos forêts de jour ; la nuit, la détection est suspendue ») : c'est la
plateforme du projet EmberWatch.

La démo rejoue des séquences FIgLib **test** image par image. Chaque image passe dans YOLO + SAHI,
puis dans la règle de persistance figée sur val (2 sur les 5 dernières images, score ≥ 0,1534).
Au déclenchement, l'alerte (contrat I3) est enregistrée par le backend en mode mémoire et poussée
au tableau de bord par WebSocket : elle apparaît sans recharger la page, avec ses 4 images de
preuve et la position renvoyée par `locate()` d'Oumaima.

Depuis la PR #22, `locate()` n'est plus un bouchon : c'est la version finale du membre 3. Elle
intersecte le rayon de visée du bas de la boîte avec le modèle numérique de terrain (méthode
`DEM_RAY`) si les dalles du MNT sont dans `data/raw/dem` (ou dans `$EMBERWATCH_DEM_DIR`). Sinon,
elle renvoie la position de la caméra avec une incertitude de ± 10 km, doublée si l'orientation
de la caméra est incertaine (méthode `CAMERA_POSITION`, affichée « Position de la caméra seulement ») [src/emberwatch/geolocation/locate.py].
**La vidéo actuelle de la démo a été enregistrée sans MNT** : ses alertes montrent donc la
position de la caméra, ± 10 km.

Le script est [scripts/frame_detection/demo_replay.py](../scripts/frame_detection/demo_replay.py).
Il lance dans un seul processus l'API (port 8000, mode mémoire, sans l'alerte d'exemple) et un
petit serveur des images FIgLib (port 8001), qui sert les images de preuve.

## Prérequis (à vérifier la veille)

| Élément | Emplacement | Vérification |
|---|---|---|
| Les 3 séquences de la démo | `data/interim/figlib_1040x1856/<séquence>/` | `ls data/interim/figlib_1040x1856 \| grep -E "syp-w\|HendersonFire\|20180728_FIRE_rm-w"` |
| Poids M2 | `runs/frame_detection/yolov8s_smoke-2/weights/best.pt` | fichier présent |
| Règle figée sur val | `data/processed/frame_detection/persistence_selection.json` | `k = 2`, `n = 5`, `threshold = 0.1534` |
| Cache des détections (secours sans GPU) | `data/interim/frame_detection/figlib_detections_test.csv` | fichier présent |
| Dépendances du frontend | `frontend/node_modules` | `cd frontend; npm install` une fois |
| MNT (facultatif, pour une position calculée sur le terrain) | `data/raw/dem` | `python scripts/geolocation/download_dem.py --dry-run` (liste des dalles et tailles), puis sans `--dry-run` ; environ 650 Mio (683 Mo) d'après le chapitre M5 (`docs/rapport/m5_geolocalisation.md`) |
| Connexion Internet | | les fonds de carte viennent d'OpenStreetMap |

## Séquences choisies

Choisies dans le cache des détections de FIgLib test : la règle 2 sur 5 se déclenche après
l'ignition, sans aucune fausse alerte avant, et la fumée est nette (score maximal après
l'ignition ≥ 0,77).

| Séquence | Caméra | Délai ignition → alerte | Score de l'image qui déclenche |
|---|---|---|---|
| `20180718_FIRE_syp-w-mobo-c` | syp-w-mobo-c | 1,0 min | 0,417 |
| `20261015_HendersonFire_buff-s-mobo-c` | buff-s-mobo-c | 2,0 min | 0,585 |
| `20180728_FIRE_rm-w-mobo-c` | rm-w-mobo-c | 3,0 min | 0,646 |

Source : exécution réelle avec YOLO + SAHI sur GPU (RTX 3050), journal
`data/interim/frame_detection/demo_live_run.json` (hors Git), reproductible avec :

```
python scripts/frame_detection/demo_replay.py --exit-when-done --log data/interim/frame_detection/demo_live_run.json
```

Le mode `--cached` donne les mêmes délais (1, 2 et 3 min). Temps moyen par image en direct,
GPU libre (10 décembre) : 0,315 à 0,336 s (lecture de l'image + SAHI), donc le rythme d'une
image par seconde tient (`data/interim/frame_detection/demo_last_run.json`). Une première mesure
à 0,76-0,78 s avait été prise pendant que le GPU servait à un entraînement : elle ne vaut pas
pour une machine libre.

Le délai est compté depuis l'ignition **étiquetée** dans FIgLib. La fumée n'est pas toujours
visible dès cet instant ; ces trois séquences sont des cas favorables, choisis pour la démo, et
ne remplacent pas les métriques sur tout le split test (délai médian, fausses alertes par
caméra-jour : voir la fiche M2).

## Déroulé (environ 2 minutes)

**Terminal 1 : le tableau de bord** (PowerShell, depuis la racine du dépôt)

```powershell
cd frontend
$env:VITE_USE_MOCKS="false"
$env:VITE_API_URL="http://127.0.0.1:8000"
$env:VITE_EVIDENCE_BASE_URL="http://127.0.0.1:8001"
npm run dev
```

**Terminal 2 : le rejeu** (PowerShell, depuis la racine du dépôt)

```powershell
Remove-Item data\demo_soutenance_accounts.sqlite3 -ErrorAction SilentlyContinue  # base de démo seulement
$env:ACCOUNTS_DATABASE_URL="sqlite:///data/demo_soutenance_accounts.sqlite3"
python scripts/frame_detection/demo_replay.py --wait
```

Les deux premières lignes donnent à la démo une base de comptes neuve, séparée de
`data/accounts.sqlite3` (voir « Base de comptes de la soutenance » ci-dessous).

1. Attendre « Press Enter to start the replay. » dans le terminal 2 (chargement du modèle :
   quelques secondes).
2. Ouvrir http://localhost:5173 (page d'accueil), cliquer sur « Accéder à la plateforme » et se
   connecter avec un compte de démonstration (ci-dessous, absent de l'écran de connexion). Le tableau de bord indique **En direct**
   et la file d'alertes est vide.
3. Appuyer sur Entrée dans le terminal 2. Chaque séquence démarre 10 minutes avant l'ignition, à
   une image par seconde (une minute de caméra par seconde). Le terminal affiche, pour chaque
   image, son heure par rapport à l'ignition, son score et le nombre d'images positives sur les
   5 dernières.
4. Au déclenchement (« ALERT »), l'alerte apparaît dans le tableau de bord sans recharger la page :
   carte dans la file d'alertes, point qui pulse et cercle d'incertitude sur la carte, notification
   dans la page (avec un lien vers le détail), notification du navigateur et son discret
   (désactivable). « Voir le détail » ouvre le résumé, le time-lapse
   des 4 images de preuve avec la boîte de détection, et les boutons de décision.
5. Après 3 images de plus, la séquence suivante démarre (pause de 5 s). Durée par séquence :
   15 à 17 s.
6. À la fin, les serveurs restent ouverts : montrer la confirmation d'une alerte (touche `C`), puis
   le rejet d'une autre (touche `R`), qui exige un motif de la taxonomie M4, et son historique.
   Arrêter avec Ctrl+C.

Durée mesurée du rejeu complet des 3 séquences, chargement du modèle compris : 1 min 43 s.

## Comptes et pages de la plateforme

La plateforme (en français) demande une connexion. Les comptes sont stockés dans une base
(`ACCOUNTS_DATABASE_URL`, par défaut `data/accounts.sqlite3`, hors Git), mots de passe hachés avec
bcrypt [backend/app/alerts/accounts.py]. Sur une base vide, l'API crée deux comptes de
démonstration ; ils ne sont **pas** affichés à l'écran de connexion :

| Rôle | Identifiant | Mot de passe | Accès |
|---|---|---|---|
| Opérateur | `operateur` | `emberwatch-operateur` | Tableau de bord, alertes, caméras, Tunisie ; confirmer ou rejeter |
| Admin | `admin` | `emberwatch-admin` | En plus : analyse, labo du seuil, couverture, santé, journal d'audit, utilisateurs, caméras |

`EMBERWATCH_DEMO_ACCOUNTS=0` empêche leur création. **Hors démo, ces deux comptes ne doivent pas
rester actifs** : leurs mots de passe sont publics (ce fichier, `accounts.py`). La variable ne joue
qu'à la création de la base. **Base réelle** : lancer l'API avec `EMBERWATCH_DEMO_ACCOUNTS=0` (la
base démarre sans aucun compte), puis créer le premier admin sur le serveur, dans la base de
`ACCOUNTS_DATABASE_URL` :

```powershell
python -m backend.app.alerts.create_admin --name "Nom Prénom" --email nom@exemple.org
```

Le mot de passe est tapé deux fois, sans s'afficher (mêmes règles qu'à l'inscription) ; pour un
script, `--password-stdin` le lit sur l'entrée standard. Il n'est jamais écrit dans le code ni sur
la ligne de commande. Le compte est actif tout de suite, l'identifiant est l'e-mail, et la
création est notée au journal d'audit (« ligne de commande »). Cet admin valide ensuite les
inscriptions. Sur une base qui a déjà les comptes de démonstration : créer le vrai admin de la
même façon, puis désactiver `admin` et `operateur` dans **Utilisateurs**. Le mode sans serveur du tableau de bord
(`VITE_USE_MOCKS=true`) connaît les mêmes comptes.

**Base de comptes de la soutenance.** La base par défaut garde tous les comptes créés pendant
les essais (inscriptions de test, comptes personnels avec leur e-mail), et la page
**Utilisateurs** les montre. Pour la démo, pointer `ACCOUNTS_DATABASE_URL` vers un autre fichier,
supprimé avant chaque lancement : l'API le recrée avec les deux comptes de démonstration
seulement. La base par défaut n'est ni lue ni modifiée.

```powershell
Remove-Item data\demo_soutenance_accounts.sqlite3 -ErrorAction SilentlyContinue  # base de démo seulement
$env:ACCOUNTS_DATABASE_URL="sqlite:///data/demo_soutenance_accounts.sqlite3"
```

Vérifié le 22/12/2026 : avec cette base, **Utilisateurs** affiche 2 comptes (`admin`,
`operateur`), sans e-mail. Les missions terrain et le journal d'audit vivent dans la même base :
ils repartent aussi de zéro.

**Créer un compte** (`/inscription`) : nom, e-mail, mot de passe (au moins 10 caractères, une
lettre et un chiffre) et rôle demandé. Le compte reste **en attente** : la connexion est refusée
avec un message clair tant qu'un admin ne l'a pas validé dans **Utilisateurs** (valider avec le
rôle demandé ou un autre, refuser, désactiver, réactiver, changer le rôle). Un compte désactivé
est déconnecté aussitôt. Pour la soutenance : créer un compte, montrer le refus de connexion, le
valider avec `admin`, se connecter.

**Mot de passe oublié** (`/mot-de-passe-oublie`) : sans SMTP configuré, la page le dit (503) et
renvoie vers un administrateur, qui peut créer un lien depuis la fiche de l'utilisateur. Avec un
SMTP, l'API envoie un e-mail HTML aux couleurs de Saher : lien `/reinitialiser?jeton=…` à usage
unique, valable 30 minutes ; seule l'empreinte SHA-256 du jeton est gardée en base. La réponse
est la même que l'adresse existe ou non.

Configuration (variables d'environnement de l'API, à mettre dans un `.env` **jamais commité**) :

| Variable | Exemple | Rôle |
|---|---|---|
| `SMTP_HOST` | `smtp.gmail.com` | Active l'envoi (absent : 503 honnête) |
| `SMTP_PORT` | `587` | Port du serveur |
| `SMTP_SECURITY` | `starttls` | `starttls`, `ssl` (port 465) ou `none` (Mailpit) |
| `SMTP_USER` / `SMTP_PASSWORD` | adresse Gmail / mot de passe d'application | Identifiants (Gmail : compte avec validation en deux étapes, puis « Mots de passe des applications ») |
| `SMTP_FROM` | `Saher <adresse@gmail.com>` | Expéditeur |
| `PUBLIC_URL` | `http://192.168.1.20:5173` | Adresse de la plateforme mise dans les liens |

En développement, Mailpit montre les e-mails sans rien envoyer :
`docker run -d -p 1025:1025 -p 8025:8025 axllent/mailpit`, puis `SMTP_HOST=127.0.0.1`,
`SMTP_PORT=1025`, `SMTP_SECURITY=none`, et les e-mails sont lisibles sur http://localhost:8025.

**Mon profil** (clic sur l'avatar, en haut à droite) : photo recadrée en carré dans le navigateur
(JPEG ou PNG, 512 Ko au plus, gardée en 256 × 256 dans `PROFILE_PHOTOS_DIR`, par défaut
`data/profile_photos/`, hors Git), nom, e-mail, téléphone, organisation, mot de passe (l'ancien
est demandé).

Les jetons de session sont gardés en mémoire par l'API et perdus à son redémarrage (il suffit de
se reconnecter).

**Qui peut lire et décider les alertes.** Les routes de la plateforme (journal des décisions,
historique d'une alerte, chronologie du rejeu, mesure de latence) demandent toujours une session.
Le contrat I3 figé ne déclare pas d'authentification : `POST /alerts` (le worker) et `/ws/alerts`
restent ouverts. Avec `EMBERWATCH_REQUIRE_LOGIN=1`, lire les alertes (`GET /alerts`,
`GET /alerts/<id>`) et décider (`POST /alerts/<id>/decision`) demandent une session ; le rejeu de
démonstration met cette variable par défaut, et les tests de bout en bout aussi. Dans tous les
cas, une décision envoyée avec une session est signée par l'utilisateur connecté, pas par le nom
envoyé dans la requête, et une session invalide est refusée. La boîte de preuve et la
triangulation restent lisibles sans compte : la page terrain s'en sert avec son seul jeton.

| Page | Adresse |
|---|---|
| Accueil public | `/` |
| Connexion · Créer un compte · Mot de passe oublié | `/connexion` · `/inscription` · `/mot-de-passe-oublie` |
| Tableau de bord | `/plateforme` |
| Alertes (historique, filtres, détecteur, export CSV avec les modèles) | `/plateforme/alertes` |
| Détail d'une alerte · rapport imprimable | `/plateforme/alertes/<id>` · `/plateforme/alertes/<id>/rapport` |
| Caméras | `/plateforme/cameras` |
| Tunisie | `/plateforme/tunisie` |
| Missions terrain · Rejeu · Rapport de garde | `/plateforme/missions` · `/plateforme/rejeu` · `/plateforme/rapport-de-garde` |
| Mon profil | `/plateforme/profil` |
| Analyse · Labo du seuil · Couverture (admin) | `/plateforme/analyse` · `/plateforme/labo-seuil` · `/plateforme/couverture` |
| Santé du système · Journal d'audit · Utilisateurs (admin) | `/plateforme/sante` · `/plateforme/journal` · `/plateforme/utilisateurs` |
| Page terrain (sans compte, par jeton) · Nouveau mot de passe | `/terrain/<jeton>` · `/reinitialiser?jeton=…` |

Une mission ne revient jamais en arrière (créée → en route → sur place → maîtrisé ; une étape
peut être sautée). Les missions sont gardées dans la base des comptes, les alertes en mémoire :
après un redémarrage de l'API, une mission dont l'alerte n'existe plus l'indique, sans lien.
La fiche d'une alerte et la liste des alertes disent quel détecteur l'a produite (champ
`models` de l'alerte : M2, YOLO + SAHI, pour le rejeu de démonstration ; pour le worker du
membre 1, la valeur de la case M3 décide : « Référence ResNet-34 (1 image) » si elle commence par
`baseline-` (réglage de démo de la fiche du modèle M3, sans la tête M3), sinon « M3 temporel »).

**Visite guidée** : au premier login de chaque compte, des bulles montrent les zones de l'écran
(visite différente pour un opérateur et un admin). « Ne plus afficher » est coché par défaut ; on
la relance depuis **Aide et raccourcis** ou `Ctrl K` → « Relancer la visite guidée ».

**Mission terrain** : sur une alerte **confirmée**, « Envoyer une équipe » crée un lien expirant
(12 h) et son QR code. Le téléphone ouvre une page sans compte : carte, position (triangulée si
possible), images de preuve, bouton **Itinéraire** (Google Maps) et boutons **En route**,
**Sur place**, **Maîtrisé**. Chaque statut arrive en direct dans la salle (notification, page
Missions) et dans le journal d'audit. La page s'installe comme une application (PWA, icône
Saher).

**Tester la mission sur un vrai téléphone (même Wi-Fi)** : une seule adresse, celle du PC sur le
réseau (par exemple `http://192.168.1.20:5173`), règle tout :

| Variable | Où | Rôle |
|---|---|---|
| `PUBLIC_URL` | API (`demo_replay.py`, uvicorn) | ajoutée automatiquement à `CORS_ORIGINS` |
| `VITE_PUBLIC_URL` | site (Vite) | adresse mise dans le lien et le QR code de mission |
| `VITE_API_URL` | site | API, par exemple `http://192.168.1.20:8000` ; le WebSocket suit (`ws://…`). Sans valeur : hôte de la page, port 8000 |
| `VITE_EVIDENCE_BASE_URL` | site | `/__evidence` : les images passent par le serveur Vite (pas de port 8001 à ouvrir) |

```powershell
$ip = "192.168.1.20"   # adresse Wi-Fi du PC (ipconfig)
$env:PUBLIC_URL = "http://${ip}:5173"
python -u scripts/frame_detection/demo_replay.py --host 0.0.0.0 --wait
# autre terminal, dans frontend/
$env:VITE_USE_MOCKS = "false"; $env:VITE_PUBLIC_URL = "http://${ip}:5173"
$env:VITE_API_URL = "http://${ip}:8000"; $env:VITE_EVIDENCE_BASE_URL = "/__evidence"
npx vite --host 0.0.0.0 --port 5173
```

Le pare-feu Windows doit laisser entrer 5173 et 8000 sur le réseau privé (le profil du Wi-Fi doit
être « Privé »). Sans `VITE_PUBLIC_URL` et en ouvrant `localhost`, le lien n'est pas ouvrable par
le téléphone et la plateforme l'indique. Rien n'est déployé : le PC sert la page tant qu'il tourne.

**Triangulation** : quand deux caméras différentes ont une alerte à moins de 10 minutes
(`TRIANGULATION_WINDOW_MIN`), le détail de l'alerte croise leurs lignes de visée (cap I5 +
position de la boîte dans l'image + champ horizontal) et donne la position avec une ellipse à
95 %. Cette ellipse ne couvre que la largeur de la boîte, pas l'erreur de cap (le cap I5 n'est pas
vérifié), et la fiche de l'alerte le dit à côté ; sinon la position reste approximative à ± 10 km. Portée maximale :
`TRIANGULATION_MAX_RANGE_KM` (40 km par défaut).

Raccourcis clavier (aide : touche `?`) : `Ctrl K` palette de commandes (aller à une page, ouvrir
une alerte en attente, changer le thème), `[` replier ou déplier le menu, `C` confirmer, `R`
rejeter, flèches haut et bas pour la file d'alertes, flèches gauche et droite pour les images de
preuve, Entrée pour ouvrir le détail. Les animations s'arrêtent si le système demande de réduire
les animations.

### Rejeu avec des alertes en attente et une triangulation réelle

Le jeu de test FIgLib contient des feux vus par plusieurs caméras. Pour montrer à la fois des
alertes confirmées et des alertes en attente, et une vraie triangulation (feu du 27/07/2018 vu
par `wc-n`, `mg-w` et `bl-e`) :

```powershell
python scripts/frame_detection/demo_replay.py --pause 2 --sequence 20180718_FIRE_syp-w-mobo-c 20261015_HendersonFire_buff-s-mobo-c 20180728_FIRE_rm-w-mobo-c 20180727_FIRE_wc-n-mobo-c 20180727_FIRE_mg-w-mobo-c 20180727_FIRE_bl-e-mobo-c 20171010_FIRE_rm-e-mobo-c 20171010_FIRE_hp-n-mobo-c
```

L'API de démo garde les alertes en mémoire : à chaque redémarrage, les décisions sont perdues.
Confirmer à nouveau `syp-w`, `buff-s` et `rm-w` avec `operateur` pour retrouver les trois
confirmées de la démo ; les cinq autres restent en attente. La séquence `buff-s-mobo-c` est bien
datée de 2026 dans FIgLib (dossier `20261015_HendersonFire_buff-s-mobo-c`) : le détail de
l'alerte affiche la date de l'image d'origine, lue dans le nom du fichier.

### Couche de prévision (Oumaima)

La prévision de la démo est celle de l'Alisal Fire (`i6_calibrated_santa_barbara.zip`, voir
« Scénario de la vidéo d'équipe » plus bas) : ses deux fichiers vont dans `data/forecasts/`
(hors Git, `FORECASTS_DIR`). L'API la lit au démarrage ; la carte l'affiche dans la couche
« Prévision de propagation », autour de Santa Ynez Peak. L'ancienne prévision
(`i6_calibrated.zip`, `fire_25410483`, nord de la Californie) est rangée dans
`data/forecasts_archive/`. Saher montre donc l'Alisal Fire, alors que l'exemple d'export I6 du
chapitre M6 d'Oumaima est cet autre feu (`fire_25410483`, prévision du 15 août 2021)
[docs/rapport/m6_prevision.md].

## Options utiles

| Option | Effet |
|---|---|
| `--cached` | Pas de GPU : les détections viennent du cache de `predict_figlib.py` (mêmes boîtes, mêmes scores). Solution de secours si le GPU manque. |
| `--sequence <id> [...]` | Rejoue d'autres séquences de FIgLib test (les autres splits sont refusés, sauf avec `--allow-non-test`). |
| `--fps 2` | Rejeu deux fois plus rapide. |
| `--start-offset -300` | Commence 5 minutes avant l'ignition au lieu de 10. |
| `--after-alert -1` | Rejoue chaque séquence jusqu'au bout. |
| `--keep-example` | Garde l'alerte d'exemple de `contracts/examples/alert.json`. |

## Lancer aussi le worker du membre 1 à côté du rejeu M2

Le worker de Hadil ([backend/app/workers/inference_worker.py](../backend/app/workers/inference_worker.py),
PR #20 et #29) rejoue d'autres séquences FIgLib test comme des caméras en direct et publie ses
alertes par `POST /alerts` sur la même API que le rejeu M2. Ses alertes arrivent donc dans le
même tableau de bord. Ses images de preuve sont nommées par rapport à `--frames-root` : avec le
même dossier que la démo, le serveur d'images du port 8001 les affiche aussi.

Fichiers du membre 1, hors Git, à lui demander :

| Fichier | Rôle | Produit par |
|---|---|---|
| `models/baseline_best.pt` | encodeur de la référence | entraînement du membre 1 |
| `reports/temporal_detection/alert_rule/alert_rules.json` | règle d'alerte calibrée (lot 1.7) | `python -m emberwatch.temporal_detection.calibrate_alert_rule` |
| `models/onnx/` | graphes ONNX (lot 1.9) | `python -m emberwatch.temporal_detection.export_onnx --encoder models/baseline_best.pt --out models/onnx` |

Dépendances : `python -m pip install -r requirements/temporal_detection.txt` (ONNX Runtime ;
`timm` n'est chargé que sans `--onnx`).

**Terminal 3 : le worker** (après « Press Enter to start the replay. » dans le terminal 2, qui a
déjà démarré l'API sur le port 8000)

```powershell
python -m backend.app.workers.inference_worker --frames-root data/interim/figlib_1040x1856 --encoder models/baseline_best.pt --alert-rule reports/temporal_detection/alert_rule/alert_rules.json --onnx models/onnx --cameras 3 --speed 60 --api-url http://127.0.0.1:8000 --report data/interim/worker_replay_report.json
```

- `--speed 60` : une minute d'enregistrement par seconde, le même rythme que le rejeu M2.
- La règle utilisée est le point de fonctionnement `best_f1` du modèle `baseline` dans
  `alert_rules.json`. `--operating-point fa_le_5_per_day` en choisit un autre.
- `--int8` utilise les graphes INT8 (`encoder_int8.onnx`), s'ils ont été exportés.
- Avec M3 : ajouter `--m3 models/m3_t5_best.pt`. La règle par défaut devient celle du modèle
  `m3_t5`, et `models/onnx/` doit contenir `m3.onnx`.
- `--report` garde le rapport du rejeu hors de Git (par défaut, `replay_report.json` à la racine
  du dépôt).

**Essai réel du 22 décembre (Whittier, une séquence).** Les poids de Hadil (`baseline_best.pt`,
`m3_t5_best.pt`, `onnx/encoder.onnx`, `onnx/m3.onnx`, SHA-256 vérifiées) étaient dans `models/`
(ignoré par Git). `alert_rules.json` n'ayant pas été transmis, chaque règle a été écrite dans un
fichier `AlertRuleConfig` d'après les paramètres publiés au chapitre M3 (section 5), hors Git :

```powershell
# data/interim/essai_m3/rule_baseline_best_f1.json
# {"k": 2, "n": 4, "on_probability": 0.75, "off_probability": 0.55, "rearm": null, "calibration_a": 0.869, "calibration_b": 0.376}
# data/interim/essai_m3/rule_m3_t5_best_f1.json
# {"k": 3, "n": 4, "on_probability": 0.525, "off_probability": 0.325, "rearm": null, "calibration_a": 0.454, "calibration_b": -0.191}

# Terminal 1 : API + images, sans appuyer sur Entrée (pas de rejeu M2)
$env:ACCOUNTS_DATABASE_URL="sqlite:///data/demo_soutenance_accounts.sqlite3"
python -u scripts/frame_detection/demo_replay.py --wait --cached --dated-calibrations --sequence 20170708_Whittier_syp-n-mobo-c
# Terminal 3, modèle de référence (modèle de la démo de Hadil), puis M3 temporel
python -m backend.app.workers.inference_worker --frames-root data/interim/figlib_1040x1856 --encoder models/baseline_best.pt --alert-rule data/interim/essai_m3/rule_baseline_best_f1.json --onnx models/onnx --sequences 20170708_Whittier_syp-n-mobo-c --speed 20 --api-url http://127.0.0.1:8000 --dated-calibrations --watch-dashboard --report data/interim/essai_m3/report_ref_1image_v20.json
python -m backend.app.workers.inference_worker --frames-root data/interim/figlib_1040x1856 --encoder models/baseline_best.pt --m3 models/m3_t5_best.pt --alert-rule data/interim/essai_m3/rule_m3_t5_best_f1.json --onnx models/onnx --sequences 20170708_Whittier_syp-n-mobo-c --speed 20 --api-url http://127.0.0.1:8000 --dated-calibrations --watch-dashboard --report data/interim/essai_m3/report_m3_temporel_v20.json
```

Résultat : alerte de référence à +360 s (comme dans le test de Hadil), ± 1,2 km, « Worker · réf.
1 image » (libellé de l'époque, devenu « Référence ResNet-34 (1 image) ») ; alerte M3 à +420 s,
position de la caméra ± 10 km, « M3 · temporel » (devenu « M3 temporel ») ; les deux reçues
en direct, décidées par l'opérateur et inscrites au journal (rapport, section 6). **Vitesse 20 et
pas 60** : sur ce PC, une image prend environ 1,2 s (référence) à 1,6 s (M3) ; à la vitesse 60, le
worker saute les images en retard (12 sur 81 lors d'un premier essai), ce qui décale l'alerte.
Si le PC est chargé, passer M3 à la vitesse 10 : le résumé du worker indique les images sautées
(`frames {'late': …}`), et seul un passage sans image sautée avant l'alerte compte.

**Second essai, avec l'heure de l'image (22 décembre au soir).** Mêmes commandes, avec
`--alert-time image` (PR #52, fusionnée) ajouté aux deux commandes du worker. Résultat : référence
à +360 s, affichée 08/07/2017 à 20:43 UTC (heure de l'image), boîte [1350,6 ; 818,0 ; 1721,4 ;
1147,6] avec `models.M3 = baseline-resnet34-onnx@0.1` : c'est la boîte du test de Whittier du
chapitre M5, donc celle du modèle de référence ResNet-34 ; M3 temporel (vitesse 10) à +420 s,
affiché 08/07/2017 à 20:44 UTC, position de la caméra (± 10 km). Saher nomme le détecteur d'après
la valeur de la case `M3`, pas d'après son nom : « Référence ResNet-34 (1 image) » ou « M3
temporel ».

**Caméras en mode dégradé dans la page Santé.** Le worker signale une caméra dégradée (image
absente, trop sombre, uniforme, trou, vue déplacée, retard ; PR #38) et, avec
`--status-file data/interim/worker_status.json`, écrit l'état courant dans ce fichier. Démarrer
l'API avec `$env:WORKER_STATUS_FILE = "data/interim/worker_status.json"` : la page Santé
(Administration) lit le fichier à chaque rafraîchissement et liste les caméras dégradées, leur
motif et depuis quand. Sans la variable, ou tant que le worker n'a pas écrit le fichier, la page
le dit, sans rien afficher d'autre.

## Vidéo de soutenance

Le test [frontend/e2e/demo_video.spec.js](../frontend/e2e/demo_video.spec.js) enregistre la vidéo :
rejeu, alerte reçue en direct, preuves et incertitude, rejet avec un motif M4, reconnexion après
un redémarrage du backend, puis une seconde alerte. Il ne se lance qu'à la demande et demande
ffmpeg (`npx playwright install ffmpeg`, une fois) :

```powershell
cd frontend
$env:RECORD_VIDEO="1"; $env:DEMO_CACHED="1"; npx playwright test e2e/demo_video.spec.js
```

La vidéo est écrite dans `data/interim/video/demo_emberwatch.webm` (hors Git). Sans MNT dans
`data/raw/dem`, elle montre la position de la caméra, ± 10 km.

### Scénario de la vidéo d'équipe : Santa Ynez Peak et l'Alisal Fire

**Le scénario : « Whittier 2017 (détection) / Alisal 2021 (prévision) ».** La carte mélange deux
feux différents, et l'écran le dit (légende de la carte) :

- **détection** : le rejeu de la séquence FIgLib `20170708_Whittier_syp-n-mobo-c` (caméra syp-n),
  vraie alerte M2 ;
- **prévision** : la prévision calibrée d'Oumaima pour l'**Alisal Fire** (`fire_25639187`, pour le
  2021-10-13, modèle `convlstm-spread@convlstm-v1-cal`), affichée dans la couche « Prévision de
  propagation ». 2021 est l'année de test de son pli 1 : le modèle n'a pas vu ce feu. Ce feu est
  un choix de démo, pour sa proximité avec Santa Ynez Peak : la prévision de ce jour-là n'a pas été
  évaluée à part, et la démo ne lui attribue aucune mesure de qualité.

FIgLib ne contient aucune image de l'Alisal Fire (ni `contracts/figlib_splits.csv`, ni l'index
FIgLib en ligne), et l'archive HPWREN n'était pas accessible (20 décembre 2026) : ce feu n'est
**jamais présenté comme une détection**.

| Élément | Valeur | Source |
|---|---|---|
| Origine de l'Alisal Fire | 34,553 N, −120,136 ; départ 2021-10-11 21:30:12 UTC (14 h 30, heure du Pacifique) ; 16 970 acres | CAL FIRE (page de l'incident et API des incidents) |
| Distance depuis Santa Ynez Peak | 14,71 km, azimut 281,3° ; dans le champ de **syp-w**, pas de syp-n | `python scripts/frame_detection/alisal_scenario.py` (`cameras.json` nominal) |
| Prévision | raster 287 × 293 cellules (≈ 375 m), probabilité max 0,937 ; grille de la carte 64 × 64, max 0,818 | `README.txt` d'Oumaima, relu avec `backend/app/forecasts/raster.py` |

**Installer la prévision** (hors Git) : décompresser `i6_calibrated_santa_barbara.zip` et mettre
`fire_25639187_2021-10-13_forecast.json` et `fire_25639187_2021-10-13_prob.tif` dans
`data/forecasts/` (`FORECASTS_DIR`). Retirer de ce dossier les autres prévisions pour que la carte
ne montre que celle-ci (l'ancienne, `fire_25410483`, est rangée dans `data/forecasts_archive/`).
L'API lit le dossier au démarrage.

**Rejeu à lancer pour la vidéo** :

```powershell
Remove-Item data\demo_soutenance_accounts.sqlite3 -ErrorAction SilentlyContinue  # base de démo seulement
$env:ACCOUNTS_DATABASE_URL="sqlite:///data/demo_soutenance_accounts.sqlite3"
python -u scripts/frame_detection/demo_replay.py --wait --dated-calibrations --sequence 20170708_Whittier_syp-n-mobo-c
```

`--dated-calibrations` applique le cap et l'inclinaison mesurés par Oumaima pour cette séquence
(22,43° et −10,19° au lieu de 0° et 0°, PR #44), comme l'option du même nom du worker de Hadil
(PR #46). L'alerte YOLO se déclenche à +4 min (image `1499546503_+00240.jpg`) et tombe à
34,5627 N, −119,9581 (± 724 m avec les détections en cache, ± 725 m en direct sur GPU, `DEM_RAY`),
à 4,4 km de la caméra ; sans l'option, la même alerte
est placée à 18 km au nord. La fiche de l'alerte affiche, sous la position :

> « Caméra calibrée sur le relief. Boîte YOLO (+4 min) : 0,67 km du point B (Wikipédia) ; tuile du modèle de référence (ResNet-34), à +6 min : 3,6 km. Une seule séquence : une illustration, pas une mesure de précision. »

Les deux chiffres viennent du chapitre M5 (test de Whittier), avec le même étalonnage. Le
**chiffre principal** de ce chapitre est l'erreur par rapport au point B (position Wikipédia) de
la tuile du modèle de référence (ResNet-34), à +6 min : **8,1 km** avec les paramètres nominaux de la caméra,
**3,6 km** après étalonnage. La boîte YOLO de Saher (+240 s, 273 × 95 px) tombe à 0,67 km de B :
c'est **hors protocole, pas une précision**. La phrase n'est affichée que pour cette alerte, à
cette position. L'incertitude vient de `locate()` : 724,3 m avec les détections en cache (mode
maquette, `build_demo_mocks.py`), 724,9 m en direct sur GPU, affichés ± 724 m et ± 725 m
(vérifié le 22 décembre).

**Crédit des images.** Les images de preuve sont des images FIgLib (CC BY-NC 4.0) : la plateforme
affiche sous chacune « Data courtesy of HPWREN, University of California San Diego
(https://www.hpwren.ucsd.edu/) » ; la vidéo et les slides doivent le garder visible. HPWREN demande
aussi, dans toute publication, la phrase reprise dans le rapport : « HPWREN data are not intended
to be used as a decision-making tool, or as a replacement for such tools. » Elle accompagne le
crédit dans les slides et au générique de la vidéo.

**Mode maquette.** Sans API (`VITE_USE_MOCKS=true`), le tableau de bord montre le même scénario :
caméras syp-n et syp-w, l'alerte Whittier produite par le vrai pipeline (détections M2 en cache,
règle 2 sur 5, calibration datée, `locate()` avec le MNT) et la grille de la prévision Alisal,
calculée par le lecteur de raster de l'API ; tout est recalculé par
`python scripts/frame_detection/build_demo_mocks.py`. Les anciennes caméras tunisiennes CAM-01 à
CAM-07 ne restent que dans l'exemple du contrat (`contracts/examples/`, non modifié) ; sur
l'accueil, l'illustration de la Tunisie porte la mention « Caméras simulées ».

**Autres caméras syp.** Les séquences syp-w (`20180718_FIRE`, `20180720_FIRE`,
`20200614_DrumCanyon`) restent à la position de la caméra, ± 10 km : avec l'inclinaison nominale
de 0°, le bas de la fumée est au-dessus de l'horizon et le rayon ne touche pas le sol (syp-w n'a
pas de calibration datée).

## Vérification automatique

Le test Playwright [frontend/e2e/demo.spec.js](../frontend/e2e/demo.spec.js) lance le rejeu en
mode `--cached`, se connecte, attend l'état **En direct**, puis démarre le rejeu : l'alerte
ne peut donc arriver que par WebSocket. Il vérifie la carte de l'alerte (caméra, statut, 4 images
de preuve chargées, position grossière) et le délai de 1,0 min.

```
cd frontend
npx playwright test e2e/demo.spec.js
```

Les tests de bout en bout n'ont pas besoin d'Internet : les tuiles de la carte sont remplacées
par une tuile grise unie, et toute autre requête externe est refusée
([frontend/e2e/helpers.js](../frontend/e2e/helpers.js)). Seule la vidéo
(`demo_video.spec.js`) garde le vrai fond de carte.

Captures (hors Git) dans `data/interim/screenshots/` : `08_demo_avant_alerte.png`,
`09_demo_alerte_recue.png` et `10_demo_carte_alerte.png`.

## En cas de problème

- **« address already in use »** : un autre backend tourne sur le port 8000. L'arrêter, ou
  lancer avec `--port 8010 --evidence-port 8011` et adapter `VITE_API_URL` et
  `VITE_EVIDENCE_BASE_URL`.
- **L'indicateur reste sur « Reconnexion »** : le script n'est pas lancé, ou le frontend vise un
  autre port que celui de l'API (vérifier `VITE_API_URL`).
- **Images de preuve affichées comme simples noms** : `VITE_EVIDENCE_BASE_URL` n'était pas
  défini au lancement de `npm run dev` (les variables `VITE_` sont lues au démarrage).
- **Carte grise** : pas de connexion Internet (fonds OpenStreetMap). Le reste de la démo marche.
- **Pas de GPU, ou GPU occupé** : ajouter `--cached`.
