# Relecture de la PR #20 (worker de rejeu, lot 1.6) — brouillon

Brouillon de Wiem, à relire avant de le poster sur la PR. Relu le 10 décembre sur
`refs/pull/20/head` = `125f5fd` (« feat(worker): replay worker with streaming M3 detector, alert
publishing and latency report »), dans un worktree séparé, sans rien modifier sur la branche.

## Ce qui a été vérifié

- **Tests de la PR :** `python -m pytest tests/temporal_detection/test_alert_publisher.py
  tests/temporal_detection/test_online.py` → 10 réussis, 1 ignoré (`test_online.py` : `timm`
  n'est pas installé sur ma machine). Suite complète : 293 réussis, 5 ignorés. `ruff check` et
  `ruff format --check` sans remarque sur les fichiers de la PR.
- **Le worker contre le vrai `POST /alerts`** (backend de `feature/m4-taxonomy`, `ecf26e9`, en
  mode mémoire) : j'ai lancé `AlertPublisher` et `build_alert` de la PR contre l'API, avec une
  alerte complète construite par `build_alert` (caméra `rm-n-mobo-c` de I5 : `location`,
  `bearing_deg`, `elevation_deg`, `tiles`, 3 `evidence_frames`) :

  | Cas | Réponse de l'API | Retour du publisher |
  |---|---|---|
  | Première publication | 201 | `created` |
  | Même alerte renvoyée | 200 | `duplicate` |
  | Même `alert_id`, `confidence` différente | 409 | `conflict` |
  | Caméra absente de I5 (sans `location`) | 201 | `created` |
  | `confidence` = 1,7 | 422 | `ValueError` levée, pas de nouvel essai |

  L'API a bien gardé 3 alertes (pas de doublon), et l'alerte complète a été acceptée telle quelle
  par la validation du contrat.

## Points bloquants

1. **`POST /alerts` n'existe pas sur la base de la PR.** Sur `125f5fd` (comme sur develop),
   `backend/app/alerts/router.py` n'a que `GET /alerts`, `GET /alerts/{id}` et
   `POST /alerts/{id}/decision`. La route est sur `feature/m4-taxonomy`, sans PR pour l'instant
   (elle modifie `openapi.yaml`, il manque l'accord d'Oumaima). Sans elle, le premier envoi du
   worker reçoit un 405 : c'est un `HTTPError` < 500, donc il est relevé et le rejeu s'arrête.
   **À faire :** merger la PR `feature/m4-taxonomy` avant la #20, et l'indiquer dans la
   description de la #20.

2. **Une réponse trop lente n'est pas réessayée.** Si l'API enregistre l'alerte mais répond
   après `timeout_s`, `urlopen` lève `TimeoutError`, qui n'est **pas** une `URLError` : elle
   n'est pas attrapée, il n'y a pas de nouvel essai et le rejeu s'arrête. Vérifié avec un faux
   serveur qui répond après 2 s (`timeout_s=0.5`) : `TimeoutError: timed out` après un seul
   appel. C'est justement le cas pour lequel on a rendu la route idempotente (le nouvel essai
   recevrait 200). Même chose pour `ConnectionResetError` et `http.client.RemoteDisconnected`,
   qui ne sont pas non plus des `URLError`.
   **Proposition :**
   ```python
   except (urllib.error.URLError, TimeoutError, ConnectionError):
       if attempt == self.retries:
           raise
   ```
   (`HTTPError` est attrapée avant, donc l'ordre des `except` reste correct), avec un test du
   type « faux serveur lent, puis 200 au deuxième appel → `duplicate` ».

## Remarques non bloquantes

- **Un échec de publication arrête tout le rejeu.** Un 422, ou l'API injoignable après les
  essais, remonte hors de `run()` : les caméras suivantes ne sont pas rejouées et
  `replay_report.json` n'est pas écrit. On pourrait attraper l'erreur dans `run()`, noter
  `status: "rejected"` ou `"failed"` dans le rapport, et continuer.
- **`evidence_frames` avec plusieurs `--frames-root` :** le chemin n'est relatif à la racine que
  s'il y en a une seule ; sinon c'est le nom du fichier seul, sans le dossier de la séquence, et
  le tableau de bord ne retrouve pas l'image (il attend `séquence/image.jpg`, comme pour une
  seule racine). On pourrait prendre le chemin relatif à la racine qui contient l'image.
- **Caméra absente de I5 :** la taille par défaut `(1536, 2048)` (hauteur, largeur) ne
  correspond qu'à 16 des 123 caméras de `cameras.json` (102 sont en 3072 × 2048). La boîte est
  alors fausse sans que rien ne le signale ; un avertissement dans la sortie suffirait.
- **Démarrage avec docker compose :** `worker` dépend de `backend` sans condition de santé. Si
  l'API met plus de 3 s à démarrer (3 essais, attente de 1 puis 2 s), le premier envoi échoue et
  le rejeu s'arrête. Un `healthcheck` sur `backend` avec `condition: service_healthy`, ou plus
  d'essais au démarrage, éviterait ça.
- **Délai du rapport et `metrics.json` :** dans le worker, la règle tourne en continu, sans
  relance à l'ignition (impossible en direct), alors que `evaluate.py` la relance. Les délais et
  fausses alertes de `replay_report.json` ne se comparent donc pas directement à ceux de
  `metrics.json` ; une phrase dans la docstring l'éviterait.
- **Taille de la PR :** si la base est develop, la PR embarque aussi 9 autres commits (baseline, M3
  et un merge de develop, de `ca23704` à `416a6d2`). Si ces commits passent par leur propre PR, il faudra
  rebaser la #20 dessus pour que la relecture ne porte que sur le worker.

## Ce qui est bien

- Le corps envoyé est l'`Alert` complète (`model_dump_json()`), avec un `alert_id` UUID créé
  par le worker ; le même corps est renvoyé à chaque essai (le test
  `test_server_error_is_retried_with_the_same_body` le vérifie).
- Les codes suivent exactement ce qu'on a convenu : 409 ne remplace jamais rien, 422 n'est pas
  réessayé, les 5xx sont réessayés avec une attente croissante.
- Les tests valident le corps envoyé contre `contracts/alert.schema.json`, avec un faux serveur
  HTTP, sans dépendance à PyTorch.
- `--dry-run` permet de travailler sans l'API ; le rapport donne la latence par image (moyenne,
  p50, p95, max) et les images en retard.
- `StreamingDetector` calcule l'embedding de chaque image une seule fois et garde l'état par
  caméra ; `tile_box` inverse bien le prétraitement (test avec une caméra 3072 × 2048).
- Le service `worker` est derrière le profil `demo` : il ne démarre pas avec un simple
  `docker compose up`.
