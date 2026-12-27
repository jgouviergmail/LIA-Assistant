# LLM Providers - Guide de Configuration

**Statut** : Actif
**Derniere mise a jour** : 2026-10-18 (un poste se configure par l'Admin UI, jamais par `.env`)
**Fichiers sources** : `apps/api/src/domains/llm_config/constants.py`, `apps/api/src/infrastructure/llm/providers/adapter.py`, `apps/api/src/infrastructure/llm/providers/_deepseek_patched.py`

---

## Table des matieres

1. [Vue d'ensemble](#vue-densemble)
2. [Providers supportes](#providers-supportes)
3. [Modeles par provider](#modeles-par-provider)
4. [Parametres d'un poste](#parametres-dun-poste)
5. [Parametres par provider : compatibilite](#parametres-par-provider--compatibilite)
6. [Configuration avancee (PROVIDER_CONFIG)](#configuration-avancee-provider_config)
7. [LLM Types (composants configurables)](#llm-types-composants-configurables)
8. [Fallback et resilience](#fallback-et-resilience)
9. [Contraintes et incompatibilites](#contraintes-et-incompatibilites)
10. [Exemples de configuration](#exemples-de-configuration)

---

## Vue d'ensemble

Chaque composant LLM (planner, response, boucles d'agents, services auxiliaires...) est un **poste** de `LLM_TYPES_REGISTRY`, configure independamment par un seul mecanisme :

- **Valeurs par defaut** : `LLM_DEFAULTS` (`apps/api/src/domains/llm_config/constants.py`).
- **Overrides** : Settings > Administration > LLM Configuration, stockes en base (`llm_config_overrides`) et appliques aux operations suivantes sans redemarrage. Voir [LLM_CONFIG_ADMIN.md](./LLM_CONFIG_ADMIN.md).

Aucune variable d'environnement ne configure un poste : les anciens reglages `{TYPE}_LLM_*` ont ete retires (ADR-244, amendement 2026-10-18 b) et `Settings` ignore ceux qu'un `.env` porterait encore.

**Flux** : `LLM_DEFAULTS` (code) → override en base (Admin UI) → config effective → `ProviderAdapter.create_llm()` → `BaseChatModel`

---

## Providers supportes

| Provider | Valeur `provider` | Cle API requise | SDK LangChain | Notes |
|----------|---------------|-----------------|---------------|-------|
| **OpenAI** | `openai` | `OPENAI_API_KEY` | `langchain-openai` | Provider principal. Responses API pour cache ameliore |
| **Anthropic** | `anthropic` | `ANTHROPIC_API_KEY` | `langchain-anthropic` | Prompt caching automatique (beta header) |
| **DeepSeek** | `deepseek` | `DEEPSEEK_API_KEY` | `langchain-deepseek` | API compatible OpenAI. Thinking mode via model name |
| **Gemini** | `gemini` | `GOOGLE_GEMINI_API_KEY` | `langchain-google-genai` | Google AI. Parametrage different des autres |
| **Qwen** | `qwen` | `QWEN_API_KEY` | `langchain-openai` (compat) | Alibaba Cloud. DashScope OpenAI-compatible API |
| **Ollama** | `ollama` | _(aucune)_ | `langchain-ollama` (natif, ADR-267) | Deploiement local ou cloud Ollama. `OLLAMA_BASE_URL` requis ; la fenêtre de contexte se règle PAR POSTE (ADR-278) |
| **Perplexity** | `perplexity` | `PERPLEXITY_API_KEY` | `langchain-openai` (compat) | Search-augmented. Pas de tools/structured output |

### Ou vivent les cles API

> **La base de donnees est la source de verite, pas le `.env`.** Depuis la
> migration `2026_03_08_0002-migrate_env_keys_to_db.py`, la table chiffree
> `provider_api_keys` (`src/domains/llm_config/models.py` — *"sole source of
> truth"*) porte les cles des providers, saisies via l'administration LLM.
> `ANTHROPIC_API_KEY`, `DEEPSEEK_API_KEY` et `QWEN_API_KEY` ne sont plus lus
> depuis l'environnement et **sont absents de `.env.example`** : les definir
> n'a aucun effet. La colonne « Cle API requise » du tableau ci-dessus nomme
> donc l'entree attendue **en base**, pas une variable d'environnement.

Restent dans le `.env` les cles qui servent hors du chat (voir `.env.example`) :

```bash
OPENAI_API_KEY=sk-...                   # embeddings et usages hors chat
GOOGLE_GEMINI_API_KEY=AI...
PERPLEXITY_API_KEY=pplx-...
OLLAMA_BASE_URL=http://localhost:11434  # URL du serveur Ollama local (pas une cle) ; avec ou sans /v1
```

---

## Modeles par provider

### OpenAI

| Modele (valeur `.env`) | Context | Max Output | Type | Prix (input/output $/1M) |
|------------------------|---------|------------|------|--------------------------|
| `gpt-4.1` | 1M | 32K | Standard | $2.00 / $8.00 |
| `gpt-4.1-mini` | 1M | 16K | Standard | $0.40 / $1.60 |
| `gpt-4.1-nano` | 1M | 16K | Standard | $0.10 / $0.40 |
| `gpt-4o` | 128K | 16K | Standard | $2.50 / $10.00 |
| `gpt-4o-mini` | 128K | 16K | Standard | $0.15 / $0.60 |
| `gpt-5` | 1M | 65K | **Reasoning** | $1.25 / $10.00 |
| `gpt-5-mini` | 1M | 16K | **Reasoning** | $0.25 / $2.00 |
| `gpt-5-nano` | 1M | 16K | **Reasoning** | $0.05 / $0.40 |
| `gpt-5.1` | 1M | 65K | **Reasoning** | $1.25 / $10.00 |
| `gpt-5.2` | 1M | 65K | **Reasoning** | $1.75 / $14.00 |
| `gpt-5.4` | 1M | 65K | **Reasoning** | $2.50 / $15.00 |
| `gpt-5.4-mini` | 1M | 16K | **Reasoning** | $0.75 / $4.50 |
| `gpt-6-astra` | 1,05M (922K en entrée) | 128K | **Reasoning** (`low`→`max`, pas de `none`) | Voir le seed de référence |
| `gpt-6-sol` | 1,05M (922K en entrée) | 128K | **Reasoning** (`none`→`max`) | Voir le seed de référence |
| `gpt-6-luna` | 1,05M (922K en entrée) | 128K | **Reasoning** (`none`→`max`) | Voir le seed de référence |
| `gpt-6.1-sol` | 1,05M (922K en entrée) | 128K | **Reasoning** (`low`→`max`, pas de `none` : 400 mesuré) | Voir le seed de référence |
| `gpt-6.1-terra` | 1,05M (922K en entrée) | 128K | **Reasoning** (`none`→`max`) | Voir le seed de référence |
| `gpt-6.2-astra` | 1,05M (922K en entrée) | 128K | **Reasoning** (`low`→`max`, pas de `none` : l'API le refuse) | Voir le seed de référence |
| `gpt-6.2-sol` | 1,05M (922K en entrée) | 128K | **Reasoning** (`low`→`max`, pas de `none` : l'API le refuse) | Voir le seed de référence |
| `o4-mini` | 200K | 100K | **Reasoning** | $1.10 / $4.40 |
| `o3` | 200K | 100K | **Reasoning** | $2.00 / $8.00 |
| `o3-mini` | 200K | 100K | **Reasoning** | $1.10 / $4.40 |
| `o1` | 200K | 100K | **Reasoning** | $15.00 / $60.00 |
| `o1-mini` | 128K | 65K | **Reasoning** | $1.10 / $4.40 |

**Modèles de reasoning** : le catalogue (`llm_models.is_reasoning_model`) l'emporte ; pour un modèle qu'il ne connaît pas, `REASONING_MODELS_PATTERN` (`core/constants.py`) sert de repli (`is_reasoning_model`, `model_capabilities_cache.py`) :
- `temperature` est **automatiquement omis** (doit être 1.0 ou absent)
- `top_p`, `frequency_penalty`, `presence_penalty` sont **automatiquement retirés**
- `reasoning_effort` : l'échelle acceptée est celle du profil résolu par modèle (ADR-245), publiée par `/llm-config/metadata` — jamais une liste fixe

**GPT-6** : passe par l'API Responses (`is_responses_api_eligible`) — en Chat Completions, l'appel de fonctions n'est accepté qu'avec `reasoning_effort=none`. Une règle de facturation d'OpenAI que LIA n'exprime pas, et qui rend la facture réelle PLUS élevée : au-delà de 272K jetons d'entrée, la requête entière est facturée 2× en entrée et en cache, 1,5× en sortie. La fenêtre d'un poste peut être ramenée à 272K (ADR-278) pour rester dans la tarification courte.

**Cache de prompt de GPT-5.6 et GPT-6** (ADR-306) : ces deux générations mettent en cache par point d'arrêt et facturent une écriture 1,25× l'entrée — le `cache_write_multiplier` de tout tarif OpenAI ; les modèles antérieurs ne signalent aucune écriture et n'en facturent pas (mesuré sur douze d'entre eux). Le point d'arrêt qu'OpenAI place par défaut, à la fin du dernier message éligible, couvrait le contexte du tour : chaque appel réécrivait tout son prompt et n'en relisait rien. `providers/openai_payload.py` pose donc un point d'arrêt à la fin du préfixe statique (marqueur `DYNAMIC CONTEXT`) et garde le mode implicite, dont les boucles d'outils ont besoin — mesuré : 2 832 jetons relus à 0,1× au lieu de 2 873 réécrits à 1,25×. Seules les familles déclarées (`gpt-6`, `gpt-6.1`, `gpt-6.2`, `gpt-5.6`) le reçoivent : les modèles antérieurs refusent ce champ (400). `gpt-6.1` est une famille à part, mesurée le 2026-09-30 sur `gpt-6.1-sol` (1 454 jetons écrits au point d'arrêt, relus en entier à l'appel suivant) : un nom n'appartient à une famille que s'il la prolonge d'un tiret. `gpt-6.2` (Astra, Sol) est déclarée le 2026-11-18 sur la foi du guide d'OpenAI, qui nomme ces deux modèles et écrit ses exemples sur `gpt-6.2-sol` ; elle n'est pas mesurée (aucun appel payant).

### Anthropic

Modèles du catalogue (`llm_models`, tarifs dans `llm_model_pricing` : seed de
référence + migrations `c3e7a1f5d9b2`, `fc0147eeb095`, `36ecac9a51ea`, `5cccb7a8d77f` et
`35eb3a80c073` pour les instances déjà en place) : `claude-fable-5-2`, `claude-fable-5-1`,
`claude-fable-5`, `claude-opus-5-6`, `claude-opus-5-5`, `claude-opus-5`,
`claude-sonnet-5-6`, `claude-sonnet-5-5`, `claude-sonnet-5`, `claude-haiku-5-5`, `claude-opus-4-8`, `claude-opus-4-7`, `claude-opus-4-6`,
`claude-sonnet-4-6`, `claude-opus-4-5`, `claude-sonnet-4-5`, `claude-haiku-4-5` — plus
les deux `claude-3-5-*`, retirés par l'éditeur et encore actifs au catalogue (leur
retrait passe par le flux d'ADR-244). Fenêtres, plafonds de sortie et prix vivent
dans le catalogue et l'écran d'administration des tarifs : ce document ne les recopie
pas.

**Notes Anthropic** (ADR-306) :
- **Ce que chaque génération accepte est déclaré UNE fois**, mesuré sur l'API :
  `core/claude_surface.py` — forme de la réflexion (aucune, budget, adaptative,
  adaptative à la demande avec `display`, active par défaut, active sauf `between_tools`,
  toujours active), profondeur
  appliquée quand aucun niveau n'est choisi, échantillonnage accepté ou refusé,
  `tool_choice` forcé accepté ou refusé, blocs de réflexion liés à leur conversation.
  L'adaptateur (`providers/anthropic_kwargs.py`), les profils de raisonnement, la sortie
  structurée et le verrou de température de l'écran d'administration la lisent — jamais
  un nom de modèle.
- `top_p`, `frequency_penalty`, `presence_penalty` ne sont jamais envoyés. La
  température n'est pas envoyée à partir d'Opus 4.7 (l'API la refuse) ni pendant une
  réflexion.
- **Réflexion** : par le niveau de raisonnement du poste (ADR-245), jamais par
  `PROVIDER_CONFIG`. Elle ne se désactive pas sur Fable 5, Fable 5.1, Fable 5.2,
  Opus 5.5, Opus 5.6 et Sonnet 5.6 (Fable 5.2 garde la surface de Fable 5.1 —
  `tool_choice` forcé refusé, réflexion liée à sa conversation, sur tout compte quel que
  soit son âge ; mesuré sur l'API le 2026-11-11 ; Opus 5.6 et Sonnet 5.6 gardent celle
  d'Opus 5.5, profondeur implicite `medium`, sur tout compte elles aussi, et Sonnet 5.6
  refuse `between_tools` ; lu dans la documentation de l'éditeur le 2026-12-21 et sur la
  fiche de chaque modèle, `GET /v1/models/{id}` ; les requêtes que LIA leur envoie ont été
  acceptées par l'API le 2026-12-22, ADR-306 et ADR-404) ; elle
  est active quand aucun niveau n'est choisi sur Opus 5, Sonnet 5, Sonnet 5.5 et
  Haiku 5.5 (profondeur implicite `medium` sur ce dernier, qui accepte `disabled`
  jusqu'à l'effort `high` et, seul parmi les générations qui lient leur réflexion, un
  `tool_choice` forcé ; lu dans la documentation de l'éditeur, non mesuré). Sonnet
  5.5 refuse `disabled` : son niveau `none` est rendu `thinking: {type: "between_tools"}`,
  qui coupe la seule réflexion en amont (les notes entre deux appels d'outils restent),
  sans effort ni `block_binding` (deux 400 à côté de cette forme ; lu dans la
  documentation de l'éditeur, non mesuré faute de crédit). Ses jetons sont
  comptés dans `max_tokens` : le garde de budget refuse un poste dont le plafond ne
  laisse pas de place à la réponse, profondeur implicite comprise.
- **Cache de prompt** : une politique unique (`providers/anthropic_payload.py`) — le
  préfixe statique est marqué au marqueur `DYNAMIC CONTEXT` quelle que soit la forme du
  système ; dans une boucle d'outils seulement, la fin de l'historique devient un point
  de relecture (le tour suivant y relit tout son historique au lieu de le réécrire) et
  le point d'arrêt glissant couvre la fin de la requête ([ADR-362](../architecture/ADR-362-Claude-Cross-Turn-Cache-History-Read-Point-Hour-Lifetime-And-Prior-Thinking.md)). Les deux points relus d'un tour à l'autre — le préfixe statique et la fin de
  l'historique — vivent une heure pour un tour qu'une personne attend, en échanges
  fréquents (`PROMPT_CACHE_EXTENDED_TTL_ENABLED`) ; le glissant garde 5 minutes. Une
  écriture est facturée 1,25× l'entrée pour 5 minutes, 2× pour une heure
  (`cache_write_multiplier` et `cache_write_extended_multiplier` du tarif), une lecture
  au prix « cache » de la ligne tarifaire. Une réponse en flux ne dit quelles écritures
  valent une heure qu'à son début : le crochet de flux (`providers/anthropic_hooks.py`)
  recopie ce détail, sans quoi elles seraient facturées au tarif de 5 minutes.
- **Réflexion des tours précédents** (ADR-362) : rendue au modèle qui l'a écrite quand sa
  génération la garde sans la lier à sa conversation
  (`ClaudeSurface.preserves_prior_turn_thinking`, `PRIOR_TURN_THINKING_REPLAY_ENABLED`),
  retirée partout ailleurs, chaque fois pour une raison comptée
  (`providers/anthropic_thinking.py`, sur les messages LangChain, avant le formatage) ;
  celle de la boucle en cours est toujours rejouée.
- Sur les générations qui lient un bloc de réflexion à la conversation qui l'a produit
  (`ClaudeSurface.binds_thinking_to_conversation`), la requête porte l'en-tête bêta
  `thinking-binding-controls-2026-08-01` et `prefix_mismatch_behavior: drop_block`,
  filet pour un historique tronqué en cours de boucle.
- **Sortie structurée non conforme** : Opus 5.6 et Sonnet 5.6 peuvent rendre, en HTTP 200,
  `stop_reason: "schema_enforcement_failed"` — contenu absent, coupé ou faux. La réponse est
  écartée avant toute lecture et toute réparation (`output_truncation.is_schema_unmatched`),
  comptée `rejected`, et redemandée par les appelants qui relancent, dans leur limite.
- **Réponse déclinée** : l'éditeur peut décliner une demande en HTTP 200
  (`stop_reason: "refusal"`), avec un contenu absent, incomplet, ou un appel d'outil entier
  qu'il ne faut pas lancer. Aucune porte n'en fait une réponse : les mots
  (`llm/answer_text`, ADR-285), la sortie structurée (`structured_output_results.settle_answer`,
  ADR-275) et les boucles d'outils (`nodes/react_output_guard.py`, ADR-310 ;
  `tools/react_runner_closing.py`, ADR-083).
- **Raisonnement demandé par écrit** : les générations dont la ligne porte
  `refuses_written_reasoning` peuvent décliner, catégorie `reasoning_extraction`, un prompt
  qui leur fait écrire leur raisonnement dans la réponse. Les deux prompts qui le demandent
  (boucle ReAct, agent navigateur) ne portent plus cette consigne pour elles, sauf si le
  poste a coupé leur réflexion (`agents/prompts/scratchpad.py`, ADR-310, amendement du
  2026-12-22).
- **Fenêtre de contexte pleine** : `stop_reason: "model_context_window_exceeded"`, sur
  tous les modèles depuis Claude 4.5. La réponse est coupée et traitée comme telle
  (`output_truncation.is_output_truncated`, ADR-275) : elle n'entre pas dans le fil, et
  aucune réparation ne la referme.
- **Recherche d'outils par l'éditeur** (ADR-404) : la requête porte les deux moitiés d'une
  recherche — l'appel et son résultat — ou aucune
  (`providers/anthropic_server_tools.py`) ; une note jointe au tour ou une passe de
  rattrapage retirait le résultat, et l'API refusait le reste du tour.
- **Conservation des données** : Fable 5, Fable 5.1, Fable 5.2 et Opus 5.6 exigent la
  conservation de 30 jours chez l'éditeur. Un compte ordinaire la remplit déjà ; une
  organisation en conservation zéro que l'éditeur n'a pas admise reçoit un 400 à chaque
  requête, et choisit un autre modèle.
- Mode rapide et `inference_geo` non utilisés ; les modèles Mythos (Project Glasswing)
  ne sont pas proposés.

### DeepSeek

| Modele (valeur `.env`) | Context | Max Output | Type | Prix (input/output $/1M) | Cache hit |
|------------------------|---------|------------|------|--------------------------|-----------|
| `deepseek-flash` | 1M | 384K | **Thinking par défaut**, débrayable (V4.1-Flash, vision) | $0.15 / $0.60 hors pointe, $0.30 / $1.20 en pointe | $0.003 / $0.006 |
| `deepseek-v4-pro` | 1M | 384K | **Thinking par défaut**, débrayable (V4-Pro) | $0.66 / $1.98 hors pointe, $1.32 / $3.96 en pointe | $0.022 / $0.044 |
| `deepseek-v4-flash` | 1M | 384K | alias **retiré** (encore accepté, servi par V4.1-Flash) | — | — |
| `deepseek-chat` | 128K | 8K | Standard (V3.2, legacy) | $0.28 / $0.42 | $0.028 |
| `deepseek-reasoner` | 128K | 64K | **Thinking** (V3.2, legacy) | $0.28 / $0.42 | $0.028 |

Les trois premiers forment la **famille thinking** (une seule déclaration, `DEEPSEEK_THINKING_PREFIXES` dans `reasoning/profiles.py`) : même modèle avec ou sans raisonnement, activé **par défaut** et compté **dans** `max_tokens`. Les heures de pointe sont 01:00-04:00 et 06:00-10:00 UTC du lundi au vendredi, le week-end entier en heures creuses (tarif par plages, ADR-223 ; les jours sont portés par les fenêtres depuis l'amendement du 2026-09-23). Mapping complet et contraintes : [LLM_PROVIDER_CONSTRAINTS.md §DeepSeek](./LLM_PROVIDER_CONSTRAINTS.md).

**Distinction thinking / non-thinking** : uniquement par le **nom du modele** choisi pour le poste dans l'Admin UI — par exemple `deepseek-chat` pour `response`, `deepseek-reasoner` pour `planner`.

**Contraintes `deepseek-reasoner`** :
- Pas de support tools -> **interdit** pour les agents domain (contacts, email, calendar, etc.)
- Pas de structured output -> **warning** pour router/planner (JSON mode fallback)
- `reasoning_effort` est **ignore** (parametre OpenAI uniquement)

### Gemini

| Modele (valeur `.env`) | Context | Max Output | Prix (input/output $/1M) |
|------------------------|---------|------------|--------------------------|
| `gemini-4-neon` | 1M (fenêtre partagée) | 65K | Voir le seed de référence (offre payante seulement, sans tarif de lancement). Réflexion obligatoire `low`/`medium`/`high`, `high` par défaut, comme Hydrogen ; Google accepte aussi `xhigh`, que le client Gemini épinglé refuse : il n'est pas proposé |
| `gemini-4-hydrogen` | 1M (fenêtre partagée) | 65K | Voir le seed de référence (Google ne publie aucun tarif de lancement). Réflexion obligatoire `low`/`medium`/`high`, `high` par défaut ; Google accepte aussi `xhigh`, que le client Gemini épinglé refuse : il n'est pas proposé |
| `gemini-4-carbon` | 1M (fenêtre partagée) | 65K | Voir le seed de référence : le tarif normal (celui du 1er décembre 2026) est appliqué d'emblée, sans le tarif de lancement. Réflexion obligatoire `low`/`medium`/`high`, `medium` par défaut |
| `gemini-4-argon` | 1M (fenêtre partagée) | 65K | Comme Carbon : tarif normal appliqué dès le 2026-10-25. Réflexion obligatoire `low`/`medium`/`high`, `medium` par défaut |
| `gemini-3.8-flash` | 1M | 65K | Voir le seed de référence : tarif en vigueur jusqu'au 31/12/2026, doublé le 1er janvier 2027 — à modifier à cette date, rien ne bascule seul. Raisonnement `low`/`medium`/`high` seulement (`minimal` renvoie une erreur) |
| `gemini-3.7-flash` | 1M | 65K | Voir le seed de référence (même échéance du 1er janvier 2027 que 3.8 Flash). Raisonnement `low`/`medium`/`high` |
| `gemini-3.6-flash` | 1M | 65K | Voir le seed de référence (même échéance). Raisonnement `minimal` à `high` |
| `gemini-3.5-flash` | 1M | 65K | Voir le seed de référence. Raisonnement `minimal` à `high` |
| `gemini-3.5-flash-lite` | 1M | 65K | Voir le seed de référence. Raisonnement `minimal` à `high` |
| `gemini-3.1-flash-lite` | 1M | 65K | Voir le seed de référence (version stable de `gemini-3.1-flash-lite-preview` ; raisonnement `minimal` à `high` ; arrêt annoncé le 2027-05-07) |
| `gemini-3.1-pro-preview` | 1M | 65K | Voir le seed de référence. Raisonnement `low`/`medium`/`high` |
| `gemini-3-flash-preview` | 1M | 65K | Voir le seed de référence. Raisonnement `minimal` à `high` |
| `gemini-2.5-pro` | 1M | 65K | Voir le seed de référence. Réflexion obligatoire : budget de 128 à 32 768 jetons, jamais désactivable (mesuré) |
| `gemini-2.5-flash` | 1M | 65K | Voir le seed de référence. Budget de 0 à 24 576 jetons, 0 désactive la réflexion (mesuré) |
| `gemini-2.5-flash-lite` | 1M | 65K | Voir le seed de référence. Plus ouvert aux nouveaux comptes (404 « no longer available to new users », mesuré le 2026-09-26) |

**Notes Gemini** :
- Gemini 4 (Argon, Carbon, Hydrogen) : une fenêtre de 1 048 576 jetons partagée par l'entrée, la réflexion et la sortie (l'API rogne la sortie quand elles la dépassent) ; `temperature`, `top_p` et `top_k` sont ignorés (hors bornes, Hydrogen répond 400) ; cache implicite seulement ; aucune réflexion désactivable, `minimal` refusé. Les instances déjà en place les reçoivent par les migrations `8e4c20f65b91` (Argon) et `c4e19a7b2d60` (Carbon, Hydrogen).
- Cache de prompt : implicite et automatique, relu seulement quand une requête partage un long préfixe identique avec une requête récente. Le minimum documenté est de 4 096 jetons sur les Flash 3.x, mais mesuré le 2026-09-23 sur `gemini-3.7-flash`, aucune requête de 10,3K jetons ou moins n'a jamais rien relu (quatre formes de requête, onze essais, 3 à 15 s d'écart), tandis que des requêtes de 17,8K jetons relisaient ~12,3K ([ADR-309](../architecture/ADR-309-One-Prompt-Layout-For-Every-Cache-Mechanism.md)). LIA lit correctement ce cache (`cached_content_token_count` → `cache_read`) ; le 0 % des nœuds Gemini de production venait de la taille de leurs prompts. Le cache explicite (`cachedContents`) est une ressource facturée à l'heure, non utilisée.
- Modèles vocaux (poste de synthèse vocale, `kind = tts`) : `gemini-3.8-flash-tts`, `gemini-3.8-flash-lite-tts`, `gemini-3.1-flash-tts-preview`, `gemini-2.5-flash-preview-tts` et `gemini-2.5-pro-preview-tts`. Texte en entrée, AUDIO en sortie, facturés sur les jetons que le rapport d'usage du fournisseur déclare (tarifs : le seed de référence ; les deux modèles 3.8 doublent le 1er janvier 2027). Aucun ne réfléchit : le formulaire d'administration ne leur offre aucune profondeur de raisonnement. Mesuré le 2026-09-26 sur l'API Interactions : seuls les deux modèles 3.8 acceptent une direction de style (`speech_metadata`), les trois autres la refusent (400).
- Catalogue aligné le 2026-09-26 sur le site et l'API de Google, qui font référence (fiches modèles, guide de la réflexion, page des dépréciations, liste des modèles que l'API sert ; migration `70fd39bf9e8d`) : fenêtre d'entrée 1 048 576 et sortie 65 536 pour les modèles de chat de la page de tarifs, 8 192 / 16 384 et ni outils ni sortie structurée pour les modèles vocaux, les niveaux de réflexion du guide (Gemini 2.5 compris : `low`, `medium`, `high`), et les dates d'arrêt de la page des dépréciations. Ces dates passent avant celles du registre tiers vendorisé (`catalogue/vendor_announcements.py`) : LiteLLM datait les modèles 2.5 au 2026-10-20, alors que Google les sert jusqu'à nouvel ordre, et `task llm:catalogue:sync` ne le propose plus. Un modèle que l'API ne sert plus est désactivé avec son tarif, sauf si un poste le référence : la famille `gemini-2.0-*`, `gemini-3-pro-preview`, les préversions `09-2025`, `gemini-2.5-flash-image-preview`, `text-embedding-004`, `embedding-001`, et `gemini-3.1-flash-preview-tts` (un nom que l'API n'a jamais servi). Une date passée seule ne suffit pas : Google la qualifie d'arrêt « au plus tôt », et l'API servait encore `gemini-3.1-flash-lite-preview`, `gemini-3-pro-image-preview` et `gemini-embedding-2-preview`.
- `frequency_penalty`, `presence_penalty` sont **automatiquement retires** (non supportes)
- Le parametre `max_tokens` est mappe vers `max_output_tokens` de l'API Gemini

### Qwen (Alibaba Cloud)

| Modèle (valeur config) | Context | Notes |
|------------------------|---------|-------|
| `qwen4-max` | 1M | Tools + Vision (image, vidéo) + Thinking (hybride, actif par défaut chez le fournisseur) ; entrée 991 808, sortie 131 072 hors réflexion |
| `qwen4-35b-a3b` | 1M | Version ouverte de Qwen4 (MoE, ~3 milliards de paramètres actifs) : Tools + Vision + Thinking ; la page annonce « 991K » / « 128K », que le catalogue lit en milliers |
| `qwen3.8-max` | 1M | Tools + Vision + Thinking |
| `qwen3.8-flash` | 1M | Tools + Vision + Thinking, coût réduit |
| `qwen3.7-max` | 1M | Tools + Thinking, texte seul (l'alias pointe l'instantané du 2026-05-20) |
| `qwen3.7-plus` | 1M | Tools + Vision + Thinking |
| `qwen3.7-flash` | 1M | Tools + Vision + Thinking, coût réduit |
| `qwen3.6-plus` | 1M | Tools + Vision + Thinking |
| `qwen3.6-flash` | 1M | Tools + Vision + Thinking, coût réduit, sortie 64K |
| `qwen3-max` | 262K | Pas de vision ; thinking selon le périmètre (Global : non-thinking seul, EU : les deux) |
| `qwen3.5-plus` | 1M | Tools + Vision + Thinking |
| `qwen3.5-flash` | 1M | Tools + Vision + Thinking, coût réduit |

**Notes Qwen** :
- Endpoint international : `https://dashscope-intl.aliyuncs.com/compatible-mode/v1`
- Thinking mode : `enable_thinking` + `thinking_budget` via `extra_body`
- Cache de prompt : deux mécanismes exclusifs l'un de l'autre. Le cache IMPLICITE (préfixe commun d'au moins 1 024 jetons, taux de réussite non garanti, lecture à 20 % du prix d'entrée, sauf la famille qwen3.8 dont le taux n'est publié que dans la console) ne couvre pas tous les modèles : mesuré le 2026-09-23 sur l'endpoint de Francfort (périmètre Global), `qwen3.7-plus`, `qwen3.7-flash`, `qwen3.7-max`, `qwen3.8-flash`, `qwen3.8-max` et `qwen3-max` relisent leur préfixe, tandis que `qwen3.5-flash`, `qwen3.5-plus`, `qwen3.6-flash` et `qwen3.6-plus` n'ont AUCUN cache implicite (la table des modèles du guide DashScope le confirme, dans toutes les régions). Pour ces quatre familles, LIA pose des marqueurs EXPLICITES (`providers/qwen_chat.py`, `ChatQwenCached`, [ADR-309](../architecture/ADR-309-One-Prompt-Layout-For-Every-Cache-Mechanism.md)) : le préfixe système fixe (outils compris) et, dans une boucle d'outils, un marqueur roulant sur le dernier message ; écriture à 125 %, lecture à 10 %, 5 minutes. Mesuré le même jour : `qwen3.6-plus` écrit 5 191 jetons puis les relit, `qwen3.5-flash` 5 198. L'écriture, que DashScope rapporte dans `cache_creation_input_tokens` (champ que langchain ne lit pas), est recopiée dans le champ standard et facturée à ×1,25.
- `frequency_penalty` non supporté (utiliser `presence_penalty`)
- Prix : ceux du seed de référence (`infrastructure/database/seeds/llm_pricing_seed.sql`), jamais recopiés ici. Les modèles ajoutés le 2026-09-23 et les deux Qwen4 ajoutés le 2026-12-04 portent la grille **Allemagne (Francfort), périmètre de déploiement Global**, au prix d'origine (hors promotion). Les deux Qwen4 ont un cache implicite (LIA ne pose donc aucun marqueur) dont le prix de lecture ne suit pas les ratios génériques : `qwen4-35b-a3b` le publie sur sa page, `qwen4-max` seulement dans la console Model Studio, relevée le 2026-12-04 (une lecture explicite y coûte autant qu'une lecture implicite). La facture réelle suit la région que l'instance appelle, et `QWEN_BASE_URL` pointe par défaut la région US. Un modèle à paliers porte son premier palier, qui est son prix pour une requête courte : `qwen3.7-flash` est facturé 3 fois plus cher au-delà de 32K jetons d'entrée par requête, ce que LIA ne sait pas exprimer.
- Génération d'images : `qwen-image-3.0` et `qwen-image-3.0-pro` sont servis par le domaine image, pas par la fabrique de chat — voir [IMAGE_GENERATION.md](IMAGE_GENERATION.md) et [ADR-305](../architecture/ADR-305-Image-Model-Declares-Its-Offer.md). Même clé, même `QWEN_BASE_URL` ; le résultat est une URL valable 24 heures, téléchargée aussitôt.

### Ollama (local)

Modeles courants (le nom depend de ce qui est installe localement) :

| Modele (valeur `.env`) | Context | Notes |
|------------------------|---------|-------|
| `llama3.1` | 128K | Supports tools + JSON mode |
| `llama3.2` | 128K | Supports vision |
| `mistral` | 32K | Supports tools |
| `qwen2.5` | 128K | Supports tools |
| _(tout modele Ollama)_ | Variable | Capacites dependantes du modele |

**Notes Ollama** :
- Cout : **$0** (execution locale)
- API key factice (`"ollama"`) injectee automatiquement
- **Client natif** (`langchain-ollama`, [ADR-267](../architecture/ADR-267-Ollama-Native-Provider-And-Discovered-Capabilities.md)) : LIA parle à `/api/chat`, jamais au pont OpenAI-compatible. Le pont ne permettait ni de couper la pensée, ni de fixer la fenêtre de contexte, ni de lire la trace (mesuré : douze jetons demandés, douze jetons de pensée, réponse vide).
- **URL** : `OLLAMA_BASE_URL` (ou la « clé » Ollama saisie dans l'admin) est la racine du serveur, `http://hote:11434` ; le suffixe `/v1` que le pont exigeait est toléré et retiré (`providers/ollama_urls.py`).
- **Capacités lues sur le serveur** : `/api/show` déclare `tools`, `vision`, `thinking`, `embedding` et la longueur de contexte maximale de chaque tag ; ces profils forment la couche DÉCOUVERTE de `ModelCapabilitiesCache` (provenance `discovered`, en mémoire) et gagnent sur une ligne de seed du même nom. Elle est rafraîchie quand l'ADRESSE change (boot, modification de la clé, invalidation entre workers) — jamais à chaque sauvegarde admin, qui attendrait le délai de découverte si le serveur était injoignable — et à chaque ouverture de la liste des modèles dans l'admin (cache 60 s). Un tag que le serveur ne liste plus disparaît.
- **Raisonnement** : la famille `ollama` a une échelle déclarée par modèle — `none/low/medium/high/max` pour un modèle `thinking`, `none` seul pour les autres. `none` → `think=false` (accepté par tout modèle), un niveau → `think=<niveau>` (refusé en 400 par un modèle qui ne pense pas, ce que l'échelle empêche par construction). Sans instruction sur un modèle pensant, le défaut du serveur est rendu explicite (`reasoning=True`) : la trace arrive SÉPARÉE dans `reasoning_content` et le panneau de progression la diffuse, comme pour DeepSeek. Un modèle sans parseur de pensée qui écrit `<think>` dans le contenu n'est pas nettoyé.
- **Fenêtre de contexte** : ce que LIA compte est ce que LIA demande. `num_ctx` = la fenêtre du POSTE (`llm_config_overrides.context_window`, ADR-278) si l'opérateur en a posé une, sinon ce que le serveur dit du modèle — son maximum, plafonné à `OLLAMA_NUM_CTX_DEFAULT_CAP` (32 768) pour un tag LOCAL et laissé entier pour un tag CLOUD, le plafond protégeant la VRAM de cette machine. Envoyé à chaque appel et lu par `get_effective_context_window_for_slot` (seuil de compaction, budget ReAct, synthèse de réunion). Sans cela, Ollama alloue selon la VRAM (4k sous 24 GiB) et coupe le début du prompt en silence. `ollama ps` (colonne CONTEXT) confirme l'allocation ; un modèle trop grand pour la VRAM est déporté sur CPU, jamais tronqué.
- **Plafond de sortie** : `max_tokens` du slot → `num_predict`, nativement. **Usage** : `prompt_eval_count`/`eval_count` sur chaque réponse, diffusée ou non (mode `native`, ADR-220 amendé). **Sortie structurée** : champ `format` (JSON-schema, contraint par grammaire côté serveur, tout modèle), `native_structured_method`.
- **Non exprimable** : `frequency_penalty` et `presence_penalty` (le client natif ne les porte pas ; `repeat_penalty` est un autre bouton) — masqués dans l'admin. Le `provider_config` d'un slot accepte tout champ de `ChatOllama` (`num_ctx`, `keep_alive`, `top_k`, `seed`, `repeat_penalty`…) ; une clé inconnue est signalée et retirée plutôt qu'ignorée en silence.
- **Capacités et délais** : `tools` (slots agents et ReAct) et `vision` (`vision_analysis`) sont celles du modèle choisi ; le premier appel après cinq minutes d'inactivité recharge le modèle : dimensionner `timeout_seconds` du slot en conséquence. Les tags `*-cloud` apparaissent comme les autres et tournent sur le compte Ollama de l'opérateur.
- **Dynamic discovery** : l'admin UI liste automatiquement les modeles installes via `GET /api/tags` + `POST /api/show` (capabilities reelles par modele, cache 60s, timeout 5s, fallback sur profils statiques)

### Perplexity (search-augmented)

| Modele (valeur `.env`) | Context | Notes |
|------------------------|---------|-------|
| `llama-3.1-sonar-small-128k-online` | 127K | $0.20 / $0.20 |
| `llama-3.1-sonar-large-128k-online` | 127K | $1.00 / $1.00 |
| _(tout modele Perplexity)_ | ~127K | Search-augmented |

**Notes Perplexity** :
- **Pas de tool calling** ni de structured output
- Chaque requete inclut une recherche web automatique
- API compatible OpenAI avec `base_url=https://api.perplexity.ai`

---

## Parametres d'un poste

Chaque poste porte les memes champs, regles dans l'Admin UI :

| Parametre | Type | Range | Description |
|-----------|------|-------|-------------|
| `provider` | string | `openai\|anthropic\|deepseek\|gemini\|qwen\|ollama\|perplexity` | Provider LLM |
| `model` | string | _(voir tableaux ci-dessus)_ | Nom exact du modele |
| `temperature` | float | 0.0 - 2.0 | Creativite (0=deterministe) |
| `top_p` | float | 0.0 - 1.0 | Nucleus sampling |
| `frequency_penalty` | float | -2.0 - 2.0 | Penalite de repetition |
| `presence_penalty` | float | -2.0 - 2.0 | Penalite de presence |
| `max_tokens` | int | > 0 | Tokens max en sortie, tenus au plafond que le catalogue garantit (ADR-244) |
| `reasoning_effort` | intention | echelle ADR-245 | Effort de raisonnement, propose selon le profil du modele |
| `context_window` | int | > 0 | Fenetre demandee et comptee (postes Ollama, ADR-278) |
| `provider_config` | JSON | _(objet JSON)_ | Config avancee provider |

---

## Parametres par provider : compatibilite

Le `ProviderAdapter` filtre automatiquement les parametres non supportes pour eviter les erreurs API. Voici la matrice de compatibilite :

| Parametre | OpenAI standard | OpenAI reasoning | Anthropic | DeepSeek | Gemini | Ollama | Perplexity |
|-----------|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| `temperature` | Oui | **Omis** (force 1.0) | Oui (4) | Oui | Oui | Oui | Oui |
| `top_p` | Oui | **Retire** | **Retire** (1) | Oui | Oui | Oui | Oui |
| `frequency_penalty` | Oui | **Retire** | **Retire** | Oui | **Retire** | Oui | Oui |
| `presence_penalty` | Oui | **Retire** | **Retire** | Oui | **Retire** | Oui | Oui |
| `max_tokens` | Oui (cap auto) | Oui | Oui | Oui (cap auto) | Oui (-> `max_output_tokens`) | Oui | Oui |
| `reasoning_effort` | **Ignore** | **Oui** | **Mappe** -> `effort` (2) | **Ignore** | **Mappe** -> `thinking_level` (3) | **Ignore** | **Ignore** |
| `provider_config` | Oui | Oui | Oui | Oui | Oui | Oui | Oui |

> **(1)** Anthropic : `top_p` est retire car Claude 4.5+ rejette `temperature` + `top_p` ensemble.
>
> **(2)** Anthropic : le niveau passe par le seam unique `kwargs_for` (ADR-245) — budget de jetons (Claude 4.5), réflexion adaptative + `effort` (4.6), réflexion adaptative + `display` + `effort` porté dans `output_config` (4.7 et suivants, ADR-306) ; `none` désactive la réflexion là où la génération le permet.
>
> **(3)** Gemini : le niveau passe par le seam unique `kwargs_for` (ADR-245). Gemini 3.x reçoit `thinking_level`, parmi les niveaux que le modèle accepte. Gemini 2.5 reçoit `thinking_budget`, dérivé du niveau et borné à la plage que le modèle accepte (mesuré le 2026-09-26 : 0 à 24 576 pour 2.5 Flash, 128 à 32 768 pour 2.5 Pro, qui refuse de désactiver la réflexion) ; sans ces bornes, `medium` et `high` produisaient un budget que l'API refusait à chaque appel.
>
> **(4)** Anthropic : omise à partir d'Opus 4.7 (l'API la refuse) et pendant une réflexion — `core/claude_surface.py` (ADR-306).

### Caps automatiques de max_tokens

| Provider | Modele | Limite max_tokens |
|----------|--------|-------------------|
| OpenAI | `*mini*` ou `*nano*` | 16 384 |
| OpenAI | autres | 32 768 |
| DeepSeek | `deepseek-chat` | 8 192 |
| DeepSeek | `deepseek-reasoner` | 64 000 |

> Si le `max_tokens` d'un poste depasse la limite, la valeur est automatiquement plafonnee avec un warning dans les logs.

---

## Configuration avancee (PROVIDER_CONFIG)

Le champ `provider_config` d'un poste passe des options specifiques au provider en JSON ; elles sont fusionnees dans les kwargs du constructeur LLM. Le raisonnement n'y passe pas : c'est le champ `reasoning_effort`, traduit pour chaque famille par le seam unique `kwargs_for` (ADR-245). La fenetre de contexte d'Ollama non plus : c'est le champ `context_window` du poste (ADR-278).

### Ollama : parametres specifiques

```json
{"num_predict": 2048}
```

### Gemini : safety settings

```json
{"safety_settings": [{"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"}]}
```

### Flux : silence et signal de fin (ADR-221)

La fabrique pose deux reglages de flux sur chaque modele qu'elle construit, et ce qu'un operateur ecrit ici prime sur les deux, quelle que soit la famille (le constructeur propre a OpenAI les laisse passer depuis le 2026-12-23) :

- `stream_chunk_timeout` : la duree de silence toleree dans un flux, par defaut le delai du poste ;
- `require_finish_signal` : exige que le flux dise comment il finit, par defaut pour OpenAI, Anthropic, DeepSeek, Perplexity et Qwen. Un flux coupe net echoue alors comme une panne du fournisseur au lieu d'etre rendu comme une reponse complete. Ollama et Gemini n'y sont pas soumis (`STREAMS_NAME_THEIR_END`, `providers/adapter.py`).

Un serveur compatible qui ne dit jamais la fin de ses flux ferait echouer chaque reponse diffusee d'une famille soumise ; il s'exempte ainsi :

```json
{"require_finish_signal": false}
```

### Un mot d'arret que LIA ne connait pas (ADR-275)

Chaque fournisseur dit comment sa reponse a fini par un mot a lui (`stop_reason`, `finish_reason`, `done_reason`). LIA n'en lit la fin que sur les mots declares dans `infrastructure/llm/output_truncation.py` ; tout autre mot est lu comme une interruption : le texte est retenu, une structure n'est gardee que si elle est entiere, la boucle s'arrete, et la meme requete peut etre redemandee.

Le signe d'un mot nouveau est la ligne de journal `model_stop_word_unknown` (une fois par mot et par processus, avec le champ, le mot, le fournisseur et le modele), accompagnee de reponses retenues sur ce fournisseur.

Deux remedes, selon d'ou vient le mot :

- **Une passerelle compatible qui finit chaque reponse sur un mot a elle** : son operateur le declare, sans toucher au code.

  ```bash
  LLM_FINISHED_STOP_WORDS=eos,end_of_text
  ```

  Un mot declare finit une reponse pour tous les lecteurs. Un mot que LIA trie deja garde son sens (declarer `length` ne change rien : un operateur peut ajouter une fin, jamais faire d'une coupure une reponse). Le reglage ne tient que des mots (lettres, chiffres, `_`, `-`, `.`, `:`), seize au plus ; autre chose arrete le demarrage. Dans un fichier d'environnement, ne pas mettre de commentaire en fin de ligne apres une valeur vide : il serait lu comme la valeur.
- **Un vrai fournisseur qui ajoute une facon de finir** : trier le mot dans `output_truncation.py` (fini, coupe, interrompu, ou lu par un autre predicat). Le test `test_output_truncation.py` tient ces listes egales a ce que declarent les SDK installes.

> **Note** : Le `PROVIDER_CONFIG` est un mecanisme pass-through. Les options valides dependent du SDK LangChain de chaque provider. Consultez la documentation LangChain du provider concerne.

---

## LLM Types (composants configurables)

Chaque composant a son propre poste ; la liste complete est `LLM_TYPES_REGISTRY` et l'Admin UI les affiche tous. Les principaux :

### Pipeline principal

| Poste | Role | Besoin tools | Besoin structured output | Temperature recommandee |
|----------------------------|------|:---:|:---:|:-:|
| `query_analyzer` | Analyse semantique et routage | Non | Oui | 0.0 |
| `semantic_validator` | Validation du plan | Non | Oui | 0.0 |
| `planner` | Generation du plan d'execution | Non | Oui | 0.0 |
| `response` | Synthese de la reponse finale | Non | Non | 0.7 |

### Redaction des e-mails

| Poste | Domaine | Temperature recommandee |
|----------------------------|---------|:-:|
| `emails_agent` | E-mails | 0.0 |

> **Contrainte** : `emails_agent` est **refusé** sur `deepseek-reasoner`
> (`_validate_provider_model`). Les autres domaines n'ont pas de poste ([ADR-371](../architecture/ADR-371-Domain-Agent-Slots-Leave-With-Their-Nodes.md)).

### Services auxiliaires

| Poste | Role |
|----------------------------|------|
| `hitl_classifier` | Classification HITL |
| `hitl_question_generator` | Generation questions HITL |
| `hitl_plan_approval_question_generator` | Questions approbation plan |
| `semantic_pivot` | Traduction query -> EN |
| `memory_extraction` | Extraction de memories |
| `memory_reference_resolution` | Resolution refs memoire |
| `interest_extraction` | Extraction centres d'interet |
| `interest_content` | Generation contenu interets |
| `voice_comment` | Commentaires vocaux |
| `broadcast_translator` | Traduction broadcast |
| `mcp_description` | Description auto serveurs MCP |
| `heartbeat_decision` | Decision notification proactive |
| `heartbeat_message` | Redaction message proactif |

---

## Fallback et resilience

### ModelFallbackMiddleware

**Non montée aujourd'hui (vérifié le 2026-12-22)** : aucun appel de modèle n'entre dans la chaîne. La pile
d'intergiciels des agents compilés, qui pouvait la monter et ne l'a jamais fait, a été retirée
([ADR-107](../architecture/ADR-107-Dead-Code-Remediation-S7.md), amendements 2026-12-22 (b) et (d)). La chaîne
est annoncée au démarrage et lue par la vérification du catalogue ; sa politique et son constructeur restent
dans `infrastructure/llm/fallback_policy.py`. Où la brancher sur les appels qui tournent reste une décision du
propriétaire (amendement ADR-221). Une fois montée, en cas d'échec du provider principal, elle basculerait sur
les modèles de fallback :

```bash
# Liste ordonnee de fallback (CSV)
FALLBACK_MODELS=claude-haiku-5-5,deepseek-flash
```

Le middleware detecte automatiquement le provider a partir du nom du modele et tente chaque fallback dans l'ordre.

La bascule n'a lieu que pour un echec dont l'issue est connue : un statut d'erreur du fournisseur (429, 5xx,
refus d'authentification) ou une requete qui n'est jamais partie. Apres un timeout ou une connexion perdue une
fois la requete envoyee, la generation du modele principal peut etre en cours et facturee : aucun autre modele
n'est appele (`fallback_policy.KnownOutcomeFallbackMiddleware`, decision Q3 du 2026-10-28, amendement ADR-221).
La chaine commence au premier modele de secours, jamais au modele principal, dont le client a deja epuise son
budget de relance.

Aucun appelant ne repond non plus a un appel echoue par une AUTRE requete (l'appel bufferise du planificateur
et de la boucle ReAct apres un flux echoue, la porte suivante de la sortie structuree) sans
`client_retries.may_send_in_another_form` : seulement apres un refus deterministe, un defaut hors du fil
(capture), ou un appel que `caller_may_relaunch` autorise — jamais apres une issue inconnue.

### Responses API (OpenAI)

Les modeles OpenAI eligibles utilisent automatiquement la Responses API pour un cache ameliore (40-80%). En cas d'echec, fallback transparent vers Chat Completions.

L'eligibilite est determinee par le pattern regex `^(gpt-4\.1|gpt-5|o[1-9])`, ce qui rend la liste **auto-extensible** pour les futurs modeles de ces familles sans modification de code. Les modeles legacy (`gpt-4o`, `gpt-4-turbo`, `gpt-3.5`) ne sont **pas** eligibles et continuent d'utiliser Chat Completions.

---

## Contraintes et incompatibilites

### Matrice de compatibilite provider / fonctionnalite

| Fonctionnalite | OpenAI | Anthropic | DeepSeek chat | DeepSeek reasoner | Gemini | Ollama | Perplexity |
|----------------|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| Tool calling | Oui | Oui | Oui | **Non** | Oui | Modele-dep. | **Non** |
| Structured output | Oui | Oui | Oui | **Non** | Oui | **Non** (JSON fallback) | **Non** |
| Streaming | Oui | Oui | Oui | Oui | Oui | Oui | Oui |
| Vision | Oui | Oui | Non | Non | Oui | Modele-dep. | Non |
| Prompt caching | Responses API | Points d'arrêt `cache_control` (ADR-306, ADR-362) | Cache hit natif | Cache hit natif | Non | Non | Non |
| Reasoning effort | Oui (o/gpt-5) | Oui (ADR-245, ADR-306) | Non | Non | Non | Non | Non |

### Regles de validation automatiques

1. **`deepseek-reasoner`** + `emails_agent` -> **Erreur** (ValueError) : pas de tools
2. **`deepseek-reasoner`** + `planner` -> **Warning** : pas de structured output
3. **Ollama/Perplexity** + `emails_agent` -> **Warning** : support tools non garanti
4. **Reasoning model OpenAI** + `temperature != 1.0` -> temperature **omis** automatiquement
5. **Reasoning model OpenAI** + `top_p`/`frequency_penalty`/`presence_penalty` -> **retires** automatiquement
6. **`gpt-5.4` et versions ulterieures** (`/v1/chat/completions`) + function tools -> `reasoning_effort` **omis** automatiquement par l'adapter. L'API OpenAI ne supporte pas `reasoning_effort` simultanement avec des function tools sur ces modeles. Les appels sans tools conservent `reasoning_effort` normalement.

---

## Exemples de configuration

Chaque exemple se regle poste par poste dans Settings > Administration > LLM Configuration ; les postes non cites gardent leur valeur par defaut.

### Configuration full OpenAI (optimisee cout)

| Poste | Provider | Modele | Temperature | Max tokens |
|-------|----------|--------|:-:|:-:|
| `planner` | openai | `gpt-4.1-mini` | 0.0 | 10 000 |
| `response` | openai | `gpt-4.1-mini` | 0.7 | 8 000 |
| `emails_agent` | openai | `gpt-4.1-mini` | 0.0 | — |

### Configuration hybride OpenAI + Anthropic

| Poste | Provider | Modele | Pourquoi |
|-------|----------|--------|----------|
| `planner` | anthropic | `claude-sonnet-4-5` | raisonnement complexe |
| `response` | anthropic | `claude-sonnet-4-5` | qualite de redaction |
| `emails_agent` | openai | `gpt-4.1-mini` | cout |

### Configuration avec reasoning (GPT-5)

`planner` sur openai / `gpt-5`, `reasoning_effort` a `medium`, `max_tokens` a 10 000 : `temperature`, `top_p`, `frequency_penalty` et `presence_penalty` sont ignores automatiquement.

### Configuration DeepSeek (budget minimal)

| Poste | Provider | Modele | Note |
|-------|----------|--------|------|
| `planner` | deepseek | `deepseek-chat` | pas `deepseek-reasoner` (pas de structured output) |
| `response` | deepseek | `deepseek-chat` | |
| `emails_agent` | deepseek | `deepseek-chat` | obligatoirement : `deepseek-reasoner` est refuse sur ce poste |

### Configuration Gemini (gratuit pour faible volume)

| Poste | Provider | Modele |
|-------|----------|--------|
| `query_analyzer` | gemini | `gemini-3.5-flash-lite` |
| `response` | gemini | `gemini-2.5-flash` |

`frequency_penalty` et `presence_penalty` sont ignores.

### Configuration Anthropic avec raisonnement

`planner` sur anthropic / `claude-sonnet-4-5`, `max_tokens` a 10 000 et un `reasoning_effort` que `kwargs_for` traduit en reflexion pour la generation choisie (ADR-245).

### Configuration locale Ollama

```bash
OLLAMA_BASE_URL=http://localhost:11434   # racine du serveur ; un /v1 hérité est toléré et retiré
```

Puis, dans l'Admin UI, `response` sur ollama / `llama3.2` (temperature 0.7, `max_tokens` 4 096) ; la fenetre demandee ET comptee est le champ `context_window` du poste (ADR-278).

---

## Annexes

### Architecture du ProviderAdapter

```
get_llm(llm_type)
  |
  v
LLMAgentConfig (from settings)
  |
  v
ProviderAdapter.create_llm()
  |
  +-- provider == "deepseek" --> _create_deepseek_llm() [ChatDeepSeek]
  +-- provider == "gemini"   --> _create_gemini_llm() [ChatGoogleGenerativeAI]
  +-- provider == "openai" && Responses API eligible --> _create_openai_responses_llm() [ResponsesLLM]
  |     ResponsesLLM delegates tool schema conversion to convert_to_openai_function() (LangChain),
  |     which correctly filters InjectedToolArg parameters from tool signatures before submission.
  +-- provider == "openai"    --> _prepare_provider_config() --> init_chat_model() [ChatOpenAI]
  +-- provider == "anthropic" --> _prepare_provider_config() --> init_chat_model() [ChatAnthropic]
  +-- provider == "ollama"    --> _prepare_provider_config(base_url=OLLAMA_URL) --> init_chat_model() [ChatOpenAI compat]
  +-- provider == "perplexity"--> _prepare_provider_config(base_url=perplexity) --> init_chat_model() [ChatOpenAI compat]
```

### Fichiers source

| Fichier | Contenu |
|---------|---------|
| `apps/api/src/core/config/llm.py` | `LLMSettings` : cles API, context windows, config par LLM type (domaine agents) |
| `apps/api/src/core/config/agents.py` | `AgentsSettings` : config par LLM type (HITL, planner, memory, etc.) |
| `apps/api/src/core/config/voice.py` | `VoiceSettings` : config LLM voix |
| `apps/api/src/core/config/mcp.py` | `MCPSettings` : config LLM MCP (description, Excalidraw) |
| `apps/api/src/core/llm_agent_config.py` | `LLMAgentConfig` : Pydantic model de config par agent |
| `apps/api/src/infrastructure/llm/factory.py` | `get_llm()` : factory avec merge settings + override |
| `apps/api/src/infrastructure/llm/providers/adapter.py` | `ProviderAdapter` : creation instances, filtrage params, helper `_get_base_url(provider)` (env-first resolution) |
| `apps/api/src/infrastructure/llm/providers/_deepseek_patched.py` | `ChatDeepSeekPatched` : sous-classe locale qui round-trip `reasoning_content` entre tours (workaround de l'upstream `langchain-deepseek` — toujours nécessaire en 1.1.0, vérifié contre le source du tag le 2026-08-16 ; v1.19.1+). Voir section dédiée plus bas. |
| `apps/api/src/infrastructure/llm/model_profiles.py` | `get_model_profile()` lit depuis `ModelCapabilitiesCache`. La constante `FALLBACK_PROFILES` (~750 lignes) a été supprimée en v1.19.0 ([ADR-078](../architecture/ADR-078-LLM-Catalogue-DB-Source-Of-Truth.md)) au profit du catalogue DB. |
| `apps/api/src/infrastructure/llm/model_capabilities_cache.py` | `ModelCapabilitiesCache` : singleton chargé au boot depuis la table `llm_models`, invalidé cross-worker via Pub/Sub (ADR-063). Source de vérité pour `is_reasoning_model`, capabilities, provider. |
| `apps/api/src/core/constants.py` | `REASONING_MODELS_PATTERN` : regex de fallback (utilisée uniquement pour les modèles absents du cache). En v1.19.0, le flag `is_reasoning_model` du catalogue est désormais authoritative. |

---

## Provider base URLs paramétrables (v1.19.1+)

Trois providers exposent un **endpoint OpenAI-compatible** qui peut nécessiter d'être surchargé selon le déploiement (région différente, gateway compatible auto-hébergé, mock de test, redirection à travers un proxy d'entreprise). Le pattern est uniforme : variable d'environnement ``{PROVIDER}_BASE_URL``, fallback sur l'endpoint officiel documenté du fournisseur.

| Provider | Variable d'env | Default fallback | Cas d'usage |
|----------|----------------|------------------|-------------|
| Ollama | `OLLAMA_BASE_URL` | `http://host.docker.internal:11434/v1` | Self-hosted local, déploiement Docker, gateway centralisé |
| Perplexity | `PERPLEXITY_BASE_URL` | `https://api.perplexity.ai` | Proxy d'entreprise, mock de test |
| Qwen | `QWEN_BASE_URL` | `https://dashscope-us.aliyuncs.com/compatible-mode/v1` | Bascule régionale us → cn (`https://dashscope.aliyuncs.com/compatible-mode/v1`), gateway compatible |

La résolution se fait via le helper ``_get_base_url(provider)`` dans ``providers/adapter.py`` : la variable d'env vide ou non définie retombe silencieusement sur le default ; une URL non-vide est utilisée telle quelle et un log structuré ``provider_base_url_from_env`` est émis pour la traçabilité.

DeepSeek, OpenAI, Anthropic, Gemini : URL gérées par leurs SDK respectifs (LangChain partner packages). Pas d'override LIA-side, mais les SDK exposent eux-mêmes ``base_url`` / ``api_base`` paramétrables si besoin (voir leur documentation respective).

---

## DeepSeek V4 — patch local du round-trip `reasoning_content` (v1.19.1+)

### Le bug

Avec l'arrivée de la famille DeepSeek V4 en mai 2026, l'API DeepSeek impose une nouvelle contrainte sur le mode thinking : **le champ ``reasoning_content`` produit par le modèle au tour N doit être renvoyé tel quel dans le payload du tour N+1** lorsqu'il s'agit d'un flow multi-tours avec tools. À défaut, l'API rejette la seconde requête :

```
openai.BadRequestError: Error code: 400 - {
    'error': {
        'message': 'The reasoning_content in the thinking mode must be passed back to the API.',
        'type': 'invalid_request_error',
    }
}
```

### Pourquoi `langchain-deepseek` (1.2.1 incluse) ne le fait pas

Le ``ChatDeepSeek`` upstream (vérifié sur la 1.1.0 le 2026-08-16, puis sur la 1.2.1 installée le 2026-12-23 : le champ y est lu dans une réponse, jamais écrit dans une requête) hérite de ``BaseChatOpenAI``. Le path ``_get_request_payload`` y délègue à ``_convert_message_to_dict`` qui **drop** silencieusement les ``additional_kwargs`` lors de la sérialisation. Côté lecture (réponse → AIMessage) le package extrait correctement ``reasoning_content`` dans ``additional_kwargs``, mais côté écriture (AIMessage → payload du tour suivant), rien ne le ré-injecte.

Six PRs upstream tentent ce fix sur six mois ; aucune n'a été mergée :

- [PR #37179](https://github.com/langchain-ai/langchain/pull/37179) — fermée par bot pour assignment manquant (mai 2026)
- [PR #37065](https://github.com/langchain-ai/langchain/pull/37065) — closed (avril 2026)
- [PR #34199](https://github.com/langchain-ai/langchain/pull/34199) — closed pour V3.2 thinking (déc. 2025)
- [PR #35094](https://github.com/langchain-ai/langchain/pull/35094), [#34516](https://github.com/langchain-ai/langchain/pull/34516), [#34177](https://github.com/langchain-ai/langchain/pull/34177) — open, sans review depuis février 2026

Issue de référence côté communauté : [#37178](https://github.com/langchain-ai/langchain/issues/37178) (ouverte le 2026-05-04, encore sans réponse de mainteneur au moment de la v1.19.1).

### Notre fix

Module ``apps/api/src/infrastructure/llm/providers/_deepseek_patched.py`` — sous-classe ``ChatDeepSeekPatched(ChatDeepSeek)`` qui override ``_get_request_payload`` :

```python
class ChatDeepSeekPatched(ChatDeepSeek):
    def _get_request_payload(self, input_, *, stop=None, **kwargs):
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)

        # Re-resolve original messages: the parent's _convert_message_to_dict
        # drops additional_kwargs, so we still need access to them.
        original_messages = self._convert_input(input_).to_messages()
        reasoning_contents = [
            msg.additional_kwargs.get("reasoning_content")
            for msg in original_messages
            if isinstance(msg, AIMessage)
        ]

        # Walk the payload's assistant messages in order; inject the matching
        # reasoning_content if it exists.
        ai_idx = 0
        for message in payload["messages"]:
            if message["role"] == "assistant":
                if (
                    ai_idx < len(reasoning_contents)
                    and reasoning_contents[ai_idx] is not None
                ):
                    message["reasoning_content"] = reasoning_contents[ai_idx]
                ai_idx += 1

        return payload
```

L'override est ported directement de PR #37179 (28 lignes ajoutées / 11 supprimées dans la PR upstream candidate ; on en garde l'essence sans la partie Azure-specific qui n'est pas pertinente pour LIA).

### Application unconditionnelle

``_create_deepseek_llm`` instancie ``ChatDeepSeekPatched`` pour **tous** les modèles DeepSeek (V3 et V4, thinking on et off). Pour les modèles qui ne produisent jamais de ``reasoning_content`` (V3 ``deepseek-chat`` sans thinking), le tableau ``reasoning_contents`` reste vide et l'override est un no-op total. Aucune régression, aucune branche conditionnelle nécessaire.

### Critères de suppression

Quand `langchain-deepseek` (ou la nouvelle stack `langchain-openai` qui pourrait absorber le fix) ship une release avec round-trip natif :

1. Bumper `requirements.txt` vers la version qui contient le fix.
2. Vérifier que les 7 tests `TestChatDeepSeekPatchedRoundTrip` (et les 6 tests `TestIsV4ThinkingEnabledDetection` qui dépendent de `ChatDeepSeekPatched.extra_body`) passent encore avec ``ChatDeepSeek`` directement (suppression de l'instanciation patched).
3. Supprimer ``_deepseek_patched.py``, le replace par ``from langchain_deepseek import ChatDeepSeek`` direct dans ``adapter.py``.
4. Adapter les tests pour viser ``ChatDeepSeek`` natif.
5. Cette section de docs peut alors être archivée — laisser un pointer "Patch removed in vX.Y, see CHANGELOG".

Pas urgent — le patch est petit (~50 lignes), bien testé (13 tests dédiés), et n'impacte ni les performances ni les autres providers.
