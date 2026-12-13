# The vault — site logins the server signs in with

> **Decision:** [ADR-419](../architecture/ADR-419-The-Persons-Vault.md) (lots A1 the vault, A2 the
> server signs in, A3 the authenticator code). **Related:**
> [ADR-403](../architecture/ADR-403-The-Person-Takes-The-Wheel-Of-The-Browser.md) (the page handed
> over), [ADR-418](../architecture/ADR-418-The-Person-Dispenses-LIA-From-Asking-Act-By-Act-And-Target-By-Target.md)
> (a sign-in answered without a card), [BROWSER_CONTROL](./BROWSER_CONTROL.md) (the browser agent).

The vault keeps, for each site, the identifier and password the person wants LIA to sign in with,
and optionally the key of the site's authenticator. It is not a password manager: a password is
written and never read back, and only the server, on the exact site and after a card or under a
permission, ever types it. This page maps the code; the ADR holds the reasons.

## What the person sees

**Settings › Security › Vault** lists each login by its site and identifier, with its last change,
or « LIA can no longer open this login » when its seals no longer open (it is then typed anew,
identifier and password together). A login is kept from three fields — site, identifier,
password — plus an optional authenticator key; the identifier, the password or the key is replaced
in its row, and a login is deleted at once. The page states the bound and the exact count; a full
vault offers no form. When a browsing task reaches a kept site's sign-in page, a card asks to sign
in, and « Confirm and stop asking » turns the answer into a permission for that site.

## Components

| Piece | Role |
| --- | --- |
| `domains/vault/service.py` | The one door that keeps, replaces, deletes and lists the account's logins, under the account's lock (`hold_owner_lock(VAULT_OWNER_LOCK_SCOPE)`), within `VAULT_LOGINS_MAX_PER_USER`. |
| `domains/vault/crypto.py` | The vault's only cipher: AES-256-GCM, a fresh nonce per seal, associated data binding the seal to its account, login and field, a key derived from `FERNET_KEY` by HKDF under a versioned label; only the declared key versions open. |
| `domains/vault/sites.py` | `normalize_site`: a site is an https host, read in its ASCII form, « www. » dropped when a host remains; another scheme, an IP address, a single word or a value with whitespace inside is no site. |
| `domains/vault/authenticator.py` | Reads an authenticator key as its site's alphabet does (groups joined, base32, a minimum length) before anything is written. |
| `domains/vault/sign_in.py` | The two doors the browser reads: `login_for_page` (is this page's host a kept site?) and `confirmed_login` (the login read again at the act). |
| `domains/vault/export.py` | What the account export opens of a login: its identifier, never its password or key. |
| `domains/vault/router.py` | `GET/POST /api/v1/vault/logins`, `PATCH/DELETE /api/v1/vault/logins/{id}`; private-input routes, so a refused request is answered by its code alone and nothing is cached. |
| `domains/agents/tools/browser_sign_in.py` | The `BROWSER_SIGN_IN` draft's executor: types nothing unless the vault is on, the page is still the site and the login is the one the card showed. |
| `infrastructure/browser/sign_in.py` | `SessionSignIn.sign_in_with`: finds the sign-in form in one pass, refuses a form whose action leaves the site, types the identifier and the password, then the one-time code into a field the page declares `one-time-code`; the outcome is `submitted` or `uncertain`. |

## Data

`vault_logins` (migrations `a6d2f8c41e7b`, `d4e8b2f61a93`): one row per (account, site) — `site`,
`username_sealed`, `password_sealed`, `authenticator_sealed` (nullable) and timestamps. The table is
the person's data: purged with the account, kept through a conversation reset, exported without its
secrets. The permission a card grants for a site is an `act_authorizations` row of kind `site`
(migration `c3f7a9e15b28`).

## Settings and constants

| Name | Where | Meaning |
| --- | --- | --- |
| `VAULT_ENABLED` | `core/config/security.py` | The operator's switch: off, nothing is kept or typed, the kept logins stay listed and deletable (ADR-280). |
| `VAULT_LOGINS_MAX_PER_USER` | `core/constants.py` | The bound on an account's logins, stated on the page. |
| `RATE_LIMIT_VAULT_WRITE_PER_MINUTE` | `core/constants.py` | The write routes' rate limit. |
| `VAULT_*_MAX_LENGTH` | `core/constants.py` | The bounds on a site, an identifier and a password. |

## How a sign-in runs

1. On a sign-in page, the browser agent calls `browser_sign_in_tool`; it answers only when the
   page's host is a kept site (a sibling subdomain is another site). With no login, or one that no
   longer opens, the agent hands the page over instead (ADR-403).
2. The task hands up one `BROWSER_SIGN_IN` draft carrying the site, the identifier and the login's
   id — never the password. While it waits, a takeover and every act on the page are refused.
3. Once confirmed (or answered by a permission for that site), the executor reads the login again,
   and the server types it; from Enter on, an error reads `uncertain` because the password may have
   left. The context is then marked as acting under the person's account on that site, and the
   sign-in is kept like a page given back (`site_sessions.keep`).
4. In a routine, nobody answers a card: the tool asks only when a permission covers the site, and
   otherwise reports that the step needs the person.

No model message, draft, log line or register row carries a password, a key or a code; the sign-in
is an effect claimed in the register, labelled with its site.

## Tests

- Unit: `tests/unit/domains/vault/` (`test_crypto.py`, `test_sites.py`, `test_authenticator.py`,
  `test_sign_in.py`, `test_router.py`), `tests/unit/domains/agents/tools/test_browser_sign_in.py`,
  `tests/unit/infrastructure/browser/test_sign_in.py` and `test_sign_in_real_browser.py` (a real
  Chromium filling real forms).
- Integration: `tests/integration/domains/vault/test_vault_logins_db.py` (the lock, the bound, the
  purge and the seals on PostgreSQL).
