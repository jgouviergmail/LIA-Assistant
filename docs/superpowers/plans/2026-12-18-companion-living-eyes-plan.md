# Compagnon : des yeux vivants — plan d'exécution

> **Pour l'agent qui exécute :** exécuter ce plan lot par lot, INLINE, en TDD
> (`superpowers:executing-plans`, `superpowers:test-driven-development`) — jamais de sous-agent,
> aucune action git (règles du propriétaire : le registre est le **Journal** en fin de document,
> pas un commit). Chaque étape a une case `- [ ]` ; si tu reprends ce chantier dans une autre
> session, lis d'abord **Reprendre**.

**But :** faire des yeux du compagnon un personnage : une humeur qui explique ce qu'il fait, des
réactions qui dépendent du contexte et s'usent, une vie propre au repos, un jeu d'acteur soigné,
tous les capteurs entendus, le tout pour moins de calcul qu'aujourd'hui.

**Architecture :** une chaîne unique dans le moteur portable `eyes_core` — stimuli, appréciation
(une table), humeur (le vocabulaire du visage web), choix (des tables), jeu d'acteur (de
l'arithmétique de pose), présentation (une borne sur l'erreur visible). Les capteurs nouveaux
sont des reconnaisseurs purs dans `inputs` ; l'application ne fait que relayer.

**Pile :** C11 portable (tests PC dans `lia-companion-host:2`, simulateur WebAssembly), ESP-IDF
5.5.6 pour les ports.

**Spécification :** `docs/superpowers/specs/2026-12-18-companion-living-eyes-design.md`.

---

## Contraintes globales

- Tout vit sous `devices/companion/` et `docs/` ; **aucun fichier de LIA** (API, web) n'est modifié.
- **Aucune action git, rien de flashé** sans l'accord du propriétaire ; jamais d'image fixe sur la
  dalle. Les fichiers neufs sont listés dans
  `.superpowers/sdd/2026-12-18-companion-living-eyes-plan/to_index.txt`.
- Moteur : aucune allocation, aucun état global, aucune horloge absolue, flottants simple
  précision, déterministe (même graine, même film) ; une valeur qui n'est pas un nombre n'atteint
  jamais la pose ; un pas de plus d'une seconde est joué comme une seconde.
- Registre des formes : carrés et rectangles plus ou moins arrondis, paupières droites
  (`every_face_is_a_rectangle_cut_straight`).
- Un état de conversation garde son visage, quelle que soit l'humeur
  (`every_conversation_state_has_a_face_of_its_own`).
- Tout réglage chiffré est dans `config/constants.h`, avec son unité et sa raison.
- Commentaires et documents en anglais (ce plan daté est en français, par exception admise).
- Portes de chaque lot : `pwsh devices/companion/tools/host-test.ps1` (tout vert),
  `pwsh devices/companion/tools/sim/build-web.ps1`, `pwsh devices/companion/tools/idf.ps1 build`
  (aucun avertissement), mutations du lot, revue adverse à froid de chaque ligne écrite.
- Les tests éprouvent ce qui est livré (les réglages par défaut), jamais un réglage « neutre »
  que personne ne fait tourner.

## Points d'attention

Cas que la spécification implique et qui mordraient à l'usage ; chacun a son test dans le lot
qui porte le code.

1. Une notice ou l'horloge passe sur un œil dont le changement attend : la bande envoyée ne doit
   jamais mélanger deux poses (lot 1, `a_layer_over_a_waiting_eye_sends_the_eye_too`).
2. Un toucher pendant que LIA parle : la parole est coupée, les yeux cèdent la parole, aucun gag
   ne cache les yeux (lot 2, `a_touch_in_a_conversation_yields_and_plays_no_gag`).
3. Trente jours sans redémarrage, des stimuli en rafale : l'humeur reste bornée, rien ne déborde
   (lot 2, `test_longrun`).
4. Une humeur relue après un redémarrage est illisible, d'une autre version, ou d'une heure
   inconnue : repartir de la valeur de repos, ne rien affirmer (lot 6, `test_bond`).
5. Le micro d'ambiance est ouvert quand une session démarre : il se ferme d'abord, entièrement
   (lot 5, règle pure `hearing` + revue du port ; preuve sur l'appareil exigée avant d'allumer
   l'interrupteur).

## Carte des fichiers

```
devices/companion/
  config/constants.h                         (réglages : présentation, humeur, jeu, stimuli)
  components/eyes_core/
    include/eyes/{eyes.h,eyes_spring.h,eyes_raster.h,eyes_sprites.h}   (modifiés)
    src/spring.c raster.c sprite.c eyes.c director.c scenes.c expr_table.c eyes_internal.h  (modifiés)
    src/mood.c          (neuf : l'humeur, sa pente vers le repos, l'heure)
    src/react.c         (neuf : accoutumance, choix d'une réaction, distribution d'une scène)
    src/acting.c        (neuf : étirement, gelée, œil qui mène, profondeur, anticipation, arc)
    src/stage.c         (neuf : où les yeux peuvent être : l'écran, les bandes occupées, la coulisse)
  components/display_out/
    include/display_out/present.h   (neuf)   display_out.h cadence.h frame_plan.h layer_dot.h
                                             layer_notice.h (modifiés)
    src/present.c                   (neuf)   cadence.c frame_plan.c layer_dot.c layer_notice.c (modifiés)
    port/display_out.c              (modifié)
  components/inputs/
    include/inputs/{inputs.h,gesture.h,motion.h,sense.h}   src/{inputs.c,gesture.c,motion.c}   port/sense.c
    include/inputs/{jolt.h,hearing.h}   src/{jolt.c,hearing.c}   (neufs : la trace des secousses, l'ouïe)
  components/companion_app/
    include/companion_app/{eye_mapping.h,companion_app.h}   src/eye_mapping.c   port/companion_app.c
  components/voice_link/
    include/voice_link/voice_ambient.h   port/voice_ambient.c   (neufs : le niveau de la pièce hors session)
  components/board/
    include/board/board_audio.h   boards/waveshare_s3_amoled_1_8/audio.c   (l'ampli coupé pour le micro seul)
  components/sys/
    include/sys/bond.h   src/bond.c   (neufs, lot 6 : la mémoire du lien)
  components/livekit_trial/src/load_probe.c   (ses niveaux synthétiques donnés à chaque image)
  main/app_main.c
  tools/sim/{sim_main.c,index.html}
  tests/host/{scenarios.h,test_present.c,test_budget.c,test_mood.c,test_react.c,
              test_acting.c,test_jolt.c,test_hearing.c,test_bond.c}   (neufs)
  tests/host/{test_spring.c,test_raster.c,test_sprite.c,test_cadence.c,test_frame_plan.c,test_director.c,
              test_longrun.c,test_gesture.c,test_motion.c,test_eye_mapping.c}   (modifiés)
docs/guides/GUIDE_COMPANION_DEVICE.md  docs/technical/COMPANION_FIRMWARE.md  docs/technical/COMPANION_QUALITY.md
```

## Interfaces partagées

```c
/* eyes/eyes_spring.h — un pas de ressort, calculé une fois pour un jeu de réglages et un temps */
typedef struct { float xx, xv, vx, vv; bool settles; } eyes_spring_gain_t;
void eyes_spring_gain(const eyes_spring_params_t *params, float dt_s, eyes_spring_gain_t *gain);
void eyes_spring_apply(eyes_spring_t *spring, const eyes_spring_gain_t *gain);

/* eyes/eyes.h */
float eyes_pending_px(const eyes_t *eyes);            /* écart entre l'écran et la pose, en pixels */
uint32_t eyes_outlines_built(const eyes_t *eyes);     /* yeux calculés : le coût du dessin, compté */
typedef struct { float pleasure, arousal, dominance, curiosity, engagement; } eyes_mood_t;
void eyes_get_mood(const eyes_t *eyes, eyes_mood_t *out);
void eyes_set_mood(eyes_t *eyes, const eyes_mood_t *mood);   /* après un redémarrage */
void eyes_set_hour(eyes_t *eyes, float hour);         /* heure locale 0..24 ; négative : inconnue */
void eyes_set_occupied(eyes_t *eyes, float top_px, float bottom_px);   /* deux bandes (Journal) */

/* display_out/present.h — ce que les autres calques occupent, UNE porte pour tout écran */
typedef struct { float top_px, bottom_px; } present_occupied_t;
present_occupied_t present_occupied(const layer_dot_t *dot, const layer_clock_t *clock,
                                    const layer_notice_t *notice, int screen_h);

/* display_out/present.h — LA porte d'un écran (tâche de dessin, simulateur, tests) */
typedef struct { float threshold_px, tight_threshold_px, hold_max_ms; } present_config_t;
typedef struct { present_config_t cfg; float waited_ms; } present_t;
typedef struct { int count; bool face_sent; bool face_held; } present_frame_t;
present_frame_t present_frame(present_t *p, eyes_t *eyes, bool face_hidden, const eyes_rect_t *layers,
                              int layer_count, float dt_ms, bool tight, eyes_rect_t *out);

/* display_out/display_out.h */
typedef void (*display_out_levels_fn)(float *mic, float *voice);
display_out_levels_fn display_out_set_level_source(display_out_levels_fn source);   /* rend l'ancienne */
```

Le budget de chaque film (`tests/host/test_budget.c`, `k_budgets`) est la mesure de référence des
lots suivants : un lot qui fait coûter plus un film le voit là, et relève son plafond sciemment
(une ligne au Journal) ou pas du tout.

---

## Lot 1 — Moins de calcul pour le même film

**Fichiers :** `eyes_spring.h`, `spring.c`, `eyes.c`, `eyes_raster.h`, `raster.c`, `eyes_sprites.h`,
`sprite.c`, `eyes.h` ; `present.{h,c}`, `cadence.{h,c}`, `frame_plan.{h,c}`,
`display_out.{h,c}` ; `constants.h` ; `companion_app.c`, `app_main.c`, `load_probe.c` ;
`sim_main.c`, `index.html` ; tests `test_spring.c`, `test_raster.c`, `test_sprite.c`,
`test_director.c`, `test_present.c`, `test_cadence.c`, `test_frame_plan.c`, `test_budget.c`,
`scenarios.h` ; documents `COMPANION_FIRMWARE.md`, `COMPANION_QUALITY.md`.

- [x] **1.1 Ressorts.** `eyes_spring_gain` + `eyes_spring_apply` ; `eyes_spring_step` = les deux ;
  `eyes.c` calcule six gains une fois par image (forme, paupières, regard, regard lent,
  mouvement, pesanteur). Tests `test_spring.c` : `a_gain_moves_each_spring_as_its_own_step`,
  `a_gain_for_a_stalled_frame_settles_on_the_target`, `a_gain_for_no_time_moves_nothing`.
- [x] **1.2 Écart visible.** `eyes_pose_change_px` (les deux côtés, et le haut et le bas lus à
  cinq abscisses relatives), `eyes_sprite_change_px`, `eyes_pending_px`. Tests `test_raster.c`
  (`two_identical_poses_are_no_change`, `a_move_of_an_edge_is_its_distance`,
  `an_eye_that_appears_is_a_whole_change`, `a_softer_edge_is_a_change_of_half_its_softening`,
  `any_difference_is_a_change`, `below_half_a_pixel_no_pixel_changes_much`), `test_sprite.c`
  (`a_shape_that_moves_or_turns_moves_its_rim`), `test_director.c`
  (`whatever_is_to_redraw_is_pending`).
- [x] **1.3 Présenter.** `present_frame` (LA porte : rectangles du visage, mesure, décision,
  « c'est à l'écran » dit au visage) et sa règle `present_plan`. `DISPLAY_PRESENT_THRESHOLD_PX`
  0,5 ; `DISPLAY_PRESENT_TIGHT_THRESHOLD_PX` 1,0 ; `DISPLAY_PRESENT_HOLD_MAX_MS` 100. Tests
  `test_present.c` (15).
- [x] **1.4 Cadence à trois temps.** `tight` sous `DISPLAY_CADENCE_TIGHT_BELOW` (0,30), relâché
  au-dessus de `DISPLAY_CADENCE_EASE_ABOVE` (0,40), toujours vrai quand la cadence est basse.
  Tests `test_cadence.c` (5 neufs).
- [x] **1.5 Niveaux sonores à chaque image.** `display_out_set_level_source` : la tâche de
  dessin demande les deux niveaux à chaque image ; `companion_app` répond (silence hors
  session) et ne les pousse plus ; `display_out_set_levels` supprimée. **Pas de retard** (voir
  le Journal).
- [x] **1.6 Tâche de dessin.** `frame_plan_overlap_any` ; `render_task` passe par
  `present_frame` ; le moteur ne calcule aucun contour pour une bande qu'aucun œil n'atteint
  (`eyes_render_band`, `eyes_shape_reaches`, `eyes_raster_clear`, compteur
  `eyes_outlines_built`) ; statistiques `held`, `tight`, `outlines`, `transfers`, `handed` et
  leur ligne de journal.
- [x] **1.7 Budget.** `tests/host/scenarios.h` (huit films, l'état décidé par le vrai
  `eye_state`, les niveaux à chaque image) et `test_budget.c` : l'écran simulé est toujours
  exactement une image que le moteur a dessinée ; un pixel à 64 niveaux au plus de l'image du
  moment pendant une attente ; l'attente sous sa borne ; plafonds par film (yeux calculés, ko,
  bandes par seconde) et économie minimale ; une couche sur les yeux ne les déchire jamais ; une
  couche à côté ne coûte aucun contour.
