# Monde LIA — plan d'optimisation des ressources

Révision : 2026-11-22. Le plan garde les mesures de prototypes qui ont guidé les choix. Le [rapport d'exécution](2026-11-21-world-resource-analysis.md#v%C3%A9rifications-sur-limpl%C3%A9mentation) suit les mesures prises sur le renderer intégré.

> **For agentic workers:** Use `superpowers:executing-plans` to implement the ordered lots. Work inline. No Git operation is authorized. Preserve concurrent changes.

**Goal:** Supprimer les allocations, rétentions et reconstructions inutiles du Monde, améliorer les transitions et les revisites, et préserver exactement le rendu, les interactions et les frontières métier.

**Architecture:** Conserver Canvas2D, les peintres, la simulation et les autorités actuels. Corriger les dépendances des caches ; réutiliser une géométrie mesurée ; ajouter une petite réserve de sols hors champ. Chaque ressource appartient à un renderer et disparaît avec lui. Aucun worker, service de préparation, préchargement général ou changement de cadence.

**Tech Stack:** TypeScript strict, React, Canvas2D, Vitest, Playwright. Aucune nouvelle dépendance.

**References:** [Analyse et mesures révisées](2026-11-21-world-resource-analysis.md), [contrat du Monde](../../technical/WORLD_PROTOTYPE.md), [ADR-365](../../architecture/ADR-365-Private-Native-LIA-In-An-Authoritative-Isometric-World.md), [doctrine de tests](../../guides/GUIDE_TESTING.md).

## Décisions et limites

| Décision | Preuve disponible | Limite à garder visible |
|---|---|---|
| Garder les images compatibles lors d'un changement de qualité | Huit transitions, trois moteurs, zéro différence de pixels ; aucune reconstruction basse ↔ équilibrée | Le changement vers une autre densité reste invalidant |
| Libérer toutes les couleurs de l'ancien éclairage | Deux cycles, trois moteurs, zéro différence ; pic mesuré 159,5 → 102,7 Mio | Le retour à un éclairage libéré doit refabriquer sa couleur |
| Réutiliser le recadrage et la couverture | 400 clés réelles puis 5 268 comparaisons étendues par moteur, zéro différence avec lecture préalable de 1 × 1 pixel ; transition médiane 236,8 → 156,7 ms | Une première géométrie nécessite toujours la lecture complète |
| Réserver au plus 8 Mio de sols hors champ | Quatre allers-retours : 48 → 0 reconstructions ; réserve effective 5,12 Mio ; 30 états visuels exacts par moteur | Un saut vers un endroit inconnu fabrique encore ses sols ; la réserve peut augmenter le plateau d'autres parcours |

Le coût froid applicatif est confirmé, jusqu'à une longue tâche de 295 ms dans le passage bureau mesuré. Les lots ci-dessous ne promettent pas de supprimer chaque blocage de première découverte. Ils ne doivent pas être vendus comme une preuve de fluidité parfaite sur tout appareil. Une baisse de qualité, un décor absent pendant sa préparation ou une cadence réduite ne constituent pas une correction acceptable.

Les variantes worker, atlas groupé, surfaces CPU forcées, dessin sans recadrage immédiat et préparation synchrone supplémentaire ont été écartées pour différence visuelle ou absence de bénéfice net. Elles ne sont plus des prérequis cachés de ce plan.

## Contrats transverses

- Les peintres, proportions, couleurs, ombres, animations, population, projections, ordre de profondeur, collisions, masques de sélection et photos gardent leur sémantique.
- La basse qualité conserve sa cadence actuelle ; le choix automatique mobile et les préférences explicites restent inchangés.
- Aucun cache global partagé entre comptes, aucune ressource survivant à son renderer, aucune file de travail en arrière-plan ajoutée.
- Aucune génération, consultation ou écriture métier ajoutée au pan/zoom. La marche conserve les publications de position ; le polling métier préexistant garde son rythme.
- Les appels Langues, remarques et traduction gardent leurs autorisations, annulations, plafonds de tokens/coût et comptabilisation. Aucun endpoint, modèle SQL, prompt ou registre n'est modifié.
- Les tests nouveaux prouvent un risque : invalidation, équivalence de pixels, budget, fermeture ou interaction. Ne pas tester des détails de stockage sans conséquence observable.
- Après chaque lot : tests du défaut initial, preuve du gain, puis verrouillage du ratchet correspondant. Ne pas relever un plafond pour absorber le coût de la correction.
- Réutiliser `freeSprite`, `spriteBytes`, `bakeRatio`, les fixtures et les tests existants. Ne pas transformer les différents caches en infrastructure générique spéculative.

## Lot 1 — Porter les preuves vers les oracles permanents

**Fichiers :** `apps/web/e2e/fixtures/world-art.ts`, `world-session.ts`, `world-scene-navigation.ts`, `api-network-guard.ts` ; `apps/web/e2e/smoke/world-art.spec.ts` et nouveau `world-resource-lifecycle.spec.ts`. Les probes temporaires sont des références, pas une bibliothèque à importer par le produit.

- [ ] Reprendre les mêmes scènes et la même graine. Capturer source, moteur, viewport, DPR, qualité, éclairage, animation et état froid/chaud avec chaque preuve.
- [ ] Comparer dans chaque moteur le témoin et la variante sur une horloge figée, après préparation des images nécessaires. Exiger un témoin/témoin exact avant l'oracle d'optimisation.
- [ ] Mesurer créations et octets libérés en instrumentant les vraies fabriques et surfaces. Les doubles jsdom sont réservés aux transitions et aux erreurs ; seuls les navigateurs prouvent les pixels.
- [ ] Porter les parcours : arrivée, première entrée Langues, pan libre, même pan revisité, marche, suivi caméra, zoom molette et pincement, qualité, cycle complet jour/nuit, sortie/réentrée.
- [ ] Affirmer les deux coordonnées de l'avatar pendant la manipulation de caméra. Affirmer aussi le mouvement de la caméra pendant le suivi : le déplacement du seul avatar ne prouve pas ce suivi.
- [ ] Distinguer occasions rAF et frames réellement rendues. Enregistrer longues tâches, p50/p95/p99 et maximum, temps de fabrication, pixels lus et nombre de lectures.
- [ ] Vérifier le réseau avant, pendant et après chaque geste. Compter séparément les lectures périodiques autorisées ; refuser une génération ou une nouvelle fréquence de lecture induite par la caméra.
- [ ] Reprendre trois sorties sur le même document, suspension/reprise simulée et absence de dessin après destruction. Garder la qualification OS/mobile physique distincte.
- [ ] Ajouter les cas qui échouent aujourd'hui : reconstruction basse ↔ équilibrée, maintien des couleurs diurnes la nuit, reconstruction répétée des mêmes sols. Garder les témoins de pixels et de fermeture verts avant modification.
- [ ] Pour les temps, rejouer au moins six paires alternées sur le même hôte optimisé, sans autre benchmark concurrent. Aucun seuil en millisecondes issu d'un GPU de bureau n'est imposé à toute la CI.

**Ratchet :** scénario versionné et métriques déterministes. Les compteurs futurs sont dérivés du corpus actuel, pas d'une copie manuelle de sa taille. Le seuil artistique existant reste celui déclaré dans `world-art.spec.ts`.

## Lot 2 — Invalider seulement quand la densité change

**Fichiers :** `apps/web/src/features/world/renderer.ts`, `art/prop-frame.ts` ; tests existants `__tests__/renderer-reactive.test.ts` et nouveau `__tests__/renderer-resources.test.ts`.

- [ ] Caractériser le passage par chaque qualité, y compris même qualité répétée, avant le changement de production.
- [ ] Centraliser le groupe de densité utilisé par `bakeRatio` et l'invalidation : basse et équilibrée partagent un groupe, haute un autre. Réutiliser ce choix pour les densités dépendantes déjà présentes, sans liste de quartiers.
- [ ] Conserver les caches d'avatars et d'habitants, dont la densité est fixe. Leurs propriétaires actuels gardent leurs bornes et leur invalidation propre.
- [ ] Conserver statiques et réactifs lors d'un changement de qualité compatible ; continuer à les libérer quand leur groupe de densité change.
- [ ] Continuer à mettre à jour la qualité de dessin et à redimensionner le canvas selon le DPR courant. La conservation d'une texture ne doit pas figer une animation ni le réglage de résolution de sortie.
- [ ] Vérifier les huit transitions mesurées et leurs inverses avec décor, réaction, sièges, avatar, habitants et photo. Tester l'absence d'effet après destruction.
- [ ] Ne pas optimiser séparément chaque maison lors d'un rare passage en haute qualité : le bénéfice supplémentaire n'a pas été mesuré et ne justifie pas un second système de dépendances.

**Acceptation et ratchet :** zéro nouvelle peinture compatible basse ↔ équilibrée ; densité haute réellement reconstruite ; pixels, sélection et photos identiques ; aucune surface supplémentaire retenue ; destruction à zéro.

## Lot 3 — Rendre explicite la dépendance à l'éclairage

**Fichiers :** `renderer.ts`, `art/lighting.ts`, `__tests__/renderer-resources.test.ts`, oracle artistique.

- [ ] Remplacer la règle « la clé contient une nuit » par une dépendance obligatoire à la création de chaque asset statique : `ambient` ou `independent`.
- [ ] Garder sprite et dépendance dans la même entrée typée. Centraliser la libération conditionnelle avec `freeSprite`, afin que qualité, saison, maison, enseignes et destruction ne puissent laisser une seconde collection périmée.
- [ ] Déclarer `ambient` pour les couleurs de props, les bandes du plateau et l'haltère porté, même lorsqu'ils sont créés de jour. Déclarer indépendants les masques, faces de sièges, ombres de sol et effets dont la peinture ne lit pas cet éclairage.
- [ ] Définir l'identité lumineuse à partir du comportement de `nightStrength` : une identité commune quand il vaut zéro, la phase teintée sinon. Ne pas invalider entre matin, midi et après-midi si la peinture ne change pas.
- [ ] Libérer l'ancienne génération dépendante à la transition, conserver les images indépendantes. Les réactifs gardent leur cache borné et leurs clés d'éclairage ; ne pas changer leur animation.
- [ ] Rejouer deux cycles complets et les transitions rapides, y compris intérieur/extérieur, plateau, haltère porté, siège et objets sélectionnés. Tester aussi éclairage inchangé et changement météo sans changement de phase.
- [ ] Vérifier que saison, palette privée et enseignes restent invalidantes, avec retour à une valeur ancienne. Aucune réapparition de pixels d'un précédent compte ou d'une précédente palette.

**Acceptation et ratchet :** aucun stock statique de couleurs appartenant à l'éclairage précédent, masques conservés, plateau mémoire stable sur plusieurs cycles et pixels exacts. Les anciennes images réactives restent limitées par leur budget actuel. Mesurer aussi le temps du retour au jour : l'économie mémoire doit être évaluée avec son coût de reconstruction. Ce lot précède la réutilisation de disposition, puis les deux sont qualifiés ensemble.

## Lot 4 — Réutiliser la disposition sans supprimer la synchronisation nécessaire

**Fichiers :** `art/sprite-trim.ts`, `renderer.ts`, nouveau `art/sprite-layout-cache.ts` ; `__tests__/sprite-trim.test.ts`, nouveau `__tests__/sprite-layout-cache.test.ts`, corpus navigateur.

### Structure retenue

- [ ] Factoriser la mesure et l'application du recadrage dans `sprite-trim.ts`. `trimSprite` reste la porte existante et délègue à ces mêmes primitives ; aucun second algorithme de marges, de couverture ou d'ancrage.
- [ ] Décrire une disposition immuable : dimensions source, rectangle retenu, dimensions/ancrages projetés et tableaux de couverture. Les tableaux partagés ne sont jamais modifiés par leurs lecteurs.
- [ ] Ajouter un cache LRU de dispositions local au renderer. Budget proposé : **2 Mio de charge logique** et **1 024 entrées maximum**, déclarés comme constantes dans le module propriétaire. La charge inclut tableaux, scalaires et taille de clé ; elle ne prétend pas mesurer l'overhead du moteur JS.
- [ ] Ne jamais y conserver de canvas, d'ImageData ou de pixels RGBA. Une entrée trop grande n'est pas cachée ; elle reste utilisable pour ce dessin. Éviction et destruction lâchent leurs références.
- [ ] Le cache concerne les props statiques colorés dont seul l'éclairage varie. Réactions, masques, sols, ombres et autres fabriques conservent leur voie actuelle.

### Identité et exécution

- [ ] Réutiliser l'identité de peinture existante et ajouter les dépendances absentes : densité réelle, dimensions/ancrages source et texte réel de l'enseigne. La phase lumineuse est exclue ; saison effective, palette privée, variante, orientation et mode couleur restent inclus.
- [ ] Ne pas s'appuyer sur le seul marqueur `:signed`. Un texte traduit différent peut changer la silhouette. Invalider les dispositions concernées par les mêmes événements que leurs peintures.
- [ ] Sur absence : mesurer avec la lecture complète actuelle, appliquer le recadrage, puis conserver uniquement la disposition valide.
- [ ] Sur hit compatible : peindre et teinter avec les mêmes fonctions, lire **1 × 1 pixel** sur la source, puis appliquer la disposition. Cette lecture conserve le chemin qui a passé l'oracle ; sa suppression exige une nouvelle preuve et n'appartient pas à ce lot.
- [ ] Sur dimensions incompatibles, lecture refusée ou contexte indisponible : conserver le chemin actuel et sa gestion d'une surface illisible. Ne pas inventer de couverture, ni produire une image vide, ni casser la sélection.
- [ ] Libérer la source exactement lorsque le recadrage actuel la libère. Les images non recadrées, transparentes ou non rentables gardent leur comportement.

### Tests et ratchet

- [ ] TU : image vide, pixels au bord, marge, recadrage non rentable, source non lisible, contexte de destination absent, hit/miss, éviction, entrée trop grande, borne en entrées, double destruction, invalide puis reprise.
- [ ] TU : identité différente pour signes dans les six langues, saison, palette, densité et dimensions ; partage possible uniquement entre peintures réellement identiques.
- [ ] Navigateur : toutes les clés réelles de props, densités utilisées, phases teintées, saisons et signes ; comparer pixels, dimensions, ancrages et colonnes de couverture.
- [ ] Comparer aussi des scènes composées aux zooms bas, normal et haut, avec occlusion, sélection, silhouettes animées et photo. Un sprite isolé exact n'est pas l'unique oracle.
- [ ] Vérifier les deux budgets et zéro disposition détenue après destruction. Afficher séparément les octets de dispositions et les textures dans les preuves ; ne pas changer silencieusement la signification de `textureBytes`.
- [ ] Rejouer les six paires avec le lot éclairage activé : quantité de pixels lus réduite, résultat exact, temps de transition amélioré et absence de régression à froid. Ne pas annoncer une réduction du nombre de synchronisations ni un gain de pan chaud non mesuré.

**Ratchet :** budget de charge/entrées, nombre et surface des lectures selon hit/miss, identité visuelle stricte. La couverture monte seulement après la mesure complète prescrite.

## Lot 5 — Réserver les sols récents sans évincer le visible

**Fichiers :** `renderer.ts`, `__tests__/renderer-resources.test.ts`, oracle de navigation.

- [ ] Conserver `chunks` comme ensemble actif ; ajouter une réserve hors champ possédée par le même renderer et limitée à **8 Mio**.
- [ ] Au début du traitement des sols : déplacer les sortants dans la réserve, restaurer les entrants déjà présents, puis évincer les plus anciens hors champ jusqu'au budget. Parcourir et dessiner ensuite dans l'ordre actuel.
- [ ] Un chunk appartient à un seul ensemble. Déplacer ne copie pas sa surface. Tout retour retire sa taille de la réserve ; toute sortie remet à jour sa récence.
- [ ] Ne jamais appliquer le plafond de réserve au visible. Ne pas transformer le cache en LRU global qui pourrait reconstruire une surface visible à chaque frame.
- [ ] Réutiliser `spriteBytes` et `freeSprite`. Inclure la réserve dans `textureBytes` et dans la destruction, sans double compte ni double libération.
- [ ] Conserver peinture, frontières de sol, couverture d'eau et garde de visibilité actuelles. Ni nouvelle génération de textures, ni préchargement de territoire.
- [ ] TU et navigateur : aller-retour court, saut lointain, zoom maximum/minimum, viewport large et étroit, caméra en bord de monde, rotation, changement de DPR et destruction répétée.
- [ ] Prouver le plateau sous longue exploration : chaque visible protégé, chaque hors champ compté et réserve toujours bornée. Un budget testé très petit ou nul doit rester correct, simplement moins performant.
- [ ] Porter l'oracle exact de la réserve de 8 Mio : trente états composés par moteur, trois qualités, franchissements et retours. Le réglage a été mesuré pour les créations sur Chromium et pour les pixels dans les trois moteurs ; l'implémentation réelle doit conserver ces deux preuves.

**Acceptation et ratchet :** zéro reconstruction après chauffe sur la trajectoire courte qualifiée ; évictions prévisibles sur un grand saut ; maximum hors champ fixé par sa constante ; sortie à zéro. Le plafond artistique existant doit encore passer avec la réserve incluse. Si le cumul dépasse ce plafond, réduire la réserve après mesure ; ne pas réduire le contenu ou relever le plafond.

## Lot 6 — Qualifier l'ensemble, resserrer les ratchets, documenter

### Matrice fonctionnelle et ressources

- [ ] Refaire les parcours complets en basse, équilibrée et haute qualité, DPR 1/2/3, bureau et petit écran. Distinguer cadence volontaire, temps CPU de rendu et longues tâches.
- [ ] Vérifier pan libre, zoom au pointeur, pincement, marche et suivi, clavier, focus, navigation par lieu, HUD replié, rotation et absence de débordement.
- [ ] Reprendre jour/nuit, saisons, changement de langue et d'enseigne, palette privée, réactions, réduction des animations, sélection derrière les décors, sièges, photos et habitants.
- [ ] Vérifier les fenêtres Langues, Concentration et Théâtre dans Chromium, Firefox et WebKit. Garder les mêmes composants, dimensions et contrôles.
- [ ] Vérifier entrée/sortie répétée, admission échouée puis réessayée, suspension/reprise, fermeture pendant le chargement d'image et idempotence de destruction. Aucune callback ne recrée de ressource après sortie.
- [ ] Conserver les contrôles audio/voix/Live et leur priorité. Ne pas ajouter de refactoring audio en l'absence de défaut reproduit.
- [ ] Vérifier aucune nouvelle requête métier, dépense ou entrée de registre attribuable à la caméra. Si une frontière backend est modifiée en cours de développement, élargir alors les preuves au vrai SQL/Redis jetable.
- [ ] Effectuer les mesures sur au moins un Android et un iPhone réels, incluant leur navigateur et, pour la qualification native, la WebView correspondante. Relever modèle, version, chauffe et mode d'énergie. L'émulation desktop ne valide pas ce point.
- [ ] Garder une comparaison avant/après sur le même appareil et la même version optimisée. Mesurer ensemble le cumul des lots : les gains indépendants ne s'additionnent pas automatiquement.

### Commandes et gates

Depuis la racine :

```powershell
task test:frontend -- src/features/world --reporter=dot
task test:frontend
task test:frontend:coverage
task lint
task test:e2e
task test:e2e:browsers
```

Les tâches E2E actuelles ne transmettent pas `CLI_ARGS` au runner : ne pas présenter `task test:e2e -- <fichier>` comme une sélection effective. Pour un passage ciblé sur un hôte isolé déjà préparé, utiliser la CLI Playwright avec son fichier de configuration explicite ; pour les gates, conserver les tâches complètes. Le runner E2E a son propre typecheck.

Le parcours natif optimisé utilise `task test:e2e:world-production`, avec `E2E_WORLD_NATIVE_URL` explicitement dirigé vers un hôte jetable, jamais une instance réelle. Si sa préparation exige SQL/Redis, utiliser `task world:proof:start`, `task test:backend:world:integration`, puis `task world:proof:stop`, qui ne retire que ses ressources étiquetées. Ne pas lancer de fournisseur payant pour prouver une optimisation de canvas.

Tests backend adjacents, depuis `apps/api` :

```powershell
.venv/Scripts/python.exe -u -m pytest tests/unit/domains/world/test_remarks.py tests/unit/domains/world/test_translation.py tests/unit/domains/world/test_world_quarter_looks.py tests/unit/domains/language_learning/test_catalog.py -q --no-cov
```

- [ ] Installation conforme au lockfile puis build optimisé propre ; pas de dépendance nouvelle à installer.
- [ ] Ratchets : fixer les invariants de chaque lot après preuve, garder le plafond existant du tour artistique, mesurer et verrouiller le scénario de transitions prolongées. Le budget artistique équilibré n'est pas présenté comme un plafond universel de haute qualité ou de mémoire GPU.
- [ ] Couverture : mesurer l'agrégat et les scopes de `apps/web/vitest.config.mts`, relever les seuils seulement avec la marge prescrite ; aucune exclusion ou tolérance pour masquer un échec.
- [ ] Complexité et taille : aucun nouveau hotspot, helpers cohérents, types explicites ; pas de casts doubles pour accéder aux champs privés dans les tests permanents. Utiliser les comportements publics et les fabriques instrumentées.
- [ ] Mettre à jour `docs/technical/WORLD_PROTOTYPE.md` et l'ADR du Monde avec les dépendances, budgets et preuves retenus. Actualiser ce plan, l'analyse et les références affectées. Ne pas modifier des cartes ou registres dont la structure reste identique.
- [ ] Exécuter le contrôle documentaire adapté au snapshot. Une modification non indexée est vérifiée par `task lint:docs:preview` ; aucune opération Git n'est autorisée ici.
- [ ] Archiver commandes exactes, codes de sortie, nombres de tests, avertissements et limites. Avant une éventuelle livraison Git demandée séparément, exécuter aussi `task ci:fast`.

## Conditions de clôture

L'implémentation est qualifiée quand les quatre corrections passent leurs oracles, que leur cumul conserve le rendu et les interactions, que les budgets restent respectés et que les ressources sont libérées. Une mesure favorable isolée ne remplace pas les gates.

La qualification desktop automatisée et la qualification physique mobile sont déclarées séparément. En l'absence de téléphone, le code peut être implémenté et les preuves automatisées terminées, mais la validation mobile physique reste ouverte et nommée.

La première fabrication à froid reste un indicateur de résultat obligatoire. Si elle demeure perceptible, conclure « gaspillages corrigés, limite froide mesurée » ; ne pas déclarer le problème global de fluidité entièrement résolu, ni introduire une stratégie rejetée pour donner cette impression.

## État au terme de l'analyse

Les preuves du 22 novembre qualifient les mécanismes retenus et lèvent les blocages de build, de parcours applicatif et de comparaison sur trois moteurs. Le [rapport](2026-11-21-world-resource-analysis.md) donne les résultats et les limites.

À ce stade, la passe avait modifié les documents et créé des sondes temporaires. La mise en œuvre et ses tests permanents sont consignés dans le journal ci-dessous. La validation physique mobile reste ouverte.

## Journal d'implémentation

| Lot | Revue adversariale et garde |
|---|---|
| 1. Oracles | Navigation avec les vrais gestes du navigateur, absence de nouvelles requêtes API après admission, suivi caméra restauré par la marche. Les tests de sortie suivent le même canvas après son démontage. |
| 2. Qualité | L'identité de densité commande les caches et reste indépendante du DPR de sortie. Le test attend zéro reconstruction pour une densité compatible et une vraie peinture à densité haute. |
| 3. Éclairage | Chaque asset statique déclare sa dépendance. Les phases sans teinte partagent une identité. Le budget artistique s'applique aussi sur une même visite avec renouvellement de l'horloge. |
| 4. Recadrage | Le cache suit l'objet stable et les entrées réelles du peintre. Les poses temporaires reprennent le chemin normal. La matrice stricte vérifie les pixels et le recours effectif au cache. Les lectures et copies refusées laissent une image utilisable. |
| 5. Sols | Le test garde le visible au-delà de 64 surfaces. La réserve bornée est comptée dans les textures, et les reconstructions à chaud tombent à zéro sur le trajet court. La libération est vérifiée après a minima une visite et un saut hors champ. |
| 6. Qualification | Les parcours sont rejoués sur le build optimisé, avec comparaison au témoin gelé, puis ciblage des écarts entre moteurs. Les tests couvrent la visite prolongée, la fermeture, le pan, le zoom et les fenêtres natives. La dictée est vérifiée dans le WebKit Linux de la CI et le test de gestes maîtrise le temps entre clics. Les résultats chiffrés et les limites figurent dans le [rapport de qualification](2026-11-21-world-resource-analysis.md#qualification-locale). |

Les seuils de temps sont instrumentés dans le banc de comparaison. Les tests
permanents verrouillent les comptes de création, le recadrage et les pixels,
le budget en mémoire et la propriété des surfaces. Le retour au jour est
mesuré avec l'économie de mémoire, et demeure plus coûteux lorsque les
anciennes couleurs auraient été disponibles dans le cache initial.
