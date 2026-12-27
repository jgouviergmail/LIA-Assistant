# Compagnon — lot 2 des yeux : le moteur moins cher (plan d'exécution, 22/12/2026)

> **Pour qui exécute :** suivre les tâches dans l'ordre, une preuve par tâche (test d'hôte rouge
> puis vert, mutants, mesure sur l'appareil). Les cases `- [ ]` suivent l'avancement. Pas de commit :
> le propriétaire tient git.

**But :** diviser par trois ce que coûte le visage quand rien de rapide ne s'y passe, sans changer
ce qu'on voit, sur les deux cartes.

**Architecture :** trois corrections exactes dans `eyes_core` (une recherche remplacée par sa
formule, des coefficients recalculés seulement quand le pas de temps change), puis une cadence
calme dans `display_out` : quand le moteur dit que rien de rapide n'est en cours, la tâche de
dessin ne se réveille que pour l'événement suivant ou un pas calme, et se réveille aussitôt sur un
geste, une commande ou un son.

**Outils :** C portable (`eyes_core`, tests d'hôte en conteneur, `-Werror`), ESP-IDF 5.5 pour le
port. `pwsh devices/companion/tools/host-test.ps1 <tests>` ; `pwsh devices/companion/tools/idf.ps1 build`.

**Dossier :** [les yeux « Tex Avery » sous budget](./2026-12-22-companion-yeux-tex-avery-plan.md)
(§ 6.A, et le profil du lot 1 dans son Journal).

## Contraintes

- Les films de `tests/host/test_budget.c` et les tests existants restent verts ; un plafond de
  budget ne monte jamais.
- Le rectangle de la 1.8 : mêmes images qu'avant, au pixel, tant que la cadence calme n'agit pas.
- Aucun état hors de l'`eyes_t` de l'appelant dans le moteur (les repères de mesure exceptés,
  compilés seulement à `EYES_PROFILE_SECTIONS` 1).
- Une réaction ne commence jamais plus tard qu'aujourd'hui : un geste réveille la tâche de dessin.
- Jamais d'image fixe sur la dalle : le chien de garde de la tâche de dessin reste nourri, la
  dérive continue.

## Ce que la revue doit chercher

1. Un pas de temps très long ou nul après un réveil (0, 1 s, une horloge qui saute) : le moteur
   joue au plus une seconde, comme aujourd'hui (`MAX_STEP_US`).
2. Un geste pendant un pas calme : la réaction part à l'image suivante, pas à la fin du pas.
3. Un clignement, une saccade ou une fin de pas de scène dus pendant un pas calme : le pas s'arrête
   à cet instant.
4. Les réglages changés en marche par le simulateur (`eyes_tunables`) : les coefficients gardés
   suivent.
5. L'écran rond incliné, sur un côté, à l'envers : les places de chute par la formule égalent
   celles de la recherche à un centième de pixel.

---

### Tâche 1 : les places de chute du disque, par leur formule — FAITE (journal, 22/12)

Faite autrement que prévu sur un point : la recherche n'est pas gardée à côté de la formule (ce
serait du code mort dans le moteur) ; le test tient la formule à sa définition, la place touche
l'arc (`the_rooms_of_a_fall_end_on_the_arc`), vert avec la recherche avant de l'être avec elle.

**Fichiers :** `components/eyes_core/src/stage.c` ; test `tests/host/test_round_screen.c`.

Mesuré : sur l'écran rond, `eyes_stage_round_rooms` fait trois recherches par dichotomie à chaque
image (une centaine de racines carrées) alors que la paire au repos est un cas fermé.

- [ ] Test rouge `the_rooms_of_a_fall_are_the_search_s` : pour des écarts de 100 à 180 px et des
  planchers de 0 à 30 px, la formule égale `room_along` à 0,02 px près dans les trois directions.
  Il faut exposer la recherche au test : `eyes_stage_round_rooms_searched` (la version actuelle,
  gardée sous ce nom, `static` retiré) et la nouvelle sous le nom public.
- [ ] Formule : avec `c` le rayon du coin, `R' = R − plancher − c`, `X0 = écart/2 + hw − c`,
  `Y0 = |cy − disque.y| + hh − c` : `room_x = √(R'² − Y0²) − X0` ; avec
  `Ymax = √(R'² − X0²) − (hh − c)` : `room_up = Ymax + (cy − disque.y)`,
  `room_down = Ymax − (cy − disque.y)` ; chaque place bornée à 0 par le bas, et 0 partout si la
  paire au repos n'est pas dans le disque.
- [ ] Vert ; `test_round_screen` et `test_director` entiers verts.

### Tâche 2 : les coefficients, seulement quand le pas de temps change — FAITE (journal, 22/12)

Noms retenus : `eyes_kept_steps_t`, `eyes_steps_worked_out`, test
`the_same_step_is_worked_out_once` dans `tests/host/test_director.c` ; `cadence_step_us` prend
la cadence (ce qu'un pas entier a pris ou laissé est dû à l'image suivante).

**Fichiers :** `components/eyes_core/include/eyes/eyes.h` (état privé), `src/eyes.c`,
`src/mood.c` ; `components/display_out/port/display_out.c` ; tests `tests/host/test_eyes.c` (ou le
fichier qui tient déjà les ressorts du visage).

