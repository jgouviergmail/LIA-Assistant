# Le compagnon suit le choix Live direct de LIA — plan

> Conception : [2026-12-17-companion-follows-live-choice-design.md](../specs/2026-12-17-companion-follows-live-choice-design.md).
> Exécution EN LIGNE, TDD, revue adversariale à froid à la fin de chaque lot. Contrainte du
> propriétaire : aucune régression dans LIA ; le navigateur garde ses chemins.
> Arrêts prévus : déploiement de LIA en production, flash de l'appareil, sessions facturées.

## Lots côté LIA

- [x] **L1 — Fils déclarés et porte de l'appareil.** `LiveProvider.wires` sur les cinq fournisseurs
  (six noms de fil) et garde (complets, uniques) ; `DeviceLiveStartRequest.wires` (facultatif, ordre de préférence,
  noms déclarés d'un fournisseur à jeton) et `provider` facultatif (l'un des deux exigé) ; choix
  du fil dans `start_session` (sans `wires` : la règle d'aujourd'hui) ; réponse `wire` ; `/config`
  `external_access_audio_direct_contract`. Tests : contrat, choix par fil, refus avant limite et
  avant fournisseur, compatibilité de l'ancien micrologiciel, intégration de la porte.
- [x] **L2 — Jeton neuf de l'appareil.** `POST /assistant/live/sessions/{id}/credential`
  (propriété par la clé, puis `renew_credential`). Tests unitaires et d'intégration.
- [x] **L3 — Jeton Realtime sans origine pour l'appareil.** Le fait « ouverte par une clé »
  (`external_grant_id`) lu par une seule fonction à chaque émission ; Realtime n'envoie
  `allowed_origins` qu'aux pages. Tests.
- [x] **L4 — Compteur de l'appareil côté porte.** `rates` et `session_budget_eur` dans la réponse
  d'ouverture ; facture du fournisseur dans la réponse de fin. Tests.
- [x] **L5 — Documentation et langues.** EXTERNAL_ACCESS (Audio Direct), amendement d'ADR-424 et
  ADR_INDEX, cartes (6 langues, `--restamp`), FAQ `external_access.q7` et description des
  réglages (6 langues), LIVE_MODE, CLAUDE.md puis AGENTS.md. Portes : lint, unitaires,
  intégration Live et accès externe, docs, langues.

## Lots côté compagnon

- [x] **F1 — Contrat de la porte.** `/config` lu au démarrage (version du contrat) ; demande par
  `wires` ou par fournisseur ; réponse lue (fil, configuration brute gardée, tarifs, plafond) ;
  tampon de réponse agrandi (PSRAM) ; route du jeton neuf ; facture de fin ; message « Modèle
  non pris en charge » (6 langues, glyphes) et correspondance des refus. Tests PC.
- [x] **F2 — Liaison vocale neutre.** Interface de fil ; le fil LiveKit Fish déplacé tel quel ;
  événements neutres (appel d'outil, tour, fin, activité, usage). Tests PC, non-régression.
- [x] **F3 — Socle WebSocket et son brut.** Client WebSocket (TLS, en-têtes, sous-protocoles,
  trames morcelées et longues), capture PCM après le frontal et la porte du semi-duplex, lecture
  PCM avec rééchantillonnage, niveau pour les yeux.
- [x] **F4 — Messages realtime-1-mini** (PC) et branchement.
- [x] **F5 — Messages Gemini Live** (PC), reconnexion par jeton neuf et poignée de reprise.
- [x] **F6 — Messages ElevenLabs** (PC), identifiant de conversation rendu à la fin.
- [x] **F7 — Compteur de l'appareil** (PC) : coût indicatif, plafond (`budget_reached`), affichage
  à côté du compteur de durée, facture de fin.
- [x] **F8 — Spécification du compagnon amendée, journal, mémoire, liste à indexer, revue
  à froid finale, constructions.**

## Preuves (au feu vert du propriétaire)

- Déploiement de LIA en production (avant le flash : sinon l'appareil parle l'ancien contrat).
- Flash ; mesures gratuites : poignée de main TLS et WebSocket vers les trois hôtes, mémoire,
  charge par cœur.
- Une courte session facturée par fil : agent Fish (non-régression), realtime-1-mini, Gemini
  (avec une reconnexion), agent ElevenLabs ; plafond atteint sur un modèle facturé au jeton.

## Journal

- 2026-12-17 (10 h 40) — Conception et plan écrits après l'analyse et ses corrections (fils
  déclarés, contrat publié, fait unique pour l'origine, compteur tenu par l'appareil). Constat :
  la session Fish temps réel a ajouté à 9 h 03 le refus `device_wire_unsupported` pour un appareil
  (fil propre du fournisseur seulement) ; L1 le généralise sans le doubler.
