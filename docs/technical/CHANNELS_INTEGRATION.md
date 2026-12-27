# Multi-Channel Messaging Integration (evolution F3)

> Architecture et guide d'intégration pour les canaux de messagerie externes (Telegram).

**Phase**: evolution Feature 3 — Multi-Channel Telegram Integration
**Créé**: 2026-03-03
**Statut**: Implémenté

---

## Vue d'Ensemble

LIA supporte les **canaux de messagerie externes** comme complément à l'interface web. Les utilisateurs peuvent chatter avec LIA, recevoir des notifications proactives, répondre aux questions HITL (confirmer un brouillon ou une action, trancher une ambiguïté) et envoyer des messages vocaux — le tout depuis Telegram.

Telegram est aujourd'hui le seul canal. Ce qui a été écrit pour en accueillir d'autres (Discord, WhatsApp...) est en place : les interfaces `BaseChannelSender` et `BaseChannelWebhookHandler`, le modèle `UserChannelBinding`, la liaison par code et les métriques, toutes étiquetées par type de canal. Le reste du domaine ne l'est pas encore : il importe directement l'implémentation Telegram. Ajouter un canal commence donc par généraliser ces points, listés dans la section « Ajout d'un Nouveau Canal » en fin de document.

### Fonctionnalités

| Fonctionnalité | Description |
|---------------|-------------|
| Chat bidirectionnel | Messages texte, vocaux, photos, documents et positions Telegram ↔ pipeline agent LIA |
| Notifications proactives | Intérêts, rappels, résultats des routines, [heartbeat autonome](./HEARTBEAT_AUTONOME.md) → Telegram |
| Commandes | `/stop` arrête la réponse en cours, `/help` ; menu publié dans les 6 langues |
| Messages en attente | Un message écrit pendant que LIA travaille attend son tour ([WAITING_MESSAGES.md](./WAITING_MESSAGES.md), ADR-384) |
| Fichiers, dans les deux sens | Photos et documents reçus comme les pièces jointes du chat, albums regroupés ; fichiers produits par LIA envoyés |
| Réponse vocale | Une note vocale reçoit aussi une réponse vocale quand les commentaires vocaux sont activés |
| HITL (Human-in-the-Loop) | Boutons inline Telegram pour confirmer ou annuler un brouillon, une action, une boucle FOR_EACH ; réponse tapée pour une clarification |
| Messages vocaux | OGG/Opus → PCM 16kHz → Sherpa STT → texte |
| Liaison OTP | Code 6 chiffres via Redis, TTL 5min, single-use |
| Multi-langue | 6 langues (fr, en, es, de, it, zh-CN — le code backend du chinois) pour les messages du bot et les boutons HITL : la langue du compte lié, celle que déclare le client Telegram tant que personne n'est connu (ADR-323) |

---

## Architecture

```
INBOUND (Telegram → LIA):
Telegram Bot API → POST /api/v1/channels/telegram/webhook
  → TelegramWebhookHandler (signature check, parse Update → ChannelInboundMessage)
  → ChannelMessageRouter (lookup binding, rate limit, per-user Redis lock)
  → InboundMessageHandler (AgentService.stream_chat_response, collect tokens)
  → TelegramSender (format MD→HTML, split 4000 chars, send via Bot API)

OUTBOUND (LIA → Telegram notifications):
NotificationDispatcher.dispatch()
  → Step 1: Archive (existant)
  → Step 2: FCM push (existant)
  → Step 3: SSE real-time (existant)
  → Step 4: _send_channels() → send_notification_to_channels() → _send_to_channel() → TelegramSender.send_notification()
```

### Structure des Fichiers

