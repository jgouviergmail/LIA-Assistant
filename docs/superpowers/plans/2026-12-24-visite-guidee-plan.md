# Visite guidée du nouvel utilisateur — plan (24/12/2026)

> **Pour l'exécutant :** exécution EN LIGNE par une session dédiée, sur l'ordre du propriétaire, tâche par
> tâche, cases à cocher, en TDD. Aucun sous-agent. Git est au propriétaire : aucun commit, chaque « point de
> contrôle » liste les fichiers créés (à INDEXER) et supprimés. Revue adversariale à froid à la fin de
> chaque tâche, avant la suivante.

**But :** remplacer le dialogue de sept pages qui accueille un nouveau compte par une visite en trois actes,
présentée par le compagnon, dont les démonstrations se manipulent et dont les réglages choisis sont réels.

**Architecture :** un dialogue chargé à la demande (`next/dynamic`), monté dans la barrière d'erreur des
fonctionnalités, dont les étapes sont UNE table : chaque étape dit ce qu'elle exige de l'instance et du
compte, et tout ce qui compte les étapes en dérive. Une étape est un composant qui rend trois parts (les
mots de LIA, la scène, les choix) dans une mise en page commune ; ses démonstrations sont des suites de
moments rejouées par un seul hook, écrites d'avance, sans aucun appel réseau. Les réglages passent par
leurs portes existantes, et une phrase que l'application dit déjà n'est pas écrite une seconde fois. La fin
du parcours garde le contrat actuel.

**Pile :** Next.js 16 (App Router), React 19, TypeScript strict, Tailwind 4, react-i18next, vitest,
Playwright.

**Spécification :** `docs/superpowers/specs/2026-12-24-onboarding-tour-design.md` (la lire avant ; sa
section 13 dit ce que la relecture du code a changé, et pourquoi).

## Reprendre

**État au 24/12/2026, 8 h 35 : les dix tâches sont faites.** Une revue à froid, le soir sur la question
du propriétaire, a corrigé quatre défauts et ajouté une garde et un scénario (entrées de 18 h 54 et de
19 h 26 du Journal). Rien n'est commité ni déployé ; ce qui reste appartient au propriétaire et tient en
quatre lignes dans l'entrée de 8 h 35 du Journal (indexer les fichiers neufs, les deux entrées de journal
des versions à la release, la migration de données avec le prochain déploiement, une phrase du guide de
design s'il la veut). Pour toucher de nouveau à la visite, lire d'abord
`docs/technical/ONBOARDING_TOUR.md` (ses règles, comment la prouver), puis les trois dernières entrées
du Journal (preuves, limites connues). Ce qui suit dans cette section a servi à l'exécution.

Lire la fiche mémoire `project_onboarding_tour_redesign_2026_12_24`, puis les directives d'exécution du
propriétaire (`reference_owner_execution_directives`), la spécification, ce plan, et enfin le **Journal** en
bas. La maquette et ses sources sont hors dépôt, dans
`C:\Users\jgouv\LIA-sauvegardes\2026-12-24_parcours-accueil\` : `maquette\` est la version que le
propriétaire a validée, `maquette-v2\` la version corrigée, qui fait référence (`tour.js` porte les textes
et les enchaînements, `tour.css` les mesures et le mouvement). Ce plan dit ce qui s'en écarte.

Avant d'écrire : `ListAgents`, puis s'annoncer aux sessions ouvertes. Quatre voisinages sont partagés :

- `apps/web/locales/*/translation.json` : d'autres sessions y écrivent. Relire avant chaque écriture,
  modifier par chemin de clé (skill `lia-i18n`), jamais réécrire un fichier entier.
- `apps/web/src/components/user-guide/` et `src/lib/user-guide/` : travail NON commité d'une autre
  session. On en lit ; la tâche 8 y AJOUTE un fichier (`page-sentences.ts`), cette session prévenue avant,
  et rien de ce qui s'y trouve n'est modifié.
- `apps/web/src/components/theme-selector.tsx`, `src/lib/color-themes.ts`,
  `src/components/chat/ProactiveFeedbackButtons.tsx` : trois fichiers existants touchés à la marge (tâches
  5 et 7). Vérifier par `git status` qu'aucune session ne les a en cours avant d'y écrire.
- `apps/api/src` : toute écriture recharge `lia-api-dev` (~80 s). La tâche 9 y retire quatre lignes :
  prévenir avant.

Pièges connus à relire avant d'outiller : vitest se lance depuis PowerShell (sous Git Bash `vi.mock` est
ignoré) ; Playwright sur l'hôte (`reference_traps_index_2026_12d`) ; lire le guide de Next installé
(`apps/web/node_modules/next/dist/docs/`) avant `next/dynamic`.

Faits lus dans le code le 24/12, à ne pas redécouvrir :

- `next/dynamic` est un `React.lazy` sous un `Suspense` (`node_modules/next/dist/shared/lib/lazy-dynamic/`) :
  sous jsdom le composant arrive au tour suivant (`findByRole`), et un chargement qui échoue lève vers la
  barrière la plus proche.
- Les traductions sont découpées par route (`i18n/scoped-translations.ts`). La visite ne lit que la racine
  (`chat`, `common`, `eyes`, `errors`) et les portées du tableau de bord (`onboarding`, `dashboard`,
  `navigation`, `notifications`, `personality`, `heartbeat`, `interests`, `settings.theme`) ; jamais
  `user_guide.*` ni `faq.sections.*`, que ses pages ne reçoivent pas.
- Aucune garde n'interdit à `components/onboarding` d'importer `components/user-guide` (la seule frontière
  gardée est celle de l'éditeur de récurrence).
- Le compagnon flottant est en `z-30`, sous le voile du dialogue (`z-50`) : rien à faire pour lui.

## Contraintes globales

- Tutoiement. LIA est « un assistant », nommé, jamais « elle » ni un pronom à sa place ; dans la visite LIA
  parle à la première personne, sans accord qui marque un genre. Casse de phrase. Aucun emoji hors des
  personnalités.
- Aucune démonstration n'appelle un modèle, un fournisseur, l'API ou les données de la personne. Elle est
  étiquetée « Démonstration ».
- **Rien n'est montré que l'instance n'offre, ni affiché que le compte n'affiche.** Une étape, un avis, une
  ligne de coût, une phrase suivent la configuration de l'instance (`useAppConfig`) et le compte
  (`useAuth`) ; ce qui manque est absent, jamais grisé ni promis.
- **Une phrase que l'application dit déjà se lit par sa clé**, jamais par une clé neuve : noms des genres de
  message, libellés et accusés des avis, bouton et refus des notifications, éléments de la liste « Bien
  démarrer », réponses d'un brouillon, amorces du chat, phrases des pages.
- Un réglage choisi passe par SA porte et s'enregistre aussitôt, quelle que soit la fin de la visite.
- Aucun changement du compagnon : ni rig, ni modèle, ni théâtre. L'expression `speaking` n'est pas utilisée.
- Jetons de thème et primitives seulement (`Button`, `OptionCard`, `FilterChip`, `ActionChipButton`, coins
  14 px et 8 px, couleur de ligne par défaut) ; une seule courbe (`cubic-bezier(0.4, 0, 0.2, 1)`), trois
  durées (150, 250, 350 ms) ; opacité, translation et échelle seulement.
- Mouvement réduit : chaque suite est à son état FINAL d'emblée, rien ne joue seul.
- Téléphone d'abord : les mots, la scène, puis les choix ; les commandes de la visite font 44 px (un avis
  sous un message est la puce du chat, à la taille du chat) ; aucun défilement horizontal ; ce qui ne tient
  plus sur une ligne passe à la ligne, rien n'est resserré ; la bascule de mise en page suit la largeur du
  CADRE (requête de conteneur), jamais celle de la fenêtre.
- Six langues à parité de clés à la fin de chaque tâche (`task lint:i18n`). Le français s'écrit d'abord ;
  les cinq autres sont de vraies traductions, relues contre l'anglais.
- Aucun serveur ni migration, hors le retrait d'une constante morte (tâche 9).

## Points de vigilance

1. **Une couleur choisie qui disparaît au rechargement** : elle s'écrit dans le compte, comme dans les
   réglages — tâche 7, et le parcours au navigateur recharge la page.
2. **Une instance où la mémoire ou les initiatives sont coupées, un compte qui n'affiche pas les coûts** :
   l'étape, l'avis ou la ligne sont absents, et les comptes d'étapes suivent — tâches 1, 3, 4 et 5.
3. **La visite qui ne se charge pas** (déploiement entre deux chargements, réseau) : rien ne s'affiche, la
   page reste debout, la visite revient au chargement suivant — tâche 1.
4. **La liste des personnalités n'arrive pas** (erreur, liste vide) : l'étape du ton dit l'échec, n'offre
   aucune carte, et « Continuer » reste possible — tâche 6.
5. **Un appareil qui ne peut pas recevoir de notifications, ou qui les a refusées** : jamais un bouton qui
   échoue ni une phrase de la visite ; les mots sont ceux de l'application — tâche 5.
6. **L'enregistrement de fin se perd ou traîne** : le bouton pressé reste occupé et garde le clavier, un
   second appui n'envoie rien, un échec laisse la personne dans la visite — tâche 1.
7. **320 px, allemand, texte agrandi** : aucun défilement horizontal, le bouton principal toujours visible,
   aucun mot coupé ni collé au bord de sa case — tâche 10, à l'image.

## Fichiers

Sous `apps/web/src/` sauf mention contraire.

- Créer `components/onboarding/tour-steps.ts` — la table des étapes, ce que chacune exige, les étapes
  offertes.
- Créer `components/onboarding/tour-context.ts` — ce que le dialogue donne à ses étapes.
- Créer `components/onboarding/OnboardingTour.tsx` — le dialogue : cadre, avancement, navigation, fin.
- Créer `components/onboarding/OnboardingTourGate.tsx` — le chargement à la demande dans sa barrière.
- Modifier `components/onboarding/index.ts` — exporte la porte.
- Modifier `components/onboarding/OnboardingDialogContent.tsx` — dimensions du cadre, conteneur nommé.
- Créer `components/onboarding/useTimeline.ts`, `TypedLine.tsx`, `TourHost.tsx`, `TourStepLayout.tsx`.
- Créer `components/onboarding/demo/loop.ts` (les demandes et la règle du brouillon), `demo/day.ts` (les
  avis de la journée).
- Créer `components/onboarding/steps/` : `WelcomeStep.tsx`, `first-name.ts`, `LoopStep.tsx`,
  `MemoryStep.tsx`, `SignalStep.tsx`, `ToneStep.tsx`, `tone-cards.ts`, `LookStep.tsx`, `PlanStep.tsx`,
  `plan-pages.ts`, `StartStep.tsx`.
- Créer `styles/onboarding.css` — le mouvement de la visite, importé par `OnboardingTour.tsx` (comme
  `components/maps/MapsShell.tsx` importe `styles/maps.css`).
- Créer `hooks/useColorThemeChoice.ts` ; modifier `lib/color-themes.ts`, `components/theme-selector.tsx`
  (tâche 7).
- Créer `lib/user-guide/page-sentences.ts` (tâche 8).
- Modifier `components/chat/ProactiveFeedbackButtons.tsx` — deux tables exportées (tâche 5).
- Créer les essais sous `components/onboarding/__tests__/`, `hooks/__tests__/`, `lib/user-guide/__tests__/`,
  et `apps/web/e2e/smoke/onboarding-tour.spec.ts`.
- Modifier `app/[lng]/dashboard/DashboardLayoutClient.tsx`, `components/faq/FAQPageClient.tsx` — le nouveau
  nom du composant.
- Supprimer (tâche 9) `components/onboarding/OnboardingTutorial.tsx`, `OnboardingPageLayout.tsx`,
  `OnboardingIllustration.tsx`, `pages/` (7 fichiers), `__tests__/OnboardingTutorial.test.tsx`.
- Modifier (tâche 9) `lib/constants.ts`, `apps/api/src/core/constants.py`, quatre gardes.
- Modifier `apps/web/locales/{en,fr,de,es,it,zh}/translation.json` — `onboarding`, `faq.show_welcome`.

---

### Tâche 1 : la table des étapes, le cadre, la fin du parcours et la barrière

**Fichiers :** créer `tour-steps.ts`, `tour-context.ts`, `OnboardingTour.tsx`, `OnboardingTourGate.tsx`,
`__tests__/OnboardingTour.test.tsx`, `__tests__/OnboardingTourGate.test.tsx`, `__tests__/tour-steps.test.ts` ;
modifier `index.ts`, `OnboardingDialogContent.tsx`, `DashboardLayoutClient.tsx`, `FAQPageClient.tsx`,
`app/[lng]/dashboard/__tests__/layout-inactive-guard.test.tsx`, les six `translation.json`.

**Interfaces produites :**

```ts
// tour-steps.ts
export const TOUR_ACTS = ['understand', 'personalise', 'start'] as const;
export type TourAct = (typeof TOUR_ACTS)[number];
export const TOUR_STEP_IDS = ['welcome', 'loop', 'memory', 'signal', 'tone', 'look', 'plan', 'start'] as const;
export type TourStepId = (typeof TOUR_STEP_IDS)[number];
/** Ce que la visite sait de l'instance et du compte pour décider ce qu'elle montre. */
export interface TourOffer { config: AppConfig | null; user: User | null }
export interface TourStepDefinition { id: TourStepId; act: TourAct; offered?: (offer: TourOffer) => boolean }
export const TOUR_STEPS: readonly TourStepDefinition[]; // welcome…signal: understand ; tone, look: personalise ; plan, start: start
/** Les étapes que cette instance offre à ce compte, dans l'ordre de la table. */
export function offeredSteps(offer: TourOffer): readonly TourStepDefinition[];
export function stepsOfAct(steps: readonly TourStepDefinition[], act: TourAct): readonly TourStepDefinition[];

// tour-context.ts
export interface TourContextValue {
  lng: Language;
  offer: TourOffer;
  /** Les étapes offertes : tout ce qui les compte ou les nomme part d'ici. */
  steps: readonly TourStepDefinition[];
  /** Le cadre est étroit (moins de 860 px) : lu sur le cadre, pas sur la fenêtre. */
  narrow: boolean;
  /** Une fin est en route : toute porte de sortie refuse entre-temps. */
  busy: boolean;
  /** Enregistre la fin, PUIS navigue ; reste dans la visite si l'enregistrement échoue.
   *  `href` est déjà localisé (`chatDraftHref`, `guideHomeHref`, `helpHref`). */
  leave: (href: string) => Promise<boolean>;
  starter: ChatStarterId;
  setStarter: (id: ChatStarterId) => void;
}
export const TourContext: React.Context<TourContextValue | null>;
export function useTour(): TourContextValue; // lève hors de la visite

// OnboardingTour.tsx
export interface OnboardingTourProps { lng: Language; open: boolean; onComplete: () => void }
export function OnboardingTour(props: OnboardingTourProps): JSX.Element | null;
/** Une flèche tourne la page si elle vient du cadre lui-même, et pas d'un champ. */
export function arrowTurnsPage(target: EventTarget | null, frame: Element): boolean;

