# Google APIs - Documentation & Tarification

> **Version** : 1.3 | **Date** : 2026-11-25
>
> Documentation des APIs Google utilisées dans LIA, avec détails de tarification pour la refacturation utilisateurs.
>
> **Correction 2026-11-25** : les limites Workspace sont celles du palier Standard
> publiées par Google le 2026-11-24 (Gmail et Drive en unités par minute, coût par
> méthode) ; Docs et Sheets sont lus ET écrits.
>
> **Correction 2026-08 (lot P0)** : les field masks Places incluent `reviews` et
> `editorialSummary`, ce qui facture le SKU **Enterprise + Atmosphere** (et non
> Pro comme documenté précédemment). Les prix et seuils gratuits ci-dessous
> reflètent le SKU réellement déclenché. Un mode `detail_level="lite"`
> (mask Pro uniquement) est disponible et tracké sur les endpoints `:lite`.

---

## Vue d'Ensemble

L'application utilise deux catégories d'APIs Google :

| Catégorie | Authentification | Facturation |
|-----------|------------------|-------------|
| **Maps Platform** | `GOOGLE_API_KEY` (globale) | Pay-as-you-go (facturable) |
| **Workspace APIs** | OAuth2 (par utilisateur) | Gratuit (quotas uniquement) |

> **Tracking automatisé** : Depuis la v6.1, tous les appels Maps Platform sont automatiquement trackés pour la facturation utilisateur. Voir [GOOGLE_API_TRACKING.md](./GOOGLE_API_TRACKING.md) pour la documentation du système de tracking.

---

## Seuils de Gratuité - Tableau Récapitulatif

### Maps Platform (par compte de facturation, par mois)

| API | Endpoint | Seuil Gratuit/mois | Coût après seuil (/1000 req) | SKU déclenché |
|-----|----------|-------------------|------------------------------|---------------|
| **Places API** | `/places:searchText` | **1,000 req** | $40.00 | Text Search Enterprise + Atmosphere |
| **Places API** | `/places:searchText:lite` | **5,000 req** | $32.00 | Text Search Pro (mask allégé) |
| **Places API** | `/places:searchNearby` | **1,000 req** | $40.00 | Nearby Search Enterprise + Atmosphere |
| **Places API** | `/places:searchNearby:lite` | **5,000 req** | $32.00 | Nearby Search Pro (mask allégé) |
| **Places API** | `/places/{id}` (Details) | **1,000 req** | $25.00 | Place Details Enterprise + Atmosphere |
| **Places API** | `/places:autocomplete` | **10,000 req** | $2.83 | Autocomplete |
| **Places API** | `/{photo}/media` | **1,000 req** | $7.00 | Place Details Photos |
| **Routes API** | `/directions/v2:computeRoutes` | **10,000 req** | $5.00 | Compute Routes Essentials (à pied, vélo, transports) |
| **Routes API** | `/directions/v2:computeRoutes:pro` | **5,000 req** | $10.00 | Compute Routes Pro (trafic temps réel) |
| **Routes API** | `/directions/v2:computeRoutes:enterprise` | **1,000 req** | $15.00 | Compute Routes Enterprise (voiture par défaut : trafic + péages) |
| **Routes API** | `/distanceMatrix/v2:computeRouteMatrix` | **10,000 élém.** | $5.00 | Compute Route Matrix Essentials (par élément) |
| **Routes API** | `/distanceMatrix/v2:computeRouteMatrix:pro` | **5,000 élém.** | $10.00 | Compute Route Matrix Pro (trafic, par élément) |
| **Routes API** | `/distanceMatrix/v2:computeRouteMatrix:enterprise` | **1,000 élém.** | $15.00 | Compute Route Matrix Enterprise (par élément) |
| **Geocoding API** | `/geocode/json` | **10,000 req** | $5.00 | Geocoding |
| **Static Maps API** | `/staticmap` | **10,000 req** | $2.00 | Static Maps |
| **Web Risk API** | `/v1/uris:search` | **100,000 req** | $0.50 | Web Risk Search (filtrage URL, lot D) |
| **Weather API** | `/v1/currentConditions:lookup` | **10,000 req** | $0.15 | Météo actuelle (lot E, connecteur google_weather) |
| **Weather API** | `/v1/forecast/hours:lookup` | **10,000 req** | $0.15 | Prévisions horaires 10 j (lot E) |
| **Weather API** | `/v1/forecast/days:lookup` | **10,000 req** | $0.15 | Résumés journaliers de la carte météo, 1 requête pour 5 jours (W1b, même SKU « Weather Usage ») |
| **Air Quality API** | `/v1/currentConditions:lookup` | **10,000 req** | $5.00 | Qualité de l'air (lot E, connecteur google_environment) |
| **Pollen API** | `/v1/forecast:lookup` | **5,000 req** | $10.00 | Prévisions polliniques 5 j (lot E) |
| **Street View Static** | `/streetview` (+metadata gratuit) | **10,000 req** | $7.00 | Vignettes lieux/adresses (lot SV) — Static Street View ($2 dans le seed jusqu'à l'audit du 2026-09-23) |

