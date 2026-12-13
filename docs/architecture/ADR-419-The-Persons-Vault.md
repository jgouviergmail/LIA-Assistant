# ADR-419: The person's vault — site logins LIA signs in with, sealed

**Status:** Accepted, 2026-12-11, in three lots: A1, the vault itself (decisions 1-9); A2, the
server signs in with a kept login (decisions 10-15, amending
[ADR-403](ADR-403-The-Person-Takes-The-Wheel-Of-The-Browser.md)); A3, the code an authenticator
key gives (decisions 16-18). Owner decision of 2026-12-10: a GENERIC vault — « the user must be
able to fill in their credentials in the vault, naming site / login / password »; LinkedIn is
only the example that proves it, and any proof on a real account is asked for again when it is
made. The session's design (programme decision DEC-025, 2026-12-11) ordered the three lots.

Applies [ADR-280](ADR-280-Complete-Capability-Control.md) (a switch removes the capability,
never the record), [ADR-185](ADR-185-Exact-CRM-Counts-And-Readable-Relayed-Messages.md) (an exact
count, a bound stated), [ADR-317](ADR-317-A-Log-Line-Carries-Facts-Never-The-Words.md) (logs
carry facts) and [ADR-208](ADR-208-Une-Rangee-Expose-Ses-Actions-D-Une-Seule-Facon.md) (a row's
actions). Leaves [ADR-327](ADR-327-Skill-Library-And-Third-Party-Skills.md) as it is: a skill's
own key still never enters the sandbox.

## Context

- Every secret LIA keeps rests under ONE key and ONE cipher: `Fernet(FERNET_KEY)`
  (`core/security/utils.py`), with no associated data — a value copied to another row, another
  column or another account still decrypts.
- Signing in to a site is the person's today: the page is handed over (ADR-403), and the cookies
  of the sign-in are kept per site (`browser_site_sessions`, `agents/browser/site_sessions.py`).
  « The agent never types a password » (`docs/technical/BROWSER_CONTROL.md`).
- Nowhere does the person keep a site's identifier and password for LIA.

## Decision

1. **One table, one door.** `vault_logins` holds one login per (account, site), in the domain
   `domains/vault`. The settings' service (`vault/service.py`) is the one door that keeps,
   replaces and deletes a login; every statement names the account, and another account's login
   answers 404 like one that never was.
2. **A site is an https host.** `vault/sites.normalize_site` reads a typed host or any address on
   the site as its host: lowercase, in its ASCII form (the one a browser reports), « www. » taken
   off when what is left is still a host (`www.com` stays itself), a port other than 443 kept. Another scheme, a single word, an IP address, a malformed or
   over-long name is no site — and so is a value with whitespace inside: the address parser
   silently drops a line break or a tab, which would join two words into a site nobody typed. A
   sibling subdomain is another site.
3. **Sealed, bound, versioned.** `vault/crypto.py` is the vault's only cipher: AES-256-GCM, a
   fresh 12-byte nonce per seal, the associated data `lia-vault|v<version>|<account>|<login>|<field>`
   — a seal moved to another account, login or field does not open. The key is derived from
   `FERNET_KEY` by HKDF-SHA256 under the label `lia-vault/v<version>`: nothing new to deploy, and
   the vault never seals with the key every other column uses. Each seal names its key version,
   and only the declared versions open (`_OPENABLE_VERSIONS`): a rotation can read the old seals
   while it rewrites them, and a retired version is no way in. A seal is read as written: a
   character outside its alphabet is refused, never skipped.
4. **A password is written, never read back.** No response, export or log line carries one: an
   answer carries the site, the identifier and whether the login still opens. The request types
   the password as a `SecretStr` (its representation hides it) and it reaches the seal exactly as
   typed — spaces included. The identifier alone is trimmed: Pydantic's model-wide
   `str_strip_whitespace` would also strip a `SecretStr` (measured), so it is never set here.
   The routes are private inputs (`core/private_input_route.PrivateApplicationInputRoute`):
   FastAPI's default 422 quotes the refused value back — a password too long would have come
   back in clear — so a refused request is answered by its code alone, and no answer is cached.
5. **Under the account's lock.** Keeping a login checks its site and counts the account's logins
   under `hold_owner_lock(VAULT_OWNER_LOCK_SCOPE)`: two requests can neither both keep one site nor
   both pass the bound, `VAULT_LOGINS_MAX_PER_USER` (100: LIA signs in for the person, it is no
   password manager). The page states the bound and the exact count.
