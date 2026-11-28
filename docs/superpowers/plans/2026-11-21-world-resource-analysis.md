# Monde LIA — analyse des performances et des ressources

Révision : 2026-11-22. Analyse du code local et prototypes isolés ; aucune modification du runtime applicatif.

## Verdict

La passe supplémentaire confirme des défauts de gestion des ressources et permet de remplacer le premier plan conditionnel par des corrections précises, éprouvées sur les sources réelles. Le [plan révisé](2026-11-21-world-resource-plan.md) conserve Canvas2D, les peintres et les interactions actuels.

Les corrections retenues sont :

1. Conserver les textures dont les dépendances n'ont pas changé lors d'un changement de qualité.
2. Libérer les variantes de couleur devenues inutiles lors d'un changement d'éclairage, y compris les variantes diurnes.
3. Réutiliser la géométrie de recadrage déjà mesurée entre éclairages, en conservant la lecture minimale nécessaire au même chemin de rasterisation.
4. Conserver temporairement les chunks de sol qui sortent du viewport dans une réserve bornée, sans évincer le visible.

Ces décisions concernent les mécanismes communs du Monde, sans exception liée au quartier des langues. Le coût de première fabrication demeure réel : les mesures ne permettent pas de promettre l'absence de tout à-coup lors de la découverte instantanée d'une scène entièrement froide. Les trois premiers points ne doivent pas être présentés comme une preuve de fluidité parfaite pendant une première traversée.

Le lien historique avec l'ajout du quartier reste une hypothèse : aucune ancienne version n'a été exécutée dans le même environnement. En revanche, les défauts actuels et les gains des prototypes ci-dessous sont reproduits.

## Méthode et provenance

- Sources : renderer, simulation, entrées, caches, peintres, cycle de vie React, audio et frontières Langues/Monde réels. Le contrôle final retrouve les mêmes empreintes pour les 280 modules du banc initial ; le module de statistiques a ensuite été ajouté au banc.
- Preuves locales : répertoires temporaires `.tmp/world-performance-20261121/` et `.tmp/world-performance-20261122/`. Ils contiennent les programmes, sorties JSON, journaux et captures ; les sondes doivent être portées vers les fixtures existantes avant d'en faire des gates permanents.
- Build optimisé isolé : `NEXT_DIST_DIR=.next-world-performance-20261122-host`, `NEXT_BUILD_CPUS=2`, API publique relative. Installation vérifiée contre le lockfile : les 69 dépendances directes correspondent. Build terminé avec succès, vérification TypeScript incluse.
- Serveur standalone local sur le port 3341, assets copiés dans son dist réel avant son redémarrage. Le serveur de développement partagé n'a pas été modifié.
- Parcours applicatifs avec authentification, API, SSE et autorité WebSocket hermétiques réutilisant les fixtures du dépôt. Aucun fournisseur payant, aucune session réelle d'apprentissage, aucune opération Git.
- Chromium 156.0.8078.4 sur Windows avec le GPU de bureau identifié dans le banc initial ; oracles également exécutés dans les Firefox et WebKit installés. Une taille d'écran mobile, le tactile et le DPR ne reproduisent pas un GPU de téléphone.
- Comparaisons chronométrées séquentielles : six paires alternées, temps de préparation inclus. Les extensions Firefox/WebKit sont des validations fonctionnelles ; leurs temps ne servent pas de comparaison de performance, certaines preuves de pixels ayant été exécutées simultanément.
- Comparaisons de pixels dans un même moteur et un état figé. Les témoins répétés doivent rester identiques. Les tableaux déclarent le nombre de canaux différents, sans tolérance ajoutée pour faire passer un prototype.
- Les octets de textures sont des surfaces logiques conservées. Ce n'est ni le RSS du navigateur, ni une mesure de sa mémoire GPU totale. Les tableaux distinguent les petits tableaux de couverture, les surfaces temporaires et les surfaces possédées après destruction.

Les anciens p95 proches de 30 ms restent les observations du banc du 21 novembre. Ils ne constituent pas le « avant » des nouvelles comparaisons : environnement, chauffe et scénario doivent être identiques. Les parcours chauds du 22 novembre sont sensiblement plus rapides, y compris pour le témoin non modifié.

## Application complète : découverte, revisite et mobile

Les premiers passages Chromium sur le build optimisé donnent :