```
apps/api/src/domains/channels/           # Domaine (interfaces génériques ; le traitement importe encore Telegram)
├── abstractions.py                      # Interfaces: BaseChannelSender, BaseChannelWebhookHandler, messages normalisés
├── models.py                            # UserChannelBinding (SQLAlchemy), ChannelType
├── schemas.py                           # Pydantic: OTP, Binding CRUD
├── repository.py                        # UserChannelBindingRepository
├── service.py                           # ChannelService (OTP, CRUD, toggle)
├── preferences.py                       # Préférences de la personne, résolues une fois pour le message et le bouton HITL
├── preference_commands.py               # Activer, couper, délier une liaison (HTTP et actions d'application confirmées)
├── read_projection.py                   # Projection de la liste des liaisons (HTTP et lecture d'application)
├── message_router.py                    # ChannelMessageRouter (binding lookup, lock, rate limit)
├── inbound_handler.py                   # InboundMessageHandler (agent pipeline, content_replacement dedup)
└── router.py                            # FastAPI endpoints + webhook + background tasks

apps/api/src/infrastructure/channels/
├── assistant_gateway.py                 # Frontière canal → assistant, installée au démarrage (le domaine n'importe pas les agents)
└── telegram/                            # Implémentation Telegram
    ├── bot.py                           # Bot lifecycle (init/shutdown, webhook setup, getMe → bot_username)
    ├── webhook_handler.py               # Signature check, parse Update
    ├── sender.py                        # TelegramSender (send_message, send_text, typing, notification, remove_keyboard)
    ├── flood_control.py                 # Lecteur unique du délai demandé par le contrôle de débit de Telegram
    ├── formatter.py                     # MD→HTML, split, strip_html_cards, notification format, bot messages i18n
    ├── html_split.py                    # Découpe d'un message HTML en parties que Telegram sait analyser
    ├── hitl_keyboard.py                 # InlineKeyboard builders pour HITL (6 langues)
    └── voice.py                         # Download OGG → transcode PCM → Sherpa STT

apps/api/src/domains/agents/api/channel_gateway.py   # Implémentation de la frontière, côté assistant

apps/web/src/
├── components/settings/ChannelSettings.tsx    # UI liaison Telegram
└── hooks/useChannelBindings.ts                # API hooks
```

---

## Configuration

### Variables d'environnement

| Variable | Défaut | Description |
|----------|--------|-------------|
| `CHANNELS_ENABLED` | `false` | Feature flag global |
| `TELEGRAM_BOT_TOKEN` | — | Token @BotFather |
| `TELEGRAM_WEBHOOK_SECRET` | — | Secret pour validation webhook |
| `TELEGRAM_WEBHOOK_URL` | — | URL publique prod (si absent → long polling dev) |
| `TELEGRAM_MESSAGE_MAX_LENGTH` | `4000` | Max avant split (100-4096) |
| `TELEGRAM_LINK_PREVIEW_ENABLED` | `false` | Aperçu des liens sous les messages du bot |
| `CHANNEL_OTP_TTL_SECONDS` | `300` | TTL OTP Redis |
| `CHANNEL_OTP_LENGTH` | `6` | Longueur code OTP |
| `CHANNEL_OTP_MAX_ATTEMPTS` | `5` | Tentatives de code avant blocage, par chat |
| `CHANNEL_OTP_BLOCK_TTL_SECONDS` | `900` | Durée du blocage après trop de tentatives |
| `CHANNEL_RATE_LIMIT_PER_USER_PER_MINUTE` | `10` | Rate limit inbound |
| `CHANNEL_MESSAGE_LOCK_TTL_SECONDS` | `120` | Borne de crash du verrou de tour (réarmé pendant le tour) |
| `TELEGRAM_UPDATE_DEDUP_TTL_SECONDS` | `600` | Fenêtre pendant laquelle une mise à jour déjà vue est écartée |

### Mode Dev vs Prod

| Aspect | Dev (pas de TELEGRAM_WEBHOOK_URL) | Prod (TELEGRAM_WEBHOOK_URL set) |
|--------|-----------------------------------|--------------------------------|
| Transport | Long polling via `python-telegram-bot` Application | Webhook via FastAPI endpoint |
| Bridge | `MessageHandler` + `CallbackQueryHandler` → `process_telegram_update()` | FastAPI endpoint → `process_telegram_update()` |
| URL publique | Non requise | Requise (HTTPS) |

---

## Flux Principaux

### 1. Liaison OTP