6. **The person's data.** Classified `USER_PURGED` / `FULL` (`users/user_data_map_vault.py`) and
   purged with the account explicitly (the account row is soft-deleted, so no cascade fires); a
   reset of the conversations keeps the vault. The archive carries the site and the identifier,
   opened by the vault's own door (`vault/export.exported_username`) — the export builder's
   openers are now one function for its Fernet columns and a domain's own seals
   (`_column_opener`, `_OPENED_COLUMNS`) — and never the password (redacted).
7. **The operator's switch.** `VAULT_ENABLED` (on by default; off on the public demonstrator,
   which keeps no visitor's site password): off, nothing is kept or replaced, the kept logins stay
   listed and deletable. The routes are always mounted (`/api/v1/vault/logins`).
8. **The screen.** Settings › Vault, in the security group beside the permissions: each login by
   its site and identifier, or « LIA can no longer open this login » when its seals no longer open
   (a key rotated, a value altered) — it is then typed anew whole, identifier and password, its
   identifier being lost too — with its last change; a login kept from three fields — never
   corrected, capitalised or offered to the browser's own password manager (`new-password`) — and
   the form cleared once kept; its identifier or password replaced in its row, only what changed
   sent; deleted at once; a refusal said by its code; a full vault offers no form; only the
   pressed button spins (the others refuse, focusable).
9. **No second journal.** A sign-in with a login (A2) is an effect claimed in the register
   ([ADR-263](ADR-263-Execution-Authority-Chain-And-Effect-Register.md)), labelled with its site
   (`draft:browser_sign_in`); the vault keeps no use journal of its own, which would be a second
   record of the same fact.

### A2 — the server signs in with a kept login

10. **Asked on the kept site alone.** On a sign-in page the browser agent calls
    `browser_sign_in_tool`, which answers only when the page's host IS a kept site — the same
    reading as decision 2, through `vault/sign_in.login_for_page`. The registrable domain that
    scopes cookies (`infrastructure/browser/stakes.site_of`) never scopes a password: a sibling
    subdomain of the kept site is another site. No login, or one that no longer opens, and the
    agent is told to hand the page over (ADR-403), which stays the way for a human check.
11. **One question per part.** The request rides the browser session (`SignInAsked`) beside the
    acts it held and the page it handed: refused while either waits; while it waits, a takeover
    and every act on the page are refused (`act_gate._refuse_while_held`). The task hands it up as
    ONE `BROWSER_SIGN_IN` draft carrying the site, the identifier and the login's id — never a
    password, never edited (a login changes in the vault) — and the browsing call goes on by
    itself once it is decided (`CALL_RESUMED`, ADR-059 amendment (k)).
12. **The server types, once.** The executor (`agents/tools/browser_sign_in.py`) reads the
    login again AT THE ACT through the vault's second door (`vault/sign_in.confirmed_login`), and
    types nothing unless the vault is still on (`disabled` otherwise, ADR-280: a switch is read
    when it acts), the page still its site and the login still the one the card showed. The act
    (`infrastructure/browser/sign_in.SessionSignIn.sign_in_with`) reads the fields in ONE pass: a
    usable sign-in password (never `new-password`, `one-time-code` or a card field) and the
    identifier of the same form; with no password shown, an identifier declared `username` in a
    form showing no secret and no `new-password` (a sign-in in two steps, its password step
    awaited `10 s`); a form whose action leaves the site is refused. The SERVER types; Enter is
    the confirmed act the post net lets through (ADR-059 amendment (g)). From Enter on, any error
    reads `uncertain` — the password may have left —; before it, nothing left. The outcome is
    `submitted`, or `uncertain` when the site still asks for a password or a code. No model message, draft,
    log line or register row carries the password; its holder's representation hides it.
13. **Then the site is under the account.** The context is marked as acting under the person's
    account on that site (`grant_account`: what it sends there that is no read waits for them,
    ADR-059 amendment (k)), and the sign-in is kept like a page given back
    (`site_sessions.keep`; a failure to keep it leaves the sign-in standing).