| Scénario | Observation | Interprétation |
|---|---|---|
| Première entrée dans le quartier, largeur 1280 | Une longue tâche de 295 ms ; 42 lectures de pixels, 195,3 ms cumulées | La fabrication froide bloque effectivement une interaction applicative |
| Première entrée, largeur 390 | Une longue tâche de 242 ms ; 31 lectures, 173,4 ms cumulées | Le problème existe aussi dans le parcours au format mobile |
| Premier pan, bureau | 44 lectures, 125,0 ms cumulées | De nouveaux décors/masques apparaissent |
| Même pan revisité, bureau | 6 lectures, 12,3 ms cumulées | Le cache supprime l'essentiel de ces fabrications |
| Zoom après chauffe | Lectures de sélection ponctuelles d'un pixel ; aucune fabrication massive observée | Ne pas confondre picking borné et lecture de textures entières |
| HUD du passage bureau | Rendu p95 4,2 ms, 103,8 Mio | Mesure de ce passage, pas un engagement universel |
| HUD du passage mobile | Environ 30 images/s | Politique existante : qualité basse par défaut sur petit écran ou pointeur grossier |

Les intervalles rAF de la sonde mesurent les occasions de présentation du navigateur. Ils ne sont pas le nombre de frames effectivement rendues par le Monde : le mode bas dispose déjà d'une cadence à 30 images/s dans `runtime.ts`. Le plan conserve cette cadence et le choix de qualité.

Les parcours pan/zoom ont également été exécutés dans Firefox et WebKit aux largeurs 1280 et 390, sans erreur JavaScript capturée. Le parcours tactile Chromium utilise un DPR de 3, un pincement natif via le protocole du navigateur, une rotation et le contrôle des deux coordonnées de l'avatar. Le passage Chromium complémentaire vérifie le déplacement par clavier et les deux coordonnées pendant le pan/zoom ; l'oracle permanent ajoutera une assertion explicite sur le suivi de caméra.

Les lectures de messagerie à intervalle régulier et la vérification de run actif continuent pendant la visite. Leur présence dans une fenêtre de mesure n'en fait pas un effet de la caméra. Aucune génération liée au pan/zoom n'a été observée ; les invariants doivent distinguer ce polling légitime d'un nouvel appel métier induit par une frame.

## Défaut 1 : invalidations de qualité excessives

`WorldRenderer.setQuality` vide tous les caches statiques, réactifs, d'avatars et d'habitants. Or :

- Avatars et habitants sont fabriqués à une densité fixe, indépendante de la qualité.
- Basse et équilibrée partagent la densité des décors et des ombres.
- La haute qualité change certaines densités ; les maisons conservent leur plafond propre.
- Les animations qui dépendent de la qualité continuent de lire la qualité courante. Garder leur texture compatible ne fige pas leur comportement.

Le prototype conserve avatars/habitants et n'invalide les autres familles que si leur groupe de densité change. Huit transitions successives sont comparées au renderer courant.

| Mesure sur une transition basse ↔ équilibrée | Courant | Prototype |
|---|---:|---:|
| Peintures de décors | 105 | 0 |
| Peintures d'habitants visibles | 25 | 0 |
| Peintures d'avatar | 1 | 0 |
| Canaux de pixels différents | — | 0 |
| Octets conservés après destruction | 0 | 0 |

Même verdict dans Chromium, Firefox et WebKit. Les transitions impliquant la haute qualité refabriquent toujours les décors incompatibles. Les images de personnages survivent ; les pixels finaux restent identiques. Preuves : `cache-proofs*.json`.

## Défaut 2 : les variantes diurnes survivent à leur éclairage

`setAtmosphere` retire les entrées dont la clé contient `:night:`. Les couleurs diurnes n'ont pas ce marqueur. Elles restent donc détenues lorsque le renderer fabrique les variantes nocturnes. Ce n'est pas une croissance sans fin démontrée ; c'est une rétention inutile qui gonfle le plateau mémoire.

Le tour artistique existant réussit à 101,1 Mio le jour et 112,0 Mio la nuit, avec des visites séparées. Il ne détecte pas l'accumulation lors d'une transition au cours de la même visite.

Le nouveau banc parcourt arrivée et quartier, puis deux cycles successifs après-midi → nuit → aube → matin → midi → soir :

| Chromium, même visite | Courant | Invalidation des couleurs dépendantes |
|---|---:|---:|
| Pic de textures conservées | 159,5 Mio | 102,7 Mio |
| Couleurs diurnes retenues pendant la nuit | 292 | 0 |
| Masques conservés | 7 | 7 |
| Canaux différents sur les 12 états comparés | — | 0 |
| Octets après destruction | 0 | 0 |

Les mêmes assertions passent dans Firefox et WebKit, avec les petits écarts de taille propres à chaque rasteriseur. Preuves : `lighting-cache-*.json`.