1. UI affiche le nom du bot (`@BotName`) dès l'état vide (auto-découvert via `getMe` au démarrage, exposé dans `GET /channels` → `telegram_bot_username`)
2. User clique "Lier Telegram" dans Settings > Features > Canaux
3. `POST /channels/otp/generate` → code 6 chiffres
4. Redis: `SET channel_otp:{code} = {user_id, channel_type} EX 300`
5. UI affiche le code + lien `@BotName`
6. User envoie `/start {code}` au bot
7. Webhook → parse → détecte `/start {otp}` → `_handle_otp_verification()` ; tant que
   le code n'est pas vérifié, le bot parle la langue que déclare le client Telegram
   (`from.language_code`)
8. Redis : vérifie le code (usage unique) ; le compte qu'il nomme est lu et la
   liaison créée dans UNE session courte, désactivé compris : un compte désactivé
   reçoit `account_inactive` et n'est jamais lié ; un compte introuvable, une
   lecture ou une écriture qui échoue répondent `error` et ne lient rien — jamais
   un compte que personne n'a pu vérifier
9. Le bot répond `otp_success` dans la langue du compte, une fois la session
   fermée (ADR-304)

**Anti-brute-force** : Redis `channel_otp_attempts:{chat_id}` avec INCR + EXPIRE 15min. Après 5 tentatives → blocage 15min.

### 2. Message Inbound

**Critique** : Le webhook retourne 200 immédiatement (sinon Telegram retry ~5s). Le traitement part en arrière-plan par `safe_fire_and_forget()` (`infrastructure/async_utils.py` : référence forte sur la tâche, exceptions journalisées).

1. `POST /channels/telegram/webhook` → secret vérifié avant toute lecture du corps (SEC-024 ; sans secret configuré, la requête est refusée) → une mise à jour déjà vue est écartée (`_claim_telegram_update()` : clé `telegram_update:{update_id}` posée une seule fois pour `TELEGRAM_UPDATE_DEDUP_TTL_SECONDS` ; si le cache ne répond pas, la mise à jour est traitée) → `return {"ok": True}`
2. Background task: `process_telegram_update(payload)`
3. `TelegramWebhookHandler.parse_update()` → `ChannelInboundMessage` (texte, voix, fichiers et album, position ou lieu, message cité) ; `/stop`, `/help` et `/start` sont répondus par `commands.handle_command()` AVANT toute réservation de tour
4. `ChannelMessageRouter.route_message()`:
   - `gather_album()` (`albums.py`) : les parties d'un album remettent leurs fichiers à la première par Redis ; un seul tour répond à l'album
   - `read_binding_and_person()` : le binding par `(channel_type, channel_user_id)`
     et la ligne `User` qu'il nomme, dans une session courte, comptes et bindings
     désactivés compris ; une lecture en échec reçoit `error`, un inconnu `unbound`,
     dans la langue déclarée — celle du client Telegram
   - `resolve_channel_preferences(user)` : langue, fuseau, mémoire, journaux,
     psyché et mode d'exécution — `pipeline`, `react` ou `auto` (ADR-390), porté
     par `ChannelAgentRequest.user_execution_mode`, champ obligatoire —, lus sur la
     ligne du compte : un message Telegram tourne dans le mode du chat
   - Refus, dans cet ordre : `refusal_for()` (un compte désactivé reçoit
     `account_inactive`, un binding coupé `channel_disabled`), puis la limite de
     débit par personne (`busy`), dans la langue du compte, et rien ne tourne.
     Chaque message refusé est compté, mais la personne n'est avertie qu'une
     fois par fenêtre de débit (clé `channel_rate:notice:*`, partagée avec les
     boutons HITL — `answer_refusal()`) : répondu message par message, un
     compte qui continuait d'écrire recevait autant de réponses qu'il envoyait
     de messages. Un cache qui ne peut pas noter l'avertissement ne fait pas
     taire le refus : la personne est avertie (`channel_refusal_notice_unavailable`
     au journal), comme le limiteur de débit laisse passer quand il ne peut pas
     compter
   - Verrou Redis `channel_msg_lock:{user_id}` à jeton de propriétaire
     (`try_claim`) ; déjà pris → le message attend son tour (`keep_waiting`,
     ADR-384 : gardé pour la discussion principale, réaction 👀), sans
     compter de rejet. Il est TENU pendant tout le tour
     (`held_claim` : réarmé plusieurs fois par `CHANNEL_MESSAGE_LOCK_TTL_SECONDS`,
     qui n'est qu'une borne en cas de crash — un tour dure bien plus), et au
     plus `BACKGROUND_RUNS_STREAM_SAFETY_TTL_SECONDS` (la plus longue exécution
     plausible) : au-delà, le tour est arrêté et le verrou rendu
   - La question en attente : `read_pending_question(conversation_id)`, lue dans la
     base Redis « cache », là où le moteur l'écrit, et non dans celle du verrou de
     tour ; lue à plat comme le chat la lit (`HITLStore.get_pending`), elle donne
     le run où la question a été posée (`run_id`), que la réponse reprend