14. **Answered without a card, by the person.** `Act.SIGN_IN` toward `TargetKind.SITE` is
    dispensable ([ADR-418](ADR-418-The-Person-Dispenses-LIA-From-Asking-Act-By-Act-And-Target-By-Target.md)): a grant from
    the card's « Confirm and stop asking » or typed in Settings › Permissions, or the person's
    own message naming the site (its waiver read by meaning). A Complete external key does not
    dispense it (`authority/external_keys.KEY_KEPT_ACTS`), pending the owner's decision. The
    grants' CHECK takes the new kind (migration `c3f7a9e15b28`), held equal to `TargetKind` by
    a unit test: a kind declared without its migration was refused by PostgreSQL at its first
    grant (measured: a 500).
15. **A routine signs in under a grant, or not at all.** Nobody answers a card in a routine, and
    the effect gate never refuses the browsing task (it is no draft tool, so it has no
    `builders`): the tool itself reads the grants, on the very content the draft will carry, and
    asks only when one covers the site; the draft then carries that grant's stamp
    (`standing_stamps`), which the dispatch node honours in such a run alone
    (`answer_by_standing`). With no grant, nothing is asked, nothing typed, and the task reports
    that the step needs the person.

### A3 — the code an authenticator key gives

16. **The key, kept like the password.** A login may hold the key its site shows beside its QR
    code when a second factor is turned on: typed in Settings › Vault (optional), read as the
    site's alphabet reads it (`vault/authenticator.normalize_authenticator_key`: groups joined,
    upper-cased, base32, at least 10 bytes; anything else refused by its code, before anything is
    written), sealed by the vault's cipher under its own field, never returned nor exported —
    the screen says only « key kept » — replaced or forgotten in its row. A login whose seals no
    longer open is typed anew whole, key settled too. Migration `d4e8b2f61a93`.
17. **The code, computed at the act, typed where the page declares one.** `pyotp` (already
    pinned) computes it at the moment it is typed (RFC 6238: SHA-1, 30 s, 6 digits; a code with
    fewer than 3 s left waits for the next). After the password, the act waits a bounded time for
    a field the page DECLARES as a one-time code (`autocomplete="one-time-code"`) on the kept
    site, its form sending to the same site, and types the code there as the confirmed act; no
    word list guesses a code field, so a site that declares none keeps its code step for the
    person (the takeover). A code still asked, a code nobody typed, reads `uncertain`.
18. **Under the same card, only as the card said.** The sign-in card says the code is typed too
    when the login keeps its key (`authenticator` in the draft); the executor types one only
    when the card said so AND the key still opens — a key added or forgotten while the card
    waited is not acted on. No new act: the grant, the waiver and the routine of A2 cover it.

## Consequences

- What is lost: the simple guarantee that no site password rests at LIA. One now rests sealed,
  bound to its account and login, never returned; the FAQ says so (Settings, q38), and so does
  the privacy page (data collected and security, its version 1.5).
- A second cipher beside Fernet, in ONE module; any later secret of the vault (A3's
  authenticator secret) goes through it.
- Rotating `FERNET_KEY` now also blinds the vault — said on the screen, never silent. No rotation
  tool re-seals by version yet; none exists for the Fernet columns either.
- The export builder opens a column through its domain's door when the domain seals it itself;
  the Fernet path goes through the same function.
- « The agent never types a password » stays true of the MODEL; the SERVER now types a kept one,
  in a confirmed act, on its own site. A kept password is in the API's memory for the time of
  that typing, never longer than the act.
- A routine whose task meets a sign-in, with a grant for that site, now signs in on its own; a
  grant is revocable at once in Settings › Permissions.