> **Règle Places API (New)** : le SKU facturé est celui du champ de plus haut
> tier présent dans le field mask. Les masks "full" de LIA demandent
> `reviews`/`editorialSummary` (tier Enterprise + Atmosphere, 1,000 gratuits/mois).
> Le mode `detail_level="lite"` reste dans le tier Pro (identité/adresse/statut,
> 5,000 gratuits/mois) — utilisé par le planner pour compter/lister des lieux.

> **Important** : Ces seuils sont **par compte Google Cloud**, pas par utilisateur. Si vous avez 100 utilisateurs qui font chacun 100 recherches Places, vous consommez 10,000 requêtes sur le seuil de 5,000 gratuit.

### Workspace APIs (palier Standard, gratuit)

Limites publiées par Google le 2026-11-24 ; elles s'appliquent à tous les projets au
plus tard le 1er avril 2027, et le palier Standard n'est jamais facturé. Gmail et Drive
comptent en **unités de quota** (chaque méthode a son coût, § 2.1 et 2.4), les autres
en **requêtes**, sur une minute glissante. Un dépassement répond 403 (« User rate limit
exceeded ») ou 429 ; une réponse en erreur compte aussi dans la minute.

| API | Par projet, par minute | Par utilisateur, par minute | Coût |
|-----|------------------------|-----------------------------|------|
| **Gmail API** | 1,200,000 unités | 6,000 unités | **GRATUIT** |
| **Calendar API** | 10,000 requêtes | 600 requêtes | **GRATUIT** |
| **Drive API** | 1,000,000 unités | 325,000 unités | **GRATUIT** |
| **Docs API** | 3,000 lectures, 600 écritures | 300 lectures, 60 écritures | **GRATUIT** |
| **Sheets API** | 300 lectures, 300 écritures | 60 lectures, 60 écritures | **GRATUIT** |
| **People API** | pas encore dans les paliers (90,000 requêtes/jour au 2026-08-21) | 60 req/min | **GRATUIT** |
| **Tasks API** | pas encore dans les paliers (50,000 requêtes/jour au 2026-08-21) | 50 req/sec | **GRATUIT** |

Les chiffres People et Tasks datent du 2026-08-21 et n'ont pas été revérifiés ; ceux
de Drive viennent d'un résumé de la page de Google, à confirmer sur la page.

---

## 1. APIs Maps Platform (Facturables)

Ces APIs utilisent la clé API globale et sont facturées au volume.

### 1.1 Places API (New)

**Base URL** : `https://places.googleapis.com/v1`

**Client** : `google_places_client.py`

| Endpoint | SKU | Coût /1000 req | Gratuit/mois | Usage dans l'app |
|----------|-----|----------------|--------------|------------------|
| `/places:searchText` | Text Search Enterprise + Atmosphere | **$40.00** | 1,000 | Recherche de lieux par texte (mask full) |
| `/places:searchText:lite` | Text Search Pro | **$32.00** | 5,000 | Recherche allégée (`detail_level="lite"`) |
| `/places:searchNearby` | Nearby Search Enterprise + Atmosphere | **$40.00** | 1,000 | Recherche de lieux à proximité (mask full) |
| `/places:searchNearby:lite` | Nearby Search Pro | **$32.00** | 5,000 | Proximité allégée (`detail_level="lite"`) |
| `/places/{id}` | Place Details Enterprise + Atmosphere | **$25.00** | 1,000 | Détails d'un lieu |
| `/places:autocomplete` | Autocomplete | **$2.83** | 10,000 | Suggestions de saisie |
| `/{photo}/media` | Place Details Photos | **$7.00** | 1,000 | Photos de lieux |