5. `InboundMessageHandler.handle()`:
   - Les mots du message (`_words`) : son texte, la transcription de sa voix (download OGG → transcode → Sherpa STT), les mots de sa position ou de son lieu, ou les noms de ses fichiers — sous le message qu'il cite, sauf s'il répond à une question
   - Typing indicator continu (toutes les 4s)
   - Ses fichiers : `channel_files.receive_files()`, par la porte d'upload du chat, sous l'interrupteur `ATTACHMENTS`, tout ou rien ; un refus est dit et aucun tour ne part
   - `AgentService.stream_chat_response()` par la passerelle → tour **annulable** (`/stop`, Stop du chat), position partagée en géolocalisation consentie, fichiers en pièces jointes ; lu jusqu'à son terme (`_ChannelTurn`) : sa queue enregistre la question en attente et commite les jetons
   - Compte occupé (`ConversationBusy`) → les fichiers reçus sont oubliés ; les mots attendent leur tour, sauf une réponse à une question, une position ou des fichiers
   - Si le tour s'est arrêté sur une question → les fichiers produits, puis la question (`hitl_question_token` / `generated_question`) + son clavier inline
   - Sinon → `telegram_answer_html()` (la porte unique) → split → send ; puis les fichiers produits (`send_generated_files`, depuis leurs lignes) ; puis, pour une note vocale avec les commentaires vocaux activés, la réponse lue (`gateway.speak` → `send_voice`)
   - Le découpage HTML compte les unités UTF-16 et referme chaque balise dans
     chaque partie. Un lien dont les balises ne laissent pas de place au texte
     garde son libellé sans lien. Les coupures d'un bloc de code préservent ses
     retours à la ligne et ses espaces ; un préfixe composé uniquement de blancs
     qui remplirait une partie est écarté, car Telegram refuse un message vide.
6. `held_claim` libère le verrou en comparant son jeton : un verrou qu'un autre tour a
   pris n'est jamais libéré — la libération n'est même pas demandée quand le
   gardien a vu la reprise, et quand la reprise suit son dernier rafraîchissement
   la comparaison répond 0 —, et le tour qui l'a perdu est arrêté
   au rafraîchissement suivant. Un refus, un délai dépassé ou une erreur Redis
   arrête le travail protégé : un jeton absent n'est jamais repris par son ancien
   détenteur, car un successeur peut déjà avoir travaillé puis libéré le verrou.
   Le rafraîchissement est lui-même borné par sa période
   (`ClaimLost`, compté `claim_lost`, la personne reçoit `error`) ; une autre
   annulation (arrêt du worker) reste une annulation, propagée une fois le verrou
   libéré

**Déduplication `content_replacement`** : Le streaming LangGraph peut émettre le texte final de deux façons — incrémentalement via des chunks `token`, puis en bloc via un chunk `content_replacement` (texte post-traitement avec HTML cards). `InboundMessageHandler._stream_and_collect()` (qui lit le flux par `_ChannelTurn`) retient `content_replacement` comme source **autoritaire** : quand présent, il remplace les tokens collectés (après `strip_html_cards()` pour retirer le HTML). En fallback (réponses simples sans cards), les tokens collectés sont utilisés directement.

