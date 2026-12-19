# Réunions — enregistrement et comptes rendus structurés (ADR-258, bibliothèque de modèles ADR-259)

La liste propose une recherche dans le compte rendu courant complet : titre,
participants et sections structurées. Le serveur filtre avant pagination et
calcule le total sur ce même ensemble, sans appel LLM. Les anciennes versions,
transcriptions et métadonnées techniques ne sont pas interrogées. La recherche
ignore casse, accents et variantes d'apostrophes/espaces ; les jokers saisis sont
littéraux. La requête, la page et l'origine de navigation suivent l'URL et le
retour depuis un détail. Voir [la normalisation](../../apps/api/src/domains/meetings/search.py)
et [les tests PostgreSQL](../../apps/api/tests/integration/domains/meetings/test_minutes_search.py).

La liste utilise l’en-tête commun avec icône et la recherche automatique. Elle
n’affiche ni retour vers la page précédente, ni compteur global, ni sélection de
réunions. Chaque ligne porte une corbeille : le clic supprime cette seule réunion,
sans dialogue intermédiaire, par le contrat existant `POST /meetings/bulk-delete`
avec un seul identifiant. Les captures et traitements en cours restent protégés.
Un refus conserve la ligne ; un succès restaure le focus sur le titre si le bouton
supprimé le détenait encore. Les réponses tardives d’un autre compte sont ignorées.

> Décision : [ADR-258](../architecture/ADR-258-Meeting-Recording-And-Structured-Minutes.md).
> Spécification et mesures : `docs/superpowers/specs/2026-09-02-meeting-recording-and-minutes-design.md`.

