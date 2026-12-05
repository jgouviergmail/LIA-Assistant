# SECURITY.md

**Documentation Technique - LIA**
**Version**: 1.4
**Dernière mise à jour**: 2026-07-28
**Statut**: ✅ Production-Ready

---

## Table des matières

1. [Vue d'ensemble](#vue-densemble)
2. [Architecture de sécurité](#architecture-de-sécurité)
3. [Authentification et autorisation](#authentification-et-autorisation)
4. [Protection des données sensibles](#protection-des-données-sensibles)
5. [Rate Limiting et prévention des abus](#rate-limiting-et-prévention-des-abus)
6. [Middleware de sécurité](#middleware-de-sécurité)
7. [Gestion des exceptions sécurisée](#gestion-des-exceptions-sécurisée)
8. [Conformité OWASP 2024](#conformité-owasp-2024)
9. [Conformité GDPR](#conformité-gdpr)
10. [Configuration sécurisée](#configuration-sécurisée)
11. [Exemples pratiques](#exemples-pratiques)
12. [Testing et validation](#testing-et-validation)
13. [Troubleshooting](#troubleshooting)
14. [Prompt Injection Prevention](#prompt-injection-prevention-content-provenance)
15. [MCP (Model Context Protocol) Security](#mcp-model-context-protocol-security)
16. [Ressources](#ressources)

---

## Vue d'ensemble

### Objectifs de sécurité

Le système de sécurité de LIA vise à :

1. **Protéger les données utilisateur** : authentification robuste, chiffrement des secrets stockés et contrôles contribuant à la protection des données
2. **Prévenir les attaques courantes** : OWASP Top 10 (XSS, CSRF, injection, etc.)
3. **Assurer la traçabilité** : Logging sécurisé avec PII filtering, audit trails
4. **Limiter les abus** : Rate limiting multi-niveaux (HTTP + Tool-level)
5. **Maintenir la disponibilité** : Protection DDoS, timeouts, circuit breakers

### Principes de sécurité appliqués

```python
"""
Principes de sécurité (OWASP/NIST)

1. Defense in Depth (Défense en profondeur)
   - Multiples couches de sécurité (auth, rate limiting, validation)
   - Redondance des contrôles

2. Least Privilege (Moindre privilège)
   - Utilisateurs : permissions minimales par défaut
   - Services : accès restreint aux ressources nécessaires

3. Fail Securely (Échec sécurisé)
   - Rate limiting : fail open avec logging (disponibilité)
   - Validation : fail closed avec erreur 400 (sécurité)

4. Don't Trust Input (Ne jamais faire confiance aux entrées)
   - Validation Pydantic sur toutes les entrées
   - Sanitization des données avant stockage/affichage

5. Security by Default (Sécurité par défaut)
   - HTTPS obligatoire en production
   - Cookies HttpOnly, Secure, SameSite=Lax
   - Rate limiting activé par défaut
"""
```

### Architecture globale

```mermaid
graph TB
    subgraph "Client Layer"
        Browser[Browser/Mobile]
    end

    subgraph "Edge Layer"
        Nginx[Nginx Reverse Proxy]
        RateLimit1[HTTP Rate Limiting]
    end

    subgraph "Application Layer"
        Middleware[Security Middleware]
        Auth[Authentication Layer]
        API[FastAPI Application]
    end

    subgraph "Security Controls"
        CORS[CORS Protection]
        CSRF[CSRF Protection]
        XSS[XSS Prevention]
        PII[PII Filtering]
        RateLimit2[Tool Rate Limiting]
    end

    subgraph "Data Layer"
        Redis[(Redis Sessions)]
        PostgreSQL[(PostgreSQL Users)]
        Secrets[Secrets Management]
    end

    subgraph "Monitoring"
        Logs[Structured Logs]
        Metrics[Prometheus Metrics]
        Alerts[AlertManager]
    end

    Browser --> Nginx
    Nginx --> RateLimit1
    RateLimit1 --> Middleware
    Middleware --> CORS
    Middleware --> CSRF
    Middleware --> XSS
    Middleware --> Auth
    Auth --> API
    API --> RateLimit2
    API --> PII

    Auth --> Redis
    Auth --> PostgreSQL
    API --> Secrets

    Middleware --> Logs
    RateLimit1 --> Metrics
    RateLimit2 --> Metrics
    Metrics --> Alerts

    style CORS fill:#90EE90
    style CSRF fill:#90EE90
    style XSS fill:#90EE90
    style PII fill:#FFD700
    style RateLimit1 fill:#FFB6C1
    style RateLimit2 fill:#FFB6C1
    style Auth fill:#87CEEB
```

---

## Architecture de sécurité

### 1. Modèle de menaces (Threat Model)

#### Menaces identifiées

```python
"""
STRIDE Threat Model pour LIA

S - Spoofing (Usurpation d'identité)
  ✅ Mitigation: BFF Pattern avec sessions HTTP-only
  ✅ Mitigation: OAuth 2.1 state parameter (CSRF protection)

T - Tampering (Altération de données)
  ✅ Mitigation: Validation Pydantic sur toutes les entrées
  ✅ Mitigation: HTTPS obligatoire en production

R - Repudiation (Répudiation)
  ✅ Mitigation: Structured logging avec PII filtering
  ✅ Mitigation: Audit trails pour actions sensibles

I - Information Disclosure (Divulgation d'informations)
  ✅ Mitigation: PII filtering automatique dans les logs
  ✅ Mitigation: Messages d'erreur génériques (OWASP enumeration prevention)

D - Denial of Service (Déni de service)
  ✅ Mitigation: Rate limiting HTTP (middleware global Redis)
  ✅ Mitigation: Rate limiting per-tool (sliding window)
  ✅ Mitigation: Timeouts sur tous les appels externes

E - Elevation of Privilege (Élévation de privilèges)
  ✅ Mitigation: Authorization checks sur toutes les routes sensibles
  ✅ Mitigation: Dependency injection avec get_current_user
"""
```

#### Matrice de risques

| Menace | Probabilité | Impact | Risque | Mitigation | Statut |
|--------|-------------|--------|--------|------------|--------|
| Credential Stuffing | Haute | Élevé | 🔴 Critique | Rate limiting login + MFA | ✅ |
| XSS (rendu LLM) | Moyenne | Élevé | 🟡 Moyen | Frontière `rehype-sanitize` sur le pipeline markdown du chat (ADR-093) + CSP backend + `urlTransform` + `escape_html` serveur | ✅ |
| CSRF | Moyenne | Élevé | 🟡 Moyen | SameSite cookies + state parameter | ✅ |
| SQL Injection | Faible | Élevé | 🟡 Moyen | SQLAlchemy ORM (parameterized queries) | ✅ |
| API Abuse | Haute | Moyen | 🟡 Moyen | Rate limiting multi-niveaux (par-IP réel via la chaîne proxy de confiance — ADR-093) | ✅ |
| IP Spoofing (rate-limit bypass) | Moyenne | Moyen | 🟡 Moyen | uvicorn `--proxy-headers` + ports loopback (XFF brut jamais lu par l'application) | ✅ |
| Prompt Injection (contenu tiers) | Moyenne | Élevé | 🟡 Moyen | Provenance portée par la donnée : chaque type de donnée classé (table de `trust.py`), défaut fermé, marquage sur les 3 surfaces atteignant le LLM + détection de 7 familles de motifs (ADR-167) | ✅ |
| Data Breach | Faible | Critique | 🟡 Moyen | Chiffrement des secrets, filtrage des journaux et procédure d'incident à organiser par l'opérateur | Contrôles techniques |

#### Chaîne proxy de confiance & frontière XSS (ADR-093, 2026-07)

- **Réseau** : en production, les ports API publiés (`8000`, `9091`) sont bindés sur `127.0.0.1` — cloudflared (systemd sur l'hôte) est l'unique point d'entrée public ; le trafic inter-conteneurs (SSR web → `http://api:8000`, scrape Prometheus → `api:9091`) passe par le réseau compose et n'est pas affecté. uvicorn tourne avec `--proxy-headers --forwarded-allow-ips="*"` : le `"*"` n'est sûr **que** grâce au binding loopback (tout pair pouvant atteindre le port est de confiance) — invariant couplé, ne modifier ni l'un ni l'autre isolément.
- **IP client** : `core/client_ip.py:resolve_client_ip` est l'unique source — plafond global, protection des scans, GeoIP, logs et rate limit auth. Il valide `CF-Connecting-IP`, transmis par Cloudflare, puis utilise le pair en son absence. Cette confiance dépend des ports API limités au loopback et du réseau Compose ; `X-Forwarded-For` ne sert pas d'identité applicative.
- **Rendu LLM** : le pipeline markdown du chat applique `rehypeRaw → rehypeSanitize → rehypeMathInText → rehypeKatex → rehypeTableLabels` (+ `rehypeSearchHighlight` pendant une recherche d'historique) avec un schéma audité (`apps/web/src/lib/markdown-sanitize-schema.ts`) — `script`/`iframe`/`form`/handlers supprimés, HTML légitime des cartes préservé ; les MCP/Skill Apps ne passent jamais par le markdown (sentinelle → widget iframe sandboxé). `rehypeMathInText` rend les formules `$…$`/`$$…$$` situées dans le HTML émis par l'assistant (que `remark-math` ne voit pas) : il ne lit que du texte déjà sanitizé et n'émet que des `<span>` à classe fixe, sans nouvelle surface XSS. `rehypeTableLabels` (cartes d'un tableau empilé sur écran étroit) n'écrit que des VALEURS d'attribut — le nom de la colonne (`data-label`, affiché par CSS `attr()`, donc comme texte) et des rôles ARIA fixes — calculées depuis ce même texte ; `rowspan`/`colspan` y sont bornés, une valeur hostile ne coûte rien. Toute nouvelle feature produisant du HTML doit étendre le schéma explicitement.
- **Données structurées SEO (JSON-LD)** (v1.21.14, CA-5) : les `<script type="application/ld+json">` sérialisent des champs compilés depuis le dépôt (questions FAQ, titres/extraits d'articles de blog). Tous passent par le helper unique `serializeJsonLd` (`apps/web/src/components/seo/JsonLd.tsx`), qui échappe chaque `<` en sa forme JSON `U+003C` — ainsi une séquence `</script>` dans un champ ne peut plus fermer la balise ni injecter de markup, tout en restant du JSON-LD valide et re-parseable. Un garde vitest systémique (`__tests__/JsonLd.test.tsx`) interdit tout `JSON.stringify` brut dans un `dangerouslySetInnerHTML` de script à travers `apps/web/src`.

### 2. Layers de sécurité

```mermaid
graph LR
    subgraph "Layer 1: Network"
        HTTPS[HTTPS/TLS 1.3]
        Firewall[Firewall Rules]
    end

    subgraph "Layer 2: Application"
        CORS[CORS Policy]
        RateLimit[Rate Limiting]
        Validation[Input Validation]
    end

    subgraph "Layer 3: Authentication"
        Sessions[Session Management]
        OAuth[OAuth 2.1]
        MFA[MFA Ready]
    end

    subgraph "Layer 4: Authorization"
        RBAC[Role-Based Access]
        ResourceOwner[Resource Ownership]
    end

    subgraph "Layer 5: Data"
        Encryption[Credential Encryption at Rest]
        PII[PII Protection]
        Backup[Backups - Operator Protection]
    end

    subgraph "Layer 6: Monitoring"
        Logging[Secure Logging]
        Alerting[Security Alerts]
        Audit[Audit Trails]
    end

    HTTPS --> CORS
    CORS --> Sessions
    Sessions --> RBAC
    RBAC --> Encryption
    Encryption --> Logging
```

---

## Authentification et autorisation

### 1. BFF Pattern (Backend-For-Frontend)

#### Architecture

Le système utilise le **BFF Pattern** avec sessions HTTP-only au lieu de JWT tokens pour une sécurité renforcée.

#### Session Rotation (PROD only)

En production, une **rotation de session** est effectuée après chaque login réussi pour prévenir les attaques de fixation de session :

```python
# apps/api/src/core/session_helpers.py

async def create_authenticated_session_with_cookie(
    response: Response,
    user_id: str,
    remember_me: bool = False,
    event_name: str = "session_created",
    extra_context: dict[str, Any] | None = None,
    old_session_id: str | None = None,  # Session rotation
) -> UserSession:
    """
    Create authenticated session and set HTTP-only cookie.

    Session Rotation (PROD only):
    - old_session_id: Previous session to invalidate
    - Prevents session fixation attacks
    - Logs rotation for audit trail
    """
    # Session rotation (PROD only): Invalidate old session before creating new one
    if old_session_id and settings.is_production:
        await session_store.delete_session(old_session_id)
        logger.info(
            "session_rotated",
            old_session_id=old_session_id,
            user_id=user_id,
            reason="login_security",
        )
    # ... create new session
```

**Pourquoi PROD only ?** En développement, la rotation peut interférer avec le debugging et les tests manuels.

```python
"""
Avantages du BFF Pattern vs JWT

Sécurité:
✅ Cookies HTTP-only : JavaScript ne peut pas accéder (XSS protection)
✅ SameSite=Lax : Réduit l'envoi du cookie entre sites et complète les contrôles CSRF
✅ Révocation instantanée : DELETE session dans Redis
✅ Pas de token leakage : Pas de localStorage/sessionStorage

GDPR:
✅ Data minimization : Session limitée à la référence user_id et aux métadonnées techniques, sans profil complet
✅ Right to erasure : Révocation de session et suppression des données actives du compte ; sauvegardes et diagnostics suivent leurs propres procédures

Performance:
✅ Redis GET (~0.1-0.5ms) + PostgreSQL SELECT (~0.3-0.5ms) = ~1ms overhead
✅ 90% moins de mémoire Redis vs sessions complètes
✅ Pas de signature cryptographique (JWT verification overhead)

Inconvénients:
❌ +1ms latency par requête authentifiée (acceptable)
❌ Nécessite Redis (dépendance infrastructure)
"""
```

#### Session Store : minimisation des données

```python
# apps/api/src/infrastructure/cache/session_store.py

class UserSession:
    """
    Minimal user session data structure supporting data minimization.

    Contains session identifiers and technical metadata, not a full user profile.
    A user reference remains account-linked data, not anonymous data.
    User data is fetched from database (PostgreSQL) on each request.

    Security & Privacy (2024 Best Practices):
    - OWASP: "Session IDs must never include sensitive information or PII"
    - GDPR Article 5: Data Minimization principle
    - BFF Pattern: Stateful sessions, not stateless JWT

    Storage:
        Redis key: "session:{session_id}"
        Redis value: {"user_id": "uuid", "remember_me": bool, "created_at": "iso"}

    Performance:
        Session check: ~0.1-0.5ms (Redis GET)
        User fetch: ~0.3-0.5ms (PostgreSQL SELECT with PRIMARY KEY index)
        Total overhead: ~0.5-1ms per authenticated request

    Trade-off:
        +0.5-1ms latency buys data minimization and Redis memory reduction
    """

    def __init__(
        self,
        session_id: str,
        user_id: str,
        remember_me: bool = False,
        created_at: datetime | None = None,
    ) -> None:
        self.session_id = session_id
        self.user_id = user_id  # ONLY user_id reference (not full User object)
        self.remember_me = remember_me  # Needed for TTL persistence
        self.created_at = created_at or datetime.now(UTC)

    def to_dict(self) -> dict[str, Any]:
        """Convert session to minimal dictionary for Redis storage."""
        return {
            "user_id": str(self.user_id),  # Convert UUID to string for JSON
            "remember_me": self.remember_me,
            "created_at": self.created_at.isoformat(),
        }


class SessionStore:
    """
    Session store for BFF pattern with reduced account-linked data.

    Features:
    - Minimal sessions (user reference and technical metadata, no full profile)
    - User session index for O(1) logout-all
    - Automatic TTL synchronization with cookies
    - PostgreSQL as single source of truth
    """

    def __init__(self, redis: Redis) -> None:
        self.redis = redis
        self.session_prefix = "session:"
        self.user_sessions_prefix = "user_sessions:"

    async def create_session(
        self,
        user_id: str,
        remember_me: bool = False,
    ) -> UserSession:
        """
        Create new session with automatic TTL and user index.

        Args:
            user_id: User UUID
            remember_me: If True, use extended TTL (30 days vs 7 days)

        Returns:
            UserSession with generated session_id

        Implementation:
        1. Generate secure session_id (UUID4)
        2. Create minimal session (user_id + remember_me + created_at)
        3. Store in Redis with TTL
        4. Add to user session index (for logout-all)
        """
        session_id = str(uuid4())
        session = UserSession(
            session_id=session_id,
            user_id=user_id,
            remember_me=remember_me,
        )

        # Calculate TTL based on remember_me
        ttl = (
            settings.session_cookie_max_age_remember
            if remember_me
            else settings.session_cookie_max_age
        )

        # Store session in Redis with TTL
        session_key = f"{self.session_prefix}{session_id}"
        await self.redis.setex(
            session_key,
            ttl,
            json.dumps(session.to_dict()),
        )

        # Add to user session index (SADD + EXPIRE for cleanup)
        user_sessions_key = f"{self.user_sessions_prefix}{user_id}"
        await self.redis.sadd(user_sessions_key, session_id)
        await self.redis.expire(user_sessions_key, ttl)

        logger.info(
            "session_created",
            session_id=session_id,
            user_id=user_id,
            remember_me=remember_me,
            ttl_days=ttl / 86400,
        )

        return session
```

#### Dependencies FastAPI (Authentication)

```python
# apps/api/src/core/session_dependencies.py

async def get_current_session(
    lia_session: Annotated[str | None, Cookie()] = None,
    session_store: SessionStore = Depends(get_session_store),
    db: AsyncSession = Depends(get_db),
) -> User:
    """
    Get current user from session cookie (GDPR/OWASP compliant).

    BFF Pattern with minimal sessions:
    1. Validates session_id in Redis (minimal: user_id + remember_me)
    2. Fetches User from PostgreSQL (single source of truth)
    3. Returns User object (not UserSession - architectural change)

    Performance:
        - Redis GET: ~0.1-0.5ms (session validation)
        - PostgreSQL SELECT: ~0.3-0.5ms (optimized query, no JOINs)
        - Total: ~0.5-1ms per authenticated request

    Args:
        lia_session: Session ID from HTTP-only cookie
        session_store: SessionStore dependency
        db: Database session dependency (NEW)

    Returns:
        User object (ORM model) - CHANGED from UserSession

    Raises:
        HTTPException: 401 if not authenticated or user not found/inactive

    Breaking Change:
        Previously returned UserSession, now returns User.
        Callers must update: session.user_id → user.id, session.email → user.email
    """
    if not lia_session:
        logger.debug("authentication_required_no_cookie")
        raise_user_not_authenticated()

    # Step 1: Validate minimal session in Redis
    session = await session_store.get_session(lia_session)

    if not session:
        raise_session_invalid()

    # Step 2: Fetch User from PostgreSQL (single source of truth)
    user_repo = UserRepository(db)
    user = await user_repo.get_user_minimal_for_session(UUID(session.user_id))

    if not user:
        # Orphan session (user deleted or deactivated) - cleanup
        await session_store.delete_session(session.session_id)
        logger.warning(
            "orphan_session_deleted",
            session_id=session.session_id,
            user_id=session.user_id,
        )
        raise_session_invalid()

    logger.debug(
        "session_authenticated_user_fetched",
        session_id=session.session_id,
        user_id=str(user.id),
        email=user.email,
        is_verified=user.is_verified,
        is_superuser=user.is_superuser,
    )

    return user


async def get_current_active_session(
    user: User = Depends(get_current_session),
) -> User:
    """
    Get current active user (requires user to be active).

    Note:
        With optimized query (get_user_minimal_for_session), inactive users
        are already filtered at DB level. This check is defensive/redundant.
    """
    if not user.is_active:
        raise_user_inactive(user.id)

    return user


async def get_current_verified_session(
    user: User = Depends(get_current_active_session),
) -> User:
    """Get current verified user (requires email verification)."""
    if not user.is_verified:
        raise_user_not_verified(user.id)

    return user


async def get_current_superuser_session(
    user: User = Depends(get_current_active_session),
) -> User:
    """Get current superuser (requires admin role)."""
    if not user.is_superuser:
        raise_admin_required(user.id)

    return user
```

### 1 bis. Bot check at the password doors (ADR-364)

Quand l'opérateur l'active (`TURNSTILE_ENABLED`, ses propres clés), l'inscription, la
connexion par mot de passe et la demande de réinitialisation exigent le jeton d'un widget
Cloudflare Turnstile, que le serveur fait valider (`domains/auth/turnstile_gate.py`) après
le limiteur par IP. Si Cloudflare ne donne aucune réponse exploitable, seule la connexion
passe ; un jeton refusé l'est partout. Détails :
[ADR-364](../architecture/ADR-364-Turnstile-Bot-Check-On-The-Password-Doors.md) et
[AUTHENTICATION.md](AUTHENTICATION.md).

### 2. JTI Single-Use Tokens (PROD only)

En production, les tokens de vérification d'email et de réinitialisation de mot de passe utilisent un **JTI (JWT ID) unique** pour garantir qu'ils ne peuvent être utilisés qu'une seule fois.

#### Principe

```
Token Generation (create_verification_token / create_password_reset_token):
┌─────────────────────────────────────────────────────────────────┐
│  JWT Payload:                                                    │
│    - sub: email                                                  │
│    - type: "email_verification" | "password_reset"               │
│    - exp: expiration timestamp                                   │
│    - iat: issued at timestamp                                    │
│    - jti: UUID (PROD only) ← Unique identifier for single-use    │
│    - uid, pfp: account id + password fingerprint                 │
│      (password_reset only, ADR-363)                              │
└─────────────────────────────────────────────────────────────────┘

Token Verification (verify_single_use_token):
┌─────────────────────────────────────────────────────────────────┐
│  1. Verify JWT signature + expiration                            │
│  2. Check token type matches expected                            │
│  3. Check JTI not in Redis blacklist (PROD only)                 │
│  4. If valid: proceed with action                                │
│  5. After success: add JTI to Redis blacklist (PROD only)        │
└─────────────────────────────────────────────────────────────────┘
```

Un jeton de réinitialisation porte en plus `uid` et `pfp`, que `reset_password` confronte au
compte trouvé par l'adresse (`reset_token_matches_account`, ADR-363) — dans tous les
environnements : un mot de passe changé depuis l'émission retire le lien, même sans la liste JTI.

#### Implémentation

```python
# apps/api/src/core/security/utils.py

async def verify_single_use_token(
    token: str,
    expected_type: str,
) -> tuple[dict[str, Any], str | None]:
    """
    Verify a single-use token (email verification or password reset).

    Combines token verification + JTI reuse check (PROD only).
    DRY helper to eliminate duplication in verify_email and reset_password.

    Returns:
        Tuple of (payload, jti) where jti may be None in dev

    Raises:
        AuthenticationError: If token is invalid, expired, or already used (PROD)
    """
    payload = verify_token(token)

    if not payload or payload.get("type") != expected_type:
        raise_token_invalid(f"{expected_type.replace('_', ' ')} token")

    # JTI single-use check (PROD only)
    jti = payload.get("jti")
    if jti and await is_token_used(jti):
        logger.warning(f"{expected_type}_token_reused", jti=jti)
        raise_token_already_used(expected_type)

    return payload, jti


async def is_token_used(jti: str) -> bool:
    """Check if a token JTI has already been used (PROD only)."""
    if not settings.is_production:
        return False  # Disabled in dev for easier testing

    redis = await get_redis_session()
    key = f"{JTI_BLACKLIST_REDIS_PREFIX}{jti}"
    return await redis.exists(key) > 0


async def mark_token_used(jti: str, token_type: str = "unknown") -> None:
    """Mark a token JTI as used (blacklist it) - PROD only."""
    if not settings.is_production:
        return  # No-op in dev

    redis = await get_redis_session()
    key = f"{JTI_BLACKLIST_REDIS_PREFIX}{jti}"
    await redis.setex(key, JTI_BLACKLIST_TTL_SECONDS, "1")
```

#### Constants

```python
# apps/api/src/core/constants.py

# JTI (JWT ID) Blacklist for single-use tokens (PROD only)
# Prevents token reuse attacks on email verification and password reset
JTI_BLACKLIST_REDIS_PREFIX = "jti:used:"
JTI_BLACKLIST_TTL_SECONDS = 25 * 60 * 60  # 25 hours (24h token + 1h buffer)
```

#### Sécurité

| Attaque | Protection |
|---------|------------|
| **Token Replay** | JTI blacklist empêche réutilisation |
| **Token Sharing** | Premier usage invalide le token |
| **Brute Force** | Rate limiting sur endpoints |

**Pourquoi PROD only ?** En développement, pouvoir réutiliser les tokens facilite les tests manuels et le debugging.

### 3. Hashing de mots de passe (Bcrypt)

```python
# apps/api/src/core/security/utils.py

from passlib.context import CryptContext

# Bcrypt configuration (OWASP recommended rounds: 12-14)
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def get_password_hash(password: str) -> str:
    """
    Hash a password using bcrypt.

    Security:
    - Bcrypt rounds: 12 (OWASP recommended, ~100-200ms on modern CPU)
    - Automatic salt generation
    - Resistant to rainbow tables and brute force

    Args:
        password: Plain text password

    Returns:
        Bcrypt hashed password (60 chars)

    Example:
        >>> hashed = get_password_hash("MySecurePassword123!")
        >>> len(hashed)
        60
        >>> hashed.startswith("$2b$")
        True
    """
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    Verify a password against its bcrypt hash.

    Security:
    - Constant-time comparison (timing attack resistant)
    - Automatic algorithm detection (bcrypt version)

    Args:
        plain_password: Password to verify
        hashed_password: Bcrypt hash from database

    Returns:
        True if password matches, False otherwise

    Example:
        >>> hashed = get_password_hash("password123")
        >>> verify_password("password123", hashed)
        True
        >>> verify_password("wrongpassword", hashed)
        False
    """
    return pwd_context.verify(plain_password, hashed_password)
```

### 3. OAuth 2.1 avec Google

#### Flow sécurisé

```mermaid
sequenceDiagram
    participant User
    participant Frontend
    participant API
    participant Redis
    participant Google
    participant PostgreSQL

    Note over User,PostgreSQL: OAuth 2.1 Authorization Code Flow with PKCE

    User->>Frontend: Click "Sign in with Google"
    Frontend->>API: GET /auth/google/authorize
    API->>Redis: Store state (CSRF protection)
    API-->>Frontend: Redirect to Google

    Frontend->>Google: Authorization request (state + code_challenge)
    Google-->>User: Login & consent
    User->>Google: Approve
    Google-->>Frontend: Redirect with code + state

    Frontend->>API: GET /auth/google/callback?code=xxx&state=yyy
    API->>Redis: Verify state (CSRF check)
    API->>Google: Exchange code for tokens (code_verifier)
    Google-->>API: Access token + ID token

    API->>Google: GET /userinfo (access token)
    Google-->>API: User profile

    API->>PostgreSQL: Get or create user
    PostgreSQL-->>API: User entity

    API->>Redis: Create session (user_id only)
    API-->>Frontend: Set-Cookie (HttpOnly, Secure, SameSite)
    Frontend-->>User: Logged in
```

#### Code complet annoté

```python
# apps/api/src/core/oauth/providers/google.py

from typing import Any

import httpx
import structlog
from fastapi import HTTPException, status

from src.core.config import settings
from src.core.exceptions import raise_oauth_flow_failed

logger = structlog.get_logger(__name__)


class GoogleOAuthProvider:
    """
    Google OAuth 2.1 provider with PKCE support.

    Security features:
    - State parameter for CSRF protection
    - PKCE (Proof Key for Code Exchange) for authorization code flow
    - Encrypted OAuth credential storage in PostgreSQL
    - Automatic token refresh

    References:
    - OAuth 2.1: https://oauth.net/2.1/
    - Google OAuth: https://developers.google.com/identity/protocols/oauth2
    """

    AUTHORIZATION_URL = "https://accounts.google.com/o/oauth2/v2/auth"
    TOKEN_URL = "https://oauth2.googleapis.com/token"
    USERINFO_URL = "https://www.googleapis.com/oauth2/v3/userinfo"

    SCOPES = [
        "openid",
        "email",
        "profile",
        "https://www.googleapis.com/auth/contacts.readonly",
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/calendar.readonly",
    ]

    def __init__(self) -> None:
        self.client_id = settings.google_client_id
        self.client_secret = settings.google_client_secret
        self.redirect_uri = settings.google_redirect_uri

    def get_authorization_url(self, state: str) -> str:
        """
        Generate Google OAuth authorization URL with state parameter.

        Security:
        - state: CSRF protection (stored in Redis, validated in callback)
        - access_type=offline: Get refresh token for long-lived access
        - prompt=consent: Force consent screen (required for refresh token)

        Args:
            state: CSRF token (UUID, stored in Redis)

        Returns:
            Full authorization URL to redirect user to

        Example:
            >>> provider = GoogleOAuthProvider()
            >>> state = str(uuid4())
            >>> url = provider.get_authorization_url(state)
            >>> assert "state=" + state in url
        """
        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": " ".join(self.SCOPES),
            "state": state,
            "access_type": "offline",  # Get refresh token
            "prompt": "consent",  # Force consent screen
        }

        query_string = "&".join(f"{k}={v}" for k, v in params.items())
        url = f"{self.AUTHORIZATION_URL}?{query_string}"

        logger.debug(
            "oauth_authorization_url_generated",
            provider="google",
            state=state[:8],  # Log prefix only for security
        )

        return url

    async def exchange_code_for_tokens(
        self,
        code: str,
    ) -> dict[str, Any]:
        """
        Exchange authorization code for access/refresh tokens.

        Security:
        - Validates code with Google (one-time use only)
        - Returns access_token, refresh_token, id_token
        - Tokens stored encrypted in database

        Args:
            code: Authorization code from callback

        Returns:
            Token response with access_token, refresh_token, expires_in

        Raises:
            HTTPException: 503 if token exchange fails
        """
        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": self.redirect_uri,
        }

        try:
            async with httpx.AsyncClient(timeout=settings.http_timeout_token) as client:
                response = await client.post(self.TOKEN_URL, data=data)
                response.raise_for_status()

            tokens = response.json()

            logger.info(
                "oauth_tokens_exchanged",
                provider="google",
                has_refresh_token=bool(tokens.get("refresh_token")),
                expires_in=tokens.get("expires_in"),
            )

            return tokens

        except httpx.HTTPStatusError as e:
            logger.error(
                "oauth_token_exchange_failed",
                provider="google",
                status_code=e.response.status_code,
                error=e.response.text,
            )
            raise_oauth_flow_failed("google", str(e))

    async def get_user_info(self, access_token: str) -> dict[str, Any]:
        """
        Fetch user profile from Google using access token.

        Returns:
            User profile with id, email, name, picture
        """
        headers = {"Authorization": f"Bearer {access_token}"}

        try:
            async with httpx.AsyncClient(
                timeout=settings.http_timeout_external_api
            ) as client:
                response = await client.get(self.USERINFO_URL, headers=headers)
                response.raise_for_status()

            user_info = response.json()

            logger.info(
                "oauth_user_info_fetched",
                provider="google",
                user_id=user_info.get("sub")[:8],  # Log prefix only
                email_domain=user_info.get("email", "").split("@")[-1],
            )

            return user_info

        except httpx.HTTPStatusError as e:
            logger.error(
                "oauth_user_info_failed",
                provider="google",
                status_code=e.response.status_code,
                error=e.response.text,
            )
            raise_oauth_flow_failed("google", str(e))
```

---

## Protection des données sensibles

### 1. Filtrage des informations personnelles dans les journaux structurés

Les processeurs des journaux structurés masquent les champs sensibles et motifs personnels reconnus. Ce filtrage réduit l'exposition ; il ne garantit pas l'anonymisation de toute donnée et ne s'applique pas automatiquement aux entrées et sorties conservées par les traces LLM facultatives. L'accès et la conservation de chaque stockage de diagnostic restent à configurer.

```python
# apps/api/src/infrastructure/observability/pii_filter.py

"""
PII (Personally Identifiable Information) filtering for structured logs.

This module provides processors for structlog to automatically detect and redact
sensitive personal information in supported log fields and patterns. This is a
data-protection control, not a guarantee of anonymity or GDPR compliance.

Features:
- Email address detection and pseudonymization (SHA-256 hash)
- Phone number detection and masking
- Credit card number detection and masking
- SSN, passport, driver license detection
- Generic token/secret detection
- Configurable field-based filtering
- Hybrid approach: field-based + pattern-based detection

Industry Standards Used:
- Email: RFC 5322 simplified pattern
- Credit Cards: Luhn algorithm compatible (Visa, MC, Amex)
- Phones: Conservative international format (+country code required)
- Tokens: Stripe, GitHub, JWT patterns
"""

import hashlib
import re
from typing import Any

# Sensitive field names to always redact (exact match, case-insensitive)
SENSITIVE_FIELD_NAMES = {
    "password",
    "hashed_password",
    "secret",
    "api_key",
    "apikey",
    "token",
    "access_token",
    "refresh_token",
    "auth_token",
    "bearer",
    "authorization",
    "cookie",
    "session",
    "session_id",
    "csrf",
    "private_key",
    "credit_card",
    "card_number",
    "cvv",
    "ssn",
    "social_security",
}

# PII field names that should be pseudonymized (not fully redacted)
PII_FIELD_NAMES = {
    "email",
    "e_mail",
    "email_address",
    "user_email",
}

# Regex patterns for PII detection (using industry-standard patterns)

# Email pattern (RFC 5322 simplified)
EMAIL_PATTERN = re.compile(
    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b",
    re.IGNORECASE,
)

# Phone pattern: Conservative approach - only match clear phone number formats
PHONE_PATTERN = re.compile(
    r"\+\d{1,3}[\s.-]?\d{1,4}[\s.-]?\d{1,4}[\s.-]?\d{1,4}[\s.-]?\d{1,4}",
)

# Credit card pattern (Luhn algorithm compatible)
CREDIT_CARD_PATTERN = re.compile(
    r"\b(?:\d{4}[-\s]?){3}\d{4}\b",
)

# Generic token/API key pattern
TOKEN_PATTERN = re.compile(
    r"\b[A-Za-z0-9]{8,}_[A-Za-z0-9_-]{24,}\b|"  # Typical token format
    r"\bsk_(?:live|test)_[A-Za-z0-9]{24,}\b|"  # Stripe keys
    r"\bgh[ps]_[A-Za-z0-9]{36,}\b"  # GitHub tokens
)


def pseudonymize_email(email: str) -> str:
    """
    Pseudonymize an email address using SHA-256 hash.

    Pseudonymization allows for consistent identification (same email = same hash)
    while protecting the actual email address. This is reversible if needed with
    a secure mapping table, unlike full anonymization.

    Args:
        email: Email address to pseudonymize

    Returns:
        SHA-256 hash of the email (first 16 characters for readability)

    Example:
        >>> pseudonymize_email("user@example.com")
        "email_hash_a1b2c3d4e5f6g7h8"
    """
    email_hash = hashlib.sha256(email.encode("utf-8")).hexdigest()[:16]
    return f"email_hash_{email_hash}"


def mask_phone(phone: str) -> str:
    """
    Mask a phone number, keeping only the last 4 digits.

    Example:
        >>> mask_phone("+1 (555) 123-4567")
        "***-***-4567"
    """
    digits = re.sub(r"\D", "", phone)
    if len(digits) >= 4:
        return f"***-***-{digits[-4:]}"
    return "***-***-****"


def sanitize_dict(data: dict[str, Any]) -> dict[str, Any]:
    """
    Recursively sanitize a dictionary using field-based detection.

    This function uses a conservative **field-based approach** to avoid false positives:
    1. Redacts values for known sensitive field names (passwords, tokens, secrets)
    2. Pseudonymizes PII field names (emails → hash)
    3. Masks phone field names (phones → last 4 digits)
    4. Recursively processes nested dictionaries and lists
    5. Sanitizes string values for pattern-based PII detection (emails, tokens)

    This hybrid approach (field names + patterns) provides the best balance
    between security and avoiding false positives.
    """
    sanitized: dict[str, Any] = {}

    for key, value in data.items():
        key_lower = key.lower()

        # Check if field name is sensitive (case-insensitive)
        if key_lower in SENSITIVE_FIELD_NAMES:
            sanitized[key] = "[REDACTED]"
            continue

        # Check if field is a known PII field (email)
        if key_lower in PII_FIELD_NAMES and isinstance(value, str):
            sanitized[key] = pseudonymize_email(value)
            continue

        # Check if field is a known phone field
        if key_lower in PHONE_FIELD_NAMES and isinstance(value, str):
            sanitized[key] = mask_phone(value)
            continue

        # Recursively sanitize nested structures
        if isinstance(value, dict):
            sanitized[key] = sanitize_dict(value)
        elif isinstance(value, list):
            sanitized_list: list[Any] = [
                (
                    sanitize_dict(item)
                    if isinstance(item, dict)
                    else sanitize_string(item) if isinstance(item, str) else item
                )
                for item in value
            ]
            sanitized[key] = sanitized_list
        elif isinstance(value, str):
            # Sanitize string values for PII patterns
            sanitized[key] = sanitize_string(value)
        else:
            sanitized[key] = value

    return sanitized


def add_pii_filter(logger: Any, method_name: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    """
    Structlog processor to filter PII from log events.

    Example log transformation:
        Input:
            {
                "event": "user_login",
                "email": "user@example.com",
                "password": "secret123",
                "phone": "+1-555-123-4567"
            }

        Output:
            {
                "event": "user_login",
                "email": "email_hash_a1b2c3d4e5f6g7h8",
                "password": "[REDACTED]",
                "phone": "***-***-4567"
            }
    """
    return sanitize_dict(event_dict)
```

### 2. Encryption des secrets (Fernet)

```python
# apps/api/src/core/security/utils.py

from cryptography.fernet import Fernet

from src.core.config import settings


def get_fernet() -> Fernet:
    """
    Get Fernet cipher instance for symmetric encryption.

    Security:
    - Fernet uses AES-128-CBC + HMAC-SHA256
    - Automatic timestamp verification (prevents replay attacks)
    - Keys must be 32 URL-safe base64-encoded bytes

    Returns:
        Fernet cipher instance

    Usage:
        >>> fernet = get_fernet()
        >>> encrypted = fernet.encrypt(b"sensitive data")
        >>> decrypted = fernet.decrypt(encrypted)
    """
    return Fernet(settings.fernet_key.encode())


def encrypt_token(token: str) -> str:
    """
    Encrypt OAuth tokens or secrets using Fernet.

    Args:
        token: Plain text token to encrypt

    Returns:
        Encrypted token (base64-encoded)

    Example:
        >>> encrypted = encrypt_token("ya29.a0AfH6SMBx...")
        >>> assert encrypted != "ya29.a0AfH6SMBx..."
        >>> decrypted = decrypt_token(encrypted)
        >>> assert decrypted == "ya29.a0AfH6SMBx..."
    """
    fernet = get_fernet()
    return fernet.encrypt(token.encode()).decode()


def decrypt_token(encrypted_token: str) -> str:
    """
    Decrypt OAuth tokens or secrets using Fernet.

    Args:
        encrypted_token: Encrypted token (base64-encoded)

    Returns:
        Plain text token

    Raises:
        InvalidToken: If token is corrupted or key is wrong
    """
    fernet = get_fernet()
    return fernet.decrypt(encrypted_token.encode()).decode()
```

### 3. Sauvegardes et durabilité des données (ADR-109)

La protection des données inclut leur durabilité : la base PostgreSQL de production est
sauvegardée automatiquement par un sidecar `pg_dump` (rotation quotidienne/hebdomadaire/mensuelle,
planification et rétention pilotées par `.env`, section `[88]`). Les dumps sont déposés dans un
répertoire dédié en `chmod 700` — ils restent sensibles : le chiffrement Fernet couvre les
colonnes explicitement chiffrées, pas le schéma ni les autres colonnes. Le dump complet
n'est pas chiffré par ce mécanisme ; sa protection et celle des copies hors site relèvent
de l'opérateur. La procédure de restauration est
**testée** (restauration dans un conteneur jetable + comparaison de schéma et de comptages via
`task backup:verify`). RPO ≤ 24 h (paramétrable). Procédures complètes :
[DATABASE_BACKUP_RESTORE.md](../runbooks/DATABASE_BACKUP_RESTORE.md).

---

## Rate Limiting et prévention des abus

### 1. HTTP Rate Limiting (middleware global, Redis)

Un plafond global s'applique à **toute requête HTTP** via `RateLimitMiddleware`
(`apps/api/src/core/middleware.py`), un middleware ASGI pur adossé au
`RedisRateLimiter` partagé — donc au **même budget pour les quatre workers
uvicorn**, contrairement à un compteur en mémoire.

```python
# apps/api/src/core/middleware.py (extrait)

class RateLimitMiddleware:
    """Plafond HTTP global, réellement appliqué (SEC-016)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.max_calls = settings.rate_limit_global_per_minute
        self.window_seconds = RATE_LIMIT_GLOBAL_WINDOW_SECONDS
        self.exempt_paths = RATE_LIMIT_GLOBAL_EXEMPT_PATHS
```

| Propriété | Choix | Raison |
|-----------|-------|--------|
| Clé | `http:global:{ip}` — `resolve_client_ip` | Un cookie ou le premier élément de `X-Forwarded-For` serait rotatable par le client qu'on cherche à borner |
| Plafond | `RATE_LIMIT_GLOBAL_PER_MINUTE` (300) | Calibré sur la mesure : pic réel de 67 req/min pour une session navigateur |
| Exemptions | `/health`, `/ready`, `/metrics`, en **égalité stricte** | Brider les sondes ferait redémarrer le conteneur au pire moment. La comparaison a été un `startswith` : `/healthz` ou `/metrics-flood` échappaient alors au plafond, ce qui en faisait un contournement trivial |
| Panne Redis | **fail-open**, compté (`http_rate_limit_degraded_total`) et alerté (`GlobalRateLimitDegraded`, noyau ADR-119) | Sur instance unique, échouer fermé transformerait une panne de cache en panne totale |
| SSE | Facturé une fois, à l'admission | Un flux accepté n'est jamais interrompu ensuite |

> **Historique.** Un `slowapi.Limiter` était construit avec `default_limits` et
> posé sur `app.state.limiter`, **sans middleware ni décorateur pour le
> consulter** : l'API annonçait un plafond qu'elle n'appliquait pas. L'objet et
> ses helpers ont été supprimés (ADR-149) plutôt que conservés sous perfusion de
> tests. Ce plafond global **ne remplace pas** les limites par endpoint
> (`auth/dependencies.py`), qui restent plus strictes.

### Protection des scans HTTP et traçabilité des refus

Décisions et alternatives : [bannissements API partagés dans Redis (ADR-353)](../architecture/ADR-353-API-HTTP-Scan-Bans-In-Shared-Redis.md)
et [IP canonique dans chaque HTTP 429 (ADR-354)](../architecture/ADR-354-Canonical-Client-IP-In-Every-HTTP-429.md).

`ScanProtectionMiddleware` (`apps/api/src/core/http_scan.py`) protège l'API
avec un état Redis partagé entre les workers. Une fenêtre compte les chemins
**distincts sans route reconnue** ayant répondu 404 ; une autre compte les 401
sur les soumissions POST de login et de vérification MFA. Les 404 d'une
ressource absente sur une route reconnue et les 401 de session absente ou expirée
ne produisent aucun signal de scan. Les sondes exactes, OPTIONS et les appels
internes ne peuvent pas être bannis.

Les seuils, fenêtres, durée de bannissement et délai Redis sont déclarés dans
`SecuritySettings`, sous `HTTP_SCAN_*` dans `.env.example`. Un script Lua
enregistre le signal et crée le bannissement atomiquement ; chaque clé expire.
Les requêtes refusées ne prolongent pas le bannissement. La réponse 429 conserve
`Retry-After`, la langue, l'identifiant de requête, CORS et les en-têtes de
sécurité. Une panne ou un dépassement du délai Redis laisse passer et incrémente
`http_scan_degraded_total`, sans fermer le pool partagé.

Les nouveaux bannissements produisent `http_scan_ip_banned`. **Toute réponse
HTTP 429** produit `request_completed` au niveau WARNING avec `status_code`,
`client_ip`, `method`, `path` et le `request_id` du contexte, même lorsque les
accès ordinaires restent au niveau DEBUG. Le chemin exclut la query string ;
aucun corps, cookie ou en-tête d'authentification n'est ajouté. L'IP reste un
champ JSON soumis à la rétention des logs, jamais un label Loki ou Prometheus.
Le journal du plafond global conserve aussi l'IP dans `global_rate_limit_exceeded`.

Un opérateur peut désactiver la protection via `HTTP_SCAN_PROTECTION_ENABLED`
et recréer l'API. Pour lever un bannissement précis sans purger Redis, supprimer
la seule clé `http:scan:{IP_CANONIQUE}:ban` dans la base de cache. Le port et le
nom de base doivent être ceux de l'instance ciblée ; aucune commande de purge
globale n'est nécessaire.

Cette protection native couvre l'API. Les pages servies seulement par Next.js
restent une surface distincte ; une règle Cloudflare est nécessaire pour un
filtrage à l'entrée de tous les hostnames. Fail2Ban SSH reste indépendant.

### 1 bis. Taille des corps de requête

`BodySizeLimitMiddleware` refuse un corps hors limite **avant** que le handler
ne le matérialise : sur la longueur déclarée quand elle est présente, sur les
octets comptés sinon (`Transfer-Encoding: chunked`). Le pic mémoire d'une
requête est ainsi fixé par la configuration et non par l'appelant — sur les
webhooks Telegram et téléphonie, cela se produit **avant l'authentification**.

Le plafond global (`MAX_REQUEST_BODY_BYTES`, 21 Mo) doit rester au-dessus du
plus gros upload légitime. Les deux plafonds d'upload étant configurables
jusqu'à 100 Mo, la cohérence est **assertée au démarrage** : `Settings` refuse
de se construire sur la contradiction plutôt que de livrer un 413 distant
qu'aucun log d'endpoint n'expliquerait.

### 2. Tool Rate Limiting (Per-User Sliding Window)

#### Architecture

```mermaid
graph TB
    subgraph "Tool Invocation"
        User[User Request]
        Agent[LangGraph Agent]
        RateCheck{Rate Limit<br/>Check}
    end

    subgraph "Rate Limit Tracker"
        Tracker[In-Memory Tracker]
        SlidingWindow[Sliding Window<br/>Algorithm]
    end

    subgraph "Decisions"
        Allow[Allow<br/>Execute Tool]
        Deny[Deny<br/>Return Error JSON]
    end

    subgraph "Metrics"
        Prometheus[Prometheus<br/>agent_tool_rate_limit_hits]
    end

    User --> Agent
    Agent --> RateCheck

    RateCheck --> Tracker
    Tracker --> SlidingWindow

    SlidingWindow -->|Within Limit| Allow
    SlidingWindow -->|Exceeded| Deny

    Deny --> Prometheus

    Allow --> User
    Deny --> User

    style Allow fill:#90EE90
    style Deny fill:#FFB6C1
    style RateCheck fill:#87CEEB
```

#### Code complet annoté

```python
# apps/api/src/domains/agents/utils/rate_limiting.py

"""
Tool rate limiting for LangGraph agents.

Provides decorators and utilities for rate limiting tool invocations to prevent
abuse and protect external APIs (Google Contacts, Gmail, Calendar, etc.).

Architecture (LangGraph v1.0.4 Best Practices):
    - Per-user rate limits (isolated by user_id)
    - Per-tool rate limits (different limits for different operations)
    - Sliding window algorithm (more accurate than fixed window)
    - Graceful degradation (returns error instead of exception)
    - Metrics integration (track rate limit hits)
    - Configuration via Settings (environment variables)
"""

import time
from collections import defaultdict
from collections.abc import Callable
from functools import wraps
from typing import Any

import structlog
from langchain.tools import ToolRuntime

from src.domains.agents.constants import (
    RATE_LIMIT_DEFAULT_READ_CALLS,
    RATE_LIMIT_DEFAULT_READ_WINDOW_SECONDS,
    RATE_LIMIT_SCOPE_USER,
)
from src.infrastructure.observability.metrics_agents import agent_tool_rate_limit_hits

logger = structlog.get_logger(__name__)


# In-memory rate limit tracking (per-tool, per-user)
# Structure: {(tool_name, user_id): [(timestamp1, timestamp2, ...)]}
_rate_limit_tracker: dict[tuple[str, str], list[float]] = defaultdict(list)


def rate_limit(
    max_calls: (
        int | Callable[[], int]
    ) = RATE_LIMIT_DEFAULT_READ_CALLS,  # 20 calls, or lambda for dynamic
    window_seconds: (
        int | Callable[[], int]
    ) = RATE_LIMIT_DEFAULT_READ_WINDOW_SECONDS,  # 60 seconds, or lambda
    scope: str = RATE_LIMIT_SCOPE_USER,  # "user"
    error_message: str | None = None,
) -> Callable:
    """
    Decorator for rate limiting tool invocations.

    Implements sliding window rate limiting with per-user isolation.
    When limit is exceeded, returns a JSON error message instead of executing the tool.

    Args:
        max_calls: Maximum number of calls allowed within the time window.
                  Can be an int or a Callable[[], int] (lambda) for dynamic settings.
                  Default: RATE_LIMIT_DEFAULT_READ_CALLS (20 calls).
        window_seconds: Time window in seconds for rate limiting.
                       Can be an int or a Callable[[], int] (lambda) for dynamic settings.
                       Default: RATE_LIMIT_DEFAULT_READ_WINDOW_SECONDS (60 seconds).
        scope: Rate limit scope - "user" (per-user limits) or "global" (shared).
               Default: RATE_LIMIT_SCOPE_USER ("user", recommended for security).
        error_message: Custom error message when rate limit exceeded.

    Best Practices:
        - Read operations: 10-20 calls/min (search, list, get)
        - Write operations: 5-10 calls/min (create, update, delete)
        - Expensive operations: 1-5 calls/5min (export, bulk operations)
        - Use scope="user" for security (prevents one user from blocking others)

    Error Response:
        When rate limit is exceeded, returns JSON:
        {
            "error": "rate_limit_exceeded",
            "message": "Too many requests. Please wait before trying again.",
            "retry_after_seconds": 45,
            "limit": "10 calls per 60 seconds"
        }

    Metrics:
        Tracks rate limit hits via Prometheus metric:
        - agent_tool_rate_limit_hits{tool_name, user_id_hash, scope}
    """

    def decorator(func: Callable) -> Callable:
        tool_name = func.__name__

        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            # Check if rate limiting is globally enabled
            from src.core.config import get_settings

            settings = get_settings()
            if not settings.rate_limit_enabled:
                # Rate limiting disabled - clear tracker and execute directly
                if _rate_limit_tracker:
                    _rate_limit_tracker.clear()
                    logger.debug("rate_limiting_disabled_cleared_tracker")
                return await func(*args, **kwargs)

            # Resolve max_calls and window_seconds if they are callables
            resolved_max_calls = max_calls() if callable(max_calls) else max_calls
            resolved_window_seconds = (
                window_seconds() if callable(window_seconds) else window_seconds
            )

            # Extract runtime parameter (ToolRuntime pattern)
            runtime: ToolRuntime | None = kwargs.get("runtime")

            if not runtime:
                # If runtime not available, skip rate limiting (fail open)
                logger.warning(
                    "rate_limit_no_runtime",
                    tool_name=tool_name,
                    message="ToolRuntime not found, skipping rate limit check",
                )
                return await func(*args, **kwargs)

            # Extract user_id from runtime.config
            user_id = (runtime.config.get("configurable") or {}).get("user_id")

            if not user_id:
                # If user_id not available, skip rate limiting (fail open)
                logger.warning(
                    "rate_limit_no_user_id",
                    tool_name=tool_name,
                    message="user_id not found in config, skipping rate limit check",
                )
                return await func(*args, **kwargs)

            # Determine rate limit key based on scope
            if scope == "user":
                limit_key = (tool_name, str(user_id))
            else:  # global scope
                limit_key = (tool_name, "__global__")

            # Get current timestamp
            now = time.time()

            # Get call history for this key
            call_history = _rate_limit_tracker[limit_key]

            # Remove calls outside the time window (sliding window)
            window_start = now - resolved_window_seconds
            call_history[:] = [ts for ts in call_history if ts > window_start]

            # Check if rate limit exceeded
            if len(call_history) >= resolved_max_calls:
                # Calculate retry_after (time until oldest call expires)
                oldest_call = call_history[0]
                retry_after_seconds = int(resolved_window_seconds - (now - oldest_call) + 1)

                # Track rate limit hit in metrics
                user_id_hash = str(hash(str(user_id)))[:8]
                agent_tool_rate_limit_hits.labels(
                    tool_name=tool_name,
                    user_id_hash=user_id_hash,
                    scope=scope,
                ).inc()

                # Log rate limit hit
                logger.warning(
                    "rate_limit_exceeded",
                    tool_name=tool_name,
                    user_id_preview=str(user_id)[:8],
                    max_calls=resolved_max_calls,
                    window_seconds=resolved_window_seconds,
                    retry_after_seconds=retry_after_seconds,
                    scope=scope,
                )

                # Return error message (graceful degradation)
                default_message = (
                    f"Limite de requêtes dépassée pour {tool_name}. "
                    f"Veuillez patienter {retry_after_seconds} secondes avant de réessayer."
                )

                import json

                return json.dumps(
                    {
                        "error": "rate_limit_exceeded",
                        "message": error_message or default_message,
                        "retry_after_seconds": retry_after_seconds,
                        "limit": f"{resolved_max_calls} calls per {resolved_window_seconds} seconds",
                        "tool_name": tool_name,
                    },
                    ensure_ascii=False,
                )

            # Rate limit not exceeded - record this call and execute
            call_history.append(now)

            # Execute the tool
            return await func(*args, **kwargs)

        return wrapper

    return decorator


def reset_rate_limits(tool_name: str | None = None, user_id: str | None = None) -> None:
    """
    Reset rate limits for debugging or admin operations.

    Warning:
        This function is intended for debugging and admin operations only.
        Do not expose this function to end users.
    """
    if tool_name is None and user_id is None:
        _rate_limit_tracker.clear()
        logger.info("rate_limits_reset_all")
    elif tool_name and user_id:
        limit_key = (tool_name, str(user_id))
        if limit_key in _rate_limit_tracker:
            del _rate_limit_tracker[limit_key]
            logger.info("rate_limit_reset", tool_name=tool_name, user_id_preview=str(user_id)[:8])
```

### 3. Per-User Usage Limits Enforcement (v1.9.0)

5-layer defense-in-depth enforcement for per-user token, message, and cost quotas:

| Layer | Location | Mechanism | Scope |
|-------|----------|-----------|-------|
| 0 | Chat Router | HTTP 429 before SSE stream | User chat messages |
| 1 | Agent Service | SSE error chunk | Scheduled actions |
| 2 | `invoke_with_instrumentation()` | Exception before LLM call | All background services |
| 3 | Proactive Runner | Skip user | Heartbeat, interests, journals |
| 4 | Direct `.ainvoke()` migration | Via Layer 2 | Reminders, voice |

- **Fail-open**: Redis/DB failure → user allowed (cost control, not security)
- **Cache**: Redis 60s TTL, invalidated after token persistence and admin updates
- **Admin kill switch**: `is_usage_blocked` flag with immediate effect
- **Auth**: User endpoint via `get_current_active_session`, admin endpoints via `get_current_superuser_session`

See: [ADR-060](../architecture/ADR-060-Usage-Limits.md), [USAGE_LIMITS.md](USAGE_LIMITS.md)

---

## Middleware de sécurité

### 1. Request ID Tracking

```python
# apps/api/src/core/middleware.py

class RequestIDMiddleware(BaseHTTPMiddleware):
    """
    Middleware to add unique request ID to each request.
    The request ID is propagated through logs and traces for correlation.
    """

    async def dispatch(
        self,
        request: Request,
        call_next: Callable,
    ) -> Response:
        # Generate or extract request ID
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())

        # Bind request ID to structlog context
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            request_id=request_id,
            path=request.url.path,
            method=request.method,
        )

        # Add request ID to request state for access in routes
        request.state.request_id = request_id

        # Process request
        response: Response = await call_next(request)

        # Add request ID to response headers
        response.headers["X-Request-ID"] = request_id

        return response
```

### 2. CORS Configuration

```python
# apps/api/src/core/middleware.py

def setup_middleware(app: FastAPI) -> None:
    """
    Configure all middleware for the application.
    """
    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,  # ["http://localhost:3000", ...]
        allow_credentials=True,  # Required for cookies
        allow_methods=["*"],  # GET, POST, PUT, DELETE, OPTIONS
        allow_headers=["*"],  # Content-Type, Authorization, X-Request-ID
        expose_headers=["X-Request-ID"],  # Expose request ID to frontend
    )
```

### 3. Error Handler Middleware

```python
# apps/api/src/core/middleware.py

class ErrorHandlerMiddleware(BaseHTTPMiddleware):
    """
    Global error handler middleware.
    Catches unhandled exceptions and returns structured error responses.
    """

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        try:
            response: Response = await call_next(request)
            return response
        except Exception as exc:
            logger.exception(
                "unhandled_exception",
                error=str(exc),
                path=request.url.path,
                method=request.method,
            )

            # Return structured error response
            return JSONResponse(
                status_code=500,
                content={
                    "error": "Internal server error",
                    "detail": str(exc) if settings.debug else "An unexpected error occurred",
                    "request_id": getattr(request.state, "request_id", None),
                },
            )
```

---

## Gestion des exceptions sécurisée

### 1. OWASP Enumeration Prevention

```python
# apps/api/src/core/exceptions.py

def raise_not_found_or_unauthorized(
    resource_type: str,
    resource_id: UUID | None = None,
) -> NoReturn:
    """
    Raise 404 error for both "not found" and "not authorized" cases.

    Security: Prevents user enumeration attacks by returning same error
    for both scenarios (OWASP recommendation).

    Use this when:
    - User tries to access another user's private resource
    - Resource doesn't exist

    Args:
        resource_type: Type of resource (user, connector, conversation)
        resource_id: Resource UUID (for audit logging only)

    Raises:
        ResourceNotFoundError: 404 Not Found

    Example:
        >>> # Instead of:
        >>> if not connector:
        >>>     raise_connector_not_found(connector_id)
        >>> if connector.user_id != current_user.id:
        >>>     raise_permission_denied()
        >>>
        >>> # Use this:
        >>> if not connector or connector.user_id != current_user.id:
        >>>     raise_not_found_or_unauthorized("connector", connector_id)
    """
    raise ResourceNotFoundError(
        resource_type=resource_type,
        resource_id=resource_id,
    )
```

### 2. Exception Classes avec Automatic Logging

```python
# apps/api/src/core/exceptions.py

class BaseAPIException(HTTPException):
    """
    Base exception class for all API exceptions.

    Provides automatic structured logging, i18n support, and Prometheus metrics.
    """

    def __init__(
        self,
        status_code: int,
        detail: str,
        log_level: str = "warning",
        log_event: str | None = None,
        **log_context: Any,
    ) -> None:
        """
        Initialize API exception with automatic logging and metrics.
        """
        super().__init__(status_code=status_code, detail=detail)

        # Automatic structured logging
        log_method = getattr(logger, log_level, logger.warning)
        log_method(log_event or detail.lower().replace(" ", "_"), **log_context)

        # METRICS: Track HTTP errors by status code and exception type
        from src.infrastructure.observability.metrics_errors import (
            http_client_errors_total,
            http_errors_total,
            http_server_errors_total,
        )

        exception_type = self.__class__.__name__
        endpoint = log_context.get("endpoint", "unknown")

        # Track general HTTP errors
        http_errors_total.labels(
            status_code=str(status_code),
            exception_type=exception_type,
            endpoint=endpoint,
        ).inc()

        # Track specific client/server error categories
        if 400 <= status_code < 500:
            # Client errors (4xx)
            error_type = self._classify_client_error(status_code, log_event)
            http_client_errors_total.labels(error_type=error_type).inc()

        elif 500 <= status_code < 600:
            # Server errors (5xx)
            error_type = self._classify_server_error(status_code, log_event)
            http_server_errors_total.labels(error_type=error_type).inc()
```

---

## Conformité OWASP 2024

### OWASP Top 10 Coverage

| # | Menace | Status | Mitigation | Documentation |
|---|--------|--------|------------|---------------|
| A01 | Broken Access Control | ✅ | Session-based auth + RBAC | [AUTHENTICATION.md](AUTHENTICATION.md) |
| A02 | Cryptographic Failures | ✅ | Bcrypt + Fernet + TLS 1.3 | Ce document |
| A03 | Injection | ✅ | SQLAlchemy ORM + Pydantic | [DATABASE_SCHEMA.md](./DATABASE_SCHEMA.md) |
| A04 | Insecure Design | ✅ | Threat modeling + Defense in depth | Ce document |
| A05 | Security Misconfiguration | ✅ | Secure defaults + env validation | [CONFIGURATION.md](../guides/GUIDE_CONFIG_ARCHITECTURE.md) |
| A06 | Vulnerable Components | ✅ | Dependabot + pip-audit sur lockfile (transitifs inclus) | [ADR-112](../architecture/ADR-112-Python-Dependency-Locking.md) |
| A07 | Authentication Failures | ✅ | BFF Pattern + rate limiting | [AUTHENTICATION.md](AUTHENTICATION.md) |
| A08 | Software/Data Integrity | ✅ | Lockfiles hash-vérifiés + SBOM + actions pinnées par SHA | [CI_CD.md](CI_CD.md) |
| A09 | Security Logging | ✅ | Structlog + PII filtering | [OBSERVABILITY_AGENTS.md](OBSERVABILITY_AGENTS.md) |
| A10 | SSRF | ✅ | Whitelist externe APIs + timeouts | Ce document |

### Détails par catégorie

#### A01: Broken Access Control

✅ **Mitigation implémentée**

```python
# apps/api/src/domains/conversations/router.py

@router.get("/{conversation_id}", response_model=ConversationWithMessages)
async def get_conversation(
    conversation_id: UUID,
    user: User = Depends(get_current_active_session),  # ✅ Auth required
    service: ConversationService = Depends(get_conversation_service),
) -> ConversationWithMessages:
    """
    Get conversation with messages.

    Security:
    - Requires authentication (get_current_active_session)
    - Checks resource ownership (conversation.user_id == user.id)
    - Returns 404 for both "not found" and "not authorized" (enumeration prevention)
    """
    conversation = await service.get_conversation_with_messages(conversation_id, user.id)

    # OWASP enumeration prevention: same error for not found + not authorized
    if not conversation or conversation.user_id != user.id:
        raise_not_found_or_unauthorized("conversation", conversation_id)

    return conversation
```

#### A02: Cryptographic Failures

✅ **Mitigation implémentée**

```python
"""
Cryptographic Standards Used

1. Password Hashing: Bcrypt
   - Algorithm: bcrypt (OWASP recommended)
   - Rounds: 12 (OWASP recommended, ~100-200ms)
   - Salt: Automatic generation per password

2. Token Encryption: Fernet (AES-128-CBC + HMAC-SHA256)
   - Use case: OAuth tokens, refresh tokens, API keys
   - Key: Generated Fernet key supplied by deployment configuration
   - Timestamp: Included in the token; expiry and replay prevention require separate controls

3. Transport Security: TLS 1.3
   - Minimum version: TLS 1.2 (deprecated soon)
   - Cipher suites: ECDHE-RSA-AES256-GCM-SHA384 (prioritized)
   - HSTS: Enforced in production (max-age=31536000)

4. Session Security: HTTP-only Cookies
   - HttpOnly flag: ✅ (prevents JavaScript from reading the session cookie)
   - Secure flag: ✅ (HTTPS only in production)
   - SameSite: Lax (limits cross-site cookie sending, alongside other CSRF controls)
   - Session ID: UUID4 (128-bit randomness)
"""
```

#### A03: Injection

✅ **Mitigation implémentée**

```python
"""
Injection Prevention

1. SQL Injection: SQLAlchemy ORM
   - Parameterized queries (automatic)
   - No raw SQL (except migrations)
   - Input validation via Pydantic

2. NoSQL Injection: N/A (PostgreSQL only)

3. Command Injection: N/A (no shell commands from user input)

4. LDAP Injection: N/A (no LDAP)

5. XPath Injection: N/A (no XML processing)
"""

# Example: SQLAlchemy prevents SQL injection
from sqlalchemy import select

# ✅ Safe: Parameterized query
query = select(User).where(User.email == user_email)
result = await db.execute(query)

# ❌ NEVER DO THIS: Raw SQL with string interpolation
# query = f"SELECT * FROM users WHERE email = '{user_email}'"  # SQL INJECTION!
```

---

## Conformité GDPR

### Principes appliqués

Ces références décrivent des contrôles techniques, pas une certification ni une
garantie de conformité de tout déploiement. Les obligations applicables et les
mesures organisationnelles restent à évaluer par l'opérateur de l'instance.

| Principe | Article | Implémentation | Status |
|----------|---------|----------------|--------|
| Data Minimization | Art. 5(1)(c) | Minimal sessions (user_id only) | ✅ |
| Purpose Limitation | Art. 5(1)(b) | Clear consent screens (OAuth) | ✅ |
| Storage Limitation | Art. 5(1)(e) | TTL des stockages éphémères et cycles de vie documentés des données durables | Selon le stockage et son exploitation |
| Confidentiality | Art. 32 | Fernet pour secrets et champs désignés ; HTTPS pour les accès externes ; connexions internes et sauvegardes selon déploiement | Contrôles techniques et exploitation |
| Right to Erasure | Art. 17 | Delete purge les contenus ; Erase retire la ligne du compte ; audits, diagnostics et sauvegardes ont leurs propres procédures | Capacités et responsabilités distinctes |
| Right to Access | Art. 15 | User consumption export (CSV), memories export (JSON) | ✅ |
| Data Portability | Art. 20 | `/api/v1/usage/export/*` — user exports own data (v1.9.1) | ✅ |
| Breach Notification | Art. 33 | Alertmanager fournit des alertes techniques ; évaluation de la violation et notification légale distinctes | Responsabilité de l'opérateur |

Une alerte Alertmanager ne qualifie pas une violation de données et ne notifie
pas l'autorité de contrôle. Selon l'[article 33 du RGPD](https://eur-lex.europa.eu/eli/reg/2016/679/oj/eng),
le responsable du traitement notifie une violation à l'autorité compétente sans
retard indu et, si possible, dans les 72 heures après en avoir pris connaissance,
sauf si elle est peu susceptible d'entraîner un risque pour les droits et libertés
des personnes. Le sous-traitant avertit le responsable du traitement sans retard
indu. L'opérateur doit organiser cette évaluation, les notifications requises et
la documentation des violations ; une surveillance technique ne les accomplit
pas à elle seule.

### Data Minimization (Art. 5)

```python
"""
GDPR Data Minimization - Session Example

❌ BAD: Full user object in session (legacy)
{
    "session_id": "abc123",
    "user_id": "uuid",
    "email": "user@example.com",  # PII
    "full_name": "John Doe",  # PII
    "picture_url": "https://...",  # PII
    "is_verified": true,
    "is_superuser": false,
    "timezone": "Europe/Paris",
    "language": "fr"
}
Storage: ~500 bytes/session × 10k users = 5MB
Data minimization: Full profile duplicated in session storage

✅ GOOD: Minimal session (current)
{
    "user_id": "uuid",  # Reference only
    "remember_me": false,
    "created_at": "2025-11-14T10:00:00Z"
}
Storage: ~100 bytes/session × 10k users = 1MB (80% reduction)
Data minimization: Reduced session data, PostgreSQL remains the profile authority

Performance: +0.5-1ms per request (PostgreSQL SELECT on PRIMARY KEY)
Trade-off: Acceptable latency buys data minimization and memory reduction
"""
```

### Right to Erasure (Art. 17)

Le parcours administratif distingue deux opérations après désactivation du compte :

- **Delete** : [AccountDeletionService](../../apps/api/src/domains/users/account_deletion_service.py)
  purge les contenus personnels couverts par son plan (conversations, souvenirs,
  documents, connecteurs, localisation, santé et registres associés), invalide les
  accès et conserve la ligne utilisateur, notamment nom et email, ainsi que les
  données de facturation pour le suivi du compte.
- **Erase** : [UserService.delete_user_gdpr](../../apps/api/src/domains/users/service.py)
  exige que cette purge ait eu lieu, puis retire la ligne utilisateur et les données
  liées par les cascades applicables. L'action produit aussi un journal d'audit ;
  celui-ci peut conserver des éléments d'identité. Cette suppression de ligne ne
  démontre donc pas l'effacement de toute copie dans les audits ou diagnostics.

Les points d'entrée et préconditions sont décrits dans le
[routeur utilisateurs](../../apps/api/src/domains/users/router.py).
Sauvegardes, journaux d'audit, diagnostics et données déjà transmises à un
prestataire suivent des procédures distinctes. L'opérateur doit fixer les durées
et motifs de conservation applicables, organiser les demandes d'effacement et
en vérifier le résultat. Ce parcours ne fournit ni une anonymisation automatique
des audits après un délai fixe, ni une durée légale universelle de conservation
des données de facturation.

---

## Configuration sécurisée

### 1. Environment Variables (12-Factor App)

```python
# apps/api/src/core/config/

class Settings(BaseSettings):
    """
    Application settings loaded from environment variables.
    All settings can be overridden via .env file or environment variables.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",  # Ignore unknown env vars (security)
        env_parse_none_str="null",  # Parse 'null' string as None
    )

    # Security
    secret_key: str = Field(
        ...,
        min_length=SECRET_KEY_MIN_LENGTH,  # 32 chars minimum
        description="Secret key for token signing (email verification, password reset)",
    )
    fernet_key: str = Field(
        ...,
        description="Fernet encryption key for sensitive data",
    )

    # Session Cookies (BFF Pattern)
    session_cookie_secure: bool = Field(
        default=False,  # Set to True in production with HTTPS
        description="Require HTTPS for session cookie",
    )
    session_cookie_httponly: bool = Field(
        default=True,
        description="HTTP-only flag preventing JavaScript access to the session cookie",
    )
    session_cookie_samesite: str = Field(
        default="lax",
        description="SameSite policy for session cookie (strict/lax/none)",
    )

    @field_validator("session_cookie_secure", mode="before")
    @classmethod
    def auto_secure_in_production(cls, v: Any, values: Any) -> bool:
        """
        Auto-enable secure cookies in production if not explicitly set.

        This ensures HTTPS-only cookies in production by default for security.
        """
        import os

        environment = os.getenv("ENVIRONMENT", "development").lower()

        if environment in ("production", "prod"):
            return SESSION_COOKIE_SECURE_PRODUCTION  # True

        return False  # Default for dev/staging
```

### 2. Secrets Management

```bash
# .env.example

# ============================================================================
# SECURITY - CRITICAL SECRETS
# ============================================================================

# SECRET_KEY: Used for JWT signing (email verification, password reset tokens)
# CRITICAL: Must be 32+ characters, cryptographically random
# Generate with: openssl rand -hex 32
SECRET_KEY=your-secret-key-here-min-32-chars

# FERNET_KEY: Used for symmetric encryption (OAuth tokens, API keys)
# CRITICAL: Must be 32 URL-safe base64-encoded bytes
# Generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
FERNET_KEY=your-fernet-key-here

# ============================================================================
# OAUTH - GOOGLE CREDENTIALS
# ============================================================================

GOOGLE_CLIENT_ID=your-google-client-id.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=your-google-client-secret
GOOGLE_REDIRECT_URI=http://localhost:8000/api/v1/auth/google/callback

# ============================================================================
# DATABASE - POSTGRESQL
# ============================================================================

DATABASE_URL=postgresql+asyncpg://lia:password@localhost:5432/lia_dev

# ============================================================================
# CACHE - REDIS
# ============================================================================

REDIS_URL=redis://localhost:6379
```

---

## Exemples pratiques

### Exemple 1: Login sécurisé avec rate limiting

```python
# apps/api/src/domains/auth/router.py

from src.core.middleware import RateLimitMiddleware

limiter = Limiter(key_func=get_remote_address)


@router.post("/login", response_model=UserResponse)
@limiter.limit("10/minute")  # ✅ Rate limiting: 10 attempts/min (brute force protection)
async def login(
    data: UserLoginRequest,
    response: Response,
    service: AuthService = Depends(get_auth_service),
) -> UserResponse:
    """
    Login with email and password.

    Security:
    - Rate limiting: 10 attempts/minute (prevents brute force)
    - Generic error messages (prevents user enumeration)
    - Bcrypt password verification (constant-time comparison)
    - HTTP-only session cookie (XSS protection)
    """
    # Authenticate user
    user = await service.authenticate(data.email, data.password)

    if not user:
        # Generic message (OWASP enumeration prevention)
        raise_invalid_credentials()

    # Create session with HTTP-only cookie
    await create_authenticated_session_with_cookie(
        response=response,
        user_id=str(user.id),
        remember_me=data.remember_me,
        event_name="user_logged_in_bff",
        extra_context={"email": user.email},
    )

    return UserResponse.model_validate(user)
```

### Exemple 2: Tool avec rate limiting per-user

```python
# apps/api/src/domains/agents/tools/google_contacts_tools.py

from src.domains.agents.utils.rate_limiting import rate_limit
from src.core.config import settings


@tool
@rate_limit(
    max_calls=lambda: settings.rate_limit_contacts_search_calls,  # 20 calls
    window_seconds=lambda: settings.rate_limit_contacts_search_window,  # 60 seconds
    scope="user",  # ✅ Per-user isolation (prevents one user from blocking others)
)
async def search_contacts_tool(
    query: str,
    max_results: int = 10,
    runtime: ToolRuntime = None,
) -> str:
    """
    Search contacts by query (rate limited: 20 calls/min per user).

    Security:
    - Per-user rate limiting (isolation)
    - Sliding window algorithm (accurate)
    - Graceful degradation (returns error JSON instead of exception)
    - Metrics tracking (Prometheus)
    """
    # Tool implementation
    pass
```

### Exemple 3: Validation d'entrées avec Pydantic

```python
# apps/api/src/domains/auth/schemas.py

from pydantic import BaseModel, EmailStr, Field, field_validator


class UserRegisterRequest(BaseModel):
    """
    User registration request with input validation.

    Security:
    - Email validation (RFC 5322)
    - Password complexity requirements (OWASP)
    - XSS prevention (HTML escaping)
    - SQL injection prevention (Pydantic → SQLAlchemy ORM)
    """

    email: EmailStr = Field(
        ...,
        description="User email address (must be valid format)",
    )

    password: str = Field(
        ...,
        min_length=8,
        max_length=128,
        description="Password (min 8 chars, max 128 chars)",
    )

    full_name: str | None = Field(
        default=None,
        max_length=255,
        description="Full name (optional)",
    )

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, v: str) -> str:
        """
        Validate password strength (OWASP requirements).

        Requirements:
        - Min 8 characters
        - At least 1 uppercase letter
        - At least 1 lowercase letter
        - At least 1 digit
        - At least 1 special character
        """
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")

        if not any(c.isupper() for c in v):
            raise ValueError("Password must contain at least 1 uppercase letter")

        if not any(c.islower() for c in v):
            raise ValueError("Password must contain at least 1 lowercase letter")

        if not any(c.isdigit() for c in v):
            raise ValueError("Password must contain at least 1 digit")

        if not any(c in "!@#$%^&*()_+-=[]{}|;:,.<>?" for c in v):
            raise ValueError("Password must contain at least 1 special character")

        return v
```

---

## Testing et validation

### 1. Tests de sécurité automatisés

```python
# apps/api/tests/unit/test_security.py

import pytest
from src.core.security import get_password_hash, verify_password


def test_password_hashing_bcrypt():
    """Test bcrypt password hashing."""
    password = "MySecurePassword123!"
    hashed = get_password_hash(password)

    # Verify format
    assert hashed.startswith("$2b$")  # Bcrypt prefix
    assert len(hashed) == 60  # Bcrypt length

    # Verify correct password
    assert verify_password(password, hashed) is True

    # Verify wrong password
    assert verify_password("WrongPassword", hashed) is False


def test_password_constant_time_comparison():
    """Test constant-time comparison (timing attack resistance)."""
    import time

    password = "MySecurePassword123!"
    hashed = get_password_hash(password)

    # Test with correct password (should take ~100-200ms)
    start = time.time()
    verify_password(password, hashed)
    duration_correct = time.time() - start

    # Test with wrong password (should take similar time)
    start = time.time()
    verify_password("WrongPassword", hashed)
    duration_wrong = time.time() - start

    # Timing should be similar (within 20% tolerance)
    assert abs(duration_correct - duration_wrong) < duration_correct * 0.2
```

### 2. Checklist de sécurité pré-production

```markdown
# Security Checklist - Production Deployment

## Configuration
- [ ] `SECRET_KEY` généré avec `openssl rand -hex 32`
- [ ] `FERNET_KEY` généré avec `Fernet.generate_key()`
- [ ] `SESSION_COOKIE_SECURE=True` (HTTPS only)
- [ ] `CORS_ORIGINS` restreint au frontend uniquement
- [ ] `DEBUG=False` en production
- [ ] `ENVIRONMENT=production`

## Authentication
- [ ] BFF Pattern activé (sessions HTTP-only)
- [ ] Session rotation après login (PROD only)
- [ ] JTI single-use tokens pour email verification et password reset (PROD only)
- [ ] Rate limiting login: 10 attempts/min
- [ ] Rate limiting registration: 5 attempts/min
- [ ] OAuth state validation activée
- [ ] Session TTL configuré (7 jours default, 30 jours remember_me)

## Rate Limiting
- [ ] HTTP rate limiting: 60 req/min par IP
- [ ] Tool rate limiting: 20 calls/min per user (read operations)
- [ ] Tool rate limiting: 5 calls/min per user (write operations)

## Encryption
- [ ] TLS 1.3 activé (Nginx)
- [ ] HSTS header configuré (max-age=31536000)
- [ ] PostgreSQL TLS activé
- [ ] Redis TLS activé (si production multi-zone)

## Monitoring
- [ ] PII filtering activé dans logs
- [ ] Alertes Prometheus configurées
- [ ] AlertManager notifications configurées
- [ ] Backup automatique PostgreSQL (chiffré)

## GDPR
- [ ] Minimal sessions (user_id only)
- [ ] Right to erasure implémenté
- [ ] Data export endpoints testés
- [ ] Consent screens OAuth validés

## Testing
- [ ] Tests de sécurité passés (pytest)
- [ ] Scan de vulnérabilités (Dependabot)
- [ ] Penetration testing (si applicable)
```

---

## Troubleshooting

### Problème 1: "Session invalid or expired"

**Symptôme** : Utilisateur déconnecté après rafraîchissement de page.

**Cause possible** :
- Cookie `lia_session` non envoyé par le navigateur
- Session expirée dans Redis (TTL dépassé)
- Domain mismatch entre cookie et frontend

**Solution** :

```python
# Vérifier la configuration du cookie
# apps/api/src/core/config/

session_cookie_domain: str | None = Field(
    default=None,  # ✅ None = current domain only (recommended)
    description="Domain for session cookie",
)

# Si multi-domain (ex: api.example.com + app.example.com)
# Utiliser .example.com (avec le point)
session_cookie_domain=".example.com"
```

### Problème 2: Rate limiting trop agressif

**Symptôme** : Utilisateurs légitimes bloqués par rate limiting.

**Cause** : Limites trop basses pour l'usage réel.

**Solution** :

```python
# Ajuster les limites dans .env

# HTTP Rate Limiting (global)
RATE_LIMIT_PER_MINUTE=120  # Augmenter de 60 à 120

# Tool Rate Limiting (outils de lecture, contacts compris)
RATE_LIMIT_DEFAULT_READ_CALLS=30  # Augmenter la limite
RATE_LIMIT_DEFAULT_READ_WINDOW=60  # Garder 60 secondes
```

### Problème 3: CORS errors dans le navigateur

**Symptôme** : Erreur CORS dans la console navigateur.

**Cause** : Frontend URL pas dans `CORS_ORIGINS`.

**Solution** :

```python
# apps/api/.env

CORS_ORIGINS=http://localhost:3000,https://app.example.com

# Vérifier la configuration
# apps/api/src/core/middleware.py

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,  # Liste des origines autorisées
    allow_credentials=True,  # ✅ Required for cookies
    allow_methods=["*"],
    allow_headers=["*"],
)
```

---

## Prompt Injection Prevention (Content Provenance)

> Protection against indirect prompt injection: third-party text must reach the
> LLM tagged as **data to analyse**, never as **instruction to follow**.

### Threat Model

Part of what LIA puts in its prompts is not written by its user: an email body,
an invitation description authored by its organiser, a fetched web page, a
place's editorial summary, an external MCP server's result. Any of them can
carry *"Ignore all previous instructions"* — or a role marker, an invisible
Unicode run, a hidden HTML comment — that the model might act on.

### Why per-tool wrapping was not enough (ADR-167)

The original mitigation wrapped content **tool by tool**. An exhaustive caller
search on 2026-07-27 invalidated that as a strategy:

1. **It forgets.** Covered: `browser_tools`, `web_fetch_tools`,
   `web_search_tools`. Not covered: `perplexity_tools`, `brave_tools` (the same
   content was wrapped through the aggregated path and bare through the direct
   one), `mcp_react_tools`, and `emails_tools` — whose docstring announces
   *"Always returns FULL email content (body, headers, attachments)"*.
2. **It is not the right surface.** Content reaches the LLM through two paths,
   and **neither is a tool**: `generate_data_for_filtering` builds the
   `{data_for_filtering}` block of the response prompt on **every** turn that
   produces data, in **both** execution modes; and the ReAct `Data:` block goes
   through the tool wrapper, not the tools themselves.

### Mitigation: provenance is a property of the data (ADR-167)

`domains/agents/data_registry/trust.py` classifies every `RegistryItemType`
value as `INTERNAL` or `EXTERNAL`, once, in a single table.

| Property | Behaviour |
|----------|-----------|
| **Fail-closed default** | An unknown or `None` item type resolves to `EXTERNAL` |
| **Boot-time completeness** | `assert_trust_registry_completeness()` refuses to boot on an unclassified type (ADR-085 doctrine) |
| **Coverage** | Every type whose payload can hold text written by someone other than the user or LIA is `EXTERNAL` — email, SMS, event, contact, calendar, task, file, place, Wikipedia, search results, web and browser pages, MCP results and apps, skill and page apps, tickets, weather, broadcasts, news articles, films and series; the table in `trust.py` is the count |

Marked surfaces:

| Surface | Marking |
|---------|---------|
| Pipeline `{data_for_filtering}` | `[EXT]` per item line + one legend explaining it |
| ReAct `Data:` block | Wrapped in `<external_content>` when any item is external |
| `recent_entities` context | Same marking (it reuses `generate_data_for_filtering`) |

### Detection, never sanitisation

`scan_injection_patterns()` recognises **seven families** across the six
application languages — `role_override`, `instruction_hijack`, `persona_switch`,
`data_exfiltration`, `tool_coercion`, `invisible_unicode`,
`hidden_html_directive` — and the content still reaches the model **unchanged**,
accompanied by a notice naming the family.

Sanitising was rejected on two grounds: it would rewrite an email the user may
legitimately want to read as-is, and it would grant a guarantee that the next
bypass would deny. Marking is honest about what it is — a label, not a filter.

| Measure | Description |
|---------|-------------|
| **Bounded scan** | First 20 000 characters only — an injection has to appear early enough to be read — and linear in them: the HTML comment family is one pass (its regex took 3 s on 20 000 characters of `<!--`, measured 2026-10-13) |
| **Read as a model reads** | Scanned on an NFKC + case-folded shadow (fullwidth `ＳＹＳＴＥＭ` is `SYSTEM` to a tokenizer); chat-template control tokens (ChatML, Llama 3, Gemma) count as role markers; Tag-block characters outside a subdivision flag count as invisible text and keep the warning level |
| **No content in logs** | The text is attacker-controlled *and* routinely holds the user's own data; only the family, the item type and the surface are recorded |
| **Metric** | `prompt_injection_patterns_total{family, item_type, surface}` |
| **Tag escaping** | Every bracket in content that would read as the wrapper's tag — whatever the case, blanks, fullwidth or small-form brackets, fullwidth letters or invisible characters — is written `&lt;` (the characters after each bracket are compared with the tag name one by one, NFKC-normalised, and the comparison stops at the first difference — linear in the content) |
| **URL attribute sanitization** | Quotes in `source_url` are escaped (`&quot;`) to prevent XML attribute injection |
| **Feature flag** | `EXTERNAL_CONTENT_WRAPPING_ENABLED` (default: `true`) — governs the tool-level wrapper only; provenance marking is unconditional |

### Implementation

- Trust registry: `src/domains/agents/data_registry/trust.py`
- Markers and detection: `src/domains/agents/utils/content_wrapper.py`
  (`wrap_external_content()`, `scan_injection_patterns()`, `injection_notice()`)
- Decision record: [ADR-167](../architecture/ADR-167-Content-Trust-Registry.md)
- Documentation: [WEB_FETCH.md](./WEB_FETCH.md#external-content-wrapping-f2)

---

## MCP (Model Context Protocol) Security

> Sécurité des serveurs MCP externes connectés par les utilisateurs (evolution F2/F2.1).
> Documentation complète : [MCP_INTEGRATION.md](MCP_INTEGRATION.md)

### Modèle de menaces MCP

Les serveurs MCP sont des **services externes non audités** connectés par les utilisateurs. Ils introduisent des vecteurs d'attaque spécifiques :

| Menace | Vecteur | Mitigation |
|--------|---------|-----------|
| **SSRF** | URL MCP pointant vers réseau interne | DNS resolution + IP blocklist (RFC 1918/6598/5737) |
| **Credential theft** | Interception credentials en transit | HTTPS-only (validé au niveau schema + runtime) |
| **Credential leak** | Credentials en clair en DB | Fernet encryption (`credentials_encrypted` JSONB) |
| **Rogue tool execution** | Serveur MCP malveillant retournant des données trompeuses | HITL configurable par serveur (`hitl_required`) |
| **Resource exhaustion** | Serveur MCP lent ou large payloads | Timeout per-server (5-120s) + rate limiting sliding window |
| **Token hijacking** | OAuth tokens MCP interceptés | Redis distributed locks pour refresh, auto-refresh on 401 |
| **Privilege escalation** | Serveur A accède aux credentials du serveur B | Isolation stricte par `user_id` + `server_id` |

### SSRF Prevention

L'infrastructure MCP implémente une prévention SSRF à deux niveaux dans `infrastructure/mcp/security.py` :

**Niveau 1 — Validation URL** (schema Pydantic) :
- HTTPS obligatoire (`field_validator` sur `UserMCPServerCreate` et `UserMCPServerUpdate`)
- Rejet des schémas non-HTTPS au niveau API

**Niveau 2 — DNS Resolution** (runtime, avant connexion) :
- Résolution DNS asynchrone (`loop.getaddrinfo()`) pour obtenir l'IP réelle
- Blocage des IP dans les ranges privés/réservés :

```python
# Ranges bloqués (infrastructure/mcp/security.py)
BLOCKED_RANGES = [
    "10.0.0.0/8",       # RFC 1918
    "172.16.0.0/12",     # RFC 1918
    "192.168.0.0/16",    # RFC 1918
    "127.0.0.0/8",       # Loopback
    "169.254.0.0/16",    # Link-local
    "100.64.0.0/10",     # CGNAT (RFC 6598)
    "::1/128",           # IPv6 loopback
    "fc00::/7",          # IPv6 ULA
    "fe80::/10",         # IPv6 link-local
]
```

- Detection IPv4-mapped IPv6 (`::ffff:127.0.0.1` → extrait et vérifie l'IPv4 sous-jacente)

### Credential Encryption

Les credentials MCP sont chiffrées avec **Fernet** (AES-128-CBC + HMAC-SHA256) :

```
User input (api_key, bearer_token, OAuth tokens)
    → JSON serialize
    → encrypt_data() (Fernet)
    → stored in user_mcp_servers.credentials_encrypted (BYTEA)
```

- Credentials jamais exposées en API response (`has_credentials: bool` uniquement)
- Metadata non-sensible exposée séparément (`header_name`, `has_oauth_credentials`)
- Décryptage uniquement au moment de la connexion MCP (pas de cache en mémoire)

### OAuth 2.1 pour MCP

L'authentification OAuth 2.1 MCP suit le flux RFC 8414 avec extensions :

| Étape | Sécurité |
|-------|---------|
| Discovery | 3 stratégies (RFC 8414, OpenID Connect, heuristic fallback) |
| Authorization | PKCE S256 obligatoire, state nonce single-use (Redis TTL 10min) |
| Token exchange | Guard explicite `access_token` manquant, `expires_at` timestamp absolu |
| Token refresh | Redis distributed lock (`mcp_oauth_refresh_lock:{server_id}`) pour éviter invalidation concurrente |
| Dynamic Client Registration | RFC 7591 avec SSRF validation sur `registration_endpoint` |

### Rate Limiting MCP

Rate limiting per-server avec fenêtre glissante Redis :

- Clé : `mcp_rate_limit:{server_id}:{tool_name}`
- Défaut : `MCP_RATE_LIMIT_CALLS=60` appels / `MCP_RATE_LIMIT_WINDOW_SECONDS=60` secondes
- Configurable via `.env` (global) ou per-server (`timeout_seconds`)

### User Isolation

L'isolation MCP per-user repose sur `ContextVar` :

- `user_mcp_tools_ctx: ContextVar[UserMCPToolsContext]` — défini par request dans le pipeline agent
- Chaque requête a ses propres tools MCP (découverts depuis les serveurs de l'utilisateur authentifié)
- Les singletons (`SmartCatalogueService`, `SmartPlannerService`) n'ont jamais accès aux tools d'un autre utilisateur
- L'executor résout les tools via le ContextVar en fallback (3 points d'injection dans `parallel_executor.py`)

### Configuration sécurité MCP

| Variable | Défaut | Description |
|----------|--------|-------------|
| `MCP_USER_ENABLED` | `false` | Feature flag — doit être activé explicitement |
| `MCP_HITL_REQUIRED` | `true` | HITL global pour appels MCP (override per-server) |
| `MCP_USER_MAX_SERVERS` | `10` | Limite serveurs par utilisateur |
| `MCP_USER_MAX_TOOLS_PER_SERVER` | `25` | Limite tools découverts par serveur |
| `MCP_DEFAULT_TIMEOUT_SECONDS` | `30` | Timeout par défaut (override per-server: 5-120s) |
| `MCP_RATE_LIMIT_CALLS` | `60` | Appels max par fenêtre glissante |

---

## Channels (Telegram) Security

> Sécurité du module multi-canal de messagerie externe (evolution F3).
> Documentation complète : [CHANNELS_INTEGRATION.md](CHANNELS_INTEGRATION.md)

### Modèle de menaces Channels

Les canaux de messagerie externes introduisent des vecteurs d'attaque spécifiques :

| Menace | Vecteur | Mitigation |
|--------|---------|-----------|
| **Webhook spoofing** | Faux webhook envoyé à l'endpoint `/channels/telegram/webhook` | Signature HMAC-SHA256 via `X-Telegram-Bot-Api-Secret-Token` |
| **Account takeover** | Liaison OTP brute-force | Rate limiting Redis (5 tentatives/5min), TTL 5min, single-use |
| **Replay attack** | Réutilisation d'un OTP valide | Single-use : supprimé de Redis immédiatement après vérification |
| **Unauthorized messaging** | Envoi depuis un chat_id non lié | Binding lookup obligatoire dans `ChannelMessageRouter` |
| **Voice DoS** | Message vocal très long pour surcharger STT | Limite durée (2 min max), taille fichier, rate limiting |
| **HITL callback forgery** | Fausse callback_data dans un inline button | Format `hitl:{action}:{conversation_id}` validé par `parse_hitl_callback_data()` |
| **Message flooding** | Spam depuis un compte Telegram lié | Rate limiting per-user Redis, lock concurrence par utilisateur |

### Webhook Signature Validation

```python
# infrastructure/channels/telegram/webhook_handler.py
def validate_webhook_signature(request_header: str, expected_secret: str) -> bool:
    """Compare X-Telegram-Bot-Api-Secret-Token with configured secret."""
    return hmac.compare_digest(request_header, expected_secret)
```

- Le `TELEGRAM_WEBHOOK_SECRET` est défini dans `.env` et transmis à Telegram lors du `set_webhook()`
- Telegram inclut ce secret dans chaque requête webhook via le header `X-Telegram-Bot-Api-Secret-Token`
- Comparaison timing-safe via `hmac.compare_digest()` pour prévenir les timing attacks

### OTP Anti-Brute-Force

Le flow OTP de liaison de compte utilise plusieurs couches de protection :

| Protection | Implémentation |
|-----------|---------------|
| TTL 5 minutes | `Redis SETEX` avec expiration automatique |
| Single-use | Suppression immédiate après vérification réussie |
| Rate limiting | Max 5 tentatives par chat_id / 5 minutes (Redis counter) |
| 6 digits aléatoires | `secrets.randbelow(900000) + 100000` (cryptographiquement sûr) |
| Binding unique | Contrainte DB `UNIQUE(user_id, channel_type)` + `UNIQUE(channel_type, channel_user_id)` |

### Per-User Concurrency Control

```python
# domains/channels/message_router.py — Redis lock
lock_key = f"channel_msg_lock:{binding.user_id}"
# Empêche le traitement concurrent de messages du même utilisateur
async with redis_lock(lock_key, timeout=CHANNEL_MESSAGE_LOCK_TIMEOUT):
    await handler.handle_inbound_message(...)
```

### Configuration sécurité Channels

| Variable | Défaut | Description |
|----------|--------|-------------|
| `CHANNELS_ENABLED` | `false` | Feature flag — doit être activé explicitement |
| `TELEGRAM_BOT_TOKEN` | — | Token secret du bot Telegram (obligatoire) |
| `TELEGRAM_WEBHOOK_SECRET` | — | Secret HMAC pour validation des webhooks |
| `TELEGRAM_WEBHOOK_URL` | — | URL publique HTTPS pour les webhooks |
| `CHANNEL_OTP_TTL_SECONDS` | `300` | Durée de vie OTP (5 min) |
| `CHANNEL_OTP_MAX_ATTEMPTS` | `5` | Max tentatives OTP par fenêtre |
| `CHANNEL_RATE_LIMIT_MESSAGES` | `30` | Messages max par fenêtre glissante |
| `CHANNEL_RATE_LIMIT_WINDOW_SECONDS` | `60` | Taille fenêtre rate limiting |

---

## Ressources

### Documentation interne

- [AUTHENTICATION.md](AUTHENTICATION.md) - BFF Pattern et sessions
- [MCP_INTEGRATION.md](MCP_INTEGRATION.md) - MCP (Model Context Protocol) intégration complète
- [CHANNELS_INTEGRATION.md](CHANNELS_INTEGRATION.md) - Canaux de messagerie externes (Telegram)
- [OBSERVABILITY_AGENTS.md](OBSERVABILITY_AGENTS.md) - PII filtering et logging
- [RATE_LIMITING.md](RATE_LIMITING.md) - Rate limiting multi-niveaux
- [DATABASE_SCHEMA.md](./DATABASE_SCHEMA.md) - Schéma base de données

### Standards et références

**OWASP**
- [OWASP Top 10 2024](https://owasp.org/Top10/)
- [OWASP Cheat Sheet Series](https://cheatsheetseries.owasp.org/)
- [OWASP Session Management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)

**GDPR**
- [GDPR Official Text](https://gdpr-info.eu/)
- [GDPR Article 5 (Data Minimization)](https://gdpr-info.eu/art-5-gdpr/)
- [GDPR Article 17 (Right to Erasure)](https://gdpr-info.eu/art-17-gdpr/)

**NIST**
- [NIST Digital Identity Guidelines](https://pages.nist.gov/800-63-3/)
- [NIST Cybersecurity Framework](https://www.nist.gov/cyberframework)

**OAuth / OIDC**
- [OAuth 2.1 Specification](https://oauth.net/2.1/)
- [OpenID Connect](https://openid.net/connect/)

### Outils de sécurité

```bash
# Audit de dépendances Python — sur le lockfile compilé, transitifs inclus (ADR-112)
task security:scan:backend          # pip-audit (version épinglée, isolé par uv) sur les trois lockfiles

# Audit de dépendances Node (bloquant en CI depuis 2026-07)
task security:scan:frontend         # pnpm audit --audit-level=high

# Ce que ces audits ne voient pas (avis publiés par le dépôt de chaque dépendance,
# fins de vie, registres, moteur du navigateur) — réseau, hebdomadaire et à chaque release (ADR-331)
task deps:watch

# SAST : assuré par CodeQL (security-and-quality + security-extended) sur chaque
# push et PR — voir .github/workflows/security.yml. `bandit` et `safety` ont été
# RETIRÉS des dépendances (2026-07-20) : jamais câblés, et redondants avec
# CodeQL (taint tracking inter-procédural) et pip-audit respectivement.
```

---

## Browser Automation Security (F7)

### Sandbox and Isolation
- Chromium runs with `--no-sandbox` (required in Docker — no user namespaces available)
- Isolation is provided by the Docker container itself
- With no sandbox, the engine's patch level is the barrier between a page and the API
  container: the images run Debian's `chromium` package, re-resolved at every build
  (ADR-059 amendment 2026-10-02), never a Chromium frozen in a Playwright release —
  Chrome ships every two weeks, and production ran a build four months out of support
  until this change
- Each user gets a separate `BrowserContext` (isolated cookies, storage, cache)

### SSRF Prevention
- URL validation reuses `validate_url()` from web_fetch (DNS resolution, private IP blocking)
- Blocked schemes: `file://`, `javascript:`, `data:`, `chrome://`, `about:`, `blob://`
- Request interception validates **every** request the page makes — redirects, sub-resources, iframes, workers, XHR and click-driven navigations — not only the URL the agent asked for. Each destination host is resolved behind a bounded LRU+TTL verdict cache (the check performs DNS, and a content-heavy page issues hundreds of requests), and any failure **aborts** instead of forwarding: a blocked sub-resource degrades a page, a forwarded one can reach an internal service.
- Enforcement is behind `BROWSER_SSRF_ENFORCE` and ships **report-only** (`browser_request_ssrf_report_only`): a real page also pulls CDNs, fonts and analytics, so the block rate is observed before it is trusted.

### Input Sanitization
- Fill values: control characters stripped, max length enforced (10,000 chars)
- Keyboard keys: whitelist-only (Enter, Tab, Escape, Arrow keys)
- No credential injection: agent prompt forbids entering credentials not provided by user

### Anti-Detection Trade-offs
- Standard Chrome User-Agent (not bot-identifying) — necessary for functional browsing
- `navigator.webdriver` flag removed — prevents basic bot detection
- These measures are for functionality, not for malicious scraping

### Resource Limits
- Global session coordination via Redis (prevents resource exhaustion)
- Memory monitoring on Linux (`/proc/{pid}/status`)
- Per-session navigation limits and idle timeout

### Content Wrapping
- All browser-extracted content wrapped in `<external_content>` markers
- `[UNTRUSTED EXTERNAL CONTENT]` warning for prompt injection prevention

## Backend HTTP Proxy & Connector SSRF Prevention

*(Added v1.11.3)*

Beyond MCP and browser tools, the backend exposes HTTP endpoints that fetch external resources on behalf of users. These endpoints require SSRF prevention:

### Profile Image Proxy (`/api/v1/auth/profile-image-proxy`)

Proxies Google profile images for COEP compatibility. Security layers:

1. **Pre-fetch hostname allowlist**: `ALLOWED_IMAGE_DOMAINS` frozenset (`lh3-6.googleusercontent.com`)
2. **HTTPS-only**: Rejects non-HTTPS schemes
3. **Post-redirect validation**: After following redirects, validates the final response URL hostname against the same allowlist. Prevents redirect-based SSRF where a whitelisted domain redirects to internal services.
4. **Authentication required**: `Depends(get_current_active_session)` — prevents unauthenticated abuse

### Philips Hue Bridge IP Validation

Hue bridge pairing/activation accepts a user-provided `bridge_ip`. Security layers:

1. **Pydantic `_HueBridgeIpValidatorMixin`**: Validates IP is a private IPv4 address (RFC 1918), rejects loopback (`127.0.0.0/8`), public IPs, and IPv6
2. **TLS certificate bypass (justified)**: `verify=False` is required because Hue bridges use self-signed certificates by design. This is scoped exclusively to local bridge connections — remote mode uses `verify=True`
3. **Applied to**: `HuePairingRequest` and `HueLocalActivationRequest` schemas

### OAuth Callback Redirect Sanitization

All 11 OAuth callbacks (Gmail, Google Contacts/Calendar/Drive/Tasks, Microsoft Outlook/Calendar/Contacts/Tasks/OneDrive, Philips Hue) use the centralized `handle_oauth_callback_error_redirect()` handler. This handler:

1. Classifies errors via `OAuthCallbackErrorCode` enum (safe, bounded values)
2. Never embeds raw user/provider input in redirect URLs
3. Logs full error context server-side for debugging

---

## Skill Script Execution Isolation (SEC-001)

### Threat model

A skill script is arbitrary Python supplied by whoever wrote the skill. The
historical defence dropped the subprocess to an unprivileged uid before `exec`
— protective **only when the API itself runs as root**. In production it runs
as `appuser`, a member of the `docker` group, and a child process **inherits
supplementary groups**: the mounted Docker socket therefore remained reachable,
which is root on the host.

`cap_add: SETGID` was measured as a dead end: `cap_add` grants no *ambient*
capability to a non-root process (`PermissionError` with and without
`no-new-privileges`).

### Control

`SKILLS_SCRIPT_SANDBOX=container` (default) runs each script in a one-shot
sibling container:

| Surface | Enforcement |
| --- | --- |
| Docker socket | Not mounted — absent from the container filesystem |
| Network | `--network none`; a model-written script that declares hosts (ADR-298) joins `lia-sandbox` instead — an internal network whose only routed member is the egress proxy, HTTPS to the declared hosts alone, private ranges refused, the person's keys swapped in by the proxy and never in the container |
| Filesystem | `--read-only` root + `--tmpfs /tmp` (`SKILLS_SCRIPT_SANDBOX_TMPFS_MB`), `HOME=/tmp` |
| Identity | `--user 65534:65534`, `--cap-drop=ALL`, `--security-opt no-new-privileges` |
| Resources | `--memory`, `--pids-limit`, `--ulimit cpu`/`fsize` from `SKILLS_SCRIPT_MAX_*` |
| Secrets | None: no bind mount, so no `config/`, no credentials, no user data |

The script **source** is passed inline (`python -c`) rather than mounted: the
API is itself a container, so a bind of `/app/data/skills/...` would resolve
against the *host* filesystem, and user skills live in a named volume. Passing
the source also keeps stdin free for the JSON payload every skill depends on.

### Fail-closed and cleanup

An unreachable daemon returns `Script sandbox unavailable` — the execution is
**refused**, never downgraded to the in-process path, because the downgrade is
exactly what an attacker would aim for. Exit code 125 (daemon refused to start
the container) is reported as a sandbox failure rather than surfacing the CLI's
stderr, which would hand the LLM image names and daemon state.

Killing the `docker run` **client** on timeout does not stop the container, and
a script that sleeps consumes no CPU — so neither the CPU rlimit nor `--rm`
reclaims it. Every run therefore carries a unique `--name` and the timeout path
force-removes it from the worker thread, so the cleanup survives cancellation of
the awaiting coroutine.

### Verification

Isolation is proven at runtime rather than asserted: uid/groups `65534`, socket
absent (`FileNotFoundError`), network `OSError`, read-only rootfs, credentials
unreadable, no LIA secret in the environment. Non-regression is proven by
differential — the shipped skill scripts produce byte-for-byte identical output
in both modes, except the one that draws random numbers.

See [ADR-149](../architecture/ADR-149-Security-Remediation-Wave-1.md).

## Dependency Vulnerability Management

### Strategy

Transitive dependency vulnerabilities are managed through a layered approach:

1. **Universal Python lockfiles** (ADR-112) — every environment (prod image, dev container, CI, local venv) installs `requirements.lock.txt` / `requirements-dev.lock.txt`, compiled with SHA256 hashes for every published file: the packages actually shipped are exact, reproducible, and integrity-verified at install time (`pip --require-hashes`).
2. **Dependabot** — Weekly PRs for npm, Docker images (Dockerfiles and compose files) and GitHub Actions, each release waiting its cooldown (patch 5 days, minor 14, major 60; never a security update). For pip, alerts only: Python moves through `task deps:refresh` under the same cooldown, never backwards (ADR-331).
3. **pnpm overrides** — Force safe versions of transitive dependencies when direct parents haven't updated yet. Overrides are defined in the root `package.json`. See `docs/technical/CI_CD.md` for the full override table and process. Two rules learned the hard way: an **exact** pin becomes a liability once upstream patches again (our own `brace-expansion: 2.0.2` was pinning a version vulnerable to a later advisory fixed in 2.0.3), and an override key must be **scoped to the affected major** when other majors are in use (`minimatch@9` leaves ESLint's `3.1.5` alone).
4. **pip-audit + pnpm audit** — Automated scans in the `security.yml` CI workflow; `pip-audit` reads the Python lockfile, so transitive pins are audited too. **Both steps are blocking.** `pnpm audit` ran with `continue-on-error: true` for a long time, which is how a CRITICAL advisory (`websocket-driver`, GHSA-xv26-6w52-cph6) survived on `main` under a green pipeline — the step reported it and the job passed anyway. Targeted fixes land via `task deps:upgrade -- <pkg>` plus a manifest line: a pin bump for a direct dependency, a **floor naming its advisory** for a transitive one — a fix in a lockfile alone is undone by the next resolution that does not read it (ADR-331).
5. **CodeQL** — Static analysis for Python, JavaScript/TypeScript, the workflows (`actions`) and the Android shell's Java (`java-kotlin`, without a build), with `security-and-quality` + `security-extended`.
6. **The dependency watch** (`task deps:watch`, ADR-331) — what the five above cannot see: the advisories each dependency's own repository publishes (twenty were invisible to GitHub's global database on 2026-09-30), end-of-life lines, registry facts, the browser engine, and what the repository itself mutes (an ignored advisory, an allowed peer range, a held update, a dismissed alert, an advisory accepted from the global catalogue alone). Weekly, as ONE issue, and at every release; every finding fixed or accepted in writing with a review date, and an exception that mutes nothing removed. It also reads the code-scanning alerts left open on `main` (amendment 2026-12-03): an alert is raised after a push, where no gate stands, and twenty-two had waited in a tab. Those are never accepted in the register: fixed, or dismissed on GitHub with a written reason.

### When no compatible patched version exists (`auditConfig.ignoreGhsas`)

`pnpm audit --audit-level=high` is blocking and its flag must never be relaxed.
For the rare case where a patched version exists but **cannot be installed**,
pnpm offers a targeted exception — one advisory id, not a global bypass:

```jsonc
// package.json (root)
"pnpm": {
  "auditConfig": { "ignoreGhsas": ["GHSA-..."] }
}
```

The audit still reports the advisory and states it is ignored (`1 high (1 ignored)`),
so the exception stays visible instead of disappearing.

**Bar to clear before adding one** — all four, written down:

1. **No installable fix.** Not "annoying to upgrade": *incompatible*. Proven by
   running the toolchain, not by reading version ranges.
2. **No production path.** `pnpm why <pkg> --prod` from `apps/web/` returns
   nothing, and `pnpm audit --prod --audit-level=high` is clean.
3. **A removal trigger**, stated in the reason of its acceptance.
4. **A review date**, in the same acceptance: an entry of
   [`dependency_watch_accepted.json`](../../scripts/audit/dependency_watch_accepted.json)
   (kind `advisory`, subject `npm:<package>@<locked version>`, the GHSA as `ref`). The pull
   request fails without it (`test_dependency_watch.py`), and the watch fails once the date
   is past.

#### Active exceptions

Every muted gate has ONE register, that file: the ignored advisories, the allowed peer
ranges, the updates Dependabot holds back, the alerts dismissed on GitHub and the advisories
accepted from the global catalogue alone. This document restates none of them; the mechanism is described in
[CI_CD.md](CI_CD.md#dependency-vulnerability-remediation-pnpm-overrides) (« Muted gates »).

An exception ends the day it mutes nothing — a fix made installable (the `brace-expansion`
one left through the patched copy of
[ADR-157](../architecture/ADR-157-Patched-Brace-Expansion.md)), an advisory withdrawn, or a
range corrected so the lockfile is outside it. Nobody has to remember to look: `task
deps:watch` reads each ignored advisory in the global database weekly and at every release,
and reports the one that mutes nothing as to remove. Remove the entry and its acceptance
together, then run `task security:scan:frontend`.

### Reading an advisory's real severity

The dashboard severity is a starting point, not a verdict. Two checks change the picture:

- **Runtime vs dev.** `pnpm why --prod <pkg>` **run from `apps/web/`** (from the repo root it returns nothing — the root has no dependencies, and an empty result there means nothing). A `high` ReDoS reachable only through ESLint config globs is not a production risk.
- **Reachability.** A production dependency is not automatically reachable: `websocket-driver` arrives via `firebase → @firebase/database → faye-websocket`, but the codebase imports only `firebase/app` and `firebase/messaging`, so it is never loaded. Still patched — it ships in the image — but the urgency differs.

Conversely, the dashboard **under-reports**: two moderate advisories (`brace-expansion`, `js-yaml`) never appeared as Dependabot alerts and were found only by running `pnpm audit` directly.

### CodeQL Alert Remediation

CodeQL alerts are triaged in GitHub Security > Code scanning. Common patterns:

| Rule | Fix Pattern |
|------|------------|
| `py/empty-except` | Replace `pass` with `logger.debug("event_name", error=str(e))` using structlog |
| `py/incomplete-url-substring-sanitization` | Replace `"domain" in url` with `urlparse()` domain validation |
| `py/path-injection` | Validate resolved path stays within base directory: `Path.resolve()` + `is_relative_to(base_dir)` |
| `py/uninitialized-local-variable` | Declare the variable **at the level it is read from**, not inside the branch that computes it. Beware the handler that reads a variable assigned by its own `try` — `except (ValueError, RuntimeError)` does **not** catch `NameError`, so the rescue path crashes the request it was meant to save. A PEP 695 type parameter (`def f[T](...)`) read by a nested function's annotation is the one false positive of this rule: the parameter is bound in the scope that wraps the function, before the function exists (CPython's `symtable` says so) — dismiss it with that reason |
| `py/polynomial-redos` | Measure the named witness at n and at 4n with `tests.support.cpu_growth` before judging. Super-linear: rewrite the reading so that no character is tried twice, and pin both the growth and — on every short string over the characters the rule reads — the verdicts of the pattern that left (`validate_email`, `test_validators.py`) |
| `py/exit-from-finally` | A real `return`, `break` or `continue` in a `finally` is already refused by Ruff (B012). What CodeQL names is a lambda or a nested function built there, whose own return it reads as the block's: hand `functools.partial(...)` instead (`write_through_cancellation`'s docstring) |
| `js/bad-tag-filter`, `js/incomplete-multi-character-sanitization` | Judge by destination. Output rendered as escaped React children is not an XSS — but a regex requiring a closing tag still **leaks the element body as prose** on any surface that truncates. Fix the truncation case; do not dismiss on "not exploitable" alone |
| `js/superfluous-trailing-arguments` on a browser API | CodeQL resolved the global to a **test stub** with no constructor. The production call is correct; the stub is the defect — give it real constructor parameters rather than dismissing |

**Do not treat the alert list as the perimeter.** Auditing the `py/uninitialized-local-variable` class with **pyright** (`reportPossiblyUnboundVariable`) surfaced a second, unreported instance in the HITL fallback path. MyPy and pylint are both blind to it — verified by removing the fix and confirming each tool stayed silent. Before trusting any scanner's silence, check it detects the defect you already know about. The triage of 2026-12-03 found the same again: two more handlers reading what their own `try` assigns, and a cancellation filed as a refusal beside an alert that was itself sound (ADR-326, amendment of that day) — none of them named by an alert.

**A dismissal lasts as long as the text of its line.** GitHub recognises an alert by the line it names: reword it and the dismissed alert comes back as a new one (#904 as #1032, #161 as #970, then #1036). When a change that alters no behaviour removes the finding, make it rather than dismiss; a dismissal carries a reason somebody verified, in its comment.

### URL Validation

All URL domain checks must use proper parsing, never substring matching:

```python
from urllib.parse import urlparse

def _is_trusted_domain(url: str, domain: str) -> bool:
    try:
        parsed = urlparse(url)
        return (parsed.netloc or "").lower() == domain
    except (ValueError, AttributeError):
        return False
```

This prevents bypass via crafted URLs like `evil.com/?meet.google.com`.

---

**Dernière révision** : 2026-04-01
**Prochaine révision** : 2026-06-30 (tous les 3 mois)
**Responsable** : Security Team