- [x] **1.8 Simulateur et banc.** Le simulateur passe par la même porte ; choix « comme
  l'appareil / envoyé aussitôt (avant) / à court de temps », images retenues et yeux calculés
  affichés ; vérifié dans un navigateur. `load_probe` donne ses niveaux synthétiques à chaque
  image par la source, et rend la source qu'il a prise.
- [x] **1.9 Portes, mutations, revue à froid, journal.**

## Lot 2 — Le caractère

**Fichiers :** `eyes.h`, `eyes_internal.h`, `mood.c`, `react.c`, `director.c`, `scenes.c`,
`expr_table.c`, `eyes.c`, `constants.h`, `display_out.c` (heure), `app_main.c` (heure),
`sim_main.c`, `index.html` ; tests `test_mood.c`, `test_react.c`, `test_director.c`, `test_longrun.c`.

- [x] **2.1 Humeur** (`mood.c`). Cinq axes, chacun revient à son repos en son temps propre
  (exact à tout pas) ; l'heure déplace le repos de l'éveil (courbe du jour, sans couture à
  minuit, rien pour une heure inconnue) ; `eyes_set_mood` assainit ; rien ne la sort de ses
  bornes. Tests `test_mood.c` (8) et `test_longrun.c` (bornes sur trente jours, l'horloge qui
  tourne et se perd).