**Un tour qui échoue le dit** (2026-12-22, ADR-303) : `_ChannelTurn.failure_key` nomme la phrase d'un échec que le flux a annoncé, envoyée après ce que le tour avait déjà écrit, comme le chat ajoute sa bulle d'erreur. Un plafond de dépense (`usage_limit_exceeded`, `instance_budget_exhausted`) est mis en mots par le canal lui-même (`usage_limit`, `instance_budget`, les mots du chat) : le texte qui accompagne ce code est technique et n'est jamais gardé. Tout autre échec part dans la phrase que le tour a écrite dans la langue de la personne, dessinée par la porte unique `telegram_answer_html`, ou dans la phrase générique `error` quand il n'en a écrit aucune. Un arrêt (`/stop`) et une décision périmée (`hitl_expired`) sont dits ailleurs. Jusqu'à ce jour, un tour en échec sans texte ne recevait aucune réponse : la personne voyait « écrit… », puis rien.

**Session DB** : Background task utilise `async with get_db_context() as db:` (hors lifecycle requête FastAPI).

### 3. HITL via Telegram

Chaque type d'interaction déclare sa réponse (`hitl_keyboard._HITL_TYPE_BUTTONS`, vérifié au démarrage) :
- **Boutons inline** : Draft Critique et Tool Confirmation (`[Confirmer] [Annuler]`), FOR_EACH Confirm (`[Continuer] [Arrêter]`) — Plan Approval (`[Approuver] [Rejeter]`) et Destructive Confirm (`[Confirmer] [Annuler]`) n'ont aujourd'hui aucun producteur
- **Réponse texte** : Clarification, Entity Disambiguation — Edit Confirmation, déclarée aussi, n'a aucun producteur

**Callback flow** :
1. Agent émet `hitl_interrupt_metadata`, la question en `hitl_question_token`, puis `hitl_interrupt_complete` (`generated_question`) ; la queue du flux enregistre la question en attente
2. `InboundMessageHandler` lit le flux jusqu'à son terme, puis envoie la question
3. `hitl_keyboard.py` construit l'InlineKeyboard avec `callback_data = "hitl:{action}:{conversation_id}:{empreinte}"` — l'empreinte nomme la question (`question_fingerprint` de son `message_id`)
4. User appuie sur un bouton → Telegram envoie `callback_query`
5. `_handle_hitl_callback()` : parse → `read_binding_and_person()` et `refusal_for()`, comme le flux entrant (un compte désactivé ou un binding coupé est refusé, jamais repris) → le même verrou de tour que le message, tenu pendant la reprise (un double appui ou un bouton pressé pendant un tour reçoit `busy`), chaque refus compté — un compte refusé est averti une fois par fenêtre, par la même clé que ses messages —, un échec de la reprise répondu et journalisé → la conversation du bouton doit être celle de la personne (une lecture en échec reçoit `error`), la question encore en attente, et l'empreinte du bouton la sienne — sinon `hitl_expired` et clavier retiré, jamais un silence → clavier retiré, texte conservé (`remove_keyboard`) → `stream_chat_response(original_run_id=..., hitl_decision={message_id, action})` : la décision structurée de la carte du chat, appliquée sans modèle, dans la langue du compte

### 4. Notifications Outbound

`NotificationDispatcher.dispatch()` a été étendu avec un 4ème canal :
1. Archive (existant)
2. FCM push (existant, tronqué à 150 chars)
3. SSE real-time (existant)
4. **Channels** : `_send_channels()` → `send_notification_to_channels()` → `_send_to_channel()` → `TelegramSender.send_notification()` (contenu complet, non tronqué)

**Le choix de la personne d'abord** ([ADR-406](../architecture/ADR-406-Each-Event-Has-Its-Channels-And-A-Banner-Keeps-The-Unread.md)) : Telegram suit l'interrupteur **Push** de l'événement dans Réglages › Notifications › Par événement, demandé à la porte unique `notifications/channel_policy.channels_for` ; un événement dont le push est coupé n'atteint ni les appareils, ni ntfy, ni Telegram. Le bandeau des non-lus n'existe que dans l'application.

