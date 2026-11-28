# ADR-224 : conformité MCP 2026-07-28 — client dual-era (SDK v2) et OAuth lié à l'issuer

**Statut**: ✅ IMPLEMENTED (2026-08-17)
**Date**: 2026-08-17
**Origine**: analyse de conformité à la spécification MCP 2026-07-28 (demande propriétaire)

## Contexte

La révision 2026-07-28 du Model Context Protocol est une refonte majeure :
protocole **sans état** (suppression du handshake `initialize` et de
`Mcp-Session-Id`, version et capacités portées par le `_meta` de chaque
requête, `server/discover` obligatoire côté serveur), et durcissement du
volet autorisation (validation `iss` RFC 9207, credentials liés à l'issuer,
`application_type` exigé en Dynamic Client Registration — lui-même déprécié
au profit des Client ID Metadata Documents).

LIA était un client « legacy » au sens de la matrice de compatibilité
normative de la spec : le SDK 1.28.1 (épinglé `<2.0.0`) parle au plus
2025-11-25 via `initialize`, et la matrice est explicite — *Legacy client →
Modern server: Fails, legacy clients have no fall-forward mechanism*.
Simulation à l'appui : face à un serveur modern-only répondant 400 au
handshake (comportement normatif), LIA échouait sur un
`HTTPStatusError: 400` brut, enfoui dans un `ExceptionGroup` imbriqué que le
dépliage à un seul niveau de `user_pool.py` ne perçait pas. Trois MUST du
volet OAuth étaient par ailleurs violés (aucune lecture du paramètre `iss`
au callback, credentials DCR sans liaison à l'issuer, `application_type`
absent), et le client s'annonçait `mcp/0.1.0` (défaut du SDK).

## Décision

**Trois lots, livrés dans l'ordre, chacun sans régression sur l'existant.**