La correction doit déclarer la dépendance à l'éclairage à la création de l'asset, plutôt que déduire « dépendant » de la présence d'une nuit dans son nom. Les couleurs de props, bandes du plateau et haltère porté sont concernés ; masques, faces de sièges, ombres de sol et effets indépendants ne le sont pas. Les phases sans teinte partagent le même état lumineux et ne doivent pas invalider des images identiques.

Libérer ces couleurs rend nécessaire leur reconstruction au retour du jour. Le lot de réutilisation de géométrie ci-dessous réduit ce coût ; le plan teste le cycle complet, et non uniquement l'aller.

## Défaut 3 : la géométrie est relue alors que seule la couleur change

L'éclairage est appliqué par `shadeSprite` avec `source-atop`. À peinture, densité, saison, masque et enseigne identiques, le prototype conserve les dimensions source, le rectangle de recadrage, les ancrages et les colonnes de couverture. Il ne conserve pas une seconde image complète.

L'essai initial sans lecture de pixels changeait quelques canaux d'une guirlande. Une lecture de **1 × 1 pixel avant la copie** rend le nouvel essai exact : 400 clés de décor actuelles, à densité 1,5 en automne, zéro écart de géométrie, de couverture ou de pixels, dans chacun des trois moteurs. Taille mesurée des dispositions : environ 291 Kio pour ce corpus.

Une extension ajoute **5 268 comparaisons par moteur**, toutes exactes : les 400 clés à leur densité haute réelle, les 138 peintures saisonnières sur les quatre autres saisons aux deux densités, et 21 peintures d'enseigne avec six textes représentatifs français, anglais, espagnol, allemand, italien et chinois. Chaque groupe est comparé de jour vers nuit, aube et soir. Les libellés sont des entrées de peinture synthétiques multilingues, pas une qualification de chaque traduction métier. Preuves : `layout-matrix-*.json`.

Cette lecture est intentionnelle. Le navigateur peut changer de chemin d'accélération selon ses lectures et ses options ; le code Chromium distingue notamment l'option non précisée d'un `willReadFrequently: false` explicite. Ce mécanisme est documenté dans sa [source Canvas2D](https://chromium.googlesource.com/chromium/src/+/c047c4b7330399d7c95460f297c0accc39ea5572/third_party/blink/renderer/modules/canvas/canvas2d/base_rendering_context_2d.cc). Cela explique pourquoi supprimer une lecture n'est pas une transformation visuelle neutre garantie. L'origine exacte de chaque arrondi n'est pas attribuée au pilote sans trace interne.

Six paires alternées sur arrivée, quartier, pan puis passage à la nuit :

| Mesure | Courant | Géométrie réutilisée |
|---|---:|---:|
| Pixels lus sur le scénario | 47 305 990 | 31 814 848 |
| Nombre de lectures | 434 | 434 |
| Rendu de transition nocturne, étendue | 203,5–289,4 ms | 147,6–167,4 ms |
| Médiane de cette transition | 236,8 ms | 156,7 ms |
| Tableaux et métadonnées supplémentaires | 0 | Environ 254 Kio |
| p95 de rendu pendant le pan | 5,1–6,0 ms | 5,2–5,7 ms |

Il y a un gain net sur la transition d'éclairage ; **aucun gain démontré sur le pan chaud**. La première rencontre d'une géométrie nécessite toujours la mesure complète. Les lectures ne disparaissent pas : la quantité transférée et le scan des pixels diminuent. Preuves : `coverage-reuse*.json`, `layout-benchmark.json`.

Le cache final sera local au renderer, borné en octets, limité aux images dont la peinture reste identique. La clé inclut toutes les dépendances du peintre, y compris densité et texte d'enseigne. Saison, palette et enseignes invalident les entrées concernées. Une disposition absente, incompatible ou une lecture refusée conserve le chemin actuel ; aucune approximation de masque.

## Défaut 4 : reconstruction des sols aux frontières du viewport

Le cache actuel libère immédiatement chaque chunk qui sort du viewport. Sur un petit aller-retour, ces mêmes chunks sont reconstruits. La protection du visible existe déjà et doit être conservée.

Quatre allers-retours, caméra à zoom large, même trajectoire et mêmes peintres :

| Réserve maximale | Reconstructions | Maximum réellement réservé |
|---|---:|---:|
| Aucune | 48 | 0 |
| 1 Mio | 40 | 0,51 Mio |
| 2 Mio | 28 | 1,54 Mio |
| 4 Mio | 12 | 3,58 Mio |
| 8 Mio | 0 | 5,12 Mio |