Le choix automatique du modèle peut utiliser [JEV, activable par usage dans
l'administration](JEV_INTEGRATION.md), avec repli sur le sélecteur existant.

Depuis le bouton « + » du composeur (celui qui ajoutait déjà un fichier), l'utilisateur
enregistre une réunion (téléphone ou ordinateur comme micro). À l'arrêt, le serveur transcrit l'ensemble, rédige un
compte rendu selon **la structure de l'utilisateur** (modèle par utilisateur),
l'indexe dans l'espace de connaissances « Réunions », le notifie dans le chat,
l'envoie par e-mail si demandé et le propose en PDF.

Le compte rendu revient dans la discussion où l'enregistrement ou l'import a
commencé. La requête transporte `conversation_id` ; `annex_origin_columns`
garde la révision seulement si elle désigne une annexe vivante du compte, sinon
aucune origine. La notification transmet `meeting.origin` à la porte de
publication : cette génération tant qu'elle existe, sinon Principale
([ADR-378](../architecture/ADR-378-Permanent-Main-And-Isolated-Discussion-Runtimes.md)).
Un événement proposé comme contexte provient de tous les agendas possédés, lus
par `read_owned_events` ; le calendrier par défaut reste celui des créations.

## Domaine backend — `apps/api/src/domains/meetings/`

| Module | Rôle |
|---|---|
| `models.py` | `meetings` (la ligne EST le job durable, ADR-129), `meeting_templates`, `meeting_preferences` |
| `repository.py` | chaque transition = un `UPDATE … WHERE status = …` atomique ; bail, heartbeat, tentatives |
| `router.py` | routes du domaine ; `GET /meetings?calendar_event_id=…` : les comptes rendus d'un événement, ce que lit « Voir le compte rendu » depuis les Outils (ADR-372) |
| `service.py` | démarrage (moteur résolu, bornes publiées), segments, arrêt (lacunes → 409 `segments_missing`), édition, livraison |
| `audio_store.py` | un fichier par séquence (4 workers), assemblage puis normalisation Opus par ffmpeg sous le plafond distant |
| `engine.py` | `resolve_engine` : slot admin → ordre de repli → moteur local ; rien ne touche le réseau |
| `transcription.py` | fichier entier chez ElevenLabs/OpenAI, blocs WAV de 600 s au serveur Ollama de l'instance (ADR-267), ou blocs PCM de 600 s dans le Whisper local sans plafond ; un modèle sans tarif administré stocke un coût `null`, jamais `0.0` |
| `synthesis.py` | un appel structuré sur le slot `meeting_synthesis`, condensation par parties si la fenêtre déborde, `repair_report` ; les sections `transcript` sont réécrites AVANT par `transcript_rewrite.py` |
| `template_ref.py` | `TemplateRef` : `builtin:<clé>` ou `user:<uuid>` — l'identité d'un modèle partout (réunion, préférence, requêtes), jamais une ligne |
| `template_catalogue/` | les 30 modèles intégrés en sept catégories, assertions de complétude au démarrage (ADR-085) ; leurs noms, descriptions et titres de sections ×6 langues dans `core/i18n_meeting_templates.py` |
| `template_service.py` | bibliothèque (intégrés + lignes de l'utilisateur), résolution d'un ref, création (ou duplication d'un intégré), modification, suppression ; plafond `meetings_max_user_templates` publié |
| `template_bulk.py` | lots de modèles : `POST /meetings/templates/bulk-duplicate` (ajouter des intégrés à « Mes modèles », nom numéroté « (2) » si déjà possédé) et `bulk-delete` (chaque ref fait ou ignoré avec un code ; `preference_reset` dit si le format par défaut est revenu à l'automatique) |
| `template_resolution.py` | UNE précédence : ref de la réunion → défaut de la préférence → choix du modèle parmi les candidats auto-sélectionnables sur un extrait de transcription (seuil de confiance) → intégré par défaut ; chaque issue comptée (`meeting_template_selection_total`) |
| `transcript_rewrite.py` | la section `transcript` réécrite par parties sous le budget de sortie effectif du slot ; un index manquant scinde la partie, une réponse trop courte est retentée une fois |
| `regeneration.py` | régénération durable (bail, étape) sur le ref DE LA RÉUNION ; `clear_stale_regenerations` libère un bail expiré |
| `reformat.py` | `POST /meetings/{id}/reformat` : `replace` (réécrit en place) ou `new` (nouvelle ligne pointant la source, indexée comme son propre document) |
| `bulk.py` | `POST /meetings/bulk-delete` : chaque id supprimé ou ignoré avec un code (`meeting_in_progress`, `meeting_not_found`, `delete_failed`) |
| `render.py` | UN sérialiseur : Markdown (espace RAG), contenu sectionné (PDF via ADR-226), HTML (e-mail) |
| `indexing.py` | espace trouvé par RÔLE (`rag_spaces.kind='meetings'`), un document RAG par réunion ; le remplacement est préparé à côté de la version servie, puis publié avec ses passages dans une transaction ; la suppression enregistre le retrait durable du fichier avec celle des lignes |
| `index_publication.py`, `index_repository.py`, `index_recovery.py` | le rendu actuel, son en-tête et sa langue sont revalidés dans la transaction de publication ; le verdict `indexed` y est enregistré aussi. Une modification pendant l'indexation refuse l'ancien candidat ; le reaper reprend la version en attente quand aucun traitement ne la détient |
| `processing.py` | le job : claim → normalisation → transcription → enrichissement → synthèse → `ready` → index/notification/e-mail/purge (ces effets sont gardés : un échec après `ready` est journalisé, jamais requalifié en échec de la réunion) |
| `enrichment.py` | événement d'agenda chevauchant (indice, jamais un fait) et libellé du lieu, en mode meilleur effort |
| `delivery.py` | PDF, et e-mail envoyé par la plateforme (`APPLICATION_SMTP_FROM`, `EmailService` hors boucle d'événements) à l'adresse du compte — sujet « Compte rendu de réunion · Titre » |
| `reapers.py` | enregistrements muets → `interrupted`, baux expirés → `stopped` (ou `failed` + `worker_lost` quand le budget est épuisé), orphelins relancés, audio des réunions `ready` purgé après rétention |

Réglages : `apps/api/src/core/config/meetings.py` (`MEETINGS_*`, voir `.env.example` §87).
Prompts : `prompts/v1/meeting_synthesis_prompt.txt`, `prompts/v1/meeting_condense_prompt.txt`.
Capacité plateforme : `PlatformCapability.MEETINGS` (routes fermées par l'interrupteur admin).
Métriques : `infrastructure/observability/metrics_meetings.py`, tableau Grafana `27-meetings.json`.

### Cycle de vie

```mermaid
stateDiagram-v2
    [*] --> recording : POST /meetings
    [*] --> uploading : POST /meetings/imports
    uploading --> stopped : POST …/import/complete (aucune tranche manquante)
    uploading --> failed : aucune tranche depuis MEETINGS_IMPORT_STALE_MINUTES (import_incomplete)
    recording --> interrupted : aucun segment depuis MEETINGS_RECORDING_STALE_MINUTES
    interrupted --> recording : un segment arrive
    recording --> stopped : POST /stop
    interrupted --> stopped : POST /stop (lacunes déclarées)
    stopped --> processing : claim (bail + heartbeat)
    processing --> ready : complete
    processing --> stopped : échec transitoire (budget de tentatives)
    processing --> stopped : bail expiré, budget restant (reaper)
    processing --> failed : échec permanent
    processing --> failed : bail expiré, budget épuisé (reaper, worker_lost)
    failed --> stopped : POST /retry (audio encore présent)
```

**Le job reprend là où il en était** (amendement du 2026-09-05). Chaque étape acquise est
écrite sur la ligne réclamée, dans la même instruction conditionnelle que le battement de
bail (`MeetingRepository.heartbeat(values=…)`) : l'audio normalisé (`audio_path`, durée,
lacunes) après ffmpeg, la transcription chiffrée et ses champs `stt_*` après le moteur. Un
claim relit ces points de contrôle avant de dépenser à nouveau : le fichier Opus est réutilisé
tant qu'il existe, la transcription tant que l'utilisateur ne l'a pas supprimée, et une
réunion sans audio nulle part est classée `audio_unavailable` (permanent) plutôt que de
brûler son budget sur ffmpeg. Une synthèse qui échoue ne repaie donc jamais le moteur.

**Personne n'est bloqué.** Une ligne `processing` dont le bail est absent ou expiré n'est le
travail de personne : le reaper la remet en file (`stopped`) s'il reste des tentatives, ou la
classe `failed` avec `worker_lost` sinon — et son propriétaire peut la supprimer entre-temps
(`delete_unless_leased`, l'horloge de la base décide). Le détail publie `attempts`,
`max_attempts` (borne énoncée parce qu'appliquée, ADR-184) et `worker_stale`. La rétention
ne purge que l'audio des réunions `ready` : l'audio d'une réunion `failed` est ce dont un
retry a besoin, il reste jusqu'à la suppression de la réunion.

**Toute transition est typée et prouvée en base.** Un membre d'enum nu comme résultat d'un
`case()` est lié en `NullType` : la VALEUR part en base où la colonne stocke le NOM, le
`RETURNING` ne relit rien, la transaction est annulée et la réunion reste `processing` à vie
(mesuré en production le 2026-09-05, re-drive toutes les 15 minutes). Les littéraux portent
le type de la colonne (`_status_literal`), une garde AST refuse tout `case()` nu dans `src/`
(`tests/unit/test_no_bare_enum_in_sql_case_guard.py`), et chaque transition du repository
s'exécute sur PostgreSQL réel (`tests/integration/domains/meetings/test_repository_jobs.py`).

### Importer un fichier (2026-10-24)

Un fichier WAV, MP3 ou M4A — le mémo vocal d'un téléphone, le fichier d'un enregistreur —
devient une réunion par une seconde porte vers `stopped` ; rien n'a changé en aval.

- **Ouverture** (`POST /meetings/imports`) : les refus de l'enregistrement
  (`MeetingService.admit` : plafonds d'usage, limite de démarrages, moteur disponible), puis la
  ligne `uploading` au format `import_wav|import_mp3|import_m4a`, datée par la personne (par
  défaut la date du fichier moins sa durée, jamais dans le futur). Un seul import en cours par
  compte, tenu par un index unique partiel sur le NOM du membre (`status = 'UPLOADING'`).
- **Bornes publiées avant le premier octet** (`GET /meetings/imports/limits`) : taille du
  fichier (`MEETINGS_IMPORT_MAX_MB`), taille d'une tranche (`MEETINGS_IMPORT_CHUNK_MAX_MB`, sous
  `MAX_REQUEST_BODY_BYTES`, vérifié au démarrage) et durée maximale.
- **Tranches** (`PUT /{id}/import/{seq}`, corps brut, idempotent) sur le chemin durable des
  segments ; la tranche 0 doit COMMENCER comme son format (`RIFF…WAVE`, `ID3` ou synchronisation
  MPEG, `ftyp` en position 4), sinon 415 `import_format_mismatch`. L'achèvement
  (`POST /{id}/import/complete`) refuse tout trou (409 `segments_missing`) et lance le traitement.
- **ffmpeg ne devine jamais** : démultiplexeur imposé (`-f wav|mp3|mov`), protocole fichier
  seul (`-protocol_whitelist file`), aucune référence externe pour un QuickTime
  (`-enable_drefs 0`). Une playlist déguisée en `.m4a` ou un script `concat` déguisé en `.mp3`
  sont illisibles par le démultiplexeur imposé : refusés, rien n'est récupéré.
- **Jugé avant toute dépense** : l'étape de normalisation (`audio_stage.py`) mesure le fichier
  avec `ffprobe` ; au-delà du plafond de durée, échec permanent `import_too_long` ; illisible,
  `audio_unreadable` — et ce qui a été envoyé est supprimé aussitôt, aucune relance ne pouvant
  le sauver (un enregistrement échoué, lui, garde son audio pour la relance). Sinon transcodage en Opus/WebM mono, et la réunion finit là où finit son
  audio (`stopped_at = started_at + durée`, écrit avec le point de contrôle).
- **Un demi-fichier n'est pas une réunion** : sans tranche depuis
  `MEETINGS_IMPORT_STALE_MINUTES`, le faucheur classe l'import `failed` (`import_incomplete`) et
  supprime ses tranches ; le supprimer pendant l'envoi l'annule ; la suppression groupée le laisse
  à sa boîte de dialogue. `meeting_imports_total{format,outcome}` (tableau 27).
- **Côté web** : `MeetingImportDialog` (page des réunions, et « + » du composeur), contrôles
  locaux des mêmes bornes, durée lue par un élément `<audio>` quand c'est possible, découpe par
  `Blob.slice()` sur le `SegmentUploader` de l'enregistreur, puis ouverture de la page de la
  réunion ; la mention « Importé » la distingue d'un enregistrement.

### Chaîne de moteurs

1. le fournisseur du slot admin `voice_transcription` s'il a une clé ;
2. l'ordre de repli `STT_PROVIDER_FALLBACK_ORDER` (ElevenLabs Scribe, OpenAI `gpt-transcribe`,
   puis Fish Audio — toujours `transcribe-1-pro` pour une réunion, le seul modèle qui marque les
   interlocuteurs et prend un long enregistrement, ADR-345), chacun derrière son interrupteur
   (`core/remote_stt.remote_stt_enabled`). OpenAI arrête le 2027-02-26 ses quatre anciens modèles
   de transcription, dont `gpt-4o-transcribe-diarize`, seul à séparer les interlocuteurs, et nomme
   `gpt-transcribe` leur remplaçant (lu le 2026-12-17 ; la production avait retiré les deux lignes 4o
   le 2026-12-11) : une réunion transcrite par OpenAI ne sépare plus les interlocuteurs, et le moteur
   l'annonce avant l'enregistrement (`meetings/engine._names_speakers`, le même prédicat que la
   requête, `voice/stt/openai_stt.labels_speakers`). Un créneau réglé sur le modèle `-diarize` les
   sépare encore, jusqu'à son arrêt ;
3. le Whisper local si `VOICE_STT_ENABLED` — sans plafond de durée, fenêtres VAD Silero ≤ 20 s
   (`voice/stt/long_audio.py`), sans séparation des interlocuteurs.

Le serveur Ollama de l'instance (ADR-267, amendement 2026-12-04) ne transcrit une réunion que si le
slot le NOMME : il n'est jamais un repli (`STT_PROVIDER_FALLBACK_ORDER` ne le contient pas — une
adresse configurée pour le chat ne dit pas qu'un de ses modèles écoute). Il ne facture rien
(`remote_stt_cost` répond zéro sans interroger la table des tarifs), ne sépare pas les
interlocuteurs, et reçoit l'enregistrement par blocs (`OLLAMA_STT_BLOCK_SECONDS`), chacun dans le
délai `MEETINGS_STT_TIMEOUT_SECONDS`.

La préférence utilisateur `remote` refuse le repli local ; `local` n'appelle jamais un
fournisseur. **La chaîne est reparcourue au traitement** (`transcribe_with_fallback`) : un
code permanent d'UN fournisseur (`PERMANENT_STT_CODES` : clé refusée ou absente, compte sans
crédit, fichier trop gros ou trop long)
passe au moteur suivant dans la préférence de l'utilisateur ; seuls `no_speech` et les
pannes transitoires (budget de tentatives du job) arrêtent le parcours. Mesuré le
2026-09-03 : l'instance dev stocke un ID de clé ElevenLabs, chaque réunion aurait échoué
alors qu'une clé OpenAI était disponible. Un fournisseur qui borne la DURÉE d'une requête
la déclare (`core/remote_stt.REMOTE_STT_MAX_AUDIO_SECONDS` — Fish Audio : 60 minutes) : un
enregistrement plus long y échoue en `provider_file_too_large` AVANT l'envoi, puisque le
fournisseur ne le refuserait qu'après le téléversement entier.

## Frontend — `apps/web/src/`

| Élément | Fichier |
|---|---|
| Machine à états du recorder (testée sous fakes) | `lib/meetings/recorder-controller.ts` |
| Sources audio (Opus `MediaRecorder` / PCM worklet partagé) | `lib/meetings/audio-source.ts`, `lib/audio/pcm-worklet.ts` |
| Choix du format (PCM imposé sur Apple) | `lib/meetings/audio-format.ts` |
| File d'envoi ordonnée, reprise, hors-ligne | `lib/meetings/segment-uploader.ts` |
| Garde du silence, verrou d'écran | `lib/meetings/silence-watchdog.ts`, `lib/wake-lock.ts` |
| Store (persisté pour Reprendre / Finaliser / Abandonner) | `stores/meetingRecorderStore.ts` |
| Fournisseur (enveloppe toute la mise en page, sous la même forme que les réunions soient offertes ou non : la configuration qui arrive après le premier rendu ne remonte jamais la page) + bannière collante en tête de `<main>`, qui publie sa hauteur mesurée (`--meeting-banner-h`) pour que la coque du chat la soustraie | `components/meetings/MeetingRecorderProvider.tsx` (`MeetingRecorderBannerSlot`), `MeetingRecordingBanner.tsx` |
| Démarrer / arrêter : bascule dans l'en-tête sur ordinateur (`aria-pressed`, disque qui pulse), entrée dynamique du menu du logo sur téléphone dont le déclencheur pulse en rouge pendant la capture ; le « + » du composeur est redevenu un sélecteur de fichiers | `components/meetings/MeetingRecorderControl.tsx`, `components/dashboard/MobileNavMenu.tsx` (`action`, `live`) |
| Format choisi pendant l'enregistrement (enregistré sur la réunion, mémorisé dans le store) | `MeetingRecordingBanner.tsx` (`FormatSelect`), `components/meetings/TemplateSelect.tsx` |
| Destination « Réunions » de l'en-tête (après les SMS, avant le tableau de travail ; seulement là où l'instance offre les réunions MAINTENANT, interrupteur de l'opérateur compris) | `lib/dashboard-nav.ts`, `components/dashboard/offered-destinations.ts` (`meetingsAvailable`), `app/[lng]/dashboard/layout.tsx`, `components/dashboard/MobileNavMenu.tsx` |
| Disponibilité : UNE porte pour la destination, l'enregistreur, le « + » du composeur (enregistrer, importer) et la section de réglages — l'interrupteur de l'opérateur, puis le plafond du déploiement ; coupé, rien n'est monté ni effacé | `lib/meetings/availability.ts` (`meetingsAvailable`), garde `lib/__tests__/capability-flags.guard.test.ts` |
| Pages : liste (suppression unitaire, recherche, Enregistrer / Importer), détail (format, changement de format, comptes rendus dérivés), bibliothèque de modèles | `app/[lng]/dashboard/meetings/`, `[id]/`, `templates/` |
| Bibliothèque : « Mes modèles » puis « Modèles intégrés », catégories repliées par défaut avec leur icône, sélection et barre par section (ajouter à mes modèles / supprimer en lot), aperçu, formulaire (création, édition — jamais à la duplication) | `components/meetings/MeetingTemplateLibrary.tsx`, `templateCategoryIcons.tsx`, `MeetingTemplatePreview.tsx`, `MeetingTemplateForm.tsx`, `MeetingTemplateEditor.tsx`, `ui/selection-bar.tsx` |
| Détail : « Changer le format… » (remplacer / nouveau compte rendu), panneau d'attente d'une ligne sans compte rendu, fait « Format » et liens de filiation | `components/meetings/ReformatDialog.tsx`, `MeetingPendingPanel.tsx`, `MeetingDetailLinks.tsx` |
| Section de réglages (préférences dont le format par défaut, lien vers la bibliothèque, réunions récentes) | `components/settings/MeetingsSettings.tsx` (jeton `meetings`) |
| Carte du chat « compte rendu prêt » | `components/meetings/MeetingMinutesCard.tsx` (`proactive_meeting`) |
| Retour contextuel : la porte utilisée voyage en jeton dans l'URL (`?from=`) | `lib/back-origin.ts`, `hooks/useBackOrigin.ts`, `components/ui/back-link.tsx` |

**Le contexte de navigation des réunions** (2026-09-10, ajusté le 2026-11-09). Six portes y mènent —
l'en-tête, le menu du logo, une carte de compte rendu dans le chat, un toast du
recorder, la section de réglages, la commande `/meetings` — et elle n'avait
aucun retour ; le détail et la bibliothèque revenaient toujours à la liste,
quelle que soit la porte. La liste transmet encore l’origine à ses détails mais
n’affiche plus de bouton de retour. Trois décisions, dont la deuxième est une décision de
sécurité :

- **L'historique du navigateur n'est pas la réponse.** Il meurt au
  rechargement, il est vide quand la page vient d'une notification, et après la
  suppression d'une réunion il pointe vers une page qui n'existe plus.
- **L'origine voyage en JETON, jamais en URL.** Un `?back=<url>` est une
  redirection ouverte dès que quelqu'un en tape une ; un jeton est cherché dans
  une table fermée et tout ce qui n'y figure pas retombe sur le chat — la valeur
  par défaut arbitrée par le propriétaire.
- **Le vocabulaire est la table des destinations du tableau de bord.** Ce n'est
  pas une seconde liste à tenir, un jeton qui ne nomme pas un écran réel ne peut
  pas exister, et le mot qu'affiche le bouton de retour est celui que l'en-tête
  affiche pour cet écran.

Une destination déclare `carriesOrigin` pour être estampillée : une origine que
personne ne lit serait un paramètre de requête sur toutes les URL de
l'application. La liste la transmet aux écrans qui dessinent encore ce retour.

Le PWA : le verrou d'écran est demandé pendant la capture et la bannière rappelle de garder
LIA au premier plan — un téléphone en arrière-plan coupe le micro sur les deux plateformes
(mesuré, voir les guides mobiles). Une perte de connectivité met les segments en attente sans
jamais les perdre tant que la page vit ; un rechargement revient en `interrupted`.

Trois règles du recorder qui ne sont pas des détails :

- **Le plafond côté serveur est un arrêt, pas une panne.** Un onglet ralenti qui rate le plafond
  client reçoit 413 `duration_cap_reached` sur le segment de trop ; la file d'envoi se déclare
  « réglée » à la séquence refusée et l'arrêt déclare exactement ce que le serveur détient — aucune
  lacune inventée.
- **Une réunion adoptée depuis un autre appareil ne reprend que dans le même conteneur** : les
  segments d'une réunion sont homogènes (un seul remux ffmpeg) ; PCM reprend partout, un Opus
  démarré ailleurs reprend seulement si ce navigateur choisit le même conteneur, sinon
  `format_unavailable` et il reste Finaliser / Abandonner.
- **Le contexte React ne publie que l'état grossier** (`MeetingRecorderContextValue`) : le niveau
  du vumètre et les compteurs changent plusieurs fois par seconde et n'appartiennent qu'à la
  bannière ; le composeur ne se re-rend pas à cette cadence pendant deux heures de réunion (testé).

## Modèles de compte rendu (ADR-259)

- **Un modèle a une identité** (`TemplateRef`), une catégorie et une origine : les 30 intégrés
  vivent dans le code (`template_catalogue/`) et leurs mots dans une donnée i18n ; les modèles de
  l'utilisateur sont des lignes `meeting_templates` (plafond publié). Un intégré se prévisualise et se
  duplique ; une ligne se modifie et se supprime (la préférence qui la désignait revient à l'automatique
  dans la même transaction).
- **Le format est choisi une fois, à un seul endroit** (`decide_template`) et la réunion dit lequel :
  `template_ref`, `template_name`, `template_selection` (`auto` / `user` / `preference`) et la raison
  du modèle quand il a choisi. Les modèles de transcription ne sont **jamais** choisis automatiquement.
- **Changer le format** réécrit depuis la transcription conservée : en place (régénération durable) ou
  en **nouveau compte rendu** (`source_meeting_id`, document RAG propre). On ne parle jamais de copie :
  la transcription est la même, le compte rendu non.
- **La section `transcript`** est réécrite par parties sous le budget de sortie effectif du slot
  `meeting_synthesis` (lu en base, jamais supposé) ; le dialogue prévient qu'elle est longue et facturée
  comme une réunion entière.

## Ce que la réunion coûte, et où ça se voit

Deux unités payantes : l'audio chez le moteur de transcription et les tokens du modèle de
synthèse (passes de condensation et régénérations comprises). Les deux rejoignent la
comptabilité de la plateforme comme tout autre échange — l'audio par les statistiques STT
distantes, les tokens par `track_proactive_tokens` sous un `run_id` que le message archivé
porte (la jointure avec `token_usage_logs` fonctionne comme pour toute notification
proactive). La ligne `meetings` garde la dépense propre au compte rendu (`synthesis_model`,
`synthesis_tokens_*`, `synthesis_cost_eur`, cumulés à chaque régénération) ; la page
et la liste affichent le total exact (la décomposition a quitté la page à la demande du
propriétaire, 2026-11-25), la carte du chat les deux
unités et leur somme quand l'utilisateur affiche les coûts. Un modèle sans tarif administré
donne `null`, jamais zéro (ADR-185 : un montant est exact ou absent). Les tarifs des deux moteurs STT
OpenAI sont livrés par la migration `seed_meetings_stt_pricing` (la production ne rejoue pas le lot de
seeds) : catalogue inséré seulement si inconnu, tarif seulement si aucun n'est actif — jamais par-dessus
un prix administré ; `test_meetings_stt_pricing_migration_guard.py` tient migration et seed égaux.

## Ce que le compte rendu affirme

- **Les bornes sont publiées** avec la réponse de démarrage (`limits`) : cadence des
  segments, taille maximale, durée maximale, délai du rappel de silence.
- **Les comptes sont exacts** (ADR-185) : total de la liste, participants, actions.
- **Une lacune est dite**, jamais comblée : `audio_gaps` porte le nombre de segments
  manquants et le prompt interdit d'inventer entre deux morceaux.
- **Les interlocuteurs sont `S1…Sn`**, stables d'un fournisseur à l'autre ; un nom n'apparaît
  que si la transcription l'établit, et l'utilisateur peut les nommer en éditant.
