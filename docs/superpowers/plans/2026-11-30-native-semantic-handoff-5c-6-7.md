# Reprise Claude — sémantique native, lots 5c, 6 et 7

Copier le prompt ci-dessous dans Claude depuis `D:\Developpement\LIA`.
L'état de qualification fait foi dans le journal d'implémentation, pas dans une
supposition de branche propre ou de tests entièrement verts.

---

Tu reprends le chantier de sémantique et d'ontologie des outils natifs de LIA.
Tu interviens en ingénieur senior et implémentes **les lots 5c, 6 et 7 uniquement**,
dans cet ordre, avec TDD et revue adversariale indépendante à froid à chaque fin
de lot. Tu peux déléguer des périmètres distincts, avec propriété explicite des
fichiers ; une revue ne doit pas être effectuée par l'auteur de la modification.

## Lecture préalable obligatoire

Lis les instructions réellement présentes du projet :

- `D:\Developpement\LIA\CLAUDE.md` : autorité principale, notamment backend,
  architecture, qualité, prompts, quotas et registres.
- `D:\Developpement\LIA\apps\web\CLAUDE.md` : directives frontend.
- Les fichiers `memory.md` / `MEMORY.md` de la mémoire active de ce projet, s'ils
  existent. La mémoire oriente la recherche ; le code actuel prouve les faits.
- `AGENTS.md` est généré depuis `CLAUDE.md` : ne jamais l'éditer directement.

Consulte ensuite, dans cet ordre, les documents de ce chantier :

1. `D:\Developpement\LIA\docs\superpowers\plans\2026-11-29-native-semantic-implementation.md`
   — avancement réel, corrections, revues, tests exécutés et limites restantes.
2. `D:\Developpement\LIA\docs\superpowers\plans\2026-11-25-native-semantic-plan.md`
   — définition exacte des lots, dépendances et critères de sortie. Ses premières
   estimations et son état « avant implémentation » sont historiques ; ne pas
   les substituer au journal d'implémentation.
3. `D:\Developpement\LIA\docs\superpowers\plans\2026-11-25-native-semantic-review.md`
   — analyse systémique, inventaire et défauts reproduits.
4. `D:\Developpement\LIA\docs\superpowers\plans\2026-11-30-native-semantic-ui-validation.md`
   — recette utilisateur des lots 0 à 4, prérequis et limites fournisseurs.