Le pic total du scénario n'augmente pas : ces chunks faisaient déjà partie du viewport initial. Ce constat ne signifie pas que la réserve sera gratuite sur tous les trajets. Le plan retient **8 Mio maximum de réserve hors champ**, évictable immédiatement ; le visible reste protégé et la comptabilité inclut les deux ensembles sans doublon. Preuve : `secondary-costs.json`.

La première preuve avec une réserve de 4 Mio reproduit les mêmes nombres dans les trois moteurs. Une preuve supplémentaire de la réserve de 8 Mio compare 30 états composés par moteur : trois qualités, franchissements de frontière, retour, saut éloigné, bord de monde, zoom large/rapproché et formats portrait/paysage. Zéro canal différent dans chacun des trois moteurs ; maximum réservé de 8 049 600 octets, inférieur au budget ; aucune double propriété et destruction à zéro. Preuves : `floor-parity-*.json`. Ces cas devront être portés vers les tests permanents.

## Ressources secondaires et stratégies non retenues

| Poste / essai | Constat | Décision |
|---|---|---|
| Statistiques et compteur de textures | 10 000 lectures sur les collections réelles : 177,4 ms, soit environ 0,018 ms par lecture | Pas de nouvel abonnement ou commutateur pour ce coût minime à cadence bornée |
| Mini-carte / React | Les snapshots sont bornés ; les parcours applicatifs passent, pas de coût dominant attribué à cette surface | Pas de refactoring supposé rentable ; conserver les contrôles fonctionnels |
| Simulation des habitants | Faible coût dans le profil initial ; pas de génération par frame | Aucun changement de simulation ou de population |
| Cache statique global | La rétention de couleurs explique un dépassement reproduit | Corriger ses dépendances ; ne pas ajouter un LRU arbitraire qui évincerait ce qui est visible |
| Surfaces forcées en mémoire CPU | Plusieurs millions de canaux différents ; géométrie modifiée sur 144 cas dans le corpus | Refus |
| Dessin sans recadrage immédiat | 494 463 canaux différents sur 399 des 400 décors, à trois zooms | Refus ; la conservation mathématique de l'ancrage ne suffit pas |
| Préparation synchrone avant le dessin | Pixels exacts, mais pas de gain total stable à froid et distributions de pan largement superposées | Pas de nouvelle passe de préparation |
| Atlas de fabrication groupée | Pas de bénéfice net, surface transitoire supplémentaire et pixels différents | Refus |
| Fabrication en worker | Oracle initial non exact ; nouveaux transferts, propriétaires, polices et repli à qualifier | Retirée du plan retenu |
| Réduction de qualité, de contenu ou de cadence | Contredirait le contrat de conservation | Exclue |

Les oracles de politique de canvas et de recadrage possèdent un témoin/témoin exact. Les essais rejetés restent dans les preuves, sans seuil assoupli pour les accepter.

## Propriété, fermeture et frontières indirectes

Le test applicatif `lifecycle.spec.ts` effectue un pincement tactile, une rotation, une disparition/reprise **simulée**, puis trois entrées/sorties sur le même document. Il observe les canvases par références faibles et déclenche le GC de test :

- Aucun nouveau dessin du Monde pendant la suspension simulée ; reprise observée.
- Avatar inchangé pendant le pincement ; zoom réellement changé ; aucun débordement horizontal à la rotation.
- Après chaque sortie : aucun dessin supplémentaire, zéro surface canvas observée encore allouée à plus de 1 × 1 pixel.
- Les prototypes appellent aussi la destruction du vrai renderer et retrouvent zéro octet dans son compteur.

Cela prouve la fermeture des surfaces suivies, pas la disparition de tous les caches internes du processus GPU. L'audio conserve ses propriétaires existants, ses plafonds et ses règles de priorité avec voix/Live ; aucun correctif audio n'est justifié par une fuite reproduite dans cette passe.

Le plan ne change ni endpoint, ni schéma SQL, ni protocole WebSocket, ni prompt. Les lectures du catalogue Langues restent distinctes des remarques LLM, et les remarques conservent admission, annulation, plafonds de dépense et registres. Les essais backend couvrent ces frontières sans modèle réel. Un geste de caméra ne doit créer ni dépense ni entrée de registre ; la marche conserve ses publications de position légitimes.

Les cartes mobiles et les six langues restent dans la matrice. Aucun appareil Android n'était connecté lors de `adb devices -l`. Ni téléphone physique, ni Android WebView, ni iOS WKWebView n'est déclaré qualifié par l'émulation desktop.