> **Note** : Les tarifs indiqués sont les tarifs de base. Ils diminuent avec le volume (jusqu'à -92.5% à 5M+ requêtes).

**Estimation mensuelle** (usage modéré par utilisateur, masks full) :
- 50 recherches texte/mois × $0.040 = $2.00
- 20 détails lieu/mois × $0.025 = $0.50
- 100 autocomplete/mois × $0.00283 = $0.28
- 30 photos/mois × $0.007 = $0.21
- **Total estimé : ~$2.99/utilisateur/mois**

---

### 1.2 Routes API

**Base URL** : `https://routes.googleapis.com`

**Client** : `google_routes_client.py`

| Endpoint suivi | SKU | Coût /1000 | Gratuit/mois | Déclencheurs |
|----------------|-----|------------|--------------|--------------|
| `/directions/v2:computeRoutes` | Compute Routes Essentials | **$5.00** | 10,000 | aucun des déclencheurs ci-dessous |
| `/directions/v2:computeRoutes:pro` | Compute Routes Pro | **$10.00** | 5,000 | `routingPreference` `TRAFFIC_AWARE`/`TRAFFIC_AWARE_OPTIMAL`, `optimizeWaypointOrder`, 11 à 25 étapes, modificateur de position |
| `/directions/v2:computeRoutes:enterprise` | Compute Routes Enterprise | **$15.00** | 1,000 | deux-roues (`TWO_WHEELER`), `extraComputations` `TOLLS` ou `TRAFFIC_ON_POLYLINE` |
| `/distanceMatrix/v2:computeRouteMatrix` | Compute Route Matrix Essentials | **$5.00** / 1000 éléments | 10,000 | idem, par ÉLÉMENT renvoyé |
| `/distanceMatrix/v2:computeRouteMatrix:pro` | Compute Route Matrix Pro | **$10.00** / 1000 éléments | 5,000 | trafic temps réel |
| `/distanceMatrix/v2:computeRouteMatrix:enterprise` | Compute Route Matrix Enterprise | **$15.00** / 1000 éléments | 1,000 | deux-roues, péages |

> **Le SKU facturé dépend de la REQUÊTE** (developers.google.com/maps/billing-and-pricing/sku-details,
> lu le 2026-09-23). `routes_sku_suffix(body)` (`google_routes_client.py`) applique ces
> déclencheurs au corps envoyé et le client range l'appel sous le point d'accès suffixé ;
> chaque niveau a sa ligne dans `google_api_pricing`. L'itinéraire voiture par défaut de
> LIA demande le trafic ET les péages : niveau **Enterprise** ($15), longtemps rangé à
> $5. La matrice est facturée **par élément renvoyé** : `track_google_api_call(...,
> units=n)`, le coût est le prix unitaire × n et `google_api_usage_logs.request_count`
> porte n.

**Estimation mensuelle** :
- 30 itinéraires voiture/mois × $0.015 = $0.45/utilisateur/mois

---

### 1.3 Geocoding API

**Base URL** : `https://maps.googleapis.com/maps/api`

**Client** : `google_geocoding_helpers.py`

| Endpoint | SKU | Coût /1000 req | Gratuit/mois | Usage dans l'app |
|----------|-----|----------------|--------------|------------------|
| `/geocode/json` | Geocoding | **$5.00** | 10,000 | Conversion adresse ↔ coordonnées |

**Estimation mensuelle** :
- 10 géocodages/mois × $0.005 = $0.05/utilisateur/mois

---

### 1.4 Static Maps API

**Base URL** : `https://maps.googleapis.com/maps/api`

**Client** : `router.py` (endpoint `/connectors/static-map`)

| Endpoint | SKU | Coût /1000 req | Gratuit/mois | Usage dans l'app |
|----------|-----|----------------|--------------|------------------|
| `/staticmap` | Static Maps | **$2.00** | 10,000 | Images de cartes statiques |

**Estimation mensuelle** :
- 20 cartes/mois × $0.002 = $0.04/utilisateur/mois

---

### Résumé Tarification Maps Platform

| API | Coût principal /1000 | Seuil gratuit | Risque coût |
|-----|---------------------|---------------|-------------|
| **Places Text Search (full)** | $40.00 | 1,000/mois | **ÉLEVÉ** |
| **Places Nearby (full)** | $40.00 | 1,000/mois | **ÉLEVÉ** |
| **Places Search (lite)** | $32.00 | 5,000/mois | **ÉLEVÉ** |
| **Places Details** | $25.00 | 1,000/mois | MOYEN |
| **Places Photos** | $7.00 | 1,000/mois | MOYEN |
| **Places Autocomplete** | $2.83 | 10,000/mois | FAIBLE |
| **Routes** | $5.00-$10.00 | 5-10,000/mois | FAIBLE |
| **Geocoding** | $5.00 | 10,000/mois | FAIBLE |
| **Static Maps** | $2.00 | 10,000/mois | FAIBLE |

**Coût total estimé par utilisateur actif** : **$2.50 - $5.00/mois**

---

## 2. APIs Workspace (Gratuites - Quotas)

Ces APIs utilisent OAuth2 et sont **gratuites** dans les limites de quotas.

### 2.1 Gmail API

**Base URL** : `https://gmail.googleapis.com/gmail/v1`

**Client** : `google_gmail_client.py`

| Endpoint | Coût par appel (unités) | Coût |
|----------|-------------------------|------|
| `/users/me/messages` (list) | 5 | **GRATUIT** |
| `/users/me/messages/{id}` (get) | 20 en `metadata`, 60 en `full`, `raw` ou `html` (`full` par défaut) | **GRATUIT** |
| `/users/me/threads/{id}` (get) | 40 en `metadata`, 120 en `full` | **GRATUIT** |
| `/users/me/messages/send` | 100 | **GRATUIT** |
| `/users/me/messages/{id}/modify` | 5 | **GRATUIT** |
| `/users/me/messages/batchModify` | 50 | **GRATUIT** |
| `/users/me/messages/{id}/trash` | 20 | **GRATUIT** |
| `/users/me/messages/{id}/attachments/{id}` | 20 | **GRATUIT** |
| `/users/me/drafts` (list, create, update, send) | 5, 10, 15, 100 | **GRATUIT** |
| `/users/me/labels` (list, get) | 1 | **GRATUIT** |
| `/users/me/profile` (lot G) | 1 | **GRATUIT** |
| `/users/me/history` (lot G, delta heartbeat) | 2 | **GRATUIT** |
| `/users/me/settings/vacation` (lot I, GET / PUT) | 1 / 5 | **GRATUIT** |
| `/users/me/settings/filters` (lot I, list / create / delete) | 1 / 5 / 5 | **GRATUIT** |
| `/users/me/settings/sendAs` (lot I, list) | 1 | **GRATUIT** |
| `/users/me/watch` / `/users/me/stop` (lot H phase 2) | 100 / 50 | **GRATUIT** |

Une recherche de l'agent (une liste puis 20 messages lus en `full`) coûte 1,205 unités :
environ cinq par minute et par compte avant la limite.

**Clients** : `google_gmail_client.py` (messages/labels/history) et
`google_gmail_settings_client.py` (settings + watch — le scope
`gmail.settings.basic` a été ajouté au lot I ; reconnexion Gmail requise, bêta).

**Limites** : 6,000 unités/minute/utilisateur, 1,200,000 unités/minute/projet ([quotas Gmail](https://developers.google.com/workspace/gmail/api/reference/quota)).

---

### 2.2 Google Calendar API

**Base URL** : `https://www.googleapis.com/calendar/v3`

**Client** : `google_calendar_client.py`

| Endpoint | Coût par appel | Coût |
|----------|----------------|------|
| `/calendars/{id}/events` (list, insert) | 1 requête | **GRATUIT** |
| `/calendars/{id}/events/{eventId}` (get, update, delete) | 1 requête | **GRATUIT** |
| `/users/me/calendarList` | 1 requête | **GRATUIT** |
| `/freeBusy` (lot B, disponibilités) | 1 requête | **GRATUIT** |
| `/calendars/{id}/events/watch` + `/channels/stop` (lot H) | 1 requête | **GRATUIT** |

**Limites** : 600 requêtes/minute/utilisateur, 10,000 requêtes/minute/projet, sur une
minute glissante ; Google ne publie aucun poids par méthode : une page d'événements
compte pour une requête quel que soit son contenu ([quotas Agenda](https://developers.google.com/workspace/calendar/api/guides/quota)).

---

### 2.3 People API (Contacts)

**Base URL** : `https://people.googleapis.com/v1`

**Client** : `google_people_client.py`

| Endpoint | Quota | Coût |
|----------|-------|------|
| `/people:searchContacts` | 60 req/min/user | **GRATUIT** |
| `/people/me/connections` | 60 req/min/user | **GRATUIT** |
| `/people/{resourceName}` | 60 req/min/user | **GRATUIT** |
| `/people:createContact` | 60 req/min/user | **GRATUIT** |
| `/{resourceName}:updateContact` | 60 req/min/user | **GRATUIT** |
| `/{resourceName}:deleteContact` | 60 req/min/user | **GRATUIT** |
| `/contactGroups` + `/contactGroups/{id}` (lot C) | 60 req/min/user | **GRATUIT** |
| `/otherContacts:search` (lot C) | 60 req/min/user | **GRATUIT** |

**Quota global** : 90,000 requêtes/jour/projet

---

### 2.4 Google Drive API

**Base URL** : `https://www.googleapis.com/drive/v3`

**Client** : `google_drive_client.py`

| Endpoint | Coût par appel (unités) | Coût |
|----------|-------------------------|------|
| `/files` (list) | 100 | **GRATUIT** |
| `/files/{fileId}` (get) | 5, et 200 avec `alt=media` | **GRATUIT** |
| `/files/{fileId}/export` (Docs, Sheets, Slides) | 200 | **GRATUIT** |
| `/changes` (list) | 100 | **GRATUIT** |
| `/files/{fileId}` (delete), `/changes/startPageToken`, `/changes/watch` (lot H) | non relevé | **GRATUIT** |

**Limites** : 325,000 unités/minute/utilisateur, 1,000,000 unités/minute/projet
(résumé de la [page des limites Drive](https://developers.google.com/workspace/drive/api/guides/limits), à confirmer).

---

### 2.5 Google Tasks API

**Base URL** : `https://tasks.googleapis.com/tasks/v1`

**Client** : `google_tasks_client.py`

| Endpoint | Quota | Coût |
|----------|-------|------|
| `/users/@me/lists` | 50 req/sec/user | **GRATUIT** |
| `/users/@me/lists/{id}` | 50 req/sec/user | **GRATUIT** |
| `/lists/{listId}/tasks` | 50 req/sec/user | **GRATUIT** |
| `/lists/{listId}/tasks/{taskId}` | 50 req/sec/user | **GRATUIT** |

**Quota global** : 50,000 requêtes/jour/projet

---

### 2.6 Google Sheets & Docs API (lecture et écriture)

**Base URLs** : `https://sheets.googleapis.com/v4`, `https://docs.googleapis.com/v1`

**Clients** : `google_sheets_client.py`, `google_docs_client.py` — mêmes jetons
OAuth que Drive (scope `drive`, aucun consentement de plus) ; leurs appels sont comptés
sous `google_drive`. **Google Docs API** et **Google Sheets API** doivent être activées
dans le projet.

| Endpoint | Usage | Par utilisateur / par projet, par minute | Coût |
|----------|-------|------------------------------------------|------|
| `GET /spreadsheets/{id}`, `GET …/values/{range}` | lecture | 60 / 300 lectures | **GRATUIT** |
| `PUT …/values/{range}`, `POST …/values/{range}:append` | écriture (`write_spreadsheet_tool`) | 60 / 300 écritures | **GRATUIT** |
| `GET /documents/{id}` | lecture | 300 / 3,000 lectures | **GRATUIT** |
| `POST /documents/{id}:batchUpdate` | écriture (`append_document_text_tool`, `replace_document_text_tool`) | 60 / 600 écritures | **GRATUIT** |

Les trois outils d'écriture sont des brouillons (`mutation_policy="draft"`) : la
personne confirme la carte avant que LIA écrive. La page Docs annonce que le dépassement
de ces limites « is planned to incur charges to your Google Cloud billing account later
in 2026 » ([limites Docs](https://developers.google.com/workspace/docs/api/limits),
[limites Sheets](https://developers.google.com/workspace/sheets/api/limits)).

---

## 3. Infrastructure OAuth

| Service | URL | Coût |
|---------|-----|------|
| Token Endpoint | `https://oauth2.googleapis.com/token` | **GRATUIT** |
| Revocation | `https://oauth2.googleapis.com/revoke` | **GRATUIT** |
| UserInfo | `https://www.googleapis.com/oauth2/v2/userinfo` | **GRATUIT** |

---

## 4. Modèle de Refacturation Proposé

### 4.1 Coûts Réels Estimés

| Profil Utilisateur | Places | Routes | Geocoding | Static Maps | **Total/mois** |
|--------------------|--------|--------|-----------|-------------|----------------|
| Light (occasionnel) | $0.80 | $0.05 | $0.02 | $0.01 | **~$0.90** |
| Medium (régulier) | $2.50 | $0.15 | $0.05 | $0.04 | **~$2.75** |
| Heavy (intensif) | $8.00 | $0.50 | $0.15 | $0.10 | **~$8.75** |

### 4.2 Recommandations Pricing

1. **Seuil gratuit** : Inclure dans le forfait de base jusqu'au seuil Google gratuit (~5000 recherches Places/mois)

2. **Au-delà** : Facturer avec marge de 20-30% :
   - Places Search : $0.05/recherche (coût réel $0.040 en full, $0.032 en lite)
   - Places Details : $0.03/détail (coût réel $0.025)
   - Routes : $0.007/itinéraire (coût réel $0.005)

3. **Forfait "Power User"** : $5-10/mois pour usage illimité raisonnable

### 4.3 Métriques à Tracker

> **✅ Implémenté** : Le système de tracking est maintenant en production (v6.1).
> Voir [GOOGLE_API_TRACKING.md](./GOOGLE_API_TRACKING.md) pour la documentation complète.

**Tables utilisées** :

```python
# Table: google_api_usage_logs (audit trail immutable)
class GoogleApiUsageLog(BaseModel):
    user_id: UUID
    run_id: str  # LangGraph run_id
    api_name: str  # "places", "routes", "geocoding", "static_maps"
    endpoint: str
    request_count: int
    cost_usd: Decimal
    cost_eur: Decimal
    cached: bool
```

**Tracking automatique** via ContextVar pattern - voir [GOOGLE_API_TRACKING.md](./GOOGLE_API_TRACKING.md).

---

## 5. Optimisations Coûts

### 5.1 Déjà Implémentées

- **Cache Redis** : Résultats Places et Routes cachés (TTL 1h-24h)
- **Rate Limiting** : Limitation requêtes par utilisateur
- **Field Masks** : Demande uniquement les champs nécessaires (réduit coût Places Details)

### 5.2 À Considérer

- **Session Tokens** : Pour Autocomplete (réduit coût de $2.83 à $0.00 si suivi d'un Place Details)
- **Batch Requests** : Regrouper les requêtes Geocoding
- **Fallback Wikipedia** : Pour infos générales, utiliser Wikipedia (gratuit) avant Places

---

## 6. Références

**Documentation Interne** :
- [GOOGLE_API_TRACKING.md](./GOOGLE_API_TRACKING.md) - Système de tracking et facturation
- [LLM_PRICING_MANAGEMENT.md](./LLM_PRICING_MANAGEMENT.md) - Pricing LLM + exports

**Documentation Google** :
- [Google Maps Platform Pricing](https://mapsplatform.google.com/pricing/)
- [Maps Platform Billing & Pricing Details](https://developers.google.com/maps/billing-and-pricing/pricing)
- [Gmail API Quotas](https://developers.google.com/gmail/api/reference/quota)
- [Calendar API Quotas](https://developers.google.com/workspace/calendar/api/guides/quota)
- [People API Quotas](https://developers.google.com/people/api/rest/v1/quota)
- [Drive API Quotas](https://developers.google.com/drive/api/guides/limits)
- [Tasks API Quotas](https://developers.google.com/tasks/reference/quota)

---

## 7. Changelog

| Date | Version | Changement |
|------|---------|------------|
| 2026-08-21 | 1.3 | Programme d'enrichissement (spec 2026-08-21) : Weather/Air Quality/Pollen/Street View/Web Risk facturables seedés ; groupes de contacts + other contacts (lot C), freeBusy (lot B), Sheets/Docs lecture ET écriture HITL (lot F : update/append de plage, ajout de texte Docs), history delta (lot G), Gmail settings + vacation responder + création de filtres HITL (lot I, scope `gmail.settings.basic` ajouté), canaux push watch avec purge des canaux orphelins (lot H — voir [GOOGLE_PUSH_CHANNELS.md](./GOOGLE_PUSH_CHANNELS.md)) |
| 2026-08-21 | 1.2 | Correction SKU Places (Enterprise + Atmosphere réellement déclenché par les masks), seuils gratuits 1,000/mois, mode `detail_level="lite"` (endpoints `:lite`, tier Pro), champs ajoutés aux masks (`businessStatus`, `priceRange`, `primaryTypeDisplayName`, `shortFormattedAddress`) |
| 2026-02-04 | 1.1 | Références vers GOOGLE_API_TRACKING.md, tracking implémenté |
| 2026-02-03 | 1.0 | Création initiale |
