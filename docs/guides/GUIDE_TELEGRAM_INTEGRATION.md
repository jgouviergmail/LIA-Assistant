# Guide Pratique : Integration Telegram

> Guide developpeur pour l'integration du canal Telegram dans LIA.

**Version** : 1.0
**Date** : 2026-03-08
**Phase** : evolution Feature 3 -- Multi-Channel Telegram Integration
**Reference technique** : [CHANNELS_INTEGRATION.md](../technical/CHANNELS_INTEGRATION.md)

---

## Table des matieres

1. [Introduction](#1-introduction)
2. [Architecture](#2-architecture)
3. [Configuration Telegram](#3-configuration-telegram)
4. [OTP Linking](#4-otp-linking)
5. [Webhook Handler](#5-webhook-handler)
6. [HITL via Telegram](#6-hitl-via-telegram)
7. [Notifications sortantes](#7-notifications-sortantes)
8. [Voice Transcription](#8-voice-transcription)
9. [Comment ajouter un nouveau canal](#9-comment-ajouter-un-nouveau-canal)
10. [Securite](#10-securite)
11. [Observabilite](#11-observabilite)
12. [Testing](#12-testing)
13. [Troubleshooting](#13-troubleshooting)

---

## 1. Introduction

LIA supporte les **canaux de messagerie externes** comme complément à l'interface web. Telegram est la **première implémentation concrète**, et à ce jour la seule, d'une architecture prévue pour plusieurs canaux.

### Fonctionnalites offertes via Telegram

| Fonctionnalite | Description |
|----------------|-------------|
| Chat bidirectionnel | Messages texte, vocaux, photos, documents et positions Telegram <-> pipeline agent LIA |
| Notifications proactives | Interets, rappels, résultats des routines, heartbeat autonome -> Telegram |
| Rappels reportables | Un rappel qui sonne porte « Dans 10 min », « Dans 1 h », « Demain matin » et, s'il se répète, « Arrêter ce rappel » : les choix de la bulle du chat ([7.8](#78-rappels-reportables)) |
| Commandes | `/stop` arrête la réponse en cours, `/help` dit ce que le bot sait faire ; menu des commandes publié dans les 6 langues ([5.7](#57-commandes-du-bot)) |
| Rendu lisible | Titres, tableaux, citations, listes et cases dessinés pour Telegram par une seule porte ; aperçu des liens désactivé par défaut ([7.6](#76-rendu-des-réponses--une-seule-porte)) |
| Messages en attente | Un message écrit pendant que LIA travaille attend son tour (réaction 👀) et part dès qu'elle est libre, comme dans l'application (ADR-384, [5.8](#58-messages-écrits-pendant-que-lia-travaille)) |
| Position et réponses | Une position partagée devient la géolocalisation du tour ; un lieu est nommé ; une réponse emporte le message qu'elle cite ([5.9](#59-position-lieux-et-messages-cités)) |
| Fichiers, dans les deux sens | Photos et documents reçus comme les pièces jointes du chat, albums regroupés ; images et documents que LIA produit envoyés dans la discussion ([5.10](#510-photos-documents-et-albums), [7.7](#77-fichiers-produits-par-lia)) |
| Réponse vocale | Avec les commentaires vocaux activés, une note vocale reçoit aussi une réponse vocale ([8.4](#84-réponse-vocale)) |
| HITL (Human-in-the-Loop) | Boutons inline Telegram pour confirmer ou annuler un brouillon, une action, une boucle FOR_EACH ; réponse tapée pour une clarification |
| Messages vocaux | OGG/Opus -> PCM 16kHz -> Sherpa STT -> texte |
| Liaison OTP | Code 6 chiffres via Redis, TTL 5min, single-use |
| Multi-langue | 6 langues (fr, en, es, de, it, zh-CN -- le code backend du chinois) pour les messages du bot et les boutons HITL : la langue du compte lie, celle que declare le client Telegram tant que personne n'est connu (ADR-323) |

Les interfaces `BaseChannelSender` et `BaseChannelWebhookHandler`, le modèle `UserChannelBinding` et la liaison par code sont génériques. Le reste du domaine importe encore directement l'implémentation Telegram : ajouter un autre canal (Discord, WhatsApp...) commence par généraliser ces points, voir la [section 9](#9-comment-ajouter-un-nouveau-canal).

---

## 2. Architecture

### 2.1 Separation domaine / infrastructure

L'integration suit le pattern DDD du projet :

- **Domaine** (`domains/channels/`) : interfaces génériques, modèles, service, routeur. Il n'est pas encore indépendant de Telegram : le routeur, le traitement des messages et la projection des liaisons importent l'implémentation Telegram (voir la section 9)
- **Infrastructure** (`infrastructure/channels/telegram/`) : implementation specifique Telegram (bot API, formatage, HITL keyboard, voice)

### 2.2 Structure des fichiers

```
apps/api/src/domains/channels/           # Domaine (interfaces génériques ; le traitement importe encore Telegram)
+-- abstractions.py                      # Interfaces : BaseChannelSender, BaseChannelWebhookHandler
+-- models.py                            # UserChannelBinding (SQLAlchemy), ChannelType (StrEnum)
+-- schemas.py                           # Pydantic v2 : OTP, Binding CRUD
+-- repository.py                        # UserChannelBindingRepository
+-- service.py                           # ChannelService (OTP, CRUD, toggle)
+-- preferences.py                       # Préférences de la personne, résolues une fois pour le message et le bouton HITL
+-- preference_commands.py               # Activer, couper, délier une liaison (HTTP et actions d'application confirmées)
+-- read_projection.py                   # Projection de la liste des liaisons (HTTP et lecture d'application)
+-- message_router.py                    # ChannelMessageRouter (binding lookup, lock, rate limit)
+-- inbound_handler.py                   # InboundMessageHandler (agent pipeline, content_replacement)
+-- reminder_press.py                    # Appui sur le bouton d'un rappel qui a sonné (reporter, arrêter)
+-- router.py                            # FastAPI endpoints + webhook + background tasks

apps/api/src/infrastructure/channels/
+-- assistant_gateway.py                 # Frontière canal -> assistant, installée au démarrage (le domaine n'importe pas les agents)
+-- telegram/                            # Implémentation Telegram
    +-- bot.py                           # Bot lifecycle (init/shutdown, webhook setup, getMe)
    +-- webhook_handler.py               # Signature check, parse Update -> ChannelInboundMessage
    +-- sender.py                        # TelegramSender (send_message, send_text, typing, notification, remove_keyboard)
    +-- flood_control.py                 # Lecteur unique du délai demandé par le contrôle de débit de Telegram
    +-- formatter.py                     # MD->HTML, split (texte brut), strip_html_cards, i18n messages
    +-- html_split.py                    # Decoupe d'un message HTML en parties analysables (point 8)
    +-- hitl_keyboard.py                 # InlineKeyboard builders pour HITL (6 langues)
    +-- reminder_keyboard.py             # Boutons d'un rappel qui a sonné (rmd:{choix}:{occurrence})
    +-- voice.py                         # Download OGG -> transcode PCM -> Sherpa STT
```

### 2.3 Abstractions generiques

Deux classes abstraites definissent le contrat pour chaque canal :

**`BaseChannelSender`** (`domains/channels/abstractions.py`) -- 4 methodes obligatoires :

```python
class BaseChannelSender(ABC):
    @abstractmethod
    async def send_message(self, channel_user_id: str, message: ChannelOutboundMessage) -> str | None: ...

    @abstractmethod
    async def send_typing_indicator(self, channel_user_id: str) -> None: ...

    @abstractmethod
    async def send_notification(self, channel_user_id: str, title: str, body: str, data: dict[str, Any] | None = None) -> bool: ...

    @abstractmethod
    async def remove_keyboard(self, channel_user_id: str, message_id: str) -> bool: ...
```

**`BaseChannelWebhookHandler`** (`domains/channels/abstractions.py`) -- 2 methodes obligatoires :

```python
class BaseChannelWebhookHandler(ABC):
    @abstractmethod
    async def validate_signature(self, body: bytes, signature: str) -> bool: ...

    @abstractmethod
    async def parse_update(self, payload: dict) -> ChannelInboundMessage | None: ...
```

### 2.4 Flux de donnees

```
INBOUND (Telegram -> LIA) :
Telegram Bot API -> POST /api/v1/channels/telegram/webhook
  -> TelegramWebhookHandler (signature check, parse Update -> ChannelInboundMessage)
  -> ChannelMessageRouter (lookup binding, rate limit, per-user Redis lock)
  -> InboundMessageHandler (AgentService.stream_chat_response, collect tokens)
  -> TelegramSender (format MD->HTML, split sur TELEGRAM_MESSAGE_MAX_LENGTH aux frontieres de balises, send via Bot API)

OUTBOUND (LIA -> Telegram notifications) :
NotificationDispatcher.dispatch()
  -> Step 1 : Archive (existant)
  -> Step 2 : FCM push (existant)
  -> Step 3 : SSE real-time (existant)
  -> Step 4 : _send_channels() -> send_notification_to_channels()
     -> _send_to_channel() -> TelegramSender.send_notification()
```

### 2.5 Data classes de transit

**`ChannelInboundMessage`** -- message entrant normalise :

```python
@dataclass
class ChannelInboundMessage:
    channel_type: ChannelType
    channel_user_id: str          # Telegram chat_id
    text: str | None = None
    voice_file_id: str | None = None
    voice_duration_seconds: int | None = None
    callback_data: str | None = None    # HITL button press
    message_id: str | None = None
    raw_data: dict[str, Any] = field(default_factory=dict)
```

**`ChannelOutboundMessage`** -- message sortant normalise :

```python
@dataclass
class ChannelOutboundMessage:
    text: str
    parse_mode: str = "HTML"
    reply_markup: dict | None = None    # Inline keyboard (HITL buttons)
```

---

## 3. Configuration Telegram

### 3.1 Creer un bot Telegram

1. Ouvrir [@BotFather](https://t.me/BotFather) sur Telegram
2. Envoyer `/newbot`
3. Choisir un nom (ex: "LIA Assistant") et un username (ex: `lia_assistant_bot`)
4. BotFather renvoie le **token** (format `123456789:ABCDEFghijklmnop...`)
5. Configurer les commandes du bot : `/setcommands` puis `start - Lier votre compte`

### 3.2 Variables d'environnement

Ajouter dans `.env` :

```bash
# Feature flag (obligatoire)
CHANNELS_ENABLED=true

# Token BotFather (obligatoire)
TELEGRAM_BOT_TOKEN=123456789:ABCDEFghijklmnop...

# Webhook secret (obligatoire dès que TELEGRAM_WEBHOOK_URL est défini : sans lui l'API refuse de démarrer)
TELEGRAM_WEBHOOK_SECRET=un-secret-aleatoire-fort

# URL webhook (production uniquement -- sans cette variable, le bot utilise le long polling)
TELEGRAM_WEBHOOK_URL=https://api.example.com/api/v1/channels/telegram/webhook
```

Toutes les variables sont definies dans `core/config/channels.py` via la classe `ChannelsSettings` :

| Variable | Defaut | Description |
|----------|--------|-------------|
| `CHANNELS_ENABLED` | `false` | Feature flag global |
| `TELEGRAM_BOT_TOKEN` | -- | Token @BotFather |
| `TELEGRAM_WEBHOOK_SECRET` | -- | Secret pour validation webhook |
| `TELEGRAM_WEBHOOK_URL` | -- | URL publique prod (si absent -> long polling dev) |
| `TELEGRAM_MESSAGE_MAX_LENGTH` | `4000` | Max avant split (100-4096) |
| `TELEGRAM_LINK_PREVIEW_ENABLED` | `false` | Aperçu des liens sous les messages du bot : désactivé par défaut, une réponse citant dix sources dessinait le grand aperçu de la première |
| `CHANNEL_OTP_TTL_SECONDS` | `300` | TTL OTP Redis |
| `CHANNEL_OTP_LENGTH` | `6` | Longueur code OTP |
| `CHANNEL_OTP_MAX_ATTEMPTS` | `5` | Max tentatives OTP avant blocage |
| `CHANNEL_OTP_BLOCK_TTL_SECONDS` | `900` | Duree blocage brute-force |
| `CHANNEL_RATE_LIMIT_PER_USER_PER_MINUTE` | `10` | Rate limit inbound par utilisateur |
| `CHANNEL_MESSAGE_LOCK_TTL_SECONDS` | `120` | Borne de crash du verrou de tour (rearme pendant le tour) |

### 3.3 Mode Dev vs Prod

| Aspect | Dev (pas de `TELEGRAM_WEBHOOK_URL`) | Prod (`TELEGRAM_WEBHOOK_URL` configure) |
|--------|-------------------------------------|----------------------------------------|
| Transport | Long polling via `python-telegram-bot` Application | Webhook via FastAPI endpoint |
| Bridge | `MessageHandler` + `CallbackQueryHandler` -> `process_telegram_update()` | FastAPI endpoint -> `process_telegram_update()` |
| URL publique | Non requise | Requise (HTTPS) |
| Secret | Sans objet : Telegram n'appelle pas la route, et une requête qui y arrive sans secret configuré est refusée | Obligatoire : sans secret réel, l'API refuse de démarrer (SEC-024) |

Le choix est automatique dans `bot.py` :

```python
# apps/api/src/infrastructure/channels/telegram/bot.py
if webhook_url:
    # Production : chaque worker construit le bot (il envoie, la route webhook
    # reçoit) ; le webhook lui-même, global au bot, est posé UNE fois par le
    # leader du scheduler (ensure_telegram_webhook, tâche ponctuelle — ADR-304)
    logger.info("telegram_bot_initialized_webhook", ...)
else:
    # Development : long polling
    _application.add_handler(MessageHandler(filters.ALL, _polling_handler))
    _application.add_handler(CallbackQueryHandler(_polling_handler))
    await _application.updater.start_polling(
        allowed_updates=["message", "callback_query"],
    )
```

### 3.4 Initialisation et shutdown

Le bot est initialise au demarrage de l'application dans `main.py` (lifespan) et ferme proprement a l'arret :

```python
# Initialisation
from src.infrastructure.channels.telegram.bot import initialize_telegram_bot
await initialize_telegram_bot()  # Retourne Bot | None

# Shutdown
from src.infrastructure.channels.telegram.bot import shutdown_telegram_bot
await shutdown_telegram_bot()  # Arrête le polling ; le webhook reste en place
```

**Le webhook est un état global au bot, pas au worker** (ADR-304). En production, les N workers posaient le même webhook ensemble à chaque démarrage (`Conflict: terminated by other setWebhook`, puis des `RetryAfter` en rafale), et un worker qui s'arrêtait — l'un des N, ou l'ancien conteneur d'un déploiement — le supprimait pour tous les autres. Désormais seul le **leader du scheduler** le pose, par une tâche ponctuelle (`SCHEDULER_JOB_TELEGRAM_WEBHOOK`, sans fenêtre de ratage : un leader élu tard la joue quand même, et une bascule de leader le réaffirme) ; `ensure_telegram_webhook()` attend une seule fois un `RetryAfter` hérité, et un webhook qui n'a pas pu être posé est une ERROR — Telegram ne livre rien tant qu'il ne l'est pas. L'arrêt ne supprime plus le webhook : pendant qu'une API redémarre, Telegram réessaie ses livraisons, et un retour au polling n'a besoin d'aucune suppression (l'amorçage du polling retire lui-même un webhook existant). Le logger `telegram` est bridé à INFO, parce que la bibliothèque journalise le jeton et le secret en DEBUG.

Le username du bot est **auto-decouvert** via `getMe()` au demarrage -- plus besoin de le configurer manuellement.

---

## 4. OTP Linking

### 4.1 Flux complet

Le processus de liaison d'un compte LIA a Telegram utilise un code OTP (One-Time Password) :

```
1. [Frontend] UI Settings > Features > Canaux -> affiche @BotName (auto-decouvert via getMe)
2. [Frontend] Clic "Lier Telegram" -> POST /api/v1/channels/otp/generate
3. [Backend]  ChannelService.generate_otp() -> code 6 chiffres
4. [Redis]    SET channel_otp:{code} = {"user_id": "...", "channel_type": "telegram"} EX 300
5. [Frontend] Affiche le code + lien deep-link @BotName
6. [User]     Ouvre Telegram, envoie /start {code} au bot
7. [Backend]  Webhook -> parse -> detecte /start {otp} -> _handle_otp_verification()
              (jusque-la, la langue declaree est celle du client Telegram)
8. [Backend]  ChannelService.verify_otp() -> Redis GET+DELETE atomique (pipeline)
9. [Backend]  Dans UNE session courte : le compte que nomme le code est lu,
              desactive compris (desactive, il recoit "account_inactive" et
              n'est jamais lie) ...
10. [Backend] ... puis ChannelService.create_binding() -> INSERT UserChannelBinding ;
              compte introuvable, lecture ou ecriture en echec -> "error", rien n'est lie
11. [Bot]     Repond "otp_success" dans la langue du compte, session fermee (ADR-304)
```

### 4.2 Generation OTP

```python
# apps/api/src/domains/channels/service.py
async def generate_otp(self, user_id: UUID, channel_type: ChannelType) -> tuple[str, int]:
    # Verifie qu'il n'y a pas deja un binding
    existing = await self.repository.get_by_user_and_type(user_id, channel_type.value)
    if existing:
        raise ValidationError("You already have a telegram account linked.")

    # Code cryptographiquement securise
    code = "".join(secrets.choice("0123456789") for _ in range(otp_length))

    # Stockage Redis avec TTL
    key = f"{CHANNEL_OTP_REDIS_PREFIX}{code}"
    data = {"user_id": str(user_id), "channel_type": channel_type.value}
    await redis.setex(key, otp_ttl, json.dumps(data))

    return code, otp_ttl
```

### 4.3 Verification OTP

La verification est **statique** (appelee depuis le webhook handler en background task avec sa propre session DB) :

```python
# apps/api/src/domains/channels/service.py
@staticmethod
async def verify_otp(code, channel_type, channel_user_id, channel_username=None):
    # 1. Check brute-force block
    # 2. Redis pipeline atomique : GET + DELETE (consume OTP)
    pipe = redis.pipeline()
    pipe.get(key)
    pipe.delete(key)
    results = await pipe.execute()
    # 3. Verify channel_type match
    # 4. Clear attempt counter on success
    return data  # {"user_id": "...", "channel_type": "telegram"}
```

### 4.4 Endpoints API

| Methode | Endpoint | Description |
|---------|----------|-------------|
| `POST` | `/api/v1/channels/otp/generate` | Generer un code OTP |
| `GET` | `/api/v1/channels` | Lister les bindings + `telegram_bot_username` |
| `PATCH` | `/api/v1/channels/{binding_id}/toggle` | Activer/desactiver un binding |
| `DELETE` | `/api/v1/channels/{binding_id}` | Supprimer un binding (deliaison) |
| `POST` | `/api/v1/channels/telegram/webhook` | Webhook Telegram (non authentifie, valide par secret) |

---

## 5. Webhook Handler

### 5.1 Point d'entree

Le webhook est un endpoint **non authentifie** (pas de session cookie) -- la securite repose sur le header `X-Telegram-Bot-Api-Secret-Token` :

```python
# apps/api/src/domains/channels/router.py (abrégé)
@router.post("/telegram/webhook", include_in_schema=False, summary="Telegram webhook")
async def telegram_webhook(request: Request) -> dict:
    signature = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")

    handler = TelegramWebhookHandler()
    # Le secret est vérifié AVANT la lecture du corps (SEC-024) : Telegram envoie
    # le secret tel quel dans l'en-tête, ce n'est pas une signature du contenu
    if not await handler.validate_signature(b"", signature):
        raise_invalid_webhook_signature("telegram")  # 403 — raiser centralisé (règle #18, ADR-124)

    body = await request.body()
    payload = json.loads(body)  # un corps illisible, ou qui n'est pas un objet, répond {"ok": False}

    # Une mise à jour déjà vue (relivrée par Telegram, ou rejouée) est écartée
    if not await _claim_telegram_update(payload.get("update_id")):
        return {"ok": True}

    # Retourne 200 immédiatement : le traitement part en arrière-plan
    safe_fire_and_forget(process_telegram_update(payload), name="telegram_webhook_update")
    return {"ok": True}
```

**Point critique** : Le webhook **retourne 200 immédiatement**. Le traitement part en arrière-plan par `safe_fire_and_forget()`, qui garde une référence forte sur la tâche et journalise ses exceptions. Sinon Telegram renvoie la mise à jour après ~5 secondes de timeout.

**Rejeu** : `_claim_telegram_update()` pose la clé `telegram_update:{update_id}` une seule fois, pour `TELEGRAM_UPDATE_DEDUP_TTL_SECONDS`. Une mise à jour que Telegram relivre, ou qu'un tiers rejoue, n'est donc traitée qu'une fois ; si le cache ne répond pas, elle est traitée quand même.

### 5.2 Validation de signature

```python
# apps/api/src/infrastructure/channels/telegram/webhook_handler.py (abrégé)
async def validate_signature(self, body: bytes, signature: str) -> bool:
    expected = getattr(settings, "telegram_webhook_secret", None)
    if not expected:
        # SEC-024 : sans secret configuré, la requête est REFUSÉE et journalisée
        logger.error("telegram_webhook_rejected_no_secret", ...)
        return False

    if not signature:
        return False

    return hmac.compare_digest(signature, expected)  # Comparaison constant-time
```

Sans `TELEGRAM_WEBHOOK_SECRET`, aucune requête n'est acceptée. Rien de légitime n'y perd : en mode webhook, le démarrage refuse un secret absent ou resté à sa valeur d'exemple (`ChannelsSettings._webhook_mode_requires_a_real_secret`) ; en interrogation longue, Telegram n'appelle jamais cette route.

### 5.3 Parsing des Updates

Le `TelegramWebhookHandler.parse_update()` lit :

1. **Messages texte** : `payload["message"]["text"]`
2. **Messages vocaux** : `payload["message"]["voice"]`
3. **Photos et documents** : `photo` (la plus grande taille) ou `document` -> `ChannelInboundMessage.files`, la légende comme mots, `media_group_id` comme `album_id`
4. **Positions et lieux** : `location` -> la position de la personne (précision comprise) ; `venue` -> un lieu nommé, jamais pris pour la position de la personne (Telegram pose `location` à côté du `venue`) ; une coordonnée hors bornes ou qui n'est pas un nombre est ignorée
5. **Réponses** : `quote.text` (la partie sélectionnée) sinon le texte ou la légende de `reply_to_message` -> `ChannelInboundMessage.quoted_text`
6. **Callback queries** : `payload["callback_query"]` (boutons inline HITL et boutons d'un message retenu), avec l'identifiant de l'appui (`press_id`) pour y répondre

Les types ignores (edited messages, channel posts, vidéos, stickers...) retournent `None`.

### 5.4 Pipeline de traitement

La fonction `process_telegram_update()` orchestre le traitement en background :

```python
# apps/api/src/domains/channels/router.py
async def process_telegram_update(payload: dict) -> None:
    message = await handler.parse_update(payload)
    if message is None:
        return

    # Tant que la personne n'est pas connue, la langue declaree est celle du
    # client Telegram (from.language_code) ; celle du compte l'emporte ensuite
    with language_scope(client_language_of(message.raw_data)):
        await _dispatch_update(message)


async def _dispatch_update(message: ChannelInboundMessage) -> None:
    # OTP : /start {code}
    if message.text and message.text.startswith("/start "):
        await _handle_otp_verification(...)
        return

    # HITL callback query (bouton inline)
    if message.callback_data:
        await _handle_hitl_callback(message)
        return

    # Message standard -> ChannelMessageRouter
    message_router = ChannelMessageRouter(redis=redis, sender=sender)
    await message_router.route_message(message)
```

### 5.5 ChannelMessageRouter -- pipeline de securite

Le `ChannelMessageRouter` applique les controles suivants dans l'ordre :

1. **Liaison et personne** : `read_binding_and_person()` lit `(channel_type, channel_user_id)` -> `UserChannelBinding` et la ligne `User` qu'elle nomme, dans une session courte, desactivees comprises -- une lecture echouee repond "error" et une liaison absente "unbound" dans la langue declaree (celle du client Telegram) ; les preferences (langue, fuseau, memoire, journaux, psyche) sont lues sur la ligne du compte
2. **Refus** : `refusal_for()` repond "account_inactive" a un compte desactive et "channel_disabled" a une liaison coupee, puis le `RedisRateLimiter` partage (`CHANNEL_RATE_LIMIT_PER_USER_PER_MINUTE` messages par minute et par personne) repond "busy", dans SA langue (ADR-323). Chaque message refuse est compte ; la personne n'est avertie qu'une fois par fenetre de debit (cle `channel_rate:notice:*`, partagee avec les boutons HITL par `answer_refusal()`), jamais une fois par message -- et un cache qui ne peut pas noter l'avertissement la previent quand meme (`channel_refusal_notice_unavailable`), comme le limiteur de debit laisse passer quand il ne peut pas compter
3. **Redis lock per-user** : un verrou a jeton de proprietaire (`try_claim`) -- non-bloquant, envoie "busy" dans la langue de la personne si deja verrouille ; tenu pendant tout le tour par `held_claim`, rearme plusieurs fois par `CHANNEL_MESSAGE_LOCK_TTL_SECONDS` (une simple borne en cas de crash : un tour dure bien plus)
4. **HITL check** : verifie si un HITL est en attente via `HITLStore`
5. **Dispatch** : `InboundMessageHandler.handle()`, sous la langue de la personne (`language_scope`)
6. **Release lock** : a la sortie de `held_claim`, en comparant le jeton -- un verrou pris par un autre tour n'est jamais libere (la liberation n'est meme pas demandee quand le gardien a vu la reprise ; si la reprise suit son dernier rafraichissement, la comparaison repond 0), et le tour qui l'a perdu est arrete au rafraichissement suivant -- tant que le cache repond, les deux tours coexistent au plus une periode de rafraichissement ; un cache injoignable ne decide rien -- (`ClaimLost`, compte `claim_lost`, reponse "error") ; un tour plus long que `BACKGROUND_RUNS_STREAM_SAFETY_TTL_SECONDS` est arrete et le verrou rendu

Un bouton HITL (`_handle_hitl_callback`) lit la liaison et la personne par les memes fonctions : il ne reprend jamais un compte desactive ni une liaison coupee. Un compte refuse n'est averti qu'une fois par fenetre, par la meme cle que ses messages. Il prend aussi le meme verrou de tour, tenu pendant la reprise : un double appui, ou un bouton presse pendant un tour, recoit "busy". Sa conversation doit etre celle de la personne et sa question encore en attente (sinon "hitl_expired") ; une lecture en echec recoit "error".

**Session DB** : Le background task utilise `async with get_db_context() as db:` (pas `Depends(get_db)`) car il s'execute hors du lifecycle de la requete FastAPI.

### 5.6 Deduplication `content_replacement`

Le streaming LangGraph peut emettre le texte final de deux facons -- incrementalement via des chunks `token`, puis en bloc via un chunk `content_replacement`. L'`InboundMessageHandler._stream_and_collect()`, qui lit le flux par `_ChannelTurn`, retient `content_replacement` comme source **autoritaire** : quand present, il remplace les tokens collectes (apres `strip_html_cards()` pour retirer le HTML des cards web). En fallback, les tokens collectes sont utilises directement.

**Un tour qui échoue le dit** (2026-12-22, ADR-303) : `_ChannelTurn.failure_key` nomme la phrase d'un échec que le flux a annoncé, envoyée après ce que le tour avait déjà écrit, comme le chat ajoute sa bulle d'erreur. Un plafond de dépense (`usage_limit_exceeded`, `instance_budget_exhausted`) est mis en mots par le canal lui-même (`usage_limit`, `instance_budget`, les mots du chat) : le texte qui accompagne ce code est technique et n'est jamais gardé. Tout autre échec part dans la phrase que le tour a écrite dans la langue de la personne, dessinée par la porte unique `telegram_answer_html`, ou dans la phrase générique `error` quand il n'en a écrit aucune. Un arrêt (`/stop`) et une décision périmée (`hitl_expired`) sont dits ailleurs. Jusqu'à ce jour, un tour en échec sans texte ne recevait aucune réponse : la personne voyait « écrit… », puis rien.

---

### 5.7 Commandes du bot

`domains/channels/commands.py` répond à `/stop`, `/help` et `/start` sans code AVANT toute réservation de tour : `/stop` existe pour atteindre un tour en cours.

- `/stop` demande l'arrêt de la réponse en cours de la discussion principale (`gateway.stop` -> `cancel_selected`) : « j'arrête », « rien ne tourne » ou « ce qui tourne ne s'arrête pas d'ici » (une autre discussion, une routine). Un tour de canal est réservé **annulable** et surveille le signal d'arrêt du chat (`_StopWatch`) : la commande `/stop` comme le bouton Stop de l'application l'arrêtent ; le tour arrêté se tait (la réponse partielle se lirait comme la réponse).
- `/help` (et `/start` sans code) résume ce que le bot sait faire, dans la langue de la personne.
- Le menu des commandes est publié une fois par le leader de l'ordonnanceur (`ensure_telegram_commands`, tâche unique `telegram_commands_setup`) : une liste par langue (`language_code`) et une par défaut.

### 5.8 Messages écrits pendant que LIA travaille

Un message écrit sur Telegram pendant qu'un tour tourne ATTEND son tour, comme dans l'application (ADR-384) : il est gardé pour la discussion principale avec `waiting_messages.reply_channel = 'telegram'`, marqué d'une réaction 👀 sur le message de la personne (une phrase quand Telegram refuse la réaction), et part à la prochaine libération normale du compte — comme un tour de canal, sa réponse arrive sur Telegram. Un canal coupé ou délié entre-temps : la réponse arrive dans l'application.

- Une réponse à une question en attente ne patiente pas (elle EST la réponse) : « réponds dans un instant ».
- Une position ou un fichier n'attend pas : gardés, ils partiraient en mots seuls, la géolocalisation ou le fichier perdu ; la personne est invitée à renvoyer le message.
- Un message retenu par une libération anormale (tour arrêté, en échec) est signalé sur Telegram avec deux boutons, « Envoyer » et « Retirer » (`wait:{send|withdraw}:{id}`), les mêmes actions que la bulle du chat.
- Chaque appui sur un bouton reçoit sa réponse (`answerCallbackQuery`) : Telegram dessine sinon une barre de progression jusqu'à abandon.

### 5.9 Position, lieux et messages cités

- Une **position** partagée devient la géolocalisation consentie du tour (`ChannelAgentRequest.position` -> `BrowserContext.geolocation`) : « près de moi » la lit comme celle du navigateur, et elle n'est mémorisée que sous l'option « dernière position connue » de la personne. Le message de la personne la dit aussi en mots (« 📍 Ma position actuelle : 48.85661, 2.35222 (± 13 m) »), pour le modèle et l'historique.
- Un **lieu** (`venue`) est nommé (titre, adresse, coordonnées), jamais pris pour la position de la personne ; ses noms sont lus sur une ligne et rendus littéralement (ADR-316).
- Une **réponse à un message** porte le message cité au-dessus de ses mots, en citation Markdown littérale, coupée à `CHANNEL_QUOTE_MAX_CHARS` ; une réponse à une question n'emporte pas la question citée (la question cadre déjà la réponse).

### 5.10 Photos, documents et albums

- Un fichier reçu passe par la porte d'upload du chat (`AttachmentService.upload`, `domains/channels/channel_files.py`) : son type décidé par ses octets, les limites de l'instance, la discussion source ; il devient une pièce jointe du tour. Sous l'interrupteur `ATTACHMENTS` (lu à l'acte, ADR-280), tout ou rien : un message dont un fichier est refusé n'en garde aucun et dit pourquoi (indisponible, trop nombreux, trop lourd, type refusé, illisible).
- Sans légende, le message se dit par les noms de ses fichiers (« 📎 photo.jpg »).
- Un **album** est UN message : Telegram envoie chaque partie dans sa propre mise à jour ; la première partie attend `CHANNEL_ALBUM_WINDOW_SECONDS` ses sœurs, qui lui remettent leurs fichiers par Redis (`domains/channels/albums.py`, deux scripts atomiques, au plus `CHANNEL_ALBUM_MAX_PARTS` parties), puis un seul tour répond. Une partie arrivée après la collecte, ou au-delà du plafond, est traitée seule ; un Redis injoignable traite chaque partie seule (jamais perdue).

## 6. HITL via Telegram

### 6.1 Types HITL et patterns

Chaque type d'interaction HITL relève de l'un de 2 patterns :

**Pattern boutons inline** (inline keyboard) :

| Type HITL | Boutons | callback_data |
|-----------|---------|---------------|
| `plan_approval` | [Approuver] [Rejeter] | `hitl:approve:{conv_id}:{empreinte}` / `hitl:reject:…` |
| `destructive_confirm` | [Confirmer] [Annuler] | `hitl:confirm:{conv_id}:{empreinte}` / `hitl:cancel:…` |
| `for_each_confirmation` | [Continuer] [Arreter] | `hitl:continue:{conv_id}:{empreinte}` / `hitl:stop:…` |
| `draft_critique` | [Confirmer] [Annuler] | `hitl:confirm:{conv_id}:{empreinte}` / `hitl:cancel:…` |
| `tool_confirmation` | [Confirmer] [Annuler] | `hitl:confirm:{conv_id}:{empreinte}` / `hitl:cancel:…` |

L'empreinte nomme la question à laquelle répond le bouton : les huit premiers
chiffres hexadécimaux du SHA-256 de son `message_id`
(`hitl_{conversation_id}_{interrupt_id}`, trop long pour les 64 octets d'un
`callback_data` à côté de l'identifiant de conversation —
`hitl_keyboard.question_fingerprint`).

Chaque type d'interaction déclare sa réponse — deux boutons ou du texte libre — dans `hitl_keyboard._HITL_TYPE_BUTTONS`, vérifié au démarrage (`assert_keyboard_completeness`) : un brouillon et une confirmation d'outil prennent [Confirmer] [Annuler], et un appui envoie la même décision structurée qu'un clic sur la carte du chat (6.4) ; `plan_approval`, `destructive_confirm` et `edit_confirmation` n'ont aujourd'hui aucun producteur — déclarés, jamais dessinés.

Le type est celui qu'écrit l'interaction, `action_requests[0].type` de la métadonnée d'interruption (`inbound_handler.interaction_type_of`) : jusqu'à la revue 12 du lot ADR-323, une clé `type` qu'aucune interaction n'écrit était lue, et chaque question portait [Approuver] [Rejeter], une clarification comprise. La question en attente est lue là où le moteur l'écrit, la base Redis « cache » (`message_router.read_pending_question`) — les deux portes la lisaient dans la base « session » où elles prennent le verrou de tour, si bien que chaque appui répondait « question expirée » ; une réponse tapée reprenait bien le graphe (le checkpoint le décide), mais laissait la question enregistrée jusqu'à son expiration. Elle est lue à plat, comme le chat la lit (`HITLStore.get_pending`), et la réponse reprend le run où la question a été posée (`run_id`) : le canal cherchait une clé `original_run_id` que personne n'écrit, et chaque réponse repartait sous un run neuf — ses jetons, sa ligne du registre des décisions et les marqueurs de son archive séparés du tour auquel elle répondait.

La question envoyée est celle que le moteur diffuse : les morceaux `hitl_question_token`, et le `generated_question` du morceau `hitl_interrupt_complete`, qui l'emporte. Le flux est lu jusqu'à son terme (`inbound_handler._ChannelTurn`), comme le lit une exécution hors tour : sa queue enregistre la question en attente, commite les jetons du tour et ferme ses clients, et la question ne part qu'ensuite. Jusqu'à la revue 14 du lot ADR-323, le canal cherchait la question dans les morceaux `token` — elle partait vide, et Telegram refuse un message vide — et quittait le flux à `hitl_interrupt_complete`, avant l'enregistrement : aucune question posée sur Telegram n'était enregistrée, aucun appui ne pouvait y répondre, et une réponse tapée repartait comme une nouvelle demande. Une question que le flux laisse vide part comme la question de dernier recours du moteur (`SSEErrorMessages.confirmation_required`), et `channel_hitl_decisions_total` ne la compte qu'une fois acceptée par Telegram. Un clavier n'est dessiné qu'avec la conversation de la personne et le `message_id` de la question : un bouton nomme les deux.

**Pattern reponse texte libre** (pas de keyboard) :

| Type HITL | Comportement |
|-----------|-------------|
| `clarification` | L'utilisateur repond en texte libre |
| `entity_disambiguation` | L'utilisateur repond en texte libre |

`edit_confirmation` y est déclaré aussi, sans producteur aujourd'hui.

### 6.2 Construction du keyboard

```python
# apps/api/src/infrastructure/channels/telegram/hitl_keyboard.py
def build_hitl_keyboard(
    hitl_type: str, conversation_id: str, question_id: str, language: str | None = None
) -> dict:
    # An absent language is the declared one: the person's (ADR-323).
    button_pair = _HITL_TYPE_BUTTONS.get(hitl_type)
    if not button_pair:
        return {}  # Text-based HITL, pas de keyboard

    question = question_fingerprint(question_id)
    return {
        "inline_keyboard": [[
            {
                "text": get_button_label(action, language),
                "callback_data": ":".join(("hitl", action, conversation_id, question)),
            }
            for action in button_pair
        ]]
    }
```

### 6.3 Labels localises (6 langues)

Les labels des boutons HITL sont definis dans `HITL_BUTTON_LABELS`, sur les six
codes canoniques du backend — `zh-CN`, jamais le `zh` du frontend, qui servait la
langue de repli a tout compte chinois (ADR-323) :

```python
HITL_BUTTON_LABELS = {
    "approve": {"fr": "Approuver", "en": "Approve", "es": "Aprobar", "de": "Genehmigen", "it": "Approvare", "zh-CN": "批准"},
    "reject":  {"fr": "Rejeter",   "en": "Reject",  "es": "Rechazar", "de": "Ablehnen",  "it": "Rifiutare", "zh-CN": "拒绝"},
    # ... confirm, cancel, continue, stop
}
```

### 6.4 Traitement du callback

Quand l'utilisateur appuie sur un bouton inline :

1. Telegram envoie un `callback_query` au webhook
2. `parse_hitl_callback_data("hitl:confirm:{conv_id}:{empreinte}")` -> `HitlPress(action, conversation_id, question)` ; un bouton dessiné avant l'empreinte (`hitl:{action}:{conv_id}`, encore dans l'historique des discussions) se lit avec une empreinte vide, qu'aucune question n'a
3. Lookup binding par `(telegram, chat_id)` -> user_id, puis prise du verrou de tour de la personne
4. La question en attente est lue là où le moteur l'enregistre (`message_router.read_pending_question`, base Redis « cache », `HITLStore.get_pending`) ; l'appui n'y répond que si la conversation est celle de la personne ET si l'empreinte du bouton est celle de la question (`question_fingerprint` de son `message_id`) — sinon « question expirée », clavier retiré : un clavier resté sous une question précédente répondait à celle qui attend
5. Le clavier est retiré du message (`TelegramSender.remove_keyboard`) ; son texte reste lisible — le brouillon approuvé ne disparaît plus derrière un « libellé ✓ »
6. Reprise via `InboundMessageHandler.handle()` : le libellé du bouton, dans la langue de la personne, est archivé comme son message, et la question reprend sur la décision structurée `hitl_decision = {"message_id", "action"}`, comme un clic sur la carte du chat — appliquée par `build_structured_decision` sans modèle (`continue` / `stop` y valent `confirm` / `cancel`), jamais par la classification du libellé : neuf appuis sur douze passaient par le classifieur. La réponse du tour repris dit ce que la décision a fait

---

## 7. Notifications sortantes

### 7.1 Architecture

Le `NotificationDispatcher.dispatch()` a ete etendu avec un 4eme canal de livraison :

1. **Archive** : stockage en base (existant)
2. **FCM push** : notification mobile Firebase, tronquee a 150 chars (existant)
3. **SSE real-time** : push temps reel vers le frontend web (existant)
4. **Channels** : `_send_channels()` -> `TelegramSender.send_notification()` (contenu **integral**, non tronque, rendu par la porte unique dans la langue de la personne)

### 7.2 Envoi via TelegramSender

```python
# apps/api/src/infrastructure/channels/telegram/sender.py
async def send_notification(self, channel_user_id, title, body, data=None, *, language=None) -> bool:
    formatted = format_notification(title, body, language)  # "<b>Titre</b>\n\nCorps rendu"
    message = ChannelOutboundMessage(text=formatted, parse_mode="HTML")
    result = await self.send_message(channel_user_id, message)
    return result is not None
```

### 7.3 Formatage des notifications

```python
# apps/api/src/infrastructure/channels/telegram/formatter.py
def format_notification(title: str, body: str, language: str | None = None) -> str:
    return f"<b>{html.escape(title)}</b>\n\n{telegram_answer_html(body, language)}"
```

Le titre est échappé (`html.escape()`), le corps passe par la porte des réponses ([7.6](#76-rendu-des-réponses--une-seule-porte)) : le répartiteur transmet le contenu tel que le chat le montre (Markdown, cartes comprises), et non plus un texte aplati.

### 7.4 Types de notifications supportes

| Source | Module appelant |
|--------|----------------|
| Rappels utilisateur | `infrastructure/scheduler/reminder_notification.py` |
| Ouvertures des discussions proactives | `infrastructure/proactive/discussion_delivery.py` |
| Interets proactifs | `NotificationDispatcher._send_channels()` |
| Heartbeat autonome | `NotificationDispatcher._send_channels()` |
| Résultats des routines | `infrastructure/scheduler/scheduled_action_notices.notify_result` : envoi direct aux canaux, AVANT le push FCM (la séquence FCM laisse des écritures non commitées sur la session du tick, ADR-304) |
| Avis d'échec et de pause des routines | `NotificationDispatcher._send_channels()` |

### 7.5 Gestion du bot bloque

Si l'utilisateur a bloque le bot, `TelegramSender` recoit une exception `Forbidden`. Le binding est automatiquement desactive :

```python
# apps/api/src/infrastructure/channels/telegram/sender.py
except Forbidden:
    logger.warning("telegram_bot_blocked", chat_id=channel_user_id)
    channel_send_errors_total.labels(channel_type=CHANNEL_TYPE_TELEGRAM, error_type="forbidden").inc()
    safe_fire_and_forget(
        _auto_disable_binding(channel_user_id),
        name="telegram_auto_disable_binding",
    )
    return None
```

### 7.6 Rendu des réponses : une seule porte

`formatter.telegram_answer_html(content, language)` est la porte unique de tout ce qui part vers Telegram (réponses, questions HITL, notifications) : un document HTML de réponse est converti en Markdown et ses cartes laissées de côté, puis `structure.draw_structure` dessine ce que le sous-ensemble HTML de Telegram ne sait pas afficher — titres en gras, tableaux en un groupe par ligne (« **ligne**\n• colonne : valeur »), citations en `<blockquote>`, listes à puces, cases ☐/☑, filets, `<br>` —, la ponctuation entre un libellé et sa valeur étant celle de la langue (`label_separator`). Le code reste intact (protégé par `read_as_markdown`).

### 7.7 Fichiers produits par LIA

Les images et documents qu'un tour produit (les cartes `generated_images` / `generated_documents` du chunk `done`) sont envoyés après la réponse — avant une question, qui reste la dernière avec ses boutons — chacun depuis SA ligne : uniquement les fichiers prêts de la personne (`get_batch_for_user`). Une image JPEG, PNG ou WebP de 10 Mo au plus part en photo (une photo refusée par Telegram repart en document), tout autre fichier en document ; un fichier au-delà de 50 Mo est nommé plutôt qu'envoyé.

### 7.8 Rappels reportables

Un rappel qui sonne sur Telegram porte les choix de la bulle du chat (ADR-268, amendement 2026-11-16) : « Dans 10 min », « Dans 1 h », « Demain matin » et, quand il a encore un avenir, « Arrêter ce rappel ». Chaque bouton nomme l'OCCURRENCE qui a sonné (`rmd:{short|long|morning|stop}:{firing_id}`, 48 octets sur les 64 permis), jamais le rappel : un rappel ponctuel est déjà supprimé quand on lit sa notification.

- `send_notification_to_channels(..., reply_markup=...)` porte le clavier, construit par `reminder_keyboard.build_reminder_keyboard` dans la langue de la personne ; une occurrence qu'on n'a pas pu enregistrer part sans bouton.
- L'appui passe par `domains/channels/reminder_press.handle_reminder_press` : refus d'un compte désactivé ou d'un canal coupé comme pour toute pression, puis le même service que le web (`ReminderFiringService`), dans le fuseau du compte. La transaction est close avant de répondre à Telegram (ADR-304).
- La réponse s'affiche au-dessus de la conversation (`answerCallbackQuery`) : « C'est noté : je te le rappelle le 16/11 à 15:40. », « Déjà reporté… », « Trop tard pour le reporter… », « Rappel arrêté… ». Les boutons s'effacent une fois l'occurrence réglée ; ils restent quand le report tomberait après la prochaine occurrence d'une série (« Ce rappel revient déjà… »), car un délai plus court marche encore.

---

## 8. Voice Transcription

### 8.1 Pipeline

```
Telegram voice message (OGG/Opus)
  -> Download via Bot API (limite 20 MB)
  -> ffmpeg (sous-processus borne) : PCM 16 kHz mono, int16
  -> SherpaSttService.transcribe_pcm_int16_async()
  -> Texte
```

### 8.2 Implementation

```python
# apps/api/src/infrastructure/channels/telegram/voice.py
async def transcribe_voice_message(bot, voice_file_id, voice_duration_seconds=None) -> str | None:
    # 1. Rejet messages trop longs (garde de securite : InboundMessageHandler repond
    #    deja "voice_too_long" a la personne avant d'appeler cette fonction)
    if voice_duration_seconds and voice_duration_seconds > MAX_VOICE_DURATION_SECONDS:
        return None

    # 2. Download OGG bytes (avec validation taille)
    ogg_bytes = await _download_voice_file(bot, voice_file_id)

    # 3. Decodage par ffmpeg (sous-processus borne, jamais sur la boucle) ;
    #    un fichier illisible (FfmpegError) rend None sans appeler le STT
    pcm = await _decode_to_pcm(ogg_bytes)

    # 4. Transcription Sherpa STT
    stt = SherpaSttService(settings)
    result = await stt.transcribe_pcm_int16_async(pcm, sample_rate=16000)
    return result.text or None
```

### 8.3 Prerequis

- **ffmpeg** doit etre installe dans le container Docker (`apt-get install -y ffmpeg`)
- Le decodage tourne dans un sous-processus ffmpeg (`infrastructure/media/ffmpeg.transcode`),
  borne par `TELEGRAM_VOICE_DECODE_TIMEOUT_SECONDS` : rien n'est decode sur la boucle d'evenements
- Limite de duree : 120 secondes maximum
- Limite de taille : 20 MB (`TELEGRAM_MAX_VOICE_FILE_SIZE`)

---

### 8.4 Réponse vocale

Avec les commentaires vocaux activés (`users.voice_enabled`, le même interrupteur que le chat), la réponse à une note vocale part aussi en message vocal, après le texte : ses mots seulement (cartes, marques et adresses de liens laissées de côté), ses premières phrases comme le chat les lit (`VOICE_CHAT_MODE_MAX_SENTENCES`), par la passerelle injectée (`gateway.speak` -> `synthesize_user_text`) : facturée à la personne sous un run à elle, les deux plafonds demandés avant qu'un moteur payant parle (ADR-272). Telegram lit un MP3 comme un message vocal (Bot API 7.3) : rien n'est converti. Une question, un message tapé ou les commentaires vocaux coupés restent écrits ; une voix impossible à produire n'annule jamais la réponse déjà envoyée.

## 9. Comment ajouter un nouveau canal

Telegram est le seul canal implémenté ; aucun autre n'a encore été ajouté. Ce guide ne décrit donc pas une procédure éprouvée, et deux documents font foi :

- l'état du code — ce qui est générique, ce qui est câblé sur Telegram, la question du transport : [CHANNELS_INTEGRATION.md](../technical/CHANNELS_INTEGRATION.md), section « Ajout d'un Nouveau Canal » ;
- la marche à suivre, phase par phase : [NEW_CHANNEL_CHECKLIST.md](../templates/NEW_CHANNEL_CHECKLIST.md).

### 9.1 Ce qu'un canal fournit

Les deux interfaces de la section 2.3 (`BaseChannelSender`, `BaseChannelWebhookHandler`), un formateur qui convertit le Markdown de l'assistant au format du canal et le découpe sous sa limite, la présentation des questions HITL, les messages du bot dans les six langues, ses réglages et son initialisation au démarrage.

### 9.2 Ce qui doit être généralisé d'abord

Le domaine n'est pas encore indépendant de Telegram. Le routeur construit lui-même `TelegramSender` et `TelegramWebhookHandler` ; le traitement des messages importe le formateur, le clavier HITL et la voix de Telegram ; `_send_to_channel()` n'a qu'une branche ; l'écran des réglages ne connaît que `telegram`. Un second canal commence donc par une généralisation, dont la liste exacte est tenue dans le document technique.

### 9.3 Transport

`BaseChannelWebhookHandler` suppose un fournisseur qui envoie ses mises à jour sur une route HTTP. Un canal qui les livre par une connexion maintenue ouverte n'a pas de modèle en production : l'interrogation longue de Telegram n'existe qu'en développement (section 3.3).

---

## 10. Securite

### 10.1 Matrice des risques et mitigations

| Risque | Mitigation | Implementation |
|--------|-----------|----------------|
| Webhook forge | `X-Telegram-Bot-Api-Secret-Token` avec `hmac.compare_digest`, vérifié avant la lecture du corps ; requête refusée quand aucun secret n'est configuré (SEC-024) | `TelegramWebhookHandler.validate_signature()` |
| Mise à jour rejouée | Chaque `update_id` n'est traité qu'une fois pendant `TELEGRAM_UPDATE_DEDUP_TTL_SECONDS` | `_claim_telegram_update()` |
| Spam / flooding | Rate limit per-user (10/min) + global (25/sec) | `ChannelMessageRouter` + `RedisRateLimiter` |
| Messages concurrents | Verrou Redis par personne a jeton de proprietaire, pris par le message comme par le bouton (`try_claim`), tenu pendant le tour et libere par son jeton (`held_claim` ; `CHANNEL_MESSAGE_LOCK_TTL_SECONDS` borne un crash) | `ChannelMessageRouter.route_message()`, `_handle_hitl_callback()` |
| Usurpation d'identite | OTP single-use + TTL + contraintes UNIQUE bidirectionnelles | `ChannelService.verify_otp()` + `UserChannelBinding` |
| Brute-force OTP | Max 5 tentatives par `chat_id`, blocage 15min | `ChannelService.verify_otp()` + Redis counter |
| Bot bloque par user | Auto-disable binding sur `telegram.error.Forbidden` | `TelegramSender._auto_disable_binding()` |
| Voice DoS (OOM) | Limite 20 MB download + 120s duree | `voice.py` : `_download_voice_file()` |

### 10.2 Anti-brute-force OTP

```python
# Redis key: channel_otp_attempts:{chat_id}
# Increment a chaque tentative echouee, EXPIRE 15min
# Apres 5 tentatives -> blocage 15min

attempts_key = f"{CHANNEL_OTP_ATTEMPTS_REDIS_PREFIX}{channel_user_id}"
current_attempts = await redis.get(attempts_key)
if current_attempts and int(current_attempts) >= max_attempts:
    return None  # Bloque

# Sur echec : increment
pipe.incr(attempts_key)
pipe.expire(attempts_key, block_ttl)

# Sur succes : reset
await redis.delete(attempts_key)
```

### 10.3 Contraintes d'unicite de la base

Le modele `UserChannelBinding` impose deux contraintes UNIQUE :
- `UNIQUE(user_id, channel_type)` : un utilisateur ne peut lier qu'un seul compte Telegram
- `UNIQUE(channel_type, channel_user_id)` : un compte Telegram ne peut etre lie qu'a un seul utilisateur

Plus un **index partiel** pour le hot path webhook :
```python
Index("ix_channel_bindings_active_lookup", "channel_type", "channel_user_id",
      postgresql_where="is_active = true")
```

---

## 11. Observabilite

### 11.1 Metriques Prometheus

Le module `metrics_channels.py` expose, suivant le pattern RED (Rate, Errors, Duration) :

| Metrique | Type | Labels |
|----------|------|--------|
| `channel_messages_received_total` | Counter | `channel_type`, `message_type` (`text`, `voice`, `file`, `location`, `command`) |
| `channel_message_processing_duration_seconds` | Histogram | `channel_type` |
| `channel_messages_rejected_total` | Counter | `channel_type`, `reason` |
| `channel_messages_sent_total` | Counter | `channel_type`, `message_type` (`text`, `notification`, `photo`, `document`, `voice`) |
| `channel_send_errors_total` | Counter | `channel_type`, `error_type` |
| `channel_active_bindings` | Gauge | `channel_type` |
| `channel_otp_generated_total` | Counter | `channel_type` |
| `channel_otp_verified_total` | Counter | `channel_type`, `status` |
| `channel_hitl_decisions_total` (questions HITL envoyées, par type d'interaction) | Counter | `channel_type`, `decision` |
| `channel_voice_transcriptions_total` | Counter | `channel_type`, `status` |
| `channel_voice_duration_seconds` | Histogram | `channel_type` |
| `channel_notifications_sent_total` | Counter | `channel_type`, `task_type` |
| `channel_notification_errors_total` | Counter | `channel_type`, `error_type` |

### 11.2 Evenements structlog

Les evenements de logging suivent les conventions structlog du projet :

| Evenement | Contexte |
|-----------|---------|
| `telegram_bot_initialized` | Demarrage du bot (polling ou webhook) |
| `channel_otp_generated` | Code OTP genere |
| `channel_otp_verified` | Code OTP valide avec succes |
| `telegram_otp_verification_failed` | Le cache des codes est illisible : "error" repondu |
| `telegram_otp_account_missing` / `telegram_otp_account_inactive` | Le code nomme un compte disparu / desactive : jamais lie |
| `telegram_otp_binding_creation_failed` | Lecture, insertion ou commit en echec : "error" repondu, rien de lie |
| `channel_message_lookup_failed` / `channel_message_no_binding` | Liaison illisible / absente |
| `channel_message_refused` | Compte desactive ou liaison coupee (`reason` : le code du refus), averti une fois par fenetre |
| `channel_message_rate_limited` | Message rejete (rate limit), averti une fois par fenetre |
| `telegram_hitl_callback_invalid` | Donnees de bouton illisibles, ou action qu'aucun clavier ne dessine : seule leur longueur est journalisee (`callback_data_length`), rien n'est repris |
| `telegram_hitl_callback_lookup_failed` | La liaison d'un bouton HITL est illisible : "error" repondu |
| `telegram_hitl_callback_refused` | Bouton d'un compte desactive ou d'une liaison coupee (`reason`), averti une fois par fenetre |
| `channel_refusal_notice_unavailable` | L'avertissement de la fenetre n'a pas pu etre note (cache injoignable) : la personne est avertie quand meme |
| `channel_message_locked` / `channel_message_lock_failed` | Un tour tourne deja / verrou impossible a prendre |
| `telegram_hitl_callback_locked` / `telegram_hitl_callback_lock_failed` | Les memes, pour un bouton HITL (meme code de prise du verrou que les messages) |
| `channel_message_claim_lost` / `telegram_hitl_callback_claim_lost` | Tour arrete (`claim_loss` : `taken_over` ou `hold_exhausted`) |
| `telegram_hitl_callback_expired` | Question expirée, d'une autre conversation, ou bouton d'une autre question que celle qui attend (empreinte ; `question_pending`) : « hitl_expired » répondu, clavier retiré |
| `telegram_keyboard_removal_refused` | Telegram n'a pas retiré le clavier (déjà retiré par un appui précédent, le plus souvent) : `error_type` seul |
| `telegram_hitl_callback_resume_failed` | La lecture de la conversation ou de la question en attente, ou la reprise, a echoue : "error" repondu |
| `telegram_hitl_callback_processed` | Callback HITL traite |
| `telegram_bot_blocked` | Bot bloque par l'utilisateur (Forbidden) |
| `channel_inbound_hitl_interrupt` | Interruption HITL detectee pendant le streaming |
| `channel_hitl_keyboard_sent` / `channel_hitl_question_unsent` | Question HITL acceptée par Telegram (et comptée) / refusée par Telegram (jamais comptée) |
| `channel_inbound_stream_error` | Le flux a annoncé une erreur : son code seul (`error_code`), jamais son texte ; la personne en reçoit la phrase (§ 5.6) |

---

## 12. Testing

### 12.1 Commandes de test

```bash
# Tous les tests channels, canaux de notification compris
# (--no-cov : le plancher de couverture de pyproject.toml vaut pour la suite
# entiere ; un sous-ensemble vert sortirait en echec)
cd apps/api
.venv/Scripts/pytest tests/unit/domains/channels/ tests/unit/infrastructure/channels/ \
  tests/unit/infrastructure/proactive/test_notification_channels.py -v --no-cov

# Tests specifiques par fichier
.venv/Scripts/pytest tests/unit/domains/channels/test_service.py -v --no-cov
.venv/Scripts/pytest tests/unit/domains/channels/test_message_router.py -v --no-cov
.venv/Scripts/pytest tests/unit/domains/channels/test_inbound_handler.py -v --no-cov
.venv/Scripts/pytest tests/unit/infrastructure/channels/telegram/test_formatter.py -v --no-cov
.venv/Scripts/pytest tests/unit/infrastructure/channels/telegram/test_webhook_handler.py -v --no-cov
.venv/Scripts/pytest tests/unit/infrastructure/channels/telegram/test_hitl_keyboard.py -v --no-cov
.venv/Scripts/pytest tests/unit/infrastructure/channels/telegram/test_voice.py -v --no-cov
```

### 12.2 Repartition des tests

Les suites de tests du canal sont `tests/unit/domains/channels/`,
`tests/unit/infrastructure/channels/` et les canaux de notification
(`tests/unit/infrastructure/proactive/test_notification_channels.py`). Leur nombre
se lit, il ne se recopie pas :

```bash
cd apps/api && .venv/Scripts/pytest --collect-only --no-cov tests/unit/domains/channels tests/unit/infrastructure/channels tests/unit/infrastructure/proactive/test_notification_channels.py | tail -1
```

### 12.3 Mocker le webhook en test

Pour tester le webhook sans Telegram reel, creer un payload simule :

```python
import pytest
from src.infrastructure.channels.telegram.webhook_handler import TelegramWebhookHandler

@pytest.mark.asyncio
async def test_parse_text_message():
    handler = TelegramWebhookHandler()
    payload = {
        "update_id": 123456,
        "message": {
            "message_id": 42,
            "chat": {"id": 98765, "type": "private"},
            "from": {"id": 98765, "first_name": "Alice", "username": "alice42"},
            "text": "Quel temps fait-il ?",
            "date": 1709683200,
        },
    }
    message = await handler.parse_update(payload)
    assert message is not None
    assert message.text == "Quel temps fait-il ?"
    assert message.channel_user_id == "98765"
```

### 12.4 Mocker le TelegramSender

```python
from unittest.mock import AsyncMock
from src.domains.channels.abstractions import BaseChannelSender

def create_mock_sender() -> BaseChannelSender:
    sender = AsyncMock(spec=BaseChannelSender)
    sender.send_message.return_value = "msg_123"
    sender.send_notification.return_value = True
    sender.send_typing_indicator.return_value = None
    sender.remove_keyboard.return_value = True
    return sender
```

### 12.5 Tester le callback HITL

```python
@pytest.mark.asyncio
async def test_parse_hitl_callback():
    handler = TelegramWebhookHandler()
    payload = {
        "update_id": 123457,
        "callback_query": {
            "id": "cb_123",
            "data": "hitl:confirm:conv-uuid-here:0a1b2c3d",
            "message": {
                "message_id": 42,
                "chat": {"id": 98765, "type": "private"},
            },
            "from": {"id": 98765, "first_name": "Alice"},
        },
    }
    message = await handler.parse_update(payload)
    assert message is not None
    assert message.callback_data == "hitl:confirm:conv-uuid-here:0a1b2c3d"
```

---

## 13. Troubleshooting

### Probleme : Le bot ne repond pas

1. Verifier `CHANNELS_ENABLED=true` dans `.env`
2. Verifier `TELEGRAM_BOT_TOKEN` est configure
3. Verifier les logs : `telegram_bot_initialized` doit apparaitre au demarrage
4. En mode dev : verifier que le long polling est actif (`telegram_bot_initialized_polling`)
5. En mode prod : verifier que l'URL webhook est accessible en HTTPS

### Probleme : Webhook renvoie 403

- Verifier que `TELEGRAM_WEBHOOK_SECRET` dans `.env` correspond au secret configure lors de `set_webhook()`
- Sans secret configuré, toute requête est refusée, y compris en développement (erreur `telegram_webhook_rejected_no_secret` au journal). En interrogation longue, sans `TELEGRAM_WEBHOOK_URL`, Telegram n'appelle pas cette route

### Probleme : OTP invalide ou expire

- Le code OTP a un TTL de 300 secondes (5 minutes) -- l'utilisateur doit agir rapidement
- Le code est **single-use** : une fois consomme (meme en echec de creation du binding), il faut en generer un nouveau
- Si `channel_otp_brute_force_blocked` dans les logs : l'utilisateur a depasse 5 tentatives, attendre 15 minutes

### Probleme : Messages vocaux non transcrits

- Verifier que `ffmpeg` est installe dans le container Docker
- Verifier les logs : `telegram_voice_transcription_failed` avec le stack trace
- Limite de duree : `MAX_VOICE_DURATION_SECONDS` -- le bot repond "voice_too_long" avant
  toute transcription et compte `channel_voice_transcriptions_total{status="too_long"}` ;
  l'evenement `telegram_voice_too_long` n'apparait que si la garde de `voice.py` sert
- Limite de taille : 20 MB maximum (`telegram_voice_file_too_large`)

### Probleme : HITL buttons ne fonctionnent pas

- Verifier que `callback_query` est dans `allowed_updates` du webhook
- Verifier les logs : `telegram_hitl_callback_invalid` si le format `callback_data` est incorrect
- `telegram_hitl_callback_expired` : l'interruption HITL a expire cote serveur (une reinitialisation la purge aussi : la conversation garde son identifiant, `owner_match` reste `true`), ou le bouton n'appartient pas a la conversation de la personne (`owner_match=false` : le chat a ete lie depuis a un autre compte, le compte n'a plus de conversation active, ou des donnees de rappel forgees), ou le bouton appartient à une autre question que celle qui attend (`question_pending=true` : un clavier resté sous une question précédente, ou dessiné avant les empreintes)

### Probleme : Notifications non recues

- Verifier que le binding est actif (`is_active = true`)
- `telegram_bot_blocked` dans les logs : l'utilisateur a bloque le bot (binding auto-desactive)
- `telegram_rate_limit` : le bot a atteint les limites Telegram Bot API (retry automatique)

### Probleme : Messages tronques ou mal formates

- Le formatage Markdown -> HTML est basique (bold, italic, code, links)
- Les cards HTML du frontend web sont strippees automatiquement via `strip_html_cards()`
- Si `telegram_send_bad_request` : le HTML genere est invalide, le sender retente en texte brut (fallback)
- Un message HTML long est decoupe par `split_html_message` (`html_split.py`) : une partie ne coupe jamais une balise ni une entite, ferme ce qu'elle a ouvert et la suivante le rouvre (`<pre>`, liens et imbrications compris) ; la longueur est comptee en unites UTF-16, l'unite de Telegram (un emoji compte deux). Avant, une coupe au milieu de `<b>...</b>` etait refusee par Telegram puis renvoyee en texte brut, balises visibles
- Verifier `TELEGRAM_MESSAGE_MAX_LENGTH` (defaut 4000, max Telegram 4096)

### Probleme : un message reçoit 👀 au lieu d'une réponse (message precedent encore en cours)

- Le verrou Redis par personne est tenu tant que le tour precedent tourne (rearme pendant le tour) : le nouveau message attend son tour (réaction 👀, [5.8](#58-messages-écrits-pendant-que-lia-travaille)) et part dès que LIA est libre -- deux tours sur la meme conversation ecriraient l'un a cote de l'autre
- Une réponse à une question en attente, une position ou un fichier n'attendent pas : la personne est invitée à les renvoyer
- Une personne au-dela de son debit (`CHANNEL_RATE_LIMIT_PER_USER_PER_MINUTE`) recoit aussi "busy", une fois par fenetre : `channel_message_rate_limited` dans les logs
- Apres un crash du worker, le verrou expire au plus `CHANNEL_MESSAGE_LOCK_TTL_SECONDS` plus tard
- `channel_message_claim_lost` dans les logs : `claim_loss=taken_over`, un autre tour a pris le verrou (cache injoignable plus longtemps que le TTL) ; `claim_loss=hold_exhausted`, le tour a depasse `BACKGROUND_RUNS_STREAM_SAFETY_TTL_SECONDS` ; dans les deux cas il a ete arrete et la personne a recu "error"
