# LLM Configuration Admin

> Administration dynamique des configurations LLM via interface web, sans redémarrage serveur.

Les [décisions natives JEV](JEV_INTEGRATION.md) utilisent la même configuration
de fournisseur et le catalogue de tarification, avec une section d'activation
distincte et une lecture PostgreSQL par opération pour la bascule entre workers.

**Version**: 1.0
**Date**: 2026-03-08
**Statut**: Implémenté

---

## Vue d'Ensemble

Le système d'administration LLM permet de gérer dynamiquement :
1. **Clés API des fournisseurs** déclarés dans `LLM_PROVIDERS`.
2. **Configuration des postes** déclarés dans `LLM_TYPES_REGISTRY` : fournisseur, modèle et paramètres admis pour leur famille.

Après le commit, le service recharge son cache local puis publie une invalidation pour les autres workers. Cette propagation ne remplace pas une lecture SQL lorsque l'écriture dépend du compte courant ; une opération déjà admise peut conserver sa configuration.

### Principe Architectural : Code = Source de Vérité

Les valeurs par défaut sont définies dans `LLM_DEFAULTS` (`domains/llm_config/constants.py`). Depuis le 2026-12-05, c'est la configuration de production relevée ce jour-là, champ par champ (voix des postes vocaux exceptées : une installation neuve parle avec les voix par défaut de son fournisseur). Une installation neuve n'écrit aucun override (`llm_config_seed.sql` ne contient aucune ligne, amendement 2026-12-05 d'[ADR-215](../architecture/ADR-215-Self-Host-Installer.md)) : chaque poste tourne sur son défaut, la carte affiche « Défaut », et « Réinitialiser » ramène exactement à ce point de départ. La base conserve les **overrides** des modifications administrateur ; la configuration effective d'une instance peut donc différer des défauts du code.

```
Flux de résolution :
  LLM_DEFAULTS (code) → DB override (admin UI) → Config effective

Bouton "Réinitialiser" :
  Supprime l'override DB → retour aux constantes code
```

### Résolution des postes

Pour les postes de modèles conversationnels, `get_llm_config_for_agent()` et `get_llm()` constituent les coutures publiques de résolution. Les décisions natives JEV suivent leur lecteur PostgreSQL dédié, décrit dans leur guide.

**Règle pour les développeurs** : ne **jamais** construire un `LLMAgentConfig` à la main depuis `settings.*`. Utiliser :
- `get_llm("type")` pour obtenir une instance LLM (résolution automatique)
- `get_llm_config_for_agent(settings, "type").model` pour accéder aux valeurs effectives (ex: logging, métriques)

---

## Architecture

```
Admin UI (Next.js Settings > Administration)
  ↓ API calls (/admin/llm-config/)
FastAPI Router (superuser only)
  ↓
LLMConfigService (DB + Audit)
  ↓                          ↓
provider_api_keys table    llm_config_overrides table
  ↓                          ↓
LLMConfigOverrideCache (in-memory, sync read)
  ↓                          ↓
ProviderAdapter            get_llm_config_for_agent()
  ↓                          ↓
  ← ← ← ← ← ← ← ← ← ← ← get_llm() factory
  ↓
BaseChatModel
```

### Résolution Config

| Source | Rôle | Priorité |
|--------|------|----------|
| `LLM_DEFAULTS` (code) | Valeurs éprouvées, baseline | Fallback |
| DB override (cache) | Modifications admin | Prioritaire |

Le merge (`core/llm_config_helper.py::merge_config`) applique les champs non-null de l'override par-dessus les défauts code, avec deux réconciliations sur `reasoning_effort` (voir ci-dessous).

### `reasoning_effort` ↔ modèle : une intention, une coercition (ADR-245, v1.32.0)

Il n'y a plus qu'**une** forme stockée — `{"level": ..., "budget_tokens": ..., "exclude_from_output": ...}` (`core/reasoning_intent.py`) — et **une** échelle, ordinale et indépendante du fournisseur : `provider_default < none < minimal < low < medium < high < xhigh < max`. Ce qu'un modèle donné accepte n'est plus une colonne mais un **profil dérivé** de son couple (fournisseur, modèle) par `resolve_reasoning_profile` (`apps/api/src/infrastructure/llm/reasoning/profiles.py`), que `llm_models.reasoning_enum_values` peut **restreindre**, jamais élargir.

La question « changer de modèle laisse-t-il une valeur incompatible ? » a donc changé de nature : rien ne lève plus à l'instanciation, et les deux garde-fous qui *abandonnaient* la valeur sont partis avec les constructeurs typés qu'ils protégeaient. Il reste trois couches, avec trois rôles distincts :

0. **Écran Tarification LLM** (`components/settings/AdminLLMPricingSection.tsx`) — c'est là qu'on écrit la restriction, et le formulaire n'offre que ce que la famille propose : `GET /admin/llm/reasoning-family` résout `(fournisseur, modèle)` avec la **même** fonction que le traducteur et le validateur, et rend l'échelle en cases à cocher. Décocher est la seule chose que la colonne sache exprimer ; tout coché stocke `null`. Un modèle qu'aucune règle ne reconnaît est annoncé comme tel — sa colonne ne serait pas lue, et lui apprendre une nouvelle API de raisonnement est un changement de **code**.
1. **Frontend** (`components/settings/llm-config/reasoningHelpers.ts`) — deux prédicats, délibérément séparés : `reasoningEffortMatchesModel` décide ce qu'un **changement de modèle** conserve, `reasoningEffortIsVisible` décide ce qu'une **sauvegarde** envoie. Les confondre effaçait l'override entier — niveau compris — sur un budget hors bornes saisi dans un champ affiché à l'écran.
2. **Write path** (`LLMConfigService.update_config` → `validate_reasoning_effort`) — **rejette** en `422`, parce qu'un humain est là pour corriger. La validation interroge `resolve_reasoning_profile`, c'est-à-dire exactement la fonction qu'utilise le traducteur : validateur et traducteur ne peuvent plus diverger.
3. **Runtime** (`kwargs_for` → `coerce`) — **corrige** au lieu de refuser, sur un chemin sans humain. Le niveau se déplace vers le plus proche que le modèle propose ; les égalités tranchent **vers le haut**, `none` n'est jamais une cible, et c'est `can_disable` — pas l'appartenance à l'échelle — qui gouverne l'extinction. Chaque déplacement est compté (`llm_reasoning_coerced_total{model,from_level,to_level}`) et journalisé : ce n'est pas une erreur, mais le modèle ne fait pas ce que l'administrateur a demandé.

### Héritage du défaut au changement de modèle

Le merge (`merge_config`) **hérite** désormais simplement la valeur. Les deux abandons qu'il pratiquait ont été mesurés faux dans les deux sens :

- abandonner effaçait un effort choisi par l'administrateur. Mesuré le 2026-07-27 : les trois extracteurs de fond (mémoire, centres d'intérêt, journaux) tournaient **sans aucun bloc de raisonnement**, parce que l'interface n'envoie pas un champ égal au défaut du type et que la colonne stockait alors `NULL`. Un réglage incapable d'exprimer sa propre valeur par défaut est un réglage cassé ;
- et abandonner un `level="none"` hérité sur un modèle dont le défaut est « raisonnement actif » **allumait** silencieusement le raisonnement — l'inverse de ce que l'opérateur avait écrit, et facturé comme tel.