- [x] **2.2 Appréciation et accoutumance** (`react.c`, une table). 14 stimuli (un coup sur un
  œil n'est pas un coup à côté ; une conversation qui commence en est un) ; chacun : ce qu'il
  fait à l'humeur, son usure quand il se répète, les scènes qui y répondent. Poussé à la colère,
  le visage boude des minutes ; trois caresses le réconcilient.
- [x] **2.3 Choix d'une réaction.** L'humeur trouvée choisit la réponse, puis le stimulus est
  ressenti ; l'échelon le plus haut atteint répond ; à deux réponses, pas celle jouée la
  dernière fois. En conversation un toucher est une interruption : `EYES_SCENE_YIELD` (un
  hochement par-dessus le visage de l'état), rien n'est ressenti ni compté. Tests
  `test_react.c` (15) ; trois tests de `test_director.c` suivent la règle nouvelle.
- [x] **2.4 Le repos a une humeur.** Visages `CONTENT`, `SULKY`, `WEARY` (un seuil pour prendre,
  un autre pour quitter), le visage neutre d'une scène ou d'une réponse est celui de l'humeur ;
  clignements, regards, scènes, respiration et sommeil suivent l'éveil ; la curiosité allonge le
  regard, la présence le ramène vers la personne ; un visage qui boude regarde ailleurs que le
  doigt. Un état de conversation garde son visage et son rythme, quelle que soit l'humeur.
- [x] **2.5 Distribution, phrases, variation.** Poids par scène et par axe (`k_casting`), jamais
  l'une des trois dernières ; une scène sur trois est suivie d'une seconde, jamais d'une
  troisième ; chaque exécution d'une scène de repos tire son allure et son ampleur ; une réponse
  à un geste est jouée telle qu'écrite.
- [x] **2.6 Scènes et visages nouveaux.** Repos : éternuement (rare, sans humeur), soupir,
  piquer du nez, fredonner, bouder (avec le coup d'œil pour voir si on le regarde). Réponses :
  céder la parole, regard en coin (un visage aigre ne fait pas de clin d'œil ; chatouillé, il
  lève les yeux au ciel ; tenu, il se laisse amadouer avant de rendre ses cœurs).
- [x] **2.7 Simulateur** (cinq curseurs d'humeur qui montrent l'humeur vivante, heure connue ou
  non ; visages et scènes regardés à l'image dans un navigateur) et **appareil** : la tâche
  principale dit l'heure au visage à chaque minute (`display_out_set_hour`).
- [x] **2.8 Portes, mutations, revue à froid, journal.**

## Lot 3 — Le jeu d'acteur

**Fichiers :** `acting.c`, `stage.c`, `eyes.c`, `director.c`, `eyes.h`, `eyes_internal.h`,
`scenes.c`, `react.c`, `constants.h`, `present.{h,c}`, `layer_dot.{h,c}`, `layer_notice.{h,c}`,
`display_out.c` (bandes), `sim_main.c`, `index.html` ; tests `test_acting.c`, `test_present.c`,
`test_raster.c`, `test_director.c`, `test_longrun.c`, `test_budget.c`.

- [x] **3.1** Étirement visible à surface constante (`EYES_SQUASH_*` : un tiers plus large pour sa
  hauteur au plus ; le test d'origine, borné à 12 %, est remplacé : spécification § 2).
- [x] **3.2** Gelée : un atterrissage (au-delà d'une chute douce), un doigt sur un œil ; l'œil
  s'aplatit contre le bord où il est tombé, revient en dépassant sa forme, surface conservée ;
  l'espace sombre entre deux yeux tombés l'un sur l'autre tient (le contact est résolu après la
  gelée).
- [x] **3.3** L'œil du côté du regard arrive le premier (6 px au plus) ; les paupières suivent
  l'œil avec 60 ms de retard.
- [x] **3.4** Anticipation et arc des regards que le visage décide seul au repos, jamais sur une
  réponse, un doigt ou un état de conversation.
- [x] **3.5** Sursaut d'ouverture après un clignement (moindre pour un clignement à demi ou
  lent) ; pas en conversation (mesuré : 3 à 5 yeux calculés par seconde de plus).
- [x] **3.6** Profondeur : l'écart suit la largeur que l'expression donne aux yeux ; des yeux
  cachés par une forme restent où ils étaient.
- [x] **3.7** La scène (`stage.c`) : bandes occupées (`eyes_set_occupied`, dites à chaque image par
  `present_occupied` : point, horloge, notice), portée d'un œil courbé comptée ; coulisse
  (`EYES_STEP_OFFSTAGE`, `EYES_STEP_JUMP`) et deux scènes de repos qui sortent de l'écran
  (cache-cache, le tour par-derrière). Trois sorties, aucune paroi ne déplace les yeux en une
  image (`eyes_stage_look`, Journal).
- [x] **3.8 Simulateur, portes, mutations, revue à froid, journal.**

## Lot 4 — La conversation

**Fichiers :** `eye_mapping.{h,c}`, `companion_app.c`, `eyes.h`, `eyes_internal.h`, `scenes.c`,
`director.c`, `constants.h`, `sim_main.c`, `index.html` ; tests `test_eye_mapping.c`,
`test_director.c`, `test_react.c`, `test_acting.c`, `test_budget.c`, `scenarios.h`.

- [x] **4.1** Sept familles, chacune son attitude : une table mots / états (`k_families`), trois
  états neufs (ranger, écrire à quelqu'un, créer) et leurs boucles, `eyes_state_converses` sans
  `default` (un état neuf ne compile pas tant qu'il n'est pas classé), un film et un plafond par
  famille (`every_family_has_a_face_of_its_own`, `every_conversation_state_has_a_face_of_its_own`,
  `every_state_is_of_a_conversation_or_is_not_knowingly`).
- [x] **4.2** L'issue marquée sur preuve seulement : `lookup_outcome_of`, `eye_lookup_mark`
  (fait : petit bond ; préparé : hochement ; échec : « non » de la tête ; un clignement tant
  qu'une autre consultation tourne), marques jouées par-dessus le visage de l'état
  (`only_evidence_marks_a_lookup`, `the_beats_of_a_conversation_are_played_over_the_face_of_the_state`).
- [x] **4.3** « À toi » quand LIA a fini, pas à chaque pause : `eye_hand_over`, après
  `EYES_HAND_OVER_AFTER_MS` de silence ; après une consultation les yeux réfléchissent jusqu'à
  la réponse (`a_pause_in_a_sentence_hands_nothing_over`, `a_lookup_is_no_end_of_a_turn`,
  `handing_the_turn_over_is_the_listening_face_a_moment_early`).
- [x] **4.4** Écoute variée (hochement, clignement, tête penchée, jamais deux fois de suite le
  même), par-dessus le visage d'écoute ; plafond d'écoute inchangé, et mesuré : les trois ne
  coûtent pas plus que les hochements seuls (`following_in_three_ways_costs_no_more_than_nodding_did`).
- [x] **4.5 Portes, mutations, revue à froid, journal.**

## Lot 5 — Les sens nouveaux

**Fichiers :** `gesture.{h,c}`, `motion.{h,c}`, `jolt.{h,c}` (neuf), `hearing.{h,c}` (neuf),
`inputs.{h,c}`, `sense.{h,c}`, `voice_ambient.{h,c}` (neuf), `board_audio.h`, `audio.c`,
`companion_app.{h,c}`, `app_main.c`, `eyes.h`, `eyes_internal.h`, `eyes.c`, `director.c`,
`scenes.c`, `react.c`, `constants.h`, `sim_main.c`, `index.html` ; tests `test_gesture.c`,
`test_motion.c`, `test_jolt.c` (neuf), `test_hearing.c` (neuf), `test_react.c`, `test_director.c`.

- [x] **5.1** Toucher : chiquenaude (un glissé droit qui n'est pas une caresse : plus bref qu'une
  caresse ou plus rapide que toutes, avec son sens), chatouille (un frottement plus rapide que
  toute caresse, quatre retours), appui tenu en deux temps (`INPUTS_LONG_HOLD`, après les cœurs),
  regard qui s'attarde où était le doigt (`EYES_FINGER_LINGER_MS`).
- [x] **5.2** Mouvement : tenu à l'envers (une fois par séjour), soulagement après une chute
  (`INPUTS_LANDED` : immobile 0,8 s dans les 5 s). Coup frappé et posé : PAS de reconnaisseur
  (leurs seuils ne se lisent que sur l'appareil) ; `jolt.{h,c}` trace chaque secousse
  (`INPUTS_LOG_JOLTS`, 0).
- [x] **5.3** Son d'ambiance : `hearing` pur (plancher de bruit, bruit soudain dit un instant
  après, voix qui retombe et revient, son expliqué par un autre sens ignoré), puis le port
  derrière `APP_AMBIENT_SOUND_ENABLED` (0) : `voice_ambient` (un seul propriétaire du micro),
  `sense_sink_t.handled`, `board_audio_amp_off`.
- [x] **5.4 Simulateur, portes, mutations, revue à froid, journal.**

## Lot 6 — L'attachement, les documents

**Fichiers :** `sys/bond.{h,c}` (neuf), `sys/CMakeLists.txt`, `eyes.h`, `eyes_internal.h`,
`eyes.c`, `mood.c`, `react.c`, `director.c`, `scenes.c`, `display_out.{h,c}`, `app_main.c`,
`constants.h`, `sim_main.c`, `index.html` ; tests `test_bond.c` (neuf), `test_mood.c`,
`test_react.c` ; `GUIDE_COMPANION_DEVICE.md`, `COMPANION_FIRMWARE.md`, `COMPANION_QUALITY.md`.

- [x] **6.1** Mémoire du lien (`sys/bond`, pur) : trois faits (jours de visite, dernier jour,
  jour de la dernière surprise), en jours locaux qui commencent à quatre heures ; deux mémoires
  lues seulement si elles se relisent comme écrites (celle qu'un redémarrage garde, avec
  l'humeur ; le flash, les faits seuls) ; une heure inconnue ne réclame rien. Rituels :
  bonjour à la première visite du jour, retrouvailles après trois jours (joie, ou bouderie d'un
  visage à qui la personne a manqué), bâillement à la tombée de la nuit.
- [x] **6.2** Un nombre donné au visage (`eyes_set_bond`, −1 à 1 : il connaît, il lui manque) qui
  déplace le repos du plaisir et ouvre deux scènes gardées pour quelqu'un qu'il connaît (faire le
  beau, regard tendre) ; une surprise par jour au plus, au hasard, pour quelqu'un qui est là.
- [x] **6.3** Documents, liste des fichiers à indexer, revue à froid d'ensemble, auto-évaluation.

## Reprendre

1. Lire le Journal ci-dessous : les six lots sont terminés (2026-12-18) ; l'entrée « Lot 6
   terminé, et le plan avec lui », la revue d'ensemble qui la suit, les entrées « Banc sur
   l'appareil », puis celles du soir (cinq améliorations, écoute d'ambiance retirée, couleurs,
   revue à froid finale) disent ce qui reste.
2. `pwsh devices/companion/tools/host-test.ps1` doit être vert avant toute reprise.
3. Le micrologiciel `01973b60` est sur l'appareil depuis le 2026-12-18 au soir (vers 23 h 20) :
   les yeux de `59cf1105`, le double tap qui ouvre la conversation (R21), la cadence qui attend
   une seconde de manque (R13), tout toucher qui coupe la voix et le volume réglé en glissant
   (R24), les cinq améliorations du soir (R25 : la lumière qui suit l'humeur, trois réveils, deux
   scènes de repos, faire le mort, la chatouille en demi-tours), l'écoute d'ambiance retirée
   (R19) et les couleurs (R26 : l'encre blanc bleuté, les reflets des yeux, les cœurs rouges à
   reflet). Le coût du dessin est mesuré (qualité R13, § 3.H) sur `59cf1105`. Reste à voir et
   juger entre ses mains : R24, R25, R26 ; à vivre : le lien sur plusieurs jours (R20) ; défauts
   ouverts : R22 (le premier fil WebSocket après un fil LiveKit, sans micro, vu une fois), R23.

## Journal

- 2026-12-18 — Plan écrit. **Ruling :** pas de branche ni de commit (règle du propriétaire sur
  ce dépôt) ; le registre des lots est ce journal, la liste des fichiers neufs
  `.superpowers/sdd/2026-12-18-companion-living-eyes-plan/to_index.txt`. Coût si faux : aucun
  (le propriétaire indexe lui-même).
- 2026-12-18 — **Ruling :** « porté en marchant » et « bercé » sont écartés (spécification § 5) :
  sans batterie l'appareil ne se promène pas. Coût si faux : deux reconnaisseurs à écrire le jour
  où la batterie arrive.
- 2026-12-18 — **Ruling :** ce que seul l'appareil peut trancher (fenêtre unique `0x3C`, code en
  mémoire interne, remplissage par blocs, seuils d'un coup et d'un posé, délai du niveau de voix)
  n'est pas écrit à l'aveugle : les mesures sont préparées (statistiques, banc), la décision
  attend le flash. Le micro d'ambiance est livré éteint (`APP_AMBIENT_SOUND_ENABLED` 0). Coût si
  faux : rien ne régresse, des gains restent à prendre.
- 2026-12-18 — **Lot 1 terminé** (rien de flashé ; dernier micrologiciel construit après la
  revue : `23abf2dd`, non archivé). Portes : 49 fichiers de tests hôte verts (9 656
  vérifications), simulateur construit (aucun import), micrologiciel construit sans
  avertissement. Mutations : 38 mutants, tous tués (2 survivants au premier passage, voir
  ci-dessous). Mesuré sur les films de `test_budget.c` (yeux calculés par seconde, avec l'attente
  contre sans) : repos 46,9 / 70,6 ; sommeil 14,1 / 28,4 ; écoute silencieuse 50,1 / 81,7 ; la
  personne parle 61,5 / 95,1 ; LIA parle 95,0 / 110,5 ; réflexion 47,3 / 76,0 ; lecture 112,3 /
  117,4 ; conversation 74,9 / 98,4. À court de temps (seuil 1 px) : 44,2, 71,0 et 55,3 pour les
  trois films parlés. Un pixel s'écarte de 58 niveaux au plus pendant une attente (108 à court de
  temps). Simulateur vérifié dans un navigateur (mêmes chiffres, bascule avant / après).
- 2026-12-18 — **Découverte (lot 1) :** le point d'écoute respire et se redessine environ 28 fois
  par seconde ; chaque bande rendue préparait les contours des deux yeux, même dans son coin.
  Sans correction, les images retenues auraient payé la préparation quand même (le banc d'analyse
  ne jouait pas le point). Corrigé dans le moteur : une bande qu'aucun œil n'atteint ne calcule
  rien (`eyes_shape_reaches`), compté par `eyes_outlines_built`, tenu par
  `a_band_the_face_cannot_reach_costs_no_outline` et par le budget.
- 2026-12-18 — **Ruling :** une seule porte pour un écran, `present_frame` (le plan disait
  `present_due`) : elle lit les rectangles du visage, mesure, décide et dit au visage ce qui est
  à l'écran. Dit à un autre moment, les pixels d'un changement jamais envoyé resteraient sur la
  dalle ; trois écrans (tâche, simulateur, tests) ne peuvent plus diverger là-dessus. Coût si
  faux : aucun (la règle `present_plan` reste testée seule).
- 2026-12-18 — **Ruling :** pas de retard du niveau de voix (`level_delay` écrit, testé, puis
  supprimé). Le niveau est mesuré quand une trame est remise au haut-parleur, dont l'anneau I2S
  (6 tampons de 240 trames à 16 kHz : 15 ms chacun, 90 ms en tout) la joue 15 à 90 ms plus tard
  selon l'arrivée de la voix : ce n'est pas une constante. Lus à chaque image, les yeux sont un
  peu en avance sur le son, jamais en retard ; une image en avance passe inaperçue bien plus
  longtemps qu'une image en retard (UIT-R BT.1359 : environ 125 ms contre 45 ms). Un retard fixe
  de 50 ms pouvait les mettre en retard. Coût si faux : des yeux qui s'ouvrent avant la syllabe ;
  à juger sur l'appareil (qualité R14), la ligne à retard se réécrit en une heure.
- 2026-12-18 — **Ruling :** le banc `load_probe` ne « force » aucun visage (le plan le disait) :
  il joue déjà les états d'une session ; il donne maintenant ses niveaux synthétiques par la
  source, à chaque image comme une session, et rend la source qu'il a prise. Coût si faux : aucun.
- 2026-12-18 — **Trou de test fermé (lot 1) :** rien ne fixait quel ressort pilote quoi (les deux
  mutants survivants : les paupières sur le ressort de la forme, la pesanteur sur celui du
  mouvement). Ajoutés : `each_spring_of_an_eye_drives_what_its_name_says` (deux visages jumeaux,
  un seul réglage changé) et, dans `upright_again_the_eyes_go_quickly_back_to_their_place`, le
  poids d'une bille (au moins cinq images pour revenir, un à deux pixels de dépassement).
- 2026-12-18 — **Reste à prouver sur l'appareil (lot 1) :** la part du cœur 1 rendue par
  l'attente (banc `APP_T12_LOAD_PROBE`, qualité § 3.H), l'invisibilité du demi-pixel, le seuil
  serré sous une session LiveKit, le coût de la mesure, la pile de la tâche de dessin
  (`stack_left`). Rien n'en dépend pour les lots suivants.
- 2026-12-18 — **Lot 2 terminé** (rien de flashé ; micrologiciel construit après la revue :
  `bb2649ac`, 3 066 480 octets, non archivé). Portes : 51 fichiers de tests hôte verts (10 238
  vérifications), simulateur construit (aucun import) et regardé dans un navigateur (les quatre
  visages du repos, les cinq scènes neuves, le panneau d'humeur), micrologiciel construit sans
  avertissement. Mutations : 51 mutants, tous tués (7 survivants au premier passage, voir
  ci-dessous). Budget : le repos passe de 46,9 à 49,0 yeux calculés par seconde (73,2 sans
  l'attente), sous son plafond ; les films de conversation sont inchangés au chiffre près.
- 2026-12-18 — **Trous de test fermés (lot 2) :** les sept mutants survivants. Ajoutés :
  `only_at_rest_does_a_mood_show` (deux visages jumeaux que seule l'humeur sépare jouent le même
  film image pour image dans chaque état, à travers un secouement : visage, regard, clignements,
  souffle), `a_lively_face_breathes_faster`, `a_mood_is_within_its_bounds_the_instant_something_is_felt`,
  `the_mood_a_gesture_finds_answers_it`, `a_shake_is_rougher_than_a_twirl`, et la garde « toute
  scène d'humeur est jouée par une humeur au moins ». Le septième survivant était une
  vérification faite deux fois : l'heure n'a plus qu'une porte (`eyes_set_hour`), `day_of` s'y fie.
- 2026-12-18 — **Découverte (lot 2) :** dans son humeur la plus vive le repos coûte plus que dans
  son humeur de repos (plus de clignements, de regards, de scènes) : 56,3 yeux par seconde contre
  49,0. Le budget ne jouait que l'humeur de repos. Ajouté : le film `FILM_LIVELY` et son plafond.
- 2026-12-18 — **Ruling :** en conversation un toucher cède la parole (`EYES_SCENE_YIELD`, un
  hochement par-dessus le visage de l'état), rien n'est ressenti ni compté ; ce qui remue
  l'appareil (secouer, tomber) se voit toujours. Trois tests d'origine suivent la règle. Coût si
  faux : plus de clin d'œil ni de cœurs pendant une conversation ; une colonne (`touch`) de la
  table des stimuli les rend.
- 2026-12-18 — **Ruling :** poussé à la colère, le visage boude des minutes au lieu de pardonner
  en six secondes (test d'origine `taps_on_an_eye_wink_then_annoy_then_anger` changé) : c'est
  l'humeur qui garde la trace, plus une minuterie ; trois caresses le réconcilient. Coût si faux :
  une bouderie jugée trop longue ; deux valeurs (`EYES_MOOD_PLEASURE_SETTLE_MS`, ce que pèse un
  coup dans `k_stimuli`).
- 2026-12-18 — **Ruling :** l'humeur trouvée choisit la réponse, puis le stimulus est ressenti
  (jamais l'inverse : le coup qui fait basculer reçoit encore la réponse d'avant). L'allure et
  l'ampleur tirées valent pour les scènes de repos seules ; une réponse à un geste et le visage
  d'un état sont joués tels qu'écrits. Les visages de l'humeur ne sont jamais ceux d'un état
  (ni le triste de l'erreur, ni l'attentif de l'écoute). Coût si faux : aucun de structure.
- 2026-12-18 — **Ruling :** le repos, les temps de retour et l'amplitude du jour de l'humeur sont
  des champs de `eyes_config_t` (les tests et le simulateur les règlent) ; les seuils des visages
  et les parts d'allure sont lus dans `constants.h` par `mood.c` et `director.c` (personne ne les
  règle en marche). Coût si faux : un champ à ajouter le jour où un écran veut les régler.
- 2026-12-18 — **Reste à juger sur l'appareil (lot 2) :** qualité R15 (la durée d'une bouderie,
  les visages du repos lus sur la dalle, les scènes neuves). Rien n'en dépend pour la suite.
- 2026-12-18 — **Lot 3 terminé** (rien de flashé ; micrologiciel construit après la revue :
  `c4000d95`, 3 070 448 octets, non archivé). Portes : 52 fichiers de tests hôte verts (10 515
  vérifications), simulateur construit (aucun import) et regardé dans un navigateur (cache-cache,
  le tour par-derrière, l'atterrissage, une notice qui arrive pendant que les yeux sont sous
  l'écran), micrologiciel construit sans avertissement. Mutations : 85 mutants, tous tués (4
  survivants au premier passage, voir ci-dessous). Budget (yeux calculés par seconde, avec
  l'attente) : repos 54,0 (49,0 avant), humeur vive 65,2 (56,3), sommeil 14,6 ; conversation :
  écoute silencieuse 51,1, la personne parle 61,9, LIA parle 96,0, réflexion 47,4, lecture 113,5,
  conversation 75,2, soit +0,1 à +1,2 sous des plafonds inchangés.
- 2026-12-18 — **Ruling :** deux bandes (haut, bas) au lieu de deux rectangles
  (`eyes_set_occupied(top_px, bottom_px)`, le plan disait des zones) : la paire d'yeux tient
  presque toute la largeur, un rectangle dans un coin lui retirait la bande entière de toute
  façon. L'écran les dit à chaque image par une seule porte (`present_occupied` : le point où que
  sa promenade le mène, l'horloge, une notice, plus `DISPLAY_KEEP_OUT_GAP_PX`), la même pour la
  tâche de dessin, le simulateur et les tests. Coût si faux : un calque étroit au milieu d'un
  bord priverait les yeux de toute sa rangée ; une zone rectangulaire à écrire ce jour-là.
- 2026-12-18 — **Ruling :** en conversation, ni sursaut de clignement, ni anticipation, ni arc
  (mesuré : 3 à 5 yeux calculés par seconde de plus, la réflexion passait son plafond). Un seul
  critère pour les deux, `eyes_state_converses` ; un visage qui n'est ni au repos ni en
  conversation (fin, erreur, démarrage) les joue. Tenu des deux côtés : même film image pour
  image dans les neuf états de conversation, film différent dans l'état d'erreur. Coût si faux :
  une conversation un peu moins vivante dans le détail ; deux conditions à retirer.
- 2026-12-18 — **Ruling :** les plafonds du repos sont relevés (repos 60, humeur vive 72 yeux par
  seconde), ceux des films de conversation ne bougent pas (décision 9 : ils ne font que
  descendre). Ce que le jeu ajoute au repos : l'étirement visible, la gelée, le sursaut, les
  regards joués, deux scènes de plus.
- 2026-12-18 — **Ruling :** un œil ne garde un côté en place (aplati contre un bord) que s'il y
  est vraiment tombé (`turned_of`, pleinement dès 0,4 g le long de l'écran) ; debout, il change
  autour de son milieu. Tenu par le bas quand il est debout, le visage du repos sautillait à
  chaque sursaut et se confondait avec celui de la parole (1,97 d'écart pour 2 demandés).
- 2026-12-18 — **Ruling :** la profondeur suit la largeur que l'expression DEMANDE aux yeux (un
  ressort), pas leur largeur du moment ; des yeux cachés par une forme (les cœurs) restent où ils
  étaient. Un regard qui sort de l'écran est un lieu, pas un regard : les paupières ne le suivent
  pas, la perspective s'arrête au bord, la portée d'une représentation ne le raccourcit pas.
- 2026-12-18 — **Ruling :** le test d'origine `a_fast_move_of_the_gaze_stretches_the_eyes_along_it`
  (étirement borné à 12 %) est remplacé par trois tests de `test_acting.c` (spécification § 2 et
  décision 7 : un étirement qu'on voit, à surface constante). Les tirages des deux scènes
  curieuses sont renforcés (`CURIOUS_PEEK` 150 → 330, `FOLLOW_FLY` 100 → 280) : avec deux scènes
  de plus, une humeur curieuse ne se distinguait plus assez dans ce qu'elle tire.
- 2026-12-18 — **Découverte (lot 3) :** le tremblement d'une main fait « atterrir » un œil des
  dizaines de fois par minute (chutes de quelques pixels). Sans seuil, chaque atterrissage
  secouait la gelée et coûtait des images. Un atterrissage n'est ressenti qu'au-delà de 450 px/s
  (`LANDING_FELT_FROM`), et ce qui dépasse compte seul : rien ne commence par un saut.
- 2026-12-18 — **Trouvé par la revue à froid, pas par un test (lot 3) :** aucune paroi ne doit
  déplacer les yeux en une image, et la première version en avait deux qui le faisaient. Une
  notice arrivant pendant que les yeux étaient sous l'écran fermait la sortie d'un coup (les yeux
  réapparaissaient en une image) ; une notice qui s'en allait la rouvrait d'un coup (des yeux
  pressés contre elle disparaissaient en une image). Corrigé : trois sorties (côtés, haut, bas),
  chacune se ferme en glissant dès que quelque chose y vient ; un regard est retenu dans sa
  portée tant que sa sortie est fermée (`eyes_stage_look`), donc aucun œil n'est jamais pressé
  contre une paroi qui s'ouvre. Quatre tests (dont deux rejoués rouges d'abord sur l'ancien
  code) ; le cas est réel (facture de fin de session, notice de refus).
- 2026-12-18 — **Erreur corrigée en revue (lot 3) :** le mutant « un regard de conversation est
  joué » avait survécu ; je l'avais d'abord « traité » en retirant la condition, la croyant morte
  (les regards d'une conversation seraient toujours trop petits). Faux : en parole un regard
  atteint 0,29 de la portée pour un seuil de 0,25, et tout état au regard plus large l'aurait
  joué. Condition remise ; le test jumeau règle maintenant le seuil à zéro des deux côtés (« tout
  regard vaut d'être joué »), et la tue. Leçon : un mutant survivant se tue par un test, il ne se
  supprime qu'après avoir prouvé l'équivalence sur la table entière.
- 2026-12-18 — **Trous de test fermés (lot 3) :** les trois autres survivants. Ajoutés ou
  resserrés : `upside_down_an_eye_flattens_against_the_top` (l'œil tenu par le haut), l'avance de
  l'œil qui mène mesurée contre sa borne au pixel et la paire tenue pendant le tour par-derrière,
  une bande « un peu plus d'un tiers » (200 px) à côté de la bande sans fin.
- 2026-12-18 — **Limite connue (lot 3) :** une scène qui sort de l'écran lancée à la main
  (`eyes_play_scene`) dans la seconde qui suit la fin d'une autre rouvre les sorties d'un coup ;
  des yeux encore ramenés par la paroi qui se ferme (un retour au ressort lent) seraient relâchés
  de quelques pixels en une image. Le tirage des scènes de repos ne peut pas le produire (des
  secondes entre deux scènes) ; le simulateur le peut, en cliquant vite.
- 2026-12-18 — **Reste à juger sur l'appareil (lot 3) :** qualité R16 (l'étirement et la gelée
  lus sur la dalle, l'écran vide du cache-cache, les yeux de l'écoute plus écartés d'environ six
  pixels, les yeux qui reposent sous la bande du point quand l'appareil est à l'envers). Rien
  n'en dépend pour la suite.
- 2026-12-18 — **Lot 4 terminé** (rien de flashé ; micrologiciel construit après la revue :
  `34c47bb3`, 3 071 408 octets, non archivé). Portes : 52 fichiers de tests hôte verts (10 995
  vérifications), simulateur construit (aucun import) et regardé dans un navigateur (les trois
  attitudes neuves), micrologiciel construit sans avertissement. Mutations : 69 mutants, tous
  tués (1 survivant au premier passage, tué par un test ; voir ci-dessous). Budget : les six
  films de conversation d'origine sous leurs plafonds inchangés (écoute silencieuse 51,1, la
  personne parle 63,2, LIA parle 96,0, réflexion 47,4, lecture 113,5, conversation 75,7) ; un film
  par famille de consultation (recherche 73,5, calcul 76,0, rangement 85,9, écrire à quelqu'un
  84,1, création 76,5, autre 94,3). Le fil de l'application (`companion_app.c` : l'issue portée
  jusqu'aux yeux, « à toi ») n'a pas de test hôte : relu, compilé, à voir en session (R17).
- 2026-12-18 — **Ruling (lot 4) :** les marques d'une consultation et les signes d'écoute sont des
  mouvements PAR-DESSUS le visage de l'état (`EYES_STEP_OVERLAY`) : une réaction qui prend la
  place du visage coupe aussi le suivi de la voix, et c'est ce visage qui dit ce que fait LIA
  (décision 6). Seul « à toi » prend la place du visage, quand personne ne parle ; c'est le
  visage d'écoute un instant plus tôt, et il s'arrête dès que l'état change (la personne qui
  prend la parole est entendue dès sa première image : test rouge d'abord). Une marque, elle,
  continue par-dessus l'état suivant (mutant survivant tué par
  `a_mark_goes_on_over_the_face_of_the_state_that_follows`).
- 2026-12-18 — **Ruling (lot 4) :** un échec est marqué (spécification, décision 6) par un « non »
  de la tête, jamais par le visage d'erreur (décision 11) ; le visage web, lui, ne marque rien
  sur un échec (ADR-294). Annulé, en attente, inconnu, mot inconnu, pas de mot : rien. Coût si
  faux : une ligne de la table `k_outcomes`.
- 2026-12-18 — **Ruling (lot 4) :** « à toi » repose sur la mesure de l'appareil (la voix de LIA
  telle que jouée, muette depuis `EYES_HAND_OVER_AFTER_MS`), pas sur le « tour fini » des fils :
  Fish (LiveKit) ne dit un échange que lorsque le suivant commence, les trois fils WebSocket le
  disent quand le texte est complet, avant que le son ait fini d'être joué. Une règle pour tous
  les fils, pure, testée. Le délai (1,5 s) est écrit sans session regardée avec lui : plus long
  qu'une pause entre deux phrases et qu'une réponse facile, il est pour qui hésite. Coût si
  faux : un « à toi » pendant une longue pause de LIA, ou trop rare ; une constante (qualité R17).
- 2026-12-18 — **Ruling (lot 4) :** après une consultation, LIA doit sa réponse : les yeux
  réfléchissent jusqu'à ce qu'elle parle (ou leur temps), au lieu du visage attentif qui disait
  « je t'écoute » juste avant qu'elle ne réponde. C'est aussi ce qui empêche un « à toi » entre
  une consultation et sa réponse.
- 2026-12-18 — **Ruling (lot 4) :** le vocabulaire de l'appareil est celui de la porte
  (`ActivityFamily`, `ActivityOutcome`) par une table chacun ; un mot inconnu est « toute autre
  consultation » ou « aucune preuve », jamais deviné. Pas de garde entre les deux dépôts de code
  (une suite Python qui lirait un source C sauterait quand le dossier n'est pas monté) : une
  famille ajoutée côté serveur s'affiche en générique jusqu'à ce que l'appareil l'apprenne.
- 2026-12-18 — **Découverte (lot 4) :** de grands yeux coûtent cher même immobiles (le souffle
  les redessine) : mes premières attitudes « ranger » et « créer » envoyaient jusqu'à 2,9 Mo/s à
  la dalle, plus que LIA qui parle. Redessinées (yeux à la taille du repos, pauses, « créer » qui
  monte au lieu de traverser) : 2,1 et 2,3 Mo/s, sous la lecture. « Créer » regarde droit en
  haut : en haut d'un côté puis de l'autre, c'est réfléchir. Chaque famille a son film et son
  plafond (les trois anciennes n'en avaient pas) ; les plafonds existants ne bougent pas.
- 2026-12-18 — **Ruling (lot 4) :** `eyes_state_converses` n'a plus de `default` (un état ajouté
  ne compile pas tant qu'il n'est pas classé) et un test tient la table état par état ; les
  tests d'une conversation prennent leurs états du moteur (douze aujourd'hui).
- 2026-12-18 — **Lot 5 terminé** (rien de flashé ; micrologiciel construit après la revue :
  `dbb678df`, 3 073 840 octets, non archivé). Portes : 54 fichiers de tests hôte verts (11 438
  vérifications, aucun avertissement), simulateur construit (aucun import, 230 182 octets) et
  regardé dans un navigateur (chiquenaude, câlin, ouf, aux aguets, à l'envers, chatouille :
  mesurés sur l'image puis vus), micrologiciel construit sans avertissement. Mutations : 92
  mutants, tous tués sur l'état final (7 survivants en chemin, chacun tué par un test : une
  caresse après une chatouille, un angle pris pour un retour, les retours d'un toucher comptés
  au suivant, un second appui tenu, deux sur ce qu'un toucher explique, le regard rappelé au
  doigt après un autre regard ; 1 mutant réécrit pour compiler). Budget : inchangé (les quinze
  films sous leurs plafonds, aucun plafond touché). Le port (`voice_ambient.c`, `sense.c`,
  `companion_app.c`, `app_main.c`, `audio.c`) n'a pas de test hôte : relu, compilé, éteint
  (`APP_AMBIENT_SOUND_ENABLED` 0), à prouver sur l'appareil (qualité R18, R19).
- 2026-12-18 — **Revue à froid du lot 5 : six défauts trouvés, corrigés test rouge d'abord pour
  ce qui est pur.** (1) L'ouïe prenait pour une voix TOUT son de plus de 0,7 s qui s'arrêtait
  (le creux était mesuré jusqu'au silence d'après) et toute machine qui monte en un cinquième de
  seconde : une voix est maintenant un son qui retombe ET revient (`follow_swing`), quatre cas
  rouges puis verts. (2) Le micro entend le doigt sur la vitre avant que le tactile le signale :
  un bruit soudain est dit 100 ms après (`HEARING_BANG_HOLD_MS`), retiré si un toucher l'explique
  entre-temps. (3) Une tentative refusée dans le même tour (`lia_client_open` occupé) ne
  repassait pas par « session over » : l'écoute de la pièce, arrêtée avant l'ouverture, ne
  reprenait jamais ; elle reprend maintenant du battement dès que l'écoute est au repos, par la
  seule tâche de l'application. (4) Le pilote du codec allume l'amplificateur à chaque
  ouverture : il serait resté allumé au repos ; `board_audio_amp_off`. (5) Un glissé rapide de
  plus d'un quart de seconde n'était rien (ni caresse ni chiquenaude) : une zone morte entre
  250 et 500 ms pour un glissé sur tout l'écran. (6) `on_input` associait un événement aux yeux
  par une table à initialiseurs désignés : un genre oublié devenait un « tap » en silence ;
  `eyes_event_of` et `is_touch` sont des `switch` sans `default`.
- 2026-12-18 — **Ruling (lot 5) :** un coup frappé sur la table et un appareil posé n'ont PAS de
  reconnaisseur. Leurs seuils (force, durée, axe, repos d'avant) ne se lisent que sur cet
  appareil ; les écrire à l'aveugle aurait donné des sursauts au moindre pas dans la pièce ou
  rien du tout. `jolt.{h,c}` (pur, testé) dit les chiffres de chaque secousse et `sense.c` les
  journalise sous `INPUTS_LOG_JOLTS` (0). Coût si faux : deux gestes manquent jusqu'aux traces
  du propriétaire (cinq minutes ; spécification § 6).
- 2026-12-18 — **Ruling (lot 5) :** une chiquenaude est un glissé DROIT qui n'est pas une
  caresse : plus bref qu'une caresse ou plus rapide que toutes, d'au moins 40 px, dit là où il a
  commencé avec son sens ; les yeux sont projetés dans ce sens (pas vers le doigt). Le test
  d'origine `a_long_fast_swipe_is_not_a_caress_either` (« rien ») est remplacé. Une chatouille
  est un frottement plus rapide que toute caresse avec quatre retours (un retour = un demi-tour
  de plus de 120°, un angle droit n'en est pas un) ; le double tap chatouille toujours. Un appui
  tenu est dit une seconde fois à 4,5 s (`INPUTS_LONG_HOLD`), après les cœurs. Coût si faux : des
  constantes (`INPUTS_FLICK_MIN_MOVE_PX`, `INPUTS_TICKLE_REVERSALS`, `INPUTS_LONG_HOLD_MS`), à
  lire sur de vrais doigts (R18).
- 2026-12-18 — **Ruling (lot 5) :** en conversation, seuls le tap et l'appui tenu coupent la voix
  de LIA (`companion_app_interrupt`, comportement prouvé par le propriétaire au lot T12,
  inchangé) ; tout autre geste n'obtient que le clignement et le signe de tête (« go on »). Le
  guide disait « tout toucher coupe la voix » : corrigé. Coût si faux : le propriétaire veut que
  tout toucher coupe ; une condition dans `on_input`. À lui de dire (question ouverte).
- 2026-12-18 — **Ruling (lot 5) :** « une voix » est ce qu'un niveau peut en dire : un son au-dessus
  du bruit de la pièce qui dure, retombe et revient, après trente secondes de calme. Un chien,
  quatre coups à la porte ou un clavier le sont aussi : l'en-tête et le document de qualité le
  disent. Tous les seuils se comptent depuis le plancher (une pièce bruyante ne sursaute pas du
  même bruit). Coût si faux : des constantes `HEARING_*`, jamais rencontrées avec ce micro (R19).
- 2026-12-18 — **Ruling (lot 5) :** ce que le corps explique n'est pas un son : la tâche des
  capteurs dit à chaque tour que quelque chose est fait à l'appareil (doigt sur la vitre, bouton
  enfoncé, appareil qui n'est pas immobile : `sense_sink_t.handled`), et l'ouïe n'entend rien
  pendant 400 ms. Tenu en main, l'appareil n'entend donc pas la pièce : c'est voulu (les bruits
  de la main ne sont pas des voix). Coût si faux : un bruit de la pièce manqué pendant qu'on
  manipule l'appareil.
- 2026-12-18 — **Ruling (lot 5) :** le micro n'a qu'un propriétaire par construction : la tâche de
  l'application seule démarre et arrête la lecture de la pièce (arrêt, attendu jusqu'à 500 ms,
  avant `lia_client_open` ; reprise du battement quand l'écoute est au repos) ; l'état de l'ouïe
  n'est touché que par la tâche de lecture (drapeaux `fresh`, `explained`). Pas de bail partagé
  avec la capture de session : il n'aurait rendu que déterministe un cas où le micro ne répond
  plus (une lecture de 20 ms qui dure plus de 500 ms), où la session n'aurait pas de son non
  plus. Coût si faux : dans ce cas une session s'ouvre sur un appareil que la lecture ferme
  ensuite ; une erreur le dit au journal.
- 2026-12-18 — **Ruling (lot 5) :** un son ou une voix réveille des yeux endormis d'eux-mêmes (la
  règle du moteur pour tout événement) et remet à zéro leur temps de repos ; la nuit (`SLEEP`)
  et face contre la table, rien. Une télévision allumée ne donne pas « une voix » en continu
  (trente secondes de calme avant d'en redire une), mais ses éclats peuvent tenir les yeux
  éveillés : à juger en vrai (R19).
- 2026-12-18 — **Lot 6 terminé, et le plan avec lui** (rien de flashé ; micrologiciel construit
  après la revue : `59cf1105`, 3 079 168 octets, non archivé ; cette entrée disait d'abord
  `c8f7026a`, qui est l'empreinte du fichier `.bin` : l'appareil et ses rapports de plantage
  disent celle du fichier ELF, comme pour tous les autres identifiants de ce journal). Portes : 55 fichiers de tests
  hôte verts (12 349 vérifications, aucun avertissement), simulateur construit (aucun import,
  231 221 octets) et regardé dans un navigateur (bonjour, faire le beau, regard tendre,
  bouderie : mesurés sur l'image ; retrouvailles, bouderie et clin d'œil du bonjour vus),
  micrologiciel construit sans avertissement, audit des documents sans constat sur ceux du
  compagnon (`task lint:docs:preview` : aucun lien vivant cassé, aucun orphelin). Mutations : 116
  mutants, tous tués sur l'état final (9 survivants en chemin, chacun tué par un test : une
  heure d'avant le temps, une autre mise en page bien signée, des majuscules dans la signature,
  la marque et le drapeau d'humeur de la mémoire, une tape seule qui devait un bonjour, un
  bonjour redit, un bonjour gardé après autre chose, le petit bond du bonjour ; 5 mutants
  réécrits pour compiler ; 1 écarté, invisible sans assainisseur d'adresses : l'arrêt de
  `is_long` à la fin du texte). Budget : inchangé (les quinze films sous leurs plafonds ; les
  deux scènes gardées ne sont jamais tirées par un visage qui ne connaît personne, donc pas par
  les films). Le fil de `app_main.c` (`keep_the_bond`, `recall_the_bond`, le bâillement du soir)
  et de `display_out.c` n'a pas de test hôte : relu, compilé, à vivre sur l'appareil (R20).
- 2026-12-18 — **Revue à froid du lot 6 : cinq défauts trouvés, corrigés.** (1) La surprise du
  jour, demandée à des yeux endormis, était dépensée sans être vue : elle n'est tirée que pour
  des yeux éveillés qui ne jouent rien. (2) Une visite par un bouton était saluée derrière la
  carte d'état ou au début d'une conversation : seuls un toucher ou une prise en main saluent.
  (3) Le drapeau « touché » était lu avant d'être écrit dans une course entre la tâche des
  capteurs et la tâche principale : écrit d'abord. (4) Une écriture en flash qui échoue n'était
  jamais retentée : elle l'est une heure plus tard. (5) La conversion de l'humeur en centièmes
  vivait dans le port, sans test : elle est dans `bond.c` (`bond_mood_pack`), testée, au plus
  proche centième, et ce qui n'est pas un nombre vaut zéro.
- 2026-12-18 — **Revue à froid d'ensemble (les six lots).** Robustesse : toute entrée du moteur,
  des reconnaisseurs et du lien est bornée ou refusée (pas un nombre, hors bornes, horloge
  inconnue ou reculée, mémoire qu'on n'a pas écrite) ; les trois tables qui associaient un genre
  à un autre par position sont des `switch` sans `default`. Sécurité et vie privée : aucun appel
  réseau, aucun jeton, rien dans LIA ; le micro hors session ne donne que des niveaux et reste
  éteint ; le lien ne garde que des comptes et des numéros de jour ; les journaux ne disent que
  des comptes. Performance : les plafonds des films de conversation n'ont pas bougé depuis le
  lot 1 ; le lot 6 ajoute par image une copie de vingt octets et deux drapeaux. Dette : le port
  du son d'ambiance est compilé et éteint, décision écrite (spécification, décision 12 ; R19) ;
  les lanceurs de mutations sont des outils d'analyse hors dépôt, leurs résultats sont ici.
  **Ce qui n'est PAS prouvé** : rien n'a tourné sur l'appareil. Les règles pures le sont sur PC
  (tests, mutants) ; les coûts sur l'appareil sont des projections du banc ; les seuils des
  gestes neufs, de l'ouïe et du lien sont écrits sans une mesure sur cette carte (qualité R13 à
  R20). Trois questions restent au propriétaire : brancher l'appareil pour le flash de mesure ;
  tout toucher doit-il couper la voix en conversation ; les yeux fermés après le redémarrage de
  nuit (le changement du lot 6) lui conviennent-ils.
- 2026-12-18 — **Ruling (lot 6) :** la mémoire du lien vit dans `sys/bond` (la carte des fichiers
  disait `companion_app`) : `app_main` s'en sert que la voix soit compilée ou non, et le garde
  des redémarrages y a déjà ce patron (une mémoire que le redémarrage garde, à l'appelant ; du
  code pur). Coût si faux : aucun (un déplacement).
- 2026-12-18 — **Ruling (lot 6) :** l'humeur n'est gardée que par la mémoire d'un redémarrage ; le
  flash ne garde que les faits (jours, dernier jour, jour de la surprise). La décision 13 de la
  spécification disait les deux « au plus une fois par heure en flash » : une humeur d'une heure
  n'en est pas une (ses axes reviennent au repos en 45 s à 5 min), et après une coupure de
  courant l'heure est inconnue (pas de pile), donc rien à réclamer. Coût si faux : après une
  coupure le visage repart de son repos, comme aujourd'hui.
- 2026-12-18 — **Ruling (lot 6) :** UN nombre est donné au visage (`eyes_set_bond`, −1 à 1) :
  connu × (1 − 2 × manque). Le manque se mesure à ce que le visage connaît de la personne : ma
  première formule (connu − manque) faisait d'un inconnu parti une semaine un visage plus froid
  que celui d'un proche en vacances ; vu en écrivant le test, avant tout code. Ce nombre déplace
  le repos du plaisir (`EYES_MOOD_BOND_SWING`, 0,22 : au plus chaud juste sous le contentement,
  au plus froid au-dessus de la bouderie) et ouvre deux scènes ; la distribution des scènes de
  repos suit d'elle-même (un visage à qui la personne manque soupire et boude, sans règle de
  plus). Coût si faux : des constantes `BOND_*`, écrites sans une seule journée vécue (R20).
- 2026-12-18 — **Ruling (lot 6) :** qui vient est salué AU REPOS seulement, et par un toucher ou
  une prise en main : une visite par un bouton est comptée, pas saluée (elle ouvre une
  conversation, la carte ou un redémarrage, qui ont l'écran) ; une conversation salue d'elle-même
  (`EYES_STIM_GREETED`). Des yeux endormis sont réveillés d'abord, puis saluent (`eyes_t.owed`).
  La salutation prend la place de la réaction au toucher lui-même. Limite connue : la première
  visite du jour faite pendant le démarrage, une conversation ou la carte n'est pas saluée
  ensuite ; la nuit du changement d'heure, deux touchers de part et d'autre de quatre heures
  peuvent compter un jour de trop.
- 2026-12-18 — **Ruling (lot 6) :** le rituel du soir est un bâillement quand le sommeil de la
  nuit commence sur des yeux éveillés (`follow_the_day`, `EYES_SCENE_GOOD_NIGHT` par-dessus
  l'état), jamais à un démarrage. Trouvé en le câblant : après le redémarrage de maintenance de
  quatre heures, les yeux restaient ouverts une minute (le « dernier toucher » vaut zéro au
  démarrage) ; un démarrage que l'appareil fait seul ne vaut plus un toucher
  (`NOBODY_SINCE_MS`). C'est un comportement du lot T12 que je change : au propriétaire de le
  juger. Coût si faux : une ligne.
- 2026-12-18 — **Découverte (lot 6) :** `bond_day_of` calculait « heure − 4 h » avant de regarder
  le signe : un débordement d'entier pour une heure absurde, vu en écrivant le test qui tue un
  mutant survivant (mes entrées « inconnues » ne valaient que −1) et corrigé dans le même pas ;
  les écarts de jours se calculent sur 64 bits.
- 2026-12-18 — **Banc sur l'appareil, micrologiciel `59cf1105` flashé** (13 h 45 à 15 h 10 ; feu
  vert du propriétaire : « appareil branché »). Méthode : deux copies de mesure hors dépôt (l'arbre
  de travail ; le code d'avant, tiré de l'index git par `git checkout-index --prefix`, qui ne
  change rien au dépôt), réglages du gabarit (ni Wi-Fi ni réglages de la personne), sonde de
  charge silencieuse, annonce de démarrage ramenée à 2 s pour qu'elle ne couvre pas les états de
  la sonde, lien rendu inerte dans la copie ; dix-sept captures série, l'ancien code et le
  nouveau en alternance. Résultats, part du dessin sur le cœur 1 :
  - au repos, micrologiciel normal et réglages de la personne : 21,1 à 21,8 % avant (deux
    minutes propres), 18,8 à 20,8 % après (quatre) ;
  - sonde, l'encodeur de la capture sur le son de la pièce (trois passages avant, cinq après) :
    la personne parle 32,8 à 34,9 % → 26,5 à 26,9 % ; les deux 33,6 à 34,0 % → 30,7 à 31,9 % ; LIA
    parle 33,6 à 34,6 % → 30,8 à 31,6 % ;
  - sonde corrigée, un encodeur sur une voix synthétique (44 à 48 % du cœur ; deux passages de
    chaque) : sur les 30 s où la personne parle, 28,7 à 29,1 s à 30 images par seconde avant, 0 à
    3,7 s après ; la minute suivante (les deux, puis LIA), 25,7 s avant, 0 après ; la part du
    dessin y est la même (20 à 23 % → 21 à 24 %) : le gain est la cadence, pas la part ;
  - resserrer rend 5 points du cœur (27 % → 21 %), moitié de l'écart entre ses deux bornes : il
    ne bat pas.
  Ce que cela coûte : à côté d'un visage qui garde sa cadence, l'image la plus longue de
  l'encodeur prend 23 à 33 ms au lieu de 21 à 24 (toutes encodées, aucun paquet de l'agent en
  retard) ; la pile de la tâche de dessin a 124 à 128 octets de moins (4 340 restants sur
  8 192), la RAM interne 1,2 Ko de moins au repos, son plus grand bloc 2 Ko de moins (38,9 Ko ;
  plancher à 16). **Ce qui n'est pas tenu :** j'annonçais le dessin à environ 22 % en
  session ; il est à 31 % quand LIA parle (les yeux suivent la voix image par image, rien n'y
  attend) ; le critère « pile pas plus basse qu'avant » ne l'est pas à la lettre. Le lien, lu au
  journal : « none kept » au premier démarrage ; « kept through the restart, the mood with
  them » après un redémarrage par le lien USB ; rien de lu après qu'un autre micrologiciel a
  tourné entre-temps ; la première visite du jour comptée 1 ms après la prise en main qui la
  fait, ses faits en flash 2 ms plus tard. ELF archivé hors dépôt
  (`lia_companion-2026-12-18-59cf1105.elf`).
- 2026-12-18 — **Découverte (banc) : la sonde de charge du dépôt saturait le cœur 1 d'elle-même.**
  Elle faisait tourner l'encodeur de la capture ET un encodeur de synthèse (« une borne
  haute ») : dans une pièce qui n'est pas silencieuse, les deux prenaient tout le cœur et le
  chien de garde redémarrait l'appareil à la deuxième phase, avec le code d'avant comme avec le
  nouveau (mesuré une fois de chaque). Corrigée : un seul encodeur, comme une session, sur la
  voix de synthèse quand la personne parle et sur le silence d'un micro fermé sinon ; la capture
  reçoit une sortie PCM pour ne pas en amener un second (`load_probe.c`). Prouvée sur l'appareil
  (deux passages de chaque code, rien en retard, aucun redémarrage). Les deux plantages du banc
  ont remplacé le rapport de plantage gardé en flash : l'appareil dit désormais à chaque
  démarrage `last crash: task t12_person … build c5f7aa11` (un micrologiciel de mesure, ELF non
  gardé) ; ce n'est pas un plantage du produit. Le rapport remplacé était celui du 17/12, déjà
  diagnostiqué : `task voice_pump, pc 0x4038960e, cause 29 at 0xf4fcf8a9, build 5930172d;
  backtrace: 0x4038960e 0x4038903f 0x4037a1df 0x4037a201 0x4037a35f 0x40379f60 0x4200bcd9
  0x42168706 0x421fe581 0x421695da 0x4216983f 0x4213990e 0x4213b139 0x42021abf 0x42022149
  0x4220e23e`.
- 2026-12-18 — **Découverte (banc), cause non trouvée : des lignes de recensement se perdent sur
  la console.** Presque toujours celles de la première phase et de la dernière, rarement celles
  des deux autres ; avec les deux codes ; avec deux façons de lire le port (lecture bornée à
  0,2 s, lecture bloquante) ; que le recensement suive les chiffres de la phase ou les précède.
  Ce n'est donc ni la lecture côté PC ni une rafale. Écarté par le code du SDK : le verrou du
  journal (10 ms par ligne, or les lignes suivantes gardent leur heure). Non poursuivi : c'est
  une limite de l'instrument, dite en tête de `load_probe.c` et dans le document de qualité
  (§ 3.H : lancer la sonde deux fois) ; les lignes `main: display:` ne se sont jamais perdues.
- 2026-12-18 — **Ruling (banc) :** un identifiant de micrologiciel est le début de l'empreinte de
  son fichier ELF, celle que l'appareil dit au démarrage et dans ses rapports de plantage. La
  correction de la sonde et deux commentaires de `constants.h` n'ont pas changé le binaire (la
  sonde n'est pas liée dans le micrologiciel normal) : reconstruit à 15 h 06, même empreinte.
  Coût si faux : aucun.
- 2026-12-18 — **Ce qui reste après le banc.** Rien n'est jugé à l'œil sur la dalle (une attente
  d'un demi-pixel, d'un pixel quand le cœur manque de temps ; l'étirement, la gelée, les scènes
  neuves) ; aucune session facturée n'a tourné avec ce micrologiciel (R14, R17) ; les gestes
  neufs n'ont pas été faits (le journal du banc ne montre que des tapes et des prises en main) ;
  le lien n'a vécu qu'une visite. Questions au propriétaire, inchangées : tout toucher doit-il
  couper la voix en conversation ; les yeux fermés après le redémarrage de nuit ; cinq minutes
  de traces de secousses pour les seuils du coup sur la table et de la pose ; la preuve du micro
  d'ambiance avant de l'allumer.
- 2026-12-18 — **Essais du propriétaire sur `59cf1105` (15 h 42 à 15 h 50), lus au journal série.**
  Avant eux, avec son accord : le rapport de plantage du banc effacé (la partition `coredump`
  seule, 0xc20000, 256 Ko) ; plus de ligne `last crash` ; le lien relu après ce redémarrage
  (« 1 days together (kept through the restart, the mood with them) »). Gestes au repos, tous
  reconnus : tapes, caresse, deux chiquenaudes (160 et 190 ms, 303 et 313 px), chatouille,
  deux appuis tenus (`long_press` puis `long_hold` 3,8 s plus tard), tenu à l'envers (4 s après
  la posture), face contre la table et retour, cinq secousses, neuf tapes de suite. Deux
  lectures à revoir : (1) sa première chatouille (3,4 s, 2 678 px, donc 781 px/s en moyenne)
  est lue comme une caresse, la seconde (1 397 px/s) comme une chatouille : le seuil « plus vite
  que toute caresse » (900 px/s) est au-dessus d'un geste naturel ; (2) ses caresses rapides
  (toute la hauteur en 0,3 à 0,4 s, plus de 1 100 px/s) sont lues comme des chiquenaudes.
  Session facturée, fil agent Fish, 138 s : 9 tours, 2 consultations (200 ; 1,9 s et 1,3 s côté
  LIA), une tape coupe la voix (« the voice cut short »), le fournisseur ferme proprement
  (`session over … : 1`, notice 2), 133 s d'écoute. **La cadence en vraie session ne montre pas
  le gain du banc :** 471 images à 30 images par seconde en 138 s (16 s, 11 % du temps) : 189 à
  l'ouverture, 0 la minute du milieu (deux consultations et une tape dedans), 282 la dernière
  minute, où il touche six fois en dix secondes ; le dessin à 25-35 % du cœur 1 (31 % en
  moyenne ; 30-37 % le 17/12), l'encodeur à 25-35 %, 31 à 44 % du cœur libre, visage resserré
  64 % du temps. Ce qui déclenche les passages (l'ouverture ? les touchers ?) n'est pas prouvé.
  Autres faits : en session la tâche des capteurs est en retard sur 10 % de ses tours (cœur 0
  occupé par la voix), les gestes restent reconnus ; après la session, le plus grand bloc de RAM
  interne reste à 31,7 Ko (qualité R4, connu). Ce qu'il a VU reste à lui demander.
- 2026-12-18 — **Ruling (essais) :** deux lignes de journal ajoutées pour trancher par des faits
  (`3596e929`, construit sans avertissement, PAS flashé : son feu vert d'abord) : chaque
  changement de cadence dit ce que le cœur avait de libre, la part du dessin, l'état et la
  réaction du visage (`display: rate to …`) ; les chiffres d'un toucher disent ses demi-tours
  (`… turns back`). Coût si faux : deux lignes rares au journal.
- 2026-12-18 — **Ce qui fait tomber la cadence, lu sur sept sessions avec `3596e929`** (flashé à
  16 h 06, son accord ; il a dit « oui tout est ok » de ce qu'il avait vu, sans détail). Sur le fil
  agent Fish (4 sessions, 145 s) : cinq passages à 30 images par seconde, chacun déclenché par
  UNE fenêtre d'une demi-seconde où le dessin prend à lui seul 36 à 46 % du cœur, à un
  changement de visage : l'ouverture (état 3, 41 %), les premiers mots après une consultation
  (état 12, 46 %), l'au revoir deux fois (état 13, réaction 34, 41 et 45 %), une fois pendant
  qu'il parle (état 3, 36 %) ; le cœur avait alors 11 à 15 % de libre, et retrouve 47 à 92 % à la
  fenêtre de retour. Jamais un manque qui dure : la règle (moins de 15 % libre sur une fenêtre,
  puis trois secondes au moins) répond à un pic. Sur le fil ElevenLabs (WebSocket, 2 sessions,
  407 s) : un seul passage ; le micro y est pompé (12 % du cœur), pas encodé en Opus à côté du
  dessin (25-35 %), et le cœur 1 garde la moitié de son temps. Proposition à lui faire, la règle
  étant la sienne du 17/12 : ne ralentir qu'à la DEUXIÈME fenêtre courte de suite. Deux
  découvertes hors du chantier, dites dans le document de qualité : la première session
  WebSocket après une session LiveKit n'a reçu aucun son du micro (« Connexion perdue » en une
  seconde, R22) ; une requête sur une connexion gardée et morte n'est pas renvoyée sur une
  neuve (R23) : j'avais affirmé à tort que cela reviendrait à chaque session espacée, il mettait
  à jour l'agent vocal à ce moment-là.
- 2026-12-18 — **Le double tap qui ouvre la conversation (sa demande, 16 h 01 ; accord 16 h 12 avec
  la limite proposée).** `inputs/knock` (pur) : un double tap dont la première tape se pose sur
  une vitre laissée tranquille deux secondes (`INPUTS_KNOCK_CALM_MS`), comptées depuis le
  dernier lever du doigt ; `LISTEN_EV_KNOCK` dans le cycle de l'écoute : ouvre au repos, ne fait
  rien dans toute autre phase (ne ferme jamais) ; `app_main` le demande à la tâche principale
  comme BOOT, et les yeux répondent à cela, pas au double tap. TDD : les tests écrits d'abord
  (échec de construction, puis 7 échecs sur l'événement déclaré sans être traité), 17 mutants
  tous tués (un réécrit pour compiler) ; 56 fichiers de tests hôte verts, 12 389 vérifications,
  aucun avertissement ; micrologiciel `7f764c23` construit sans avertissement, FLASHÉ à 16 h 41
  (appareil au repos vérifié avant), démarrage propre ; ELF archivé. **Limite dite :** deux
  tapes rapprochées qui COMMENCENT un jeu sont un appel comme un autre et ouvrent une session
  facturée ; la règle ne protège que le milieu d'un jeu (j'avais écrit « un tapotement de jeu
  reste un jeu », plus que ce qu'elle tient). **Ruling :** « knock » est le toc-toc sur
  l'ÉCRAN ; le coup frappé sur la table de `jolt.h` reste sans reconnaisseur, et les documents
  disent toujours lequel. Coût si faux : un renommage.
- 2026-12-18 — **Le toc-toc vu sur l'appareil, entre ses mains (`7f764c23`).** Deux toc-toc ont
  ouvert une conversation (l'un sur un visage endormi, que la première tape réveille ; écoute
  prête 3,3 s après) ; trois doubles taps n'ont rien ouvert : un pendant une conversation, qui
  est restée ouverte, deux moins d'une seconde après une chiquenaude. Le troisième essai après
  2,5 s de calme a ouvert, comme la règle le dit.
- 2026-12-18 — **La cadence attend une seconde de manque (sa décision : « ok », 17 h 00).** La
  cadence ne tombe à 30 images par seconde que si le cœur est resté sous son seuil pendant
  `DISPLAY_CADENCE_SLOW_AFTER_MS` (1 000 ms) d'affilée ; une fenêtre avec de la marge remet le
  compte à zéro, une lecture absurde ne compte ni n'efface, le compte repart après chaque
  retour à la pleine cadence ; resserrer reste immédiat. La règle d'avant était la sienne du
  17/12 (une seule fenêtre de 0,5 s) : changée sur ses sept sessions lues, où chaque passage
  venait d'un pic d'une demi-seconde. TDD : huit tests en échec sur la règle ancienne (96
  vérifications), 13 mutants tous tués ; 56 fichiers de tests hôte verts, 12 504 vérifications,
  aucun avertissement ; micrologiciel `854b63b4` construit sans avertissement, FLASHÉ à 17 h 17
  (appareil au repos vérifié avant), ELF archivé. **Non prouvé :** ce qu'il reste de passages à
  30 images par seconde en session sur le fil agent Fish (une session de contrôle le dira : les
  lignes `slow=` et `display: rate to …`). Le chien de garde attend huit secondes : une seconde
  de réaction au lieu d'une demie ne l'approche pas, mais aucun manque DURABLE n'a été rejoué
  sur l'appareil avec cette règle (le banc à un encodeur n'en produit pas). Coût si faux : une
  constante (0 rend l'ancienne règle, testé).
- 2026-12-18 — **Session de contrôle sur `854b63b4` (17 h 20, fil agent Fish, ouverte par un
  toc-toc) : 157 s, neuf consultations, AUCUNE image à 30 images par seconde** (`slow=0` et
  `changes=0` à chaque minute, aucune ligne `display: rate to …`), là où les cinq sessions
  précédentes sur ce fil comptaient dix passages en 283 s. Le cœur 1 est aussi chargé qu'avant
  (32 à 43 % libre par tranche de 15 s, dessin 31 à 37 %, encodeur 23 à 35 %) : ce sont bien
  les pics d'une demi-seconde qui déclenchaient la règle. Visage resserré 1 041, 2 203 et
  2 354 images par minute ; une image en retard (16,8 ms) ; aucun redémarrage. Le fournisseur
  a fermé la session (`session over … : 1`). Une chatouille après elle, reconnue (1 343 px/s,
  8 demi-tours). Reste non prouvé : la règle sous un manque qui dure (aucun rencontré).
- 2026-12-18 — **Ses décisions de 17 h 32.** (1) Tout toucher coupe la voix en conversation :
  « oui ». (2) Les yeux fermés après le redémarrage de nuit lui conviennent : « oui » (le
  changement du lot 6, `NOBODY_SINCE_MS`, est donc confirmé). (3) Le micro d'ambiance : il
  craint son coût (« ressource et batterie ») et demande s'il peut devenir une option du menu
  d'état. Réponse donnée : faisable, éteinte par défaut et mémorisée ; déconseillé tout de
  suite, le port n'ayant jamais tourné sur l'appareil (R19) et le passage du micro d'un usage à
  l'autre étant déjà fragile (R22) ; ordre proposé : comprendre R22, prouver l'écoute et mesurer
  son coût avec l'interrupteur de développement, puis l'option. Pas encore sa décision.
  (4) « Améliorer un peu la barre de volume » : l'écran est petit, ses doigts sont gros.
- 2026-12-18 — **Tout toucher coupe la voix ; le volume se règle en glissant n'importe où
  (`a0f17675`, FLASHÉ à 17 h 58, appareil au repos vérifié avant ; ELF archivé).** La voix : un
  doigt qui se pose sur les yeux pendant que LIA parle la coupe à l'instant où il se pose,
  quel que soit le geste (avant : la tape au lever du doigt, l'appui tenu à 0,7 s) ; la carte
  d'état est exclue, on y règle le volume pendant que LIA parle (`on_finger`, port, sans test
  hôte). Le volume : son journal disait le défaut (quatorze glissements et trois rappels de la
  carte pour passer de 75 à 60 % ; une zone tactile à 3 mm de la ligne de la barre ; un toucher
  à côté ne retenait pas la carte). Désormais la barre n'est plus visée : un doigt qui glisse
  de côté n'importe où sur la carte déplace le volume, la longueur de la barre valant toute la
  plage ; un doigt qui ne bouge pas ne change rien ; au-delà d'une extrémité le chemin n'est
  pas dû au retour ; les petits déplacements s'additionnent ; tout doigt sur la carte la
  retient, une tape lui rend tout son temps ; barre plus épaisse (14 px, bouton de 36 px).
  `touch_slop_px` et sa constante sont supprimés. TDD : neuf tests en échec sur l'ancien
  comportement (28 vérifications), 18 mutants tous tués (un survivant en chemin, tué par le
  test de la tape qui rend son temps à la carte) ; 56 fichiers de tests hôte verts, 12 541
  vérifications, aucun avertissement ; simulateur construit et REGARDÉ : la carte avec sa barre
  épaisse, puis un glissement sur les lignes du haut, loin de la barre, qui fait passer le
  volume de 60 à 20 % ; micrologiciel construit sans avertissement. **Non prouvé :** entre ses
  mains (qualité R24). Coût si faux : la sensibilité est une division par la longueur de la
  barre, le pas une constante.
- 2026-12-18 — **Sa décision de 20 h 27 : l'écoute d'ambiance n'est pas voulue** (« je trouve
  finalement que cela n'apporte rien d'intéressant »), après le rappel de ce qu'elle apporte
  (deux réactions : sursaut à un bruit, « il y a quelqu'un ? » à une voix), de son coût estimé
  (environ 1 % d'un cœur, non mesuré ; le codec audio alimenté au repos, 14 mW au plus selon sa
  fiche) et de son risque (un troisième usage du micro, R22). La décision 12 de la
  spécification (port compilé, éteint, à prouver) n'a donc plus d'objet : le code est mort au
  sens du dépôt (à retirer à la revue finale, avec son accord, une copie gardée hors dépôt). Il
  demande à la place quelques améliorations visuelles sans surcoût, puis la revue à froid et
  la consolidation des documents.
- 2026-12-18 — **Ses décisions de 20 h 40 : les cinq améliorations proposées** (« c'est très
  bien, on fait »), la suppression du code de l'écoute d'ambiance (copie gardée hors dépôt), et
  une question : « un petit reflet en haut à droite des yeux. D'autres idées ? ». Réponse
  donnée : faisable si le corps de l'œil devient un blanc très légèrement adouci (un reflet ne
  peut pas être plus blanc que le blanc), montré d'abord dans le simulateur ; autres idées sans
  coût : teinte selon l'humeur, cœurs roses, étincelle de joie. Pas encore son choix.
- 2026-12-18 — **Les cinq améliorations (`0287182c`, FLASHÉ vers 21 h 35, appareil au repos
  vérifié avant ; ELF archivé).** (1) La lumière suit l'humeur au repos (`brightness_face`, une
  règle pour l'appareil et le simulateur) : jusqu'à 8 points de plus pour un visage content,
  autant de moins pour un visage boudeur ou fatigué (les deux s'additionnent ; un visage vif ne
  brille pas plus pour autant), 12 de plus tant qu'il est surpris ou en sursaut ; jamais
  au-dessus du plafond, un visage boudeur assombri jamais éteint ; l'écoute et le sommeil
  gardent leurs niveaux. Le journal dit le moment, plus chaque point. (2) Trois réveils, aussi
  longs que celui qu'ils remplacent (1,4 s) : étirement et deux clignements ; un œil d'abord,
  puis l'autre, pour un visage boudeur ou fatigué (même règle que son visage au repos,
  `eyes_mood_face`) ; grands yeux d'un coup quand l'appareil est secoué, soulevé, lâché ou
  tourné. Hors repos, le réveil ordinaire. (3) Deux scènes de repos : « le regard au loin »
  (5,75 s, presque toutes immobiles : la pose ne coûte rien à l'affichage), d'un visage calme ;
  « un œil sur son voyant », le coin haut droit où est le point, d'un visage curieux. (4) Faire
  le mort : secoué de nouveau dans la mémoire des réactions (4 s), ou l'une des deux réponses à
  l'atterrissage après une chute, jamais deux fois de suite ; une croix par œil, immobile, deux
  secondes, puis un œil s'ouvre. Une réponse « gag » (`GAG`) n'est jouée qu'au repos : en
  conversation, la réponse suivante (le vertige, le soupir). Nouvelle forme `EYES_SPRITE_CROSS`
  (deux barres à bouts ronds, aussi large qu'un œil ; 9 Ko de masques en plus, en PSRAM).
  (5) La chatouille comptée en demi-tours : quatre, à un et demi par seconde depuis que le
  doigt s'est posé, quelle que soit la vitesse. TDD (chaque test vu en échec), 64 mutants tous
  tués (quatre réécrits pour compiler), suite hôte 56 fichiers, 13 067 vérifications, aucun
  avertissement ; budget : repos 54,3 contours/s (plafond 60), humeur vive 63,0 (72), les films
  de conversation inchangés ; micrologiciel construit sans avertissement. **Règles prises en
  chemin :** (a) un doigt qui tremble sur place fait aussi des demi-tours (deux tests d'appui
  long l'ont attrapé) : une chatouille doit avoir quitté la tolérance d'un tapotement, comme
  l'appui long l'exige à l'inverse ; (b) défaut préexistant corrigé dans la même fonction : un
  cercle tracé après une chatouille, dans le même toucher, était annoncé en plus (contrat « un
  geste par toucher ») ; (c) deux tests disaient caresse un frottement à trois allers-retours
  par seconde : sous la règle approuvée c'est une chatouille, ils sont ralentis pour garder leur
  objet (« jamais un cercle ») et le frottement rapide est testé comme chatouille ; (d) la nuit,
  l'application réveille les yeux par un changement d'état, pas par l'évènement : secoué la
  nuit, il se réveille grognon, pas en sursaut. **Non prouvé :** entre ses mains (qualité R25),
  ni regardé dans le simulateur à cette heure.
- 2026-12-18 — **L'outil de lecture série redémarrait l'appareil** (contrairement à ce qui
  avait été noté plus tôt dans la journée). Constaté en vérifiant l'appareil au repos avant le
  flash : de deux lectures enchaînées, la seconde commençait par un démarrage complet (raison
  11, aucun plantage enregistré). Cause : le port USB série remet la puce à zéro quand RTS est
  levé sans DTR, et pyserial ouvre un port en levant les deux, l'un après l'autre. Correction
  dans `tools/serial_capture.py` : le port s'ouvre lignes baissées. Prouvé : la même paire de
  lectures montre ensuite un temps de fonctionnement continu (66 s, puis « start survived its
  first 120 s »). Conséquence : jusque-là, une vérification « au repos » pouvait couper une
  conversation. Piège ajouté au guide.
- 2026-12-18 — **L'écoute d'ambiance retirée** (son accord de 20 h 40). Copie complète des sources
  du compagnon hors dépôt avant (dossier de sauvegardes du poste,
  `companion/src-before-ambient-removal-2026-12-18`, 300 fichiers, sans le fichier des réglages
  de la personne). Supprimés (jamais indexés) :
  `inputs/hearing.{h,c}`, `tests/host/test_hearing.c`, `voice_link/voice_ambient.{h,c}`.
  Retirés : `INPUTS_SOUND`/`INPUTS_VOICE` et leurs noms, `EYES_EV_SOUND`/`EYES_EV_VOICE`, les
  stimuli `BANG`/`VOICE` et la scène `PERK_UP` (le sursaut reste, à la prise en main), le rappel
  `sense_sink_t.handled` et ses trois appels, `companion_app_sensed`, la lecture de la pièce de
  l'application (l'ouverture et le battement redeviennent ceux d'avant), `board_audio_amp_off`
  (le fait appris sur le pilote reste écrit dans l'en-tête), `APP_AMBIENT_SOUND_ENABLED`,
  `HEARING_*`, `VOICE_AMBIENT_*`, la dépendance de l'application à `inputs`, les libellés du
  simulateur. Spécification (décision 12 et décision 1 du propriétaire), qualité (R19 retirée,
  R22 corrigée), micrologiciel et guide mis à jour. Suite hôte 55 fichiers, 12 975
  vérifications, verte ; micrologiciel construit sans avertissement (336 octets de moins).
- 2026-12-18 — **Les couleurs du visage, à sa demande.** Sur une maquette faite de l'image
  réelle du simulateur (aujourd'hui, gris clair, blanc bleuté, blanc chaud), il choisit le
  **blanc bleuté** (22 h 30) ; puis, en cours de travail : « les deux cœurs affichés doivent
  être rouges avec petit reflet blanc sur chaque cœur » (22 h 42). Fait : l'encre du visage
  (`frame_plan_build_palette` prend une encre ; `DISPLAY_INK_*` 0,80 / 0,87 / 1,0 : le bleu à
  son plein, la couleur qui s'use la première sur un AMOLED ne travaille pas plus que pour le
  blanc), et une couche pure `display_out/layer_colour` dessinée après la conversion, comme le
  point : les cœurs rouges (`DISPLAY_HEART_*`) aussi loin que leur masque est éclairé, puis les
  reflets, un petit disque du blanc de la dalle, en haut à droite de chaque œil et sur le lobe
  droit de chaque cœur (tourné et grandi avec lui). Le moteur publie ses formes
  (`eyes_shapes`, à côté de `eyes_pose`). **Règles prises :** (a) vu dans le simulateur : un
  reflet placé d'après la boîte de l'œil était coupé en demi-disque par une paupière
  plissée ; il se place désormais sur la colonne éclairée de l'œil (`eyes_shape_column`, la
  fonction publique de la forme), à un quart de la hauteur éclairée sous son bord, son rayon
  pris de la demi-hauteur éclairée : une paupière l'emmène, plus petit ; (b) les cœurs ne
  paraissent que les yeux cachés : on les colore d'après leur portée, sans échantillonner leur
  masque une seconde fois ; ce qui est éclairé au-delà garde l'encre (testé) ; (c) sans
  masques, le moteur ne dessine aucune forme : la couche ne colore alors rien plutôt que
  d'estimer une portée ; (d) la carte d'état et les messages partagent l'encre (une seule
  table) : vérifié lisible dans le simulateur. TDD (chaque test vu en échec, les cœurs contre
  une fonction coupée), suite hôte 56 fichiers verte ; regardé dans le simulateur : repos,
  joie, rêverie, soupçon, regard de côté, amour (trois instants), retrouvailles, bâillement,
  agacement, la carte. **Non prouvé :** sur la dalle (qualité R26).
- 2026-12-18 — **Revue à froid de la soirée, mutations, flash final (`01973b60`, FLASHÉ vers
  23 h 20, appareil au repos vérifié avant avec l'outil corrigé ; ELF archivé ; démarrage lu :
  aucun plantage enregistré, réglages de la personne, lien conservé, réseau et LIA en 13 s).**
  Relus fichier par fichier : la lumière, le branchement de l'affichage, la frappe à l'écran, le
  passage de l'application, la cadence, les réveils, les gags, la chatouille, l'encre, la couche
  de couleur. Constats corrigés : un commentaire de `send_rect` cassé par un remplacement
  automatique ; la documentation du champ `glad` (la somme humeur et fatigue peut passer -1, la
  règle la borne) ; les cœurs testaient la distance avant la couverture (ordre inversé : le noir
  n'est plus calculé) ; la branche « sans masques » estimait une portée pour un cas qui
  n'existe pas (elle ne colore plus rien) ; un test manquait (ce qui est éclairé au-delà de la
  portée d'un cœur garde l'encre). Mutations : cinq améliorations 64/64 tués (quatre réécrits
  pour compiler) ; couleur 26/27 tués, deux tests ajoutés pour cela (le bord d'un reflet reste,
  couleur par couleur, entre l'encre et le blanc ; la lumière d'un reflet fait l'aire de son
  disque, ce qui fixe la convention d'anticrénelage), le survivant restant est équivalent (le
  blanc à couverture nulle est noir). **L'outil série, deuxième temps :** ouvert lignes baissées,
  la capture d'un démarrage demandé (`--reset`) perdait tout le démarrage sauf ses dernières
  lignes (7 sur ~110) ; avec `--reset`, il s'ouvre donc comme esptool (le démarrage entier est
  lu, 107 lignes), sans `--reset` lignes baissées (deux lectures d'affilée : temps de
  fonctionnement continu). **Erreurs de ma part, dites au propriétaire :** un motif de
  suppression a effacé, dans `.playwright-mcp`, les traces automatiques (instantanés de page,
  journaux de console) d'autres sessions depuis le 4 décembre, les captures d'écran restant
  intactes ; deux commandes ont lancé par erreur un interpréteur Python interactif (rien écrit,
  arrêtées). **Portes finales :** suite hôte 56 fichiers, 13 135 vérifications, aucun
  avertissement (budgets de repos inchangés : 54,3 et 63,0 contours/s) ; micrologiciel sans
  avertissement ; contrôle des documents vert (aucun lien cassé ni chemin périmé vivant, aucune
  valeur citée en écart). **Laissés, dits :** sept lignes de 101 à 106 colonnes, toutes des lots
  du jour ou d'avant (les reformater changerait l'empreinte du micrologiciel documenté sans rien
  changer) ; le coût du rouge des cœurs sur l'appareil n'est pas mesuré (estimé à environ 1 ms
  par image pendant les cœurs, les yeux étant cachés).

- **19/12, après minuit** : le chantier énergie et mémoire, demandé par le propriétaire, se
  poursuit dans son propre plan, [2026-12-19-companion-energie-memoire.md](./2026-12-19-companion-energie-memoire.md).
  Le micrologiciel en service devient `8db2ad00`.