## Validations du 22 novembre

| Vérification | Résultat |
|---|---|
| Installation frontend contre lockfile | Succès, 69 dépendances directes conformes |
| Build optimisé isolé | Sortie 0, compilation et TypeScript réussis |
| Frontend Monde, via Task | 189 fichiers, 1 143 tests réussis ; sortie 0 ; 98,03 s |
| Backend remarques/traduction/apparences/catalogue | 58 tests réussis ; sortie 0 ; 3,40 s |
| Tour artistique et oracles existants Chromium | 8 tests réussis ; sortie 0 ; 42,8 s |
| Parcours applicatifs bureau/mobile Chromium | Deux premiers passages réussis ; deux passages complémentaires marche et coordonnées x/y réussis, sortie 0, 51,7 s |
| Mêmes parcours Firefox/WebKit | 4 tests réussis ; sortie 0 ; environ 1,7 min |
| Tactile, rotation, pause/reprise, trois fermetures | 1 test réussi ; sortie 0 ; 8,0 s |
| Qualité : huit transitions, trois moteurs | Pixels identiques, créations compatibles évitées, destruction à zéro |
| Éclairage : douze états, trois moteurs | Pixels identiques, masques conservés, couleurs périmées libérées |
| Réutilisation de disposition : 400 décors, trois moteurs | Aucun écart de pixel, géométrie ou couverture |
| Extension densités/saisons/enseignes | 5 268 comparaisons supplémentaires par moteur, zéro écart ; trois sorties 0 |
| Réserve de sol 8 Mio, scènes composées | 30 états par moteur, trois qualités, zéro écart et budgets respectés ; trois sorties 0 |
| Documentation : `task lint:docs:preview` | Sortie 0 ; aucun lien/chemin vivant périmé ni dérive de faits ; cartes et langue conformes |

Le test de garde de compte émet le diagnostic d'erreur API qu'il simule. Le runner Playwright avertit du conflit entre `NO_COLOR` et `FORCE_COLOR`. Aucun avertissement de ressource non fermée n'est déclaré ignoré.

Échecs de préparation résolus : un build confiné est resté en attente et a été interrompu ; les fichiers statiques du standalone devaient être copiés avant le démarrage du serveur ; le test de sortie mobile devait ouvrir les commandes repliées. Ces échecs ne sont ni cachés ni comptés comme des régressions produit.

Le contrôle documentaire signale aussi les dettes non bloquantes hors de ces documents : sept liens historiques, 409 chemins historiques et 24 chemins de roadmap périmés. Elles ne sont pas assimilées à une documentation entièrement sans dette. Les gates globaux de code et de couverture devront être exécutés sur l'implémentation, pas remplacés par cette qualification de prototypes.

### Reproduction des preuves locales

Les commandes ont été exécutées depuis la racine, sauf pytest depuis `apps/api`. Les programmes de mesure résident dans le répertoire temporaire indiqué et utilisent les sources du dépôt. Les variables de fournisseur n'ont pas été nécessaires.

```powershell
task test:frontend -- src/features/world --reporter=dot
task lint:docs:preview

# Depuis apps/api
.venv/Scripts/python.exe -u -m pytest tests/unit/domains/world/test_remarks.py tests/unit/domains/world/test_translation.py tests/unit/domains/world/test_world_quarter_looks.py tests/unit/domains/language_learning/test_catalog.py -q --no-cov

# Depuis la racine, serveur standalone isolé préalablement construit sur :3341
$env:PLAYWRIGHT_BROWSERS_PATH='C:/Users/jgouv/AppData/Local/ms-playwright'
node apps/web/e2e/node_modules/@playwright/test/cli.js test --config=.tmp/world-performance-20261122/art.config.ts smoke/world-art.spec.ts --grep 'world artwork:' --workers=1 --reporter=line
node apps/web/e2e/node_modules/@playwright/test/cli.js test --config=.tmp/world-performance-20261122/app.config.ts --project=chromium --workers=1 --reporter=line
node apps/web/e2e/node_modules/@playwright/test/cli.js test --config=.tmp/world-performance-20261122/lifecycle.config.ts --workers=1 --reporter=line

# Chaque oracle existe pour chromium, firefox et webkit ; les temps sont comparés séparément
$env:PROBE_BROWSER='chromium'
node .tmp/world-performance-20261122/cache-proofs.cjs
node .tmp/world-performance-20261122/lighting-cache.cjs
node .tmp/world-performance-20261122/coverage-reuse.cjs
node .tmp/world-performance-20261122/layout-matrix.cjs
node .tmp/world-performance-20261122/floor-parity.cjs
node .tmp/world-performance-20261122/layout-benchmark.cjs
node .tmp/world-performance-20261122/secondary-costs.cjs
```