Ce que l'abandon protégeait — ne pas planter à l'instanciation — n'existe plus : `kwargs_for` ne lève jamais, et un modèle inconnu ne résout aucune famille, donc ne produit aucun kwarg.


### Plancher « thinking × budget » (ADR-179, v1.26.4)

Les tokens de raisonnement sont facturés **dans la fenêtre de complétion**
(`max_tokens`) : un raisonnement substantiel au-dessus d'un petit budget rend
la réponse tronquée ou vide (incident prod 2026-07-29 : `telephony_synthesis`
basculé sur deepseek-v4-flash effort `high` au-dessus d'un défaut de 600
tokens — chaque synthèse échouait). `validate_thinking_token_budget`
(`domains/llm_config/reasoning_validation.py`) rejette en `422`
(`thinking_budget_below_floor`) toute sauvegarde dont le raisonnement
**consomme le budget** — une forme, donc une règle : tout ce qui est au-dessus
de la bande légère (`provider_default`, `none`, `minimal`, `low`) est lourd, et
un budget de tokens explicite l'est quelle que soit sa taille — et
dont le `max_tokens` **effectif** (override fusionné sur les défauts via le
même `merge_config` que le runtime — laisser le champ vide hérite du défaut)
est sous `LLM_THINKING_MAX_TOKENS_FLOOR` (défaut 4000, `.env`). Appliqué au
chemin d'écriture admin **et** au boot sur `LLM_DEFAULTS` (fail-fast). Côté
UI, le toast de sauvegarde surface les `422` structurées : message localisé
avec les chiffres interpolés pour ce type d'erreur, `msg` backend en
description pour les autres (`structuredErrorDetail`,
`components/settings/llm-config/configDialogHelpers.ts`).