// OnboardingTourGate.tsx — index.ts : export { OnboardingTourGate as OnboardingTour } from './OnboardingTourGate';
export function OnboardingTourGate(props: OnboardingTourProps): JSX.Element;
```

Seule `memory` porte `offered` : `capabilityEnabled(config?.capabilities, 'memory', Boolean(config))` (la
règle de `lib/notifications/events.ts` pour une capacité sans drapeau de déploiement) ET
`user?.memory_enabled !== false`. Dans `OnboardingTour.tsx`, `STEP_VIEWS: Record<TourStepId, ComponentType>` :
une étape sans vue ne compile pas. Dans cette tâche chaque vue ne rend que son titre (`h2`,
`tabIndex={-1}`), les tâches 3 à 8 les remplissent.

- [ ] **Étape 1 : écrire les essais qui échouent** (`__tests__/OnboardingTour.test.tsx`, mêmes faux que
  l'ancien fichier pour `@/lib/api-client` et `@/hooks/useAuth`, traducteur identité, `useAppConfig` rendu
  par un faux qui honore sa forme `{ config, loading, error }` ; `configWith` part d'une vraie réponse de
  `/config` (celle de `e2e/fixtures/app-config.ts`, ou relevée sur le dev) et n'y change que l'état d'une
  capacité, parce qu'une fixture reflète ce que le serveur envoie ; la navigation est celle de
  `next/navigation`, dont `useRouter().push` est simulé par `pushMock`)

```tsx
it('the last step’s button persists the completion, then opens the chat with the chosen sentence', async () => {
  await renderAtLastStep(onComplete);
  await userEvent.click(screen.getByRole('button', { name: /onboarding\.nav\.open_chat/ }));
  expect(patchMock).toHaveBeenCalledWith('/auth/me/onboarding-preference', { onboarding_completed: true });
  expect(onComplete).toHaveBeenCalled();
  expect(pushMock).toHaveBeenCalledWith(chatDraftHref('fr', 'chat.starters.capabilities'));
});
it('does not navigate when the completion fails, and stays on the step', async () => {
  patchMock.mockRejectedValueOnce(new Error('boom'));
  await renderAtLastStep(onComplete);
  await userEvent.click(screen.getByRole('button', { name: /onboarding\.nav\.open_chat/ }));
  expect(onComplete).not.toHaveBeenCalled();
  expect(pushMock).not.toHaveBeenCalled();
  expect(screen.getByRole('heading', { name: /onboarding\.start\.title/ })).toBeInTheDocument();
});
it('the skip button persists and closes', …);            // porté tel quel
it('keeps the busy skip button focused and saves once', …); // porté : toHaveFocus, aria-busy, 1 appel
it('moves with the arrows and gives the focus to the step’s title', async () => {
  render(<OnboardingTour lng="fr" open onComplete={vi.fn()} />);
  await userEvent.keyboard('{ArrowRight}');
  expect(screen.getByRole('heading', { name: /onboarding\.loop\.title/ })).toHaveFocus();
  await userEvent.keyboard('{ArrowLeft}');
  expect(screen.getByRole('heading', { name: /onboarding\.welcome\.title/ })).toHaveFocus();
});
it('counts the steps this instance offers', () => {
  mockAppConfig(configWith({ memory: false }));   // une vraie réponse de `/config`, l'état d'UNE capacité changé
  render(<OnboardingTour lng="fr" open onComplete={vi.fn()} />);
  expect(tSpy).toHaveBeenCalledWith('onboarding.step_count', { current: 1, total: TOUR_STEPS.length - 1 });
});
it('walks past a step that is not offered, in both directions', …); // mémoire coupée : loop → signal → loop
it('opens once the instance has answered, or failed to', () => {
  mockAppConfig(null);                       // config: null, error: null
  const { rerender } = render(<OnboardingTour lng="fr" open onComplete={vi.fn()} />);
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  mockAppConfig(null, new Error('down'));    // l'inconnu est fermé : la visite s'ouvre sans la mémoire
  rerender(<OnboardingTour lng="fr" open onComplete={vi.fn()} />);
  expect(screen.getByRole('dialog')).toBeInTheDocument();
});
it('a completion already recorded replays and closes the same way', …); // rejeu depuis l'Aide : PATCH envoyé, onComplete appelé
```

`__tests__/tour-steps.test.ts` : chaque acte a au moins une étape TOUJOURS offerte, les identifiants sont
uniques, l'ordre des actes ne revient jamais en arrière ; `offeredSteps` rend les huit quand la mémoire est
offerte, sept quand la capacité est coupée, sept quand `user.memory_enabled` est `false`, sept tant que la
configuration est inconnue. `arrowTurnsPage` : vrai pour un bouton du cadre, faux pour un `input` du cadre,
faux pour un nœud hors du cadre (ce qu'un portail remonte à son parent React).

`__tests__/OnboardingTourGate.test.tsx` :

```tsx
vi.mock('../OnboardingTour', () => { throw new Error('chunk'); });
it('a tour that does not load shows nothing and leaves the page standing', async () => {
  render(<><p>page</p><OnboardingTourGate lng="fr" open onComplete={vi.fn()} /></>);
  await waitFor(() => expect(loggerError).toHaveBeenCalled());   // l'échec est dit (`logger.error`)
  expect(screen.getByText('page')).toBeInTheDocument();
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(screen.queryByText('errors.featureErrorBoundary.retryButton')).not.toBeInTheDocument();
});
```

- [ ] **Étape 2 :** `pnpm vitest run src/components/onboarding` (PowerShell) → ÉCHEC, modules absents.
- [ ] **Étape 3 : écrire `tour-steps.ts`, `tour-context.ts`, `OnboardingTour.tsx`.** La fin reprend
  `handleDismiss` et `handleActionNavigate` de `OnboardingTutorial.tsx` sans en changer le comportement
  (`apiClient.patch`, `refreshUser` en arrière-plan, `toast.error(t('common.error'))`), les boutons par
  `usePressedButton`. La navigation passe par `useRouter` de `next/navigation`, avec des adresses déjà
  localisées. Le dialogue rend `null` tant que `useAppConfig()` n'a ni configuration ni erreur : les étapes
  ne changent pas de nombre sous les yeux. Le rang courant est un identifiant d'étape, pas un indice : une
  étape qui cesse d'être offerte ramène à la précédente offerte. La largeur du cadre est lue par
  `useElementWidth` (`hooks/useElementWidth.ts`) ; `narrow` vaut `width !== null && width < 860`. Barre du
  haut : la marque (`LIA_MARK_SRC`), `onboarding.brand`, les actes (une barre par étape offerte,
  `aria-label` `onboarding.progress_label`), `onboarding.skip` ; en cadre étroit elle tient sur UNE ligne :
  la marque, le nom de l'acte en cours, les barres, `onboarding.skip_short` ; sous 360 px le nom de l'acte
  disparaît (mesuré à 320 px sur la maquette : 2 px de trop avec « Personnaliser », davantage en allemand).
  Barre du bas : `common.previous`, `onboarding.step_count` annoncé poliment (`aria-live="polite"`), le
  bouton principal (`nav.begin` à la première étape, `nav.open_chat` à la dernière, `nav.continue`
  ailleurs). Flèches gauche et droite sur le dialogue, filtrées par `arrowTurnsPage`. Échap et clic dehors
  restent sans effet.
- [ ] **Étape 4 : `OnboardingTourGate.tsx`** : `dynamic(() => import('./OnboardingTour').then(m =>
  m.OnboardingTour), { ssr: false })` dans `<FeatureErrorBoundary feature="onboarding-tour"
  fallback={<></>}>` (un fragment : la barrière prend `null` pour « pas de repli » et dessine alors sa
  carte).
- [ ] **Étape 5 : `OnboardingDialogContent.tsx`** : `lg:max-w-6xl`, hauteur inchangée, `@container/tour` sur
  le contenu ; le titre et la description masqués gardent leurs clés.
- [ ] **Étape 6 : brancher** `index.ts`, `DashboardLayoutClient.tsx`, `FAQPageClient.tsx`. Dans
  `layout-inactive-guard.test.tsx`, attendre le bouton (`await screen.findByRole('button', { name:
  'onboarding.skip' })`) : il arrive désormais avec son propre fichier. Si jsdom ne le résout pas, ce
  fichier d'essai remplace `next/dynamic` par un `React.lazy` du même chargeur, jamais par un faux de la
  visite.
- [ ] **Étape 7 : textes** (six langues), sous `onboarding` : `skip` (« Passer la visite »), `skip_short`
  (« Passer »), `dialog_title` (« Visite guidée de LIA »), `dialog_description` (« Comprendre comment LIA
  travaille, choisir son ton et son visage, et faire ta première demande. » : aucun nombre d'étapes),
  `brand` (« Visite guidée »), `progress_label` (« Avancement de la visite »), `step_count` (« Étape
  {{current}} sur {{total}} »), `demo` (« Démonstration »), `replay` (« Rejouer »), `acts.understand`
  (« Comprendre »), `acts.personalise` (« Personnaliser »), `acts.start` (« Démarrer »), `nav.begin`
  (« Commencer la visite »), `nav.continue` (« Continuer »), `nav.open_chat` (« Ouvrir le chat »), et le
  `title` de chaque étape (tâches 3 à 8). Les anciennes clés restent jusqu'à la tâche 9.
- [ ] **Étape 8 :** `pnpm vitest run src/components/onboarding "src/app/[lng]/dashboard/__tests__/layout-inactive-guard.test.tsx"`
  → VERT ; `task lint:i18n` → vert.
- [ ] **Point de contrôle :** fichiers créés et modifiés notés au Journal ; revue à froid.

### Tâche 2 : l'hôte, la scène et le temps

**Fichiers :** créer `useTimeline.ts`, `TypedLine.tsx`, `TourHost.tsx`, `TourStepLayout.tsx`,
`styles/onboarding.css`, `__tests__/useTimeline.test.ts`, `__tests__/TourStepLayout.test.tsx`,
`__tests__/TourHost.test.tsx`.

**Interfaces produites :**

```ts
/** Le moment atteint, de 0 à delays.length ; repart de 0 quand `run` change ; d'emblée à la fin sans mouvement. */
export function useTimeline(delays: readonly number[], run?: string | number): number;
/** Une phrase qui s'écrit ; sa place est réservée, le lecteur d'écran la reçoit entière. */
export function TypedLine(props: { text: string }): JSX.Element;
export function TourHost(props: { line: string; expression: EyeExpression; size?: 'regular' | 'hero' }): JSX.Element;
export interface TourStepLayoutProps {
  line: string; expression: EyeExpression; hostSize?: 'regular' | 'hero';
  title: string; lede: string;
  stage: ReactNode; stageLabel: string; onReplay?: () => void;
  children?: ReactNode; // les choix
}
export function TourStepLayout(props: TourStepLayoutProps): JSX.Element;
```

- [ ] **Étape 1 : essais.**

```ts
it('reaches each moment after its delay, and the end after the last', () => {
  vi.useFakeTimers();
  const { result } = renderHook(() => useTimeline([100, 200]));
  expect(result.current).toBe(0);
  act(() => vi.advanceTimersByTime(100)); expect(result.current).toBe(1);
  act(() => vi.advanceTimersByTime(200)); expect(result.current).toBe(2);
});
it('starts again when its run changes', …);                 // run: 'a' → 'b' ⇒ 0
it('stands at the end at once when motion is reduced', …);  // matchMedia simulé ⇒ 2 dès le premier rendu
it('leaves no timer behind when it unmounts', …);           // vi.getTimerCount() === 0
```

```tsx
it('lays the words, then the stage, then the choices, in the order they are read', () => {
  render(<TourStepLayout {...props}><button>choix</button></TourStepLayout>);
  const order = [screen.getByRole('heading', { level: 2 }), screen.getByRole('region', { name: props.stageLabel }), screen.getByRole('button', { name: 'choix' })];
  expect(order[0].compareDocumentPosition(order[1]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(order[1].compareDocumentPosition(order[2]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});
it('hands the line whole to a screen reader while it is being written', …); // texte entier présent, la part tapée aria-hidden
```

`__tests__/TourHost.test.tsx` (`EyesFace` remplacé par un témoin qui écrit ses propriétés) : le style est
celui de `useEyesWidgetStore`, la variante celle de `useLiaGender`, `gaze` vaut `null`, `allowSleep` vaut
`false` ; la taille est `lg` en cadre large et `md` en cadre étroit, `xl` et `lg` en `hero` ; tant que le
moteur n'est pas arrivé, un modèle 3D montre son image fixe (`modelAssets(style, variant).still`).

- [ ] **Étape 2 :** lancer → ÉCHEC.
- [ ] **Étape 3 : écrire.** `useTimeline` lit `prefersReducedMotion` (`lib/utils/motion`) une fois au
  montage. `TourHost` dessine `EyesFace` comme le héros de l'accueil public
  (`components/landing/home/HeroCompanion.tsx`) : moteur chargé à part (`next/dynamic`, l'image fixe du
  modèle pour `loading`), `gaze={null}`, l'`expression` donnée, vivant, `allowSleep={false}`. Sa taille est
  un préréglage du moteur, jamais une échelle CSS : un compagnon se dessine en `em` et son préréglage EST
  son échelle (`styles/eyes.css` : cadre de 78, 114 et 166 px pour `md`, `lg`, `xl` d'un modèle 3D). Sans
  mouvement ou onglet caché, la pose est fixe, par la porte existante (`useSpiritPlayback`,
  `components/spirit/playback.ts`, comme `SelectedCompanionPortrait`). La bulle est du côté de LIA, coin
  bas droit carré. `TourStepLayout` : au bureau deux colonnes (mots et choix centrés à gauche, scène à
  droite, aussi haute que le cadre et plus haute si sa scène le demande : alors le corps défile) ; en cadre
  étroit (`@max-[859px]/tour`) une colonne, dans l'ordre du DOM. La scène est une `section` nommée par
  `stageLabel`, sur un fond pointé écrit en classes (`radial-gradient` de la couleur de ligne, pas de
  18 px : la recette de `.guide-ground`, dont la feuille n'est chargée que par les pages du guide), avec le
  bouton `onboarding.replay` quand `onReplay` est donné. Quand une démonstration ajoute un moment, le CORPS
  de la visite défile (jamais la page) pour le garder visible, sauf sans mouvement : la scène marque son
  dernier moment (`data-tour-latest`) et la mise en page le suit. Mesures et mouvement : ceux de
  `maquette-v2/tour.css`.
- [ ] **Étape 4 :** lancer → VERT.
- [ ] **Point de contrôle :** Journal ; revue à froid ; à l'image, dans `lia-web-dev`, à 390 px et 1440 px
  sur l'étape vide : l'hôte est net à `md`, `lg` et `xl`, son image fixe tient sa place avant le moteur, et
  sa vie au repos ne contredit pas l'expression donnée (sinon `life={false}`, la manière des aperçus des
  réglages : les deux sont des propriétés existantes). Le compagnon flottant reste sous le voile.

### Tâche 3 : « Faisons connaissance »

**Fichiers :** créer `steps/WelcomeStep.tsx`, `steps/first-name.ts`, `__tests__/WelcomeStep.test.tsx`,
`__tests__/first-name.test.ts` ; textes.

**Interfaces produites :**

```ts
/** Le premier mot du nom, ou null : un nom que le compte ne tient pas ne se devine pas. */
export function firstNameOf(fullName: string | null | undefined): string | null;
```

**Consomme :** `TourStepLayout`, `useTimeline`, `useTour()` (`steps`), `useAuth().user.full_name`.

- [ ] **Étape 1 : essais.**

```ts
it.each([
  ['Alex Martin', 'Alex'], ['  Alex  ', 'Alex'], ['Jean-Pierre Dupont', 'Jean-Pierre'], ['王小明', '王小明'],
  ['', null], ['   ', null], [null, null], [undefined, null],
])('reads the first word of %j', (name, expected) => expect(firstNameOf(name)).toBe(expected));
```

```tsx
it('greets by the first name when the account holds one', …);   // t('onboarding.welcome.line_named', { name: 'Alex' })
it('greets without a name otherwise', …);                       // t('onboarding.welcome.line')
it('lists, act by act, the steps that follow and counts them', () => {
  renderWelcome();                                              // les huit étapes offertes
  expect(tSpy).toHaveBeenCalledWith('onboarding.welcome.steps', { count: 3 });  // loop, memory, signal
  expect(screen.getByText('onboarding.memory.programme')).toBeInTheDocument();
});
it('names no step this instance does not offer, and opens on another sentence', () => {
  renderWelcome({ memory: false });
  expect(tSpy).toHaveBeenCalledWith('onboarding.welcome.steps', { count: 2 });
  expect(screen.queryByText('onboarding.memory.programme')).not.toBeInTheDocument();
  expect(screen.getByText('onboarding.welcome.lede_plain')).toBeInTheDocument();
});
it('shows the whole programme at once when motion is reduced', …);
```

- [ ] **Étape 2 :** lancer → ÉCHEC. **Étape 3 :** écrire. Le programme a une ligne par acte : son icône,
  son nom, les étapes qui SUIVENT (l'étape de bienvenue ne s'annonce pas elle-même), chacune par sa clé
  `programme`, séparées par un point médian, et leur nombre. L'expression va de `sleep` à `joy` au fil des
  moments (`sleep`, `sleepy`, `neutral`, `joy`, délais 900, 520, 380 ms). **Étape 4 :** lancer → VERT.
- [ ] **Textes** `onboarding.welcome` : `line` « Bonjour ! Moi, c'est LIA. » ; `line_named` « Bonjour
  {{name}} ! Moi, c'est LIA. » ; `title` « Faisons connaissance. » ; `lede` « Je suis ton assistant personnel.
  J'apprends à te connaître, je te fais signe au bon moment, et j'agis pour toi : rien ne part sans ton
  accord. » ; `lede_plain` (mémoire non offerte) « Je suis ton assistant personnel. Tu me demandes avec tes
  mots, je te fais signe au bon moment, et j'agis pour toi : rien ne part sans ton accord. » ; `stage_label`
  « Au programme » ; `steps_one` « {{count}} étape », `steps_other` « {{count}} étapes » ; `replay_hint` « Tu
  pourras revoir cette visite à tout moment, depuis l'Aide. » Et, dans chaque étape qui suit, sa clé
  `programme` : `loop` « Comment j'agis », `memory` « Ce que je retiens », `signal` « Quand je te fais
  signe », `tone` « Mon ton », `look` « Mon visage, tes couleurs », `plan` « Le plan de l'application »,
  `start` « Ta première demande ».
- [ ] **Point de contrôle.**

### Tâche 4 : « Tu demandes, je prépare, tu décides »

**Fichiers :** créer `demo/loop.ts`, `steps/LoopStep.tsx`, `__tests__/loop.test.ts`,
`__tests__/LoopStep.test.tsx` ; textes.

**Interfaces produites :**

```ts
export const LOOP_SCENARIO_IDS = ['mail', 'day', 'place'] as const;
export type LoopScenarioId = (typeof LOOP_SCENARIO_IDS)[number];
export type DraftState = 'waiting' | 'edited' | 'sent' | 'cancelled';
/** `sent` et `cancelled` sont finals ; `edit` laisse la réponse ouverte. */
export function answerDraft(state: DraftState, answer: 'confirm' | 'edit' | 'cancel'): DraftState;
```

Seul `mail` finit sur un brouillon ; `day` et `place` ne font que lire. Ce que personne ne manipule est
dessiné par le guide (`SceneBeatView`, `components/user-guide/scene-beats.tsx`, moments `ask`, `answer`,
`work`, `done`, avec les mots de la visite) ; ce que la personne manipule est de la visite : la carte du
brouillon, dont les trois réponses sont de vrais `Button` sous leurs libellés réels
(`chat.hitl.actions.confirm`, `.edit`, `.cancel`), et la pastille neutre d'une annulation ou d'une lecture
(celle du guide ne sait dire qu'un succès).

- [ ] **Étape 1 : essais.** `__tests__/loop.test.ts` : `answerDraft` pour les douze couples (état, réponse) ;
  `sent` et `cancelled` ne bougent plus.

```tsx
it('waits on a draft the person can confirm', async () => {
  render(<LoopStep />, { wrapper: tour });                      // sans mouvement, donc à l'état final
  await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.confirm' }));
  expect(screen.getByText('onboarding.loop.sent')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'chat.hitl.actions.confirm' })).not.toBeInTheDocument();
});
it('shows no cost to an account that does not display it', async () => {
  render(<LoopStep />, { wrapper: tourFor({ tokens_display_enabled: false }) });
  await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.confirm' }));
  expect(tSpy).not.toHaveBeenCalledWith('onboarding.loop.cost', expect.anything());
  expect(screen.getByText('onboarding.loop.lines.sent')).toBeInTheDocument();
});
it('shows it, and says so, to an account that does', async () => {
  render(<LoopStep />, { wrapper: tourFor({ tokens_display_enabled: true }) });
  await userEvent.click(screen.getByRole('button', { name: 'chat.hitl.actions.confirm' }));
  expect(tSpy).toHaveBeenCalledWith('onboarding.loop.cost', { tokens: formatNumber(1842, 'fr'), cost: formatEuro(0.004, 3, 'fr') });
  expect(screen.getByText('onboarding.loop.lines.sent_cost')).toBeInTheDocument();
});
it('cancelling sends nothing and says so', …);          // 'onboarding.loop.cancelled'
it('editing shortens the draft and keeps the three answers', …); // 'scenarios.mail.draft_short' affiché, trois boutons présents
it('a request that only reads shows no approval', async () => {
  await userEvent.click(screen.getByRole('button', { name: 'onboarding.loop.scenarios.day.chip' }));
  expect(screen.queryByRole('button', { name: 'chat.hitl.actions.confirm' })).not.toBeInTheDocument();
});
it('marks the gesture being played', …);                // aria-current sur le geste en cours
```

- [ ] **Étapes 2 à 4 :** ÉCHEC, écrire, VERT. Les trois gestes sont une liste à côté de la scène au bureau,
  une barre au-dessus d'elle en cadre étroit (une seule des deux affichée) ; sous 360 px un libellé de la
  barre peut prendre deux lignes, et les trois réponses du brouillon passent à la ligne au lieu de se
  serrer (mesuré à 320 px : 9 px de trop, puis « Confirmer » collé aux bords de son bouton). La ligne de
  coût et la phrase qui en parle ne sont rendues que si `user.tokens_display_enabled` : 1 842 jetons et
  0,004 € pour le mail, 1 204 et 0,002 € pour une lecture, écrits par `formatNumber(valeur, langue)` et
  `formatEuro(valeur, 3, langue)` (`lib/format` : les décimales avant la langue), la langue par
  `languageOf(i18n.language)`. Expression de l'hôte : `attentive` pendant la saisie, `searching` pendant les étapes,
  `question` devant le brouillon, `joy` après un envoi ou une lecture, `neutral` après une annulation.
- [ ] **Textes** `onboarding.loop` : `line` « Écris-moi comme tu parlerais à quelqu'un. » ; `title` « Tu
  demandes, je prépare, tu décides. » ; `lede` « Aucune commande à apprendre. Je te montre mes étapes, et
  j'attends ton accord avant tout ce qui t'engage. » ; `stage_label` « Démonstration du chat » ; `composer`
  « Écris ta demande… » ; `note` « Données fictives : rien n'est envoyé. Tes vrais mails et ton agenda
  arrivent avec tes comptes reliés. » ; `try` « Essaie une autre demande » ; `cost` « {{tokens}} jetons ·
  {{cost}} » ; `gestures.ask` « Tu demandes », `ask_text` « À l'écrit ou à voix haute, avec tes mots. » ;
  `gestures.prepare` « Je cherche et je prépare », `prepare_short` « Je prépare », `prepare_text` « Dans tes
  mails, ton agenda, tes documents et sur le web. » ; `gestures.decide` « Tu décides », `decide_text` « Je
  te montre ce qui est prêt : tu confirmes, tu modifies ou tu annules. » ; `scenarios.mail` : `chip` « Un
  mail », `ask` « Réponds à Camille que je serai là jeudi », `work_mail` « Tes mails », `work_agenda` « Ton
  agenda », `draft_title` « Mail à Camille », `draft_hello` « Bonjour Camille, », `draft_body` « Avec
  plaisir, à jeudi midi ! », `draft_short` « Avec plaisir, à jeudi ! » ; `scenarios.day` : `chip` « Ma
  journée », `ask` « Comment se présente ma journée ? », `work_agenda` « Ton agenda », `work_weather` « La
  météo », `work_mail` « Tes mails », `answer` « Trois rendez-vous, de la pluie vers 16 h, et un mail de
  Camille qui attend ta réponse. », `closing` « Une simple lecture : rien à valider » ; `scenarios.place` :
  `chip` « Un restaurant », `ask` « Où dîner italien ce soir, près de chez moi ? », `work_places` « Les
  lieux autour de toi », `work_reviews` « Les avis », `answer` « Chez Rosa, à 8 minutes à pied, ouvert
  jusqu'à 23 h. », `closing` « Une simple recherche : rien à valider » ; `sent` « Mail envoyé » ; `cancelled`
  « Rien n'est parti » ; `lines.waiting` « À toi : confirme, modifie ou annule. », `lines.edited` « Plus
  court ? Voilà. Autre chose à changer ? », `lines.sent` « C'est parti. », `lines.sent_cost` « C'est parti.
  Et tu vois ce que ça a coûté. », `lines.cancelled` « Annulé. Rien ne part sans toi. », `lines.read` « Ici,
  je n'ai fait que lire : rien à valider. » ; `programme` (tâche 3).
- [ ] **Point de contrôle.**

### Tâche 5 : « Je retiens » et « Je te fais signe »

**Fichiers :** créer `steps/MemoryStep.tsx`, `steps/SignalStep.tsx`, `demo/day.ts`,
`__tests__/MemoryStep.test.tsx`, `__tests__/SignalStep.test.tsx`, `__tests__/day.test.ts` ; modifier
`components/chat/ProactiveFeedbackButtons.tsx` ; textes.

**Interfaces produites et consommées :**

```ts
// components/chat/ProactiveFeedbackButtons.tsx — ses deux tables privées (`CONTRACTS`, `VERDICT_UI`),
// exportées sous un nom qui dit d'où elles viennent, avec l'interface `KindContract` ; leur contenu ne change pas
export const PROACTIVE_FEEDBACK_CONTRACTS: Record<ProactiveFeedbackKind, KindContract>; // verdicts, ns
export const PROACTIVE_VERDICT_UI: …;                                                   // icône, labelKey, toastKey

// demo/day.ts
export type DayMoment = 'morning' | 'noon' | 'evening';
export interface DayNotice { event: NotificationEvent; moment: DayMoment; feedback: ProactiveFeedbackKind | null }
export const DAY_NOTICES: readonly DayNotice[]; // heartbeat (matin, 'heartbeat'), interest (midi, 'interest'), reminder (soir, null)
/** Les avis des genres de message que l'instance offre à ce compte, dans l'ordre de la journée. */
export function offeredNotices(config: AppConfig | null, superuser: boolean): readonly DayNotice[];
```

**Consomme :** `notificationEventOffered`, `noticeEventLabelKey`, `NOTIFICATION_EVENT_ICONS`
(`lib/notifications/events.ts`) ; `ActionChipButton` ; `useFCMToken()` (`isSupported`, `isConfigured`),
`NotificationPrompt` ; `SETTINGS_SEARCH_META.heartbeat.titleKey`.

- [ ] **Étape 1 : essais.**

```tsx
it('erasing the memory changes the answer, restoring it brings it back', async () => {
  render(<MemoryStep />, { wrapper: tour });
  expect(screen.getByText('onboarding.memory.answer_kept')).toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'onboarding.memory.erase' }));
  expect(screen.getByText('onboarding.memory.answer_erased')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'onboarding.memory.restore' })).toHaveFocus();
  await userEvent.click(screen.getByRole('button', { name: 'onboarding.memory.restore' }));
  expect(screen.getByText('onboarding.memory.answer_kept')).toBeInTheDocument();
});
```

`__tests__/day.test.ts` : `offeredNotices` rend les trois quand tout est offert ; le rappel seul quand les
initiatives et les centres d'intérêt sont coupés ; jamais zéro (un rappel est toujours câblé) ; chaque
`feedback` non nul est une clé de `PROACTIVE_FEEDBACK_CONTRACTS`.

```tsx
it('names each notice as the application names its kind of message', () => {
  render(<SignalStep />, { wrapper: tour });
  for (const event of ['heartbeat', 'interest', 'reminder'])
    expect(screen.getByText(noticeEventLabelKey(event))).toBeInTheDocument();
});
it('shows only the kinds this instance sends, and says nothing of the others', () => {
  render(<SignalStep />, { wrapper: tourFor({ heartbeat: false, interests: false }) });
  expect(screen.queryByText(noticeEventLabelKey('heartbeat'))).not.toBeInTheDocument();
  expect(screen.getByText(noticeEventLabelKey('reminder'))).toBeInTheDocument();
  expect(screen.getByText('onboarding.signal.lede_reminders')).toBeInTheDocument();
  expect(screen.queryByText(/onboarding\.signal\.settings_hint/)).not.toBeInTheDocument();
});
it('offers the chat’s verdicts, as many as the chat does, and none on a reminder', () => {
  render(<SignalStep />, { wrapper: tour });
  expect(within(notice('heartbeat')).getAllByRole('button')).toHaveLength(2);
  expect(within(notice('interest')).getAllByRole('button')).toHaveLength(3);
  expect(within(notice('reminder')).queryAllByRole('button')).toHaveLength(0);
  expect(within(notice('interest')).getByRole('button', { name: 'interests.feedback.block' })).toBeInTheDocument();
});
it('a verdict is final, and LIA answers it in the application’s words', async () => {
  render(<SignalStep />, { wrapper: tour });
  await userEvent.click(within(notice('heartbeat')).getByRole('button', { name: 'heartbeat.feedback.dislike' }));
  expect(screen.getByText('heartbeat.feedback.disliked')).toBeInTheDocument();
  const other = within(notice('heartbeat')).getByRole('button', { name: 'heartbeat.feedback.like' });
  expect(other).toHaveAttribute('aria-disabled', 'true');
  await userEvent.click(other);
  expect(other).toHaveAttribute('aria-pressed', 'false');
});
it.each([
  [{ isSupported: false, isConfigured: true }, 'notifications.unsupported'],
  [{ isSupported: true, isConfigured: false }, 'notifications.not_configured'],
])('a device that cannot receive them reads the application’s own sentence, with no button', (fcm, sentence) => {
  mockFcm(fcm); render(<SignalStep />, { wrapper: tour });
  expect(screen.getByText(sentence)).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'notifications.enable_button' })).not.toBeInTheDocument();
});
it('opens the application’s prompt, and says « activées » only once it has enrolled the device', async () => {
  mockFcm({ isSupported: true, isConfigured: true, permissionStatus: 'granted' });  // accordé n'est pas inscrit
  render(<SignalStep />, { wrapper: tour });
  expect(screen.queryByText('onboarding.signal.allowed')).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole('button', { name: 'notifications.enable_button' }));
  act(() => promptProps().onSuccess('token'));
  expect(screen.getByText('onboarding.signal.allowed')).toBeInTheDocument();
});
it('an arrow pressed inside the prompt does not turn the tour’s page', …); // visite entière, étape `signal` : ArrowRight dans le dialogue de l'invite ⇒ le titre de l'étape reste
```

- [ ] **Étapes 2 à 4 :** ÉCHEC, écrire, VERT. Le souvenir gardé ou effacé est un état local de l'étape. Le
  bouton d'effacement est rouge au repos (ADR-207) ; le bouton qui remplace celui qu'on vient de presser
  prend le clavier (`useArrivalFocus`). Un avis porte l'icône et le nom de son genre, une heure, une phrase
  de la visite, et, s'il a des verdicts, la rangée des puces du chat sous ses mots (comme la rangée
  d'actions sous une bulle) : icône, libellé (`<ns>.<labelKey>`) et accusé (`<ns>.<toastKey>`) viennent des
  deux tables exportées, aucun appel ne part. La carte des notifications montre `notifications.unsupported`
  ou `notifications.not_configured` quand le hook le sait avant tout appui, sinon le bouton
  `notifications.enable_button`, qui ouvre `NotificationPrompt` : un refus du navigateur, un iPhone à
  installer d'abord, des notifications déjà actives sont dits par l'invite, dans ses mots. En cadre étroit
  la carte est un titre puis son bouton sur toute la largeur (un bouton à côté du titre ne laissait aux
  mots qu'une colonne illisible). Expression de l'hôte : mémoire `attentive`, `joy` quand le fait est
  retenu, `thinking` avant la réponse, `question` après un effacement ; journée `attentive`, `focused`,
  `joy` au fil des avis, `joy` une fois l'appareil inscrit.
- [ ] **Textes** `onboarding.memory` : `line` « Tu n'auras pas à te répéter. » ; `title` « Je retiens ce qui
  compte pour toi. » ; `lede` « Tes proches, tes goûts, tes règles : je les note au fil de nos discussions, et
  je m'en sers des semaines plus tard. » ; `stage_label` « Démonstration de la mémoire » ; `say` « Au fait, je
  ne mange pas de viande. » ; `panel` « Ce que je retiens » ; `fact` « Ne mange pas de viande » ; `fact_meta`
  « Retenu aujourd'hui, dans le chat » ; `later` « Trois semaines plus tard » ; `ask` « Une idée de dîner pour
  samedi ? » ; `answer_kept` « Des lasagnes aux épinards : sans viande, comme tu aimes. » ; `answer_erased` « Un
  bœuf bourguignon, à préparer la veille ? » ; `erase` « Effacer ce souvenir » ; `erased` « Souvenir effacé. » ;
  `restore` « Rétablir » ; `hint_erase` « Efface ce souvenir : ma réponse change. » ; `hint_restore`
  « Rétablis-le : ma réponse revient. » ; `lines.erased` « Oublié. Je ne sais plus que tu évites la viande. » ;
  `lines.restored` « Je m'en souviens de nouveau. » ; `reads` « Tout se lit », `corrects` « Tout se corrige »,
  `erases` « Tout s'efface » ; `reads_short` « Se lit », `corrects_short` « Se corrige », `erases_short`
  « S'efface » ; `secret` « Je ne retiens ni mot de passe ni numéro de carte, même si tu me le demandes. »
  (la règle de `memory_extraction_prompt.txt`) ; `programme` (tâche 3).
- [ ] **Textes** `onboarding.signal` : `line` « Je ne parle pas seulement quand tu m'écris. » ; `title` « Je te
  fais signe au bon moment. » ; `lede` (une initiative ou un centre d'intérêt est offert) « Mes rappels
  arrivent à l'heure dite. Et si tu actives mes initiatives, je prends les devants : la pluie avant de
  sortir, une nouvelle sur un sujet que tu suis. » ; `lede_reminders` (sinon) « Mes rappels arrivent à
  l'heure dite : tu me dis quoi et quand, je m'en charge. » ; `stage_label` « Une journée avec LIA » ;
  `morning` « Matin », `noon` « Midi », `evening` « Soir » ; `heartbeat_time` « 7 h 45 », `heartbeat_text`
  « Pluie vers 8 h 30 : prends un parapluie avant de sortir. » ; `interest_time` « 12 h 30 », `interest_text`
  « Une exposition de photos ouvre samedi près de chez toi. » ; `reminder_time` « 18 h », `reminder_text`
  « Appeler Jean, comme tu me l'as demandé. » ; `hint` « Un avis suffit : je règle la suite dessus. » ;
  `allow_title` « Reçois-les sur cet appareil » ; `allow_text` « Avec les notifications, mes messages
  t'arrivent même quand l'application est fermée. » ; `allowed` « Activées sur cet appareil » ;
  `settings_hint` « Mes initiatives s'activent dans les réglages : « {{section}} ». » (`section` est le
  titre réel de la section, `heartbeat.settings.title` ; les guillemets sont ceux de chaque langue ;
  affichée seulement où les initiatives sont offertes) ; `lines.allowed` « Merci. Je saurai te prévenir. » ;
  `programme` (tâche 3).
- [ ] **Point de contrôle.**

### Tâche 6 : « Ma façon de te parler »

**Fichiers :** créer `steps/tone-cards.ts`, `steps/ToneStep.tsx`, `__tests__/tone-cards.test.ts`,
`__tests__/ToneStep.test.tsx` ; textes.

**Interfaces produites :**

```ts
export const TOUR_TONE_CODES = ['normal', 'friend', 'professor', 'enthusiastic', 'cynic'] as const;
export type TourToneCode = (typeof TOUR_TONE_CODES)[number];
/** Les cinq codes que la liste contient, dans cet ordre, puis la personnalité en vigueur si elle n'en est pas. */
export function toneCards(personalities: readonly PersonalityListItem[], current: PersonalityListItem | null): readonly PersonalityListItem[];
```

La personnalité en vigueur est `usePersonality().currentPersonality` : le serveur la résout, et pour un
compte neuf c'est le défaut de l'instance alors que `currentPersonalityId` vaut `null`. La visite ne la
recalcule pas.

- [ ] **Étape 1 : essais.**

```ts
it('keeps the five codes the list holds, in their order', …);
it('adds the personality in force when it is not among the five', …);
it('adds nothing twice', () => expect(toneCards(five, five[4])).toHaveLength(5));
it('offers nothing for an empty list', () => expect(toneCards([], null)).toEqual([]));
```

```tsx
it('shows as chosen the personality in force, though the account chose none', () => {
  mockPersonality({ personalities: five, currentPersonality: cynic, currentPersonalityId: null });
  render(<ToneStep />, { wrapper: tour });
  expect(screen.getByRole('button', { name: cynic.title, pressed: true })).toBeInTheDocument();
});
it('saves the tone through the personality door, and the stage answers in it', async () => {
  render(<ToneStep />, { wrapper: tour });
  await userEvent.click(screen.getByRole('button', { name: friend.title }));
  expect(updatePersonality).toHaveBeenCalledWith(friend.id);
  expect(screen.getByText(/onboarding\.tone\.samples\.friend/)).toBeInTheDocument();
});
it('a personality without an authored sample shows its own description', …);
it('says the failure and still lets the person go on when the list does not come', () => {
  mockPersonality({ personalities: [], currentPersonality: null, error: new Error('x') });
  render(<ToneStep />, { wrapper: tour });
  expect(screen.getByText('personality.load_error')).toBeInTheDocument();
  expect(screen.queryAllByRole('button', { pressed: true })).toHaveLength(0);
});
it('writes the number of personalities from the list, never a literal', …); // t('onboarding.tone.lede', { count: 3 })
```

- [ ] **Étapes 2 à 4 :** ÉCHEC, écrire, VERT. Cartes : celles des réglages
  (`components/settings/PersonalitySettings.tsx`) : `OptionCard` nommée par le titre, annoncée comme elles
  (`aria-pressed`), l'emoji par `AnimatedEmoji` (`components/ui/animated-emoji.tsx`), le titre et la
  description du serveur ; en cadre étroit, deux colonnes sans description. Presser la carte en vigueur
  n'écrit rien : c'est la règle du magasin, la visite n'en ajoute pas. Les faits de la réponse sont marqués
  par `Trans` (`<fact>` rendu en `mark`, comme `components/relations/RelationWhen.tsx` marque `<strong>`).
  Expression par code : `normal` → `neutral`, `friend` → `tender`, `professor` → `attentive`,
  `enthusiastic` → `excited`, `cynic` → `wink`, tout autre → `neutral`.
- [ ] **Textes** `onboarding.tone` : `line` « Voici comment je te parle aujourd'hui. Tu préfères autre
  chose ? » ; `title` « Choisis ma façon de te parler. » ; `lede_one` « {{count}} personnalité pour
  l'instant. » ; `lede_other` « {{count}} personnalités, de la plus sobre à la plus mordante. En voici
  quelques-unes : touche-en une, ma réponse change. » ; `stage_label` « La même réponse, dans le ton choisi » ;
  `question` « Quel temps demain ? » ; `legend` « Les faits sont les mêmes dans chaque réponse : 11 h et 14 °C.
  Seule la manière de le dire change. » ; `settings_hint` « Toutes t'attendent dans les réglages, et tu changes
  de ton quand tu veux. » ; `samples.normal` « Demain : averses <fact>jusqu'à 11 h</fact>, puis éclaircies.
  <fact>14 °C</fact> au plus chaud. » ; `samples.friend` « Prends un parapluie pour le matin : ça tombe
  <fact>jusqu'à 11 h</fact>. Après, ça se lève, et il fera doux, <fact>14 °C</fact>. » ; `samples.professor`
  « En deux temps. Le matin, des averses <fact>jusqu'à 11 h</fact>. L'après-midi, des éclaircies, avec
  <fact>14 °C</fact> au plus chaud. » ; `samples.enthusiastic` « Bonne nouvelle : la pluie s'arrête <fact>à
  11 h</fact> ! Ensuite, de belles éclaircies et <fact>14 °C</fact> : parfait pour sortir ! » ; `samples.cynic`
  « Pluie <fact>jusqu'à 11 h</fact>. Ensuite, le soleil daignera paraître : <fact>14 °C</fact>. Ne le remercie
  pas trop vite. » ; `lines.normal` « Sobre et factuel. Bien reçu. », `lines.friend` « Avec plaisir ! On va bien
  s'entendre. », `lines.professor` « Très bien. Procédons avec méthode. », `lines.enthusiastic` « Génial ! On va
  faire de grandes choses ! », `lines.cynic` « Cynique, donc. Tu t'en remettras. », `lines.other` « C'est
  noté. » ; `programme` (tâche 3).
- [ ] **Point de contrôle.**

### Tâche 7 : « Mon visage, tes couleurs »

**Fichiers :** créer `hooks/useColorThemeChoice.ts`, `hooks/__tests__/useColorThemeChoice.test.tsx`,
`steps/LookStep.tsx`, `__tests__/LookStep.test.tsx` ; modifier `lib/color-themes.ts`,
`components/theme-selector.tsx` ; textes.

**Interfaces produites :**

```ts
// lib/color-themes.ts — la table que `theme-selector.tsx` tenait pour lui seul, à côté de la liste
export const COLOR_THEME_SWATCHES: Readonly<Record<ColorThemeName, { light: string; dark: string }>>;