Les noms `cache-proofs` et `coverage-reuse` désignent des sondes de ressources et de géométrie, pas une mesure de couverture de tests. Le manifeste d'empreintes final confirme encore l'identité des 280 modules initiaux.

## Validation formelle

- **Générique et viable : oui pour le plan retenu.** Les changements portent sur les dépendances, les géométries et les ensembles de ressources du renderer commun. Aucun worker, service ou registre supplémentaire n'est requis.
- **Hypothèses confrontées au réel : oui pour les corrections retenues.** Le code, les comptes de créations, les pixels, les transitions et les trois moteurs apportent des preuves concordantes. Le lien causal avec une ancienne version n'est pas revendiqué.
- **Coûts, registres, back et mobile cadrés : oui.** Aucun nouveau chemin de dépense ou de persistance ; les responsabilités existantes sont conservées. La qualification physique reste une vérification de livraison clairement identifiée.
- **Plan et tests immédiatement exécutables : oui.** Chaque lot précise ses fichiers, ses invariants, les cas d'échec et le ratchet à verrouiller. L'architecture n'attend plus une décision de faisabilité sur un worker.
- **Optimum universel ou certitude absolue : non.** Les moteurs, pilotes et appareils varient ; une analyse ne prouve pas une implémentation encore non écrite. Les gains annoncés sont ceux des prototypes mesurés. La première fabrication froide reste explicitement dans le critère de qualification final.

Cette analyse a précédé la mise en œuvre. Les résultats du code intégré et de
ses tests permanents figurent ci-dessous.

## Vérifications sur l'implémentation

Les résultats antérieurs décrivent les prototypes. Les résultats ci-dessous comparent
le renderer intégré aux sources gelées avant la première modification. Les 280 modules
du banc initial correspondaient au point de départ.

| Épreuve | Résultat du renderer intégré |
|---|---|
| Qualité, 9 états à DPR 3 par moteur | Aucun pixel différent. Le test de transition compatible passe de 145 peintures à zéro dans sa scène. |
| Éclairage, deux cycles et 24 états par moteur | Aucun pixel différent. Le pic Chromium passe de 159,5 à 105,0 Mio sur le trajet de ce lot. |
| Recadrage, corpus étendu | 6 468 réutilisations effectives par moteur. Pixels, cadres et colonnes de couverture sont identiques. |
| Sols, trois qualités et 30 états par moteur | Aucun pixel différent. Le test d'aller-retour passe de 36 constructions à zéro après chauffe. |

Le corpus et les scènes ont été vérifiés avec Chromium, Firefox et WebKit. Le test
applicatif de deux cycles d'éclairage passe sur les trois moteurs. Avec le même
scénario et la même horloge de test, le build témoin atteint 144,4 Mio dès la
première nuit et dépasse le plafond artistique de 128 Mio. Les tests suivent les
surfaces jusqu'à leur libération et protègent le visible indépendamment du budget
hors champ.

Six paires alternées dans Chromium, sans autre banc de mesure lancé en parallèle,
sur les mêmes caméras, peintures et graine :

| Mesure de rendu, médiane | Renderer initial | Quatre corrections |
|---|---:|---:|
| Première entrée du quartier, à froid | 811,7 ms | 711,1 ms |
| Pan, p95 du travail du renderer | 11,35 ms | 10,80 ms |
| Pan, p95 des intervalles rAF | 16,8 ms | 16,8 ms |
| Passage à la nuit | 745,5 ms | 584,8 ms |
| Retour au jour déjà visité | 13,5 ms | 475,1 ms |
| Textures conservées au passage à la nuit | 140,3 Mio | 85,6 Mio |
| Pixels lus au passage à la nuit | 16 073 454 | 1 174 649 |

L'étendue de la première entrée et celle du pan se recouvrent. Ces essais ne
démontrent pas de gain stable sur ces deux mesures. Le retour au jour chaud est
un coût réel de la suppression du stock diurne. À politique de libération
équivalente, le recadrage réduit ce passage de 603,8 à 457,8 ms et le passage
nocturne de 641,1 à 536,2 ms. Les deux comparaisons utilisent des séries de
mesures distinctes. Les mesures ci-dessus portent sur le banc navigateur isolé.
Les autres charges du poste n'étaient pas isolées matériellement. Les compteurs
de création, de lectures et d'octets sont les preuves déterministes.