### Plafond de sortie du modèle (amendement ADR-244, 2026-10-18)

Le `max_tokens` d'un poste est un chiffre choisi pour un **modèle**, et il survit
au changement de modèle : le 17/10/2026, trois postes de production basculés sur
un modèle plafonné à 128 000 tokens de sortie ont gardé les 200 000 choisis pour
le précédent, et le fournisseur a refusé chaque appel (400). Une seule règle,
`infrastructure/llm/output_cap.py`, dit désormais quel plafond est connu : le
`max_output_tokens` d'une ligne du catalogue dont la provenance s'en porte
garante (`imported` ou `verified`), pour un modèle `chat`, chez un fournisseur
qui en impose un (`PROVIDERS_WITHOUT_OUTPUT_CAP` exclut Ollama, qui génère
jusqu'à remplir son contexte). Le défaut de colonne
(`LLM_MODEL_DEFAULT_MAX_OUTPUT_TOKENS`) demande une preuve à lui : la
synchronisation promeut une ligne dès qu'UN champ est corroboré et l'éditeur du
catalogue la passe `verified` à chaque enregistrement, si bien que le défaut
survit sous les deux ; il ne vaut plafond que si les registres embarqués
annoncent ce chiffre pour le modèle (`is_unproven_default`). Une ligne `declared`
ne porte que des défauts de colonne : aucun plafond connu.

- **À l'envoi** : la résolution du poste (`get_llm_config_for_agent`) et la porte
  du client (`ProviderAdapter.create_llm`) envoient le plus petit entre la valeur
  configurée et le plafond connu, et le disent une fois par poste, modèle et
  valeur (`llm_max_tokens_above_model_cap`). Tout lecteur du budget d'un poste
  (prompt du document, découpage des transcriptions de réunion, réserve des
  descriptions MCP) voit donc le chiffre plafonné. Derrière, les familles
  DeepSeek gardent leurs plafonds propres (`deepseek_limits`, défaut sans preuve
  refusé là aussi) et le chemin OpenAI historique son heuristique de nom : ils ne
  font que baisser encore.
- **À l'écran** : `/llm-config/metadata` publie ce même plafond
  (`vouched_max_output_tokens`, `null` quand personne ne s'en porte garant) ; la
  carte d'un poste qui le dépasse porte un badge d'avertissement, et le champ
  `max_tokens` affiche (et annonce, `aria-describedby`) un avertissement contre
  la valeur que l'enregistrement appliquera — le défaut du poste quand le champ
  est vidé.
- **Pas de refus à l'enregistrement** : l'avertissement le montre avant, et
  l'envoi reste valide dans tous les cas.
- **Limites** : un chiffre du catalogue plus petit que le vrai plafond du modèle
  raccourcit un budget que le fournisseur aurait accepté (le badge le montre ;
  corriger la ligne du catalogue le lève). Un vrai plafond égal au défaut de
  colonne qu'aucun registre n'annonce reste inconnu. Un poste plafonné par une
  branche fournisseur, ou configuré sur un identifiant daté tapé à la main, est
  plafonné sans badge.

### Résolution Clé API

| Source | Rôle | Priorité |
|--------|------|----------|
| DB (Fernet encrypted) | Admin UI, source principale | 1 (prioritaire) |
| `.env` (variable d'environnement) | Fallback pour compatibilité | 2 (si DB vide) |

> **Portée** : `_require_api_key()` dans `apps/api/src/infrastructure/llm/providers/adapter.py` lit le cache DB, puis les variables déclarées dans `_ENV_FALLBACK`. Sans clé, il renvoie `API_KEY_NOT_CONFIGURED` pour permettre le démarrage ; cela n'autorise pas un appel fonctionnel au fournisseur. Supprimer la clé stockée ne supprime donc pas une éventuelle clé d'environnement de cet adaptateur. La bibliothèque Fish Audio et ses contrôles de choix lisent la clé DB et la vérifient à nouveau avant une écriture dépendant de ce compte.

### Écriture des clés et autorité courante

Les mises à jour et suppressions verrouillent la ligne fournisseur avant de relire et verrouiller le compte administrateur actif et non supprimé. Le rôle reste protégé jusqu'au commit de l'écriture et de son audit ; une révocation pendant une attente refuse l'action en 403. Cet ordre fournisseur puis utilisateur correspond aux écritures de choix de voix qui retiennent une clé courante.

Le helper partagé avec le bootstrap utilise un UPSERT PostgreSQL atomique. Deux premières écritures concurrentes ne produisent pas une violation d'unicité ; l'appelant conserve la responsabilité du commit. Le résultat rafraîchit aussi une ligne ORM déjà chargée, pour que le rechargement du cache voie bien la nouvelle valeur. Les audits conservent le fournisseur et l'acteur, jamais la clé.

> **Scope**: the Admin UI manages the model and native decision slots declared by `LLM_TYPES_REGISTRY`, including the JEV usages added from `jev_registry.py`. Native decision slots do not accept chat parameters. Infrastructure LLM configuration (Excalidraw, MCP description generation) remains in `.env` through `MCPSettings`; provider API keys remain instance fallbacks. The registry is the authority for the current slot set.

### Contraintes Provider (filtrage automatique dans `adapter.py`)

| Provider | temperature | top_p | frequency_penalty | presence_penalty | reasoning_effort | Notes |
|----------|:-----------:|:-----:|:-----------------:|:----------------:|:----------------:|-------|
| **OpenAI** (standard) | 0-2.0 | 0-1.0 | -2 à 2 | -2 à 2 | — | Tous paramètres supportés |
| **OpenAI** (standard: gpt-4o, gpt-4.1, etc.) | 0-2.0 | 0-1.0 | -2 à 2 | -2 à 2 | — | Tous paramètres supportés |
| **OpenAI** (reasoning: o-series, gpt-5, gpt-5-mini/nano) | **omis** | **omis** | **omis** | **omis** | varies¹ | `is_reasoning_model` flag from `llm_models` catalogue (DB-source-of-truth, [ADR-078](../architecture/ADR-078-LLM-Catalogue-DB-Source-Of-Truth.md)); `REASONING_MODELS_PATTERN` regex used as fallback |
| **OpenAI** (gpt-5.1/5.2 + effort=none) | 0-2.0 | 0-1.0 | **omis** | **omis** | incl. `none` | Sampling params réactivés |
| **Anthropic** (claude-3-7+, claude-4.x) | 0-**1.0** (cappé) | **omis** (conflit temp+top_p) | **omis** | **omis** | low/medium/high (→ `effort`) | |
| **Anthropic** (claude-3-5-sonnet) | 0-**1.0** (cappé) | **omis** | **omis** | **omis** | — | Pas de thinking |
| **Gemini** (2.5-flash, 2.5-pro, 3+) | 0-2.0 | 0-1.0 | **omis** | **omis** | low/high (→ `thinking_level`) | medium→low |
| **Gemini** (2.0-flash, *-lite) | 0-2.0 | 0-1.0 | **omis** | **omis** | — | Pas de thinking |
| **DeepSeek** (chat V3, legacy) | 0-2.0 | 0-1.0 | 0-2.0 | 0-2.0 | — | max_tokens cap 8192 |
| **DeepSeek** (reasoner R1, legacy) | **omis** | **omis** | **omis** | **omis** | — | Pas de tools, cap 64000 |
| **DeepSeek famille thinking** (`deepseek-flash`, `deepseek-v4-pro`, alias retiré `deepseek-v4-flash`) | 0-2.0⁷ | ✅⁷ | ✅⁷ | ✅⁷ | none/low/high/max (→ `thinking.type` + `reasoning_effort`) | max_tokens plafonné au `max_output_tokens` du catalogue (64000 par défaut) et la réflexion compte DEDANS. Voir [LLM_PROVIDER_CONSTRAINTS.md §DeepSeek](./LLM_PROVIDER_CONSTRAINTS.md) pour le mapping complet et les contraintes structured output |
| **Perplexity** | 0-2.0 | 0-1.0 | 1.0-2.0³ | -2 à 2 | — | freq_penalty multiplicatif. Base URL paramétrable via `PERPLEXITY_BASE_URL` (v1.19.1+) |
| **Ollama** | 0-2.0 | 0-1.0 | ✗² | ✗² | none/low/medium/high/max sur un modèle `thinking`, `none` seul sinon (échelle déclarée par le serveur à la découverte, ADR-267) | Client natif `langchain-ollama`. URL racine via `OLLAMA_BASE_URL` ou l'admin (`/v1` toléré) ; `max_tokens` → `num_predict` ; `num_ctx` demandé = fenêtre comptée (champ « Fenêtre de contexte » du poste, sinon max du modèle — plafonné en local, entier en cloud, ADR-278) ; usage natif |

¹ reasoning_effort par modèle : o1-mini (non supporté), o1/o3/o4-mini (low/medium/high), gpt-5/5-mini (minimal/low/medium/high), gpt-5.1 (none/low/medium/high), gpt-5.2 (none/minimal/low/medium/high/xhigh)
² Ollama: `frequency_penalty` et `presence_penalty` ne sont pas exprimables par le client natif (`repeat_penalty` est un autre bouton) — champs masqués dans l'admin, valeurs ignorées (ADR-267)
³ Perplexity: `frequency_penalty` utilise une plage multiplicative (1.0=pas de pénalité, 2.0=maximum), différent de l'additive OpenAI

⁷ DeepSeek V4: temperature/top_p/penalties sont **silencieusement ignorés par l'API** quand thinking est activé (`reasoning_effort != none`). L'adapter les strip localement pour fidélité du log. Avec thinking activé + structured output forcé via `tool_choice` (ce que LangChain `with_structured_output(method="function_calling")` produit), l'API retourne 400 — le dispatch automatique vers JSON-mode fallback dans `structured_output.py` rend cela transparent. Base URL hardcodée via `langchain-deepseek`.

> Les paramètres **omis** sont automatiquement filtrés par `ProviderAdapter` avant l'appel API.
>
> **Admin UI — DB-driven sampling matrix (v1.20.1+)** : la fenêtre Configuration LLM ne calcule plus la visibilité des sliders via une regex côté frontend. Chaque modèle de `llm_models` porte 4 colonnes booléennes (`supports_temperature`, `supports_top_p`, `supports_frequency_penalty`, `supports_presence_penalty`) qui drivent **paramètre par paramètre** l'affichage des sliders. Le widget de raisonnement, lui, n'est plus déclaré : il est **dérivé** du profil résolu que publie `/llm-config/metadata` (famille, échelle acceptée, extinction possible, budget exprimable et ses bornes, exclusion du raisonnement de la réponse). Le catalogue n'y garde qu'un mot : `reasoning_enum_values`, qui **restreint** l'échelle d'un modèle sans jamais l'élargir (ADR-245, v1.32.0 — les colonnes `reasoning_widget` et `reasoning_budget_range` sont supprimées). Le `ProviderAdapter` reste l'autorité finale (philosophie A : "raw truth"), mais l'admin n'a plus aucune chance de saisir une valeur que l'API rejetterait.
>
> Pour la matrice complète par modèle, voir [LLM_PROVIDER_CONSTRAINTS.md](./LLM_PROVIDER_CONSTRAINTS.md). Pour la saisie de l'identité de raisonnement dans l'admin Tarification, voir [LLM_REASONING_IDENTITY.md](./LLM_REASONING_IDENTITY.md).

---

## Fichiers Clés

### Backend

| Fichier | Rôle |
|---------|------|
| `domains/llm_config/constants.py` | `LLM_TYPES_REGISTRY` (slot metadata, including the JEV registry expansion) + `LLM_DEFAULTS` (default configuration) |
| `domains/llm_config/models.py` | Tables `provider_api_keys` + `llm_config_overrides` |
| `domains/llm_config/schemas.py` | Schemas Pydantic (request/response) |
| `domains/llm_config/cache.py` | `LLMConfigOverrideCache` — cache in-memory (sync read, async populate) |
| `domains/llm_config/service.py` | `LLMConfigService` — CRUD + merge + audit |
| `domains/llm_config/reasoning_validation.py` | `validate_reasoning_effort` (levant, 422) — interroge `resolve_reasoning_profile`, la fonction qu'utilise aussi le traducteur |
| `domains/llm_config/router.py` | Endpoints REST admin (`/admin/llm-config/`) |
| `core/llm_config_helper.py` | `get_llm_config_for_agent()` / `merge_config()` — défauts code + cache ; `reasoning_effort` est simplement hérité (ADR-245) |

### Frontend

| Fichier | Rôle |
|---------|------|
| `types/llm-config.ts` | Interfaces TypeScript (miroir des schemas backend) |
| `hooks/useLLMConfig.ts` | Hook React (queries + mutations) |
| `components/settings/AdminLLMConfigSection.tsx` | Composant admin (providers + types + dialog édition) |
| `components/settings/llm-config/ReasoningWidget.tsx` | Widget `reasoning_effort` (rendu piloté par le profil résolu publié par l'API) |
| `components/settings/llm-config/reasoningHelpers.ts` | `coerceReasoningEffortForModel` — normalise `reasoning_effort` au changement de modèle |

---

## API Endpoints

Tous les endpoints requièrent le rôle **superuser**.

| Méthode | Path | Description |
|---------|------|-------------|
| `GET` | `/admin/llm-config/providers` | Liste status clés API (masquées) |
| `PUT` | `/admin/llm-config/providers/{provider}` | Met à jour clé API (encrypted) |
| `DELETE` | `/admin/llm-config/providers/{provider}` | Supprime clé API (provider indisponible) |
| `GET` | `/admin/llm-config/types` | Liste tous les LLM types avec config effective |
| `GET` | `/admin/llm-config/types/{llm_type}` | Config d'un LLM type |
| `PUT` | `/admin/llm-config/types/{llm_type}` | Met à jour config (full replace) |
| `POST` | `/admin/llm-config/types/{llm_type}/reset` | Reset vers défauts code |
| `GET` | `/admin/llm-config/metadata/models` | Modèles disponibles par provider (static profiles) ; `live_catalogues` nomme le serveur Ollama configuré et les genres qu'un de ses modèles peut avoir (`chat`, `embedding`, `tts`, `audio`), pour qu'un poste de voix puisse le choisir avant toute découverte (ADR-267, amendement 2026-12-04) |
| `GET` | `/admin/llm-config/providers/ollama/models` | Modèles Ollama installés (discovery dynamique) |

### Dynamic Ollama Model Discovery

L'endpoint `/providers/ollama/models` utilise une discovery en deux phases :
1. `GET /api/tags` — liste tous les modèles installés (noms, tailles, familles)
2. `POST /api/show` × N — interroge les **capabilities réelles** de chaque modèle en parallèle (`tools`, `vision`, `thinking`, `embedding`)

Le champ `source` dans la réponse indique la provenance :
- `"live"` — modèles et capabilities récupérés en temps réel depuis le serveur Ollama
- `"fallback"` — profils par défaut conservateurs (Ollama injoignable). Note v1.19.0+ : la constante `FALLBACK_PROFILES` (~750 lignes) a été supprimée ([ADR-078](../architecture/ADR-078-LLM-Catalogue-DB-Source-Of-Truth.md)) ; les profils servis viennent désormais soit du `ModelCapabilitiesCache` (catalogue DB) si le modèle y est connu, soit de défauts conservateurs Python définis localement dans `model_profiles._get_fallback_profile()`.

Les résultats sont cachés en mémoire pendant 60 secondes (`OLLAMA_MODEL_CACHE_TTL_SECONDS`). Le timeout HTTP est de 5 secondes par requête (`OLLAMA_DISCOVERY_TIMEOUT_SECONDS`). Si `/api/show` échoue pour un modèle spécifique, ses capabilities sont vides (isolation par modèle). Si `/api/tags` échoue, l'endpoint retourne les profils statiques connus (dégradation gracieuse).

Chaque rechargement de la configuration (démarrage, enregistrement d'un poste par l'admin, invalidation inter-workers) relance la découverte quand l'adresse Ollama a changé, jamais à chaque fois : une adresse qui n'a rien répondu n'est redemandée qu'au plus une fois par `OLLAMA_DISCOVERY_RETRY_SECONDS` (`0` = à chaque rechargement). Redemandée à chaque rechargement, elle faisait attendre le timeout de découverte à chaque enregistrement, sur chaque worker (production, 17/10/2026 — [ADR-267](../architecture/ADR-267-Ollama-Native-Provider-And-Discovered-Capabilities.md)). L'endpoint ci-dessus, lui, interroge toujours le serveur.

Le frontend déclenche ce fetch uniquement quand l'admin sélectionne Ollama comme provider dans le dialog de configuration d'un LLM type (pas au chargement de la page).

Le genre d'un modèle découvert vient de ses capacités (`_discovered_kind`) : `speech` en fait un modèle de synthèse (`tts`), `audio` seul un modèle de transcription, et un modèle de chat qui accepte AUSSI l'audio reste `chat` en le disant (`supports_audio_input`) — il peut alors tenir le poste `voice_transcription` (un seul prédicat, `model_profiles.serves_kind`). Les voix d'un modèle de synthèse sont les siennes : le sélecteur les demande pour le modèle choisi (`GET /admin/voice/voices?provider=ollama&model=…`).

### Sémantique PUT (Full Replace)

Chaque PUT remplace **toute** la row d'override. Le frontend envoie l'état complet :
- Un champ `null` = utiliser le défaut code (`LLM_DEFAULTS`)
- Un champ non-null = override appliqué
- Sélectionner un modèle/provider qui rend la forme du `reasoning_effort` courant incompatible le remet à `null` côté frontend avant l'envoi (cf. la section « Cohérence `reasoning_effort` ↔ modèle » ci-dessus) ; le write path le revalide de toute façon contre le modèle effectif.

---

## Cache In-Memory

### Pourquoi un cache in-memory ?

`get_llm()` est **synchrone** — impossible de faire un lookup async Redis/DB. Le cache in-memory (`dict` Python) offre :
- Lecture synchrone en mémoire, sans requête SQL sur ce chemin
- Peuplé async au startup depuis la DB
- Invalidé directement par le service admin après chaque modification

### Lifecycle

```python
# Startup (lifespan → startup/caches.py::init_config_caches, ADR-123)
await LLMConfigOverrideCache.load_from_db(db)

# Admin modifie une config
await service.update_config(...)
await LLMConfigOverrideCache.invalidate_and_reload(db)  # Automatique

# Runtime (get_llm factory, sync)
override = LLMConfigOverrideCache.get_override("planner")  # Dict lookup
api_key = LLMConfigOverrideCache.get_api_key("openai")     # Dict lookup
```

### Multi-Workers (ADR-063)

Cross-worker cache invalidation is handled via Redis Pub/Sub (ADR-063). When `invalidate_and_reload()` is called, it reloads locally then publishes an event to `cache:invalidation` Redis channel. Other workers' subscriber tasks receive the event and call `load_from_db()`. The publisher PID is included to skip self-reload. See `src/infrastructure/cache/invalidation.py`.

---

## Types LLM

> The current exhaustive list is `LLM_TYPES_REGISTRY` (`src/domains/llm_config/constants.py`), expanded from the native usages in `jev_registry.py`. The table below presents the main categories.

### Catégories

| Catégorie | Types |
|-----------|-------|
| **Pipeline** | `semantic_pivot`, `query_analyzer`, `planner`, `semantic_validator`, `compaction`, `initiative`, `react_agent` |
| **Agents Domaine** | `emails_agent`, `browser_agent`, `subagent`, `mcp_react_agent`, `mcp_app_react_agent` |
| **Query & Response** | `query_agent`, `response` |
| **HITL** | `hitl_classifier`, `hitl_question_generator`, `hitl_plan_approval_question_generator` |
| **Memory** | `memory_extraction`, `memory_reference_extraction`, `memory_reference_resolution` |
| **Background** | `interest_extraction`, `interest_content`, `heartbeat_decision`, `heartbeat_message`, `broadcast_translator`, `personality_translation` |
| **Specialized** | `voice_comment`, `mcp_description`, `tool_assist`, `email_digest`, `vision_analysis` |

`mcp_app_react_agent` is the iterative sub-agent for MCP App servers (with interactive widgets like Excalidraw), auto-selected when `app_resource_uri` is present.

### Couleur des cartes : le niveau de puissance

Chaque carte de l'écran porte une teinte pâle selon le **niveau de puissance** que le poste demande, déclaré par poste dans `LLM_TYPES_REGISTRY` (`power_tier`) : **faible** en vert (`success`), **moyen** en bleu (`primary`, la teinte d'accent du thème), **élevé** en rouge (`destructive`) ; un poste sans niveau garde la carte neutre (décisions JEV, voix, images). Le niveau ne suit **jamais** le modèle configuré : pointer un poste vers un autre modèle ne change pas sa couleur (règle du propriétaire, 2026-12-05).

Il a été recalibré le 2026-12-05 sur la configuration de production, jugée représentative, selon la table du propriétaire : Haiku 5.5 sans effort jusqu'à `medium` → faible ; Sonnet 5.5 sans effort ou `low` → moyen ; Sonnet 5.5 à partir de `medium`, et tout DeepSeek → élevé ; le reste sans niveau. Résultat : 34 postes faibles, 2 moyens, 33 élevés, 20 sans niveau. L'ancien niveau « critique » (orange) a disparu. Le vocabulaire web est tenu à celui de l'API par `tests/unit/domains/llm_config/test_power_tier.py`.

---

## Sécurité

- **Clés API jamais retournées en clair** : masquage `****...{4 derniers chars}`
- **Encryption at rest** : Fernet (via `encrypt_data()` / `decrypt_data()`)
- **Clés décryptées en mémoire** pour les appels et les contrôles de compte courant ; les écritures dépendantes d'une clé relisent aussi la ligne SQL chiffrée sous verrou, sans publier cette clé ni son empreinte
- **Audit trail** : toutes les actions admin logguées via `AdminAuditLog` (IP, user-agent, action, details)
- **Accès superuser only** : `get_current_superuser_session` dependency

---

## Tests

### Backend

```bash
# Tests unitaires
.venv/Scripts/pytest tests/unit/domains/llm_config/ -v

# Tests spécifiques
.venv/Scripts/pytest tests/unit/domains/llm_config/test_constants.py -v  # Registry/defaults consistency
.venv/Scripts/pytest tests/unit/domains/llm_config/test_cache.py -v      # Cache sync reads
.venv/Scripts/pytest tests/unit/domains/llm_config/test_config_helper.py -v  # Config resolution
```

---

## Nettoyage Futur

Les settings historiques (`core/config/llm.py`, `agents.py`, etc.) doivent être examinés avec leurs lecteurs avant toute suppression au profit de `LLM_DEFAULTS`. Les chemins à vérifier comprennent :
- `bootstrap.py` (logging)
- Les builders d'agents (paramètre `llm_model`)
- Services (response_node, semantic_validator, hitl, interests, heartbeat, voice)

Une valeur encore lue au démarrage ou à l'exécution ne peut pas être retirée sur la seule base de sa présence dans les défauts du registre.
