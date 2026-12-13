# Six évolutions du 12/12/2026 — plan d'exécution

Demande du propriétaire (12/12, 03 h 25), exécution autonome en TDD, inline, revue adversariale
à froid exhaustive à la fin de chaque lot. Registre : `.superpowers/sdd/2026-12-12-six-evolutions/`.

Ordre retenu (le comment est à moi) : le défaut d'abord, puis l'interface, puis les capacités.

| Lot | Sujet | Choix de conception touché |
|---|---|---|
| A | Discussions proactives : « plafond du jour atteint » affiché à tort | aucun (défaut) |
| B | Bulles de LIA : icônes au survol ou à la sélection | ADR-208 (actions jamais invisibles au clavier), UXR lot 1 (rangée dans la bulle), décision du 24/10 (réponses d'une discussion en bout de rangée) |
| C | Personnalité « Rebelle » | catalogue de 14 personnalités (comptes publiés) |
| D | Recherche transverse dans les mémoires | ADR-415/416 (écran en quatre parties) |
| E | Nouveaux moments anticipés | ADR-281 (pas de `deadline_eve` ni `counterparty_silence`) |
| F | Outils › E-mails › LIA : libellé proposé par e-mail | ADR-399 (un e-mail jugé une fois), ADR-369 (gestes de la personne) |

## A — plafond affiché à tort (cause prouvée en base de dev)

Chaque passage réserve son estimation (≈ 20 $ = tout le plafond du jour de la personne) ;
`SpendRepository.availability` (lecteur unique : l'écran) compte `spent + held`, donc la
réservation EN COURS du passage (la reconstruction que la personne vient de demander) comme une
dépense : l'écran dit « plafond atteint » pendant tout passage, et après si la lecture tombe
entre la libération du bail et le solde. Correction : la question de l'écran est « un passage
SUIVANT pourrait-il démarrer ? » ; une réservation `held` ne pèse que ce qu'elle a déjà engagé
(`issued_usd`), le reste lui revient à son solde. Les réservations `uncertain` gardent leur poids.
Test d'intégration PostgreSQL d'abord (rouge sur le code actuel).

## B — icônes des bulles

Rangée d'icônes (copier, garder, partager, télécharger, avis, réponses d'une discussion, trace,
Répondre) repliée par défaut ; montrée au survol (appareils à pointeur fin, petite intention),
à la sélection de la bulle (clic ou toucher hors contrôle, une seule bulle à la fois, Échap ou
clic ailleurs désélectionne), au focus clavier dans la bulle, et tant qu'un de ses contrôles est
ouvert, occupé ou dit une erreur. Restent toujours visibles : les actions nommées (Réessayer,
pairs, tickets, rappels) et ce que le tour a fait (ADR-263). Pas de `visibility: hidden` (le
clavier doit pouvoir y entrer), `overflow: clip` (le focus ne fait pas défiler la boîte repliée).
Parcours e2e existants qui cliquent ces icônes : adaptés (survol ou sélection d'abord).

## C — personnalité « Rebelle »

Ligne `rebel` (prompt, OCEAN, PAD), six traductions (titre, description), migration Alembic
idempotente (insertion sans écraser une édition d'administrateur), seed et vérification des
seeds (15 / 90), comptes publiés (« 14 personnalités » → 15) dans les six langues, FAQ.

## D — recherche transverse

Une route de lecture (`GET /memories/search`) : règles et directives, faits pérennes, faits
ponctuels, échanges, journal de LIA ; une lecture `containing` (casse et accents indifférents,
jokers littéraux) par mémoire, comptes EXACTS par agrégat, une page bornée par mémoire, coupe
dite. Écran : un champ en tête de la section Mémoire ; tapé, les parties cèdent la place aux
résultats groupés (lignes et actes existants réutilisés).

## E — moments anticipés

Deux genres dont l'instant ne se voit pas d'une lecture qui regarde devant, et que rien d'autre
ne couvre : `invitation_pending` (une invitation sans réponse dont le début approche) et
`absence_return` (le matin qui suit une période de plusieurs jours). Écartés et pourquoi :
« avant une réunion » (palier 2 du heartbeat : réunion dans les deux heures et offre de
préparation), départ (conseil de départ P6), anniversaire (palier 2), échéance (boucles
ouvertes, ADR-281). Consigne par genre dans un fichier de lignes versionné.

## F — libellé proposé

Le tri lit les libellés de la personne (Gmail) ou ses dossiers (Outlook, iCloud) une fois par
passage, le modèle choisit le plus pertinent ou aucun, la règle le garde seulement s'il est dans
la liste et pas déjà posé ; le panneau propose « Appliquer le libellé « X » » (Gmail) ou
« Ranger dans « X » » (dossiers), geste de la personne par les portes des Outils ; un libellé
posé ailleurs retire la proposition. L'assistant lit la même proposition.