Les journaux, témoins et résultats de cette passe sont dans
`.tmp/world-resources-implementation/`. `paired-baseline.json` donne la
comparaison complète et `paired-lighting-only.json` isole la contribution du
recadrage. Les temps du banc ne deviennent pas des seuils de CI.

La revue de l'intégration a suivi les références de peinture, les changements de
palette, de saison et d'enseigne, la copie refusée, la propriété des sols et la
fermeture. Les dispositions appartiennent au renderer de la visite. Le code
d'optimisation n'introduit ni accès réseau, ni traitement asynchrone, ni écriture
métier. Le test de navigation surveille les requêtes après l'admission et les
registres, quotas et prompts restent sur leurs chemins existants. Les oracles
permanents protègent le nombre de reconstructions, la taille de la réserve, la
libération des surfaces et l'égalité des pixels. Deux seuils de couverture
ciblent le recadrage et le cache de dispositions.

### Qualification locale

| Vérification | Résultat |
|---|---|
| Build optimisé et smoke avec cinq comptes de preuve | Build et typecheck terminés, 1/1 parcours avec WebSocket réel et format mobile émulé. |
| `task test:frontend -- --reporter=dot` | Code 0, 23 752 tests dans 1 737 fichiers avant l'ajout du cas d'invalidation sélective. |
| `task test:frontend:coverage -- --reporter=dot` | Code 0, 23 753 tests dans 1 737 fichiers sur le snapshot final. Les planchers agrégés et ciblés passent. |
| `task lint:frontend` | Code 0, dépendances épinglées, ESLint, ratchets, catalogue et TypeScript non incrémental. |
| Contrôles statiques restants hors documentation | Code 0 pour chaque tâche, dont Ruff, Black et MyPy strict. Black a terminé avec un seul worker après un blocage du mode parallèle sur ce poste. |
| Backend adjacent | 58/58 tests sur les remarques, la traduction, les apparences du quartier et le catalogue Langues. |
| `scripts/world-proof.py test --instance-id resources-final` | Code 0, 120/120 tests Monde sur PostgreSQL et Redis jetables. Les scénarios d'annulation exercent les avertissements de fermeture déjà prévus. |
| Playwright — transport | Code 0, 18/18 tests du garde hermétique. |
| Playwright — Monde et surfaces liées, build optimisé | Première matrice : 323 réussites, 14 cas ignorés par la suite, 5 échecs WebKit sous Windows. Trois sont repassés sur ce build : visite artistique nocturne, contrôles à 320 × 568 et budget sur deux cycles. |
| Playwright — Concentration et Théâtre depuis le Monde | 18/18 parcours sur les trois moteurs, avec états vide, actif et en pause. |
| Playwright — clavier et dictée | 1/1 dans le WebKit Linux épinglé en CI, avec un affichage Xvfb et ses API audio. |
| Playwright — gestes, horloge maîtrisée | 6/6 sur les trois moteurs avec le code intégré, 2/2 sous WebKit sur le témoin. Le test garde les vrais clics, le retour de focus, les annonces et le comptage des commandes. |

Les deux autres échecs ont été reproduits sur le build témoin. La dictée est
absente dans WebKit sous Windows lorsque `mediaDevices` et `AudioContext` ne
sont pas disponibles. Dans le test des gestes, un second clic arrivé après le
cooldown de deux secondes était parfois interprété par le test comme un clic
pendant le cooldown. Les horodatages du navigateur donnent 2,122 s entre ces
clics sur le build intégré et 2,090 s sur le témoin lors des échecs instrumentés.
Le test pilote l'intervalle côté navigateur et déclenche le travail de focus du
menu. Le rejeu du clavier sous Linux a utilisé le test existant.

La couverture globale mesurée est de 88,65 % des instructions, 83,01 % des
branches, 86,22 % des fonctions et 90,08 % des lignes. Les planchers globaux
respectent déjà la marge prescrite. Le cache de dispositions atteint 100 % sur
les quatre axes. Le recadrage atteint 98,85 % des instructions, 98,18 % des
branches et 100 % des fonctions et lignes. Les deux nouveaux seuils ciblés
sont vérifiés par la suite complète.

`task lint` s'arrête sur un lien déjà présent dans
`docs/technical/LLM_PROVIDER_CONSTRAINTS.md` vers `anthropic_schema.py`.
La cible est visible dans le répertoire de travail. `task lint:docs:preview`
vérifie cet état et passe sans modifier l'index.

Aucun Android ni iPhone physique n'a été détecté sur le poste. Le build, les
gestes tactiles et les changements de taille ont été vérifiés sous émulation.