- 2026-12-17 (après-midi) — **L1 à L4 faits et vérifiés.**
  - L1 : `LiveProvider.wires` (cinq fournisseurs, six noms épinglés : contrat avec le
    micrologiciel) ; `device_wire_names`, `device_transport`, `wire_name` ; `wires` et `provider`
    facultatif sur la porte, réponse `wire`, `/config` `external_access_audio_direct_contract` (2).
    Le contrôle en ligne de 9 h 03 est remplacé par `session_start._device_audio_transport`, son
    comportement gardé sans `wires`.
  - Arbitrage : `device_wire_unsupported` n'a pas de phrase web (aucune session de navigateur ne
    porte de clé) ; la garde `test_vocabulary_crosses_the_stack` le déclare `_DEVICE_ONLY_CODES`
    et vérifie qu'il est toujours produit. Elle était rouge depuis l'ajout de 9 h 03.
  - Arbitrage : `device_wire_unsupported` ajouté au vocabulaire des métriques de la porte (il
    était compté « other »).
  - L2 : `POST /assistant/live/sessions/{id}/credential`, propriété par la clé, puis
    `renew_credential` (borné par la limite de frappe du compte, `mint_rate_limited` compté).
  - L3 : `CredentialHolder` ; `LiveSessionRecord.credential_holder` lit `external_grant_id` ;
    `LiveService._mint` l'exige sans défaut (quatre appels : ouverture, reconnexion, réveil,
    répétition) ; `mint` des fournisseurs le prend avec « page » par défaut ; Realtime n'envoie
    `allowed_origins` qu'à une page. Un en-tête Origin se forge hors navigateur : la liaison
    n'ajoutait rien contre un détenteur non navigateur ; le jeton reste à usage unique, court,
    limité à l'API temps réel.
  - L4 : `rates` et `session_budget_eur` à l'ouverture, `vendor_bill` à la fin. L'intégration
    prouve le plafond du connecteur jusqu'à l'appareil, deux jetons « device » (ouverture,
    reconnexion) et l'absence de facture inventée.
  - Preuves : unitaires live, accès externe, entraînement, sessions vocales, api, core
    (4885) ; intégration Live et porte (49 et 5) ; ruff, black, mypy strict.