- For a login whose authenticator key is kept, its two factors rest in the same vault: the
  person chooses it login by login, and the screen says so beside the field. A code received by
  SMS or e-mail stays the person's; a site whose code field declares nothing keeps its code step
  for them (the agent's tools refuse a one-time-code field, so the task hands that page over).

## Verification

- Unit: the seal opens where it was made, any script and spaces exact; moved to another account,
  login or field, flipped, shortened, with a stray character, of an unknown or undeclared
  version, it does not open; ten typed forms of a site and twenty refusals; a refused password is
  never quoted back and no answer is cached (the routes); the archive carries the identifier and
  never the password, an unreadable one leaves the marker. Twelve mutants of the cipher and the
  site rules, twelve killed.
- PostgreSQL (testcontainers): kept and listed without a password; at rest, neither value in
  clear, the password opening exactly as typed; one login per site, its « www. » twin the same;
  two accounts each their own; http refused; a replacement keeps the identifier; another
  account's login unreachable (404); the switch off keeps nothing and still deletes; a full vault;
  a seal moved to another field said unreadable; the account purge; two races on two real
  connections (one site, the last place), each landing once.
- Dev, 2026-12-11, the proof account over HTTPS: 18 checks (kept, trimmed, listed, sealed, opened
  exactly, the www twin and http refused, replaced, 404, deleted); the API's log of those minutes
  names neither the password, nor the identifier, nor the site. The screen looked at in French on
  a desktop and a phone: no raw key, no horizontal overflow, each row's actions on its site's line.
- Web: the screen (13 behaviours), the settings sections, search and icons, the FAQ's count, the
  route-scoped translations.
- A2, unit: the vault's page rule and its opening, the act's outcome and refusals (13); the
  tool, the task's hand-up and the executor (23: asked once, never over another question,
  refused with no login, in a routine refused with no grant and asked under one read on the
  draft's own content, the stamp reaching the dispatch, nothing typed on a page that left its
  site, a login deleted or replaced, or the vault switched off meanwhile, a refusal said, the
  page let go); the takeover refused over a sign-in; the grants' CHECK equal to `TargetKind`. Every draft
  registry holds the new type (golden previews byte for byte, summaries, result channels,
  editability, activity families). Mutants: the act's reading five of five, the tool and the
  executor seven of seven, the routine's grant and the one-question rule eight of eight.
- A2, real Chromium (in the API's dev container, the corpus pages `login-identifier`,
  `login-password`, `signup`, `signup-steps`, `login-elsewhere`, `login-again`): a sign-in in one
  and in two steps typed and sent, a sign-up and its steps never taken for a sign-in, a form
  sending elsewhere refused, a page still asking read `uncertain` (7 cases).
- A2, PostgreSQL: a sign-in card grants its site and the grant answers that site alone (not its
  sibling subdomain); the act's door opens the login only while the vault is on, for its own
  account, its own id and its own site. Mutants of the switch at the act and in the door, and of
  the door's site rule: three of three.
- A2, dev, 2026-12-11, the proof account, on a public demonstration site made for automation
  (`the-internet.herokuapp.com`, whose test login its sign-in page prints; no real account):
  13 of 13 checks. Asked in the chat, the sign-in card came in 16.9 s, naming the site, with no
  password; confirmed, the same call went on and the answer reported the secure area 14.8 s
  later, with no password; the register holds the sign-in, `succeeded`. A routine with no grant
  signed in nowhere (no effect row); with a grant typed in the settings, the same routine signed
  in alone, filed `standing_authorization`, and its answer reported the secure area. The first
  two runs found two defects, fixed before the third: the agent typed the page's printed login
  into the form, was refused the password field and handed the page over (the refusal and the
  prompt now point to `browser_sign_in_tool`); a grant toward a site answered 500 (the CHECK,
  migration above).
- A2, the card looked at in the dev chat, French, on a desktop and a phone: the key, the site,
  the identifier and the note, the buttons « Confirmer », « Ne plus demander… », « Annuler »; no
  horizontal overflow. It found a third defect: the question written under the card invited the
  person to « take the wheel », the takeover's framing, because the card question's prompt
  (`hitl_draft_critique_prompt.txt`) named no sign-in. Given its own rule and example, the
  question asks whether LIA should sign in, checked in a fresh process in French and English.
- A3: the key's reading and RFC 6238's own vectors (a code at T = 59 s and at T = 1111111109),
  the fresh code waiting out a step's last seconds (17); on PostgreSQL, a key kept sealed and
  never returned, none kept, a typed non-key refused with nothing kept, a key replaced then
  forgotten, a refused key changing nothing, a moved key seal making the login unreadable; on a
  real Chromium, the code typed into the declared field after the password, a code step with no
  key kept read `uncertain`, a code field sending elsewhere never typed into; the executor types
  a code only when the card announced it and the key opens; the screen keeps, says, replaces and
  forgets a key (five behaviours); the card's note in six languages. The whole suites at the
  lot's end: backend unit 77,614 green, its four reds the class of files git does not index yet;
  vitest 27,421 green, its one red of the same class;
  every lint part green once the sign-in executor, past the complexity ceiling with the code
  step (16), was cut into what it reads at the act, what it types and what it keeps after.