1. **Conformité OAuth (indépendante du SDK)** — l'issuer découvert est
   enregistré à l'initiation du flux (state Redis + `oauth_metadata` JSONB,
   aucune migration) ; un `iss` présent au callback est comparé à l'issuer
   enregistré AVANT tout échange du code (mismatch → rejet loggé hosts-only,
   absent d'un côté ou de l'autre → flux inchangé, ce qui préserve GitHub et
   les states hérités) ; l'issuer voyage dans le blob de credentials chiffré,
   et une initiation ultérieure qui découvre un issuer **différent** jette le
   `client_id` mémorisé et re-registre (pas de DCR disponible → erreur
   explicite ; issuer simplement inconnu → aucune invalidation — tolérance
   pour l'existant) ; la DCR déclare `application_type` dérivé de l'hôte du
   callback (loopback → `native`, sinon `web`). Le callback devient un vrai
   cible de redirection navigateur : paramètres optionnels, refus utilisateur
   (`error=access_denied`) → marqueur `mcp_oauth=denied` et toast informatif
   dédié (i18n ×6), erreur fournisseur jamais réfléchie dans l'URL
   (allowlist RFC 6749 partagée `safe_oauth_error_code_value`), fini le 422.

2. **Robustesse et identité** — `unwrap_exception_group` (récursif) et
   `is_modern_only_rejection` (HTTP 400 au handshake, JSON-RPC `-32022`)
   factorisés dans `infrastructure/mcp/utils.py` ; le chemin éphémère
   utilisateur passe par un unique `_surface_root_cause` (trois duplications
   supprimées) qui fait remonter la cause racine ou un
   `MCPModernOnlyServerError` au message actionnable — la spec note que ce
   diagnostic est le seul signal que l'utilisateur verra jamais ;
   `clientInfo` devient `LIA/<settings.app_version>` sur tous les chemins.

3. **Migration SDK v2 (`mcp>=2.0.0,<2.1.0`)** — le client devient
   **dual-era** : `Client` en `mode="auto"` (défaut) parle 2026-07-28 ET
   retombe automatiquement sur `initialize` face aux serveurs 2025-11-25 et
   antérieurs. Les transports v2 tournent sur **httpx2** (lignée httpx 2.x
   sous un nouveau nom d'import, coexistant avec `httpx` 0.x) : les classes
   d'auth MCP subclassent `httpx2.Auth` (interface identique, y compris le
   retry 401→refresh d'`async_auth_flow`), le POST de refresh token reste sur
   `httpx`. Le pattern éphémère est conservé et factorisé
   (`_ephemeral_client` : httpx2.AsyncClient aux timeouts recommandés MCP
   30 s/300 s-read + `Client`, un scope async par opération) ; le
   `client_manager` admin garde ses sessions lifespan via `AsyncExitStack`.
   Renames v2 absorbés (`is_error`, `input_schema`, `read_resource(str)`).

## Preuves (exécutées, pas supposées)

- Dual-era : client v2 `mode="auto"` contre un serveur réel 1.28.1 — stdio et
  Streamable HTTP — sonde `server/discover` rejetée puis fallback `initialize`,
  outils découverts et appelés ; sanity moderne↔moderne.
- E2E sur le code LIA migré : `UserMCPClientPool.get_or_connect` +
  `call_tool` (auth httpx2 incluse, auto-fetch `read_me`) contre un serveur
  legacy 1.28.1 **et** un serveur moderne 2.0.0.
- Runtime Docker dev : conteneur `lia-api-dev` healthy, serveur admin
  excalidraw connecté en streamable_http (5 outils) via le client v2.
- Graphe de dépendances : toutes les contraintes transitives de mcp v2 déjà
  satisfaites par le lock (starlette 1.3.1, anyio 4.12.1, opentelemetry-api
  1.42.1…) ; seuls `httpx2`/`mcp-types` sont nouveaux ; `task deps:lock`
  sans conflit.
- Suites : 17 279 tests unitaires backend, 5 510 frontend, tous verts ;
  MyPy strict sans écart ; ratchets shrink-only tenus (le hotspot CC introduit
  sur la page settings a été résorbé par table de correspondance — CC final
  inférieur à l'original).

## Conséquences

- Tout serveur MCP fonctionnant avec LIA avant migration continue de
  fonctionner (legacy et dual-era) ; les serveurs modern-only deviennent
  accessibles. Aucune donnée utilisateur ne migre, aucune ré-authentification
  n'est déclenchée par la migration elle-même — seule un changement réel
  d'authorization server force la re-registration, ce qui est précisément
  l'exigence de sécurité de la spec.
- Rollback atomique : revert du couple manifeste + lockfiles (ADR-112).
- Non retenu à ce stade (opportunités documentées) : consommation de
  `structured_content`, cache `ttl_ms`/`cache_scope` natif du SDK
  (SEP-2549), Client ID Metadata Documents (nécessite d'héberger un
  document de métadonnées public), callbacks MRTR. La détection d'issuer ne
  se déclenche qu'aux initiations avec découverte fraîche (le cache
  `oauth_metadata` court-circuite la découverte — limite documentée).

## Amendement 2026-10-13 — un serveur qui ne répond pas n'est plus réessayé à chaque tour

Mesuré : un serveur MCP personnel injoignable ne posait aucune pause. Chaque tour
rouvrait une connexion vers lui, serveur après serveur, chacune jusqu'à son délai.
La personne attendait donc des serveurs déjà connus pour être hors service.

Un échec de découverte pose désormais une pause dans Redis, partagée par tous les
workers (famille `mcp:failure`, portée `USER_RUNTIME` : une remise à zéro de la
conversation ne la lève pas). Elle dure `MCP_USER_FAILURE_PAUSE_BASE_SECONDS`, double
à chaque échec consécutif et plafonne à `MCP_USER_FAILURE_PAUSE_MAX_SECONDS`. Le
compteur survit à la pause, sinon elle ne doublerait jamais. Le test manuel
(`force_refresh`) l'ignore, et toute découverte réussie l'efface, comme toute
modification, bascule ou réautorisation du serveur (`disconnect` : une nouvelle
configuration a droit à un nouvel essai). Un refus de quota
garde sa propre pause, déclarée par le fournisseur, et ne compte pas comme un échec.
Un serveur en pause est sauté avec une ligne `info`, sans trace. Si Redis est
injoignable, rien n'est mis en pause.

Gardes : `tests/unit/infrastructure/mcp/test_failure_pause.py`, la branche calme de
`test_user_context.py` et, sur Redis réel, `tests/integration/test_mcp_server_failure_pause.py`.

## Amendement 2026-11-18 — un serveur d'autorisation qui répond sur un autre hôte

Mesuré en production : un serveur MCP dont le document de ressource protégée nommait
l'apex comme serveur d'autorisation, où chaque adresse (métadonnées, enregistrement du
client, point de jeton) répondait `308` vers `www`. Le flux ne suivait aucune redirection
et lisait tout sauf `200` comme « absent » : découverte, enregistrement, échange du code et
rafraîchissement étaient impossibles. Le journal ne disait que `ValueError`, levé depuis
sept endroits, et il a fallu rejouer la découverte dans le conteneur pour savoir lequel.
L'écran, lui, affichait « Failed to fetch ».

Trois décisions.

1. **Une porte pour toute requête vers un serveur d'autorisation**
   (`infrastructure/mcp/oauth_transport.send_following_redirects`). Elle suit une
   redirection à la main, jamais par le client : chaque saut passe le contrôle d'adresse
   (HTTPS, hôte public) AVANT d'être contacté ; le nombre de sauts est borné
   (`MCP_OAUTH_MAX_REDIRECTS`) ; une requête qui porte un corps n'est renvoyée que sur 307
   ou 308, jamais réécrite en `GET` ; des métadonnées atteintes sur un AUTRE hôte ne sont
   retenues que si leur `issuer` est celui demandé (RFC 8414 §3.3). Les adresses stockées
   restent celles que le serveur a publiées : le rafraîchissement y est lié. La connexion
   MCP elle-même garde sa règle, plus stricte : elle ne quitte jamais l'origine du point
   d'accès enregistré. Les SDK de référence suivent toute redirection ; LIA reste plus
   strict qu'eux.
2. **La personne est informée.** Un saut qui change d'hôte est relevé au DÉMARRAGE de
   l'autorisation (découverte et enregistrement), et seulement pour un document que le flux
   utilise : un document de découverte qui ne porte pas ce que le flux lit est écarté, avec
   sa redirection (`infrastructure/mcp/oauth_discovery_documents.py`). Il est conservé avec
   la découverte mise en cache (`oauth_metadata.redirections`), servi dans
   `oauth_redirections` et dit sur la carte du serveur, comme sur la surface de lecture de
   l'assistant. Les sauts suivis plus tard (échange du code, rafraîchissement) obéissent aux
   mêmes règles et sont journalisés par leurs hôtes, sans être stockés.
3. **Un refus se nomme, et ne répond plus 502.** Le flux lève
   `MCPOAuthFlowError(MCPOAuthFailure)` ; la porte d'autorisation répond un code stable
   (`user_mcp/authorization_errors.py`) que la page traduit dans les six langues, sur les
   deux surfaces qui démarrent une autorisation (la carte du serveur dans les réglages, la
   carte d'autorisation que l'assistant montre dans le chat), et le journal porte la
   raison. Le 502 d'avant n'atteignait pas la page en production : le tunnel le comptait à
   son départ, le navigateur recevait un 503 illisible. `BadGatewayError` (ADR-124), qui
   n'avait que cet appelant, est supprimée.

Défaut antérieur corrigé au passage : une liste `authorization_servers` vide levait
`IndexError`, lu comme un échec inconnu ; un document qui ne nomme aucun serveur utilisable est
désormais écarté comme les autres, et la découverte passe à sa stratégie suivante.

Pour rester sous les plafonds, `oauth_flow.py` cède deux modules cohérents :
`oauth_issuer.py` (les deux contrôles de l'émetteur, RFC 8414 §3.3 et RFC 9207) et
`oauth_discovery_documents.py` ; `initiate_flow` passe de 26 à 11 de complexité.

Non retenu : restreindre les sauts au jumeau `www`/apex. Les métadonnées laissent déjà le
serveur nommer l'hôte de son choix pour chaque point d'accès ; borner davantage la cible
d'une redirection ne protégerait de rien que le contrôle d'adresse ne couvre.

Limite connue : les autres réponses 502 et 504 de l'API (boîte à outils, bibliothèque de
compétences, partage par e-mail, comptes rendus, voix, Drive, et le statut d'un
fournisseur que `ConnectorAPIError` retransmet tel quel) subissent le même remplacement en
production. Leur migration est un chantier à part, à décider.

Limite connue à cette date, fermée par l'amendement du 2026-11-21 ci-dessous : la pile OAuth MCP vérifie une adresse, puis la
laisse résoudre de nouveau par le client ; elle n'est pas épinglée sur l'adresse vue par le
contrôle comme les trois lecteurs d'[ADR-326](ADR-326-Linear-Flatteners-And-Pinned-Fetches.md).
Tout y est en HTTPS avec vérification du certificat : un nom qui bascule vers une adresse
interne entre le contrôle et la requête n'y obtient qu'une poignée de main TLS qui échoue,
aucune requête n'y part. L'épingler est un chantier à part.

Gardes : `tests/unit/infrastructure/mcp/test_oauth_transport.py` (la porte, et aucun client
de la pile MCP qui suive seul une redirection), `test_oauth_flow_redirects.py` (le flux, sur
un réseau scénarisé), `tests/unit/domains/user_mcp/test_auth_refresh_redirects.py`,
`test_authorization_owner.py` (chaque raison, aucun 502 ni 504),
`test_oauth_failure_web_contract.py` (le vocabulaire de la page est celui de l'API), et côté
web `lib/__tests__/mcp-oauth-failure.test.ts`,
`components/chat/__tests__/ApplicationPersonalMCPOAuthCard.test.tsx` et le parcours navigateur
`e2e/smoke/application-personal-mcp-oauth.spec.ts` (un démarrage refusé dit sa raison).

## Amendement 2026-11-20 — un 401 que rien ne peut renouveler demande la personne

Mesuré en production du 17 au 20/11 : le serveur MCP de Dropbox a répondu 401 à chacune des
106 requêtes de LIA en sept jours, sans qu'aucun rafraîchissement soit tenté. Le serveur
d'autorisation de Dropbox ne délivre de jeton de rafraîchissement qu'avec son paramètre
propre `token_access_type=offline` (il n'annonce pas `offline_access`), et les identifiants
stockés n'en avaient pas : `MCPOAuth2Auth` ne rafraîchissait qu'en présence d'un jeton de
rafraîchissement et, sinon, rendait le 401 en silence. Le serveur restait « actif », chaque
revalidation échouait, ses outils restaient offerts à chaque tour, et la personne n'était
jamais invitée à le reconnecter. Un 401 sans jeton de rafraîchissement utilisable passe
désormais le serveur en `auth_required` par la persistance gardée (comme un refus
`invalid_grant`) quand l'un de deux faits le dit : l'expiration enregistrée du jeton est
passée (`expires_at`, le cas de Dropbox), ou le serveur le déclare invalide
(`WWW-Authenticate: Bearer error="invalid_token"`, RFC 6750 §3.1). Un 401 nu sur un
jeton encore dans sa durée de vie peut être une panne passagère du serveur : il est
journalisé (`mcp_oauth_bearer_refused_without_refresh_token`, `requires_person=false`)
sans demander de reconnexion (revue à froid du 20/11). La réauthentification depuis les
réglages remet le serveur `active`. Demander l'accès hors ligne au serveur d'autorisation
de Dropbox reste une capacité à décider.

## Amendment 2026-11-21 — OAuth connects to the address that passed validation

The owner approved this transport change during the adversarial review, with compatibility
qualification. The existing cross-host redirect policy remains unchanged: bounded hops,
HTTPS and public addresses, POST bodies preserved only on 307/308, issuer checks retained.
No migration or credential format change is required.

`infrastructure/mcp/oauth_http.PinnedOAuthClient` is the sending boundary for discovery,
registration, code exchange and refresh, including the unauthenticated and heuristic probes.
It uses `validate_url` and the existing `pinned_stream`: the connection addresses an IP from
the validation result; Host and TLS SNI retain the logical hostname. A changed DNS answer
cannot move that connection to an address the check did not see. The earlier admission checks
remain; no reduction in DNS lookup count is claimed.

The OAuth wrapper owns one `PinnedAsyncClient`, shared with the other public URL readers.
HTTPX retains logical URLs for cookies and proxy/NO_PROXY selection. Only its transport
substitutes the checked address. Pools are partitioned by logical origin, so hosts sharing
an IP cannot reuse each other's authenticated TLS session. HTTPcore's network backend
preserves the origin's TLS name through CONNECT; an HTTPS proxy independently verifies
its own hostname before the origin is authenticated. Certificate verification stays enabled.

Forms and JSON use HTTPX's native encoders. Decoded responses are bounded while streaming
by `MCP_OAUTH_MAX_RESPONSE_BYTES`. Cancellation and read failure close streams; unknown
token-exchange outcomes are not replayed. The shared ASCII-cookie sanitizer also runs
before HTTPX constructs `next_request`, which happens even with redirect following disabled.
Cookies that a header can carry retain their native hostname/path/secure scope.

**Owner-approved extension (2026-11-21).** Native tests first reproduced both cross-origin
TLS session reuse and the installed HTTPcore CONNECT hostname mismatch, consistent with the
[upstream proxy report](https://github.com/encode/httpcore/discussions/938). The owner approved
extending the shared transport instead of deferring pinning. The implementation reuses
HTTPX's encoding/proxy selection and HTTPcore's network backend. Its access to the adapter's
owned pool and initialization hooks is version-specific and covered by native compatibility
tests; both dependencies are explicitly pinned in the dependency manifest.

The retained origin cache and concurrent requests use the caller's HTTPX limits. Each
retained origin keeps at most one idle connection; concurrent streams retain their own
connections until closure. This bounds idle resources but can require fresh connections
after a concurrent burst to the same origin. No additional provider HTTP request is introduced.
The native test corpus covers direct TLS, HTTP and HTTPS CONNECT, proxy authentication,
NO_PROXY, same-origin reuse, wrong-certificate refusal, cancellation and pool-slot ownership.
Global current-snapshot gates and deployed-provider qualification remain separate; no real
external authorization grant was exercised by these hermetic tests.

Alternative rejected by the owner: retain hostname-based connections with the DNS gap stated.
Restricting redirects to apex/www was not introduced; it would change the accepted OAuth offer.

Evidence lives in `tests/unit/infrastructure/mcp/test_oauth_pinned_requests.py`,
`test_oauth_http.py`, `test_oauth_tls.py`, `test_oauth_flow_redirects.py`, and
`tests/unit/domains/user_mcp/test_auth_refresh_redirects.py`: address/Host/SNI identity,
IDNA and non-default ports, form bytes, same-host cookies and cross-host isolation on a shared
IP, private/empty DNS refusal, compressed-body boundaries, cancellation, and no replay after a
lost answer. These complement the existing flow, refresh and application-authorization tests;
they do not prove a real authorization grant with every external provider.

## Amendment 2026-11-25 — an authorization asks what the resource declares, and what the vendor requires

**Measured** (production read-only, the vendors' public documents, 2026-11-25): Dropbox's
protected resource (`/.well-known/oauth-protected-resource/mcp`, RFC 9728) declares 9 scopes;
its authorization server `https://www.dropbox.com` (RFC 8414) publishes 39, among them
`files.permanent_delete` and team administration (`members.delete`, `team_data.*`). LIA asked
for the 39: the discovery kept only the server the resource document named, and the request
fell back on the server's whole list. Dropbox granted 6, all read scopes, and issued no refresh
token: its guide requires `token_access_type=offline` on the authorization URL, which LIA never
sent, so every sign-in expired after 4 hours and the server fell to `auth_required`.

**Decision.**
1. ONE selection rule (`infrastructure/mcp/oauth_scopes.py`), the MCP authorization spec's:
   the person's scopes verbatim, else the challenge's `scope`, else the resource's
   `scopes_supported`, else the authorization server's, else none. Rungs 2-4 are held equal to
   the reference SDK (`mcp` 2.2.0, `get_client_metadata_scopes`) by a parity test. A rung that
   answers stops the descent even when empty. Every value is reduced to RFC 6749 scope tokens.
2. A discovered selection asks for `offline_access`, with `prompt=consent` (OpenID Connect
   Core §11), when the authorization server publishes it (SEP-2207); the person's own scopes
   are never added to.
3. What an authorization server requires beyond OAuth is DECLARED by its exact issuer
   (`infrastructure/mcp/oauth_vendor_parameters.py`: parameters, reason, source, measurement
   date) and added where the request has no such key, never over a protocol parameter. First
   entry: Dropbox, `token_access_type=offline`.
4. The dynamic registration announces the selected scope; it no longer sends `"scope": ""`.
5. The resource's scopes and the challenge's scope are cached with the discovery
   (`resource_scopes_supported`, `challenged_scope`), read back from our own cache only: an
   authorization server's document never speaks for the resource. A cache written before this
   amendment is refreshed by a new discovery, never read as "no scope".

**Effect on the known catalogue** (`task mcp:known-servers:check`, 2026-11-25): Todoist 40 → 1
scope, Dropbox 39 → 9 (plus `token_access_type`), Linear 4 → 2, Notion 2 → 1; Asana, Calendly and
Canva, which publish no server list, now ask their resource's 1, 3 and 16 scopes instead of
none; a server whose resource declares nothing keeps its server's list. A connection already
made keeps its token until its next authorization.

**Not proven here**: a real Dropbox sign-in. LIA is not among the five clients Dropbox lists for
dynamic registration; whether its dynamically registered client receives the write scopes and
a refresh token is measured at the owner's next reconnection. Without a refresh token, the
documented path is the person's own Dropbox application (scoped access, the resource's
permissions, LIA's callback), which the form already accepts.

Evidence: `tests/unit/infrastructure/mcp/test_oauth_scopes.py`,
`test_oauth_flow_scopes.py` (Dropbox's measured documents through the real pinned client),
`test_oauth_vendor_parameters.py`.