**Point d'entrée public** : `send_notification_to_channels()` (fonction module-level dans `notification.py`) est réutilisable par tout système de notification (proactive, reminders, scheduled actions). Les canaux reçoivent le contenu intégral ; seul FCM est tronqué (preview mobile).

**Callers** :
- `NotificationDispatcher._send_channels()` → notifications proactives (intérêts, heartbeat), avec le contenu tel que le chat le montre et la langue de la personne : `format_notification()` rend le corps par `telegram_answer_html()`
- `scheduled_action_notices.notify_result()` → résultats des routines, servis aux canaux AVANT le push FCM (ADR-304)
- `reminder_notification.py` → rappels utilisateur (si `CHANNELS_ENABLED=true`)
- `discussion_delivery.py` → ouvertures des discussions proactives (si `CHANNELS_ENABLED=true`, pour une ouverture non sensible que `_may_send()` autorise)

### 5. Messages Vocaux

Pipeline : Telegram OGG/Opus → ffmpeg (sous-processus borné, `infrastructure/media/ffmpeg.transcode`) → PCM 16 kHz mono int16 → `SherpaSttService.transcribe_pcm_int16_async()` → texte

**Prérequis** : `ffmpeg` installé dans le container Docker (`apt-get install -y ffmpeg`).

**Réponse vocale** : avec `users.voice_enabled` (les commentaires vocaux du chat), la réponse à une note vocale part aussi en message vocal, après le texte. La passerelle (`gateway.speak`, côté assistant : les canaux n'importent pas le domaine voix, qui importe l'assistant) lit les mots de la réponse sans marques ni adresses de liens, ses `VOICE_CHAT_MODE_MAX_SENTENCES` premières phrases, par `synthesize_user_text` (run à part, facturé à la personne, plafonds demandés) ; le MP3 part tel quel (`send_voice`, Bot API 7.3).

---

## Modèle de Données

### `UserChannelBinding`

| Colonne | Type | Contraintes |
|---------|------|------------|
| `id` | UUID PK | BaseModel |
| `user_id` | UUID FK users | CASCADE, indexed |
| `channel_type` | String(20) | NOT NULL |
| `channel_user_id` | String(100) | NOT NULL |
| `channel_username` | String(255) | nullable |
| `is_active` | Boolean | default true |
| `created_at` / `updated_at` | DateTime | BaseModel |

**Contraintes** :
- `UNIQUE(user_id, channel_type)` — un seul Telegram par user
- `UNIQUE(channel_type, channel_user_id)` — un seul user par compte Telegram
- Partial index sur `(channel_type, channel_user_id) WHERE is_active = true`

---

## Sécurité

| Risque | Mitigation |
|--------|-----------|
| Webhook forgé | `X-Telegram-Bot-Api-Secret-Token` (hmac.compare_digest), vérifié avant la lecture du corps ; sans secret configuré, la requête est refusée et le mode webhook ne démarre pas (SEC-024) |
| Mise à jour rejouée | Chaque `update_id` n'est traité qu'une fois pendant `TELEGRAM_UPDATE_DEDUP_TTL_SECONDS` |
| Spam | Rate limit per-user (10/min) + global (25/sec) |
| Messages concurrents | Verrou Redis par personne à jeton de propriétaire, pris par le message comme par le bouton (`try_claim`), tenu pendant le tour et libéré par son jeton (`held_claim` ; `CHANNEL_MESSAGE_LOCK_TTL_SECONDS` borne un crash) |
| Usurpation d'identité | OTP single-use + TTL + UNIQUE constraints bidirectionnelles |
| Brute-force OTP | Max 5 tentatives par chat_id, blocage 15min |
| Bot bloqué par user | Auto-disable binding sur `telegram.error.Forbidden` |
| Voice DoS (OOM) | Limite 20 MB sur le download OGG (`TELEGRAM_MAX_VOICE_FILE_SIZE`) |

---

## Observabilité