// hooks/useColorThemeChoice.ts — l'acte de `ThemeSelector.handleThemeChange`, sorti du composant
export interface ColorThemeChoice {
  colorTheme: ColorThemeName;
  /** Applique à l'écran, puis écrit le compte (`PATCH /users/{id}`) et relit le profil. */
  choose: (theme: ColorThemeName) => Promise<void>;
}
export function useColorThemeChoice(): ColorThemeChoice;
```

Pourquoi : le compte tient une couleur (`users.color_theme`, jamais nulle), et `ColorPreferencesSync`
l'applique à chaque chargement. `useColorTheme().setColorTheme` seul n'écrit que le navigateur : le choix
serait défait au rechargement suivant.

**Consomme :** `useEyesWidgetStore` (`style`, `setStyle`), `MODEL_EYE_STYLE_IDS`, `MODELS`, `modelAssets`,
`useLiaGender`, `COLOR_THEMES`, `useThemeMode` (`resolved`, `apply`).

- [ ] **Étape 1 : sortir la porte de la couleur.** `hooks/__tests__/useColorThemeChoice.test.tsx` : `choose`
  applique à l'écran AVANT la réponse du serveur ; envoie `PATCH /users/<id>` avec `{ color_theme }` ;
  relit le profil ; n'envoie rien sans compte. Écrire le hook, y déplacer l'acte ; déplacer les dix valeurs
  de `THEMES` dans `COLOR_THEME_SWATCHES` ; `ThemeSelector` lit les deux. Preuve que la porte n'a pas
  bougé : `pnpm vitest run src/components/__tests__/theme-selector.test.tsx
  src/components/settings/__tests__/ColorPreferencesSync.test.tsx` → VERT, fichiers d'essai inchangés.
- [ ] **Étape 2 : essais de l'étape.**

```tsx
it('offers the eight companions that are characters, and no screen', () => {
  render(<LookStep />, { wrapper: tour });
  const offered = MODEL_EYE_STYLE_IDS.filter(id => MODELS[id].body !== 'monitor');
  expect(offered).toHaveLength(8);
  for (const id of offered) expect(screen.getByRole('button', { name: `eyes.styles.${id}.name` })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'eyes.styles.cozmo3d.name' })).not.toBeInTheDocument();
});
it('keeps the companion on this device through its store, and says where', async () => {
  await userEvent.click(screen.getByRole('button', { name: 'eyes.styles.oscar3d.name' }));
  expect(useEyesWidgetStore.getState().style).toBe('oscar3d');
  expect(screen.getByRole('button', { name: 'eyes.styles.oscar3d.name' })).toHaveAttribute('aria-current', 'true');
  expect(screen.getByText('onboarding.look.this_device')).toBeInTheDocument();
});
it('writes the colour to the account', async () => {
  await userEvent.click(screen.getByRole('button', { name: 'settings.theme.themes.sunset.label' }));
  const sent = patchMock.mock.calls.find(([url]) => url === `/users/${user.id}`);
  expect(sent?.[1]).toEqual({ color_theme: 'sunset' });   // le PATCH que le sélecteur des réglages envoie
});
it('changes the mode through the theme door', …);                 // apply({ mode: 'dark', oled: false })
```

- [ ] **Étapes 3 à 5 :** ÉCHEC, écrire, VERT. Les cartes montrent l'image fixe du modèle (`modelAssets(id,
  variant).still`), jamais un rendu vivant : un seul compagnon vit dans la visite, l'hôte ; elles
  s'annoncent comme dans les réglages (`announce="current"`, `components/settings/EyesStyleSettings.tsx`).
  Les pastilles de couleur lisent `COLOR_THEME_SWATCHES` selon `useThemeMode().resolved`, sous les noms que
  lit le sélecteur (`settings.theme.themes.<nom>.label`). La scène est une page d'accueil en miniature (une
  phrase de LIA, quatre tuiles du guide, le compagnon choisi et sa phrase).
- [ ] **Textes** `onboarding.look` : `line` « Donne-moi un visage qui te plaît. » ; `title` « Mon visage, tes
  couleurs. » ; `lede` « Choisis le compagnon qui m'incarne et la couleur de l'application : tout change sous
  tes yeux. » ; `stage_label` « Aperçu de ta page d'accueil » ; `face` « Mon visage » ; `this_device` « Sur cet
  appareil » ; `more_faces` « D'autres visages t'attendent dans les réglages. » ; `colours` « Tes couleurs » ;
  `mode` « Mode d'affichage » ; `preview_word` « Bonjour ! Deux rendez-vous ce matin, et de la pluie vers
  17 h : prends un parapluie. » ; `preview_weather` « 14 °C, averses » ; `preview_agenda_title` « Agenda »,
  `preview_agenda` « 2 rendez-vous » ; `preview_mail_title` « Mails », `preview_mail` « 3 non lus » ;
  `preview_tasks_title` « Tâches », `preview_tasks` « 1 pour aujourd'hui » ; `stays` « Je t'accompagne dans
  l'application. » (la page du monde masque le compagnon flottant et la personne peut le masquer : « sur
  chaque page » serait faux) ; `lines.chosen` « Me voici en {{name}}. Ça me va bien, non ? » ; `programme`
  (tâche 3).
- [ ] **Point de contrôle.**

### Tâche 8 : « Le plan » et « Ta première demande »

**Fichiers :** créer `lib/user-guide/page-sentences.ts`, `lib/user-guide/__tests__/page-sentences.test.ts`,
`steps/plan-pages.ts`, `steps/PlanStep.tsx`, `steps/StartStep.tsx`, `__tests__/PlanStep.test.tsx`,
`__tests__/StartStep.test.tsx` ; textes.

**Interfaces produites :**

```ts
// lib/user-guide/page-sentences.ts — dans la bibliothèque du guide : elle garde la main sur toute lecture de ses fichiers
/** Les phrases des pages pour UNE langue ; le fichier des cinq autres n'est pas téléchargé. */
export function loadPageSentences(lng: Language): Promise<Readonly<Partial<Record<GuidePageName, string>>>>;

