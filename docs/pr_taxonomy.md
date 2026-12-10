# PR à venir : taxonomie M4 dans `reason_code` et `POST /alerts` (I3 v1.1)

> Description prête à coller sur GitHub (titre proposé : « Taxonomie M4 dans reason_code et
> POST /alerts pour le worker (API 1.1) »).

## Résumé

- Les motifs de rejet d'une alerte (`Decision.reason_code`) passent de la liste provisoire à la
  taxonomie M4 (9 codes), dans le contrat, le backend et le tableau de bord.
- Nouvelle route `POST /alerts`, idempotente sur `alert_id`, pour que le worker du membre 1
  (processus séparé) crée les alertes et qu'elles soient diffusées sur `/ws/alerts`.
- Correctif des tables PostGIS (`fix/alerts-models`) inclus.

Branche `feature/m4-taxonomy` → `develop`. Elle part de `feature/frame-detection-persistence`
(qui contient le backend récent : `/cameras`, `publish_alert`, rasters des prévisions), elle-même
basée sur `feature/frame-detection-data` (PR #17) : elle passe donc après ces deux branches.
**PR pas encore ouverte** : elle modifie
`contracts/`, donc elle attend l'accord des trois membres (accord de Hadil sur `POST /alerts`
obtenu ; accord d'Oumaima attendu).

## Changements

### 1. Taxonomie M4 comme `Decision.reason_code`

- `contracts/openapi.yaml` : l'enum provisoire
  (`CLOUD, FOG_DUST, SUN_GLARE, INDUSTRIAL_STEAM, CONTROLLED_BURN, OTHER`) est remplacé par les
  9 codes M4 : `cloud`, `fog_low_cloud`, `haze`, `dust`, `sun_glare`, `lens_obstruction`,
  `industrial_agricultural_smoke`, `vehicle_dust`, `other`.
- `backend/app/alerts/service.py` : `ReasonCode` prend les mêmes valeurs.
- Frontend : le contournement est retiré. Le tableau de bord envoie le code M4 tel quel dans
  `reason_code`, et le commentaire éventuel dans `reason` (avant : code provisoire le plus proche
  + `m4:<code>` en tête de `reason`).
- Un test vérifie que le contrat, `ReasonCode` et `FalseAlarmCategory` (M4) ont la même liste,
  dans le même ordre ; un autre que l'ancien code `FOG_DUST` est refusé (`422`).
- Base PostGIS : rien à migrer. `reason_code` est une colonne `String(32)` sans contrainte (le code
  le plus long fait 29 caractères) ; la liste est validée par l'API.

### 2. `POST /alerts` (création par le worker)

Le worker de Hadil tourne dans un processus séparé : il ne peut pas appeler `publish_alert`
dans le processus de l'API, d'où la route. Spécification validée avec Hadil :

| Cas | Réponse |
|---|---|
| Nouvel `alert_id` | `201` + l'alerte enregistrée, diffusée sur `/ws/alerts` |
| Même `alert_id`, même contenu (nouvel essai après une erreur réseau) | `200` + l'alerte existante, sans doublon ni nouvelle diffusion |
| Même `alert_id`, contenu différent | `409 Conflict` |
| Corps invalide | `422` |

- Le corps est une `Alert` complète conforme à `alert.schema.json` ; `alert_id` (UUID) est
  généré par le worker et obligatoire, comme `schema_version`, `status` et les autres champs
  requis du schéma.
- Une alerte créée doit être `PENDING_CONFIRMATION` (sinon `422`) : c'est l'opérateur qui décide.
- Choix à valider : la comparaison « même contenu » ignore `status`, qui appartient à
  l'opérateur. Un nouvel essai qui arrive après la décision renvoie donc l'alerte décidée avec
  `200`, au lieu d'un `409`.
- La route appelle `publish_alert` (`backend/app/alerts/publish.py`), que le code tournant dans
  le processus de l'API (rejeu de démo) continue d'utiliser ; elle renvoie désormais
  `(alerte, créée)`.
- Mémoire et PostGIS passent par la même interface de service (`get`, `add`).

### 3. Correctif des tables PostGIS

La branche contient le merge de `fix/alerts-models` (commit `0bd13a9`) : `backend/app/alerts/models.py`
avait été écrasé par une copie de `config.py`, ce qui cassait `ALERTS_BACKEND=postgres`. Si
`fix/alerts-models` est mergée avant, ce commit disparaît du diff.

## `schema_version`

D'après `contracts/README.md`, `schema_version` est augmenté quand un **format
d'enregistrement** change. Ici, aucun enregistrement ne change : `alert.schema.json`,
`forecast.schema.json` et `contracts/examples/alert.json` ne contiennent pas de `reason_code`,
et le corps de `POST /alerts` est exactement l'`Alert` existante. `schema_version` reste donc
`"1.0"`. C'est la version de l'API (`info.version` de `openapi.yaml`) qui passe de `1.0` à `1.1`
(nouvelle route, enum de `Decision.reason_code` changé).

Le changement d'enum n'est pas rétrocompatible : un client qui envoie encore `CLOUD` ou
`FOG_DUST` reçoit `422`. Le seul client connu est le tableau de bord, mis à jour dans la même PR.

## Tests

- `tests/test_alerts_create_api.py` (mémoire) : `201` ; `200` idempotent sans doublon ; `409` ;
  `422` sur 9 corps invalides (confiance hors bornes, boîte inversée, heure non UTC, statut
  décidé, `schema_version` inconnue, champ en trop, `alert_id`, `status` ou `models` absent) ;
  diffusion WebSocket une seule fois (ni le nouvel essai ni le conflit ne diffusent).
- `tests/test_alerts_create_postgres.py` : création, nouvel essai, conflit, puis rejet avec
  `fog_low_cloud` et lecture du journal d'audit (`alert_decisions`). Ces tests tournent quand la
  base de `DATABASE_URL` répond (`docker compose up -d db`), et sont ignorés sinon. **Ils n'ont pas
  été lancés sur une base réelle de mon côté** : Docker Desktop renvoie une erreur 500 sur mon
  poste (disque C: plein, voir `docs/journal_nuit.md` sur `feature/frame-detection-persistence`).
  Leur exécution sur une vraie base a été confiée au membre 1.
- `tests/test_alert_decision_reason.py` : les 9 codes M4 acceptés, l'ancien code refusé, accord
  contrat / backend / M4.
- `tests/test_alert_publish.py` : `publish_alert` (création, nouvel essai, conflit, nouvel essai
  après décision).
- Frontend : Vitest (`dismissReasons.test.js`) et Playwright (`e2e/dashboard.spec.js`, le rejet
  envoie `{"reason_code": "fog_low_cloud", "reason": "..."}`).

## Chiffres

- Tests de l'API sur cette branche : 55 (avec `POST /alerts`, la taxonomie et les tables
  PostGIS), sur 450 tests au total [`python -m pytest --collect-only -q tests`, 10 décembre] ;
  les tests PostGIS sont ignorés sans base.
