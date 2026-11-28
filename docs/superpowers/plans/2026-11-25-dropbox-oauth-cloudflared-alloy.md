# OAuth Dropbox, cloudflared 2026.11.2, collecteurs arrêtés en dernier — plan d'actions

> **Exécution :** INLINE, par la session principale (consigne du propriétaire : aucun sous-agent),
> avec superpowers:executing-plans. Aucune action git : le propriétaire indexe et commite. Toute
> écriture en production (mise à jour de cloudflared, déploiement, reconnexion) attend son feu
> vert explicite.

**Objectif :** que Dropbox reste connecté au-delà de 4 h et ne demande que ce que sa ressource
déclare ; mettre cloudflared à jour sans casser l'exportateur du tunnel ; qu'un déploiement
n'arrête plus Alloy (et peut-être Tempo) pendant que son destinataire est hors service.

**Architecture :** sélection des portées alignée sur la spécification MCP et le SDK `mcp` 2.2.0
(une fonction pure, le SDK servant d'oracle dans les tests) ; paramètres d'autorisation propres à
un éditeur DÉCLARÉS par émetteur (principe 2 de CLAUDE.md) ; à l'étape 7 du déploiement, « les
collecteurs en dernier », une fonction d'une bibliothèque livrée, que le retour arrière lit aussi.

**Technologies :** Python 3.14 (httpx), bash du déploiement + Pester, Docker Compose v2, Grafana
Alloy 1.19.2, Loki 3.7.8, Tempo 2.10.8, cloudflared.

**Spec :** la demande du 25/11 (4 points) ; les faits sont dans « Constats vérifiés » ci-dessous.

## Constats vérifiés le 25/11

Mesurés en production en lecture seule, sur les documents publics des éditeurs, et par une
reproduction isolée en Docker de développement. Aucun secret affiché.

### 1. Accès « offline » Dropbox — confirmé, c'est la cause des reconnexions

- La seule ligne Dropbox de production est en `auth_required`, **sans `refresh_token`**, avec un
  jeton expiré depuis environ 8 jours et une durée de vie de 4 h.
- La documentation Dropbox ([OAuth](https://docs.dropboxapi.com/dropbox-api/docs/oauth)) est
  explicite : « you'll need to include `token_access_type=offline` as a parameter on your
  Authorization URL in order to return a `refresh_token` ». Un rafraîchissement renvoie ensuite un
  nouveau jeton court sans nouveau `refresh_token`, et
  [auth.py](../../../apps/api/src/infrastructure/mcp/auth.py) conserve déjà l'ancien.
- Le serveur d'autorisation `https://www.dropbox.com` accepte la subvention `refresh_token` mais ne
  publie pas `offline_access`. Le mécanisme standard du SDK (SEP-2207 : `offline_access` ajouté
  quand le serveur le publie) ne s'applique donc pas à Dropbox.
- LIA n'envoie aucun paramètre propre à un éditeur
  ([oauth_flow.py](../../../apps/api/src/infrastructure/mcp/oauth_flow.py), `initiate_flow`).

### 2. « 39 portées dont `files.permanent_delete` » — vrai pour la DEMANDE, pas pour l'OCTROI

- Sans portée choisie par la personne, LIA demande toutes les `scopes_supported` du **serveur
  d'autorisation** (RFC 8414). Elles sont 39, dont `files.permanent_delete` et des portées
  d'administration d'équipe (`members.delete`, `team_data.*`). Le cache de la ligne en porte 39.
- La **ressource** MCP (RFC 9728, `/.well-known/oauth-protected-resource/mcp`) n'en déclare que
  9 : `account_info.read`, `file_requests.read`, `file_requests.write`, `files.content.read`,
  `files.content.write`, `files.metadata.read`, `files.metadata.write`, `sharing.read`,
  `sharing.write`. Aucune n'est `files.permanent_delete`.
- La spécification MCP et le SDK de référence (`get_client_metadata_scopes`) choisissent dans cet
  ordre : le `scope` de l'en-tête `WWW-Authenticate`, puis les portées de la ressource, puis
  celles du serveur d'autorisation, sinon aucune. LIA saute la deuxième étape : sa découverte ne
  garde du document de ressource que le nom du serveur d'autorisation.
- Dropbox n'a **accordé que 6** portées, toutes en lecture : `account_info.read`, `contacts.read`
  (qui n'est pas une portée de la ressource), `file_requests.read`, `files.content.read`,
  `files.metadata.read` et `sharing.read`. Aucune des 4 écritures déclarées par la ressource n'a
  été accordée. Les 41 outils découverts comprennent pourtant des écritures (`create_file`,
  `move`, `copy`, `delete`…), et aucun ne porte d'annotation.
- L'enregistrement dynamique envoie `"scope": ""` (`_try_dynamic_registration`).
- Selon l'[aide Dropbox](https://help.dropbox.com/integrations/connect-dropbox-mcp-server),
  l'enregistrement dynamique est réservé à 5 clients de confiance. Les autres créent leur propre
  application : accès « Scoped », « Full Dropbox », 8 permissions listées (les 9 de la ressource
  moins `files.metadata.write`), et l'adresse de rappel du client.
- Le client de la ligne a la forme d'une clé d'application Dropbox (15 caractères, avec un
  secret). Son origine (enregistrement dynamique ou saisie par la personne) n'est plus lisible :
  les journaux de plus de 7 jours ont disparu.

### 3. cloudflared 2026.8.3 « outdated » — confirmé

- Le binaire est posé à la main dans `/usr/local/bin`, sans paquet ni dépôt, et lancé avec
  `--no-autoupdate`. Le contrôle quotidien recommande 2026.11.2 depuis le 24/11.
- La version 2026.11.2 est publiée et stable depuis le 23/11. Son binaire `cloudflared-linux-arm64`
  est accompagné d'une somme SHA256 dans les notes de version, et l'hôte est en `aarch64`.
- `CHANGES.md` ne déclare aucun changement cassant après 2026.4.0.
- Les notes de version de 2026.8.3 à 2026.11.2 apportent des correctifs de sécurité :
  - VULN-170057 : contournement d'Access par des paramètres de matrice (2026.11.0) ;
  - VULN-141859 : normalisation des chemins avec les règles Access (2026.10.0) ;
  - VULN-176088 : points de débogage du serveur de métriques (2026.10.4) ;
  - montées de Go 1.27.4, x/net, x/crypto, OpenTelemetry, go-jose et chi.
- Une entrée « Use correct logger » (2026.11.0) peut modifier les lignes que lit notre
  exportateur.
- Réglages en place : `protocol: http2`, `edge-ip-version: "4"`, `grace-period: 60s`. Le seul
  binaire de retour arrière disponible est 2026.3.0.
- L'exportateur du tunnel (lot du 20/11) **tourne déjà en production** : sources à 1, fichier
  récent, trois règles saines.

### 4. Alloy tué au bout de 10 s — confirmé, cause prouvée, et Tempo aussi

- Depuis le 15/11, il y a eu 38 déploiements. Les 33 qui ont atteint l'étape 7 ont **tous** tué
  Alloy (journal du démon Docker). Tempo a été tué dans 16 de ces 33 déploiements, le web et la
  sauvegarde PostgreSQL une fois chacun. Chaque identifiant tué a été rattaché à son conteneur par
  le fichier de positions d'Alloy (830 identifiants, aucun conflit).
- Cause : l'étape 7 (`up -d --force-recreate --wait`) recrée les services dans l'ordre des
  dépendances. Loki est donc recréé (ancien arrêté, nouveau créé mais pas démarré) **avant**
  qu'Alloy, qui dépend de lui, soit arrêté. Alloy tente alors d'envoyer son dernier lot à un Loki
  absent (reprises de 1 s à 5 min) et dépasse les 10 s par défaut : aucun `stop_grace_period`
  n'est défini. Le 24/11, Alloy a été tué à 02:38:42 et le nouveau Loki a démarré à 02:38:43.
- Reproduction isolée, avec les mêmes images et les mêmes réglages client sur un réseau privé :

  | Cas | Arrêt d'Alloy | Sortie | Lignes |
  |---|---|---|---|
  | A : Loki actif | 0,48 s | 0 | — |
  | B : Loki arrêté d'abord (l'ordre actuel) | 11,1 s | **137** | lot en attente perdu |
  | C : Loki arrêté, 30 s de grâce | 15,5 s | 0 | lot perdu (Loki absent) |
  | D : Alloy maintenu pendant la recréation de Loki, arrêté en dernier | 0,41 s | 0 | **406/406, aucun trou** |

- Ce qui se perd aujourd'hui :
  - le lot en attente de tous les conteneurs, depuis l'arrêt de Loki ;
  - les lignes d'arrêt des anciens conteneurs : l'API s'arrête juste après Alloy et dispose de
    120 s de grâce.

  C'est précisément la fenêtre d'un incident de déploiement.
- Tempo (**hypothèse**, non prouvée) : son `metrics_generator` envoie à Prometheus
  (`remote_write`), et compose arrête les deux en même temps, sans dépendance déclarée.

## Décisions, et ce qu'elles remettent en cause

- **D1. Sélection des portées.** L'ordre devient : la personne, puis l'en-tête, puis la ressource,
  puis le serveur d'autorisation, sinon aucune.
  - Ce qui est remis en cause : le repli actuel sur « toutes les portées du serveur
    d'autorisation » ([ADR-224](../../architecture/ADR-224-Conformite-MCP-2026-07-28-SDK-v2.md)),
    pour tout serveur dont la ressource publie ses portées. Une connexion existante ne change qu'à
    sa prochaine autorisation.
  - Pour Dropbox : 9 portées demandées au lieu de 39, dont 4 écritures que la ressource déclare et
    qu'aucun jeton n'a aujourd'hui. Les outils d'écriture restent soumis à la confirmation MCP
    (ADR-368).
  - Ce qui est perdu : rien d'utilisé. Aucune des 30 portées retirées n'est déclarée par la
    ressource.
- **D2. `offline_access` et `prompt=consent`** quand le serveur d'autorisation publie
  `offline_access` (SEP-2207, comportement du SDK). **Élargissement** au-delà des 4 points, de la
  même classe de défaut : à approuver.
- **D3. Paramètres d'éditeur déclarés par émetteur.** La table donne l'émetteur exact, la raison,
  la source et la date de mesure, et n'est jamais déduite d'un nom. Première entrée :
  `https://www.dropbox.com` → `token_access_type=offline`. La clé est l'émetteur, pas l'adresse du
  serveur MCP : un Dropbox ajouté à la main en profite aussi.
- **D4.** L'enregistrement dynamique annonce la portée choisie (omise s'il n'y en a pas), au lieu
  de `""`.
- **D5.** La reconnexion de Dropbox par le propriétaire est la mesure qui tranche (lot C). Aucune
  preuve réelle n'est possible sans lui, puisque l'enregistrement dynamique est interdit en test.
- **D6. cloudflared** : mise à jour manuelle, selon la procédure éprouvée du 08/09. C'est une
  opération de production, soumise à un feu vert explicite.
- **D7. Les collecteurs en dernier.** L'étape 7 et le retour arrière recréent d'abord tout sauf
  les collecteurs, puis les collecteurs avec `--no-deps`, par une seule fonction. La liste est
  déclarée à un seul endroit et gardée.
  - Ce qui est remis en cause : l'unique `up --force-recreate` de l'étape 7
    ([ADR-211](../../architecture/ADR-211-Un-Deploiement-Ne-Derange-Pas-La-Pile-Qui-Sert.md)).
  - Ce qui change : Alloy suit les anciens conteneurs jusqu'au bout, puis s'arrête contre un Loki
    vivant.
  - Ce qui est perdu : rien. Coût : quelques secondes de déploiement.
- **D8. Tempo** : mesurer d'abord (lot F), puis ne l'ajouter aux collecteurs que si la cause est
  prouvée. **Élargissement** : à approuver.

## Contraintes globales

- Aucune action git ; aucun déploiement ni écriture en production sans feu vert. La production
  se lit avec `default_transaction_read_only=on`, sans jamais afficher de valeur secrète.
- Jamais d'appel à `_try_dynamic_registration` contre un vrai serveur : il crée un client chez
  l'éditeur. Les tests passent par un faux transport.
- Aucun identifiant d'infrastructure dans un fichier suivi (`.infra_denylist`). Le runbook du
  tunnel est ignoré par git.
- Le déploiement embarque l'arbre de travail : ce qui est écrit ici part au prochain déploiement,
  même sans commit.
- `prepare-prod.ps1` et `oauth_transport.py` sont modifiés par d'autres sessions. Il faut éditer
  par ancres exactes, sans rien réécrire, en relisant le fichier juste avant.
- ADR-224 et ADR-211 sont en français : leurs amendements le seront aussi. Tout nouveau document
  est en anglais.
- Vérifications : `task lint`, `task test:backend:unit:fast`, `task test:deploy`, et MyPy des
  fichiers touchés sur un cache neuf hors du dépôt.

## Points de revue

Les cas les plus probables d'abord ; chacun a son test dans la tâche indiquée.

1. Une ligne dont la découverte en cache est antérieure au changement, donc sans portées de
   ressource. La ligne Dropbox de production est exactement dans ce cas : elle doit redécouvrir,
   jamais retomber sur les 39. Test en A2.
2. Les portées tapées par la personne gagnent toujours (le champ existe dans l'écran). Test en A1.
3. `offline_access` n'est jamais doublé, jamais ajouté si le serveur ne le publie pas, et
   `prompt=consent` n'apparaît que s'il est demandé. Test en A1 et A2.
4. Un paramètre d'éditeur ne remplace jamais un paramètre du protocole (`response_type`,
   `client_id`, `redirect_uri`, `state`, `code_challenge`, `code_challenge_method`, `scope`,
   `resource`, `prompt`). Test en B1.
5. Une installation sans le profil d'observabilité, donc sans service `promtail`, ne fait qu'une
   recréation et réussit. Le retour arrière suit le même ordre. Test en E2.

---

## Lot A — Portées conformes (point 2)

**FAIT le 25/11** : `oauth_scopes.py` (parité SDK sur 9 cas), découverte et cache, enregistrement dynamique ; 3 défauts trouvés par la revue à froid et corrigés (paramètre cité dans `error_description`, document de serveur se faisant passer pour la ressource, client de test non fermé). `task mcp:known-servers:check` : Dropbox 9 portées (resource), Todoist 1, Notion 1, Linear 2 ; Asana a cessé de publier l'enregistrement dynamique (fait extérieur).

### Tâche A0 : mesurer la portée du changement

Lecture seule, réseau, sans compte.

- [x] Pour chaque serveur `oauth2` de `KNOWN_MCP_SERVERS`, relever :
  - le nombre de portées du document de ressource ;
  - le nombre de portées du serveur d'autorisation, et s'il publie `offline_access` ;
  - la présence de `scope=` dans `WWW-Authenticate`.

  Aucun enregistrement dynamique. Script jetable dans le bloc-notes, sur le modèle de la sonde
  Dropbox du 25/11.
- [x] Résultat attendu : un tableau dans le rapport de lot. Un serveur dont la ressource déclare
  moins que ce qu'exigent ses outils connus reçoit `oauth_scopes` dans le catalogue (le champ
  existe).

### Tâche A1 : la sélection, une fonction pure

**Fichiers :** créer `apps/api/src/infrastructure/mcp/oauth_scopes.py`, tester dans
`apps/api/tests/unit/infrastructure/mcp/test_oauth_scopes.py`.

**Interfaces produites :**
- `select_authorization_scope(*, requested: str | None, challenged: str | None, resource_scopes: Sequence[str] | None, server_scopes: Sequence[str] | None) -> str | None`
- `with_offline_access(scope: str | None, *, server_scopes: Sequence[str] | None) -> str | None`
- `OFFLINE_ACCESS_SCOPE = "offline_access"`, dans `core/constants.py`.

Étapes :

- [x] Écrire les tests, qui doivent échouer :
  - la personne gagne ;
  - l'en-tête gagne sur la ressource ;
  - la ressource Dropbox (9) gagne sur le serveur (39) ;
  - le serveur seul donne ses portées ;
  - sans rien, `None` ;
  - `offline_access` est ajouté une seule fois, si le serveur le publie, jamais quand la sélection
    est `None` ;
  - parité avec `mcp.client.auth.utils.get_client_metadata_scopes` sur les 4 cas de base (le SDK
    sert d'oracle).
- [x] Lancer `cd apps/api && .venv/Scripts/pytest tests/unit/infrastructure/mcp/test_oauth_scopes.py -v`
  → échec à l'import.
- [x] Implémenter. Le premier niveau (la personne) n'existe pas dans le SDK.
- [x] Relancer : vert.

### Tâche A2 : la découverte garde les portées de la ressource, l'autorisation les lit

**Fichiers :** modifier
[oauth_flow.py](../../../apps/api/src/infrastructure/mcp/oauth_flow.py) (`MCPAuthServerMetadata`,
`_authorization_server_named_at`, `discover_auth_server`, `_server_metadata`, `_metadata_cache`,
`initiate_flow`, `handle_callback`), tester dans
`apps/api/tests/unit/infrastructure/mcp/test_oauth_flow.py`.

**Interfaces :** consomme A1 ; ajoute `MCPAuthServerMetadata.resource_scopes_supported:
list[str] | None` et `.challenged_scope: str | None` ; la clé de cache `resource_scopes_supported`
est une constante, placée comme `REDIRECTIONS_KEY`.

Étapes :

- [x] Écrire les tests, qui doivent échouer :
  - découverte Dropbox sur faux transport (ressource à 9, serveur à 39) : le `scope` de l'URL vaut
    les 9, sans `files.permanent_delete` ;
  - cache **sans** la clé : il y a redécouverte, sans repli sur les 39 ;
  - cache **avec** la clé : aucune requête ;
  - `prompt=consent` est présent seulement si `offline_access` est demandé ;
  - `mcp_oauth_flow_initiated` porte `scope_count` et `offline_access_requested`.
- [x] Implémenter. L'en-tête n'est lu que si la découverte a déjà fait sa sonde non authentifiée :
  aucune requête de plus.
- [x] Dans `handle_callback`, ajouter `granted_scope_count` à `mcp_oauth_tokens_exchanged`. La
  portée accordée est déjà conservée avec les identifiants.
- [x] Relancer `test_oauth_flow.py`, `test_oauth_flow_redirects.py` et `test_oauth_path_issuer.py` :
  verts.

### Tâche A3 : l'enregistrement dynamique annonce la portée

**Fichiers :** `oauth_flow.py` (`_resolve_client`, `_try_dynamic_registration`), tests dans
`test_oauth_flow.py`.

- [x] Écrire les tests sur faux transport, qui doivent échouer : la charge utile porte `scope`
  égal à la sélection ; la clé est absente quand la sélection vaut `None` (jamais plus `""`).
- [x] Implémenter `_try_dynamic_registration(registration_endpoint, mcp_url, *, scope: str | None)`.
- [x] Vert.

## Lot B — Accès hors ligne déclaré (point 1)

**FAIT le 25/11** : table `oauth_vendor_parameters.py`, URL d'autorisation, journal des clés ; ADR-224 amendé, `MCP_INTEGRATION.md`, FAQ q7 dans les 6 langues.

### Tâche B1 : la table des paramètres d'éditeur

**Fichiers :** créer `apps/api/src/infrastructure/mcp/oauth_vendor_parameters.py`, tester dans
`apps/api/tests/unit/infrastructure/mcp/test_oauth_vendor_parameters.py`.

**Interfaces :**
- `@dataclass(frozen=True, slots=True) class VendorAuthorizationParameters` avec `issuer: str`,
  `parameters: Mapping[str, str]`, `reason: str`, `source: str`, `measured: date` ;
- `VENDOR_AUTHORIZATION_PARAMETERS: Final[tuple[VendorAuthorizationParameters, ...]]` ;
- `vendor_parameters_for(issuer: str | None) -> Mapping[str, str]`, par égalité exacte, `{}`
  sinon.

Première entrée :
- `issuer` : `https://www.dropbox.com` ;
- paramètres : `{"token_access_type": "offline"}` ;
- raison : Dropbox ne délivre de `refresh_token` qu'avec ce paramètre ;
- source : la page OAuth de Dropbox citée plus haut ;
- mesuré le 2026-11-25.

Étapes :

- [x] Écrire les tests, qui doivent échouer :
  - les émetteurs sont en HTTPS, uniques, avec une raison et une source non vides ;
  - les clés ne recoupent aucun paramètre du protocole (point de revue 4) ;
  - la correspondance est exacte : une barre oblique finale ou un autre hôte ne correspond pas.
- [x] Implémenter, puis vert.

### Tâche B2 : l'URL d'autorisation les porte

**Fichiers :** `oauth_flow.py::initiate_flow`, tests dans `test_oauth_flow.py`.

- [x] Écrire les tests, qui doivent échouer :
  - avec l'émetteur Dropbox, l'URL contient `token_access_type=offline` ;
  - avec un autre émetteur, il est absent ;
  - `mcp_oauth_flow_initiated` nomme les **clés** ajoutées (`vendor_parameters`).
- [x] Implémenter : les paramètres d'éditeur s'ajoutent après ceux du protocole, jamais par-dessus.
- [x] Vert.

### Tâche B3 : les documents

- [x] Amender ADR-224 (en français, daté du 2026-11-25) avec D1 à D4 et les mesures Dropbox.
- [x] Mettre à jour le document technique qui décrit la découverte OAuth MCP (le trouver par
  `grep -rl "scopes_supported" docs/technical`).
- [x] Mettre à jour l'entrée de FAQ sur MCP et OAuth dans les **6 langues**, si elle dit quoi que
  ce soit des portées ou de la reconnexion (compétence lia-i18n).
- [x] `task lint:docs` vert (pour les fichiers neufs, `task lint:docs:preview`).

## Lot C — La mesure à la reconnexion Dropbox

Après le déploiement de A et B, avec le propriétaire.

- [ ] Le propriétaire reconnecte Dropbox (Réglages › MCP).
- [ ] Lire, en lecture seule :
  - `mcp_oauth_flow_initiated` : 9 portées et `token_access_type` ;
  - `mcp_oauth_tokens_exchanged` : `has_refresh_token` et `granted_scope_count` ;
  - la ligne elle-même : portées accordées et présence d'un `refresh_token`, sur le modèle de la
    sonde du 25/11.
- [ ] Après plus de 4 h, vérifier un rafraîchissement réussi et le statut `active`.

Issues possibles :

- **C-1.** `refresh_token` présent et portées de la ressource accordées : le lot est clos.
- **C-2.** `refresh_token` présent mais aucune écriture : le client enregistré le 16/11 a gardé
  son ancien jeu. Il faut retirer le serveur puis le rajouter (nouvel enregistrement, avec la
  portée de A3), et remesurer.
- **C-3.** Aucun `refresh_token` malgré `offline` : Dropbox ne reconnaît pas le client dynamique.
  La personne crée sa propre application Dropbox avec les 9 permissions de la ressource et
  l'adresse de rappel publiée par `GET /mcp/servers/known`. Les champs « identifiant client » et
  « secret client » existent déjà. Le propriétaire décide ensuite du catalogue :
  `own_oauth_client=True` pour Dropbox, avec les libellés et la FAQ dans les 6 langues.

## Lot D — cloudflared 2026.11.2

Opération de production, sur feu vert explicite, à une heure creuse, sur l'hôte.

**FAIT le 2026-11-25 à 03:47** : 4 connexions http2 en 4 s, `NRestarts=0`, exportateur intact, aucune alerte ;
un redémarrage coûte environ 60 s de coupure publique (le délai de grâce attend les flux SSE). Le contrôle
« +1 coupure au déploiement suivant » reste à lire au prochain déploiement.

- [x] Télécharger `cloudflared-linux-arm64` (tag 2026.11.2) dans `/tmp`. Vérifier que
  `sha256sum` donne la valeur des notes de version :
  `04a7b7f08bce85d56b26ffe1fdbfbb21a074495a363d16f0783c40e25b5c5281`.
- [x] Pré-vol, avec le **nouveau** binaire et **avant** toute installation :
  `--version`, puis `sudo <nouveau binaire> --config /etc/cloudflared/config.yml tunnel ingress validate`,
  qui doit passer.
- [x] Préparer le retour arrière : `sudo cp -p /usr/local/bin/cloudflared /usr/local/bin/cloudflared.2026.8.3`,
  puis retirer `cloudflared.2026.3.0` (une seule génération en réserve).
- [x] Installer : `sudo install -m 0755 <nouveau binaire> /usr/local/bin/cloudflared`, puis
  `sudo systemctl restart cloudflared`. La coupure dure le temps de l'arrêt gracieux (≤ 60 s) et
  de la reconnexion.
- [x] Vérifier :
  - la version ;
  - `systemctl show -p NRestarts -p ActiveState` ;
  - 4 connexions `protocol=http2` dans le journal ;
  - les domaines publics répondent ;
  - le port de métriques expose toujours les 4 familles lues (`cloudflared_tunnel_total_requests`,
    `_response_by_code`, `_request_errors`, `_ha_connections`) ;
  - aucun nouveau minuteur de mise à jour (`systemctl list-timers | grep -i cloudflared` vide).
- [x] Vérifier l'exportateur du tunnel, déjà en production, sur 2026.11.2 :
  - `lia_tunnel_source_up` reste à 1 pour les deux sources ;
  - au déploiement suivant, `lia_tunnel_origin_outages_total` augmente de 1, ce qui prouve que les
    lignes « origine injoignable » de la nouvelle version sont bien lues ;
  - `TunnelMetricsStale` reste muette.
- [x] Mettre à jour le runbook du tunnel (ignoré par git) et la mémoire du tunnel.
- Retour arrière : `sudo install -m 0755 /usr/local/bin/cloudflared.2026.8.3 /usr/local/bin/cloudflared && sudo systemctl restart cloudflared`.

## Lot E — Les collecteurs en dernier (point 4)

**FAIT le 25/11** : `recreate_services_collectors_last` dans `deploy_readiness_gate.sh`, bibliothèque obligatoire, repli mort retiré, refus à la préparation ; liste en production = les 19 services en service ; bash 0 échec, Pester 201/201, garde 6/6 ; ADR-211 amendé. E5 reste à lire au déploiement qui livre ce lot.

### Tâche E1 : une seule fonction de recréation, livrée et partagée

**Fichiers :**
- créer `scripts/deploy/lib/deploy_recreate.sh` ;
- modifier `scripts/deploy/prepare-prod.ps1` : l'étape 7, et le chargement des bibliothèques sur
  le modèle de `deploy_volume_carry.sh` (refus si la bibliothèque est absente ou incomplète) ;
- modifier `restore_rollback_point` dans `scripts/deploy/lib/deploy_readiness_gate.sh` ;
- modifier `docker-compose.prod.yml` : `stop_grace_period: 20s` pour `promtail`, avec un
  commentaire qui cite la mesure.

**Interfaces :**
- `DEPLOY_COLLECTOR_SERVICES`, qui vaut `promtail` par défaut ;
- `recreate_services_collectors_last [options de up…]` :
  - lit `_dc config --services` ;
  - lance `_dc up -d --force-recreate --wait <tous sauf les collecteurs> "$@"` ;
  - lance ensuite, si des collecteurs sont présents,
    `_dc up -d --force-recreate --no-deps --wait <ces collecteurs> "$@"` ;
  - rend un code non nul au premier échec.

  Elle réutilise `_dc`, dont le `COMPOSE_FILE` est celui de l'étape 7 aujourd'hui.

**Pourquoi 20 s :** un envoi en vol a 10 s de délai côté client, et le cas C montre qu'Alloy privé
de Loki renonce proprement au bout de 15,5 s. 20 s transforme ce cas rare (redémarrage manuel) en
arrêt propre, positions enregistrées, sans changer le cas nominal (0,4 s).

- [x] Vérifier comment le paquet de déploiement emporte `scripts/deploy/lib/` : ajouter le
  nouveau fichier au même endroit que `deploy_volume_carry.sh`.

### Tâche E2 : la preuve Pester

**Fichiers :** `scripts/deploy/deploy-prod.Tests.ps1`, un nouveau `Context` sur le modèle du
minuteur du tunnel du 20/11 (laboratoire et faux `docker` qui enregistre ses appels).

- [x] Écrire les cas, qui doivent d'abord échouer :
  1. `config --services` est lu ;
  2. le premier `up` vise tous les services sauf `promtail`, avec `--wait` ;
  3. le second `up --no-deps promtail` vient après ;
  4. sans service `promtail`, il n'y a qu'un `up`, et il réussit ;
  5. si le premier `up` échoue, il n'y a pas de second, et le code est non nul ;
  6. `restore_rollback_point` suit le même ordre, avec `--no-build`.
- [x] `task test:deploy` vert.

### Tâche E3 : la garde de câblage

**Fichiers :** créer `apps/api/tests/unit/test_deploy_collectors_last_guard.py`.

- [x] La garde vérifie trois choses :
  - chaque nom de `DEPLOY_COLLECTOR_SERVICES` est un service de `docker-compose.prod.yml` ;
  - l'étape 7 générée par `prepare-prod.ps1` appelle `recreate_services_collectors_last` et ne
    contient plus de `up -d --force-recreate` nu ;
  - le retour arrière non plus.
- [x] La prouver sur un montage qui doit échouer : une garde qui ne tourne pour aucun cas ne garde
  rien.

### Tâche E4 : les documents

- [x] Amender ADR-211 (en français, daté du 2026-11-25) : l'ordre de recréation, les mesures
  (33 sur 33, cas A à D) et la raison pour laquelle allonger le délai seul ne suffit pas.
- [x] Mettre à jour le commentaire du service `promtail` dans le compose.
- [x] Mettre à jour `docs/guides/GUIDE_SELF_HOSTING.md` et `docs/GETTING_STARTED.md` si leur
  commande de relance montre le même `up --force-recreate` d'un seul bloc.

### Tâche E5 : la preuve au déploiement qui livre E

Ce déploiement exécute déjà la nouvelle étape 7 : `deploy.sh` est généré depuis l'arbre.

- [x] Journal du démon : aucun « failed to exit » pour `lia-promtail-prod`, en rattachant les
  identifiants par le fichier de positions comme le 25/11.
- [x] Loki : les lignes d'arrêt de l'ancienne API et de l'ancien web sont présentes dans la
  fenêtre du déploiement. Témoin : la même fenêtre d'un déploiement précédent, où elles manquent.

## Lot F — Tempo (élargissement, à approuver)

**FAIT le 25/11** : cause PROUVÉE par reproduction (Prometheus actif 5,5 s / 0 ; arrêté d'abord 10,8 s / 137 ; 30 s de grâce 30,5 s / 137, bloqué sur `Stopping remote storage`) ; `tempo` ET `grafana` (qui dépend de lui) rejoignent la dernière vague ; `stop_grace_period: 30s` pour Tempo.

- [x] **F1. Prouver la cause**, par l'un de ces deux moyens :
  - une sonde isolée Tempo + Prometheus (mêmes images, quelques traces OTLP envoyées pour
    alimenter le générateur), qui arrête Tempo avec Prometheus actif puis arrêté ;
  - au déploiement de E, `docker events` horodatés et `docker logs -f lia-tempo-prod` pendant
    l'étape 7.
- [x] **F2. Agir selon la cause.** Si c'est l'envoi vers Prometheus, ajouter `tempo` à
  `DEPLOY_COLLECTOR_SERVICES` (il recevrait aussi les dernières traces de l'ancienne API), et
  mettre à jour Pester et la garde. Sinon, rapporter la cause réelle avant tout changement.

## Ordre d'exécution recommandé

1. **D (cloudflared)** dès le feu vert. Ce lot est indépendant des autres, et ses correctifs de
   sécurité justifient de ne pas attendre.
2. **A, B et E** en un seul lot de code (tests, `task lint`, `task test:backend:unit:fast`,
   `task test:deploy`), suivi d'une revue à froid exhaustive. Le propriétaire commite et déploie ;
   E5 se prouve à ce déploiement même.
3. **C** avec le propriétaire, juste après ce déploiement.
4. **F**, s'il est approuvé.