- 2026-12-17 — **L5** : amendement d'ADR-424 et ligne d'ADR_INDEX ; EXTERNAL_ACCESS
  (routes, fils, compteur) ; LIVE_MODE (porte de l'appareil, jeton Realtime) ; CLAUDE.md puis
  AGENTS.md ; FAQ q7 et carte 424 en six langues, cinq traductions ré-estampillées.
  - Arbitrage : la description des réglages reste telle quelle (« tout appareil qui parle à ton
    fournisseur Live » demeure vraie).
  - Portes : `lint:docs:preview`, `lint:i18n`, cartes à jour, CLAUDE.md dans son budget et
    AGENTS.md resynchronisé. Suite unitaire complète : 79 643 réussis, 5 rouges, aucun de ces
    lots ; deux corrigés à la racine : la doublure du fournisseur Realtime nommait `routes` ses
    réponses (attribut renommé `answers`, garde des routes au vert), et le `Dockerfile` des tests
    PC du compagnon, désormais indexé, est déclaré à la veille des dépendances. Restent, d'autres
    sessions : complexité 220 > 219 (`account_export/archive_stream.py::_carry`, export RGPD) et
    décompte des métriques 713 → 715 (fil et latence Live : `task release:sync-counts`).
- 2026-12-17 — **F1 fait** (contrat de la porte, côté appareil).
  - `json_read_number` (décimal borné, numéral de 63 octets au plus, infini refusé).
  - `door_read_start` : `wire` (absent : agent Fish d'un serveur d'avant), configuration brute
    (octets de l'objet, jamais déséchappés), tarif complet ou aucun, plafond positif ;
    `door_read_credential`, facture de fin chiffre par chiffre, `door_read_contract`
    (`/config`), `door_start_body_wires` (fils distincts, 8 au plus, noms vérifiés).
  - File : le jeton neuf passe en tête, jamais après une fin demandée. Client : `/config` lu
    sans la clé avant la première ouverture, relu après un 422 ; tampon de 128 Ko ;
    `lia_client_reconnect` et `on_credential`. La liaison vocale expose ses fils
    (`voice_link_wires` : `fishaudio-agent` pour l'instant).
  - Message « Modèle non compatible » (six langues ; « Modèle non pris en charge » coupé à
    l'écran, 334 px pour 312, refusé par le garde de largeur) pour `device_wire_unsupported` et
    `mode_unsupported`.
  - Preuves : enregistreur de réponses depuis les modèles de LIA (Gemini tarifé avec plafond,
    Realtime à la minute, ElevenLabs, jeton neuf, facture, `/config`) ; 37 fichiers PC verts ;
    18 mutants sur 18 tués ; construction propre (52 % libre).
- 2026-12-17 — **F2 fait** (liaison vocale neutre). Cœur (`port/voice_link.c` : tâche, file,
  état, porte du semi-duplex, registre des fils) et fil LiveKit déplacé tel quel
  (`port/wire_fish_agent.c`) derrière `port/voice_wire.h` ; messages d'un fil étiquetés par
  leur fil (un message tardif d'une session d'avant n'est jamais lu par un autre fil). API
  neutre : `voice_join_t` (fil, jeton, configuration brute), `voice_tool_call_t`, fin sans raison
  Fish, `voice_link_conversation_id` (lu seulement si la jonction de CETTE session a été prise :
  jamais l'identifiant d'une session d'avant, donc jamais la facture d'une autre). 37 fichiers
  PC verts, construction propre ; preuve sur l'appareil au flash.
- Décisions F3 (socle WebSocket) :
  - Micro : la source audio (frontal, porte du semi-duplex) pilotée directement, sans
    `esp_capture` : LiveKit garde le puits 0 en Opus toujours actif, un second puits PCM
    relancerait l'encodeur Opus pour rien (un tiers du cœur 1). Rééchantillonnage
    `esp_ae_rate_cvt` quand le fil n'est pas à 16 kHz (Realtime : 24 kHz).
  - Voix : anneau PCM en PSRAM rempli par le gestionnaire WebSocket (jamais bloquant : pings,
    coupures et appels d'outil lus à l'heure), vidé par une tâche vers `av_render` (flux PCM
    converti au format du haut-parleur) ; vidé d'un coup à une coupure.
  - Jeton Realtime : sous-protocole « bearer, <jeton> » (la couche de transport l'envoie tel
    quel et ne contrôle pas la réponse), la seule voie mesurée au navigateur.
  - Protocoles portables (PC) : trames écrites et lues, événements par rappel sur des empans de
    la trame ; base64 portable.
- 2026-12-17 — **F3 à F6 faits** (construits, 41 fichiers PC verts ; preuve sur l'appareil au
  flash, sessions facturées à l'accord du propriétaire).
  - F3 : `base64` (RFC 4648, « \/ » et remplissage absent tolérés, 63 vérifications),
    `voice_turns` (tours d'un fil WebSocket : mots entiers ou fragments, coupe à un caractère,
    15), `ws_frames` (aides des trames, chaîne JSON dans une chaîne), interface
    `ws_protocol.h` ; `voice_player` (anneau de 1 Mo en PSRAM ; une seule tâche appelle le
    rendu, départ, vidage et arrêt lui sont demandés et acquittés ; elle n'ajoute que ce que le
    rendu peut prendre), `voice_pump` (source lue directement, convertisseur, arrêt fait par la
    pompe elle-même), `wire_ws` (prise TLS, trames réassemblées puis copiées vers la tâche de la
    liaison, générations, phases, poignée de fermeture propre avant la fin).
  - Défauts trouvés en relecture et corrigés : tampon statique de 128 Ko dans un protocole (RAM
    interne) → tampon de réponse du fil en PSRAM ; aide d'échappement double qui écrivait aussi
    les guillemets extérieurs ; course sur le rendu (ajout bloquant pendant un vidage) → tâche
    unique ; fermeture d'un convertisseur absent ; micro tombé → fin de session au lieu d'une
    session muette ; identifiant de conversation d'une session d'avant (F2).
  - F4 : Realtime (40 vérifications) : jeton en sous-protocole, `session.update` à la création,
    prête à `session.updated`, audio, transcriptions, coupure de la voix par la parole pendant
    une réponse, appel de fonction (arguments dépaquetés), sortie `{"result": …}` en chaîne,
    `response.cancel` au toucher.
  - F5 : `json_read_element` ; Gemini (45 vérifications) : jeton en requête, configuration
    d'abord (poignée de reprise substituée au `sessionResumption` de LIA), parties audio,
    transcriptions en fragments, appels avec leur nom rendu, annulations, `goAway`, reprise,
    usage par modalité comme `geminiUsageReport`. Reconnexion : `goAway` avec poignée →
    `on_reconnect` → `/credential` → `voice_link_rejoin` ; la voix en file continue ; échéance
    bornée (annonce + 15 s).
  - Arbitrage : aucune `scheduling` dans une réponse de fonction Gemini : certains modèles la
    refusent et l'appareil ne reçoit pas cette capacité ; sans elle, l'API lit une réponse
    bloquante aussitôt et une non bloquante quand la voix est inactive (coût : la réponse attend
    la fin d'une phrase en cours au lieu de l'interrompre).
  - F6 : ElevenLabs (33 vérifications) : URL signée vérifiée (wss, aucun espace ni contrôle),
    sous-protocole `convai`, initiation d'abord, débit et identifiant de conversation lus dans
    les métadonnées, coupure par identifiant d'événement, ping/pong, résultat d'outil en chaîne.
  - Fils déclarés par l'appareil : `fishaudio-agent`, `fishaudio-realtime`, `gemini-live`,
    `elevenlabs-agent-ws`.
- 2026-12-17 — **F7 fait** (compteur de l'appareil).
  - `meter` (portable, 30 vérifications) : coût au jeton comme `meterCost` (part en cache,
    jamais un chiffre partiel), à la minute ou à l'heure sur le temps éveillé, plafond ; ligne
    « 0,0450 € / 2,00 € » et facture du fournisseur (« Coût : 0,12 $ », sinon ses crédits).
  - Formes de l'argent par langue dans `texts.json` (motif, séparateur décimal) ;
    `texts_with_text`. « Abgerechnet: 99999 Credits » coupé à l'écran (353 px pour 312) :
    libellé « Coût » / « Cost » / « Kosten »…, tenue vérifiée par un garde dans les six langues.
  - Couche horloge : une note sous l'horloge, chiffres en cellules fixes, alignée à droite,
    poussée dans l'écran avec l'horloge (elle bouge avec le point : rien de fixe à l'écran) ;
    `display_out_set_clock_note`.
  - Écoute : `LISTEN_EV_BUDGET_REACHED` ferme une séance en `budget_reached` avec son message.
  - Application : tarif et plafond portés par l'ouverture, rapports d'usage reçus de la liaison
    sous un verrou court, ligne et plafond à chaque pas, facture montrée une fois après les mots
    de fin de la séance.
- 2026-12-17 — **F8 fait.** Spécification du compagnon amendée (§ 10) ; liste à indexer (34
  neufs) ; revue à froid de la partie ESP-IDF : deux défauts corrigés dans `wire_ws.c` (une trame
  qui ferme la session au milieu de sa lecture n'agit plus ensuite ; un verrou d'envoi sépare la
  pompe de la destruction du client). Mutants F3-F7 : 31 sur 31 tués après trois tests renforcés
  (barre oblique inverse suivie d'un caractère valide, virgule dans un jeton de sous-protocole,
  coupe d'une note au milieu d'un « € »). 43 fichiers PC verts ; construction `ac7fd058` (51 %
  libre) archivée ; simulateur construit.
  - Reste au propriétaire : déploiement de LIA en production (le contrat 2 n'y est pas encore),
    flash, sessions facturées par fil ; réindexer les 48 fichiers du compagnon indexés puis
    modifiés.
- 2026-12-17 — **F9 fait : seconde revue à froid, à la question du propriétaire « es-tu
  pleinement satisfait ? ».** Huit défauts réels, chacun confronté au navigateur, corrigés
  (tests d'abord) :
  1. Le jeton neuf d'une prolongation silencieuse était ignoré : Gemini aurait coupé la session à
     l'ancien plafond (1011). L'application le passe au lien, qui renouvelle la connexion aussitôt
     (le `reconnect(minted)` de la page).
  2. Seul un `goAway` reprenait : toute fermeture autre que normale reprend désormais avec un
     identifiant de reprise, 3 fois de suite au plus, compte remis à zéro à chaque connexion
     prête (`closeDecision`, `LIVE_RECONNECT_ATTEMPTS`). Règle pure `ws_close.h`, 24
     vérifications.
  3. L'horloge du compteur repartait de zéro à chaque reprise (sous-comptage d'un modèle à la
     minute, plafond compris) : l'instant « en direct » appartient à l'écoute (`live_since_ms`,
     une fois, comme `liveSince`) ; l'état en double de l'application est retiré.
  4. Une reprise ratée se disait « error » : désormais `resumption_failed`, que la carte dit
     « impossible à reprendre après une coupure ».
  5. `/credential` refusé `session_not_found` (session reprise ailleurs) : la session se ferme
     comme reprise ailleurs, sans attendre l'échéance.
  6. LIA refusait (422) un nom de fil inconnu : un firmware en avance sur son serveur ne pouvait
     plus rien ouvrir. Le nom est écarté, jamais refusé (négociation de capacités) ; une liste où
     rien n'est servi reçoit `device_wire_unsupported`. ADR-424 et EXTERNAL_ACCESS amendés.
  7. Champ mort `ws_protocol_t.wire` (seconde copie des noms) supprimé ; noms dans
     `voice_link/wire_names.h`, tenus par un garde à la liste que LIA écrit
     (`device_wires.json`, `test_wire_names.c`).
  8. Le mandat de la personne survivait à la session : réponse brute du client (128 Ko), `setup`
     de la jonction libéré sans effacement, tampons statiques du fil. Tout est effacé après usage.
  - Ruling : un jeton reçu avec une prolongation renouvelle la connexion même sans identifiant
    de reprise (nouvelle conversation plutôt que coupure, comme la page) ; en pratique un
    identifiant existe toujours à ce stade.
  - Preuves : mutants 12 sur 12 (firmware) et 4 sur 4 (LIA : filtre, doublons, liste vide lue
    comme un firmware d'avant) tués ; 45 fichiers PC verts ; LIA 928 unitaires et 74
    d'intégration verts ; construction `5930172d` (51 % libre) archivée ; simulateur construit.
- 2026-12-17 soir — **F10 fait : plantage des voix à 24 kHz, prouvé et corrigé sur l'appareil.**
  - Constat (`5930172d` flashé ; la production parlait déjà le contrat 2) : realtime-1-mini,
    gemini-live-1 et gemini-4-live plantent en cours de réponse (crépitements avant) ; agents
    Fish et ElevenLabs (voix à 44,1 kHz), Gemini 3.8 tiennent. Quatre plantages, tous une
    corruption du tas PSRAM par des échantillons écrits juste après un tampon, détectée dans les
    petites allocations d'`esp_vfs_select`.
  - Écartés sur preuve : piles (cadres de la bibliothèque ≤ 128 octets, mesurés dans l'ELF),
    source du micro, copies de trames, `pool_free`, état global de la bibliothèque, pointeur de
    la file de rendu, concurrence envoi/réception (ElevenLabs et Gemini 3.8 tiennent avec).
  - Cause prouvée par un test au démarrage (firmware de diagnostic `d502bd4e`, puis
    `f80de5c0`) : `esp_ae_rate_cvt` (esp_audio_effects 1.1.0), à qui l'on donne exactement la
    place qu'il annonce, écrit au-delà quand les tailles d'entrée varient : 24 → 16 kHz, 502
    appels sur 2 000 (jusqu'à +1 827 échantillons) ; 16 → 24 kHz, 548 sur 2 000 (+4 267) ; à
    taille constante, jamais (24 → 16 par 480, 44,1 → 16 par 882, 16 → 24 par 640). `av_render`
    lui donnait les morceaux tels qu'arrivés, dans un tampon de la taille annoncée.
  - Correction : le lecteur convertit lui-même la voix vers 16 kHz par blocs fixes de 20 ms,
    avec la place annoncée (448 pour 320 produits à 24 kHz : un premier essai la sous-estimait,
    voix refusée, « connexion perdue ») ; le rendu reçoit du 16 kHz, chemin de LiveKit. La pompe
    du micro n'offre aussi que la place annoncée pour son bloc constant.
  - Parasites restants sur Realtime (voix produite au fil de l'eau) : lecture par plages comme le
    lecteur du navigateur (avance de 120 ms, fondus de 2 ms, bloc partiel complété de silence
    seulement quand l'avance, mesurée par le temps, tombe sous un bloc). Compteurs en fin de voix.
  - Validé par le propriétaire sur `3638740c` (« parfait ») : tous les fils répondent ;
    realtime-1-mini sans parasite ; une plage par réponse, 0 morceau perdu.
  - Après chaque plantage, l'appareil a fermé seul la session restée ouverte, environ 14 s
    après son redémarrage (« end: done, status 200 »).