- 9 codes M4 ; le plus long (`industrial_agricultural_smoke`) fait 29 caractères, sous la
  limite `String(32)` de la colonne.

## Comment tester

```
git diff feature/frame-detection-persistence...feature/m4-taxonomy
python -m ruff check backend src tests
python -m pytest tests -q
python -m pytest tests/test_alerts_create_api.py tests/test_alert_decision_reason.py tests/test_alert_publish.py -q
# Avec une base : docker compose up -d db, puis
python -m pytest tests/test_alerts_create_postgres.py -q
# Frontend
cd frontend && npm ci && npm test && npm run test:e2e
```

Essai manuel (backend en mémoire, `uvicorn backend.app.main:app`) : envoyer deux fois la même
alerte avec `curl -X POST localhost:8000/alerts -H "Content-Type: application/json" -d @alerte.json`
(201 puis 200), puis la même avec un autre `confidence` (409).

## Limites

- PostGIS non testé sur une base réelle par le membre 2 (voir plus haut), test confié au membre 1.
- Changement d'enum non rétrocompatible (`CLOUD`, `FOG_DUST`… renvoient 422).
- Cas à confirmer avec le membre 1 : un nouvel essai arrivé après la décision de l'opérateur
  renvoie 200 avec l'alerte décidée.
- Au merge en squash, retirer du message proposé par GitHub la ligne `Co-Authored-By` du commit
  `0bd13a9` (repris de `fix/alerts-models`).