Mesuré : 24 appels à la bibliothèque mathématique par image pour six jeux de ressorts dont le pas
ne change pas, cinq exponentielles pour l'humeur, une pour l'œil qui traîne.

- [ ] Test rouge `the_same_step_works_its_coefficients_out_once` : deux visages nourris des mêmes
  entrées, l'un pas à pas, l'autre après un changement de réglage en marche puis son retour :
  mêmes poses bit pour bit ; et un compteur de calculs (`eyes_gains_worked_out`, pour les tests et
  les journaux) qui n'avance pas tant que le pas et les réglages ne changent pas.
- [ ] `eyes_t` garde : le pas (`kept_dt_us`), les six jeux de ressorts dont il vient (copie des
  `eyes_spring_params_t`), les six gains, la part de l'œil qui traîne, les cinq facteurs de
  l'humeur. Recalcul quand le pas ou un réglage diffère.
- [ ] Le port donne au moteur un pas arrondi à la période d'image quand il en est à moins de
  1 ms (`frame_plan` ou `cadence` : fonction pure `cadence_step_us(elapsed_us, period_us)`, test
  dans `tests/host/test_cadence.c`) : en régime, le pas est constant.
- [ ] Vert ; `test_budget` vert sans toucher à un plafond.

### Tâche 3 : la cadence calme — REPORTÉE (journal, 22/12 à 2 h : 2 points au repos, rien en conversation)

**Fichiers :** `components/eyes_core/include/eyes/eyes.h`, `src/eyes.c`, `src/director.c` ;
`components/display_out/src/cadence.c` et son en-tête ; `port/display_out.c` ; tests
`tests/host/test_quiet.c` (neuf), `test_budget.c`, `test_cadence.c`.

- [ ] `uint32_t eyes_quiet_for_us(const eyes_t *eyes)` : 0 tant que quelque chose de rapide est en
  cours (un ressort loin de son but ou en mouvement, un clignement, un mouvement de scène, une
  réaction, un doigt, un son au-dessus du silence, une chute, un regard joué) ; sinon le temps
  jusqu'au prochain événement daté (clignement, saccade, micro-saccade, fin du pas de scène, scène
  de repos suivante, respiration suivante), borné par `EYES_QUIET_STEP_MAX_MS` (50 dans
  `config/constants.h`).
- [ ] Tests rouges, puis verts : un visage au repos annonce un calme borné par son prochain
  clignement ; un geste, une commande d'état, un son, une inclinaison le ramènent à 0 ; joué à pas
  calmes, un film de repos montre à chaque envoi une pose à moins de
  `DISPLAY_PRESENT_THRESHOLD_PX` de celle du film joué image par image (le témoin de
  `test_budget.c`).
- [ ] `cadence` : la période devient `max(période de charge, calme)` ; fonction pure, testée.
- [ ] Port : la tâche de dessin attend par `ulTaskNotifyTake` ; `display_out_post_event`,
  `display_out_set_state`, `display_out_play_scene`, un doigt posé ou levé, une notice, une carte,
  un fondu en cours la réveillent ; un calque qui s'anime ou une luminosité en route interdisent
  le calme.
- [ ] Plafonds de `test_budget.c` abaissés à un dixième au-dessus du nouveau coût.
- [ ] Mesure sur la 1.75C (repos éveillé, endormi), journal au plan ; puis sur la 1.8.

### Tâche 4 : une fenêtre par rectangle — À FAIRE, avec le propriétaire devant la dalle

**Fichiers :** `components/display_out/port/display_out.c` ; lecture préalable de
`managed_components/espressif__esp_lcd_co5300`.

- [ ] Mesurer d'abord ce que coûte une bande (commandes de fenêtre contre données) avec les repères
  du lot 1 ; n'écrire que si la part des commandes dépasse le tiers.
- [ ] Bandes suivantes d'un même rectangle envoyées en « suite d'écriture » (0x3C), sans redire la
  fenêtre ; même image à l'écran (jugée sur la dalle, les deux cartes), `handed` au journal.

### Tâche 5 : six gags jetables au simulateur — FAITE, au jugement du propriétaire (journal, 22/12)

Hors du moteur livré : une branche de scènes d'essai dans le simulateur, pour régler le ton avec le
propriétaire avant le lot 3 (la grande prise, le loup aux retrouvailles, les étoiles après un choc,
le fantôme, l'agonie de la batterie, l'ennui qui fond).

## Journal