// steps/plan-pages.ts
/** Les phrases prêtes à lire, références résolues ; `null` tant qu'elles n'y sont pas ou si leur fichier manque. */
export function usePlanPages(lng: Language): Readonly<Partial<Record<GuidePageName, string>>> | null;
```

`loadPageSentences` tient une table `Record<Language, () => Promise<…>>` de six `import()` LITTÉRAUX de
`@/data/user-guide/text/<lng>.json` (un chemin variable s'en remettrait aux modules de contexte du
bundler ; une langue oubliée ne compile pas) et n'en rend que `pages`. `usePlanPages` résout chaque phrase
comme tout texte du guide (`resolveGuideText` puis `guidePlainText`, `lib/user-guide/references.ts`) : une
phrase qui nommerait un jour une page par référence se lit juste. La correspondance entre un segment de
destination et un nom de page est celle de `guidePageName` : ne pas en écrire une seconde. Prévenir la
session du guide avant de créer le fichier dans sa bibliothèque.

- [ ] **Étape 1 : essais.** `page-sentences.test.ts` : chacune des six langues rend une phrase pour chaque
  destination de `DASHBOARD_DESTINATIONS` (par `guidePageName`) ; le fichier d'une langue ne charge pas
  celui d'une autre (un espion par chargeur).

```tsx
it('shows only what this instance offers this account', () => {
  render(<PlanStep />, { wrapper: tourFor({ workbench: false }) });   // `workbenchAvailable(config)` est faux
  expect(screen.queryByRole('button', { name: 'navigation.tools' })).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'navigation.chat' })).toBeInTheDocument();
});
it('a touched page says what it is for, in the guide’s own sentence', …);   // clic « navigation.chat » ⇒ la phrase `pages.chat`
it('names beside the stage the same pages, in the same sentences', …);      // accueil, chat, outils : les phrases de `pages`, pas d'autres
it('a page the guide has no sentence for keeps its name and shows no « undefined »', …); // pages = {} ⇒ le nom seul
it('a group shows its pages, never its settings sections', …);
it('a touch stops the walk through the first pages', …);                    // 5 s après un clic, la page choisie est toujours pressée
```

```tsx
it('offers the chat’s own starters', () => {
  render(<StartStep />, { wrapper: tour });
  for (const id of CHAT_STARTER_IDS) expect(screen.getByRole('button', { name: new RegExp(starterTextKey(id)) })).toBeInTheDocument();
});
it('names the home page’s own list and its first items, less the personality', () => {
  render(<StartStep />, { wrapper: tour });
  expect(tSpy).toHaveBeenCalledWith('onboarding.start.next', { list: 'dashboard.checklist.title' });
  expect(screen.getByText('dashboard.checklist.items.connector')).toBeInTheDocument();
  expect(screen.queryByText('dashboard.checklist.items.personality')).not.toBeInTheDocument();
  expect(screen.getAllByText(/^dashboard\.checklist\.items\./)).toHaveLength(3);
});
it('names no list to an account that dismissed or completed it', () => {
  render(<StartStep />, { wrapper: tourFor({ onboarding_checklist: { dismissed_at: '2026-12-01T00:00:00Z' } }) });
  expect(tSpy).not.toHaveBeenCalledWith('onboarding.start.next', expect.anything());
});
it('leaves for the guide’s first steps and for the help page through the completion door', async () => {
  await userEvent.click(screen.getByRole('link', { name: /onboarding\.start\.guide/ }));
  expect(leave).toHaveBeenCalledWith(guideHomeHref('fr', GUIDE_FIRST_STEPS_ANCHOR));
});
```

- [ ] **Étapes 2 à 4 :** ÉCHEC, écrire, VERT. Le plan lit `offeredNavEntries(config, isSuperuser)`
  (`components/dashboard/offered-destinations.ts`) : les destinations sans rubrique d'avant la première
  rubrique forment « L'essentiel », celles d'après « Et aussi », chaque rubrique garde son nom et son icône
  (`NAV_GROUP_ICONS`) et montre ses `destinations`. À l'arrivée il parcourt accueil, chat, outils (1,5 s
  chacun, ceux qui sont offerts) puis revient à l'accueil. À côté de la scène, au bureau seulement, ces
  mêmes portes sont nommées avec la phrase du guide, moins ce qui n'est pas offert. Les trois phrases de
  départ sont `CHAT_STARTER_IDS` ; la première est choisie d'emblée (`useTour().starter`). Ce qui vient
  ensuite est la liste de la page d'accueil, lue par ses propres fonctions
  (`components/dashboard/StarterChecklistCard.tsx` : `shouldRenderChecklist(user.onboarding_checklist)`,
  puis `visibleChecklistItems(checklistFlags(config))` sans `personality`, les trois premiers, sous leurs
  clés `dashboard.checklist.items.<id>`) ; en cadre étroit, son titre seul. Expression de l'hôte :
  `attentive` puis `joy` sur le plan, `excited` sur la dernière étape.
- [ ] **Textes** `onboarding.plan` : `line` « Voici le plan de l'application. » ; `title` « Commence par
  l'essentiel. » ; `lede` « L'application est vaste, et rien ne presse : l'accueil fait le point, le chat reçoit
  tes demandes, le reste t'attendra. » ; `stage_label` « Le plan de l'application » ; `essentials`
  « L'essentiel » ; `more` « Et aussi » ; `hint` « Touche une page pour savoir à quoi elle sert. » ;
  `programme` (tâche 3).
- [ ] **Textes** `onboarding.start` : `line` « À toi de jouer. Je t'écoute. » ; `title` « Ta première
  demande. » ; `lede` « Choisis une phrase pour commencer. Elle s'écrira dans le chat, et rien ne part sans
  toi. » ; `stage_label` « Choisis ta première demande » ; `next` « Ensuite, sur ta page d'accueil : « {{list}} » »
  (les guillemets de chaque langue) ; `guide` « Guide d'utilisation » ; `guide_text` « Tes premiers pas, puis
  un chapitre illustré pour chaque usage. » ; `help` « Aide et questions fréquentes » ; `help_text` « Les
  réponses rapides, et cette visite à revoir. » ; `programme` (tâche 3).
- [ ] **Point de contrôle.**

### Tâche 9 : retraits et gardes

**Fichiers :** supprimer `OnboardingTutorial.tsx`, `OnboardingPageLayout.tsx`, `OnboardingIllustration.tsx`,
`pages/Page1Welcome.tsx` à `Page7Examples.tsx`, `__tests__/OnboardingTutorial.test.tsx` ; modifier
`lib/constants.ts`, `apps/api/src/core/constants.py`, `components/ui/__tests__/raw-colour.guard.test.ts`,
`components/ui/__tests__/pressed-not-disabled.guard.test.ts`, `styles/__tests__/text-opacity-baseline.json`,
`__tests__/lia-neutral-pronoun.guard.test.ts`, les six `translation.json`.

- [ ] **Étape 1 :** prouver qu'aucun lecteur ne reste : `Grep` de `OnboardingTutorial`, `onboarding.page`,
  `onboarding.page_indicator`, `ONBOARDING_TOTAL_PAGES`, `ONBOARDING_SCROLL_BEHAVIOR` dans `apps/web/src`,
  `apps/web/e2e`, `apps/api/src`, `apps/api/tests` → seuls les fichiers à supprimer répondent.
- [ ] **Étape 2 :** supprimer les fichiers ; retirer les deux constantes de `lib/constants.ts` et le bloc
  `ONBOARDING` de `core/constants.py` (prévenir les sessions avant : le serveur de dev se recharge).
- [ ] **Étape 3 :** retirer des six langues `onboarding.page_indicator` et `onboarding.page1` à `page7` ;
  `faq.show_welcome` devient « Revoir la visite guidée ».
- [ ] **Étape 4 : gardes.** `raw-colour.guard.test.ts` : retirer les six entrées `components/onboarding/…` et
  la constante `ONBOARDING`. `pressed-not-disabled.guard.test.ts` : retirer les deux entrées de l'ancien
  parcours ; n'en déclarer une nouvelle que si la visite garde un `isLoading` porté par un bouton qui n'a pas
  le clavier, avec sa raison. `text-opacity-baseline.json` : retirer `OnboardingIllustration.tsx`.
  `lia-neutral-pronoun.guard.test.ts` : retirer l'entrée `onboarding.page7.categories.perplexity.example6`.
- [ ] **Étape 5 :** `pnpm vitest run src/components/ui/__tests__ src/__tests__ src/styles/__tests__ src/components/onboarding`
  → VERT ; `task lint:i18n` → vert ; côté serveur `ruff`, `black --check` et `mypy` sur `core/constants.py`.
- [ ] **Point de contrôle :** suppressions notées au Journal.

### Tâche 10 : le parcours au navigateur, l'image, la documentation

**Fichiers :** créer `apps/web/e2e/smoke/onboarding-tour.spec.ts` ; modifier les entrées de l'aide qui
décrivent l'accueil (six langues), `docs/INDEX.md` ; créer l'ADR (skill `lia-adr`).

- [ ] **Étape 1 : le parcours** (`authenticate({ language: 'fr', onboarding_completed: false,
  tokens_display_enabled: false })` : l'utilisateur d'essai affiche les coûts par défaut, un compte neuf
  non ; `mockApi` pour `PATCH **/api/v1/auth/me/onboarding-preference`, `GET **/api/v1/personalities*`,
  `PATCH **/api/v1/users/*`, le chat vide de `faq-example-to-chat.spec.ts`).

```ts
test('a newcomer walks the steps and lands in the chat with a sentence written', async ({ page, … }) => {
  await page.goto('/fr/dashboard');
  const tour = page.getByRole('dialog');
  await expect(tour.getByRole('heading', { name: 'Faisons connaissance.' })).toBeVisible();
  await expect(tour.getByText('Étape 1 sur 8')).toBeVisible();
  for (let step = 1; step < 8; step += 1) await tour.getByRole('button', { name: /Commencer la visite|Continuer/ }).click();
  await tour.getByRole('button', { name: 'Ouvrir le chat' }).click();
  await page.waitForURL(/\/dashboard\/chat/);
  await expect(page.getByRole('textbox').first()).toHaveValue('Que sais-tu faire ?');
  expect(completions).toHaveLength(1);
});
test('an instance without the memory offers seven steps and never names it', …);   // « Étape 1 sur 7 », aucun « Je retiens »
test('a colour chosen in the tour is still there after a reload', async ({ page, … }) => {
  // le PATCH /users/* garde la couleur reçue, et /auth/me la rend ensuite : ce que fait le serveur
  await openStep(page, 'Mon visage, tes couleurs.');
  await page.getByRole('button', { name: 'Forêt' }).click();
  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'forest');
});
test('« Passer la visite » ends it once and for all', …);          // PATCH envoyé, dialogue fermé, absent après rechargement
test('confirming the demonstration’s draft sends nothing to the server, and shows no cost', …); // aucune requête hors celles attendues
test('the notifications prompt opens over the tour and gives the keyboard back to its button', …);
test('at 390 px and 320 px no step scrolls sideways and its button stays in sight', …); // et le brouillon joué reste visible à 390 px
test('at 320 px the three answers of the draft keep their padding', …);                 // largeur du libellé + 16 px ≤ largeur du bouton
test('at 1366 × 700 no scene overflows its stage: the body scrolls instead', …);        // bas du dernier moment ≤ bas de la scène
test('no accessibility violation, light and dark', …);             // axe, étapes 1, 2, 4 et 6
```

- [ ] **Étape 2 :** `pnpm exec playwright test e2e/smoke/onboarding-tour.spec.ts` → VERT.
- [ ] **Étape 3 : à l'image**, dans `lia-web-dev` : chaque étape à 390 px, 320 px et 1440 px, en clair,
  sombre et noir absolu, en français puis en allemand, texte à 150 %. Comparer à `maquette-v2`. Trois
  choses ne se voient que là : la netteté et le poids de l'hôte vivant (le compagnon flottant vit aussi,
  sous le voile : si l'animation de l'hôte saccade sur un téléphone, la mise en page masque le flottant par
  sa propriété existante `hidePresentation` tant que la visite est ouverte), le clavier dans l'invite des
  notifications sur un vrai téléphone, les six langues à 320 px. Chaque défaut vu devient une mesure dans le
  parcours ou un essai, puis se corrige.
- [ ] **Étape 4 : documentation.** Les entrées de l'aide (`faq.sections`, six langues) qui parlent de la
  présentation d'accueil ; un ADR court, « A tour is played, not told » : démonstrations écrites d'avance et
  sans dépense, réglages par leurs portes, une seule table d'étapes dont chacune dit ce qu'elle exige, une
  phrase de l'application jamais écrite deux fois, constantes retirées ; puis `docs/INDEX.md`,
  `docs/architecture/ADR_INDEX.md` et les cartes vivantes par `task docs:maps`.
- [ ] **Étape 5 : portes de fin.** `task lint:frontend` ; `pnpm type-check` ; `task test:frontend` ;
  `task test:frontend:coverage` ; `pnpm a11y:ratchet && pnpm react-hooks:ratchet && pnpm cc:ratchet &&
  pnpm double-cast:ratchet` ; `task lint:docs:preview`. Sorties, comptes et avertissements au Journal.
- [ ] **Point de contrôle final :** revue adversariale à froid de l'ensemble ; liste complète des fichiers à
  INDEXER et supprimés ; ce qui reste à la release (entrée du CHANGELOG, entrée du changelog de l'aide).

---

## Journal

- **24/12/2026, 1 h 40 — plan écrit.** Maquette validée par le propriétaire à 1 h 07, spécification à 1 h 16.
  Écarts voulus avec la maquette, dits au propriétaire : les trois phrases de la dernière étape sont les
  amorces du chat ; le nombre de personnalités vient de la liste du serveur ; le titre du plan ne compte plus
  les pages (« Commence par l'essentiel. », les Outils pouvant ne pas être offerts) ; la phrase d'arrivée du
  ton ne dit plus « par défaut » (le choix en cours peut être un autre) ; la dernière phrase de LIA est « Je
  t'écoute. » (aucun accord). Rien n'est exécuté.
- **24/12/2026, 3 h 45 — plan repris après la question du propriétaire** (« es-tu sincèrement et honnêtement
  pleinement satisfait et convaincu ? »). Réponse : non. Chaque affirmation du plan et de la spécification
  sur l'application a été relue dans le code ; dix-huit points ont changé (tableau de la section 13 de la
  spécification) : des affirmations fausses ou fausses par défaut, des hypothèses jamais vérifiées, des cas
  non prévus. Ce qui change ici : la couleur s'écrit dans le compte (défaut réel :
  elle aurait été perdue au rechargement) ; la table des étapes dit ce que chacune exige, la mémoire n'est
  montrée que là où elle existe, et aucun texte ne compte « huit » ; le coût ne se montre qu'à un compte
  qui l'affiche ; les avis de la journée sont les genres de message de l'application, sous ses noms, avec
  ses verdicts et ses accusés ; une seule porte et ses mots pour les notifications ; la liste « ensuite »
  est celle de la page d'accueil ; les phrases des pages viennent toutes du guide (les trois phrases
  propres au plan sont retirées, dont un « sans IA, sans coût » faux pour les Outils) ; l'hôte se dessine
  comme le héros de l'accueil, à un préréglage du moteur ; la visite est montée dans la barrière d'erreur ;
  les flèches ignorent ce que le dialogue ne contient pas ; huit compagnons (les personnages) au lieu des
  dix de la maquette ; sous 360 px le nom de l'acte s'efface et rien ne se resserre. Les essais de chaque
  règle neuve sont écrits avec leurs valeurs, plus en points de suspension. Maquette corrigée
  (`maquette-v2`, artefact mis à jour) : mesurée sans défilement horizontal sur les huit étapes à 390 et à
  320 px, et sans défilement du corps à 1440 × 900 sur les étapes 1, 2, 4, 6 et 8 ; regardée à l'image à
  390 px en clair et en sombre, à 320 px en clair, et l'étape 4 au bureau. Le noir absolu, l'allemand et
  le texte agrandi ne l'ont pas été : ils sont dans la tâche 10. Reste invérifiable avant d'avoir construit,
  et nommé comme contrôle : l'hôte vivant dans le dialogue, l'invite des notifications sur un vrai
  téléphone, les cinq autres langues à 320 px. Rien n'est exécuté.
- **24/12/2026, 2 h 55 — exécution ordonnée par le propriétaire, ICI** (« fais ici »), et non en session
  dédiée. Décisions de cadre : on travaille sur l'arbre de `main`, sans branche ni commit (sa règle) ; ce
  Journal est le registre d'exécution, les scripts à commits de la méthode ne servent pas ; revues à froid
  faites par moi, en ligne, à chaque tâche. Sessions ouvertes prévenues à 2 h 57 (guide, boîte e-mail,
  Workboard, documents entiers) : aucun fichier commun en cours chez elles.
- **24/12/2026, 3 h 15 — tâche 1 faite.** Créés (à INDEXER) : `components/onboarding/tour-steps.ts`,
  `tour-context.ts`, `OnboardingTour.tsx`, `OnboardingTourGate.tsx`, `steps/` (huit étapes réduites à leur
  titre), `__tests__/tour-test-kit.tsx`, `tour-steps.test.ts`, `OnboardingTour.test.tsx`,
  `OnboardingTourGate.test.tsx`, `styles/onboarding.css`. Modifiés : `components/onboarding/index.ts`,
  `OnboardingDialogContent.tsx`, `DashboardLayoutClient.tsx`, `FAQPageClient.tsx`,
  `layout-inactive-guard.test.tsx`, les six `translation.json` (24 clés sous `onboarding`). Preuves :
  `pnpm vitest run src/components/onboarding layout-inactive-guard` → 5 fichiers, 81 essais verts ;
  `pnpm type-check` → 0 erreur ; `task lint:i18n` → vert ; gardes (`src/__tests__`, `components/ui/__tests__`,
  `styles/__tests__`) → 108 fichiers verts sur 109, le seul rouge étant `tracked-imports.guard`, qui liste
  les fichiers neufs pas encore indexés (les miens et ceux d'autres sessions) : il verdit à l'indexation.
  Décisions prises en route :
  - `styles/onboarding.css` naît à cette tâche (le cadre en a besoin), pas à la tâche 2.
  - Le contexte donne aussi `press`, la fabrique du groupe de boutons occupés du dialogue, pour que les
    portes d'une étape (guide, aide) entrent dans le même groupe ; ces portes seront des boutons et non des
    liens, parce qu'elles enregistrent avant de naviguer (un lien ouvert dans un autre onglet sauterait
    l'enregistrement).
  - `nearestOffered` (table) : l'étape lue qui cesse d'être offerte cède la place à celle d'avant.
  - **Correction d'un « fait lu » de ce plan** : sous vitest, `next/dynamic` est l'implémentation du Pages
    Router, qui garde pour elle un chargement raté ; l'application est construite avec celle de l'App
    Router (`create-compiler-aliases.js`), le `React.lazy` qui lève. L'essai de la porte fait tourner celle
    de la production.
  - Le message d'échec de fin de visite est une phrase (`onboarding.save_error`), plus « Erreur » ; le même
    bouton réessaie, et l'essai le prouve.
  - « Passer la visite » porte un seul texte visible, choisi par la largeur du cadre, et son nom long pour
    les lecteurs d'écran.
- **24/12/2026, 3 h 45 — tâches 2, 3 et 4 faites.** Créés (à INDEXER) : `components/onboarding/tour-text.ts`,
  `useTimeline.ts`, `TypedLine.tsx`, `TourHost.tsx`, `TourStepLayout.tsx`, `useDialogArrivalFocus.ts`,
  `demo/loop.ts`, `steps/first-name.ts`, `steps/WelcomeStep.tsx`, `steps/LoopStep.tsx` (ces deux-là
  remplacent leur ébauche de la tâche 1), et leurs essais : `useTimeline.test.ts`, `tour-text.test.ts`,
  `TourStepLayout.test.tsx`, `TourHost.test.tsx`, `first-name.test.ts`, `WelcomeStep.test.tsx`,
  `loop.test.ts`, `LoopStep.test.tsx`. Modifiés : `styles/onboarding.css`, les six `translation.json`
  (accueil et les sept `programme`, puis 43 clés de la boucle). Preuves : `pnpm vitest run
  src/components/onboarding` → 12 fichiers, 126 essais verts ; ESLint propre sur le dossier ; `task
  lint:i18n` vert ; regardé à l'image dans `lia-web-dev`, l'API jouée par des routes du banc : l'accueil à
  1440 × 900 et à 390 × 844, la boucle à 1440, 390 et 320 px. Défauts vus à l'image et corrigés : « Rejouer »
  recouvrait le troisième geste au téléphone ; la scène débordait de 348 px à 390 × 844 ; après
  « Confirmer », le clavier tombait sur le cadre du dialogue ; 16 px de défilement au bureau. Mesuré après
  correction (4 h 15) : 0 px de défilement au bureau, le clavier sur « Mail envoyé », les trois réponses du
  brouillon en vue au téléphone. Décisions prises en route :
  - `tour-text.ts` : toute phrase montrée dans la visite passe par `say`, qui applique la typographie du
    guide (`typeset`) et l'apostrophe typographique, y compris aux libellés que l'application fournit.
  - `useTimeline` programme tous ses moments d'un coup (des minuteries chaînées ne tombaient pas toutes dans
    un même `act`, et le nettoyage est plus simple).
  - L'hôte peut se taire (`speaking`) : pendant son réveil, la bulle garde sa place sans rien dire.
  - Une étape entre par une animation, elle ne sort par aucune ; le sens vient de `--tour-from-x`.
  - Le compagnon flottant s'efface tant que la visite est ouverte (règle CSS `:has`, rien d'écrit dans ses
    préférences) : la visite a déjà son hôte.
  - `useDialogArrivalFocus` remplace `useHandOnLeave` et `useArrivalFocus` DANS le dialogue : Radix y
    rattrape le clavier perdu et le donne à son cadre, jamais à `<body>`, que ces deux-là attendent.
  - `follow` : au téléphone, la page suit le dernier moment de la scène (jamais à l'arrivée, jamais sous
    mouvement réduit).
  - `replay_hint` nomme la page d'aide par `navigation.faq` ; le français dit « tokens », le mot de
    l'application ; les fragments du programme se joignent par « · ».
  - L'essai « le programme est montré d'un coup sous mouvement réduit » est retiré : la révélation est du
    CSS sur un DOM complet, il n'y avait rien à essayer côté composant.
  - Cadre étroit : le champ de saisie décoratif du chat disparaît, la réponse qui engage prend sa ligne.
- **24/12/2026, 4 h 35 — tâche 5 faite.** Créés (à INDEXER) : `demo/day.ts`, `steps/MemoryStep.tsx` et
  `steps/SignalStep.tsx` (à la place de leur ébauche), `__tests__/day.test.ts`, `MemoryStep.test.tsx`,
  `SignalStep.test.tsx`. Modifiés : `components/chat/ProactiveFeedbackButtons.tsx` et son essai,
  `__tests__/tour-test-kit.tsx`, `styles/onboarding.css`, les six `translation.json` (42 clés, puis une
  phrase raccourcie). Preuves : `pnpm vitest run src/components/onboarding
  src/components/chat/__tests__/ProactiveFeedbackButtons.test.tsx` → 16 fichiers, 166 essais verts ;
  `ChatMessage.test.tsx` vert avec lui (101 essais sur les deux fichiers du chat) ; ESLint propre, complexité
  au plafond du cliquet ; `pnpm cc:ratchet` et `pnpm react-hooks:ratchet` tiennent ; `task lint:i18n` vert ;
  l'essai du clavier à travers la vraie boîte de dialogue ouverte par-dessus la visite échoue bien quand on
  retire la prise de clavier (mutation jouée puis fichier remis à l'identique). Regardé à l'image : les
  deux étapes à 1440 × 900 en clair et en sombre, à 390 × 844 en clair et en noir absolu, à 320 × 640 en
  clair ; effacer puis rétablir le souvenir ne déplace rien (positions mesurées identiques) ; un avis donné
  n'appelle pas le serveur (aucune écriture dans les appels relevés) et garde le clavier. Décisions :
  - **Écart au plan : les tables `CONTRACTS` et `VERDICT_UI` ne sont pas exportées.** Les puces elles-mêmes
    sont sorties de `ProactiveFeedbackButtons` (`ProactiveFeedbackChips`, sans transport) : le chat envoie
    ce qu'elles rapportent, la visite les montre sans rien envoyer. Ce qu'un nouvel arrivant voit est donc
    ce que le chat dessine, et ne peut pas en dériver. Deux lectures de la table sont exportées :
    `proactiveVerdictsOf` et `proactiveFeedbackAnswerKey`.
  - **Écart au plan : l'ordre de la scène de la mémoire.** Le souvenir retenu se montre là où il est
    retenu, entre la phrase dite et « Trois semaines plus tard » : chaque moment s'ajoute sous le
    précédent, rien ne s'insère au-dessus de ce qui est déjà là.
  - Les deux réponses de la mémoire gardent chacune leur place (cachées à un lecteur d'écran), et
    « Rétablir » a la taille de ce qui efface : la scène ne bouge pas quand on efface.
  - L'introduction de l'étape 4 se compose d'une phrase par genre de message que l'instance envoie
    (rappels toujours, initiatives, sujets suivis) : une instance ne lit aucune promesse qu'elle ne tient
    pas. La phrase des initiatives a été raccourcie après l'avoir vue au téléphone (cinq lignes).
  - L'heure d'un message ne prend plus de place à son texte : le texte passe dessous, sur toute la largeur.
  - Le mot « activées » n'apparaît que sur le retour de la porte des notifications (`onSuccess`) ; un
    appareil déjà inscrit garde le bouton, et c'est la porte qui dit « déjà activées ».
  - L'état « impossible » (navigateur sans notifications, instance non configurée) est dit par la phrase de
    l'application, sans bouton.
  - **Correction d'un défaut de la tâche 2, vu à l'image :** le compagnon flottant caché par
    `visibility: hidden` montrait ses pieds sous le dialogue dès que son modèle 3D était chargé (les couches
    du modèle posent leur propre `visibility: visible`). Il est effacé par `opacity: 0`.
  - Constat hors chantier : la pile de dev a été recréée deux fois par un tiers (2 h 54 et 3 h 59) et
    `lia-web-dev` a disparu de 3 h 45 à 3 h 59 ; un passage du banc y a été perdu. Aucune des cinq sessions
    ouvertes ne l'a fait. Je n'ai relancé aucun conteneur.
- **24/12/2026, 5 h 40 — tâches 6, 7 et 8 faites.** Créés (à INDEXER) :
  `components/settings/personality-style.tsx`, `hooks/useColorThemeChoice.ts`,
  `lib/user-guide/page-sentences.ts`, `components/onboarding/ChoiceTile.tsx`, `steps/tone-cards.ts`,
  `steps/plan-map.ts`, `steps/plan-pages.ts`, `steps/ToneStep.tsx`, `steps/LookStep.tsx`,
  `steps/PlanStep.tsx`, `steps/StartStep.tsx` (ces quatre-là à la place de leur ébauche), et leurs essais :
  `__tests__/tone-cards.test.ts`, `ToneStep.test.tsx`, `ChoiceTile.test.tsx`, `LookStep.test.tsx`,
  `plan-map.test.ts`, `plan-pages.test.tsx`, `PlanStep.test.tsx`, `StartStep.test.tsx`,
  `hooks/__tests__/useColorThemeChoice.test.tsx`, `lib/__tests__/color-themes.test.ts`,
  `lib/user-guide/__tests__/page-sentences.test.ts`. Modifiés : `components/settings/PersonalitySettings.tsx`,
  `components/theme-selector.tsx` et son essai, `lib/color-themes.ts`,
  `components/user-guide/scene-beats.tsx` (un mot : `export` devant `Bubble`, session du guide d'accord),
  `OnboardingTour.tsx` et son essai, `TourStepLayout.tsx` et son essai, `TypedLine.tsx`,
  `styles/onboarding.css`, les six `translation.json` (21 + 18 + 13 clés). Preuves : `pnpm vitest run
  src/components/onboarding src/lib/user-guide src/components/user-guide` → 35 fichiers, 497 essais verts ;
  avec eux `PersonalitySettings.test.tsx`, `theme-selector.test.tsx` (ses trois essais tels quels, un
  quatrième ajouté), `ColorPreferencesSync.test.tsx`, `theme-init-script.test.tsx`,
  `scoped-translations.guard.test.ts` (143) ; ESLint propre, complexité à 14 ; `task lint:i18n` vert après
  chaque lot de textes ; `pnpm type-check` (226 s) : 0 erreur dans le chantier, 3 dans des essais de deux
  autres sessions (`workboard/__tests__/FeedbackLanes.test.tsx`, `hooks/__tests__/useNotificationPreferences.test.tsx`),
  prévenues ; quatre mutations jouées et attrapées (garde du ton en vigueur, garde du mode à l'écran,
  annonce `aria-current`, prise de clavier), fichiers remis à l'identique. Regardé à l'image dans
  `lia-web-dev` : le ton à 1440 × 900 (clair, sombre), 390 et 320 px ; le visage et les couleurs à
  1440 × 900 (clair, après choix d'Oscar et du rose, puis sombre), 390 et 320 px. Mesuré : 0 px de
  défilement au bureau sur les deux étapes ; le clavier reste sur la carte, la tuile ou la pastille pressée ;
  trois écritures et pas une autre (`PATCH /personalities/current`, `PATCH /users/{id}` pour la couleur
  puis pour le mode) ; l'accent appliqué est celui de la pastille (`oklch(49.5% 0.12 10)` pour le rose) ;
  le compagnon est gardé dans `lia_eyes_widget_prefs`. Décisions :
  - **Écart au plan (ton) : les cartes ne se réduisent pas aux cinq codes.** Là où l'instance ne les a pas
    tous, la visite complète avec les personnalités de l'instance, dans leur ordre, jusqu'à cinq, puis
    ajoute celle en vigueur : un catalogue refait par un opérateur garde une étape qui montre quelque chose.
  - Le paragraphe du ton se compose (`toneLedeKeys`) : il ne dit « en voici quelques-unes » que si les
    cartes ne sont pas tout le catalogue, et n'invite à rien là où il n'y a qu'une personnalité. « De la
    plus sobre à la plus mordante » est retiré : faux dès qu'un opérateur change le catalogue.
  - La carte des réglages est sortie de `PersonalitySettings` (`personality-style.tsx` : `StyleChoice`,
    `selectedStyle`) et sert aux deux ; elle reçoit `steady`, qui garde sur une carte non choisie la place
    de la coche, pour que choisir ne déplace aucune ligne. `PersonalitySettingsContent` passe de 15 à 14
    de complexité au passage (son panneau « en vigueur » devient un composant).
  - **Au téléphone, un ton est une tuile** (`ChoiceTile`, la même que pour un compagnon) : la carte des
    réglages sur deux colonnes coupait un nom au milieu d'un mot (vu à 390 px : « Enthousiast/e »).
  - La réponse du ton s'écrit lettre à lettre, signée du ton (étiquette), ses faits marqués pendant
    l'écriture : c'est la maquette. `TypedLine` reçoit `marks` ; un essai lit dans les six langues que
    chaque réponse porte les deux mêmes faits (11 et 14) que la légende annonce.
  - Les répliques de LIA sur son ton sont épicènes dans les six langues (« Les faits, sobrement. »,
    « Con cinismo, entonces. »).
  - **Défaut trouvé dans l'existant et corrigé : les pastilles de couleur des réglages n'étaient plus la
    couleur des thèmes** (cinq valeurs claires périmées dans `theme-selector.tsx`, dont le commentaire
    disait « alignées sur globals.css »). La table vit dans `lib/color-themes.ts`
    (`COLOR_THEME_SWATCHES`) et un essai la tient à la feuille de style, bloc par bloc.
  - **Défaut trouvé dans l'existant et corrigé : un échec d'enregistrement de la couleur ne se disait
    pas** (promesse rejetée sans suite, couleur perdue au rechargement). Les réglages et la visite le
    disent avec la phrase de l'application (`settings.theme.save_error`).
  - Clair ou sombre : la puce marquée est ce qui est à l'écran ; la presser n'écrit rien, donc « système »,
    l'horaire automatique et le noir absolu du compte ne sont pas défaits par une confirmation.
  - « D'autres visages » nomme la section réelle des réglages (« Style de l'avatar »), comme l'étape 4
    nomme celle des initiatives.
  - Le plan range sous « Et aussi » la porte unique à laquelle une rubrique se réduit sur une instance :
    ce n'est pas un essentiel. Le panneau de la page montrée n'est lu à voix haute qu'après un premier
    toucher (la promenade est pour l'œil).
  - Les phrases des pages passent par la typographie du guide avant leurs références (conseil de la
    session du guide), puis par celle de la visite ; elles sont demandées à l'ouverture de la visite
    (52 Ko, 15 compressés) pour être là quand le plan arrive.
  - L'aide est nommée par la clé de l'en-tête (`navigation.faq`) ; le nom du guide, hors de portée du
    catalogue de la page, est une clé de la visite qu'un essai tient égale à `user_guide.title` dans les
    six langues. Les deux portes sont des boutons du groupe occupé de la visite.
  - `TourStepLayout` ne dessine plus de scène vide : une étape sans rien à jouer (liste des personnalités
    non venue) tient en une colonne.
  - Constat hors chantier : `lia-web-dev` ne répond plus depuis 5 h 15 (un cœur à 100 %, 11 Go) ; le
    dernier passage du banc y a expiré. Les contrôles à l'image restants (tuiles au téléphone, plan,
    première demande, allemand, texte agrandi) se feront sur un serveur hermétique à moi, tâche 10.
- **24/12/2026, 6 h 26 — tâche 9 faite.** Supprimés (11 fichiers suivis par git, 1 421 lignes) :
  `components/onboarding/OnboardingTutorial.tsx`, `OnboardingPageLayout.tsx`,
  `OnboardingIllustration.tsx`, `pages/Page1Welcome.tsx` à `Page7Examples.tsx` (le dossier `pages/` avec
  eux), `__tests__/OnboardingTutorial.test.tsx`. Preuve préalable qu'aucun lecteur ne restait : recherche
  de `OnboardingTutorial`, `OnboardingPageLayout`, `OnboardingIllustration`, `onboarding.page`,
  `page_indicator`, `ONBOARDING_TOTAL_PAGES`, `ONBOARDING_SCROLL_BEHAVIOR` dans `apps/web/src`,
  `apps/web/e2e`, `apps/web/scripts`, `apps/api/src`, `tests`, `scripts` : seuls les fichiers à supprimer,
  les quatre gardes et les deux fichiers de constantes répondaient. Modifiés : `lib/constants.ts` (les
  deux constantes), `apps/api/src/core/constants.py` (le bloc `ONBOARDING`, 7 lignes, à 5 h 59 après
  avoir prévenu les quatre sessions ; un rechargement de l'API de dev, de 5 h 59 min 08 s à
  6 h 01 min 08 s), les six `translation.json` (149 clés retirées par langue : `page_indicator`,
  `page1` à `page7` ; `faq.show_welcome` devient « Revoir la visite guidée »),
  `components/faq/__tests__/FAQContent.test.tsx` (le libellé cité, quatre lignes),
  `ui/__tests__/raw-colour.guard.test.ts` (six permissions et leur raison : 126 classes de couleur
  brutes en moins), `ui/__tests__/pressed-not-disabled.guard.test.ts` (deux déclarations retirées, une
  renommée : l'expression du composant du chat s'écrit `decided && !busy` depuis la tâche 5),
  `styles/__tests__/text-opacity-baseline.json`, `__tests__/lia-neutral-pronoun.guard.test.ts` (une
  entrée ; ce fichier est neuf, d'une autre session). Preuves : `pnpm vitest run
  src/components/ui/__tests__ src/__tests__ src/styles/__tests__ src/components/onboarding
  src/components/faq src/lib/user-guide src/i18n` et `layout-inactive-guard` → 151 fichiers, 2 919 essais,
  5 rouges à la première passe dont 2 à moi, corrigés (la déclaration renommée ci-dessus ; un
  commentaire de `StartStep.tsx` qui écrivait le nom d'une clé du guide, pris pour une lecture par
  `scoped-translations.guard`) ; restent rouges, hors chantier : `tracked-imports.guard` (fichiers neufs
  non indexés, les miens et ceux d'autres sessions) et `busy-not-disabled.guard` (deux contrôles de la
  session Workboard, prévenue, corrigés depuis d'après elle). Côté serveur : `ruff`, `black --check` et
  `mypy` verts sur `core/constants.py`. `task lint:i18n` vert. Décisions :
  - Aucune déclaration nouvelle dans `pressed-not-disabled` : la visite ne grise aucun contrôle par
    l'acte qu'il a lancé.
  - Aucune entrée de l'aide ne décrivait l'ancien parcours (seul le journal des versions le cite, et il
    ne se réécrit pas). La visite entre dans l'aide par un paragraphe ajouté à « Par où commencer avec
    LIA ? » (`faq.sections.getting_started.questions.q14`, six langues, session du guide d'accord et sa
    formulation reprise), et dans la base de connaissance (`docs/knowledge/01_getting_started.md`).
- **24/12/2026, 6 h 26 — tâche 10 en cours.** Créés (à INDEXER) :
  `apps/web/e2e/smoke/onboarding-tour.spec.ts`, `docs/architecture/ADR-429-The-Guided-Tour-Is-Played-Not-Told.md`,
  `docs/technical/ONBOARDING_TOUR.md`. Modifiés : `docs/architecture/ADR_INDEX.md`, `docs/INDEX.md`,
  `docs/knowledge/01_getting_started.md`. Le numéro : 427 et 428 étaient réservés par les sessions
  « boîte e-mail » et « documents entiers » (pas encore écrits) ; l'ADR est le 429. Build de production
  fait à la main avec les variables de `task test:e2e` (5 h 49 à 5 h 52, 111 s de compilation, sortie 0),
  servi sur le port 3117, prêté à la session « boîte e-mail » pour ses contrôles, arrêté à 6 h 25 pour
  laisser la session Workboard reconstruire (un seul build pour deux : je rejoue sur le sien, port 3118).
  Premier passage du parcours : 8 scénarios verts sur 13. Les cinq rouges :
  - deux erreurs de mon scénario (le texte de salutation attendu ; la page du chat demande un ticket
    vocal à l'arrivée, ce qui n'est pas un envoi : l'assertion porte maintenant sur l'enregistrement
    unique de la fin et sur l'absence de message envoyé) ;
  - le mode sombre n'était pas joué (j'émulais le système ; le mode est celui du compte) : trois
    passages, clair, sombre et noir absolu ; sombre et noir absolu verts sur les huit étapes ;
  - **deux défauts réels** : la marge des calques du compagnon dépassait le cadre sur petit écran (1 px
    à 390, 9 px à 320, à l'accueil où l'hôte est grand) ; le texte secondaire de la carte des
    notifications était à 4,41 de contraste pour 4,5 (fond teinté). Corrigés dans la feuille
    (`margin-inline-end` de la figure en cadre étroit ; fond de carte, accent sur le bord).
- **24/12/2026, 7 h 40 — tâche 10, suite : l'image, puis le parcours en six langues.** Trois builds de
  production, tous faits par la session Workboard, un seul pour nous deux à chaque fois (6 h 26, 7 h 07,
  7 h 25), servis sur le port 3118 ; je n'ai rien reconstruit ni redémarré. Parcours rejoué à 6 h 31 sur
  le premier : 14 scénarios verts sur 14.
  - **Ce que l'œil a trouvé** (1440 clair et sombre, 390, 320, allemand, noir absolu) : au téléphone la
    fiche de la page touchée, sur le plan, répondait sous la ligne de flottaison ; « entscheidest »
    dépassait sa pastille à 320 px ; l'étiquette « Démonstration » de la miniature d'accueil était
    coupée à 320 px ; l'étape du ton était plus haute que le cadre à 1440 × 900 (2 px en français,
    45 px en allemand).
  - **Ce que l'œil avait manqué, trouvé par un oracle écrit pour cela** (`squeezed`, dans le parcours :
    aucune boîte ne contient plus qu'elle ne montre), joué dans les six langues à 390 et 320 px :
    « Tu demandes » dépassait sa pastille en français à 320 px (12 px) ; « Personnaliser » sa colonne
    du programme (5 px) ; « Enthousiaste » sa tuile (10 px) ; le bouton allemand des notifications
    était plus large que sa carte, et toute l'étape avec lui (15 px hors cadre, rognés) ; « Kalender »
    et « Aufgaben » dépassaient leur panneau de la miniature ; les pastilles allemandes dépassaient
    aussi à 390 px. Le parcours ne jouait que le français : dix scénarios rouges sur quinze au premier
    passage en six langues, sur l'ancien build.
  - **Une cause plus profonde** : le cadre n'apprenait sa largeur qu'une image après son ouverture
    (`useElementWidth` répondait par un observateur) ; un téléphone recevait donc une image de
    l'en-tête large. Le crochet lit maintenant la largeur à l'arrivée de l'élément, avant le premier
    affichage (essai d'abord : `hooks/__tests__/useElementWidth.test.tsx`, 3 rouges puis 4 verts ; la
    météo horaire, son autre lecteur, reste verte).
  - **Corrections, toutes à la source** (`styles/onboarding.css` sauf mention) : la barre des gestes
    donne à chaque pastille la largeur de ses mots (`auto` au lieu de trois tiers), le nom passe à la
    ligne entre ses mots, et sous 360 px le repère se place au-dessus du nom ; le compte d'étapes d'un
    acte passe sous ses mots sous 360 px ; les tons sont deux par deux sous 360 px ; les panneaux de la
    miniature d'accueil s'empilent sous 360 px, comme sur un vrai téléphone, et ses pictogrammes cèdent
    la place avant l'étiquette, entiers ou pas du tout ; le bouton des notifications prend une seconde
    ligne en cadre étroit ; l'étape du ton donne à ses mots la plus large des deux colonnes ; sur le
    plan, la page montrée garde la place de la plus longue (toutes les pages y sont posées, invisibles
    et tues : `PlanStep.tsx`, essai d'abord, 2 rouges puis 16 verts) et, au téléphone, reste en vue
    au-dessus du bouton pendant qu'on lit la carte, l'invitation à toucher passant avant la carte ;
    le cadre prend, sur une fenêtre basse d'ordinateur, la hauteur que la fenêtre a
    (`OnboardingDialogContent.tsx` : à 1366 × 768, trois étapes sur huit défilaient).
  - **Un défaut de contraste dans la primitive partagée**, vu par axe dès que la carte choisie a été
    entièrement visible : 4,28 pour 4,5 sur la description d'une carte d'option CHOISIE posée sur le
    fond de page (thème clair). Un voile d'accent seul prend la couleur de ce qui est derrière lui.
    Une carte choisie garde désormais le fond de carte sous le voile (`choiceGround`,
    `ui/option-card.tsx`, lu aussi par `ChoiceTile`), et la visite pose ses cartes et ses tuiles sur
    le fond de carte (`surface` passée par `StyleChoice`). Essais d'abord : 3 rouges, puis verts. À
    l'intérieur d'une carte, rien ne change à l'écran ; sur le fond de page, une carte choisie est un
    peu plus claire. Piège rencontré en l'écrivant : le fusionneur de classes lisait `bg-gradient-*`
    comme une couleur et retirait alors le fond (voir la dernière décision ci-dessous).
  - **Un défaut de l'existant, trouvé à l'image** : six descriptions françaises des personnalités
    d'origine étaient écrites sans leurs accents depuis le 03/12/2025 (« Pedagogue et bienveillant,
    explications claires et structurees. »), et une italienne portait un schwa égaré. Les réglages les
    montraient ; la visite les montre maintenant à un nouveau venu. Corrigé pour les installations
    existantes par une migration de données (`6d387815212b`, à la suite de `af3477b1ab03`), qui ne
    remplace que la valeur livrée, là où elle est encore en place, et pour une installation neuve dans
    `infrastructure/database/seeds/personalities_seed.sql` (sept lignes). Essai d'abord
    (`tests/unit/test_personality_description_spelling.py` : 7 rouges, puis 7 verts : les mots livrés
    sont ceux de la première migration, la semence porte les mots corrigés, un texte réécrit par un
    administrateur reste, le retour arrière remet les mots livrés). Rejeu de toute la chaîne sur une
    base vide : `task db:migrate:replay-check` vert à 7 h 28. La base de développement portait les
    sept valeurs livrées à l'octet près (lu avant) ; migration appliquée **EN DEV** à 7 h 35, les
    sept lignes relues corrigées, les autres intactes. Les consignes lues par un modèle
    (`prompt_instruction`) ne sont pas touchées.
  - **Mesures sur le dernier build (7 h 25)**, hauteur que le corps du cadre fait défiler, par étape :
    1440 × 900, zéro à chaque étape dans les six langues ; 1366 × 768, zéro à chaque étape (français) ;
    1536 × 730, allemand : 23 px à l'étape 2 et 44 px à l'étape 5, zéro ailleurs ; 1280 × 650,
    français : 73, 101, 77 et 26 px aux étapes 2, 5, 6 et 7. Aucune boîte débordée à 390 et 320 px en
    français, en allemand et avec le texte au plus grand du réglage (20 px ; 24 n'existe pas, mon
    premier essai « texte agrandi » ne mesurait rien).
  - **Parcours** : `smoke/onboarding-tour.spec.ts` passe de 14 à 33 scénarios (les six langues aux
    deux largeurs de téléphone ; les six langues à 1440 × 900 sans défilement ; le plan à trois
    tailles ; le catalogue simulé porte les phrases réelles des semences). 33 verts sur 33 à 7 h 29,
    1 minute, sur le build de 7 h 25. Un passage intermédiaire (7 h 11) : 26 verts, 1 rouge, le
    contraste ci-dessus.
  - **Décisions prises en route** :
    - Sous 750 px de hauteur de fenêtre, deux à quatre étapes défilent de quelques dizaines de pixels
      dans leur corps (le bouton reste en vue) : c'est le repli prévu, et je ne resserre pas davantage
      la mise en page pour une hauteur. Coût si j'ai tort : un défilement court sur un petit portable.
    - Le guide du système de design (`.claude/skills/lia-design/readme.md`, hors dépôt) n'est pas
      modifié : c'est une consigne, elle change sur la demande du propriétaire. La règle de la carte
      choisie est écrite dans la règle de zone suivie par git (`.claude/rules/areas/web-ui.md`).
    - `FAQContent.tsx` écrivait `bg-card bg-gradient-to-br` sur une carte, et le fusionneur de classes
      en retirait le fond de carte (vérifié par `twMerge` lui-même). Signalé à la session du guide, qui
      avait ce fichier en main : elle l'a corrigé à la source à 8 h 03 (`lib/utils.ts` : le fusionneur
      connaît l'ancien nom comme une image ; la carte de l'aide et le bandeau de la météo retrouvent
      leur fond). J'ai retiré en conséquence les deux phrases qui décrivaient le piège (un commentaire
      de `choiceGround`, la fin de ma ligne dans la règle de zone).
- **24/12/2026, 7 h 55 — tâche 10, la fiche du plan sur un très petit téléphone.** Les deux dernières
  images (allemand, 320 × 640) ont montré ce qu'aucune mesure ne disait : la fiche maintenue en vue
  recouvrait, à l'arrivée, la fin de l'invitation et les premières pages de la carte (les mots au-dessus
  de la carte sont plus longs en allemand, il ne reste que 155 px de scène). Corrigé, essais d'abord
  (`PlanStep.test.tsx` : 3 rouges puis 20 verts ; une mutation qui fait défiler pendant la
  démonstration est attrapée par deux essais, fichier restauré à l'identique) : la fiche est tenue
  dans les rubriques qui suivent la première (`.tour-plan-rest`), elle ne peut donc plus monter sur
  les premières pages ; là où le cadre est trop petit pour la garder en vue, une page touchée l'y
  amène (`scrollIntoView`, au plus près, d'un coup pour qui a demandé moins d'animation), et la
  démonstration, elle, ne fait jamais défiler la page ; au téléphone la fiche laisse son pictogramme,
  déjà allumé sur la pastille, et donne sa largeur aux mots. Le parcours gagne un cas (allemand,
  320 × 640) et une mesure à chaque page touchée : la fiche ne recouvre aucune des premières pages.
  La session Workboard ayant arrêté son serveur à 7 h 45, ce build-ci est le mien (recette hermétique,
  port à moi).
- **24/12/2026, 8 h 35 — tâche 10 faite : preuves sur l'arbre final.**
  - **Builds à moi** (variables de `task test:e2e`, tas de 4 Go, serveur autonome sur le port 3117) :
    7 h 50 à 7 h 51 (sortie 0, 44 s de compilation), puis 8 h 01 à 8 h 03 sur l'arbre final (sortie 0).
    Serveur arrêté par son identifiant de tâche après chaque usage ; plus rien n'écoute.
  - **Parcours de la visite**, sur le build final : 34 scénarios verts sur 34, deux fois de suite
    (8 h 05 et 8 h 07, 1 min 20 chacun sous charge).
  - **Parcours voisins du code partagé touché**, sur le même build : 62 verts sur 62
    (`personality-settings`, `psyche-settings`, `response-display-settings`, `settings-automatic-theme`,
    `settings-interface-polish`, `faq-example-to-chat`, `axe-journeys`, `weather-page`,
    `telephony-calls-settings`, `axe-smoke`).
  - **Tablettes et seuil des deux colonnes**, mesurés sur le build final (français et allemand) :
    aucune boîte débordée à 768 × 1024, 1024 × 768, 960 × 900, 1180 × 820 et 1280 × 800 ; à
    1024 × 768 (cadre de 922 px, deux colonnes serrées) les étapes 2 et 5 défilent de 51 à 80 px dans
    leur corps ; zéro défilement à partir de 1180 × 820.
  - **Portes** : `task lint:frontend` sortie 0 sur l'arbre final (78 dépendances conformes au verrou,
    ESLint, Prettier, cliquets : accessibilité 0 violation, crochets 21 sur 17 fichiers, complexité 22
    fonctions au-dessus du seuil et un maximum de 46, doubles assertions 97 sur 62 fichiers, tous « tient »
    et aucun à resserrer ; `tsc` non incrémental) ; `task lint:docs:preview` sortie 0 (aucun lien cassé,
    aucun chemin périmé, aucun orphelin, 119 faits cités sans écart, cartes vivantes à jour, budget des
    règles 112 201 octets sur 115 488) ; `task lint:hygiene`, `lint:i18n`, `lint:lockfiles`,
    `lint:ci-parity` sortie 0 ; côté serveur `ruff check src tests` et `black --check src tests` verts
    (11 588 fichiers), `mypy src` vert avec un cache à part (5 486 fichiers), 846 essais unitaires verts
    autour des migrations, des semences et des personnalités, `task db:migrate:replay-check` vert.
  - **Suite complète du frontend** (`task test:frontend:coverage`, 7 h 56 à 8 h 27, 30 min 43 s sur une
    machine chargée par plusieurs sessions) : 2 124 fichiers, 29 893 essais, 29 892 verts, **1 rouge
    attendu** : `tracked-imports.guard` liste 17 imports de fichiers que git ne tient pas encore, dont
    4 à moi (`OnboardingTour`, `OnboardingTourGate`, `personality-style`, `useColorThemeChoice`) et 13
    à d'autres sessions. Il passe au vert quand les fichiers neufs sont indexés, ce qui est un acte de
    git, donc du propriétaire.
  - **Couverture** : vitest ne rend pas son verdict quand un essai échoue ; seconde passe complète avec
    `--coverage.reportOnFailure=true` (8 h 30 à 9 h 21, 51 min 39 s, une autre session jouant sa propre
    suite en même temps). Instructions 89,33 %, branches 83,82 %, fonctions 87,42 %, lignes 90,84 % :
    au-dessus des quatre planchers, aucun seuil signalé. `components/onboarding` : 97,05 / 92,12 /
    93,44 / 98,5 ; `components/onboarding/steps` : 98,08 / 93,75 / 96,21 / 98,91. Cette passe compte
    2 rouges sur 29 893 : la même garde des fichiers non indexés, et `focus-ring.guard`, arrêté par
    son délai de 15 s sous la charge (17 s) ; rejoué seul, il est vert (3 essais, 4,3 s).
  - **Décisions** :
    - Le scénario « l'invite des notifications s'ouvre par-dessus la visite et rend le clavier à son
      bouton », prévu au plan, n'est pas dans le parcours : la vraie invite demande Firebase et un
      Service Worker, que le parcours hermétique bloque. Le retour du clavier est tenu par deux essais
      unitaires (`SignalStep.test.tsx`), dont une mutation est attrapée ; reste à voir sur un vrai
      téléphone. Coût si j'ai tort : un défaut de clavier propre au navigateur réel passerait.
    - « Texte à 150 % », prévu au plan : le réglage s'arrête à 20 px (125 %) ; mesuré à 20 px.
    - « Dans `lia-web-dev` », prévu au plan : le conteneur partagé s'est figé sous la charge ; tout a
      été vu sur un build de production servi à part (la recette hermétique du dépôt).
    - Les cases du plan ne sont pas cochées une à une : ce Journal est le registre de ce qui est fait.
  - **Fichiers.** Neufs, à INDEXER : 63 (`git status --short -uall` sur les chemins du chantier) :
    tout `apps/web/src/components/onboarding/` sauf les deux fichiers modifiés ci-dessous (cadre,
    étapes, démonstrations, essais), `apps/web/src/styles/onboarding.css`,
    `apps/web/src/components/settings/personality-style.tsx`,
    `apps/web/src/hooks/useColorThemeChoice.ts` et son essai,
    `apps/web/src/hooks/__tests__/useElementWidth.test.tsx`,
    `apps/web/src/lib/user-guide/page-sentences.ts` et son essai,
    `apps/web/src/lib/__tests__/color-themes.test.ts`, `apps/web/e2e/smoke/onboarding-tour.spec.ts`,
    `apps/api/alembic/versions/2026_12_24_0710-6d387815212b_personality_description_spelling.py`,
    `apps/api/tests/unit/test_personality_description_spelling.py`,
    `docs/architecture/ADR-429-The-Guided-Tour-Is-Played-Not-Told.md`,
    `docs/technical/ONBOARDING_TOUR.md`, la spécification et ce plan. Supprimés : les 11 de la tâche 9.
    Modifiés depuis la tâche 9 : `apps/web/src/hooks/useElementWidth.ts`,
    `apps/web/src/components/ui/option-card.tsx` et son essai,
    `apps/web/src/components/onboarding/OnboardingDialogContent.tsx`,
    `apps/web/src/components/chat/ProactiveFeedbackButtons.tsx` et son essai (mise en forme seule),
    `infrastructure/database/seeds/personalities_seed.sql`, `.claude/rules/areas/web-ui.md` (trois
    lignes), les données des cartes vivantes (`history.json` et ses six textes, `facts.json`,
    `docs/maps/`), les surfaces de comptes réalignées par `task release:sync-counts` (README,
    `docs/INDEX.md`, `CLAUDE.md`, les six `story.*.md`, `llms.txt`, une phrase des six
    `translation.json`) et les miroirs `AGENTS.md`.
  - **Ce qui reste à la release, au propriétaire** : indexer les fichiers neufs ; l'entrée du
    CHANGELOG et celle du changelog de l'aide ; la migration `6d387815212b` (données seules) part avec
    le prochain déploiement ; une phrase à ajouter, s'il le veut, au guide du système de design sur le
    fond d'une carte choisie.
  - **Limites connues, dites telles quelles** : sous 750 px de hauteur de fenêtre et à 1024 × 768,
    deux à quatre étapes défilent de quelques dizaines de pixels dans leur corps ; sur un téléphone très
    court, la fiche du plan attend sous les premières pages jusqu'au premier toucher ; rien n'a été
    joué sur un vrai téléphone ni avec un vrai compte neuf contre l'API réelle (les réglages passent par
    les portes des réglages, déjà en production) ; les textes allemand, espagnol, italien et chinois de
    la visite sont de moi, sans relecture d'un locuteur natif.
- **24/12/2026, 18 h 54 — revue à froid, sur la question du propriétaire.** À 18 h 22, le rapport final
  rendu depuis le matin : « es tu sincèrement et honnêtement pleinement satisfait et convaincu ? est ce
  générique, optimal, fiable et robuste ? ». Tout relu, le contexte de la session ayant été vidé entre
  temps : la porte, le cadre, les huit étapes et leurs règles pures, la feuille entière, les 176 textes
  dans les six langues, le document technique, la migration.
  - **Deux défauts trouvés, corrigés en TDD** :
    - À l'étape 2, un geste « pas encore atteint » était estompé avec sa boîte (`opacity: 0.6`) : son
      nom se lisait à 3,40 et sa phrase à 2,44 en clair (2,89 en sombre) tant que la scène jouait, pour
      les 4,5 qu'un texte demande. Le cliquet des textes estompés lit les classes des composants, pas
      une feuille, et le contrôle d'accessibilité du parcours passe la scène une fois jouée. Corrigé :
      un bord en pointillé (ce qui attend se dessine déjà ainsi dans la visite), les mots à pleine
      encre.
    - À l'étape du plan, la fiche de la page montrée devenait « lue à voix haute » au moment même du
      premier toucher : une zone qui devient vivante en même temps que ses mots changent n'est pas
      annoncée de façon fiable. Elle l'est maintenant dès que plus rien ne la bouge (un moment de plus à
      la marche, `WALK_SETTLE_MS`), donc avant tout toucher, et d'emblée en mouvement réduit ; elle
      reste muette pendant la marche. Raisonné sur la règle : aucun lecteur d'écran réel n'a été joué.
      Aucun essai ne tenait cette annonce jusque-là.
  - **Mesuré, sans défaut** : les fonds que la feuille teinte de l'accent ou mêle de deux jetons, onze
    couples encre et fond, sous les cinq accents et les trois profondeurs (quinze palettes) : tous
    au-dessus de leur seuil, le plus serré à 4,55 (la phrase au pied de l'accueil en miniature, en
    clair). Le parcours ne contrôlait que l'accent par défaut, et un contrôle ne mesure pas des mots
    posés sur les points de la scène.
  - **Lu dans le code plutôt que supposé, sans défaut** : les notifications dans les applications
    natives (`useFCMToken` les sait, la visite ne dit pas « non prises en charge » à tort) ; la liste
    des messages de la journée n'est jamais vide (un rappel est toujours offert) ; chaque texte lu est
    dans une portée servie au tableau de bord (gardé) ; la visite n'envoie aucune requête que
    l'application n'envoie déjà (son seul appel direct est celui de l'ancienne visite) ; « ni mot de
    passe ni numéro de carte » est tenu par l'invite d'extraction de la mémoire ; variables et marques
    de faits identiques dans les six langues (176 clés chacune) ; plus aucune référence à l'ancienne
    visite.
  - **Gardes et essais ajoutés** : `apps/web/src/styles/__tests__/onboarding-sheet.guard.test.ts`
    (aucune boîte de mots estompée dans la feuille, rouge avant la correction ; les onze couples dans
    les quinze palettes, leurs chiffres lus dans la feuille : un lavis porté de 6 à 14 % est attrapé
    dans les cinq palettes claires, feuille restaurée à l'identique) ; un couple au garde du design (le
    gris d'une description sur le lavis d'une carte choisie, celui qui était à 4,28 ce matin) ;
    `mixOklab` dans `contrast-math.ts` ; cinq essais sur l'annonce de la fiche (`PlanStep.test.tsx`,
    trois rouges avant, verts après).
  - **Preuves, sur l'arbre de 18 h 40** : 627 essais verts sur 627 (42 fichiers : la visite, ses
    voisins, les gardes de style) ; les 75 fichiers de gardes du frontend, 1 950 verts sur 1 951, le
    rouge étant `tracked-imports.guard` (17 imports de fichiers non indexés, le même compte que ce
    matin) ; build de production de 18 h 42 à 18 h 44 (1 min 53) ; parcours de la visite 34 verts sur
    34 (18 h 45, 1 min 18) ; l'étape 2 vue à l'image pendant que la scène joue, en français à
    1440 × 900 (clair et sombre) et à 390 px, en allemand à 320 px (rangées dans `captures-finales\`,
    14 à 17) ; `task lint:docs:preview` sortie 0. Serveur arrêté par son identifiant de tâche.
  - **Fichiers** : 64 neufs à INDEXER (un de plus, la garde de la feuille). Touchés par cette revue :
    `steps/PlanStep.tsx` et son essai, `ChoiceTile.tsx` (un commentaire), `styles/onboarding.css`,
    `docs/technical/ONBOARDING_TOUR.md` (règle 9 complétée, règle 12 neuve), et deux fichiers suivis de
    la garde de contraste, par ajouts seuls (`styles/__tests__/contrast-math.ts`,
    `styles/__tests__/design-contrast.guard.test.ts`).
  - **Relevé et laissé, dit tel quel** : l'étape du ton dit un échec de lecture sans bouton
    « Réessayer » (la lecture est retentée d'elle-même à l'arrivée sur l'étape, et l'étape se passe) ;
    `StartStep` lit l'état de la liste de démarrage par la même conversion de type que la carte
    d'accueil (deux lecteurs d'un même champ, sans porte commune) ; les trois demandes de la
    démonstration sont les mêmes sur toute instance (fictives, et dites telles) ; le plan charge le
    fichier entier du guide de la langue lue (une cinquantaine de kilo-octets) pour quelques phrases.
  - **Non rejoués** : la suite complète du frontend et sa couverture (la passe de ce matin fait
    référence ; trois fichiers de production touchés depuis, tous couverts par les essais ci-dessus).
- **24/12/2026, 19 h 26 — suite de la même revue : la visite REJOUÉE depuis l'aide, deux défauts de
  plus.** Ce chemin n'avait aucun scénario au navigateur.
  - **Rejouée, la visite réécrivait sa fin** (`onboarding_completed`, déjà vrai), et aucune de ses
    sorties ne s'ouvre avant que cet enregistrement réussisse : un serveur muet retenait la personne
    dans un dialogue qu'elle avait ouvert pour regarder (ni croix, ni Échap, par contrat). Un compte
    qui a fini la visite n'a rien à enregistrer : la sortie est immédiate, sans requête. C'est un écart
    à la ligne « contrat inchangé » de la spécification (§ 7), qui reprenait l'ancien dialogue, défaut
    compris ; le contrat d'une PREMIÈRE visite ne change pas. Coût si j'ai tort : aucun enregistrement
    n'est perdu, la préférence est déjà vraie.
  - **Fermée, la visite ne rendait le clavier à personne** : Radix le renvoie au déclencheur d'un
    dialogue, et celui-ci n'en a pas (une page l'ouvre, ou il s'ouvre seul). Vu au navigateur, où
    l'élément actif restait `<body>` après « Passer la visite » ; aucun essai unitaire ne le voyait.
    Le cadre se souvient de qui avait le clavier quand il est dessiné et le lui rend
    (`OnboardingDialogContent.tsx`, `onCloseAutoFocus`). Pour un compte neuf, rien ne change : personne
    ne l'avait.
  - **Essais** : quatre essais unitaires (`OnboardingTour.test.tsx` : rien d'enregistré par « Passer »,
    rien par le dernier bouton, la sortie tient quand le serveur ne répond pas, le clavier revient au
    bouton ; les quatre rouges avant, verts après) et un scénario au parcours, le 35e (ouverte à la
    demande, rien d'écrit, le clavier sur son bouton), rouge sur le build de 19 h 05 pour le clavier
    seul, vert sur celui de 19 h 16.
  - **Preuves, sur l'arbre de 19 h 15** : 637 essais verts sur 637 (43 fichiers) ; build de production
    de 19 h 16 à 19 h 19 (3 min 29) ; parcours de la visite et de la page d'aide, 37 verts sur 37
    (19 h 19, 2 min 23) ; types des parcours verts ; `task lint:docs:preview` sortie 0 ;
    `task lint:frontend` sortie 0 (19 h 22 à 19 h 38 : dépendances conformes au verrou, ESLint, Prettier,
    les quatre cliquets tiennent, `tsc` non incrémental) ; les 75 fichiers de gardes du frontend, 1 950
    verts sur 1 951, le rouge étant `tracked-imports.guard` (18 imports de fichiers non indexés, dont
    toujours 4 à moi ; le 18e est d'une autre session). Serveur arrêté par son identifiant de tâche,
    rien n'écoute sur 3117.
  - **Fichiers touchés en plus** : `OnboardingTour.tsx` et son essai, `OnboardingDialogContent.tsx`,
    `e2e/smoke/onboarding-tour.spec.ts`, `docs/architecture/ADR-429-…` (décisions 7 et 8 tenues à jour)
    et `docs/technical/ONBOARDING_TOUR.md`. Toujours 64 neufs à INDEXER.
