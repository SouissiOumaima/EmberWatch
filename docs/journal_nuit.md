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
| 0. Enquête équipe | Fait | (avec ce journal) | `docs/etat_equipe.md` |
| 1. Lot 2.8 (téléchargement + minage) | En cours | fef79f8 | Code du minage, de la page de revue et tests commités. Le téléchargement des 120 séquences train tourne (garde-fou à 1 Go). |
| 2. docs/api.md | Fait | c3fc1b4 | Exemples capturés sur le backend en mémoire |
| 3. Test Playwright | À faire | | |
| 4. Route /cameras | À faire | | I5 = `src/emberwatch/geolocation/cameras.json` (develop) |
| 5. Routeur raster des prévisions | À faire | | Le JSON I6 est défini, le contenu du GeoTIFF ne l'est pas |
| 6. Test PostGIS | Non fait (condition) | | Moteur Docker arrêté |
| 7. false_alarms.py | À faire | | |
| 8. Rapport | Écrit en partie | | |
| 9. Plan des slides | À faire | | |
| 10. Intégration équipe | À faire | | |
| 11. Guide A à Z | À faire | | |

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