- 22/12, 1 h 35 : plan écrit après le profil du lot 1.
- 22/12, 1 h 35 – 2 h : **tâches 1 et 2 FAITES, mesurées sur la 1.75C.**
  - Tâche 1 : `eyes_stage_round_rooms` par sa formule (deux racines carrées au lieu d'une
    centaine) ; test `the_rooms_of_a_fall_end_on_the_arc` (la place touche l'arc à 0,02 px près,
    dans les trois directions, pour 66 couples écart/plancher ; une paire hors du disque n'a
    aucune place), vert avec la recherche puis avec la formule : mêmes places.
  - Tâche 2 : `eyes_kept_steps_t` dans l'`eyes_t` (gains des six ressorts, part de l'œil qui
    traîne, parts de l'humeur), recalculé quand le pas ou un réglage change ;
    `eyes_steps_worked_out` pour les tests ; `cadence_step_us` donne au moteur un pas entier
    quand l'image vient à moins de `DISPLAY_CADENCE_STEP_SLACK_US` de son heure. Test
    `the_same_step_is_worked_out_once` : le compteur n'avance pas sur vingt secondes de scènes, il
    suit un pas différent et chaque réglage changé en marche, et un visage qui oublie ses pas à
    chaque image joue le même film, au bit près, sur 1 800 images à pas variables (poses et
    humeur). Test `a_frame_on_its_time_gives_the_face_a_whole_step`.
  - Tests d'hôte du moteur verts (`test_director` 6 410 vérifications, `test_round_screen` 737,
    `test_budget`, `test_mood`, `test_acting`, `test_react`, `test_longrun`, `test_present`,
    `test_spring`, `test_cadence` 176) ; aucun plafond touché.
  - **Mesuré** (mêmes repères, 115 s, journal archivé `eyes-profile-run2-after-t1-t2.txt`) :

    | Étape, µs par image | Avant, éveillé | Après | Avant, endormi | Après |
    |---|---|---|---|---|
    | `drive` | 281 | **122** | 268 | **113** |
    | `gains` | 49 | 13 | 45 | 9 |
    | `mood` | 48 | 38 | 45 | 37 |
    | Le calcul du visage (`update`) | 752 | **570** | 670 | **509** |
    | Avec commandes, calques et ce qui attend | 1 087 | **899** | 940 | **794** |

    Moyennes de 5 relevés éveillés et de 28 puis 6 relevés endormis (`profile_means.py`). Le reste
    n'a pas bougé (pose 170-190, ce qui attend 110-155, calques 100-110, metteur en scène 55-105,
    commandes 64, repos 54) : c'est la cadence calme qui le divisera. Lu au passage : les caches du
    processeur sont déjà au plus grand (64 Ko de données, 32 Ko d'instructions), rien à y prendre.
  - Recensement du cœur 1 sur la première minute (éveillé, puis endormi vers la 58ᵉ seconde : il
    fait nuit) : le dessin 20,7 % avant, 21,8 % après. Ces deux minutes ne jouent pas le même
    film (2 952 contours avant, 3 455 après) : le recensement ne départage rien ici, seul le
    profil par étape le fait. À refaire de jour, sur une fenêtre entièrement éveillée.
  - Mutants : 13 sur 13 tués (`mutate_engine.py` : 4 sur la formule, 6 sur les pas gardés, 3 sur
    le pas entier) ; refaits après la relecture à froid, plus bas.
  - Appareil remis sur `8db0575b` après chaque mesure.
- 22/12, 2 h – 2 h 15 : **où va le temps, relu dans les deux journaux : le calcul n'est plus le
  poste principal.** Par image, au repos éveillé (1.75C, après les tâches 1 et 2) : 3,8 ms, dont
  0,9 ms de calcul et **2,9 ms à dessiner et envoyer**. Le visage part 27 fois par seconde au
  repos (un envoi toutes les deux images : regards, micro-regards, clignements et leurs retours de
  ressort occupent la moitié du temps), et chaque envoi des deux yeux coûte, mesuré :

  | Poste d'un envoi des deux yeux | µs | Ce que c'est |
  |---|---|---|
  | Les contours (`prepared`) | ≈ 1 400 | 695 µs par œil : une cellule par colonne, puis le flou entre colonnes |
  | Le dessin (`drawn`) | ≈ 2 100 | 84 ns par pixel ; lu dans `raster.c` : ce sont les rampes des bords (cinq cellules pesées par pixel de rampe), l'intérieur est un remplissage |
  | La conversion (`converted`) | ≈ 900 | 38 ns par pixel |
  | Confier les bandes (`handed`) | ≈ 900 | 146 à 193 µs par transfert, 6 transferts par envoi |

  Extrapolé (pas mesuré) au film « LIA parle » de `test_budget.c` (52 envois par seconde, 351
  bandes) avec ces coûts unitaires : contours 7 % du cœur, dessin 13 %, conversion 6 %, bandes
  5 %, calcul 5 %, soit 36 % : cohérent avec les 30 à 41 % mesurés en conversation les 17-18/12.
  **Conséquences pour la suite du lot :**
  1. La cadence calme (tâche 3) rendrait environ 2 points au repos, 3 endormi, **rien en
     conversation** : elle passe derrière, et se fera avec la pose tenue du lot 3 (une pose tenue
     n'envoie rien ET ne calcule rien).
  2. Le vrai gisement invisible est **le bord doux** : contours et rampes font les deux tiers
     d'un envoi. Deux pistes exactes au bit près, à mesurer d'abord par comptage sur les films de
     l'hôte : ne peser qu'une fois les cellules voisines identiques (bords droits, paupières à
     plat), et tabuler la rampe de chaque cellule au lieu de la recalculer pour chaque pixel.
  3. La fenêtre par rectangle (tâche 4) garde son intérêt (estimé : 2,5 points quand LIA parle) ;
     elle se juge sur la dalle, donc avec le propriétaire.
  4. Écarté après lecture du code : ne renvoyer que le pourtour d'un œil qui bouge peu. L'intérieur
     ne coûte presque rien à dessiner, le pourtour est précisément ce qui coûte, et le reflet
     bouge avec l'œil : 10 % de gain au mieux pour un risque de pixels fantômes.
- 22/12, 2 h 15 – 3 h : **tâche 5 FAITE : six gags d'essai au simulateur**, à juger par le
  propriétaire (`tools/sim/out/companion-sim.html`, boutons « ESSAI · … » sous Réactions, sur les
  deux écrans).
  - Compilés pour le simulateur seul (`EYES_TRIAL_GAGS`, posé par `tools/sim/build.sh`, 0 partout
    ailleurs : la suite d'hôte entière reste verte, 62 fichiers, rien n'en entre dans le
    micrologiciel). Le peu de vocabulaire qu'ils demandent est à l'essai avec eux : trois allures
    de changement de visage (`SNAP` : ressort raide qui dépasse et vibre, 9 Hz ; `OOZE` : deux
    secondes, pour fondre ; `HOLD` : la pose gelée, sans respiration), cinq visages hors du
    registre (écrasé, pris de court deux fois plus haut, exorbité, fondu, flaque) et une forme
    (trois étoiles qui tournent au-dessus des yeux).
  - Les six : la grande prise ; le loup aux retrouvailles (les yeux jaillissent, les cœurs
    cognent, il se reprend et sifflote) ; les étoiles après un choc ; le fantôme (mort, l'âme
    monte et s'efface, puis un œil revient voir par en bas qui pleure : personne) ; l'agonie de
    la batterie (ampoule qui lâche, dernier regard au ciel, mort, un œil se rouvre pour voir si le
    câble arrive) ; l'ennui qui fond en deux flaques sur le bord.
  - Regardés image par image sur les deux écrans (planches gardées hors du dépôt,
    `LIA-sauvegardes\companion\gags-essai-2026-12-22\`). Appris en les regardant : rien ne sort
    par le haut de l'écran tant que le point d'écoute y est (règle du moteur) : l'âme s'efface en
    montant ; sur l'écran rond, ce qui sort par le bas est coupé par l'arc : les flaques restent
    sur scène, où le moteur les pose sur l'arc.
  - À trancher au jugement : le ton, le rythme (durées), les tailles, la couleur d'émotion (non
    essayée ici), et ce qui devient le vocabulaire du lot 3. Le code d'essai part ensuite.
- 22/12, 2 h 30 – 3 h : **relecture à froid des tâches 1 et 2, deux défauts corrigés** (test rouge
  d'abord pour le premier).
  1. La formule des places de chute rendait une place non nulle pour un écart « pas un nombre »
     (`fmaxf` avale le NaN) là où la recherche rendait zéro ; et un écart négatif n'était pas
     lu comme la même paire. Corrigé (`fabsf`, comparaison écrite pour qu'un NaN réponde « aucune
     place »), trois vérifications ajoutées.
  2. Le pas entier seul ralentissait l'horloge du visage quand chaque image arrive en retard de
     moins d'une milliseconde (cœur chargé) : jusqu'à 5 % de temps perdu, sans fin. Corrigé : ce
     qu'un pas entier a pris ou laissé est dû à l'image suivante (`cadence_t.owed_us`) ; l'horloge
     du visage reste celle des images à une milliseconde près. Tests
     `the_face_s_time_is_the_frames_own` (retard constant, avance constante, réveils à 16 et
     17 ms, image hors de son heure, image venue aussitôt après une avance).
- 22/12, 2 h 40 – 3 h : **clôture des tâches 1 et 2.**
  - Mutants refaits sur le code corrigé : **18 sur 18 tués** (6 sur la formule, 6 sur les pas
    gardés, 6 sur le pas entier et ce qu'il doit).
  - Incident, sans dégât : pendant la première passe, la restauration de `stage.c` par le script
    de mutants a échoué (`OSError: [Errno 22]`, le piège connu du dossier synchronisé) et le
    fichier est resté avec une ligne mutée. Remise à la main, les quatre sources vérifiées ; le
    script garde désormais l'original sur disque, réessaie et relit ; après la passe, les quatre
    sources sont identiques à leur original, à l'octet.
  - **Mesure du code final sur la 1.75C** (build de mesure `4f4d8b54`, 135 s, journal
    `eyes-profile-run3-final.txt`) : calcul du visage **583 µs** par image éveillé (752 avant),
    **514** endormi (670 avant) ; le pas des ressorts 7 µs (49 avant) : le pas gardé tient avec
    l'horloge exacte ; avec commandes, calques et ce qui attend : 914 éveillé (1 087), 795 endormi
    (940). Une minute endormie entière : 1 474 µs par image (1 592 à 1 666 avant), aucune image
    en retard. Appareil remis sur `8db0575b`, vérifié au démarrage.
  - L'arbre de travail compile sans avertissement, sondes à 0 : ELF `971f4046` (gardé dans
    `LIA-sauvegardes\companion\elf\`), **non flashé** : l'appareil tourne `8db0575b`.
  - Suite d'hôte entière verte sur le code final (62 fichiers) ; `task lint:docs:preview` vert.
- 22/12, 3 h 10 : **le bord doux, chiffré par comptage** sur les quinze films de `test_budget.c`
  (compteurs temporaires dans `raster.c`, retirés ; les deux fichiers vérifiés à l'octet contre
  leur original). Un pixel de rampe pèse aujourd'hui 4,75 cellules en moyenne, chacune par une
  courbe d'adoucissement recalculée.

  | Film | Cellules pesées aujourd'hui | Si les voisines identiques ne sont pesées qu'une fois | Si la rampe de chaque cellule est tabulée une fois |
  |---|---|---|---|
  | Repos | 126 M | 70 % | **12 %** |
  | À l'écoute (attentif) | 85 M | 84 % | **11 %** |
  | La personne parle | 79 M | 66 % | **13 %** |
  | LIA parle | 79 M | 65 % | **15 %** |
  | Conversation entière | 111 M | 68 % | **14 %** |
  | Endormi | 47 M | 36 % | **7 %** |

  Lecture : peser une fois les cellules identiques ne rend qu'un tiers au mieux (les coins ronds
  et les yeux courbés ont des cellules toutes différentes) ; **tabuler la rampe de chaque cellule
  divise par sept les courbes calculées**, sur tous les visages, au bit près (mêmes valeurs, mêmes
  sommes). Il reste une somme pesée de cinq lectures par pixel de rampe : gain à mesurer sur
  l'appareil, estimé à un tiers du dessin. Coût : une table par œil (cellules × deux bords ×
  rangs de rampe), à dimensionner pour la douceur réglée et à loger hors de la mémoire interne.
  C'est le premier travail du lot suivant, avec des repères de mesure dans le dessin.
- 22/12, 3 h 15 – 3 h 40 : **relecture à froid de tout le lot** (les 27 fichiers modifiés depuis
  0 h 13, à la question du propriétaire : « pleinement satisfait ? générique, optimal, fiable et
  robuste ? »). Cinq constats, tous corrigés :
  1. **Le film de l'accueil aurait montré les gags d'essai** : `render-video.mjs` joue « chaque
     scène du moteur », et il est fabriqué à partir de la construction du simulateur. Il ne joue
     plus aucune scène `trial_…` et échoue si l'une d'elles a paru. Non rejoué (il réécrirait les
     films publics) : lu, et vérifié à la syntaxe.
  2. **La sonde d'É0 imprimait un chiffre faux** (« µs de processeur par image », lu au compteur
     de la tâche, qui ne bouge qu'aux changements de tâche) alors que les résultats d'É0 viennent
     du recensement par cœur. Le chiffre et son commentaire sont retirés ; une fuite de mémoire
     du chemin d'erreur est fermée. Les résultats d'É0 ne changent pas.
  3. **La tolérance du pas entier dépendait en silence du battement de l'ordonnanceur** (1 ms) :
     une assertion de compilation la lie maintenant à `configTICK_RATE_HZ`.
  4. **Un commentaire promettait trop** (« la bibliothèque mathématique n'est plus appelée ») :
     quinze suiveurs (`eyes_follow`) calculent encore leur part à chaque image où ils bougent.
     Le commentaire dit vrai ; le gain restant est petit (au plus les étapes mesurées où ils
     vivent : « rest » 54 µs, « acting » 24 µs par image).
  5. **« Films identiques au bit près » était trop large** : vrai sur l'hôte (pas gardés contre
     pas recalculés) ; sur l'écran rond les places de chute sont celles de la recherche au
     centième de pixel ; sur l'appareil le visage avance par pas entiers. Dit ainsi au dossier.
  Ce qui reste vrai et n'est PAS optimal ni générique, dit sans détour : le lot rend un point du
  cœur ; les pas gardés ne couvrent que les ressorts et l'humeur ; la géométrie de la paire au
  repos est écrite deux fois dans le moteur (la recherche générale et la formule), tenues
  ensemble par le test ; le coût d'une conversation sur la 1.75C n'est pas mesuré ; rien de ce
  code ne tourne sur un appareil en usage.
- 22/12, 3 h 20 – 3 h 40 : **les mutants rangés dans le dépôt**, sur l'accord du propriétaire
  (« ok ») : `tools/mutants.py` et les quatre listes des 21 et 22/12 dans `tests/host/mutants/`
  (62 mutants, tous encore applicables : `--check`). L'outil garde l'original de chaque source
  avant d'y toucher, écrit avec reprises et relecture, refuse une seconde passe à côté de la
  première, exige chaque test vert avant ses mutants, compare chaque source à son original à la
  fin ; `--recover` remet ce qu'une passe morte a laissé. Prouvé : passe morte simulée remise,
  seconde passe refusée, mutant invisible aux tests signalé « SURVIVED » (sortie 1), puis les
  18 mutants du moteur rejoués par l'outil : 18 sur 18 tués, les quatre sources identiques à
  leur original.
- 22/12, 3 h 45 : **consigne du propriétaire après ma réponse « non, pas pleinement » : « fais
  tout le nécessaire pour que cela soit le cas ! »** Suite engagée, dans cet ordre, chaque point
  avec sa preuve (cases cochées au fur et à mesure, plus bas) :
  - [x] G1 — une seule géométrie pour la paire au repos : la formule tenue par le prédicat même
    du moteur (plus par une troisième copie dans le test). FAIT (3 h 55) : `eyes_stage_in_disc`
    et `eyes_stage_rest_pair`, la formule ne décide plus si la paire tient, le disque le dit ;
    le test déplace la paire de sa place ± 0,02 px et demande au disque (1 004 vérifications).
    Trouvé en le faisant : le disque lui-même prenait un œil « sans position » pour un œil au
    centre (`fmaxf` avale le NaN) ; corrigé à la racine (`reach_of`). Mon affirmation d'avant,
    « l'ancienne recherche répondait zéro », était fausse : elle aurait répondu l'écran entier.
  - [x] G2 — les pas gardés rendus généraux : les quinze suiveurs comme les ressorts. FAIT
    (4 h 10) : `eyes_follow` prend le visage et garde une part par durée en usage (douze au plus,
    dix utilisées), sans liste à tenir : toute durée nouvelle, ou changée en marche, est une
    durée rencontrée pour la première fois. Test rouge puis vert
    (`a_follower_s_share_is_worked_out_once_for_its_time`) ; le film reste le même au bit près
    qu'on garde ou qu'on recalcule tout.
  - [x] G3 — le bord doux : rampe tabulée par cellule (table donnée par le port, hors mémoire
    interne ; sans table, le calcul direct : les deux chemins comparés au bit près sur tous les
    films), puis ce que coûte un contour. FAIT (4 h 15 – 5 h), et **mes estimations étaient
    fausses : c'est la mesure qui a tranché, deux fois.**
    - Tables écrites et prouvées (360 poses et les quinze films, pixel pour pixel). Première
      mesure : dessin −13 %, préparation +12 %, gain net presque nul. J'ai alors posé les repères
      que j'aurais dû poser d'abord : chaque partie de la préparation et du dessin d'un œil
      (`eyes_profile.h`, `EYES_DRAWN_*`), tables allumées et éteintes une fenêtre sur deux dans
      la même passe, et le coût de l'arithmétique du processeur relevé au démarrage.
    - **Ce que coûte un œil, mesuré sur la 1.75C (éveillé, µs par œil préparé puis dessiné) :**
      échantillonnage de la forme 380 ; cellules 235 ; flou entre colonnes 90 ; bords doux au
      dessin 890 à 940 ; rangs entiers 95 ; blocs 47 ; effacement 18. Soit 1,7 ms. Et
      l'arithmétique : division flottante 69 cycles, `sqrtf` 112, `expf` 240, `fmaxf` 74 (un
      appel), division entière 3. Aucun point chaud unique : la forme coûte environ 500 cycles
      par colonne, deux fois par colonne (contour, puis cellule).
    - Gardé, parce que mesuré et exact : (1) les tables, −160 µs au dessin pour 85 à la
      préparation, net −5 % éveillé (léger surcoût endormi) ; (2) **une colonne identique à sa
      voisine est recopiée, pas recalculée** (`eyes_column_t.alike`, détection par séries, une
      comparaison par cellule) : −65 % sur les bords d'un œil fermé, −8 % sur un œil rond au
      repos ; preuve : une image dessinée colonne par colonne (aucune voisine où copier) est la
      même, pixel pour pixel ; (3) **la division épargnée** aux yeux sans courbure ni paupière
      arquée (`eyes_shape_column`) : chaque colonne identique à sa définition, bit pour bit, sur
      plus de 100 000 colonnes.
    - Écarté après mesure : la première détection des colonnes identiques (cinq comparaisons par
      colonne) coûtait à la préparation ce qu'elle rendait au dessin.
    - Non fait, dit : sortir de la boucle les calculs propres à la forme (exact sur l'hôte, mais
      l'arrondi du processeur de l'appareil peut différer d'un bit) ; l'envoi par rectangle.
    - **Révisé à 5 h 10, après la mesure en conversation (G6) : les tables sont RETIRÉES.**
      Quand LIA parle, elles coûtent à la préparation (118 µs par œil, des yeux plus grands) ce
      qu'elles rendent au dessin (117) ; quand la personne parle, elles coûtent plus qu'elles ne
      rendent. Gain net nul là où il compte : 110 lignes et 37 Ko de moins. Restent la colonne
      recopiée de sa voisine et la division épargnée.
  - [x] G8 (ajouté) — **une conversation retient son souffle** : la décision 3 du propriétaire
    (« le visage d'écoute tenu »), appliquée parce que la mesure en conversation l'exige : aucun
    réglage invisible ne ramène 23 à 35 % du cœur vers 15 %. Le souffle s'éteint en moins d'une
    seconde quand la conversation commence et reprend quand elle finit ; les micro-regards, les
    clignements, les hochements et la voix continuent d'animer le visage. Test rouge puis vert
    (`a_conversation_holds_its_breath`) ; le réglage « souffle de conversation » est retiré.
    Films de l'hôte, yeux préparés par seconde : à l'écoute 51,1 → **21,7** ; la personne parle
    61,9 → 49,0 ; réflexion 47,4 → 22,0 ; LIA parle 96,0 → 92,7 (la voix anime le visage) ;
    conversation entière 75,2 → 66,0. Plafonds de `test_budget.c` abaissés (jamais relevés) ;
    le minimum que l'attente doit épargner est recalé : il reste moins de mouvement lent à
    retenir. **Changement visible, à juger par le propriétaire** (simulateur : « À l'écoute »,
    « Vous parlez »).
  - [x] G4 — le film de l'accueil rejoué hors des fichiers publics, pour prouver sa garde. FAIT
    (5 h 40) : `render-video.mjs` joué sur la construction d'essai, vers un dossier de travail,
    une langue : 231,1 s, 6 933 images, sortie 0, aucune scène d'essai jouée ni signalée
    manquante. Les films publics ne sont pas touchés. Non joué : le refus lui-même (il faudrait
    qu'une scène d'essai paraisse ; deux lignes, lues).
  - [x] G5 — ce que coûte chaque gag d'essai, chiffré avec l'instrument de la page. FAIT
    (5 h 38), les deux écrans donnant les mêmes chiffres :

    | Scène | ko envoyés par seconde | Yeux préparés par seconde |
    |---|---|---|
    | Repos (référence) | 1 382 | 56 |
    | « Amour » (gag existant) | 1 716 | 32 |
    | « Vertige » (gag existant) | 3 271 | 39 |
    | ESSAI · La grande prise | 2 909 | 90 |
    | ESSAI · Le loup | 2 771 | 66 |
    | ESSAI · Les étoiles | **3 863** | **117** |
    | ESSAI · Le fantôme | 974 | 72 |
    | ESSAI · L'agonie de la batterie | 1 381 | 67 |
    | ESSAI · L'ennui qui fond | 1 322 | 60 |

    Les étoiles coûtent ce que coûte le vertige en octets et trois fois plus en préparation
    (les yeux bougent sous les étoiles) ; la grande prise et le loup, le double du repos pendant
    trois à sept secondes. Des gags de repos, jamais joués pendant qu'on parle (règle du 18/12) ;
    ceux que le propriétaire gardera recevront leur plafond au lot 3.
  - [x] G6 — le coût d'une conversation sur la 1.75C (sonde de charge silencieuse). FAIT
    (5 h 08 et 5 h 21, deux passes, journaux `load-probe-175c-run1.txt` et
    `…-run2-held-breath.txt`). La sonde joue la voie la plus lourde (LiveKit : un encodeur Opus
    sur le cœur du dessin) et **fait entendre une voix aux yeux dans toutes ses phases**. Part du
    dessin sur le cœur 1, build de mesure (ses repères l'alourdissent de quelques pour cent) :

    | Phase | 1.8, référence du 18/12 | 1.75C avant le souffle retenu | 1.75C après |
    |---|---|---|---|
    | La personne parle | 21,3 % | 22,8 % | 21,4 % |
    | Les deux à la fois | 24,1 % | 26,8 % | 26,5 % |
    | LIA parle | 30,6 à 31,4 % | 34,7 % | 35,7 % |

    Encodeur 46 à 48 % du même cœur ; il reste 23 à 40 % de libre ; aucune image en retard,
    aucun paquet refusé. **Lecture honnête : quand quelqu'un parle, le visage coûte ce soir
    ce qu'il coûtait hier**, parce que c'est la voix qui l'anime, image par image. Le souffle
    retenu gagne là où personne ne parle (écoute en silence, réflexion : moitié moins de
    travail, mesuré sur les films de l'hôte), ce que la sonde ne joue pas. La cible « ≤ 15 % en
    conversation » n'est PAS atteinte ; ce qui y mène est l'animation de la voix elle-même
    (« par paliers », § 6.F du dossier), un changement visible qui se règle avec le
    propriétaire.
  - [x] G7 — le code final flashé sur la 1.75C et laissé en usage, binaires de retour gardés. FAIT
    (5 h 45 – 7 h 10), **et c'est ce flash qui a révélé un défaut sans rapport avec les yeux** :
    - **Le constat (5 h 50).** Au premier démarrage complet après le flash, la carte n'a pas
      trouvé son gestionnaire d'alimentation (`pmu=0`, « power manager: ESP_ERR_NOT_SUPPORTED ») :
      une session entière sans batterie ni bouton PWR. Les 34 démarrages suivants l'ont trouvé.
    - **Mes deux premières hypothèses, et pourquoi la mesure les a écartées.** (1) « Le démarrage
      précédent a été coupé pendant un échange » : 106 démarrages coupés à des instants choisis
      de la fenêtre où la carte parle à ses puces, zéro raté ; et le journal montrait que le
      démarrage précédent avait été coupé à 147 ms, dans le chargeur, avant tout échange. (2)
      « C'est le premier démarrage après un flash » (le seul où le chargeur écrit `otadata`) :
      deux flashs refaits à l'identique, zéro raté. Mon balayage, lui, n'avait aucune chance de
      trancher : un échange dure 100 µs, mes coupes tombaient tous les 2 ms.
    - **La reproduction (6 h 26).** Une construction d'essai lit le bus sans pause ; le poste la
      redémarre au milieu d'une lecture. Gestionnaire d'alimentation manqué à **38 démarrages sur
      60** quand c'est lui qu'on lisait, 1 sur 60 quand c'est le codec (qui lâche la ligne de
      lui-même). La coupe en cause, cette nuit, était donc celle d'esptool entrant en mode
      téléchargement pendant que l'ancien firmware lisait une puce ; la puce a tenu la ligne de
      données pendant tout le flash.
    - **La cause.** Une puce coupée au milieu d'une lecture continue d'émettre : elle tient la
      ligne de données basse tant que personne ne lui donne d'horloge. Le premier échange du
      démarrage suivant, celui qui demande son identité au gestionnaire d'alimentation, reçoit
      la suite de l'ancienne lecture (`ESP_ERR_NOT_FOUND`), et la carte le déclarait absent pour
      toute la session, sans un mot. Le pilote d'Espressif ne libère le bus que s'il le sait
      occupé, ce qu'il ignore après un redémarrage.
    - **Le correctif, à la racine.** Avant que le pilote prenne les broches, la carte lit la
      ligne de données ; tenue, elle donne des horloges jusqu'à ce que la puce lâche (neuf au
      plus), ferme l'échange par un stop, et le dit dans le journal. Une ligne libre ne reçoit
      aucun front. Partie pure `components/board/src/i2c_bus_clear.c` (test d'abord :
      `test_i2c_bus_clear.c`, 1 057 vérifications contre une puce qui se comporte comme la
      spécification I2C le dit ; 11 mutants), colle dans `port/board.c` (`free_i2c_bus`). Et un
      gestionnaire d'alimentation qui ne démarre pas le dit désormais avec sa cause.
    - **La preuve sur l'appareil**, rejouable : interrupteur `APP_BUS_CUT_PROBE` + outil
      `tools/restart_cut.py`. Sans la libération : manqué à 43 démarrages sur 150 (l'outil sort
      en échec). Avec : **0 sur 300**, la ligne libérée 91 fois, en 1 à 8 horloges (jamais la
      neuvième). Puis le firmware normal : 40 redémarrages en marche, 40 trouvés.
    - **En usage** : la 1.75C tourne `30154cb8` (binaires et ELF gardés hors dépôt,
      `LIA-sauvegardes\companion\bin\30154cb8\`). Retour arrière : mêmes commandes depuis
      `bin\8db0575b\`. Journaux : `restart-cut-175c-with-bus-clear.txt`,
      `…-without-bus-clear.txt`, `cut-probe-*.txt`, `final-30154cb8-boot-and-two-minutes.txt`.
    - **Pièges de l'instrument, payés trois fois** : un port ouvert lignes basses ne redémarre
      rien sur une impulsion RTS (mon premier balayage a « coupé » 76 démarrages qui n'ont pas
      eu lieu) ; DTR levé avant RTS redémarre en mode téléchargement ; un balayage dont le pas
      dépasse vingt fois la durée de ce qu'on cherche ne prouve rien. Notés dans l'en-tête de
      l'outil et en mémoire.
    - **Non prouvé** : la 1.8 (non branchée ; ses autres puces passent par la même porte, le
      banc est à rejouer dessus) ; une puce qui tiendrait la ligne d'horloge.
- 22/12, 3 h 40 : **état de fin (avant cette suite).** Après la relecture, l'arbre compile sans avertissement l'ELF
  `248e45d6` (gardé hors dépôt), sondes et profil à 0, **non flashé** : la 1.75C tourne
  `8db0575b`. La page du simulateur a été ouverte et jouée (six boutons « ESSAI · … », le loup et
  les étoiles joués). Relevé sur sa jauge pendant « les étoiles » : 4,8 Mo/s envoyés, 119 yeux
  calculés par seconde, soit plus de trois fois le repos : les gags d'essai n'ont **aucun
  budget** (ils ne sont pas compilés dans les tests) ; chaque gag gardé en recevra un au lot 3.
- 22/12, 7 h 25 : **clôture de la suite G1–G8.**
  - **Relecture à froid** de ce qui a changé depuis 3 h 45 (`stage.c`, `eyes.c`, `mood.c`,
    `raster.c`, `shape.c`, `acting.c`, les tests, puis la carte : `board.c`, `i2c_bus_clear.*`,
    `restart_cut.py`). Rien à corriger dans le moteur. **Un faux constat de ma part, à noter** :
    j'ai cru qu'un visage neuf pouvait prendre sa mémoire vide pour un pas gardé (pas de durée
    nulle, ressorts tous à zéro). Faux : `eyes_update` sort avant tout sur un pas nul, donc aucun
    pas réel n'égale jamais zéro. Mon test était rouge pour une mauvaise raison ; test et garde
    retirés, et l'arbre reconstruit **le même ELF, octet pour octet** que celui de l'appareil.
    Corrigé sur la carte pendant la relecture : un échec de `gpio_config` est dit, l'en-tête de
    `board.c` dit que le bus est libéré d'abord.
  - **Preuves finales, sur les sources de fin** (interrupteurs de mesure à 0) : suite d'hôte
    complète verte (63 fichiers, dont `test_i2c_bus_clear`, 1 057 vérifications) ; mutants
    86 sur 86 applicables, les 42 de cette nuit tous tués (18 + 13 + 11) ; firmware sans
    avertissement, ELF `30154cb8` ; `task lint:docs:preview` vert.
  - **Sur l'appareil** : la 1.75C tourne `30154cb8` (gestionnaire d'alimentation trouvé, visage
    démarré, aucune image en retard sur deux minutes, 40 redémarrages sur 40). Retour arrière :
    `LIA-sauvegardes\companion\bin\8db0575b\` puis `python -m esptool --chip esp32s3 -p COM9
    -b 460800 --before default_reset --after hard_reset write_flash '@flash_args'`.
  - **Ce qui reste vrai et n'est pas atteint** : pendant que quelqu'un parle, le dessin prend
    21 à 36 % du cœur 1 ; la cible de 15 % demande l'animation de la voix « par paliers » et la
    fenêtre par rectangle, deux changements visibles à régler avec le propriétaire.
  - **À juger par le propriétaire** : le visage qui retient son souffle en conversation
    (simulateur : « À l'écoute », « Vous parlez ») ; les six gags d'essai.
  - **À faire avec lui** : le banc sonore É1 ; la 1.8 (sauvegarder `8db2ad00` d'abord, flasher,
    rejouer `restart_cut.py`) ; les piles.
