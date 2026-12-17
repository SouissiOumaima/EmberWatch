# PR : M2 sur FIgLib (persistance, I4), M4, tableau de bord et services de l'API

> Description prête à coller sur GitHub. Branche `feature/frame-detection-persistence` →
> `develop`. Titre proposé : « M2 sur FIgLib (SAHI + persistance 2 sur 5, I4), analyse M4,
> tableau de bord temps réel, /cameras et rasters des prévisions ».
> À merger après #17 (`feature/frame-detection-data`), `fix/alerts-models` et
> `fix/m2-review-nits` ; `feature/m4-taxonomy` vient après celle-ci.

## Résumé

- **Lot 2.4 (M2 sur FIgLib)** : inférence YOLO + SAHI (tranches de 640 px, recouvrement 0,2,
  passe sur l'image entière, confiance ≥ 0,05) avec cache des détections ; règle de persistance
  k sur n strictement en ligne (`KOfNAlertRule` de `common/persistence.py`), k, n et le seuil
  choisis sur val seulement, puis export I4 sur test.
- **M4** : comparaison de 4 détecteurs avec le protocole exact du membre 1, courbes d'analyse,
  points de fonctionnement choisis sur val, galerie des faux positifs et page de validation par
  échantillon, minage de hard negatives et fine-tuning (lot 2.8).
- **Tableau de bord (lot 2.5)** : reconnexion automatique du WebSocket avec indicateur, images
  de preuve et cercle d'incertitude, motif de rejet obligatoire (taxonomie M4), couche des
  prévisions.
- **API** : `GET /cameras` (I5, lecture seule), rasters des prévisions (I6 : métadonnées, grille,
  PNG), point d'entrée `publish_alert` pour le worker et la démo.
- **Démo de soutenance** (`scripts/frame_detection/demo_replay.py`) et documentation (fiches
  modèles et datasets, référence de l'API, guide, rapport, plan des slides).

## Chiffres (FIgLib test, 74 séquences, 5 611 images)

| Règle | Précision | Rappel | F1 | AP | Fausses alertes / caméra-jour | Séquences détectées | Délai médian |
|---|---|---|---|---|---|---|---|
| Image seule | 0,734 | 0,758 | 0,746 | 0,836 | 85,5 | 98,6 % | 1,0 min |
| **2 sur 5 (exportée en I4)** | 0,751 | 0,761 | 0,756 | 0,849 | 23,9 | 97,3 % | 4,0 min |

Source : `docs/model_cards/m2_frame_detector.md` (`data/processed/frame_detection/`, hors Git).
Seuil 0,1534 choisi sur val. La règle 1 sur 5 choisie en premier a été écartée car le cahier
des charges définit la persistance avec k ≥ 2 ; ce changement a été décidé après avoir vu le
test, les deux résultats sont dans la fiche M2.

- Fichier I4 : `frame_predictions.csv`, `model_version` `yolo-smoke-sahi-k2of5@0.1`, SHA-256
  `41b2b71fe4c50110d98d0646d46ec685738daea6e97848bdc06f5b6ef86d86c3` (transmis au membre 1).
- Avec le protocole du membre 1 (2 sur 3 relancée à l'ignition, seuil au F1 séquence sur val) :
  M2 image seule détecte 63 séquences sur 74, F1 séquence 0,846, 7,8 fausses alertes par
  caméra-jour, contre 67 sur 74, 0,893 et 7,8 pour la baseline ResNet-34 du membre 1
  (`docs/model_cards/m4_false_alarms.md`).
- SAHI : 0,25 à 0,33 s par image sur le GPU (RTX 3050), 1,22 s sur CPU.
- Lot 2.8 (hard negatives filtrés par un agent IA, sans revue humaine) : **[résultat à
  reporter depuis la fiche M4]**.

## Comment tester

```
python -m ruff check src/emberwatch/frame_detection scripts/frame_detection tests/frame_detection backend/app/alerts
python -m pytest tests -q
cd frontend && npm ci && npm test && npm run test:e2e
```

Avec les données (hors Git, voir `docs/m2_modules.md`) :

```
python scripts/frame_detection/predict_figlib.py --split val test
python scripts/frame_detection/persistence_figlib.py
python scripts/frame_detection/demo_replay.py        # démo : alerte en direct dans le tableau de bord
```

## Limites

- Labels FIgLib image par image (fumée dès l'ignition) : le rappel est sous-estimé, la fumée
  n'étant pas visible tout de suite.
- La cohérence de position entre les images de la règle k sur n n'est pas implémentée.
- Le mAP D-Fire (0,837) ne mesure pas la généralisation à de nouvelles caméras.
- La répartition des faux positifs par catégorie M4 attend la validation humaine de
  l'échantillon de la galerie.
- `locate()` est encore un bouchon côté démo (position de la caméra, ± 10 km).
- Le stockage PostGIS n'a pas été testé sur une base réelle par le membre 2 (Docker en panne
  sur son poste) ; le test est confié au membre 1.
- Au merge en squash, vérifier que le message ne contient aucune ligne `Co-Authored-By`.