### Prometheus Metrics (`metrics_channels.py`)

| Métrique | Type | Labels |
|----------|------|--------|
| `channel_messages_received_total` | Counter | channel_type, message_type |
| `channel_message_processing_duration_seconds` | Histogram | channel_type |
| `channel_messages_rejected_total` | Counter | channel_type, reason |
| `channel_messages_sent_total` | Counter | channel_type, message_type |
| `channel_send_errors_total` | Counter | channel_type, error_type |
| `channel_active_bindings` | Gauge | channel_type |
| `channel_otp_generated_total` | Counter | channel_type |
| `channel_otp_verified_total` | Counter | channel_type, status |
| `channel_hitl_decisions_total` (questions HITL envoyées) | Counter | channel_type, decision |
| `channel_voice_transcriptions_total` | Counter | channel_type, status |
| `channel_voice_duration_seconds` | Histogram | channel_type |
| `channel_notifications_sent_total` | Counter | channel_type, task_type |
| `channel_notification_errors_total` | Counter | channel_type, error_type |

### structlog Events

Les principaux événements du canal, avec ce que chacun signifie, sont listés dans [GUIDE_TELEGRAM_INTEGRATION.md § 11.2](../guides/GUIDE_TELEGRAM_INTEGRATION.md).

---

## Tests

```bash
# Tous les tests channels, canaux de notification compris
# (--no-cov : le plancher de couverture de pyproject.toml vaut pour la suite
# entière ; un sous-ensemble vert sortirait en échec)
cd apps/api && .venv/Scripts/pytest tests/unit/domains/channels/ tests/unit/infrastructure/channels/ tests/unit/infrastructure/proactive/test_notification_channels.py -v --no-cov

# Tests spécifiques
.venv/Scripts/pytest tests/unit/domains/channels/test_inbound_handler.py -v --no-cov
.venv/Scripts/pytest tests/unit/infrastructure/channels/telegram/test_voice.py -v --no-cov
.venv/Scripts/pytest tests/unit/infrastructure/channels/telegram/test_hitl_keyboard.py -v --no-cov
```

Les suites de tests du canal sont `tests/unit/domains/channels/`,
`tests/unit/infrastructure/channels/` et les canaux de notification
(`tests/unit/infrastructure/proactive/test_notification_channels.py`). Leur nombre
se lit, il ne se recopie pas :

```bash
cd apps/api && .venv/Scripts/pytest --collect-only --no-cov tests/unit/domains/channels tests/unit/infrastructure/channels tests/unit/infrastructure/proactive/test_notification_channels.py | tail -1
```

---

## Ajout d'un Nouveau Canal

Telegram est le seul canal implémenté et aucun second canal n'a encore été ajouté : ce qui suit décrit l'état du code, pas une procédure éprouvée. La marche à suivre, phase par phase, est dans [NEW_CHANNEL_CHECKLIST.md](../templates/NEW_CHANNEL_CHECKLIST.md).

### Ce qui est déjà générique

- Les interfaces `BaseChannelSender` et `BaseChannelWebhookHandler`, et les messages normalisés `ChannelInboundMessage` / `ChannelOutboundMessage` (`abstractions.py`).
- Le modèle `UserChannelBinding` : `channel_type` est une chaîne, une nouvelle valeur ne demande aucune migration.
- La liaison par code : `ChannelService.generate_otp()`, `verify_otp()` et `create_binding()` prennent le type de canal en paramètre.
- `ChannelMessageRouter` et `InboundMessageHandler` reçoivent un `BaseChannelSender` et n'appellent que les méthodes de l'interface.
- La frontière vers l'assistant (`ChannelAssistantGateway`), les préférences de la personne (`resolve_channel_preferences()`) et le verrou de tour.
- Les métriques de `metrics_channels.py`, toutes étiquetées `channel_type`.

### Ce qui est câblé sur Telegram

Chacun de ces points doit être généralisé avant qu'un second canal fonctionne :