## Correction du retour au jour

La qualification ci-dessus avait établi le coût d'une reconstruction synchrone
des peintures libérées. Le profil Chromium attribue 143 ms aux lectures Canvas
sur un retour mesuré à 196 ms. Les 98 lectures de 1 × 1 pixel dans le cas initial
sont encore des synchronisations de rasterisation, malgré leur faible volume.
Le test du renderer échoue sur ces 98 lectures avec les sources témoins.

La correction réutilise le recadrage et la couverture alpha déjà mesurés pour
peindre le jour, même si le décor avait été découvert sous une teinte. La même
identité de peinture et les mêmes dimensions restent requises. Le cas des
décors découverts en se déplaçant la nuit a d'abord échoué avec une restriction
aux décors déjà vus de jour. L'extension à tous les cadres compatibles garde
la vérification native pour la guirlande, dont le rasteriseur accéléré de
Chromium change certains canaux quand la lecture est supprimée. Les copies
recadrées directement à la peinture et les filtres de teinte à l'affichage ont
présenté des différences de pixels. La copie compacte expérimentale demandait
environ 16,6 Mio de données supplémentaires sur le trajet. Le correctif ne
conserve aucune couleur de l'ancien éclairage et les budgets existants
s'appliquent aussi aux dispositions.

Six paires alternées de Chromium reprennent le banc du retour immédiat utilisé
pour les 475,1 ms. Dans cette nouvelle série, la médiane passe de 145,5 à 33,0 ms,
avec 98 → 0 lectures et 85,64 Mio de textures conservées la nuit sur chaque
variante. Le niveau de départ diffère entre les séries. La comparaison du gain
utilise les deux variantes rejouées sur le même poste dans cette nouvelle série.

Une seconde série présente le Canvas dans le document et laisse la personne se
déplacer dans le décor nocturne avant le retour. Chaque mesure est une médiane de
six paires. L'intervalle rAF mesure le temps entre les deux occasions de rendu qui
encadrent le changement de lumière.

| Retour sur le Canvas affiché | Témoin immédiat | Corrigé |
|---|---|---|
| Bureau, travail synchrone | 187,0 ms | 38,7 ms |
| Bureau, intervalle rAF | 183,4 ms | 33,3 ms |
| Téléphone émulé, travail synchrone | 59,8 ms | 14,0 ms |
| Téléphone émulé, intervalle rAF | 49,9 ms | 16,7 ms |

Les textures nocturnes sont identiques entre les deux variantes à l'octet près
sur chaque trajet de cette série. Le p95 des intervalles pendant le pan nocturne
est de 16,8 ms sur les deux formats et avec les deux variantes. Le moteur plus
ancien qui conservait le jour avait un intervalle de retour de 16,7 ms sur le
bureau et retenait 139,83 Mio de textures la nuit dans cette série. La version
corrigée conserve encore un coût ponctuel de peinture sur bureau. Les données
des bancs et les empreintes des sources figurent dans `.tmp/world-daylight-fix/`.

Les 27 scènes composées par moteur sont identiques au pixel près dans Chromium,
Firefox et WebKit. Elles couvrent les retours depuis différents éclairages,
trois qualités, le portrait, le paysage et les sauts de caméra. Un corpus
séparé mesure d'abord le décor sous teinte puis le redessine de jour. Les 2 156
réutilisations par moteur conservent les pixels, les ancrages et les colonnes
de couverture, avec variantes saisonnières et enseignes multilingues. Les
empreintes des deux bancs ne diffèrent que sur les trois modules de production
modifiés pour cette correction.

Le build optimisé a passé le parcours avec cinq clients et de vrais WebSockets.
La matrice ciblée donne 27 réussites et deux cas ignorés par la suite. Un clic
du test de marche a ouvert le dialogue de LIA avant le zoom sous WebKit. Le
scénario est passé deux fois lorsqu'il a été rejoué seul. L'oracle permanent
compare 2 516 peintures par moteur, dont 944 passages au jour, avec une égalité
des pixels, des ancrages et de la couverture. Les deux cycles du test du
budget restent sous le plafond sur les trois moteurs, avec un maximum de
107,2 Mio sur les visites de cette série.

`task test:frontend:coverage -- --reporter=dot` passe avec 23 758 tests dans
1 737 fichiers et 90,08 % de couverture des lignes. Les seuils globaux et
ciblés sont satisfaits. `task lint` passe, y compris le typage à froid et les
ratchets front. Le gain est verrouillé par le test qui exige zéro lecture
synchrone quand une géométrie mesurée est réutilisable au retour au jour.
