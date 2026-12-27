"""Wizard terminal messages (en/fr).

Every id carries BOTH wizard languages with identical placeholders — pinned
by ``tests/test_i18n.py``. Application (6-language) i18n is a backend/web
concern; this table only speaks to the installing operator.
"""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    "question.maps_browser_key": {
        "en": "Optional interactive Google Maps: browser key restricted to your sites and Maps APIs (hidden; leave BOTH Maps answers empty to skip; users activate paid maps by click)",
        "fr": "Google Maps interactif facultatif : clé navigateur restreinte à vos sites et API Maps (masquée ; laissez les DEUX réponses Maps vides pour passer ; les utilisateurs activent les cartes payantes au clic)",
    },
    "question.maps_map_id": {
        "en": "Google Cloud map ID matching that browser key (hidden; required only with the Maps key; no DEMO_MAP_ID in production)",
        "fr": "Cloud map ID Google correspondant à cette clé navigateur (masqué ; requis seulement avec la clé Maps ; pas de DEMO_MAP_ID en production)",
    },
    "question.turnstile_site_key": {
        "en": "Optional anti-robot check on sign-up, sign-in and password reset: Cloudflare Turnstile site key of a widget created for your sites (hidden; leave BOTH Turnstile answers empty to skip; never a Cloudflare testing key)",
        "fr": "Vérification anti-robot facultative à l'inscription, à la connexion et à la réinitialisation : clé de site Cloudflare Turnstile d'un widget créé pour vos sites (masquée ; laissez les DEUX réponses Turnstile vides pour passer ; jamais une clé de test Cloudflare)",
    },
    "question.turnstile_secret_key": {
        "en": "Cloudflare Turnstile secret key of that widget (hidden; required only with the site key; stays in the private .env)",
        "fr": "Clé secrète Cloudflare Turnstile de ce widget (masquée ; requise seulement avec la clé de site ; reste dans le .env privé)",
    },
    "question.wizard_language": {
        "en": "Installer language (en/fr)",
        "fr": "Langue de l'installateur (en/fr)",
    },
    "question.exposure": {
        "en": "How will LIA be reached? lan = plain LAN ports, proxy = behind your own reverse proxy, caddy = managed HTTPS with Caddy",
        "fr": "Comment LIA sera-t-il accessible ? lan = ports LAN simples, proxy = derrière votre propre reverse proxy, caddy = HTTPS géré par Caddy",
    },
    "question.server_host": {
        "en": "Server hostname or IP the browsers will use (e.g. 192.168.1.50)",
        "fr": "Nom d'hôte ou IP du serveur vu par les navigateurs (ex. 192.168.1.50)",
    },
    "question.web_domain": {
        "en": "Public web domain (e.g. lia.example.org)",
        "fr": "Domaine web public (ex. lia.example.org)",
    },
    "question.api_domain": {
        "en": "Public API domain, not the web domain (e.g. api.example.org)",
        "fr": "Domaine API public, autre que le domaine web (ex. api.example.org)",
    },
    "question.caddy_email": {
        "en": "Email for Let's Encrypt/ACME notifications",
        "fr": "Email pour les notifications Let's Encrypt/ACME",
    },
    "question.admin_email": {
        "en": "Administrator email address",
        "fr": "Adresse email de l'administrateur",
    },
    "question.admin_name": {
        "en": "Administrator display name",
        "fr": "Nom affiché de l'administrateur",
    },
    "question.default_language": {
        "en": "Default application language",
        "fr": "Langue par défaut de l'application",
    },
    "question.observability": {
        "en": "Enable the observability stack (Prometheus/Grafana)? yes/no",
        "fr": "Activer la pile d'observabilité (Prometheus/Grafana) ? yes/no",
    },
    "question.self_diagnostics": {
        "en": "Enable LIA's self-diagnostics? The assistant checks its own health, keeps an incident history and, with the observability profile, turns alerts into in-app incidents (yes/no)",
        "fr": "Activer l'auto-diagnostic de LIA ? L'assistante surveille sa propre santé, tient un historique d'incidents et, avec le profil observabilité, transforme les alertes en incidents dans l'application (yes/no)",
    },
    "question.skill_sandbox": {
        "en": "Enable the script sandbox (mounts the Docker socket; also starts the egress proxy through which a script the assistant writes may reach the web with the person's own connector keys — switchable off in the admin panel)? yes/no",
        "fr": "Activer le bac à sable des scripts (monte la socket Docker ; démarre aussi le proxy de sortie par lequel un script écrit par l'assistante peut atteindre le web avec les clés des connecteurs de la personne — désactivable dans le panneau d'administration) ? yes/no",
    },
    "question.live_mode": {
        "en": "Enable the Live voice mode? Each person talks with LIA in real time on a live model they connect with their OWN Gemini, OpenAI or ElevenLabs key; the instance pays only what LIA itself spends inside a session (yes/no)",
        "fr": "Activer le mode Live vocal ? Chaque personne parle avec LIA en temps réel sur un modèle live qu'elle connecte avec SA PROPRE clé Gemini, OpenAI ou ElevenLabs ; l'instance ne paie que ce que LIA elle-même dépense dans une session (yes/no)",
    },
    "question.personal_radio": {
        "en": "Enable the personal radio? Programmes are produced on demand while someone listens, using the instance's configured writing and voice providers; their cost is charged to the listener (yes/no)",
        "fr": "Activer la radio personnelle ? Les émissions sont produites à la demande pendant l'écoute avec les fournisseurs de rédaction et de voix configurés sur l'instance ; leur coût est imputé à l'auditeur (yes/no)",
    },
    "question.speaking_avatar": {
        "en": "Offer the speaking avatar? Each person must connect their OWN Simli key and opt in in Settings; an open avatar session can consume their credits even during silence (yes/no)",
        "fr": "Proposer l'avatar parlant ? Chaque personne doit connecter SA PROPRE clé Simli et l'activer dans les paramètres ; une session avatar ouverte peut consommer ses crédits même pendant les silences (yes/no)",
    },
    "question.world": {
        "en": "Offer LIA World? A shared isometric space with private native LIA panels and human text; each participant consents to presence and each paid translation requires consent (yes/no)",
        "fr": "Proposer le monde LIA ? Un espace isométrique partagé avec les panneaux privés de LIA et des échanges écrits ; chaque personne consent à sa présence et chaque traduction payante exige un accord (yes/no)",
    },
    "question.writing": {
        "en": "Offer Writing? A workshop for text, Markdown and Word documents where LIA proposes changes as tracked revisions; each request is billed to the person who makes it, and Word editing uses SuperDoc's DOCX engine, a proprietary component with its own licence (yes/no)",
        "fr": "Proposer la Rédaction ? Un atelier pour les documents texte, Markdown et Word où LIA propose ses changements en modifications suivies ; chaque demande est imputée à la personne qui la fait, et l'édition Word utilise le moteur DOCX de SuperDoc, un composant propriétaire sous sa propre licence (yes/no)",
    },
    "question.personal_growth": {
        "en": "Offer the personal growth spaces? Focus, the Theatre and the Language Quarter: private sessions kept out of memory and journals, their paid coaching billed to each person and their voice running on each person's own Live key (yes/no)",
        "fr": "Proposer les espaces de développement personnel ? Concentration, Théâtre et Quartier des langues : des séances privées tenues hors de la mémoire et des journaux, leur accompagnement payant imputé à chaque personne et leur voix passant par la clé Live de chacun (yes/no)",
    },
    "question.media": {
        "en": "Offer Media? The TV guide of each person's country, read from declared public sources, and the films in cinemas when a TMDB key is configured (yes/no)",
        "fr": "Proposer Média ? Le programme TV du pays de chaque personne, lu depuis des sources publiques déclarées, et les films à l'affiche lorsqu'une clé TMDB est configurée (yes/no)",
    },
    "question.news": {
        "en": "Offer News? The sources each person chooses (RSS, Atom, JSON Feed or a page listing articles), read in their own language; translations and AI help are billed to each person under a daily allowance they set (yes/no)",
        "fr": "Proposer News ? Les sources que chacun choisit (RSS, Atom, JSON Feed ou une page qui liste des articles), lues dans sa propre langue ; les traductions et l'aide de l'IA sont imputées à chaque personne, sous un budget quotidien qu'elle fixe (yes/no)",
    },
    "question.lia_mailbox": {
        "en": "Offer LIA's own mailbox? Each person may connect a Gmail account created for LIA: they write to LIA by e-mail, LIA answers them alone and can send their notifications and confirmations that way; it uses the instance's Google OAuth client, configured after installation like the Google connectors (yes/no)",
        "fr": "Proposer la boîte e-mail de LIA ? Chaque personne peut connecter un compte Gmail créé pour LIA : elle écrit à LIA par e-mail, LIA ne répond qu'à elle et peut lui envoyer ainsi ses notifications et ses confirmations ; elle passe par le client OAuth Google de l'instance, configuré après l'installation comme les connecteurs Google (yes/no)",
    },
    "question.composio": {
        "en": "Offer Composio? Each person connects the apps of their own Composio project (more than 2,000: Slack, Jira, HubSpot...) as personal MCP servers, with their OWN Composio key; LIA asks before it acts (yes/no)",
        "fr": "Proposer Composio ? Chaque personne branche les applications de son propre projet Composio (plus de 2 000 : Slack, Jira, HubSpot...) comme serveurs MCP personnels, avec SA PROPRE clé Composio ; LIA demande avant d'agir (yes/no)",
    },
    "question.external_access": {
        "en": "Offer external access? Each person's own devices (a Siri Shortcut, an Android automation, an ESP32) send messages to LIA and read the answers in plain text over REST, each with a revocable key of its own; the API must be reachable from those devices (yes/no)",
        "fr": "Proposer l'accès externe ? Les appareils de chaque personne (un raccourci Siri, une automatisation Android, un ESP32) envoient des messages à LIA et lisent ses réponses en texte brut par REST, chacun avec sa propre clé révocable ; l'API doit être joignable depuis ces appareils (yes/no)",
    },
    "question.external_audio_direct": {
        "en": "Offer Audio Direct? A device of each person's own, such as the LIA companion (an ESP32-S3 board), holds their Live direct session out loud with a revocable key of its own, on the Live provider they connect themselves (yes/no)",
        "fr": "Proposer l'Audio Direct ? Un appareil de chaque personne, comme le compagnon LIA (une carte ESP32-S3), tient sa session Live directe à voix haute avec sa propre clé révocable, sur le fournisseur Live qu'elle connecte elle-même (yes/no)",
    },
    "question.tmdb_api_key": {
        "en": "TMDB API key for Media's cinema (hidden; optional: press Enter to keep the TV guide alone; stays in the private .env)",
        "fr": "Clé d'API TMDB pour le cinéma de Média (masquée ; facultative : Entrée pour garder le seul programme TV ; reste dans le .env privé)",
    },
    "question.web_search": {
        "en": "Search the web for people with no search key of their own? The instance runs SearXNG, which asks public engines (Google, Brave, DuckDuckGo, Bing News...) from this server's address, unfiltered; a person's own Brave key always wins (yes/no)",
        "fr": "Chercher sur le web pour les personnes sans clé de recherche ? L'instance fait tourner SearXNG, qui interroge des moteurs publics (Google, Brave, DuckDuckGo, Bing News...) depuis l'adresse de ce serveur, sans filtrage ; la clé Brave d'une personne passe toujours en premier (yes/no)",
    },
    "question.ntfy_server": {
        "en": "Run LIA's own ntfy server, so people receive LIA's notifications in the ntfy app (Android or iPhone, no Google account)? Without it, a person can still use a public server such as ntfy.sh (yes/no)",
        "fr": "Faire tourner le serveur ntfy de LIA, pour que chacun reçoive les notifications de LIA dans l'application ntfy (Android ou iPhone, sans compte Google) ? Sans lui, une personne peut toujours passer par un serveur public comme ntfy.sh (yes/no)",
    },
    "question.ntfy_domain": {
        "en": "Public domain of the ntfy server, which phones reach (e.g. ntfy.example.org; a name of its own, not the web or API domain)",
        "fr": "Domaine public du serveur ntfy, que les téléphones joignent (ex. ntfy.example.org ; un nom à lui, ni celui du web ni celui de l'API)",
    },
    "question.ntfy_ios_relay": {
        "en": "Wake iPhones through ntfy.sh? Only ntfy.sh can reach the iPhone app at once: it then receives each message's id and a hash of its topic's address, never its text. Without it, an iPhone may receive them hours late (yes/no)",
        "fr": "Réveiller les iPhone par ntfy.sh ? Seul ntfy.sh peut joindre aussitôt l'application iPhone : il reçoit alors l'identifiant de chaque message et une empreinte de l'adresse de son sujet, jamais son texte. Sans lui, un iPhone peut les recevoir avec des heures de retard (yes/no)",
    },
    "question.admin_password": {
        "en": "Administrator password (min {min_length} chars, {min_uppercase} uppercase, {min_digits} digits, {min_special} special; input hidden)",
        "fr": "Mot de passe administrateur (min {min_length} caractères, {min_uppercase} majuscules, {min_digits} chiffres, {min_special} spéciaux ; saisie masquée)",
    },
    "question.provider_key": {
        "en": "API key for {provider} (required by the seeded core; input hidden)",
        "fr": "Clé API pour {provider} (requise par le cœur seedé ; saisie masquée)",
    },
    "question.optional_provider_key.gemini": {
        "en": "Google Gemini API key (optional: memory recall and the search in documents, journals and interests run on it; leave empty to skip and add it later in the Admin UI; input hidden)",
        "fr": "Clé API Google Gemini (facultative : le rappel des souvenirs et la recherche dans les documents, les journaux et les centres d'intérêt s'en servent ; laissez vide pour passer et l'ajouter plus tard dans l'interface d'administration ; saisie masquée)",
    },
    "info.env_changes": {
        "en": "These .env values, each decided by an answer, would change from the file in force (a value edited by hand would be replaced):",
        "fr": "Ces valeurs du .env, chacune décidée par une réponse, changeraient par rapport au fichier en vigueur (une valeur modifiée à la main serait remplacée) :",
    },
    "question.apply_env_changes": {
        "en": "Apply these changes? yes/no (no stops here; nothing is changed)",
        "fr": "Appliquer ces changements ? yes/no (no s'arrête ici ; rien n'est modifié)",
    },
    "error.invalid_value": {
        "en": "Invalid value for [{key}], please retry.",
        "fr": "Valeur invalide pour [{key}], veuillez réessayer.",
    },
    "info.key_unverified": {
        "en": "Could not verify the {provider} key over the network; continuing (it will be exercised after start).",
        "fr": "Impossible de vérifier la clé {provider} sur le réseau ; on continue (elle sera exercée après le démarrage).",
    },
    "info.key_invalid": {
        "en": "The {provider} endpoint rejected this key (HTTP 401/403). You can still continue and fix it later in the Admin UI.",
        "fr": "Le point d'accès {provider} a rejeté cette clé (HTTP 401/403). Vous pouvez continuer et la corriger ensuite dans l'interface d'administration.",
    },
}


def msg(message_id: str, language: str, **kwargs: object) -> str:
    """Render one message; unknown ids raise (completeness is a contract)."""
    return MESSAGES[message_id][language].format(**kwargs)