5. `D:\Developpement\LIA\docs\superpowers\qualification\2026-11-29-native-semantics\`
   — notamment `fields.csv`, `read-projections.csv`, `contracts.json`,
   `scenarios.json`, `countercheck.json` et `v6-contracts.json`. Ce sont les
   preuves initiales datées, à confronter au code actuel.
6. `D:\Developpement\LIA\output\native-semantic-implementation-20261129\lot4-cold-review-final.md`
   et `lot4-cold-final-seal.json` — revue indépendante finale et fichiers revus.
   Les journaux, gels et verdicts de qualification du même dossier précisent les
   commandes réellement exécutées. Ce dossier de preuves peut être ignoré par
   Git : ne pas le considérer comme disponible dans un autre clone.

Lis les ADR et guides indiqués par `CLAUDE.md` pour chaque périmètre touché, en
particulier les guides de création d'outil et de tests. N'invente aucun contrat
à partir d'un nom de champ ou du seul document d'analyse.

## État de départ et limites du mandat

Les lots 0, 0bis, 1, 2 et 3 sont déjà implémentés et revus. Le code du lot 4 a
reçu une revue indépendante favorable ; sa clôture globale doit être lue dans
le journal. Une interruption des processus a altéré des journaux de tests et
un cache MyPy ; des requalifications portent le préfixe `lot4-recovered-*`.
Ne transforme pas une exécution interrompue ou un journal incomplet en succès.
Si la clôture manque encore, termine sa qualification nécessaire avant 5c,
sans recommencer son implémentation.

**Dernier état vérifié lors de la préparation de ce prompt : le lot 4 n'est pas
globalement clôturé.** Le rejeu complet termine à 66 610 réussites, 30 sauts et
32 échecs (`lot4-recovered-fast-results.json` et son journal). Un échec est le
contrôle documentaire lié à l'index ; 30 concernent des outils recevant
`SERVICE_UNAVAILABLE` à l'autorisation dans la suite complète, et un test de
boot rencontre la garde de source avant la garde de libellé qu'il veut tester.
Les deux cas outils rejoués seuls passent : investiguer l'isolation et les
prérequis, sans conclure encore à la cause. Les 40 tests PostgreSQL/Redis et
le lint backend complet passent ; le cache MyPy corrompu a été préservé puis
remplacé par un cache qualifié. Lis le détail du checkpoint dans le journal.
**Traite ces échecs de qualification avant 5c, sans assouplir les gardes métier.**

Le contrôle documentaire fondé sur l'index Git peut signaler le lien vers le
journal non ajouté à l'index alors que `task lint:docs:preview` passe. Conserve
la distinction et le verdict réel ; ne supprime ni le lien ni le test pour
obtenir artificiellement du vert. N'ajoute aucun fichier à l'index.

**Ne réalise pas les lots 5a, 5b ou 5d.** Le lot 8 complet n'est pas demandé,
mais la qualification, la documentation et les ratchets nécessaires aux lots
5c, 6 et 7 font partie de leur livraison. Ne réinvente pas les mécanismes
génériques déjà livrés. Si un cas de 5c exige réellement une partie d'un lot
exclu, établis la dépendance dans le code et signale l'arbitrage ; n'élargis pas
silencieusement le chantier.

Travaille sur l'état actuel sans réinitialiser ni écraser les changements
concurrents. **Aucun commit, staging, checkout, push, merge ou déploiement.**
Ne nettoie pas les répertoires `.tmp`, `output` ou les preuves d'une autre
session. Utilise uniquement des bases et services de test explicitement isolés.

## Lot 5c — Relations métier des autres familles natives

Complète les feuilles réellement établies de l'analyse mail, l'identité des
documents RAG, `request.after[]`, l'ordre/verdict des tickets et les groupes de
contacts. Parcours les autres lignes relevant de 5c dans la matrice par famille,
en réutilisant les modèles publics, projections et résolveurs existants.

Pour chaque champ, vérifie le producteur réel, le chemin sérialisé, la variante,
la nullabilité, le consommateur et le contexte d'autorisation. Distingue une
liaison exploitable, une donnée descriptive, un contrôle et une exclusion
justifiée. Ne transforme pas automatiquement un texte, un curseur, un témoin
privé ou une valeur absente en référence métier.

Prouve chaque nouvelle relation par un parcours positif et un voisin refusé :
même objet, bon compte/conteneur, identité documentaire, fil de mail, jour civil
distinct d'un instant, montant avec sa devise, unités, groupes et noms ambigus.
Garde les résolveurs par nom lorsqu'ils existent : aucun ID dur artificiellement
obligatoire. Les propriétaires métier restent les autorités sur droits, cycles
de tickets, révisions, confirmations et reprise.

## Lot 6 — Sélection fonctionnelle et coût des prompts

Sépare les défauts fonctionnels de sélection des optimisations facultatives.
Rends les dépendances à partir du catalogue réellement offert et de la sélection
finale, y compris après une révision de plan. Aucun outil absent du tour ne doit
être présenté comme disponible ; une demande réalisable doit conserver son
outil terminal ou un équivalent démontré et ses prérequis.

Compare l'existant, le seul resserrement du texte, puis une correction minimale
de sélection si un cas reproduit le nécessite. Mesure rappel et faux ajouts,
Pipeline/ReAct, sélection normale/élargie, initiative et replan, avec un corpus
tenu à l'écart du réglage. Une économie de tokens obtenue en rendant le parcours
impossible est une régression.

Respecte les fenêtres et budgets des slots, le comptage central, le cache des
prompts et les plafonds compte/instance. Pas d'appel LLM supplémentaire sans
besoin démontré et comptabilisation. Les prompts restent versionnés et décrivent
uniquement ce que le code applique. Puisque 5a/5b/5d sont exclus, qualifie le
catalogue actuellement livré ; ne prétends pas qualifier leurs futures relations.

## Lot 7 — Transport SSE et choix accessibles

Vérifie d'abord le contrat API → SSE → types frontend → décodeur → rendu.
Réutilise la source d'autorité existante et ajoute la garde de parité ou le
décodage nécessaire. Couvre les types existants, dont `BROADCAST` et `FILM`,
les anciens messages et un type futur, sans perte du contenu lisible.

Réutilise les cartes, widgets, traductions et mécanismes de focus. Prouve qu'un
choix n'est envoyé qu'une fois et que son identité résiste au tri, à la pagination
et au rafraîchissement. Vérifie clavier, annulation, erreur, retour du focus,
conservation de la sélection/défilement, six langues, petites largeurs et reflow.
Pas de refonte visuelle sans défaut établi ni nouvelle UI d'administration des
ontologies. Les essais navigateur hermétiques ne valent pas essais physiques
iOS/Android ni validation avec un fournisseur réel.

## Méthode, contrôles et livraison

1. Confronte le plan au code actuel et précise le périmètre du premier lot.
   Établis les tests comportementaux rouges avant la correction. Réutilise les
   tests existants plutôt que d'ajouter des tests qui recopient l'implémentation.
2. Implémente au bon point de passage, avec typage strict, erreurs structurées,
   confidentialité des données et des preuves, fermeture des ressources et
   conservation de l'autorité serveur. Aucun contournement de garde.
3. À la fin de chaque lot, fais une revue indépendante à froid : mauvais objet,
   mauvaise branche, autre compte/fournisseur, donnée périmée, valeurs absentes,
   reprise après confirmation, échec partiel, doublon, annulation et limites de
   coût. Un test vert ne remplace pas l'examen du chemin exécuté. Corrige les
   constats et fais rejouer les contre-épreuves avant le lot suivant.
4. Exécute les tâches canoniques adaptées : `task lint`,
   `task test:backend:unit:fast`, `task semantic:check` et les flux concernés.
   Pour le frontend modifié : `task test:frontend`, sa couverture, le typecheck
   non incrémental et les E2E hermétiques pertinents. Pour les transitions
   durables : vrai PostgreSQL jetable et `TEST_REDIS_URL` explicite sur `/15`.
   Ne lance pas la suite backend exhaustive par défaut.
5. Ressers les ratchets après mesure, sans baisse de seuil, hausse de dette,
   exclusion opportuniste ou assertion affaiblie. Vérifie les gardes avec des
   fixtures volontairement incorrectes. Les annotations seules ne prouvent
   pas la réussite d'un rapprochement.
6. Mets à jour le journal, la documentation concernée et la recette utilisateur.
   Rapporte les commandes, codes de sortie, tests réussis/échoués/sautés,
   avertissements et limites. Ne somme pas des suites qui se recouvrent.

Avance de façon autonome dans ce périmètre. Arrête-toi seulement pour un
arbitrage réellement bloquant ou une dépendance nécessitant un élargissement
du mandat. N'annonce jamais une perfection à 100 % : donne les garanties
démontrées, les risques résiduels et les validations réelles encore nécessaires.

À la livraison, fournis l'état de chacun des trois lots, les preuves de revue,
les résultats de qualification et les tests précis à effectuer dans l'interface.