- A2, the whole suites (2026-12-11): backend unit 77,588 green; of its five reds, four are the
  class of new files git does not index yet (tracked imports, the documentation audit twice,
  the living maps) and one was the card renderer past its size cap (607 > 600 logical lines),
  fixed by moving the browser's cards to `drafts/preview_browser.py` (the golden previews
  unchanged). Vitest 27,416 green, its one red of the same class. Every lint part green, the
  documentation audit clean once the new files are counted (`lint:docs:preview`).

## Amendment 2026-12-11 (b) — the agent goes to the sign-in, and a card only where the act could type

**Measured** (dev, 2026-12-11, the owner's own test on a real booking site, its login kept in
the vault for that very host). The request « book an outdoor court on Tuesday at 3 pm » reached
the browser agent whole (ADR-059 amendment (l)). The site books from an availability grid whose
cells stay inert while signed out, and signs in behind a link. The agent saw that link, never
followed it, never called `browser_sign_in_tool`, and reported « I have no account to use here »,
while the person had kept one. Decision 10 says « on a sign-in page the browser agent calls » the
tool; the A2 proof started its task ON the sign-in page, so reaching that page was neither
designed nor proven. Asked on another page, the tool would also have raised a card that the act
then refuses (`NO_FORM`): the person would have confirmed for nothing.

**Decision.**

- The browser agent's prompt and the tool's description: when the act the task asks for needs
  the person's account (the site says so, or its controls stay inert while signed out), the agent
  opens the site's own sign-in and calls the tool there. Only the tool knows whether a login is
  kept: the agent never reports an account as missing before calling it.
- Before any card, the tool reads the page with the act's own reading
  (`SessionSignIn.sign_in_refusal`, through the same `_form_ready` as `sign_in_with`). With no
  sign-in form, nothing is asked and the agent is told to open the site's sign-in, or to hand over
  a sign-in page it still cannot read; with a form that is not the kept site's, nothing is asked
  and the agent is pointed to the takeover. A card now stands only where the act could type.

**Cost** (ADR-414): no provider call; the reading is one evaluation per frame of the page.

**Limits.** Once signed in, the site is under the person's account (ADR-059 amendment (k)): what
it sends there that is no read asks too, so a booking may bring one card per act. Whether the
agent reaches the sign-in is a model's behaviour, shown by a real turn, not by these tests.

**Proven.** Real Chromium, in the API's dev container, the corpus page `booking-grid` beside the
sign-in pages: a one-step form and an identifier step ready; a page offering only a link to sign
in, a sign-up and a form sending elsewhere refused before any card, nothing sent; a page that is
not the kept site said elsewhere (6 cases, 16 with A2's and A3's). Unit: the tool asks nothing on a
page with no form and says where to sign in, points to the takeover for a foreign form, and reads
the page against the kept site's own rule; the prompt and the description say it.

**Found by the owner's second test, the same day.** The agent now opened the site's sign-in and
called the tool, which refused the form as « sent elsewhere »: the form posts a hidden control
named `action`, which stands in the DOM in place of the form's own property. The sign-in form had
been read that way since A2, so the act itself would have refused after the person confirmed.
Fixed in the browser's one reading of fields (ADR-059 amendment (m)), proven on a real Chromium
with a page built like the measured one (`login-action-field`): the sign-in is sent to its own site.

## Amendment 2026-12-11 (c) — a Complete key signs in with the vault

The owner's decision, the same evening: a Complete external-access key
([ADR-420](ADR-420-External-Access-Speaks-As-The-Person-In-Plain-Text.md)) dispenses the sign-in
too. `Act.SIGN_IN` joins `authority/external_keys.KEY_DISPENSED_ACTS`, whose kept list is now
empty. Decision 14 reads accordingly: a sign-in toward a site is answered without a card by a
grant, by the person's own message naming the site, or by a Complete key's own turn.

A device's turn is attended: `turn_has_nobody_to_ask` is false outside a routine, so the tool reads
no grant itself and the sign-in reaches the dispatch node. There the key answers it before any grant
is read, filed `external_key_authorization`; a unit test runs that path with no stand-in for the
key's reading (`tests/unit/domains/agents/nodes/test_draft_standing.py`). The second step before a
key is made Complete now lists « Sign in with your vault »: whoever holds such a key can have LIA
sign in with the person's kept logins, which is why the step asks for it.
