# A home page that says what LIA is — design

- Date: 2026-12-20
- Status: approved by the owner on 2026-12-19 and 2026-12-20 (conversation): the merged direction
  « A + B + C », every recommendation of the proposal, and the decisions listed in section 3.
- Evidence (outside the repository, not versioned): `C:\Users\jgouv\LIA-sauvegardes\2026-12-19_refonte-accueil\`
  — `ANALYSE.md` (LIA's 70 bricks, the five competitors visited page by page), `MESURES-PROD.md`
  (production funnel, read-only counts), captures and raw texts.

## 1. Why

Measured on the live site (v7.0.0, 2026-12-19): the home page holds **10,316 words in 18 sections**,
**41 screens** on a 1440×900 desktop and **58** on a 390×844 phone. Competitors' product pages hold 600
(Muse), 650 (Hermes), 960 (dots) and 2,600 (Duet) words. Visitors tell the owner they do not understand
what LIA does, for whom, and how it differs from other personal AI agents; technical visitors drown in
the architecture.

The page answers « what can LIA do? » with an inventory, while the visitor asks « why LIA rather than
another? ». Its second screen compares LIA with five products the newcomer may not know, before saying
what LIA is.

Production funnel (read-only, counts only, last 90 days): about 1,100 home views a month (1,259 from
December 1 to 19); 21 % open the demo page but one in nine starts a mission; about 10 % start a signup;
**98 accounts created and verified, 1 active** (registration is reserved, the owner cannot fund the
tokens of 278 beta testers); the public demonstrator got 206 clicks since August and is switched off
since 2026-12-15. The visitors' first wish is to TRY; installing comes after.

## 2. Goals, non-goals, anti-goals

**Goals.** In a few scrolls the visitor knows what LIA is, what it is for, who it is for, how it differs
from the other assistants, and how it works (in words that reassure a technician); then they try it (the
demo platform), install it, or read the full presentation. The copy is clear and natural. Everything
visible is in the six languages, except the presentation film. BIP 3D carries the page. The page is
built to be found by search engines and cited by AI assistants.

**Non-goals.** Rewriting what moves to `/presentation` (it moves as it is); the authenticated
application; the native shells' icons; one comparison page per competitor (phase 2).

**Anti-goals.** A claim the code does not hold, or a competitor's fact without a dated source. Jargon on
the home page (Pipeline, ReAct, MCP, HITL…). A path that ends in a wall (the reserved registration).
A heavier page than today. An illustration with French burnt into it on a German page.

## 3. Decisions (the owner's)

1. The home keeps the hero and the videos; everything else moves to a page, `/presentation`, which the
   « Présentation » menu entry opens (no longer an anchor).
2. « Se connecter » and « Créer mon compte » are reserved to a few people: needed, never promoted.
3. The guided demos (« Découvre ce que LIA peut faire pour toi », the six showroom missions) are obsolete
   and are deleted. `/demo` becomes the access page of the demo platform (the live demonstrator), made
   pleasant and readable. Its quotas and capabilities are already managed and stay as they are.
4. When the demonstrator is switched off or does not answer, « Voir LIA en action » is greyed with a
   short, true label: **« Démo en pause »**.
5. The demo page says why it asks for an e-mail address, reassuringly, and links to the purge code.
6. Screenshots: on the demo page (only what the demo offers), never on the home; `/presentation` keeps
   the full gallery, redesigned. No old-school carousel.
7. The mark is the LIA badge, redrawn, alone (no word beside it) — done on 2026-12-20.
8. Search engines and AI assistants are part of the design (section 10).
9. LIA is « un assistant », a neutral term (2026-12-20): never « assistante » nor « elle » for
   LIA, never she/her; the copy names LIA or turns the sentence.

## 4. Approaches considered

- **A — « LIA knows you. LIA is yours. »** A thesis (« the more an AI knows you, the more it must belong
  to you »), then pillars. Strong differentiation, abstract alone.
- **B — « A day, replayed. »** The product shown at work, moment by moment. Concrete and emotional; it is
  the format of Duet and dots, so alone it makes LIA look like a follower.
- **C — « The real questions. »** Each screen answers one question. Clear, reassuring, good for search;
  alone it informs without making anyone want anything.

**Chosen: a merge of the three (owner, 2026-12-19)**, because each speaks to a different profile: the
hurried visitor projects into a day (B), the comparer understands why LIA is apart (A), the cautious and
the technician find their answers (C). The order follows the visitor's questions.

## 5. Positioning

- Category: personal AI assistant (the words people search).
- Promise: LIA truly knows you, and belongs to you alone.
- Thesis: **« Plus une IA te connaît, plus elle doit t'appartenir. »**
- Durable differences, the ones the giants cannot copy and the open-source agents do not carry: it
  lives on your server; four distinct memories you can read and correct (facts, rules, exchanges, its
  journal) from which it draws your relationships, promises, habits and interests; its answers cite
  their sources, its registers keep what it read, did and decided, every message shows its cost;
  the AI only works when you call it; the whole household on one server.

## 6. The home page

Voice: second person, LIA is « un assistant » and is named, never « elle » (decision 9), no « nous », sentence case, no jargon, every claim true. Section
titles and texts take the whole width of their section and one type scale
(`feedback_landing_full_width_type_scale`). Reference copy below is the French; the five other languages
translate it.

```
1 HERO              What is it?
2 DU MATIN AU SOIR  What for, for whom?               (B — three days to choose)
3 THE FILM          kept as it is (operator media, ADR-330)
4 POURQUOI LIA      How is it different?              (A — the thesis and three pillars)
5 ET BIEN PLUS      What else?                        (12 tiles)
6 FACE AUX AUTRES   Compared with the others?         (a duel table, dated sources)
7 LES QUESTIONS     Is it safe, what does it cost, how do I install it?   (C)
8 COMMENCER         Voir · Essayer · Installer
```

About 8 desktop screens and 15 phone screens. A discreet bar follows the reading once the hero is
passed: Voir · Pourquoi LIA · Questions · Installer.

### 6.1 Hero

- Kicker: « Assistant IA personnel · libre et gratuit ».
- Title: the owner's line, its first line rotating every three seconds — « Tes proches. »,
  « Tes promesses. », « Tes projets. », « Ta journée. » — then « LIA garde le fil. Tu gardes la main. ».
  The rotation is decoration: the heading's accessible text is one stable sentence; under reduced
  motion the first word stays.
- Lede: « LIA apprend vraiment à te connaître, prend les devants au bon moment et agit pour toi, avec ton
  accord. Et tout vit chez toi, pas chez un géant de la tech. »
- Calls: « Voir LIA en action » (to `/demo`; greyed « Démo en pause » when the demonstrator is off or
  silent) and « Installer LIA » (the self-hosting guide); a link « ▶ Le film (3 min) » opens the
  existing presentation dialog (it was the blue « Présentation » button).
- BIP 3D, large, inline: it looks at the visitor and changes expression with the rotating word.

### 6.2 « Du matin au soir, LIA garde le fil. »

« Choisis la journée qui ressemble à la tienne. » Three tabs, four moments each, replayed as an animated
scene built from the application's own look (bubbles — the person on the left, LIA on the right —,
cards, a confirmation card, the cost under an answer), translated, with play/pause and a still version
under reduced motion. The scene's text is in the HTML, not only in the animation.

- **Au travail**: 8 h — le point sur ta journée · 10 h — tu revois Claire : vos derniers échanges, ta
  promesse en suspens et le bon document sont réunis · 14 h — « Envoie-lui le compte rendu » : LIA
  rédige, tu valides · 18 h — la réponse attendue arrive, ta routine te prévient et compare l'offre au
  dossier.
- **En famille**: 8 h — la météo et ce qui attend chacun · 12 h — un dîner avec Sarah ? LIA demande à
  l'assistant de Sarah et croise vos disponibilités · 16 h — le garage à appeler : LIA s'en charge une
  fois le numéro et l'objectif validés · 20 h — l'anniversaire de ta mère, rappelé à temps.
- **Pour toi**: 8 h — ta radio personnelle, ta journée et l'actualité que tu suis · 13 h — une démarche
  en ligne : LIA remplit le formulaire, puis te passe la main pour te connecter · 19 h — ce soir à la
  télé, et ce qu'en dit la critique · 22 h — ce que LIA a compris de toi aujourd'hui, noté dans
  son journal.

Under the scene: « Rien d'engageant ne part sans ton accord. Chaque réponse affiche son coût. »

### 6.3 The film

The existing operator-hosted player (`LandingVideoSection`, ADR-330), unchanged.

### 6.4 « Plus une IA te connaît, plus elle doit t'appartenir. »

« Pour vraiment t'aider, un assistant doit savoir qui compte pour toi, ce que tu as promis et comment
tu aimes qu'on te parle. Chez les géants de la tech, ce savoir reste sur leurs serveurs. LIA fait le
choix inverse. »

- **LIA te connaît vraiment.** Tes faits, tes règles, vos échanges et son propre journal : quatre
  mémoires, d'où LIA tire tes relations, tes promesses, tes habitudes et tes centres d'intérêt. Tout se
  lit, se corrige et s'efface.
- **LIA te rend des comptes.** Chaque réponse cite ses sources. Tout ce que LIA lit, fait et décide
  est inscrit dans des registres. Chaque message affiche son coût, au centime près.
- **LIA n'appartient qu'à toi.** Sur ton serveur, avec l'IA de ton choix, même sur ta propre
  machine. Le code est ouvert, le logiciel gratuit, et chacun de tes proches a son compte.

### 6.5 « Et bien plus encore. »

Twelve tiles, one line each, each linking to its chapter of `/presentation`: la voix en direct · LIA
t'appelle, et appelle pour toi · ta radio · tes réunions · tes démarches en ligne (le coffre) · tes
documents · ce soir à l'écran · tes outils, sans IA · ton médaillon connecté · un monde en 3D ·
répéter, pratiquer · plus de 2 000 applications. Then « Tout découvrir → ».

### 6.6 « Face aux autres assistants »

LIA against ONE contender at a time, chosen by its real logo (the owner's rule of 2026-11-15 for the
comparison: duels only, every fact shown, no filter). Six questions: Où tourne l'assistant ? · Avec quel
modèle d'IA ? · Peux-tu lire sa mémoire ? · Combien ça coûte ? · Pour toute la famille ? · Faut-il
savoir coder ? Facts from the contenders' own pages, read on 2026-12-19, listed with their links and the
date. LIA's own answers are honest, including « pour l'installer, un peu ».

### 6.7 « Les questions qu'on se pose »

An accordion, its questions published as `FAQPage` structured data (exactly the visible text):

1. C'est quoi, LIA, exactement ?
2. En quoi est-ce différent de ChatGPT ? — « ChatGPT et ses dots vivent sur les serveurs d'OpenAI, avec
   ses modèles et son abonnement. LIA vit chez toi, avec le modèle de ton choix (ceux d'OpenAI compris),
   et tu peux lire tout ce que LIA sait de toi. »
3. Où vont mes données ? — « Elles restent sur ton serveur. Pour répondre, LIA envoie au modèle le texte
   utile à la tâche ; avec un modèle local, même ce texte reste chez toi. Tu peux tout exporter ou tout
   effacer. »
4. Combien ça coûte ? — « Le logiciel est gratuit. Tu paies ton serveur et l'IA que tu utilises, au prix
   du fournisseur, affiché sous chaque réponse, avec un plafond par personne. Quand tu fais toi-même,
   aucune IA n'est sollicitée. »
5. Faut-il être informaticien ? — « Pour l'utiliser, non. Pour l'installer, un peu : il suffit de
   Docker, sur un PC, un serveur Linux ou même un Raspberry Pi, et l'installateur te guide. Souvent,
   une personne de la famille l'installe pour tout le monde. » (Owner, 2026-12-20: not « a Linux
   computer ». `install.sh` refuses any host but Linux, so a Mac is not named until the installer
   accepts one; a Windows PC goes through WSL.)
6. Ça marche sur mon téléphone ?
7. Comment l'installer ? — the command, the prerequisites, the guide; « Un Raspberry Pi 5 suffit : c'est
   sur lui que tourne lia.jeyswork.com. »

Then one line of proofs, its figures read from `LANDING_STATS` (never retyped): open code · automated
tests · published versions · a public audit.

### 6.8 « Commence par ce qui te serait vraiment utile. »

Three steps, each saying what it asks: **Voir** (le film, 3 min) · **Essayer** (la démo en ligne, sans
rien installer — greyed « Démo en pause » when off) · **Installer** (chez toi, avec l'installateur
guidé). Then « Ou découvre la présentation complète → ».

## 7. `/presentation`

Every section the home loses, in its current order, with its chapter rail, its scroll choreography and
its scoped translations: positioning, arguments, comparison, integrations, gallery, promise, personal
context, the chapters, basics, transparency, the day, platform, technology, changelog band, blog,
finale. Its own title and description. The gallery's carousel becomes tabs by theme with a grid
(second iteration).

## 8. `/demo`

- Hero with BIP: « Essaie LIA en vrai », « Une version allégée de LIA, ouverte à tous, pour la
  découvrir en quelques minutes. », the button « Ouvrir la démo » (or « Démo en pause »).
- « Ce que tu peux y essayer »: a mosaic of captures in device frames, filtered by the capabilities the
  demonstrator publishes; a click opens a full-screen viewer (keyboard and swipe).
- « Bon à savoir avant d'entrer »: four pictograms (édition allégée · plus lente · effacée chaque nuit ·
  aucune donnée sensible), the nine existing limits and the enabled/disabled list folded beneath — the
  limits still stand BEFORE the button, readable.
- « Pourquoi ton e-mail ? » — « Pour une seule raison : vérifier que tu es une vraie personne et protéger
  la démo des abus. Ton adresse est effacée avec ton compte chaque nuit. Pas de newsletter, pas de
  revente, aucune liste d'adresses conservée. » → « Le vérifier dans le code » (the public file
  `apps/api/src/infrastructure/scheduler/demo_account_purge.py`). Verified: the purge removes the users
  row; the demonstrator's database lives in tmpfs; the daily report holds counts only.
- The guided missions are removed from the page (first iteration) and from the code (second).

## 9. Header and navigation

« Présentation » → `/presentation`; « Nouveautés » → `/changelog`; the other pages unchanged. On the
right: language, motion, theme, « Se connecter » as a discreet link, and one primary button,
« Installer LIA ». « Créer mon compte » leaves the header and the hero: reachable from the login page.

## 10. Search engines and AI assistants

In place: sitemap in six languages with alternates, canonical URLs, a robots.txt open to every crawler
(AI crawlers included), `llms.txt`, structured data. Added:

1. Home title and description carrying the searched words, in six languages.
2. Those words visible near the title (the kicker) and in the section headings.
3. `FAQPage` structured data for section 6.7; `SoftwareApplication` kept; `sameAs` to GitHub and
   Instagram on the organisation.
4. The replays' text present in the server HTML.
5. `llms.txt` opening rewritten on this positioning (what, for whom, how it differs, how to install).
6. `/presentation` declared in `lib/public-pages.ts`, so sitemap and robots announce it.
7. Owner's side: Google Search Console and Bing Webmaster Tools, sitemap submitted.

## 11. BIP 3D

One visible BIP at a time: the hero's inline BIP (`EyesFace`, style `bip3d`), and the floating landing
widget only once the hero has left the screen. Owner rules hold: the mouth is one stroke that never
opens; limbs never stretch; a face that speaks looks at the person. A companion off screen draws nothing
(ADR-425); reduced motion keeps one pose. Second iteration: short first-person bubbles per section
(« Ça, c'est ma mémoire. Tu peux tout relire. »). A real-phone measurement precedes the release.

## 12. Constraints to respect

- ADR-330: the video with sound is the operator's, one `<video>` element for the visit; the player's
  routes are declared (`lib/landing/player-routes.ts`) — `presentation` is a public route.
- Scoped translations: the home's client-read subtrees go through `HOME_TRANSLATION_SCOPES`.
- Every public page goes through `publicPageMetadata` and `lib/public-pages.ts` (guards).
- Page weight: nothing heavier before the first scroll than today; the 3D model loads after the still.
- i18n parity in the six locales at every commit; the replays and tiles are keys, never burnt text.
- Accessibility: native controls, translated names, keyboard tabs, reduced motion, no motion-only meaning.

## 13. Iterations

1. **First version (dev, French and English):** `/presentation`; the new home (all eight sections,
   replays as animated scenes); header; `/demo` access page with the mosaic (current French captures);
   the greyed state. Reviewed on screenshots, phone and desktop.
2. **Second version:** the owner's corrections; BIP's bubbles; German, Spanish, Italian and Chinese;
   captures re-shot in six languages; the gallery's tabs on `/presentation`; the showroom code, its
   tests, its telemetry producers and its documents removed, recorded in a short ADR; `llms.txt`;
   structured data; tests and gates; the living maps.
3. **Release** with the owner.

During the first version (2026-12-20, 01:04) the owner set decision 9: LIA is « un assistant », a
neutral term. The home's copy, this document and the design guide follow it; the copy written
before (FAQ, blog, settings: 34 « assistante » in French) is a separate lot for the owner to open.

## 14. Left to the builder

Exact component split; animation timings within the motion rules; the mosaic's layout per width; which
existing landing components are reused for the bubbles and cards; how the demo state is read on the
home (the existing credential-less `/api/v1/product/public-demo-link`).