| Où | Ce qui est câblé |
|----|------------------|
| `router.py` | La seule route entrante est `/telegram/webhook`. Le traitement (`process_telegram_update()`, `_dispatch_update()`, `_handle_hitl_callback()`, `_handle_otp_verification()`) construit lui-même `TelegramWebhookHandler` et `TelegramSender`, et répond par `send_text()`, une méthode de `TelegramSender` que l'interface ne déclare pas. La déduplication porte sur l'`update_id` de Telegram |
| `inbound_handler.py` | Le rendu du texte (`telegram_answer_html()`), le clavier des questions (`build_hitl_keyboard()`), la voix et l'intervalle de frappe viennent du paquet Telegram ; la métrique des questions HITL est étiquetée `telegram` en dur |
| `commands.py`, `waiting.py` | Les commandes et les avis d'un message retenu répondent par `TelegramSender` et `get_bot_message()` ; les boutons d'un message retenu sont ceux de `waiting_keyboard.py` ; le menu des commandes est posé par `ensure_telegram_commands()` |
| `channel_files.py`, `albums.py` | Les fichiers sont téléchargés par l'API Bot (`telegram/files.py`, plafond de 20 Mo) ; un album est un `media_group_id` |
| `message_router.py` | Les messages du bot (`busy`, `unbound`, `error`...) sont lus par `get_bot_message()` dans `TELEGRAM_BOT_MESSAGES`, la table du formateur Telegram |
| `abstractions.py` | `ChannelOutboundMessage.parse_mode` vaut `"HTML"` par défaut, le format de Telegram |
| `read_projection.py`, `schemas.py` | La liste des liaisons porte un champ `telegram_bot_username` |
| `infrastructure/proactive/notification.py` | `_send_to_channel()` n'a qu'une branche ; tout autre type est journalisé `channel_type_unsupported` et rien n'est envoyé |
| Démarrage et arrêt | `init_telegram_bot()` (`infrastructure/startup/integrations.py`), la pose du webhook par le leader (`infrastructure/startup/schedulers.py`), `shutdown_telegram_bot()` (`infrastructure/startup/shutdown.py`) |
| Écran des réglages | `ChannelSettings.tsx` et `useChannelBindings.ts` ne connaissent que `telegram` |

### La surface de la réponse, partagée avec l'accès externe

La surface sur laquelle un tour répond est une valeur de `answer_surface_ctx`
(`agents/api/run_origin.py`) : `TELEGRAM` posé par la passerelle, `EXTERNAL` par l'accès externe
(ADR-420), aucune dans le chat. `renders_markup()` en est le seul lecteur pour les cartes et les
avis. La section `AnswerSurface` du prompt de réponse (texte brut, chaque fait demandé dit dans la
phrase) n'est émise que pour un appareil de la personne : Telegram garde son rendu actuel
(spécification D4 resserrée le 11/12, sans régression sur l'existant). Les morceaux de texte d'une
réponse (`agents/display/answer_text.py`) et l'arrêt d'un tour (`agents/api/turn_stop.py`) servent
les deux canaux.

### Transport

`BaseChannelWebhookHandler` suppose un fournisseur qui envoie ses mises à jour sur une route HTTP. Un canal qui les livre par une connexion maintenue ouverte n'a pas de modèle en production : l'interrogation longue de Telegram n'existe qu'en développement, dans la boucle du worker, alors que la production tourne à plusieurs workers et fait poser le webhook par le seul leader du planificateur (ADR-304). Une telle connexion devrait, elle aussi, n'être tenue que par un processus.

### Étapes

1. Généraliser les points du tableau ci-dessus.
2. Ajouter la valeur dans `ChannelType` (`models.py`) et sa constante dans `core/constants.py`.
3. Créer le paquet du canal sous `infrastructure/channels/` : expéditeur (`BaseChannelSender`), entrée, formateur.
4. Ajouter sa branche dans `_send_to_channel()`.
5. Ajouter ses réglages dans `core/config/channels.py` et dans les gabarits d'environnement.
6. Écrire les messages du bot et les libellés des questions dans les six langues ; ouvrir l'écran des réglages au nouveau canal.

Le détail de chaque étape, les gardes à satisfaire et la validation finale sont dans la liste de contrôle.
