# Refonte de l'accueil, première version — plan (20/12/2026)

> **Pour l'exécutant :** exécution EN LIGNE par la session (consigne permanente du propriétaire : pas de
> sous-agent pour l'analyse), tâche par tâche, cases à cocher. Git est au propriétaire : aucun commit,
> chaque « point de contrôle » liste ce qui a changé.

**But :** livrer sur le dev la première version de la refonte : `/presentation` (tout l'ancien accueil),
le nouvel accueil en huit sections (français et anglais), l'en-tête revu, la page d'accès à la démo avec
sa mosaïque et l'état « Démo en pause ».

**Architecture :** l'accueil devient une page courte composée de sections serveur (textes dans le HTML)
et de quelques îlots client (titre tournant, BIP 3D, journées rejouées, duel, état de la démo). L'ancien
contenu déménage tel quel dans `app/[lng]/presentation`. L'état de la démo a UNE porte de lecture,
partagée par l'accueil et `/demo`.

**Pile :** Next.js 16 (App Router), React 19, TypeScript strict, Tailwind 4, react-i18next, vitest.

**Spécification :** `docs/superpowers/specs/2026-12-20-homepage-redesign-design.md` (la lire avant).

## Reprendre

Lire la spécification, puis ce plan, puis le **Journal** en bas : il dit où en est le lot. Les preuves
d'analyse sont hors dépôt : `C:\Users\jgouv\LIA-sauvegardes\2026-12-19_refonte-accueil\`.

## Contraintes globales

- Tutoiement ; LIA est « un assistant », terme neutre (propriétaire, 20/12) : nommer LIA, jamais « elle »
  ni « assistante » ; jamais « nous » ; casse de phrase ; aucun jargon sur l'accueil.
- Chaque affirmation vraie ; un fait concurrent porte sa source et la date de lecture (19/12/2026).
- Titres et textes de l'accueil sur toute la largeur de leur section, une seule échelle : titres de section
  `text-3xl` puis `mobile:text-4xl`, chapeaux `leading-7`, titres de carte `text-lg font-semibold`, textes de
  carte `text-sm leading-6`.
- Six langues à parité de clés à chaque étape ; dans cette première version de/es/it/zh reprennent
  l'anglais (journalisé, traduit en deuxième version). Aucun texte incrusté dans une image.
- ADR-330 : un seul `<video>` avec son pour la visite ; `presentation` est une route publique du lecteur.
- Une sous-arborescence lue par un composant client est portée par la route
  (`i18n/scoped-translations.ts`), une lue seulement par le serveur va dans `LANDING_SERVER_ONLY_SCOPES`.
- Toute page publique passe par `publicPageMetadata` et `lib/public-pages.ts`.
- Mouvement réduit : tout le contenu reste lisible, rien d'animé. Contrôles natifs, noms traduits, clavier.
- BIP : bouche en un trait jamais ouverte, membres jamais étirés, regard vers la personne.
- Libellé de la démo indisponible : « Démo en pause » (fr), « Demo paused » (en).

## Points de vigilance

1. **Point d'accès de la démo lent, en erreur ou coupé** (délai, réseau, 500, `capabilities: null`) :
   le bouton se fige sur « Démo en pause », jamais sur un lien mort ni un chargement sans fin — tâche 3.
2. **Mouvement réduit** : le titre garde son premier mot, les journées montrent leurs quatre moments
   d'un coup, BIP tient une pose — tâches 4 et 5.
3. **Lecteur d'écran** : le titre principal a un nom accessible stable, la rotation n'est jamais
   annoncée — tâche 4.
4. **Anciennes ancres** (`/#features`, `/#changelog`, liens du pied de page, favoris) : elles mènent à la
   bonne page au lieu de rester sur l'accueil — tâche 9.
5. **320 px et langues longues** : boutons du hero, onglets des journées et pastilles du duel passent à la
   ligne sans défilement horizontal — vérifié à l'image, tâche 11.

## Fichiers

- Créer `app/[lng]/presentation/page.tsx` (+ son `layout.tsx` si une portée l'exige) — l'ancien accueil.
- Réécrire `app/[lng]/page.tsx` — le nouvel accueil.
- Créer `components/landing/home/` : `HomeHero.tsx`, `RotatingHeadline.tsx`, `HeroCompanion.tsx`,
  `DayReplay.tsx`, `day-replay-data.ts`, `WhySection.tsx`, `CapabilityBento.tsx`, `bento-data.ts`,
  `HomeDuel.tsx`, `home-duel-data.ts`, `HomeQuestions.tsx`, `StartSection.tsx`, `MovedAnchors.tsx`.
- Créer `lib/demo/public-demo-link.ts` (la porte unique de l'état de la démo) et
  `components/demo/DemoCallToAction.tsx`.
- Créer `components/demo-access/` : `DemoAccessHero.tsx`, `DemoCaptureMosaic.tsx`, `demo-captures.ts`,
  `DemoGoodToKnow.tsx`, `DemoEmailNote.tsx` ; réécrire `app/[lng]/demo/page.tsx`.
- Modifier `components/landing/LandingHeader.tsx`, `components/landing/LandingFooter.tsx`,
  `components/landing/LandingEyes.tsx`, `components/showroom/LiveDemoInvitation.tsx`,
  `lib/landing/player-routes.ts`, `lib/public-pages.ts`, `i18n/scoped-translations.ts`,
  `locales/*/translation.json`.

---

### Tâche 1 : la page `/presentation`

**Fichiers :** créer `app/[lng]/presentation/page.tsx` ; modifier `lib/public-pages.ts`,
`lib/landing/player-routes.ts`, les six `translation.json` ; tests : `lib/__tests__/public-pages.test.ts`,
`lib/landing/__tests__/player-routes.test.ts`, `app/[lng]/presentation/__tests__/page.test.tsx`.

**Interfaces :** produit la route `/presentation` et les ancres de ses sections (`#features`,
`#comparison`, `#gallery`, `#transparency`, `#platform`, `#technology`, `#integrations`…), que lient les
tâches 2, 6 et 9.

- [ ] Test : `PUBLIC_PAGES` contient `{ path: '/presentation', changeFrequency: 'weekly', priority: 0.9,
      lastModified: 'release' }` et `playerRouteKind('/presentation')` vaut `'public'`.
- [ ] Le lancer : échec attendu.
- [ ] Ajouter la déclaration et la route ; `generateMetadata` lit `landing.presentation_page.meta_title` /
      `meta_description` (fr « Présentation complète de LIA, l'assistant IA personnel », en « LIA in
      full: the personal AI assistant, presented »).
- [ ] La page reprend, dans l'ordre et à l'identique, les sections de l'ancien `app/[lng]/page.tsx` APRÈS
      le hero et la vidéo, avec `ChapterRail`, les `ScrollScrub`, l'enveloppe cosmos, `LandingHeader`,
      `LandingFooter`, `ScopedTranslations` sur `HOME_TRANSLATION_SCOPES`, et un titre de page (h1) visible
      « Présentation de LIA ».
- [ ] Test de page : le h1 et les sections `#positioning`, `#comparison`, `#features`, `#changelog` sont
      rendus. Le lancer, puis les tests de garde des pages publiques et des traductions de portée.
- [ ] Point de contrôle.

### Tâche 2 : l'en-tête

**Fichiers :** modifier `components/landing/LandingHeader.tsx`, `components/landing/LandingFooter.tsx` ;
test : `components/landing/__tests__/LandingHeader.test.tsx`.

**Interfaces :** consomme `/presentation` (tâche 1).

- [ ] Tests : le lien « Présentation » vise `/{lng}/presentation` (pas une ancre) ; « Nouveautés » vise
      `/{lng}/changelog` ; le seul bouton plein est « Installer LIA » (lien vers
      `https://github.com/jgouviergmail/LIA-Assistant#quick-start`, nouvel onglet) ; « Se connecter » est un
      lien discret ; « Créer mon compte » n'est plus dans l'en-tête ni dans son menu mobile.
- [ ] Les lancer : échec attendu.
- [ ] `SECTION_ANCHORS` disparaît ; `PAGE_LINKS` commence par Présentation et Nouveautés ; clé
      `landing.nav.install` (fr « Installer LIA », en « Install LIA »). Le pied de page vise `/presentation`
      au lieu de `#features`.
- [ ] Les lancer : succès. Point de contrôle.

### Tâche 3 : la porte unique de l'état de la démo

**Fichiers :** créer `lib/demo/public-demo-link.ts`, `components/demo/DemoCallToAction.tsx` ; modifier
`components/showroom/LiveDemoInvitation.tsx` ; tests : `lib/demo/__tests__/public-demo-link.test.ts`,
`components/demo/__tests__/DemoCallToAction.test.tsx`.

**Interfaces :**
- `readPublicDemoLink(signal: AbortSignal): Promise<PublicDemoLink | null>` — `fetch` sans cookie de
  `/api/v1/product/public-demo-link`, délai 5 s, `null` sur toute erreur.
- `isDemoOpen(link: PublicDemoLink | null): boolean` — vrai seulement si `enabled`, `url` non vide ET
  `capabilities` non nul (le démonstrateur a répondu).
- `useDemoAvailability(): { state: 'checking' | 'open' | 'paused'; url: string | null; capabilities: … }`
- `<DemoCallToAction href label pausedLabel size? />` — un lien quand `open`, un bouton
  `aria-disabled` « Démo en pause » sinon ; pendant `checking`, le lien interne `/demo`.

- [ ] Tests : ouvert → lien ; `enabled:false` → « Démo en pause » ; `capabilities:null` → en pause ; fetch
      rejeté → en pause ; délai dépassé → en pause ; démontage → requête annulée.
- [ ] Les lancer : échec attendu. Implémenter. `LiveDemoInvitation` lit la même porte.
- [ ] Les lancer : succès, ainsi que les tests existants de `LiveDemoInvitation`. Point de contrôle.

### Tâche 4 : le hero

**Fichiers :** créer `components/landing/home/HomeHero.tsx`, `RotatingHeadline.tsx`, `HeroCompanion.tsx` ;
clés `landing.home.hero.*` ; tests `components/landing/home/__tests__/HomeHero.test.tsx`.

**Interfaces :** consomme `DemoCallToAction` (tâche 3), `PresentationButton` (libellé
`landing.home.hero.film` : fr « Le film (3 min) », en « The film (3 min) »).

- [ ] Tests : le h1 a pour nom accessible « Tes proches, tes promesses, tes projets, ta journée : LIA garde
      le fil. Tu gardes la main. » (fr) et ce nom ne change pas quand la rotation avance (faux temps) ;
      la zone tournante est `aria-hidden` ; sous mouvement réduit, « Tes proches. » reste affiché ; les
      boutons « Voir LIA en action » et « Installer LIA » et le lien du film sont présents.
- [ ] Les lancer : échec attendu.
- [ ] Textes (fr, en) : kicker « Assistant IA personnel · libre et gratuit » / « Personal AI assistant ·
      free and open source » ; rotation « Tes proches. » « Tes promesses. » « Tes projets. » « Ta journée. »
      / « Your people. » « Your promises. » « Your projects. » « Your day. » ; puis « LIA garde le fil. » « Tu
      gardes la main. » / « LIA keeps track. » « You stay in charge. » ; chapeau de la spécification §6.1
      / « LIA truly gets to know you, takes the lead at the right moment and acts for you, with your
      approval. And everything lives on your server, not with a tech giant. »
- [ ] `HeroCompanion` : `EyesFace` style `bip3d`, variante `male`, une expression par mot (proches
      `happy`, promesses `focused`, projets `thinking`, journée `happy` — prendre les valeurs existantes
      de `EyeExpression`), regard vers la personne ; chargé en dynamique sans SSR, image fixe en attendant.
- [ ] Les lancer : succès. Point de contrôle.

### Tâche 5 : « Du matin au soir, LIA garde le fil. »

**Fichiers :** créer `components/landing/home/DayReplay.tsx`, `day-replay-data.ts` ; clés
`landing.home.day.*` ; tests `__tests__/DayReplay.test.tsx`.

**Interfaces :** `DAYS: readonly { id: 'work' | 'family' | 'personal'; moments: readonly { time: string;
kind: 'brief' | 'person' | 'approval' | 'routine' | 'weather' | 'peers' | 'call' | 'birthday' | 'radio' |
'browser' | 'media' | 'journal'; key: string }[] }[]`.

- [ ] Tests : trois onglets natifs (`role="tab"`, flèches gauche/droite, `aria-selected`) ; les douze
      phrases sont dans le DOM (rendues côté serveur, visibles ou non) ; changer d'onglet montre ses quatre
      moments ; sous mouvement réduit, les quatre moments sont visibles d'un coup ; le bouton pause arrête
      l'avancée.
- [ ] Les lancer : échec attendu.
- [ ] Textes : ceux de la spécification §6.2 (fr) et leur traduction anglaise ; chaque moment est une scène
      à l'allure de l'application (bulle de la personne à gauche, réponse de LIA à droite, carte, coût sous
      la réponse), dessinée en HTML et CSS à partir des jetons du design.
- [ ] Les lancer : succès. Point de contrôle.

### Tâche 6 : « Pourquoi LIA » et « Et bien plus encore »

**Fichiers :** créer `WhySection.tsx`, `CapabilityBento.tsx`, `bento-data.ts` ; clés
`landing.home.why.*`, `landing.home.more.*` (portée serveur seule) ; tests `__tests__/WhySection.test.tsx`.

- [ ] Tests : le titre « Plus une IA te connaît, plus elle doit t'appartenir. », les trois piliers, douze
      tuiles dont chacune vise une ancre de `/presentation`, le lien « Tout découvrir » vers `/presentation`.
- [ ] Les lancer : échec attendu. Implémenter avec les textes de la spécification §6.4 et §6.5.
- [ ] Les lancer : succès. Point de contrôle.

### Tâche 7 : « Face aux autres assistants »

**Fichiers :** créer `HomeDuel.tsx`, `home-duel-data.ts` ; clés `landing.home.duel.*` ; tests
`__tests__/HomeDuel.test.tsx`.

**Interfaces :** consomme `CONTENDER_IDS`, `ContenderMark`, `formatSourcesReadOn` du comparatif existant ;
`HOME_DUEL_READ_ON = '2026-12-19'` ; `DUEL_QUESTIONS = ['where', 'model', 'memory', 'price', 'family',
'skills'] as const`.

- [ ] Tests : OpenClaw est choisi par défaut ; chaque pastille porte le vrai logo et `aria-pressed` ; les six
      réponses de LIA et du concurrent choisi sont visibles ; la ligne des sources donne la date lue et les
      liens de chaque concurrent.
- [ ] Les lancer : échec attendu.
- [ ] Faits (lus le 19/12/2026, sources dans `ANALYSE.md`) : où — LIA ton serveur ; dots cloud d'OpenAI ;
      Muse cloud de Meta ; Duet cloud d'Anthropic ; OpenClaw ta machine ; Hermes ta machine ou le cloud de
      Nous. Modèle — LIA au choix, par rôle, même local ; dots OpenAI ; Muse Meta ; Duet Claude ; OpenClaw et
      Hermes au choix, même local. Mémoire — LIA faits, règles, échanges, journal, relations, tout se lit et
      se corrige ; dots notes internes du dot ; Muse fichiers mémoire modifiables ; Duet mémoire du compte
      Claude ; OpenClaw fichiers Markdown ; Hermes fichiers MEMORY.md et USER.md. Prix — LIA logiciel
      gratuit, ton serveur et l'IA utilisée au centime ; dots forfaits Plus à Enterprise ; Muse gratuit
      limité, abonnements ; Duet forfaits Pro à Team ; OpenClaw gratuit plus le modèle ; Hermes gratuit ou
      20 à 200 $ par mois. Famille — LIA un compte par personne sur ton serveur ; dots, Muse, Duet un compte
      chacun chez l'éditeur ; OpenClaw mode multijoueur à configurer ; Hermes équipes de bots. Coder — LIA
      pour l'utiliser non, pour l'installer un peu ; dots, Muse, Duet non ; OpenClaw non avec l'appli de
      bureau ; Hermes non dans leur cloud, un terminal chez soi.
- [ ] Les lancer : succès. Point de contrôle.

### Tâche 8 : les questions et « Commencer »

**Fichiers :** créer `HomeQuestions.tsx`, `StartSection.tsx` ; clés `landing.home.faq.*`,
`landing.home.start.*` ; tests `__tests__/HomeQuestions.test.tsx`, `__tests__/StartSection.test.tsx`.

**Interfaces :** consomme `FAQPageJsonLd`, `LANDING_STATS`, `DemoCallToAction`.

- [ ] Tests : sept `<details>` natifs ; le JSON-LD `FAQPage` reprend exactement les questions et réponses
      affichées ; la ligne de preuves lit `LANDING_STATS.tests` et `LANDING_STATS.releases` ; « Commencer »
      montre Voir (film), Essayer (`DemoCallToAction`) et Installer, puis le lien vers `/presentation`.
- [ ] Les lancer : échec attendu. Implémenter avec les textes de la spécification §6.7 et §6.8.
- [ ] Les lancer : succès. Point de contrôle.

### Tâche 9 : assembler l'accueil

**Fichiers :** réécrire `app/[lng]/page.tsx` ; créer `MovedAnchors.tsx` ; modifier `LandingEyes.tsx`,
`i18n/scoped-translations.ts`, `landing.home_meta` (six langues) ; tests `app/[lng]/__tests__/page.test.tsx`,
`components/landing/home/__tests__/MovedAnchors.test.tsx`.

- [ ] Tests : l'accueil rend, dans l'ordre, hero, vidéo, journées, pourquoi, bento, duel, questions,
      commencer ; `MovedAnchors` envoie `#features` et les autres ancres déplacées vers
      `/{lng}/presentation#…`, et `#changelog` vers `/{lng}/changelog` ; le widget BIP flottant ne
      s'affiche qu'une fois le hero sorti de l'écran.
- [ ] Les lancer : échec attendu. Implémenter ; nouveaux titre et description (fr « LIA — assistant IA
      personnel, libre et auto-hébergé » / « LIA apprend à te connaître, prend les devants et agit pour
      toi avec ton accord. Libre et gratuit, installé chez toi : tes données restent à toi. » ; en « LIA —
      your free, self-hosted personal AI assistant » / « LIA gets to know you, takes the lead and acts for
      you with your approval. Free and open source, on your own server: your data stays yours. »).
- [ ] Lancer ces tests, puis `scoped-translations.guard.test.ts`, `public-pages.test.ts`, la parité i18n.
      Point de contrôle.

### Tâche 10 : la page d'accès à la démo

**Fichiers :** réécrire `app/[lng]/demo/page.tsx` ; créer `components/demo-access/*` ; clés
`showroom.access.*` ; tests `components/demo-access/__tests__/*.test.tsx`.

**Interfaces :** `DEMO_CAPTURES: readonly { view: string; requires: string | null }[]` (une vue de
`APPLICATION_VIEWS` et la capacité qui doit être active, `null` = toujours) ; consomme
`useDemoAvailability`.

- [ ] Tests : la mosaïque ne montre une capture dont la capacité est désactivée ; sans liste de capacités,
      seules les captures `requires: null` ; un clic ouvre la visionneuse (`<dialog>` natif, Échap ferme,
      flèches passent) ; « Bon à savoir » montre quatre pictos avant le bouton et replie les neuf limites ;
      « Pourquoi ton e-mail ? » porte le lien vers
      `https://github.com/jgouviergmail/LIA-Assistant/blob/main/apps/api/src/infrastructure/scheduler/demo_account_purge.py` ;
      sans démo ouverte, le bouton dit « Démo en pause ».
- [ ] Les lancer : échec attendu. Implémenter avec les textes de la spécification §8 ; la page ne monte plus
      `GuidedShowroom`.
- [ ] Les lancer : succès. Point de contrôle.

### Tâche 11 : vérification à l'image et compte rendu

- [ ] `task lint:frontend`, `pnpm exec tsc --noEmit --incremental false` (tas de 6 Go), vitest des fichiers
      touchés et des gardes i18n.
- [ ] Sur le dev : accueil, `/presentation`, `/demo`, en fr et en, à 1440, 390 et 320 px, clair et sombre ;
      démo coupée (état actuel) et démo ouverte (réponse simulée dans le navigateur).
- [ ] Captures envoyées au propriétaire ; Journal mis à jour.

---

## Journal

- 20/12, 00 h 40 : spécification et plan écrits. Logo refait et en place (hors plan, fait avant). La barre
  de lecture qui suit le défilement (§6 de la spécification) est reportée à la deuxième version, avec les
  bulles de BIP, `llms.txt` et les quatre autres langues.
- 20/12, 01 h 04 : le propriétaire tranche « LIA est un assistant (terme neutre) » : textes neufs, commentaires,
  spécification (décision 9), ce plan et le guide lia-design suivent. Les 34 « assistante » des textes
  antérieurs (FAQ, réglages, blog) restent un lot à proposer.
- 20/12, tâches 9 et 10 faites (registre `.superpowers/sdd/2026-12-20-refonte-accueil/progress.md`) : accueil
  assemblé, anciennes ancres redirigées, BIP flottant après le hero ; page /demo réécrite (hero avec ce
  qu'il faut savoir AVANT le bouton, e-mail expliqué à côté du bouton, mosaïque filtrée par les capacités
  du démonstrateur, visionneuse partagée), une seule lecture du démonstrateur par page. Restent pour la v2,
  AVANT tout commit : réécrire ou supprimer les six tests navigateur de l'ancienne page /demo avec le code
  des missions ; le glissement au doigt dans la visionneuse.
- 20/12, 02 h 30, tâche 11 : vérifié à l'image (accueil, /presentation, /demo ; fr et en ; 1440, 390 et 320 px ;
  clair et sombre ; démo coupée et ouverte simulée), sept défauts corrigés (registre). Captures envoyées. Suite
  complète : 28 504 verts ; les 7 rouges traités, sauf `tracked-imports` qui attend l'indexation des fichiers neufs.
  Fichiers neufs à INDEXER (51) : les dossiers `apps/web/src/components/landing/home/`,
  `apps/web/src/components/landing/demo-access/`, `apps/web/src/components/demo/`,
  `apps/web/src/app/[lng]/presentation/` ; et `apps/web/src/app/[lng]/demo/__tests__/page.test.tsx`,
  `apps/web/src/hooks/useDemoAvailability.ts` et son test, `apps/web/src/lib/public-demo-link.ts` et son test,
  `apps/web/src/lib/brand.ts`, `apps/web/src/lib/landing/capture-images.ts` et son test, la spécification et ce
  plan. Questions posées : Mac (l'installateur refuse), lot « assistante », journal du relais d'e-mail.
- 20/12, 11 h 45, décisions du propriétaire, faites et vérifiées : le nom « assistante » retiré des textes existants
  (traductions fr/de/es/it hors notes de version, guides Story et Why, cartes vivantes retraduites et réacceptées,
  libellés serveur) ; le relais d'e-mail du démonstrateur ne garde aucun journal (à redéployer avec la démo) ; le
  contrôle de types déclare 6 Go. Le Mac reste hors du texte (l'installateur le refuse).
- 21/12, 04 h 10, fait par la session des avatars 3D à la demande du propriétaire (« la nouvelle page de landing ne
  gère pas toutes les langues, seulement francais et anglais !!! ») : les 232 textes que l'allemand, l'espagnol,
  l'italien et le chinois copiaient de l'anglais sont traduits (`landing.home.*`, `showroom.access.*`,
  `landing.presentation_page.*`, `landing.nav.install`), en tutoiement, avec le vocabulaire déjà employé par
  l'application (Tagebuch / diario / 日记, Register, Tresor…). Chaque texte a été vérifié contre l'anglais (mêmes
  `{{…}}`, mêmes segments `|`, mêmes lignes). Restent identiques, à dessein : « Claire », « Pause » en allemand,
  « No » en espagnol et en italien. Le coût sous chaque réponse du rejeu n'est plus un texte traduit (il était
  écrit « 0,003 € » dans les six langues, l'anglais compris) : un nombre dans `day-replay-data.ts`, écrit par
  `formatEuro` dans la langue de la page (essai `DaySection.test.tsx`). Regardé à l'image en de, es, it, zh, au
  téléphone et à l'ordinateur : aucun débordement, aucun reste d'anglais. Les captures restent à refaire.
- 21/12, 06 h 30, constat de la même session (production de l'arbre, port 3977) : 23 parcours navigateur décrivent
  encore l'ancien accueil et échouent sur le nouveau, à réécrire ou retirer AVANT tout commit : `landing-seo` (6, le
  texte `landing.hero.subtitle_top`), `landing-video` (3, le bouton « Présentation » du hero), `landing-argument-reflow`
  (6, la section des arguments), `landing-mobile-overflow` (5, comparatif et scènes de l'ancienne /demo),
  `landing-nav-row` (2, le bandeau de version), `landing-day-pin` (1, la journée épinglée). Les parcours du
  compagnon et des avatars passent (59).
- 21/12, 17 h 10, fait par la même session à la demande du propriétaire (« Oui, réécris-les ») : les parcours de
  l'ancien accueil sont réécrits pour les nouvelles pages, 27 et non 23 (les deux balayages axe de l'accueil, clair et
  sombre, et deux parcours des images du blog le décrivaient aussi). Ce que chacun prouve désormais :
  `landing-seo`, le titre lu en une phrase (`title_a11y`) et l'accroche visible, dans les six langues ;
  `landing-argument-reflow`, à 320 px dans les six langues, l'accueil réponses ouvertes sans débordement ni mot qui
  dépasse sa boîte (le cadre du duel rogne), puis les arguments, leurs vignettes et la plateforme sur `/presentation` ;
  `landing-mobile-overflow`, à 375 et 320 px, le duel de l'accueil (cinq concurrents, six questions, rien de rogné),
  le comparatif sur `/presentation`, la page démo en pause puis ouverte (règles et capacités dépliées, visionneuse
  plein écran, flèches, Échap rend le focus), chaque section et chaque état de l'accueil, chaque section de
  `/presentation`, les deux pages dans les six langues et au plancher de 320 px ; `landing-nav-row`, « Nouveautés »
  et « Cartes » hors de la rangée à 1024 px et présents dans le menu, « Présentation » ouvre `/presentation`
  (marquée page courante), son bandeau renvoie à `/changelog`, « Nouveautés » ouvre `/changelog` ;
  `landing-day-pin`, la journée épinglée sur `/presentation` et, sur l'accueil, la journée rejouée qui avance seule,
  la pause qui la tient, le clic qui prend la main, les flèches, Début et Fin qui changent de jour, le texte des
  journées cachées présent dans la page, quatre scènes d'un coup sous mouvement réduit ; `landing-video`, le bouton
  « Le film (3 min) », la vidéo rangée en bas de l'accueil, les trois lignes du titre qui battent chacune à leur
  tour, BIP qui bat (celui du hero, puis le flottant) ; `blog-illustration-loading`, aucune illustration préchargée,
  l'accueil ne précharge que l'image fixe de BIP, `/presentation` rien ; `axe-public-pages`, l'accueil questions
  ouvertes, `/presentation` après un défilement complet (catalogues, infographies, deux onglets de galerie), `/demo`
  repérée par ses écrans.
- 21/12, même lot, défaut trouvé par le parcours vidéo et corrigé : le titre de l'accueil battait d'un seul bloc, un
  temps sur trois (mesuré : le mot et les deux lignes immobiles, le bloc à 1,037 toutes les 2,2 s environ), car une
  enveloppe séparait du `h1` les trois lignes que la feuille de style fait battre à tour de rôle
  (`.cosmos-hero-title > span:nth-child`). `HeroStage.tsx` : les trois lignes sont les premiers enfants du titre, la
  phrase des lecteurs d'écran après elles ; essai `HomeHero.test.tsx`, vu rouge sur l'ancienne structure.
  Constat : `InteractiveChatMockup` (et `landing.product_demo`) n'est plus monté nulle part depuis la nouvelle
  `/demo`, code mort à retirer en v2 avec les missions. Vérifié : 100 parcours publics et du compagnon verts sur la
  production de l'arbre (port 3977), `task lint:frontend` vert, types des parcours (`tsc --noEmit` dans `e2e`) verts,
  64 essais unitaires de l'accueil et des intégrations verts. Restent pour la v2 : les parcours du showroom guidé
  (`public-demo-showroom*`, `axe-public-demo-showroom`, `capture/public-demo-showroom`), qui ne tournent pas dans
  cette production.
